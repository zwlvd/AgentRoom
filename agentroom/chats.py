"""Project-scoped native discussions. Never enqueue these turns for the original chats."""

import os
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from . import app_chats, native
from .room import content
from .store import RoomError, identifier, one, require, uid

MAX_AGE = 210
COMMANDS = ("new-chat", "continue-chat", "chat-status", "list-chats") + app_chats.COMMANDS


def check_pair(sender, target):
    require(
        sender.store.path == target.store.path
        and {sender.binding["client"], target.binding["client"]} == {"codex", "antigravity"},
        "Use one paired Codex and one paired Antigravity in the same workspace",
    )


def _tables(db):
    # The portable skill can open a pre-0.5 project without running the CLI installer.
    db.execute("""CREATE TABLE IF NOT EXISTS native_chats(
        sender TEXT REFERENCES agents, chat TEXT, generation INTEGER, target TEXT REFERENCES agents,
        target_generation INTEGER, session TEXT UNIQUE, PRIMARY KEY(sender,chat))""")
    db.execute("""CREATE TABLE IF NOT EXISTS chat_turns(
        id TEXT PRIMARY KEY, sender TEXT, chat TEXT, round INTEGER, request_key TEXT,
        body TEXT, state TEXT, answer TEXT, detail TEXT, started REAL,
        UNIQUE(sender,chat,request_key), UNIQUE(sender,chat,round),
        FOREIGN KEY(sender,chat) REFERENCES native_chats(sender,chat))""")
    app_chats.tables(db)


def _surface(db, sender, target, chat):
    from .handoff import label

    topic = label(db, sender.name, chat)
    meta = {"kind": "handoff", "topic": topic} if topic else {}
    if target.binding["client"] == "codex":
        return {"surface": "codex", **meta}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_chats'").fetchone():
        row = db.execute(
            "SELECT title FROM app_chats WHERE sender=? AND chat=?", (sender.name, chat)
        ).fetchone()
        if row:
            return {"surface": "app", "title": row["title"], **meta}
    return {"surface": "cli"}


def _binding(db, sender, target, chat):
    one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", target.name, target.version)
    row = db.execute("SELECT * FROM native_chats WHERE sender=? AND chat=?", (sender.name, chat)).fetchone()
    if row:
        require(
            (row["generation"], row["target"], row["target_generation"])
            == (sender.version, target.name, target.version),
            "Chat belongs to another pairing",
        )
        if row["session"]:
            _independent(db, row["session"])
    return row


def _independent(db, session):
    require(isinstance(session, str) and str(uuid.UUID(session)) == session, "Invalid new session ID")
    require(
        not db.execute("SELECT 1 FROM agents WHERE session=?", (session,)).fetchone(),
        "Refusing a paired original session",
    )


def _wait(wait):
    require(type(wait) in (int, float) and 0 <= wait <= 60, "wait must be 0..60 seconds")


