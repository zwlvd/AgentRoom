"""Use the Antigravity App project's own agentapi to open human-accessible chats."""

import json
import threading
import time
import uuid
from pathlib import Path

from . import antigravity, native
from .store import RoomError, canonical, one, require, uid

STALE = 20
COMMANDS = ("app-listen", "app-status", "app-stop")


def tables(db):
    # Kept separate so pre-0.6 CLI history never changes its original transport.
    db.execute("""CREATE TABLE IF NOT EXISTS app_listeners(
        target TEXT PRIMARY KEY, target_generation INTEGER, sender TEXT, generation INTEGER,
        token TEXT, state TEXT, heartbeat REAL, expires REAL, remaining INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS app_chats(
        sender TEXT, chat TEXT, token TEXT, title TEXT, PRIMARY KEY(sender,chat),
        FOREIGN KEY(sender,chat) REFERENCES native_chats(sender,chat))""")
    db.execute("""CREATE TABLE IF NOT EXISTS app_followups(
        job TEXT PRIMARY KEY REFERENCES chat_turns(id), token TEXT, expires REAL, claimed INTEGER)""")


def listener(db, sender, target):
    row = db.execute(
        """SELECT * FROM app_listeners WHERE target=? AND target_generation=?
                        AND sender=? AND generation=?""",
        (target.name, target.version, sender.name, sender.version),
    ).fetchone()
    if not row:
        return {"state": "not_configured"}
    info = dict(row)
    if info["state"] == "ready":
        now = time.time()
        if info["expires"] <= now:
            info["state"] = "expired"
        elif info["heartbeat"] < now - STALE:
            info["state"] = "offline"
        elif info["remaining"] <= 0:
            info["state"] = "exhausted"
    return info


def status(sender, target):
    from .chats import check_pair

    check_pair(sender, target)
    require(target.binding["client"] == "antigravity", "Antigravity App target required")
    with sender.tx(False) as db:
        one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", target.name, target.version)
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_listeners'"
        ).fetchone():
            return {"state": "not_configured"}
        info = listener(db, sender, target)
        return {k: info[k] for k in ("state", "sender", "target", "expires", "remaining") if k in info}


def reserve(db, sender, target, chat, surface):
    require(surface in ("auto", "app", "cli"), "Expected surface app, cli or auto")
    if target.binding["client"] != "antigravity":
        require(surface == "auto", "Surface selection applies to Antigravity only")
        return False
    info = listener(db, sender, target)
    if surface == "cli":
        return False
    require(
        info["state"] == "ready",
        "Antigravity App listener " + info["state"] + ". Run app-listen in the paired App chat",
    )
    pending = db.execute(
        """SELECT count(*) FROM app_chats a JOIN chat_turns t USING(sender,chat)
             WHERE a.token=? AND t.round=1 AND t.state IN ('queued','running')""",
        (info["token"],),
    ).fetchone()[0]
    require(pending < 3, "App listener busy. Wait for a pending opening before starting another")
    db.execute(
        "INSERT INTO app_chats VALUES(?,?,?,?)", (sender.name, chat, info["token"], "AgentRoom " + chat)
    )
    db.execute("UPDATE app_listeners SET remaining=remaining-1 WHERE token=?", (info["token"],))
    return True


def create(target, title, prompt):
    cmd = antigravity.agentapi()
    result = antigravity.api_call([*cmd, "new-conversation", "--title=" + title, prompt])
    try:
        data = json.loads(result.stdout)
        require(result.returncode == 0 and not data.get("error"), "App rejected new-conversation")
        sid = data["response"]["newConversation"]["conversationId"]
        require(
            isinstance(sid, str) and str(uuid.UUID(sid)) == sid and sid != target.binding["session"],
            "Invalid App conversation ID",
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise RoomError("App creation not confirmed. Check the project before retrying") from exc
    antigravity.verify_target(target, sid)
    return sid


def _tagged_answer(path, job):
    """A human may already have sent another message by the time we read the reply."""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 131072))
        lines = stream.read().splitlines()
    tag = f"[AgentRoom AR-{job}]"
    for index in range(len(lines) - 1):
        if tag.encode() not in lines[index]:
            continue
        try:
            user = json.loads(lines[index])
            result = json.loads(lines[index + 1])
        except (ValueError, UnicodeDecodeError):
            continue
        if (user.get("source"), user.get("type")) != ("USER_EXPLICIT", "USER_INPUT"):
            continue
        text = (user.get("content") or "").strip().removeprefix("<USER_REQUEST>").lstrip()
        if not text.startswith(tag):
            continue
        if (
            result.get("source") == "MODEL"
            and result.get("type") == "PLANNER_RESPONSE"
            and result.get("status") in (None, "DONE")
        ):
            return result.get("content") or ""
    return ""


def await_answer(sid, job):
    # Only accept the tagged response paired with our own user input.
    path = Path.home() / ".gemini/antigravity/brain" / sid / ".system_generated/logs/transcript.jsonl"
    end = time.monotonic() + 112
    while time.monotonic() < end:
        try:
            answer = _tagged_answer(path, job)
        except (FileNotFoundError, json.JSONDecodeError):
            answer = ""
        if answer:
            mark = native.MARKER.fullmatch(answer.strip())
            require(mark and mark[1] == job and mark[2].strip(), "App reply did not match this turn")
            return mark[2].strip()
        time.sleep(0.5)
    raise RoomError("App chat exists but no matching final reply yet. Check the App")


def prompt_for(row):
    return native.prompt({**row, "topic": row["chat"], "task": None}) + (
        "\nThe prefix and discussion scope apply only to this request. Answer subsequent untagged user messages normally."
    )


