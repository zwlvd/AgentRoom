"""Operations shared by CLI, MCP and native adapters. Never execute a message body."""

import json
import time
from contextlib import contextmanager

from .store import identifier, many, one, require, uid


def content(value):
    require(isinstance(value, str) and value.strip() and len(value) <= 20000, "Expected 1..20000 characters")
    return value


def peers(db):
    """Public routing metadata. Never expose chat identifiers or message bodies."""
    from .listener import active
    from .standby import current, last_inactive

    agents = many(
        db,
        """SELECT name,client,generation,model,effort,seen,
                  (SELECT count(*) FROM deliveries d WHERE d.target=a.name AND
                  d.generation=a.generation AND needs_reply=1 AND state IN ('reserved','received'))
                  AS outstanding FROM agents a ORDER BY name""",
    )
    for peer in agents:
        if peer["client"] == "cursor":
            peer["listener_active"] = active(db, peer["name"], peer["generation"])
            subscription = current(db, peer["name"], peer["generation"])
            if subscription:
                peer["listener_active"] |= subscription["waiters"] > 0
                peer["standby"] = {
                    k: subscription[k]
                    for k in (
                        "state",
                        "mode",
                        "topic",
                        "sender",
                        "senders",
                        "expires",
                        "budget",
                        "sent",
                        "remaining",
                    )
                }
            elif last := last_inactive(db, peer["name"], peer["generation"]):
                peer["last_standby"] = last
            peer["stop_armed"] = (
                db.execute(
                    "SELECT 1 FROM stop_windows WHERE agent=? AND generation=? AND expires>?",
                    (peer["name"], peer["generation"], time.time()),
                ).fetchone()
                is not None
            )
    return agents


