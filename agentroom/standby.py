"""Cursor background completion bridge. No desktop automation or private app APIs.

A waiter only exits. The existing, conversation-bound stop hook supplies the
request. A signal alone does not imply the App woke up or received anything.
"""

import time

from .listener import GRACE
from .store import identifier, one, require, uid

QUIET = 2.0
MAX_WAITERS = 3


def start(agent, topic, sender, ttl=28800, rounds=20, mode="hook", window=None, *, also=()):
    """Pin the owner and any explicitly named peers to one bounded Cursor subscription."""
    from .native import command, shell_command

    identifier(topic)
    require(agent.binding["client"] == "cursor", "Expected a Cursor binding")
    require(sender != agent.name, "Choose a different sender")
    require(isinstance(also, (list, tuple)) and len(also) <= 31, "Specify up to 31 additional senders")
    names = [identifier(name) for name in also]
    require(len({agent.name, identifier(sender), *names}) == len(names) + 2, "Duplicate or self sender")
    require(type(ttl) is int and 30 <= ttl <= 86400, "ttl must be 30..86400 seconds")
    require(type(rounds) is int and 1 <= rounds <= 100, "rounds must be 1..100")
    window = ttl if window is None else window
    require(
        mode in ("hook", "terminal") and type(window) is int and 3 <= window <= 86400,
        "Invalid mode or window",
    )
    now = time.time()
    with agent.tx() as db:
        peer = one(db, "SELECT generation FROM agents WHERE name=?", identifier(sender))
        require(
            not db.execute("SELECT 1 FROM discussions WHERE topic=?", (topic,)).fetchone(),
            "Start standby with a fresh topic",
        )
        require(
            not db.execute(
                """SELECT 1 FROM cursor_standby b JOIN discussions c USING(topic)
                 JOIN agents a ON a.name=b.sender AND a.generation=b.source_version
                 WHERE b.target=? AND b.generation=? AND b.expires>? AND c.closed IS NULL""",
                (agent.name, agent.version, now),
            ).fetchone(),
            "Close the current standby first",
        )
        db.execute("INSERT INTO discussions(topic,owner) VALUES(?,?)", (topic, sender))
        db.execute(
            "INSERT INTO cursor_standby VALUES(?,?,?,?,?,?,?,NULL)",
            (topic, agent.name, agent.version, sender, peer["generation"], now + ttl, rounds),
        )
        if mode == "hook":
            db.execute("INSERT INTO cursor_holds VALUES(?,?)", (topic, window))
        if names:
            db.execute("""CREATE TABLE IF NOT EXISTS cursor_senders(
                topic TEXT REFERENCES cursor_standby, sender TEXT REFERENCES agents,
                generation INTEGER NOT NULL, PRIMARY KEY(topic,sender))""")
            for name in names:
                version = one(db, "SELECT generation FROM agents WHERE name=?", name)["generation"]
                db.execute("INSERT INTO cursor_senders VALUES(?,?,?)", (topic, name, version))
    agent.store.record(agent.binding, "cursor-standby", "start", "waiting_for_setup")
    if mode == "hook":
        return {
            "topic": topic,
            "sender": sender,
            "senders": [sender, *names],
            "target": agent.name,
            "expires": now + ttl,
            "rounds": rounds,
            "mode": mode,
            "window": window,
            "next": "Complete one normal turn in the paired chat",
        }
    argv = [*command(agent.store), "standby", "wait", agent.name, topic, "--generation", str(agent.version)]
    return {
        "topic": topic,
        "mode": mode,
        "sender": sender,
        "target": agent.name,
        "expires": now + ttl,
        "rounds": rounds,
        "command": shell_command(argv),
        "argv": argv,
    }


