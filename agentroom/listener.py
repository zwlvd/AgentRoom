"""Bounded waits at a paired Cursor stop hook or in a one-shot terminal task.

A terminal task must be started by the intended Agents Window conversation.
A task exit is a signal, never a receipt and never proof of a host wake.
"""

import time

from .store import require, uid

GRACE = 8


def active(db, name, version):
    now = time.time()
    return (
        db.execute(
            """SELECT 1 FROM listeners WHERE agent=? AND generation=?
                     AND expires>? AND heartbeat BETWEEN ? AND ?""",
            (name, version, now, now - GRACE, now + GRACE),
        ).fetchone()
        is not None
    )


def arm(agent, seconds=4, ttl=120):
    """Opt in to a short wait at the next normal stop of this conversation only."""
    require(agent.binding["client"] == "cursor", "Cursor binding required")
    require(type(seconds) is int and 1 <= seconds <= 30, "seconds must be 1..30")
    require(type(ttl) is int and 1 <= ttl <= 600, "ttl must be 1..600")
    with agent.tx() as db:
        require(not active(db, agent.name, agent.version), "A listener is already active")
        db.execute(
            "INSERT OR REPLACE INTO stop_windows VALUES(?,?,?,?)",
            (agent.name, agent.version, time.time() + ttl, seconds),
        )
    agent.store.record(agent.binding, "cursor-stop", "arm", "pending")
    return {"on": "next_completed_stop", "seconds": seconds, "expires_in": ttl}


def on_stop(agent):
    with agent.tx() as db:
        request = db.execute(
            "SELECT seconds,expires FROM stop_windows WHERE agent=? AND generation=?",
            (agent.name, agent.version),
        ).fetchone()
        if not request:
            return
        db.execute("DELETE FROM stop_windows WHERE agent=?", (agent.name,))
        seconds = min(request["seconds"], int(request["expires"] - time.time()))
        if seconds < 1 or active(db, agent.name, agent.version):
            return
    listen(agent, seconds, transport="cursor-stop")


def listen(agent, timeout=300, *, transport="cursor-terminal"):
    require(agent.binding["client"] == "cursor", "Cursor binding required")
    require(type(timeout) is int and 1 <= timeout <= 3600, "timeout must be 1..3600 seconds")
    token = uid()
    until = time.monotonic() + timeout
    with agent.tx() as db:
        require(not active(db, agent.name, agent.version), "A listener is already active")
        now = time.time()
        db.execute(
            "INSERT OR REPLACE INTO listeners VALUES(?,?,?,?,?)",
            (agent.name, agent.version, token, now + timeout, now),
        )
    state = "interrupted"
    try:
        agent.store.record(agent.binding, transport, "listen", "started")
        next_beat = time.monotonic() + 2
        while time.monotonic() < until:
            beat = time.monotonic() >= next_beat
            with agent.tx(beat) as db:
                if beat:
                    count = db.execute(
                        "UPDATE listeners SET heartbeat=? WHERE agent=? AND token=?",
                        (time.time(), agent.name, token),
                    ).rowcount
                    require(count == 1, "Listener lease expired")
                    next_beat = time.monotonic() + 2
                # A wrong terminal or stale configuration must never see the request.
                waiting = db.execute(
                    """SELECT 1 FROM deliveries d JOIN messages m ON m.seq=d.seq
                        JOIN discussions c ON c.topic=m.topic
                        WHERE d.target=? AND d.generation=? AND d.state='queued' AND d.needs_reply=1
                        AND c.closed IS NULL AND m.kind='request' LIMIT 1""",
                    (agent.name, agent.version),
                ).fetchone()
            if waiting:
                state = "pending"
                return {
                    "status": state,
                    "note": "AgentRoom pending. Finish this turn. The paired stop hook will check the queue.",
                }
            time.sleep(min(0.35, max(0, until - time.monotonic())))
        state = "timeout"
        return {"status": state}
    finally:
        with agent.store.tx() as db:
            db.execute("DELETE FROM listeners WHERE agent=? AND token=?", (agent.name, token))
        agent.store.record(agent.binding, transport, "listen", state)
