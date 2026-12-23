"""Headless delivery and read-back. Never falls back to foreground input."""

import time

from . import native
from .store import identifier, one, require


def status(agent, delivery):
    with agent.tx(False) as db:
        return one(
            db,
            """SELECT m.topic,m.sender,m.kind,m.generation AS source_version,d.state,d.needs_reply,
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
    codex_reply = client == "codex" and current["kind"] == "request"
    require(current["needs_reply"], "Only requests can wake a participant")
    result = {"target": agent.name, "delivery": delivery, "attempt": "already_tracked"}
    if current["state"] == "queued":
        if temporary_sidecar:
            from .sidecar import host_once

            outcome = host_once(agent, delivery)
        elif client in ("antigravity", "codex"):
            outcome = (
                native.dispatch(agent, delivery, "native", resume=True)
                if codex_reply
                else native.dispatch(agent, delivery, "native")
            )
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
    if codex_reply and (
        current["state"] in ("queued", "reserved") or (current["state"] == "received" and current["attempts"])
    ):
        from .codex import follow

        follow(agent, delivery)
    return read_answer(agent, delivery, wait, result)


def read_answer(agent, delivery, wait, result=None):
    """Observe an existing delivery. Never invoke a transport, even for a queued request."""
    client = agent.binding["client"]
    if result is None:
        result = {"target": agent.name, "delivery": delivery, "attempt": "observed"}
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


def claim_answer(agent, seq, info):
    """Claim only the answer to this request, leaving unrelated incoming questions alone."""
    if info["confirmed"]:
        with agent.tx() as db:
            d = one(
                db,
                """SELECT d.id FROM deliveries d JOIN messages m ON m.seq=d.seq WHERE d.seq=?
                  AND d.target=? AND d.generation=? AND m.parent=? AND m.kind='reply'""",
                info["answer_seq"],
                agent.name,
                agent.version,
                seq,
            )
            db.execute(
                """UPDATE deliveries SET state='received',accepted=? WHERE id=? AND state='queued'""",
                (time.time(), d["id"]),
            )
            info["reply_delivery"] = d["id"]
    return info


def ask_native(sender, target, topic, body, key, wait, *, client):
    """Issue one discussion request to the explicitly configured native target. Reuse the same topic, key and body after a timeout."""

    require(
        sender.store.path == target.store.path
        and sender.name != target.name
        and target.binding["client"] == client
        and client in ("codex", "antigravity"),
        f"A separate paired {client} in this project is required",
    )
    require(type(wait) in (float, int) and 0 <= wait <= 60, "wait must be 0..60 seconds")
    identifier(topic)
    identifier(key)
    with sender.tx() as db:
        peer = one(db, "SELECT generation FROM agents WHERE name=?", target.name)
        require(peer["generation"] == target.version, "Expired target binding")
        if client == "codex" and sender.binding["client"] == "antigravity" and key == topic.lower():
            # An explicitly numbered question can be echoed with the label in its body
            # by one interface. Only accept the exact same question and request key.
            prior = db.execute(
                "SELECT body FROM messages WHERE sender=? AND generation=? AND topic=? AND request_key=?",
                (sender.name, sender.version, topic, key),
            ).fetchone()
            if prior and (prior["body"] == f"{topic} {body}" or body == f"{topic} {prior['body']}"):
                body = prior["body"]
        db.execute("INSERT OR IGNORE INTO discussions(topic,owner) VALUES (?,?)", (topic, sender.name))
        sender._open(db, topic)
        sent = sender._post(db, topic, [target.name], body, True, 1, "request", key=key)
        d = sent["deliveries"][0]
        require(d["generation"] == target.version, "This key belongs to a previous target binding")
    result = wake(target, d["id"], int(wait), temporary_sidecar=client == "antigravity")
    return claim_answer(sender, sent["seq"], result)
