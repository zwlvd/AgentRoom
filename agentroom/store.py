"""Workspace identity, immutable adapter bindings and short SQLite transactions."""

import hashlib
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

CLIENTS = ("codex", "cursor", "antigravity", "mcp", "ollama", "local")
ACTIVE = ("queued", "reserved", "received")


class RoomError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise RoomError(message)


def identifier(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", value),
        "Expected a short identifier (letters, digits, dot, dash, underscore)",
    )
    return value


def canonical(path):
    return os.path.normcase(str(Path(path).expanduser().resolve()))


def uid():
    return uuid.uuid4().hex


def one(db, query, *args):
    row = db.execute(query, args).fetchone()
    require(row is not None, "Unknown record or wrong workspace")
    return dict(row)


def many(db, query, *args):
    return [dict(row) for row in db.execute(query, args)]


class Store:
    def __init__(self, workspace=".", home=None, *, access="create"):
        require(access in ("create", "ro", "rw"), "Invalid database access")
        self.access = access
        self.root = Path(canonical(workspace))
        require(self.root.is_dir(), "Workspace directory does not exist")
        self.home = Path(home or os.getenv("AGENTROOM_HOME") or Path.home() / ".agentroom").resolve()
        require(not self.home.is_relative_to(self.root), "State directory must be outside workspace")
        self.workspace = hashlib.sha256(str(self.root).encode()).hexdigest()
        folder = self.home / self.workspace
        self.path = folder / "room.sqlite3"
        if access != "create":
            return
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.tx(init=True) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        # Only the initializer records the path. Read-only consumers never modify older rooms.
        marker = folder / "workspace.txt"
        try:
            with marker.open("x", encoding="utf-8") as stream:
                stream.write(str(self.root))
        except OSError:
            # Discovery is optional and must never prevent message delivery.
            pass

    @contextmanager
    def tx(self, init=False, write=True):
        require(self.access != "ro" or not (init or write), "Read-only access")
        existing = self.access != "create"
        path = self.path.as_uri() + "?mode=" + self.access if existing else self.path
        db = sqlite3.connect(path, uri=existing, timeout=8, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if not init:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def bind(self, name, client="local", session=None, instance="local", replace=False):
        identifier(name)
        require(client in CLIENTS, "Unsupported client")
        if client in ("cursor", "codex", "antigravity"):
            require(session and str(uuid.UUID(session)) == session.lower(), "Native session UUID required")
            session = session.lower()
        session = identifier(session or name)
        require(isinstance(instance, str) and 0 < len(instance) <= 500, "Invalid instance")
        with self.tx() as db:
            prev = db.execute("SELECT * FROM agents WHERE name=?", (name,)).fetchone()
            if prev and (prev["client"], prev["instance"], prev["session"]) == (client, instance, session):
                return dict(prev)
            require(not prev or replace, "Binding exists. Recheck target before using --replace")
            version = 1 if not prev else prev["generation"] + 1
            if prev:
                db.execute(
                    """UPDATE deliveries SET state='revoked', detail='binding changed'
                             WHERE (target=? OR seq IN (SELECT seq FROM messages WHERE sender=?))
                             AND state IN ('queued','reserved','received')""",
                    (name, name),
                )
                db.execute(
                    """UPDATE tasks SET status='cancelled' WHERE assignee=? AND
                             status NOT IN ('done','cancelled')""",
                    (name,),
                )
                db.execute("DELETE FROM leases WHERE holder=?", (name,))
            try:
                db.execute(
                    """INSERT INTO agents VALUES (?,?,?,?,?,NULL,NULL,NULL)
                    ON CONFLICT(name) DO UPDATE SET client=excluded.client, instance=excluded.instance,
                    session=excluded.session,generation=excluded.generation,model=NULL,effort=NULL,seen=NULL""",
                    (name, client, instance, session, version),
                )
            except sqlite3.IntegrityError as exc:
                raise RoomError("Session already bound to another agent") from exc
            return one(db, "SELECT * FROM agents WHERE name=?", name)

    def identity(self, name, generation=None):
        with self.tx(write=False) as db:
            a = one(db, "SELECT * FROM agents WHERE name=?", name)
            require(generation is None or a["generation"] == generation, "Expired binding")
            return a

    def agent(self, name, generation=None):
        from .room import Agent

        return Agent(self, self.identity(name, generation))

    def observe(self, a, model=None, effort=None):
        with self.tx() as db:
            db.execute(
                """UPDATE agents SET seen=?,model=COALESCE(?,model),effort=COALESCE(?,effort)
                         WHERE name=? AND generation=?""",
                (time.time(), model, effort, a["name"], a["generation"]),
            )

    def record(self, a, transport, operation, outcome):
        with self.tx() as db:
            db.execute(
                """INSERT INTO events(agent,generation,transport,operation,outcome,created)
                       VALUES(?,?,?,?,?,?)""",
                (a["name"], a["generation"], transport, operation, outcome, time.time()),
            )
            db.execute("DELETE FROM events WHERE id <= (SELECT max(id)-2000 FROM events)")

    def events(self):
        with self.tx(write=False) as db:
            return many(db, "SELECT * FROM events ORDER BY id DESC LIMIT 50")

    def file(self, relative):
        require(isinstance(relative, str) and relative.strip(), "Path required")
        p = Path(relative)
        require(not (p.is_absolute() or p.drive or ".." in p.parts), "Relative file path required")
        resolved = Path(canonical(self.root / p))
        require(resolved != self.root and resolved.is_relative_to(self.root), "Outside workspace")
        require(not resolved.exists() or resolved.is_file(), "Expected file")
        key = resolved.relative_to(self.root).as_posix()
        if not resolved.exists():
            return key, "missing"
        with resolved.open("rb") as source:
            return key, hashlib.file_digest(source, "sha256").hexdigest()