def start_chat(target, title, job, prompt, verify):
    sid = create(target, title, prompt)
    verify(sid)
    return await_answer(sid, job)


def _register(sender, target, ttl, budget):
    now = time.time()
    token = uid()
    with target.tx() as db:
        tables(db)
        one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", sender.name, sender.version)
        require(
            not db.execute(
                """SELECT 1 FROM app_listeners WHERE target=? AND target_generation=?
            AND state='ready' AND expires>? AND heartbeat>?""",
                (target.name, target.version, now, now - STALE),
            ).fetchone(),
            "App listener already running",
        )
        db.execute(
            "INSERT OR REPLACE INTO app_listeners VALUES(?,?,?,?,?,'ready',?,?,?)",
            (target.name, target.version, sender.name, sender.version, token, now, now + ttl, budget),
        )
    return token


def _tick(sender, target, token, capacity):
    now = time.time()
    with target.tx(False) as db:
        one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", sender.name, sender.version)
        info = listener(db, sender, target)
        if info.get("token") != token or info["state"] not in ("ready", "exhausted"):
            return None
        pending = db.execute(
            """SELECT t.id FROM app_chats a JOIN chat_turns t USING(sender,chat)
             WHERE a.token=? AND t.round=1 AND t.state='queued' AND t.started>?
             ORDER BY t.started LIMIT ?""",
            (token, now - 30, capacity),
        ).fetchall()
    if info["heartbeat"] < now - 4:
        with target.tx() as db:
            db.execute("UPDATE app_listeners SET heartbeat=? WHERE token=? AND state='ready'", (now, token))
    if not pending and info["state"] == "exhausted":
        return None
    return [r[0] for r in pending]


def stop(sender, target, token=None):
    require(
        target.binding["client"] == "antigravity" and sender.binding["client"] == "codex",
        "Expected Antigravity as receiver and Codex as sender",
    )
    with target.tx() as db:
        tables(db)
        current = listener(db, sender, target)
        if current.get("token") and token in (None, current["token"]):
            db.execute(
                """UPDATE chat_turns SET state='failed',detail='Listener stopped before dispatch'
                       WHERE state='queued' AND round=1 AND (sender,chat) IN
                       (SELECT sender,chat FROM app_chats WHERE token=?)""",
                (current["token"],),
            )
        db.execute(
            """UPDATE app_listeners SET state='stopped' WHERE target=? AND target_generation=?
               AND sender=? AND generation=? AND (? IS NULL OR token=?) AND state='ready'""",
            (target.name, target.version, sender.name, sender.version, token, token),
        )
    return status(sender, target)


def listen(sender, target, ttl, budget):
    """Bounded foreground server inside a project terminal owned by the App. No arbitrary commands."""
    from . import chat_hosts, chats

    require(
        target.binding["client"] == "antigravity" and sender.binding["client"] == "codex",
        "Expected Antigravity as receiver and Codex as sender",
    )
    chats.check_pair(sender, target)
    require(canonical(Path.cwd()) == str(target.store.root), "Start in the exact paired project root")
    require(60 <= ttl <= 86400 and 1 <= budget <= 100, "Use 60..86400 seconds and 1..100 new chats")
    chat_hosts.project(target)
    antigravity.verify_target(target)
    require(
        status(sender, target)["state"] not in ("ready", "exhausted"), "Stop the previous App listener first"
    )
    # A Sidecar can read another project's metadata. Prove where *creation* actually lands
    # with a neutral message before accepting any peer text from the room.
    marker = uid()[:8]
    create(
        target,
        "AgentRoom Ready " + marker,
        "AgentRoom project check "
        + marker
        + ". Reply only Ready. No tools or edits. Future messages are normal user questions.",
    )
    with target.tx() as db:
        chats._tables(db)
    token = _register(sender, target, ttl, budget)
    print(json.dumps(status(sender, target)), flush=True)
    active = {}
    try:
        while True:
            active = {key: t for key, t in active.items() if t.is_alive()}
            jobs = _tick(sender, target, token, 3)
            if jobs is None:
                break
            for job in jobs:
                if job not in active and len(active) < 3:
                    thread = threading.Thread(target=chats.work, args=(target.store, job, token))
                    active[job] = thread
                    thread.start()
            time.sleep(0.6)
    finally:
        stop(sender, target, token)
        for thread in active.values():
            thread.join()
    return {"state": "stopped"}


def commands(sub, *, skill=False):
    for name in COMMANDS:
        parser = sub.add_parser(name, help="Control native Antigravity App new-chat delivery")
        if not skill:
            parser.add_argument("name", help="Paired Antigravity App binding")
            parser.add_argument("--generation", type=int, required=True)
        parser.add_argument("sender_name", help="Allowed Codex sender")
        if name == "app-status":
            parser.add_argument("--sender-generation", "--target-generation", type=int, required=True)
        else:
            parser.add_argument("--sender-generation", type=int, required=True)
        if name == "app-listen":
            parser.add_argument("--ttl", type=int, default=28800)
            parser.add_argument("--budget", type=int, default=25)


def command(target, args):
    require(args.generation is not None, "Pin the Antigravity binding generation")
    sender = target.store.agent(args.sender_name, args.sender_generation)
    if args.cmd == "app-status" and target.binding["client"] == "codex":
        return status(target, sender)
    if args.cmd == "app-listen":
        return listen(sender, target, args.ttl, args.budget)
    if args.cmd == "app-stop":
        return stop(sender, target)
    return status(sender, target)