class Agent:
    def __init__(self, store, binding):
        self.store = store
        self.binding = binding
        self.name, self.version = binding["name"], binding["generation"]

    @contextmanager
    def tx(self, write=True):
        with self.store.tx(write=write) as db:
            actor = one(db, "SELECT generation FROM agents WHERE name=?", self.name)
            require(actor["generation"] == self.version, "Expired binding")
            yield db

    def list_agents(self):
        """Start here for local collaboration. Check self, participants and Cursor standby readiness."""
        with self.tx(False) as db:
            agents = peers(db)
            return {"workspace": self.store.workspace, "self": self.name, "agents": agents}

    def _open(self, db, topic):
        r = one(db, "SELECT * FROM discussions WHERE topic=?", identifier(topic))
        require(r["closed"] is None, "Discussion closed")
        return r

    def standby_status(self, topic):
        """Check a Cursor standby topic. Only send when ready. A signal alone is not a reply."""
        from .standby import status

        return status(self, topic)

    def ask_cursor(self, topic, body, key, wait=45):
        """Send a discussion on an open standby, wait up to 60s and receive its answer. Retry with the same key."""
        from .standby import ask

        return ask(self, topic, body, key, wait)

    def _post(self, db, topic, targets, body, needs_reply, round, kind, parent=None, key=None, task=None):
        content(body)
        require(isinstance(targets, list) and 1 <= len(targets) <= 32, "Specify 1..32 recipients")
        require(type(round) is int and 1 <= round <= 1000, "Invalid round")
        require(type(needs_reply) is bool, "needs_reply must be boolean")
        targets = sorted({identifier(t) for t in targets})
        require(self.name not in targets, "Cannot send to self")
        if key is not None:
            identifier(key)
            prior = db.execute(
                """SELECT * FROM messages WHERE sender=? AND generation=? AND request_key=?""",
                (self.name, self.version, key),
            ).fetchone()
            if prior:
                old = self._sent(db, prior["seq"])
                require(
                    (prior["topic"], prior["body"], prior["round"], prior["kind"], prior["task"])
                    == (topic, body, round, kind, task)
                    and [(d["target"], d["needs_reply"]) for d in old["deliveries"]]
                    == [(t, needs_reply) for t in targets],
                    "Idempotency key already used with other arguments",
                )
                return old
        if kind not in ("reply", "late"):
            from .standby import check_request

            check_request(db, self, topic, targets, kind)
        seq = db.execute(
            """INSERT INTO messages(topic,sender,generation,body,round,parent,kind,created,
                         request_key,task) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (topic, self.name, self.version, body, round, parent, kind, time.time(), key, task),
        ).lastrowid
        for peer in targets:
            gen = one(db, "SELECT generation FROM agents WHERE name=?", peer)["generation"]
            db.execute(
                """INSERT INTO deliveries(id,seq,target,generation,needs_reply,state)
                          VALUES(?,?,?,?,?,?)""",
                (uid(), seq, peer, gen, needs_reply, "archived" if kind == "late" else "queued"),
            )
        return self._sent(db, seq)

    @staticmethod
    def _sent(db, seq):
        return {
            "seq": seq,
            "deliveries": many(db, "SELECT * FROM deliveries WHERE seq=? ORDER BY target", seq),
        }

    def send_message(self, topic, targets, body, needs_reply=True, round=1, key=None):
        """Start or continue a discussion. Reuse key on retries. Only requests trigger replies."""
        identifier(topic)
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO discussions(topic,owner) VALUES (?,?)", (topic, self.name))
            self._open(db, topic)
            return self._post(
                db, topic, targets, body, needs_reply, round, "request" if needs_reply else "note", key=key
            )

    def _pending(self, db, topic):
        return many(
            db,
            """SELECT d.id,d.target,d.state,d.detail,m.seq,m.topic FROM deliveries d
                    JOIN messages m ON m.seq=d.seq WHERE m.sender=? AND m.generation=? AND d.needs_reply=1
                    AND d.state IN ('queued','reserved','received') AND (? IS NULL OR m.topic=?) ORDER BY m.seq""",
            self.name,
            self.version,
            topic,
            topic,
        )

    def receive(self, topic=None, wait=0, replay=False, delivery=None):
        """Atomically claim unread items. Use replay to inspect received, unanswered requests after a restart."""
        require(type(wait) in (int, float) and 0 <= wait <= 60, "wait must be 0..60 seconds")
        until = time.monotonic() + wait
        from .native import reconcile

        while True:
            reconcile(self, topic)
            with self.tx() as db:
                rows = many(
                    db,
                    """SELECT m.*,d.id AS delivery,d.needs_reply,d.state AS previous FROM deliveries d
                           JOIN messages m ON m.seq=d.seq WHERE d.target=? AND d.generation=?
                           AND (d.needs_reply=0 OR NOT EXISTS (SELECT 1 FROM cursor_standby b WHERE b.topic=m.topic))
                           AND (d.state IN ('queued','reserved') OR (? AND d.state='received' AND d.needs_reply=1))
                           AND (? IS NULL OR m.topic=?) AND (? IS NULL OR d.id=?) ORDER BY m.seq LIMIT 50""",
                    self.name,
                    self.version,
                    replay,
                    topic,
                    topic,
                    delivery,
                    delivery,
                )
                if (
                    rows
                    and db.execute("SELECT 1 FROM sqlite_master WHERE name='discussion_rounds'").fetchone()
                ):
                    for row in rows:
                        label = db.execute(
                            """SELECT r.topic FROM discussion_peers p JOIN discussion_rounds r ON r.id=p.turn
                               JOIN deliveries d ON d.id=p.delivery WHERE d.seq=?""",
                            (row["parent"] or row["seq"],),
                        ).fetchone()
                        if label:
                            row["discussion"] = label["topic"]
                for row in rows:
                    db.execute(
                        """UPDATE deliveries SET state='received',accepted=COALESCE(accepted,?)
                               WHERE id=?""",
                        (time.time(), row["delivery"]),
                    )
                pending = self._pending(db, topic)
                closed = (
                    topic
                    and db.execute(
                        "SELECT 1 FROM discussions WHERE topic=? AND closed IS NOT NULL", (topic,)
                    ).fetchone()
                    is not None
                )
                if rows or closed or time.monotonic() >= until:
                    return {
                        "messages": rows,
                        "pending": pending,
                        "closed": bool(closed),
                        "cursor": rows[-1]["seq"] if rows else None,
                    }
            time.sleep(min(0.15, max(0, until - time.monotonic())))

    def acknowledge(self, delivery):
        """Mark a received item as shown in this client. Acknowledgement does not complete a task."""
        with self.tx() as db:
            d = one(
                db,
                "SELECT * FROM deliveries WHERE id=? AND target=? AND generation=?",
                delivery,
                self.name,
                self.version,
            )
            require(d["accepted"] is not None, "Not received")
            db.execute("UPDATE deliveries SET shown=COALESCE(shown,?) WHERE id=?", (time.time(), delivery))
            return {"first": d["shown"] is None}

    def confirm_stopped(self, delivery):
        """Only the assigned worker should confirm it reached a safe stop. Nothing is killed remotely."""
        with self.tx() as db:
            count = db.execute(
                """UPDATE deliveries SET state='stopped' WHERE id=? AND target=?
                             AND generation=? AND state='stopping'""",
                (delivery, self.name, self.version),
            ).rowcount
            require(count, "No stop pending for this delivery")
            return {"stopped": delivery}

    def reply(self, delivery, body):
        """Reply exactly once to a claimed delivery. Stopped requests only accept an archived late result."""
        from . import alerts, dialogue

        content(body)
        callback = None
        with self.tx() as db:
            d = one(
                db,
                """SELECT d.*,m.sender,m.topic,m.round,m.task FROM deliveries d
                    JOIN messages m ON m.seq=d.seq WHERE d.id=? AND target=? AND d.generation=?""",
                delivery,
                self.name,
                self.version,
            )
            require(d["needs_reply"], "This message requests no reply")
            if d["answer"]:
                require(
                    one(db, "SELECT body FROM messages WHERE seq=?", d["answer"])["body"] == body,
                    "A different result already exists",
                )
                return self._sent(db, d["answer"])
            require(
                d["state"] in ("received", "stopping", "stopped"),
                "Claim this delivery first or check binding",
            )
            late = d["state"] != "received"
            result = self._post(
                db,
                d["topic"],
                [d["sender"]],
                body,
                False,
                d["round"],
                "late" if late else "reply",
                d["seq"],
                task=d["task"],
            )
            db.execute(
                "UPDATE deliveries SET state=?, answer=? WHERE id=?",
                ("late" if late else "replied", result["seq"], delivery),
            )
            if not late:
                turn = dialogue.record(db, delivery, body)
                callback = alerts.record(db, turn)
        alerts.publish(self.store, callback)
        return result

    def get_history(self, topic, after=0, round=None, participant=None, seq=None, task=None, limit=100):
        """Read the shared timeline, including peer reviews. Reading history does not claim messages."""
        require(type(limit) is int and 1 <= limit <= 200, "limit must be 1..200")
        with self.tx(False) as db:
            discussion = one(db, "SELECT * FROM discussions WHERE topic=?", topic)
            rows = many(
                db,
                """SELECT * FROM messages m WHERE topic=? AND seq>?
                AND (? IS NULL OR round=?) AND (? IS NULL OR seq=?) AND (? IS NULL OR task=?)
                AND (? IS NULL OR sender=? OR EXISTS(SELECT 1 FROM deliveries d WHERE d.seq=m.seq AND d.target=?))
                ORDER BY seq LIMIT ?""",
                topic,
                after,
                round,
                round,
                seq,
                seq,
                task,
                task,
                participant,
                participant,
                participant,
                limit,
            )
            for m in rows:
                m["deliveries"] = self._sent(db, m["seq"])["deliveries"]
            return {
                "discussion": discussion,
                "messages": rows,
                "cursor": rows[-1]["seq"] if rows else after,
                "tasks": many(db, "SELECT * FROM tasks WHERE topic=?", topic),
                "claims": many(
                    db,
                    """SELECT l.* FROM leases l JOIN tasks t ON t.id=l.task
                                       WHERE t.topic=? AND expires>?""",
                    topic,
                    time.time(),
                ),
            }

    def assign_task(self, topic, assignee, body, scope, depends=None, deadline=None):
        """Discussion owner assigns work, with explicit relative file paths and optional prerequisite task IDs."""
        require(isinstance(scope, list) and 0 < len(scope) <= 100, "List the files to be edited")
        paths = sorted({self.store.file(p)[0] for p in scope})
        require(depends is None or isinstance(depends, list), "Expected a list of dependencies")
        require(
            deadline is None or (type(deadline) in (float, int) and deadline > time.time()),
            "Invalid deadline",
        )
        with self.tx() as db:
            require(self._open(db, topic)["owner"] == self.name, "Owner only")
            for dep in depends or []:
                one(db, "SELECT id FROM tasks WHERE id=? AND topic=?", dep, topic)
            gen = one(db, "SELECT generation FROM agents WHERE name=?", assignee)["generation"]
            task = uid()
            db.execute(
                "INSERT INTO tasks VALUES (?,?,?,?,?,?,'pending',NULL,?,?)",
                (
                    task,
                    topic,
                    assignee,
                    gen,
                    json.dumps(paths),
                    json.dumps(depends or []),
                    deadline,
                    time.time(),
                ),
            )
            result = self._post(db, topic, [assignee], body, True, 1, "task", task=task)
            return {"task": task, **result}

    def _task(self, db, task):
        t = one(
            db,
            "SELECT * FROM tasks WHERE id=? AND assignee=? AND generation=?",
            task,
            self.name,
            self.version,
        )
        self._open(db, t["topic"])
        require(t["deadline"] is None or time.time() < t["deadline"], "Task expired")
        return t

    def update_task(self, task, status, evidence=None):
        """Worker: running, blocked, review with evidence. Owner: done after checking evidence, or cancelled."""
        with self.tx() as db:
            t = one(db, "SELECT * FROM tasks WHERE id=?", task)
            owner = self._open(db, t["topic"])["owner"]
            if status in ("done", "cancelled"):
                require(owner == self.name, "Owner only")
                require(
                    t["status"] not in ("done", "cancelled")
                    and (status == "cancelled" or t["status"] == "review"),
                    "Task not ready",
                )
            else:
                t = self._task(db, task)
                require(
                    status in ("running", "blocked", "review")
                    and t["status"] in ("pending", "running", "blocked"),
                    "Invalid transition",
                )
                if status == "review":
                    require(t["status"] == "running" and evidence, "Run and attach test evidence first")
                if status == "running":
                    for dep in json.loads(t["depends"]):
                        require(
                            one(db, "SELECT status FROM tasks WHERE id=?", dep)["status"] == "done",
                            "Prerequisite unfinished",
                        )
            if evidence is not None:
                content(evidence)
            db.execute(
                "UPDATE tasks SET status=?,evidence=COALESCE(?,evidence),updated=? WHERE id=?",
                (status, evidence, time.time(), task),
            )
            if status != "running":
                db.execute("DELETE FROM leases WHERE task=?", (task,))
            if status == "cancelled":
                self._stop(db, "task", task)
            return one(db, "SELECT * FROM tasks WHERE id=?", task)

    def claim_file(self, task, path, ttl=600, expected=None):
        """Acquire or renew an advisory edit lease. Check returned fingerprint immediately before writing."""
        require(type(ttl) is int and 1 <= ttl <= 3600, "ttl must be 1..3600")
        with self.tx() as db:
            t = self._task(db, task)
            key, digest = self.store.file(path)
            require(t["status"] == "running" and key in json.loads(t["scope"]), "Not running or out of scope")
            old = db.execute("SELECT * FROM leases WHERE path=?", (key,)).fetchone()
            if old and old["expires"] > time.time() and old["task"] != task:
                return {"claimed": False, "conflict": dict(old)}
            if (old and old["task"] == task and old["baseline"] != digest and expected != digest) or (
                expected is not None and expected != digest
            ):
                return {"claimed": False, "changed": True, "current": digest}
            expires = time.time() + ttl
            db.execute(
                "INSERT OR REPLACE INTO leases VALUES (?,?,?,?,?,?)",
                (key, task, self.name, self.version, digest, expires),
            )
            return {"claimed": True, "baseline": digest, "expires": expires}

    def release_file(self, task, path):
        """Release only this worker's own edit lease."""
        key, digest = self.store.file(path)
        with self.tx() as db:
            count = db.execute(
                "DELETE FROM leases WHERE task=? AND path=? AND holder=? AND generation=?",
                (task, key, self.name, self.version),
            ).rowcount
            return {"released": bool(count), "current": digest}

    @staticmethod
    def _stop(db, field, value):
        db.execute(
            f"""UPDATE deliveries SET state=CASE WHEN state='queued' THEN 'cancelled' ELSE 'stopping' END
                       WHERE needs_reply=1 AND state IN ('queued','reserved','received')
                       AND seq IN (SELECT seq FROM messages WHERE {field}=?)""",
            (value,),
        )

    def close_discussion(self, topic, conclusion):
        """Owner stops dispatch. Workers must check before side effects. In-flight results are archived."""
        with self.tx() as db:
            require(self._open(db, topic)["owner"] == self.name, "Owner only")
            db.execute(
                "UPDATE discussions SET conclusion=?,closed=? WHERE topic=?",
                (content(conclusion), time.time(), topic),
            )
            self._stop(db, "topic", topic)
            db.execute(
                """UPDATE tasks SET status='cancelled' WHERE topic=? AND status IN
                       ('pending','running','blocked','review')""",
                (topic,),
            )
            db.execute("DELETE FROM leases WHERE task IN (SELECT id FROM tasks WHERE topic=?)", (topic,))
            return {
                "closed": topic,
                "in_flight": many(
                    db,
                    """SELECT d.id,d.target FROM deliveries d
                JOIN messages m ON d.seq=m.seq WHERE m.topic=? AND state='stopping'""",
                    topic,
                ),
            }