def _info(db, topic):
    b = one(
        db,
        """SELECT b.*,c.closed,t.generation AS current_target,s.generation AS current_source,
        (SELECT window_seconds FROM cursor_holds h WHERE h.topic=b.topic) AS window_seconds,
        (SELECT count(*) FROM cursor_waiters WHERE topic=b.topic AND heartbeat BETWEEN ? AND ?) AS waiters,
        (SELECT count(*) FROM messages WHERE topic=b.topic AND kind='request') AS sent
        FROM cursor_standby b JOIN discussions c USING(topic)
        JOIN agents t ON t.name=b.target JOIN agents s ON s.name=b.sender WHERE topic=?""",
        time.time() - GRACE,
        time.time() + GRACE,
        topic,
    )
    d = db.execute(
        """SELECT d.id,d.state,d.attempts,d.answer,s.signaled,s.idle_since
                 FROM messages m JOIN deliveries d ON m.seq=d.seq
                 LEFT JOIN cursor_signals s ON s.delivery=d.id WHERE m.topic=? AND m.kind='request'
                 ORDER BY m.seq DESC LIMIT 1""",
        (topic,),
    ).fetchone()
    b["senders"] = [b["sender"]]
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cursor_senders'").fetchone():
        b["senders"].extend(
            row["sender"]
            for row in db.execute(
                """SELECT s.sender FROM cursor_senders s JOIN agents a
                   ON s.sender=a.name AND s.generation=a.generation WHERE s.topic=? ORDER BY s.sender""",
                (topic,),
            )
        )
    b["latest"] = dict(d) if d else None
    b["mode"] = "hook" if b["window_seconds"] else "terminal"
    b["remaining"] = max(0, b["budget"] - b["sent"])
    if b["current_target"] != b["generation"] or b["current_source"] != b["source_version"]:
        state = "revoked"
    elif b["closed"] is not None:
        state = "closed"
    elif b["expires"] <= time.time():
        state = "expired"
    elif d and d["state"] != "replied":
        state = "signaled" if d["signaled"] and d["state"] == "queued" else d["state"]
    elif b["sent"] >= b["budget"]:
        state = "complete"
    elif not b["waiters"]:
        state = "waiting_for_listener"
    elif b["idle_since"] is None or time.time() - b["idle_since"] < QUIET:
        state = "waiting_for_idle"
    else:
        state = "ready"
    b["state"] = state
    return b


def status(agent, topic):
    with agent.tx(False) as db:
        b = _info(db, topic)
        require(agent.name == b["target"] or agent.name in b["senders"], "Wrong standby participant")
        return b


def ask(agent, topic, body, key, wait):
    """One idempotent call. Never take another reply from the sender's inbox."""
    from .background import claim_answer, wake

    identifier(key)
    require(type(wait) in (int, float) and 0 <= wait <= 60, "wait must be 0..60 seconds")
    deadline = time.monotonic() + wait
    while True:
        with agent.tx() as db:
            b = _info(db, topic)
            require(agent.name in b["senders"] and b["state"] != "revoked", "Wrong standby sender")
            prior = db.execute(
                """SELECT round FROM messages WHERE sender=? AND generation=? AND request_key=?""",
                (agent.name, agent.version, key),
            ).fetchone()
            if prior or b["state"] == "ready":
                agent._open(db, topic)
                result = agent._post(
                    db,
                    topic,
                    [b["target"]],
                    body,
                    True,
                    prior["round"] if prior else b["sent"] + 1,
                    "request",
                    key=key,
                )
                break
            require(
                b["state"] in ("waiting_for_listener", "waiting_for_idle") and time.monotonic() < deadline,
                "Standby is " + b["state"] + ". No message queued",
            )
        time.sleep(min(0.3, max(0, deadline - time.monotonic())))
    target = agent.store.agent(b["target"], b["generation"])
    info = wake(target, result["deliveries"][0]["id"], max(0, int(deadline - time.monotonic())))
    return claim_answer(agent, result["seq"], info)


def current(db, target, generation):
    """Only the current, open pairing may take over the stop hook."""
    row = db.execute(
        """SELECT b.topic FROM cursor_standby b JOIN discussions c USING(topic)
        JOIN agents a ON a.name=b.sender AND a.generation=b.source_version
        WHERE b.target=? AND b.generation=? AND c.closed IS NULL AND b.expires>?""",
        (target, generation, time.time()),
    ).fetchone()
    return _info(db, row["topic"]) if row else None


def last_inactive(db, target, generation):
    """Explain why a paired Cursor has no live subscription, without inspecting any reply text."""
    row = db.execute(
        """SELECT topic FROM cursor_standby WHERE target=? AND generation=?
           ORDER BY rowid DESC LIMIT 1""",
        (target, generation),
    ).fetchone()
    if row:
        info = _info(db, row["topic"])
        return {k: info[k] for k in ("topic", "sender", "state", "expires")}


def check_request(db, agent, topic, targets, kind):
    if not db.execute("SELECT 1 FROM cursor_standby WHERE topic=?", (topic,)).fetchone():
        return
    b = _info(db, topic)
    require(
        kind == "request" and agent.name in b["senders"] and targets == [b["target"]],
        "Standby allows only the paired sender's discussion requests",
    )
    require(b["state"] == "ready", "Standby is " + b["state"] + ". No message queued")
    require(not _busy(db, b["target"], b["generation"]), "Resolve the outstanding delivery before sending")


