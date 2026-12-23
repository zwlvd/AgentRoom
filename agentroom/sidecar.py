"""Opt-in, one-delivery Antigravity App Sidecar. The host owns its runtime.

No daemon and no permissions are granted. Only use on a trusted local machine.
"""

import json
import os
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .store import RoomError, one, require, uid


def replace(path, data, previous):
    """Use a same-directory atomic replace, failing closed on detected external edits."""
    tmp = path.with_name(path.name + "." + uid() + ".tmp")
    try:
        with os.fdopen(
            os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb"
        ) as f:
            f.write(data)
        require(path.read_bytes() == previous, "Antigravity config changed concurrently")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def as_bytes(data):
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()


@contextmanager
def registration_lock(home):
    """Serialize App config updates across AgentRoom projects sharing one state home."""
    with (home / "sidecar.lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RoomError("Another Sidecar registration is in progress or its lock is unavailable") from exc
        yield


@contextmanager
def temporary_registration(directory, key, manifest):
    """Keep the original bytes in memory. Preserve unrelated concurrent changes."""
    cfg = directory / "config.json"
    require(
        not cfg.is_symlink() and not (directory / "sidecars").is_symlink(),
        "Linked Antigravity settings are not supported",
    )
    require(cfg.is_file() and (directory / "sidecars").is_dir(), "Antigravity App config not initialized")
    before = cfg.read_bytes()
    original = json.loads(before)
    require(
        isinstance(original, dict) and isinstance(original.get("sidecars", {}), dict),
        "Unsupported Antigravity configuration",
    )
    require(key not in original.get("sidecars", {}), "Sidecar already exists")
    folder = directory / "sidecars" / key
    file = folder / "sidecar.json"
    folder.mkdir()
    installed = False
    try:
        with file.open("x", encoding="utf-8") as f:
            json.dump(manifest, f)
        data = json.loads(before)
        data.setdefault("sidecars", {})[key] = {"enabled": True}
        replace(cfg, as_bytes(data), before)
        installed = True
        yield
    finally:
        try:
            if installed:
                current = cfg.read_bytes()
                data = json.loads(current)
                entries = data.get("sidecars", {})
                if key in entries:
                    entries.pop(key)
                    if not entries and "sidecars" not in original:
                        del data["sidecars"]
                    replace(cfg, before if original == data else as_bytes(data), current)
        finally:
            if file.is_file() and json.loads(file.read_bytes()) == manifest:
                file.unlink()
                folder.rmdir()


def host_once(agent, delivery, timeout=45):
    """Register one expiring job and remove its global registration before waiting for the answer."""
    require(agent.binding["client"] == "antigravity", "An Antigravity binding is required")
    try:
        uuid.UUID(agent.binding["instance"])
    except ValueError as exc:
        raise RoomError("Bind the Antigravity project UUID as --instance") from exc
    require(15 <= timeout <= 120, "Sidecar start timeout must be 15..120 seconds")
    with agent.tx(False) as db:
        one(
            db,
            """SELECT d.id FROM deliveries d JOIN messages m ON d.seq=m.seq JOIN discussions c
              ON c.topic=m.topic WHERE d.id=? AND d.target=? AND d.generation=? AND d.state='queued'
              AND d.needs_reply=1 AND m.kind='request' AND c.closed IS NULL""",
            delivery,
            agent.name,
            agent.version,
        )
    key = "agentroom-" + uid()
    report = agent.store.path.parent / (key + ".json")
    cmd = [
        sys.executable,
        "-I",
        "-X",
        "utf8",
        str(Path(__file__).with_name("chat_worker.py")),
        str(agent.store.root),
        str(agent.store.home),
    ]
    if os.name == "nt":
        cmd[0] = str(Path(cmd[0]).with_name("pythonw.exe"))
        require(Path(cmd[0]).is_file(), "pythonw.exe missing. Cannot guarantee background execution")
    manifest = {
        "command": cmd[0],
        "args": [
            *cmd[1:],
            "_sidecar",
            agent.name,
            "--generation",
            str(agent.version),
            delivery,
            key,
            str(int(time.time()) + timeout),
        ],
        "restart_policy": "never",
        "display_name": "AgentRoom (one request)",
        "description": "Send one discussion request to a paired conversation, then exit.",
    }
    settings = Path.home() / ".gemini/config"
    deadline = time.monotonic() + timeout
    try:
        with registration_lock(agent.store.home), temporary_registration(settings, key, manifest):
            while not report.is_file() and time.monotonic() < deadline:
                time.sleep(0.2)
            if not report.is_file():
                raise RoomError("Sidecar result unknown. Check delivery history before retrying")
            outcome = json.loads(report.read_bytes())
            require(outcome.get("delivery") == delivery, "Unexpected Sidecar result")
            return outcome
    finally:
        report.unlink(missing_ok=True)


def run_child(agent, delivery, key, expiry):
    """Called by the App, in the official Sidecar environment only."""
    from .antigravity import send

    if not (
        0 < expiry - time.time() <= 120
        and key.startswith("agentroom-")
        and uuid.UUID(key[10:]).hex == key[10:]
        and os.getenv("ANTIGRAVITY_LS_ADDRESS")
    ):
        return
    report = agent.store.path.parent / (key + ".json")
    try:
        result = send(agent, delivery) or {"delivery": delivery, "status": "not_queued"}
    except RoomError as exc:
        result = {"delivery": delivery, "status": "blocked", "reason": str(exc)}
    tmp = report.with_suffix(".tmp")
    with tmp.open("xb") as f:
        f.write(as_bytes(result))
    os.replace(tmp, report)


def app_follow(target, job):
    """Opt-in continuation of an App-created chat. No prompt in the Sidecar manifest."""
    store = target.store
    token = "agentroom-" + uid()
    deadline = time.time() + 50
    exe = Path(sys.executable)
    if os.name == "nt":
        exe = exe.with_name("pythonw.exe")
    require(exe.is_file(), "Background Python executable unavailable")
    manifest = {
        "command": str(exe),
        "args": [
            "-I",
            "-X",
            "utf8",
            str(Path(__file__).with_name("chat_worker.py")),
            str(store.root),
            str(store.home),
            job,
            token,
        ],
        "restart_policy": "never",
        "display_name": "AgentRoom follow-up",
        "description": "Submit a single follow-up to a verified App chat.",
    }
    report = store.path.parent / (token + ".json")
    with target.tx() as db:
        db.execute("INSERT INTO app_followups VALUES(?,?,?,0)", (job, token, deadline))
    try:
        with (
            registration_lock(store.home),
            temporary_registration(Path.home() / ".gemini/config", token, manifest),
        ):
            while not report.is_file() and time.time() < deadline:
                time.sleep(0.3)
            require(
                report.is_file() and json.loads(report.read_bytes()).get("submitted") is True,
                "No confirmed App follow-up submission. Inspect the existing conversation",
            )
    finally:
        with store.tx() as db:
            db.execute("DELETE FROM app_followups WHERE job=? AND token=?", (job, token))
        report.unlink(missing_ok=True)


def app_child(store, job, token):
    from . import antigravity, app_chats, chats

    require(
        token == "agentroom-" + uuid.UUID(token[10:]).hex and os.getenv("ANTIGRAVITY_LS_ADDRESS"),
        "Expected App runtime",
    )
    with store.tx() as db:
        if not db.execute(
            "UPDATE app_followups SET claimed=1 WHERE job=? AND token=? AND expires>? AND claimed=0",
            (job, token, time.time()),
        ).rowcount:
            return
        row = one(
            db,
            """SELECT t.*,c.session,c.generation,c.target,c.target_generation
                     FROM chat_turns t JOIN native_chats c USING(sender,chat) JOIN app_chats a USING(sender,chat)
                     WHERE t.id=? AND t.state='running' AND t.round>1""",
            job,
        )
    sent = False
    try:
        sender = store.agent(row["sender"], row["generation"])
        target = store.agent(row["target"], row["target_generation"])
        chats.check_pair(sender, target)
        sid = row["session"]
        cmd = antigravity.verify_target(target, sid)
        with sender.tx(False) as db:
            require(chats._binding(db, sender, target, row["chat"])["session"] == sid, "App chat changed")
            one(
                db,
                "SELECT 1 FROM app_followups WHERE job=? AND token=? AND expires>?",
                job,
                token,
                time.time(),
            )
        p = antigravity.api_call([*cmd, "send-message", "--as-user", sid, app_chats.prompt_for(row)])
        data = json.loads(p.stdout)
        sent = (
            not p.returncode
            and not data.get("error")
            and data["response"]["sendMessage"]["recipientId"] == sid
        )
    finally:
        report = store.path.parent / (token + ".json")
        tmp = report.with_suffix(".tmp")
        with tmp.open("xb") as f:
            f.write(as_bytes({"submitted": sent}))
        os.replace(tmp, report)
