"""Lightweight, directed discussions over existing original-chat deliveries."""

import sqlite3
import subprocess
import time

from . import alerts, background, chats, dialogue, native
from .room import content
from .store import ACTIVE, identifier, one, require, uid


def _tables(db):
    # Opt-in only. A 0.7 project needs no migration when opening the new skill.
    db.execute("""CREATE TABLE IF NOT EXISTS discussion_rounds(
        id INTEGER PRIMARY KEY, sender TEXT, generation INTEGER, topic TEXT, request_key TEXT,
        body TEXT, created REAL, UNIQUE(sender,generation,request_key))""")
    db.execute("""CREATE TABLE IF NOT EXISTS discussion_peers(
        turn INTEGER REFERENCES discussion_rounds, name TEXT, generation INTEGER,
        delivery TEXT UNIQUE REFERENCES deliveries, blocked TEXT, dispatch TEXT,
        PRIMARY KEY(turn,name))""")
    db.execute("""CREATE INDEX IF NOT EXISTS topic_history
        ON discussion_rounds(sender,generation,topic,id)""")
    dialogue.tables(db)
    alerts.tables(db)


def _title(topic):
    require(
        isinstance(topic, str) and 1 <= len(topic) <= 80 and topic == topic.strip() and topic.isprintable(),
        "Use a single-line topic of 1..80 printable characters",
    )
    return topic


def _enqueue(channel, db, target, topic, body):
    """Use a stable private transport topic per pair. Cursor keeps its own standby topic."""
    actor = channel.agent
    prior = db.execute(
        """SELECT p.generation, m.topic, m.round FROM discussion_rounds r
           JOIN discussion_peers p ON p.turn=r.id LEFT JOIN deliveries d ON d.id=p.delivery
           LEFT JOIN messages m ON m.seq=d.seq
           WHERE r.sender=? AND r.generation=? AND r.topic=? AND p.name=?
           ORDER BY (p.delivery IS NULL),r.id DESC LIMIT 1""",
        (actor.name, actor.version, topic, target.name),
    ).fetchone()
    require(
        not prior or prior["generation"] == target.version, "A participant was re-paired. Start a new topic"
    )
    client = target.binding["client"]
    needs_worker = client in ("antigravity", "codex")
    if needs_worker:
        # A killed launcher may leave a row before the native adapter reserves it.
        # Retire only definitely unattempted jobs. Reserved deliveries remain protected.
        db.execute(
            """UPDATE deliveries SET state='cancelled', detail='Worker expired'
               WHERE target=? AND generation=? AND state='queued' AND attempts=0 AND id IN (
                 SELECT p.delivery FROM discussion_peers p JOIN discussion_rounds r ON r.id=p.turn
                 WHERE p.name=? AND p.generation=? AND p.dispatch IN ('starting','running')
                 AND r.created<?)""",
            (target.name, target.version, target.name, target.version, time.time() - 90),
        )
    if (needs_worker or client == "cursor") and db.execute(
        """SELECT 1 FROM deliveries WHERE target=? AND generation=? AND needs_reply=1
           AND state IN ('queued','reserved','received','stopping') LIMIT 1""",
        (target.name, target.version),
    ).fetchone():
        return None, "busy", None
    thread = prior["topic"] if prior else None
    number = prior["round"] + 1 if thread else 1
    # The user-visible topic travels as data, never as a native routing instruction.
    if needs_worker or client == "cursor":
        body = f"[讨论][{topic}]\n{body}"
    row = channel._enqueue(db, target, body, "round-" + uid(), topic=thread, number=number)
    if "delivery" not in row:
        return None, row["state"], None
    return row["delivery"], None, "starting" if needs_worker else None