def _available(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='native_chats'").fetchone()


def _expiry(row):
    if row["state"] in ("queued", "running") and time.time() - row["started"] > MAX_AGE:
        row.update(
            state="unconfirmed", detail="Worker expired. Check the native chat before any new request."
        )
    return row


def recent(sender, target, *, show_session=False):
    """Restrict native IDs to a local operator's explicit CLI request."""
    check_pair(sender, target)
    with sender.tx(False) as db:
        one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", target.name, target.version)
        rows = []
        if _available(db):
            for record in db.execute(
                """SELECT t.chat,t.round,t.request_key AS key,t.state,t.started,c.session
                FROM native_chats c JOIN chat_turns t USING(sender,chat)
                WHERE c.sender=? AND c.generation=? AND c.target=? AND c.target_generation=?
                  AND NOT EXISTS(SELECT 1 FROM agents WHERE session=c.session)
                  AND t.round=(SELECT max(r.round) FROM chat_turns r WHERE r.sender=t.sender AND r.chat=t.chat)
                ORDER BY t.started DESC LIMIT 50""",
                (sender.name, sender.version, target.name, target.version),
            ):
                row = _expiry(dict(record))
                row.update(_surface(db, sender, target, row["chat"]))
                if not show_session:
                    row.pop("session")
                rows.append(row)
        return {"target": target.name, "client": target.binding["client"], "chats": rows}


def status(sender, target, chat, key, wait=0):
    check_pair(sender, target)
    _wait(wait)
    end = time.monotonic() + wait
    while True:
        with sender.tx(False) as db:
            require(_available(db) and _binding(db, sender, target, identifier(chat)), "Unknown chat")
            row = one(
                db,
                """SELECT id,chat,round,request_key AS key,state,answer,detail,started
                     FROM chat_turns WHERE sender=? AND chat=? AND request_key=?""",
                sender.name,
                chat,
                identifier(key),
            )
            row.update(_surface(db, sender, target, chat))
        _expiry(row)
        remaining = end - time.monotonic()
        if row["state"] not in ("queued", "running") or remaining <= 0:
            return {**row, "target": target.name, "confirmed": row["state"] == "replied"}
        time.sleep(min(0.4, remaining))


def ask(
    sender, target, chat, body, key, wait=45, *, create, surface="auto", temporary_sidecar=False, handoff=None
):
    """Reserve one turn before starting the native client. Replays only read the reservation."""
    check_pair(sender, target)
    identifier(chat)
    identifier(key)
    content(body)
    _wait(wait)
    launch = None
    via_listener = False
    with sender.tx() as db:
        _tables(db)
        current = _binding(db, sender, target, chat)
        require(create or surface == "auto", "Continuation uses its original surface")
        if current and surface != "auto":
            require(
                _surface(db, sender, target, chat)["surface"] == surface, "Chat belongs to another surface"
            )
        where = (sender.name, chat)
        prior = db.execute(
            "SELECT round,body FROM chat_turns WHERE sender=? AND chat=? AND request_key=?", (*where, key)
        ).fetchone()
        if prior:
            if create:
                require(_surface(db, sender, target, chat).get("topic") == handoff, "Different handoff")
            require(
                prior["body"] == body and (prior["round"] == 1) == create, "Key reused for another request"
            )
        else:
            if create:
                require(not current, "Chat label already used. Continue it or pick a fresh label")
                db.execute(
                    "INSERT INTO native_chats VALUES(?,?,?,?,?,NULL)",
                    (*where, sender.version, target.name, target.version),
                )
                number = 1
                via_listener = app_chats.reserve(db, sender, target, chat, surface)
                if handoff is not None:
                    from .handoff import register

                    register(db, sender.name, chat, handoff)
            else:
                require(current, "Unknown chat. Start it explicitly with new_chat")
                last = one(
                    db,
                    "SELECT round,state FROM chat_turns WHERE sender=? AND chat=? ORDER BY round DESC LIMIT 1",
                    *where,
                )
                require(current["session"] and last["state"] == "replied", "Previous turn is not confirmed")
                if _surface(db, sender, target, chat)["surface"] == "app":
                    require(
                        temporary_sidecar,
                        "App follow-up requires --temporary-sidecar or matching --allow-sidecar",
                    )
                number = last["round"] + 1
            launch = uid()
            db.execute(
                "INSERT INTO chat_turns VALUES(?,?,?,?,?,?,'queued',NULL,NULL,?)",
                (launch, *where, number, key, body, time.time()),
            )
    if launch and not via_listener:
        try:
            _launch(sender.store, launch)
        except OSError:
            with sender.store.tx() as db:
                db.execute(
                    "UPDATE chat_turns SET state='failed',detail='Worker could not start' WHERE id=? AND state='queued'",
                    (launch,),
                )
    return status(sender, target, chat, key, wait)


def _launch(store, job):
    child = subprocess.Popen(
        [
            sys.executable,
            "-I",
            "-X",
            "utf8",
            str(Path(__file__).with_name("chat_worker.py")),
            str(store.root),
            str(store.home),
            job,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        start_new_session=os.name != "nt",
        cwd=Path.home(),
    )
    threading.Thread(target=child.wait, daemon=True).start()


def work(store, job, app_token=None):
    """Only the process which changed queued to running can submit a prompt."""
    with store.tx() as db:
        app = db.execute(
            """SELECT a.token,a.title,t.round FROM chat_turns t JOIN app_chats a USING(sender,chat)
              WHERE t.id=?""",
            (job,),
        ).fetchone()
        if app and app["round"] == 1:
            if (
                not app_token
                or app["token"] != app_token
                or not db.execute(
                    "SELECT 1 FROM app_listeners WHERE token=? AND state='ready' AND expires>? AND heartbeat>?",
                    (app_token, time.time(), time.time() - app_chats.STALE),
                ).fetchone()
            ):
                return
        elif app_token:
            return
        if not db.execute(
            "UPDATE chat_turns SET state='running' WHERE id=? AND state='queued' AND started>?",
            (job, time.time() - 30),
        ).rowcount:
            return
        row = one(
            db,
            """SELECT t.*,c.generation,c.target,c.target_generation,c.session
                     FROM chat_turns t JOIN native_chats c USING(sender,chat) WHERE id=?""",
            job,
        )
    state, answer, detail = "failed", None, "Cannot start the native client"
    try:
        from . import chat_hosts

        sender = store.agent(row["sender"], row["generation"])
        target = store.agent(row["target"], row["target_generation"])
        check_pair(sender, target)
        client = target.binding["client"]
        if client == "antigravity":
            chat_hosts.project(target)
        exe = None if app else native.executable("codex" if client == "codex" else "agy")
        prompt = (
            app_chats.prompt_for(row) if app else native.prompt({**row, "topic": row["chat"], "task": None})
        )

        def verify(session):
            with sender.tx() as db:
                current = _binding(db, sender, target, row["chat"])
                require(current and time.time() - row["started"] < MAX_AGE, "Expired chat")
                _independent(db, session)
                if current["session"] is None:
                    require(row["round"] == 1, "Missing session")
                    db.execute(
                        "UPDATE native_chats SET session=? WHERE sender=? AND chat=?",
                        (session, sender.name, row["chat"]),
                    )
                else:
                    require(current["session"] == session, "Wrong native session")

        host = chat_hosts.codex_turn if client == "codex" else chat_hosts.agy_turn
        for attempt in range(3):
            with sender.tx(False) as db:
                current = _binding(db, sender, target, row["chat"])
                require(
                    current
                    and current["session"] == row["session"]
                    and bool(row["session"]) == (row["round"] > 1),
                    "Invalid chat state",
                )
            state, detail = "unconfirmed", "No verified native reply. Do not resend automatically"
            try:
                if app and row["round"] == 1:
                    result = app_chats.start_chat(target, app["title"], job, prompt, verify)
                elif app:
                    from .sidecar import app_follow

                    app_follow(target, job)
                    result = app_chats.await_answer(row["session"], job)
                else:
                    result = host(exe, target, row["session"], job, prompt, verify, row["chat"])
                break
            except chat_hosts.PreflightError:
                # Never retry after an init event or an ambiguous model submission.
                state = "failed"
                if attempt == 2 or time.time() - row["started"] > 45:
                    raise
                store.record(sender.binding, "agy", "preflight", "connection_interrupted")
                time.sleep(2**attempt)
        with sender.tx(False) as db:
            require(_binding(db, sender, target, row["chat"])["session"], "Missing session ID")
        answer = content(result)
        state, detail = "replied", None
    except RoomError as exc:
        detail = str(exc)
    except (
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        sqlite3.Error,
        OSError,
        subprocess.SubprocessError,
    ):
        pass
    with store.tx() as db:
        db.execute(
            "UPDATE chat_turns SET state=?,answer=?,detail=? WHERE id=? AND state='running'",
            (state, answer, detail, job),
        )
    store.record(
        {"name": row["sender"], "generation": row["generation"]},
        "native-chat",
        "new_chat" if row["round"] == 1 else "continue_chat",
        state,
    )


def commands(sub, *, skill=False):
    app_chats.commands(sub, skill=skill)
    for name in (n for n in COMMANDS if n not in app_chats.COMMANDS):
        parser = sub.add_parser(name, help="Manage a separate same-project Codex / Antigravity discussion")
        if not skill:
            parser.add_argument("name", help="Your paired sender name")
            parser.add_argument("--generation", required=True, type=int)
        parser.add_argument("target")
        parser.add_argument("--target-generation", required=True, type=int)
        if name == "list-chats":
            if not skill:
                parser.add_argument(
                    "--show-session", action="store_true", help="Include local session IDs for manual resume"
                )
            continue
        parser.add_argument("chat", help="Short discussion label, never a native session ID")
        parser.add_argument("key", help="Idempotency key for this turn")
        if name != "chat-status":
            parser.add_argument("body")
        if name == "new-chat":
            parser.add_argument("--surface", choices=("auto", "app", "cli"), default="auto")
        elif name == "continue-chat":
            parser.add_argument(
                "--temporary-sidecar", action="store_true", help="Allow one verified App follow-up"
            )
        parser.add_argument("--wait", type=float, default=0 if name == "chat-status" else 45)


def command(agent, args):
    if args.cmd in app_chats.COMMANDS:
        return app_chats.command(agent, args)
    require(args.generation is not None, "Pin your own --generation from status")
    target = agent.store.agent(args.target, args.target_generation)
    if args.cmd == "list-chats":
        return recent(agent, target, show_session=getattr(args, "show_session", False))
    if args.cmd == "chat-status":
        return status(agent, target, args.chat, args.key, args.wait)
    return ask(
        agent,
        target,
        args.chat,
        args.body,
        args.key,
        args.wait,
        create=args.cmd == "new-chat",
        surface=getattr(args, "surface", "auto"),
        temporary_sidecar=getattr(args, "temporary_sidecar", False),
    )
