"""Directed clarification chains and quiet progress on top of one-reply deliveries."""

import time

from .room import content
from .store import identifier, one, require

MAX_FOLLOWUPS = 3
POLICIES = ("off", "first", "all", "attention")
MARKERS = {"[ASK] ": "ask", "[BLOCKED] ": "blocked"}


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='discussion_options'").fetchone() is not None


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS discussion_options(
        turn INTEGER PRIMARY KEY REFERENCES discussion_rounds, kind TEXT, parent TEXT,
        depth INTEGER, notify TEXT, wake INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS discussion_reports(
        id INTEGER PRIMARY KEY, delivery TEXT REFERENCES deliveries, kind TEXT,
        body TEXT, created REAL, UNIQUE(delivery,kind,body))""")
    db.execute("""CREATE INDEX IF NOT EXISTS linked_questions ON discussion_options(parent)""")


def options(kind, parent, depth, notify, wake):
    require(kind in ("ask", "handoff"), "Invalid discussion type")
    require(not parent or kind == "ask", "A handoff must start a separate round")
    require(notify in POLICIES, "notify must be off, first, all or attention")
    require(type(wake) is bool and (not wake or notify != "off"), "Choose a notification policy first")
    return kind, parent, depth, notify, int(wake)


def validate_retry(db, turn, kind, parent, notify, wake):
    old = db.execute(
        "SELECT kind,parent,notify,wake FROM discussion_options WHERE turn=?", (turn,)
    ).fetchone()
    expected = tuple(old) if old else ("ask", None, "off", 0)
    require(expected == (kind, parent, notify, int(wake)), "Key reused with different discussion options")


def followup(db, actor, topic, peers, delivery, body):
    require(len(peers) == 1, "Answer just the peer that asked")
    peer = peers[0]
    query = """
        SELECT r.body AS original, s.body, o.depth, o.parent
        FROM discussion_peers p JOIN discussion_rounds r ON r.id=p.turn
        JOIN discussion_options o ON o.turn=r.id
        JOIN discussion_reports s ON s.delivery=p.delivery
        JOIN deliveries d ON d.id=p.delivery
        WHERE p.delivery=? AND r.sender=? AND r.generation=? AND r.topic=?
          AND p.name=? AND p.generation=? AND s.kind IN ('ask','blocked') AND d.state='replied'
        """
    scope = actor.name, actor.version, topic, peer.name, peer.version
    q = one(db, query, identifier(delivery), *scope)
    require(q["depth"] < MAX_FOLLOWUPS, "Clarification limit reached. Report the open issue.")
    require(
        not db.execute(
            """SELECT 1 FROM discussion_options o JOIN discussion_peers p ON p.turn=o.turn
           WHERE o.parent=? AND p.delivery IS NOT NULL""",
            (delivery,),
        ).fetchone(),
        "Already continued. Check the existing round",
    )
    # A mailbox reader can be a fresh process with no memory of previous turns.
    # Fetch only ancestors on this same path, never a topic-wide transcript.
    chain = [q]
    for _ in range(q["depth"]):
        chain.append(one(db, query, chain[-1]["parent"], *scope))
    parts = [f"最初问题（节选）\n{chain[-1]['original'][:900]}"]
    for previous, supplement in zip(reversed(chain[1:]), reversed(chain[:-1])):
        parts.append(f"此前确认（节选）\n{previous['body'][:300]}\n{supplement['original'][:400]}")
    parts.extend([f"对方待确认（节选）\n{q['body'][:700]}", f"本轮补充\n{body}\n请根据补充继续原问题。"])
    return q["depth"] + 1, content("\n".join(parts))


def record(db, delivery, body):
    """Only recognize explicit response markers on tagged discussions, never on v0.7 messages."""
    if not exists(db):
        return None
    path = db.execute(
        "SELECT turn FROM discussion_peers JOIN discussion_options USING(turn) WHERE delivery=?",
        (delivery,),
    ).fetchone()
    if not path:
        return None
    for prefix, kind in MARKERS.items():
        if body.startswith(prefix) and body[len(prefix) :].strip():
            db.execute(
                "INSERT INTO discussion_reports(delivery,kind,body,created) VALUES(?,?,?,?)",
                (delivery, kind, body[len(prefix) :].strip(), time.time()),
            )
            break
    return path["turn"]


def report(actor, delivery, kind, body):
    """Post quiet progress or end this turn with a question, blocker or final reply."""
    identifier(delivery)
    content(body)
    require(kind in ("ask", "blocked", "reply", "progress"), "Expected ask, blocked, progress or reply")
    with actor.tx() as db:
        require(exists(db), "No discussion")
        row = one(
            db,
            """SELECT d.state FROM discussion_peers p JOIN deliveries d ON d.id=p.delivery
                    WHERE p.delivery=? AND p.name=? AND p.generation=?""",
            delivery,
            actor.name,
            actor.version,
        )
        if kind == "progress":
            require(row["state"] == "received", "Only a claimed, open question can report progress")
            require(len(body) <= 500, "Use at most 500 characters for a progress update")
            changed = db.execute(
                """INSERT OR IGNORE INTO discussion_reports(delivery,kind,body,created)
                   VALUES(?,'progress',?,?)""",
                (delivery, body, time.time()),
            ).rowcount
            return {"kind": kind, "saved": bool(changed), "silent": True}
    if kind == "reply":
        require(not body.startswith(tuple(MARKERS)), "Use the matching report kind for a reserved prefix")
    prefix = next((k for k, v in MARKERS.items() if v == kind), "")
    return {"kind": kind, **actor.reply(delivery, prefix + body)}


def decorate(db, rows):
    """Only attach information to paths already selected by the caller's visibility check."""
    if not rows or not exists(db):
        return rows
    by_id = {row["delivery"]: row for row in rows if row["delivery"]}
    turns = {row["id"] for row in rows}
    marks = ",".join("?" for _ in turns)
    options_by_turn = {
        item["turn"]: dict(item)
        for item in db.execute(f"SELECT * FROM discussion_options WHERE turn IN ({marks})", tuple(turns))
    }
    for row in rows:
        row["options"] = options_by_turn.get(row["id"], {})
    if by_id:
        marks = ",".join("?" for _ in by_id)
        for note in db.execute(
            f"""SELECT delivery,kind,body,created FROM discussion_reports
                WHERE delivery IN ({marks}) ORDER BY id""",
            tuple(by_id),
        ):
            row = by_id[note["delivery"]]
            if note["kind"] == "progress":
                row["progress"] = {"body": note["body"], "created": note["created"]}
            else:
                row["signal"] = note["kind"]
                row["question"] = note["body"]
        for child in db.execute(
            f"""SELECT o.parent, r.request_key FROM discussion_options o
                JOIN discussion_peers p ON p.turn=o.turn JOIN discussion_rounds r ON r.id=o.turn
                WHERE o.parent IN ({marks}) AND p.delivery IS NOT NULL""",
            tuple(by_id),
        ):
            by_id[child["parent"]]["continued_by"] = child["request_key"]
    return rows