def post(channel, topic, targets, body, key, wait, *, answer_to=None, kind="ask", notify="off", wake=False):
    actor = channel.agent
    _title(topic)
    content(body)
    identifier(key)
    chats._wait(wait)
    dialogue.options(kind, answer_to, 0, notify, wake)
    require(not wake or actor.binding["client"] == "codex", "Use updates instead of native wake on this host")
    if answer_to is not None:
        identifier(answer_to)
    require(isinstance(targets, list) and 1 <= len(targets) <= 8, "Specify 1..8 peers")
    names = sorted(identifier(name) for name in targets)
    require(len(set(names)) == len(names), "Duplicate target")
    peers = [channel._target(name, None) for name in names]
    jobs = []
    callback = None
    with actor.tx() as db:
        _tables(db)
        for peer in peers:
            one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", peer.name, peer.version)
        row = db.execute(
            "SELECT * FROM discussion_rounds WHERE sender=? AND generation=? AND request_key=?",
            (actor.name, actor.version, key),
        ).fetchone()
        if row:
            dialogue.validate_retry(db, row["id"], kind, answer_to, notify, wake)
            previous = db.execute(
                "SELECT name,generation FROM discussion_peers WHERE turn=? ORDER BY name", (row["id"],)
            )
            require(
                (topic, body) == (row["topic"], row["body"])
                and [tuple(p) for p in previous] == [(p.name, p.version) for p in peers],
                "Key reused for another discussion or pairing",
            )
        else:
            depth, outgoing = 0, body
            if answer_to:
                depth, outgoing = dialogue.followup(db, actor, topic, peers, answer_to, body)
            turn = db.execute(
                """INSERT INTO discussion_rounds(sender,generation,topic,request_key,body,created)
                   VALUES(?,?,?,?,?,?)""",
                (actor.name, actor.version, topic, key, body, time.time()),
            ).lastrowid
            db.execute(
                "INSERT INTO discussion_options VALUES(?,?,?,?,?,?)",
                (turn, *dialogue.options(kind, answer_to, depth, notify, wake)),
            )
            for peer in peers:
                delivery, blocked, job = _enqueue(channel, db, peer, topic, outgoing)
                db.execute(
                    "INSERT INTO discussion_peers VALUES(?,?,?,?,?,?)",
                    (turn, peer.name, peer.version, delivery, blocked, job),
                )
                if job:
                    jobs.append(delivery)
            callback = alerts.record(db, turn)

    # Only the creator can launch. No transport, sleep or subprocess runs under a database lock.
    alerts.publish(actor.store, callback)
    for delivery in jobs:
        try:
            chats._launch(actor.store, "discussion-" + delivery)
        except OSError:
            _failed(actor.store, delivery, "starting")
    return read(actor, topic, key, wait)


def _failed(store, delivery, phase):
    callback = None
    with store.tx() as db:
        if db.execute(
            "UPDATE discussion_peers SET dispatch='uncertain' WHERE delivery=? AND dispatch=?",
            (delivery, phase),
        ).rowcount:
            # Do not leave a never-attempted native question available for later pickup.
            db.execute(
                """UPDATE deliveries SET state='cancelled', detail='Worker unavailable'
                          WHERE id=? AND state='queued' AND attempts=0""",
                (delivery,),
            )
            callback = alerts.record(
                db, one(db, "SELECT turn FROM discussion_peers WHERE delivery=?", delivery)["turn"]
            )
    alerts.publish(store, callback)


def dispatch(store, delivery):
    """One bounded native wake. Replays, stale jobs and revoked pairings cannot dispatch."""
    with store.tx() as db:
        row = db.execute(
            """SELECT p.name,p.generation,r.created FROM discussion_peers p
               JOIN discussion_rounds r ON r.id=p.turn JOIN deliveries d ON d.id=p.delivery
               JOIN agents a ON a.name=r.sender AND a.generation=r.generation
               JOIN agents b ON b.name=p.name AND b.generation=p.generation
               WHERE p.delivery=? AND p.dispatch='starting' AND d.state='queued'
                 AND d.target=p.name AND d.generation=p.generation
                 AND b.client IN ('codex','antigravity')""",
            (delivery,),
        ).fetchone()
        if not row:
            return
        db.execute("UPDATE discussion_peers SET dispatch='running' WHERE delivery=?", (delivery,))
    try:
        require(time.time() - row["created"] < 30, "Stale worker")
        peer = store.agent(row["name"], row["generation"])
        result = background.wake(peer, delivery, 0, temporary_sidecar=peer.binding["client"] == "antigravity")
        if result["attempt"] == "blocked":
            _failed(store, delivery, "running")
            return
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError):
        # An exception after reservation does not prove the host did not receive the message.
        _failed(store, delivery, "running")
        return
    with store.tx() as db:
        db.execute("UPDATE discussion_peers SET dispatch=? WHERE delivery=?", (result["attempt"], delivery))
        callback = alerts.record(
            db, one(db, "SELECT turn FROM discussion_peers WHERE delivery=?", delivery)["turn"]
        )
    alerts.publish(store, callback)


