"""Headless delivery and read-back. Never falls back to foreground input."""

import time

from . import native
from .store import one, require


def status(agent, delivery):
    with agent.tx(False) as db:
        return one(
            db,
            """SELECT m.topic,m.sender,m.generation AS source_version,d.state,d.needs_reply,
                    d.detail,d.attempts,d.answer,r.body FROM deliveries d JOIN messages m ON m.seq=d.seq
                    LEFT JOIN messages r ON r.seq=d.answer
                    WHERE d.target=? AND d.generation=? AND d.id=?""",
            agent.name,
            agent.version,
            delivery,
        )


def wake(agent, delivery, wait=30, temporary_sidecar=False):
    require(type(wait) is int and 0 <= wait <= 300, "wait must be 0..300 seconds")
    client = agent.binding["client"]
    require(not temporary_sidecar or client == "antigravity", "Temporary Sidecar is only for Antigravity")
    current = status(agent, delivery)
    require(current["needs_reply"], "Only requests can wake a participant")
    result = {"target": agent.name, "delivery": delivery, "attempt": "already_tracked"}
    if current["state"] == "queued":
        if temporary_sidecar:
            from .sidecar import host_once

            outcome = host_once(agent, delivery)
        elif client in ("antigravity", "codex"):
            outcome = native.dispatch(agent, delivery, "native")
        elif client == "cursor":
            from .listener import active
            from .standby import current as subscription

            with agent.tx(False) as db:
                listening = active(db, agent.name, agent.version)
                sub = subscription(db, agent.name, agent.version)
            outcome = {
                "status": "waiting_for_listener" if listening else "waiting_for_client",
                "reason": "A one-shot listener was observed. Waiting for a paired reply."
                if listening
                else "No verified idle API for this local chat. Awaiting its bound hook or MCP receive.",
            }
            if sub and sub["topic"] == current["topic"]:
                outcome = {
                    "status": "waiting_for_standby",
                    "reason": "Waiting for the paired stop hook and matching answer.",
                }
            agent.store.record(agent.binding, "background", "wake", outcome["status"])
        else:
            outcome = {"status": "waiting_for_client", "reason": "Awaiting a running worker or MCP receive."}
        result["attempt"] = outcome.get("status") if outcome else "not_queued"
        if outcome and outcome.get("reason"):
            result["reason"] = outcome["reason"]
    until = time.monotonic() + wait
    while True:
        current = status(agent, delivery)
        if current["state"] in ("reserved", "received") and client == "antigravity":
            source = agent.store.agent(current["sender"], current["source_version"])
            native.reconcile(source, current["topic"])
            current = status(agent, delivery)
        if (
            current["state"] not in ("queued", "reserved", "received")
            or time.monotonic() >= until
            or result["attempt"] == "blocked"
        ):
            return {
                **result,
                "state": current["state"],
                "attempts": current["attempts"],
                "confirmed": current["state"] == "replied",
                "answer_seq": current["answer"],
                "answer": current["body"],
            }
        time.sleep(min(0.35, max(0, until - time.monotonic())))