def observe(agent, event, data):
    """Only called by the hook after exact chat, workspace and generation checks."""
    if event not in ("beforeSubmitPrompt", "afterAgentResponse", "stop"):
        return
    with agent.tx() as db:
        row = current(db, agent.name, agent.version)
        if not row:
            return
        topic = row["topic"]
        if event == "stop" and data.get("status") == "completed" and row["mode"] == "hook" and row["waiters"]:
            # A duplicate stop cannot replace the waiter owned by the first callback.
            return
        if event != "stop":
            db.execute(
                """DELETE FROM cursor_waiters WHERE topic=?
                        AND EXISTS(SELECT 1 FROM cursor_holds WHERE topic=?)""",
                (topic, topic),
            )
        if event == "stop" and data.get("status") != "completed":
            db.execute(
                "UPDATE discussions SET closed=?,conclusion='Cursor turn interrupted' WHERE topic=?",
                (time.time(), topic),
            )
            agent._stop(db, "topic", topic)
        db.execute(
            "UPDATE cursor_standby SET idle_since=? WHERE topic=?",
            (time.time() if event == "stop" and data.get("status") == "completed" else None, topic),
        )


def _busy(db, name, version):
    return db.execute(
        """SELECT 1 FROM deliveries WHERE target=? AND generation=? AND needs_reply=1
                       AND state IN ('reserved','received','stopping') LIMIT 1""",
        (name, version),
    ).fetchone()


def _try_signal(db, agent, topic, token):
    info = _info(db, topic)
    if info["state"] != "queued" or info["idle_since"] is None or time.time() - info["idle_since"] < QUIET:
        return False
    if _busy(db, agent.name, agent.version):
        return False
    now = time.time()
    require(
        db.execute(
            "DELETE FROM cursor_waiters WHERE topic=? AND token=? AND heartbeat>=?",
            (topic, token, now - GRACE),
        ).rowcount,
        "Waiter lease lost",
    )
    db.execute(
        "INSERT INTO cursor_signals VALUES(?,?,?,?)", (info["latest"]["id"], topic, now, info["idle_since"])
    )
    return True


def wait(agent, topic, *, hook=False):
    """Wait inside the paired stop hook, or in an opt-in terminal task. Never print peer data."""
    token = uid()
    now = time.time()
    with agent.tx() as db:
        info = _info(db, topic)
        require(agent.binding["client"] == "cursor" and info["target"] == agent.name, "Wrong standby target")
        require((info["mode"] == "hook") == hook, "Wrong standby mode")
        require(info["state"] not in ("revoked", "expired", "closed", "complete"), "Standby inactive")
        db.execute("DELETE FROM cursor_waiters WHERE topic=? AND heartbeat<?", (topic, now - GRACE))
        require(
            info["waiters"] < min(1 if hook else MAX_WAITERS, info["budget"] - info["sent"]),
            "Standby listener capacity reached",
        )
        db.execute("INSERT INTO cursor_waiters VALUES(?,?,?)", (token, topic, now))
    until = time.monotonic() + min(info["window_seconds"] or 86400, info["expires"] - now)
    observed_idle = info["idle_since"]
    beat = time.monotonic() + 2
    outcome = "interrupted"
    try:
        agent.store.record(agent.binding, "cursor-standby", "wait", "started")
        while time.monotonic() < until:
            with agent.tx(False) as db:
                info = _info(db, topic)
            if hook and info["idle_since"] != observed_idle:
                outcome = "superseded"
                return {"status": outcome}
            if info["state"] in ("closed", "revoked", "expired", "complete"):
                outcome = info["state"]
                return {"status": outcome}
            if time.monotonic() >= beat or info["state"] == "queued":
                with agent.tx() as db:
                    if time.monotonic() >= beat:
                        require(
                            db.execute(
                                "UPDATE cursor_waiters SET heartbeat=? WHERE token=?", (time.time(), token)
                            ).rowcount,
                            "Waiter lease lost",
                        )
                        beat = time.monotonic() + 2
                    if info["state"] == "queued" and _try_signal(db, agent, topic, token):
                        outcome = "signaled"
                        return {
                            "status": outcome,
                            "note": "AgentRoom pending. Finish this turn for the paired stop hook.",
                        }
            time.sleep(0.45)
        outcome = "expired" if time.time() >= info["expires"] else "window_ended"
        return {"status": outcome}
    finally:
        with agent.store.tx() as db:
            db.execute("DELETE FROM cursor_waiters WHERE token=?", (token,))
        agent.store.record(agent.binding, "cursor-standby", "wait", outcome)


def on_stop(agent, loop):
    """Return (is managed, topic to dispatch or None) for a completed native turn."""
    with agent.tx(False) as db:
        info = current(db, agent.name, agent.version)
        if not info:
            return False, None
        topic = info["topic"]
    if info["mode"] == "terminal":
        return True, topic if info["state"] == "signaled" else None
    if loop >= info["budget"] or info["state"] != "waiting_for_listener":
        return True, None
    result = wait(agent, topic, hook=True)
    return True, topic if result["status"] == "signaled" else None


def stop(agent, topic):
    info = status(agent, topic)
    require(info["target"] == agent.name and info["generation"] == agent.version, "Wrong standby target")
    sender = agent.store.agent(info["sender"], info["source_version"])
    return sender.close_discussion(topic, "Standby stopped by operator")