# A sender sees all paths for its question. A recipient sees only its own accepted path.
_VISIBLE = """
    FROM discussion_rounds r JOIN discussion_peers p ON p.turn=r.id
    LEFT JOIN deliveries d ON d.id=p.delivery
    LEFT JOIN deliveries a ON a.seq=d.answer AND a.target=r.sender AND a.generation=r.generation
    LEFT JOIN messages m ON m.seq=d.seq
    LEFT JOIN agents b ON b.name=d.target AND b.generation=d.generation
    LEFT JOIN messages reply ON reply.seq=d.answer AND reply.parent=d.seq AND reply.kind='reply'
        AND reply.sender=p.name AND reply.generation=p.generation
    WHERE ((r.sender=:me AND r.generation=:version)
       OR (p.name=:me AND p.generation=:version AND d.accepted IS NOT NULL))
"""


def _list(db, params):
    # A topic can still need a decision after its incoming reply has been shown.
    attention = "0"
    if dialogue.exists(db):
        attention = """SUM(CASE WHEN r.sender=:me AND d.state='replied'
            AND EXISTS (SELECT 1 FROM discussion_reports s WHERE s.delivery=p.delivery
                        AND s.kind IN ('ask','blocked'))
            AND NOT EXISTS (SELECT 1 FROM discussion_options o JOIN discussion_peers child
                            ON child.turn=o.turn WHERE o.parent=p.delivery AND child.delivery IS NOT NULL)
            THEN 1 ELSE 0 END)"""
    rows = _query(
        db,
        f"""
        SELECT r.topic, MAX(r.id) AS latest, COUNT(DISTINCT r.id) AS rounds,
               SUM(CASE WHEN r.sender=:me AND d.state='replied' AND a.shown IS NULL THEN 1 ELSE 0 END)
                 AS unread,
               SUM(CASE WHEN d.state IN ('queued','reserved','received') THEN 1 ELSE 0 END) AS pending,
               COUNT(p.blocked) AS blocked, {attention} AS needs_input
        """
        + _VISIBLE
        + """
        GROUP BY r.topic HAVING (:before IS NULL OR MAX(r.id)<:before)
        ORDER BY latest DESC LIMIT :size""",
        params,
    )
    more = len(rows) == params["size"]
    if more:
        rows.pop()
    return {"topics": rows, "next_before": rows[-1]["latest"] if more else None}


def _query(db, sql, params):
    return [dict(row) for row in db.execute(sql, params)]


def _snapshot(actor, params):
    with actor.tx(False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='discussion_rounds'").fetchone():
            require(params["key"] is None, "Unknown discussion key")
            return [] if params["topic"] is not None else {"topics": [], "next_before": None}
        if params["topic"] is None:
            return _list(db, params)
        return page_rows(db, params)


def page_rows(db, params):
    # Page whole rounds, never a subset of a round's targets.
    rows = _query(
        db,
        """
            WITH visible AS (SELECT r.id """
        + _VISIBLE
        + """
              AND (:topic IS NULL OR r.topic=:topic) AND (:before IS NULL OR r.id<:before)
              AND (:key IS NULL OR (r.sender=:me AND r.generation=:version AND r.request_key=:key))
              GROUP BY r.id ORDER BY r.id DESC LIMIT :size)
            SELECT r.id,r.sender,r.topic,r.request_key AS key,r.body,r.created,
                   p.name AS target,p.generation,p.blocked,p.delivery,p.dispatch,d.state,d.seq,d.answer AS answer_seq,
                   b.name IS NOT NULL AS paired,
                   a.id AS reply_delivery,a.accepted,a.shown,reply.body AS answer,reply.created AS replied_at,
                   CASE WHEN b.client='antigravity' AND r.sender=:me AND d.state IN ('reserved','received')
                        THEN m.topic END AS reconcile
            """
        + _VISIBLE
        + " AND r.id IN visible ORDER BY r.id DESC,p.name",
        params,
    )
    return dialogue.decorate(db, rows)


def _collect(actor, rows):
    rounds = {}
    for row in rows:
        options = row.get("options", {})
        turn = rounds.setdefault(
            row["id"],
            {
                **{k: row[k] for k in ("id", "topic", "sender", "body", "key", "created")},
                "results": [],
                "pending": [],
                "blocked": [],
                "needs_input": [],
                "kind": options.get("kind", "ask"),
                "answer_to": options.get("parent"),
                "depth": options.get("depth", 0),
                "notify": options.get("notify", "off"),
                "complete": True,
            },
        )
        name = row["target"]
        state = row["state"] or "blocked"
        result = {
            "target": name,
            "generation": row["generation"],
            "state": state,
            "confirmed": state == "replied",
        }
        if row["delivery"]:
            result["delivery"] = row["delivery"]
        if row.get("progress"):
            result["progress"] = row["progress"]
        if state == "replied":
            require(row["answer"] is not None and row["reply_delivery"], "Mismatched reply")
            if row.get("signal"):
                continued = row.get("continued_by")
                result.update(
                    kind=row["signal"],
                    state="continued" if continued else "needs_input",
                    confirmed=False,
                    question=row["question"],
                    continued_by=continued,
                    can_continue=bool(
                        row["sender"] == actor.name
                        and row["paired"]
                        and not continued
                        and turn["depth"] < dialogue.MAX_FOLLOWUPS
                    ),
                )
                turn["complete"] = False
                if not continued:
                    turn["needs_input"].append(name)
            else:
                result.update(kind="reply", answer=row["answer"])
            if row["sender"] == actor.name:
                result["reply_delivery"] = row["reply_delivery"]
                result["shown"] = row["shown"] is not None
        else:
            turn["complete"] = False
            if row["blocked"]:
                result.update(sent=False, reason=row["blocked"])
                turn["blocked"].append(name)
            if state in ACTIVE:
                turn["pending"].append(name)
            if row["dispatch"]:
                attempt = row["dispatch"]
                if attempt in ("starting", "running") and time.time() - row["created"] > 90:
                    attempt = "uncertain"
                result["dispatch"] = attempt
        turn["results"].append(result)
    return list(rounds.values())


def read(actor, topic=None, key=None, wait=0, limit=10, before=None):
    chats._wait(wait)
    require(type(limit) is int and 1 <= limit <= 20, "limit must be 1..20")
    require(before is None or (type(before) is int and before > 0), "Invalid before")
    require(not wait or key is not None, "Specify topic and key to wait")
    if topic is not None:
        _title(topic)
    if key is not None:
        identifier(key)
        require(topic and before is None, "Specify a topic and key without pagination")
    params = {
        "me": actor.name,
        "version": actor.version,
        "topic": topic,
        "key": key,
        "before": before,
        "size": limit + 1,
    }
    deadline = time.monotonic() + wait
    while True:
        rows = _snapshot(actor, params)
        if topic is None:
            return rows
        require(rows or key is None, "Unknown discussion key")
        more = len({row["id"] for row in rows}) > limit
        if more:
            rows = [row for row in rows if row["id"] != rows[-1]["id"]]
        app_topics = {row["reconcile"] for row in rows if row["reconcile"]}
        if app_topics:
            for label in app_topics:
                native.reconcile(actor, label)
            rows = _snapshot(actor, {**params, "size": limit})
        rounds = _collect(actor, rows)
        if (
            key is None
            or not rounds[0]["pending"]
            or rounds[0]["needs_input"]
            or time.monotonic() >= deadline
        ):
            break
        time.sleep(min(0.25, max(0, deadline - time.monotonic())))

    for row in rows:
        if row["sender"] == actor.name and row["state"] == "replied" and row["accepted"] is None:
            background.claim_answer(actor, row["seq"], {"confirmed": True, "answer_seq": row["answer_seq"]})
    if key is not None:
        return rounds[0]
    return {"topic": topic, "rounds": rounds, "next_before": rounds[-1]["id"] if more else None}
