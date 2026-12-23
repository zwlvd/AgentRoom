"""Topic isolation, late answers, replay behavior and native dispatch boundaries."""

import json
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from agentroom import background, chats, cli, mcp, native, topics
from agentroom.contact import Contact
from agentroom.store import RoomError, Store


class TopicTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "test room"
        project.mkdir()
        self.s = Store(project, project.parent / "state")
        for name in ("lead", "alpha", "beta", "other"):
            self.s.bind(name, "mcp")
        self.lead, self.a, self.b = map(self.s.agent, ("lead", "alpha", "beta"))
        self.c = Contact(self.lead)
        self.q = {"topic": "空值讨论", "body": "空列表怎么办？", "key": "q1", "targets": ["alpha", "beta"]}

    def bind(self, name, client):
        self.s.bind(name, client, str(uuid.uuid4()), str(uuid.uuid4()))
        return self.s.agent(name)

    def answer(self, who, answer):
        [msg] = [m for m in who.receive()["messages"] if m["needs_reply"]]
        who.reply(msg["delivery"], answer)
        return msg

    def test_empty_summary_leaves_legacy_room_alone(self):
        self.c.send("alpha", "legacy", "old", wait=0)
        self.answer(self.a, "legacy answer")
        self.assertEqual(self.c.discussion()["topics"], [])
        self.assertEqual(self.c.discussion("空值讨论")["rounds"], [])
        with self.s.tx(write=False) as db:
            self.assertFalse(
                db.execute("SELECT 1 FROM sqlite_master WHERE name='discussion_rounds'").fetchone()
            )
        self.c.discuss(**self.q)
        self.assertEqual(self.c.result("alpha", "old")["answer"], "legacy answer")
        self.assertNotIn("legacy", str(self.c.discussion("空值讨论")))

    def test_partial_then_late_answer_only_correct_receipts_claimed(self):
        sent = self.c.discuss(**self.q)
        self.assertEqual(sent["pending"], ["alpha", "beta"])
        self.assertFalse(sent["complete"])
        self.s.agent("other").send_message("unrelated", ["lead"], "noise")
        first = self.answer(self.b, "raise")
        self.assertEqual(first["delivery"], sent["results"][1]["delivery"])
        self.assertEqual(self.c.discussion()["topics"][0]["unread"], 1)
        # A summary neither reads message bodies nor claims a single receipt.
        with self.s.tx(write=False) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM deliveries WHERE target='lead' AND state='queued'"
                ).fetchone()[0],
                2,
            )
        partial = self.c.discussion("空值讨论", "q1", wait=0.01)
        self.assertEqual(partial["pending"], ["alpha"])
        self.assertFalse(partial["complete"])
        self.assertNotIn("answer", partial["results"][0])
        self.assertEqual(partial["results"][1]["answer"], "raise")
        self.assertEqual([m["body"] for m in self.lead.receive()["messages"]], ["noise"])
        self.assertTrue(self.lead.acknowledge(partial["results"][1]["reply_delivery"])["first"])
        self.answer(self.a, "none")
        finished = Contact(self.s.agent("lead")).discussion("空值讨论", "q1")
        self.assertTrue(finished["complete"])
        self.assertEqual([r["answer"] for r in finished["results"]], ["none", "raise"])
        self.assertEqual([r["shown"] for r in finished["results"]], [False, True])
        self.assertEqual(self.c.discussion()["topics"][0]["unread"], 1)
        self.assertEqual(self.lead.receive()["messages"], [])

    def test_directed_history_and_round_context_without_automatic_redistribution(self):
        self.c.discuss(**self.q)
        self.assertEqual(Contact(self.a).discussion()["topics"], [])
        one = self.answer(self.a, "A only")
        self.assertEqual(one["discussion"], "空值讨论")
        self.answer(self.b, "B only")
        self.c.discuss("空值讨论", ["alpha"], "如何测试？", "q2")
        two = self.answer(self.a, "test")
        self.assertEqual((one["topic"], 2), (two["topic"], two["round"]))
        self.assertEqual(two["body"], "如何测试？")
        self.assertFalse(self.b.receive()["messages"])
        self.assertEqual(Contact(self.s.agent("other")).discussion()["topics"], [])
        a_history = Contact(self.a).discussion("空值讨论")["rounds"]
        self.assertEqual([r["key"] for r in a_history], ["q2", "q1"])
        self.assertNotIn("B only", str(a_history))
        self.assertNotIn("reply_delivery", str(a_history))
        self.assertNotIn("如何测试", str(Contact(self.b).discussion("空值讨论")))
        with self.assertRaises(RoomError):
            Contact(self.a).discussion("空值讨论", "q1")
        # Peers can initiate the reverse direction under the same human-readable topic.
        Contact(self.b).discuss("空值讨论", ["lead"], "why?", "q1")
        self.answer(self.lead, "reply")
        self.assertEqual(Contact(self.b).discussion("空值讨论", "q1")["results"][0]["answer"], "reply")
        self.assertEqual(self.c.discussion("空值讨论", "q1")["sender"], "lead")
        self.assertEqual(len(self.c.discussion("空值讨论")["rounds"]), 3)

    def test_retries_in_parallel_and_argument_collisions(self):
        with ThreadPoolExecutor(6) as pool:
            rows = list(pool.map(lambda _: self.c.discuss(**self.q), range(8)))
        self.assertEqual(len({r["id"] for r in rows}), 1)
        again = self.c.discuss(**{**self.q, "targets": ["beta", "alpha"]})
        self.assertEqual(again["results"], rows[0]["results"])
        for changes in ({"body": "changed"}, {"targets": ["alpha"]}, {"topic": "other"}):
            with self.assertRaises(RoomError):
                self.c.discuss(**{**self.q, **changes})
        self.answer(self.a, "alpha")
        self.answer(self.b, "beta")
        self.assertTrue(self.c.discuss(**self.q)["complete"])

    def test_wait_has_one_deadline_and_releases_writer(self):
        self.c.discuss(**self.q)
        with ThreadPoolExecutor(2) as pool:
            waiting = pool.submit(self.c.discussion, "空值讨论", "q1", 3)
            time.sleep(0.08)
            self.answer(self.a, "alpha")
            self.answer(self.b, "beta")
            self.assertTrue(waiting.result(timeout=4)["complete"])

    def test_history_pages_do_not_split_a_round_or_claim_other_pages(self):
        self.c.discuss(**self.q)
        self.answer(self.a, "earlier")
        self.c.discuss("空值讨论", ["alpha", "beta"], "later", "q2")
        self.c.discuss("另一个主题", ["alpha"], "other", "q3")
        first = self.c.discussion(limit=1)
        self.assertEqual(first["topics"][0]["topic"], "另一个主题")
        self.assertEqual(self.c.discussion(before=first["next_before"])["topics"][0]["rounds"], 2)
        page = self.c.discussion("空值讨论", limit=1)
        self.assertEqual(len(page["rounds"][0]["results"]), 2)
        self.assertEqual(page["rounds"][0]["key"], "q2")
        self.assertEqual(self.lead.receive()["messages"][0]["body"], "earlier")
        older = self.c.discussion("空值讨论", before=page["next_before"], limit=1)
        self.assertIsNone(older["next_before"])
        self.assertEqual(older["rounds"][0]["key"], "q1")

    def test_rebinding_cannot_retarget_followup_or_disclose_history(self):
        self.c.discuss(**self.q)
        self.answer(self.b, "old")
        self.s.bind("beta", session="replacement", replace=True)
        with self.assertRaises(RoomError):
            self.c.discuss(**self.q)
        with self.assertRaisesRegex(RoomError, "re-paired"):
            self.c.discuss(**{**self.q, "key": "next"})
        self.assertEqual(Contact(self.s.agent("beta")).discussion()["topics"], [])
        self.assertEqual(len(self.a.receive()["messages"]), 1)  # alpha enqueue rolled back too
        self.s.bind("lead", session="replacement-lead", replace=True)
        self.assertEqual(Contact(self.s.agent("lead")).discussion()["topics"], [])
        with self.assertRaises(RoomError):
            self.c.discussion("空值讨论")

    def test_invalid_inputs_rejected_before_any_send(self):
        for change in (
            {"topic": " "},
            {"topic": "x\ny"},
            {"targets": []},
            {"targets": ["alpha"] * 2},
            {"targets": ["alpha", "other", "unknown"]},
            {"targets": ["lead"]},
            {"targets": [str(i) for i in range(9)]},
            {"wait": True},
            {"sender": "beta"},
            {"targets": ["alpha", 42]},
            {"key": "??"},
            {"body": ""},
        ):
            with self.assertRaises(RoomError):
                mcp.call(self.lead, "discuss", {**self.q, **change}, simple=True)
        for bad in ({"key": "q1"}, {"wait": 1}, {"limit": False}, {"limit": 21}, {"before": -1}):
            with self.assertRaises(RoomError):
                self.c.discussion(**bad)
        self.assertFalse(self.a.receive()["messages"])

    def test_grants_validated_atomically_and_no_desktop_fallback(self):
        ag = self.bind("ag", "antigravity")
        self.bind("cd", "codex")
        with patch.object(chats, "_launch") as launch:
            for target in ("ag", "cd"):
                with self.assertRaises(RoomError):
                    mcp.call(self.lead, "discuss", {**self.q, "targets": ["alpha", target]}, simple=True)
            launch.assert_not_called()
            self.assertFalse(self.a.receive()["messages"])
            c = Contact(self.lead, sidecar=ag)
            self.s.bind("ag", "local", replace=True)
            with self.assertRaises(RoomError):
                c.discuss("问", ["ag"], "test", "q")

    def test_unavailable_partner_does_not_hold_up_others_or_get_a_late_send(self):
        self.bind("cu", "cursor")
        row = self.c.discuss("问", ["cu", "alpha"], "test", "q")
        self.assertEqual(row["blocked"], ["cu"])
        self.assertEqual(row["pending"], ["alpha"])
        self.assertEqual(row["results"][1]["reason"], "not_configured")
        self.assertFalse(row["results"][1]["sent"])
        self.answer(self.a, "ok")
        final = self.c.discussion("问", "q", wait=1)
        self.assertFalse(final["complete"])
        self.assertEqual(final["pending"], [])
        self.assertFalse(self.s.agent("cu").receive()["messages"])

    def test_native_worker_grants_are_one_shot_and_questions_are_off_argv(self):
        ag, cd = self.bind("ag", "antigravity"), self.bind("cd", "codex")
        c = Contact(self.lead, sidecar=ag, codex=cd)
        with patch.object(chats, "_launch") as launch:
            row = c.discuss("topic", ["ag", "cd"], "private data", "one")
            c.discuss("topic", ["cd", "ag"], "private data", "one")
            self.assertEqual(c.discuss("topic", ["ag", "cd"], "next", "two")["blocked"], ["ag", "cd"])
            self.assertEqual(launch.call_count, 2)
            self.assertNotIn("private data", str(launch.call_args_list))

        def deliver(peer, delivery, wait, *, temporary_sidecar):
            self.assertEqual(temporary_sidecar, peer.name == "ag")
            self.assertEqual(wait, 0)
            self.answer(peer, peer.name + " reply")
            return {"attempt": "tested"}

        with patch.object(background, "wake", side_effect=deliver) as wake:
            jobs = [r["delivery"] for r in row["results"]]
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda d: topics.dispatch(self.s, d), jobs * 2))
            self.assertEqual(wake.call_count, 2)
            self.assertTrue(c.discussion("topic", "one")["complete"])
            self.assertEqual(wake.call_count, 2)

    def test_failed_launch_and_rebind_never_leave_replayable_jobs(self):
        c = Contact(self.lead, codex=self.bind("cd", "codex"))
        with patch.object(chats, "_launch", side_effect=OSError):
            first = c.discuss("topic", ["cd"], "test", "one")
        self.assertEqual(first["results"][0]["state"], "cancelled")
        with patch.object(chats, "_launch"):
            second = c.discuss("topic", ["cd"], "next", "two")
        self.s.bind("cd", "local", replace=True)
        with patch.object(background, "wake") as wake:
            for item in (first, second):
                topics.dispatch(self.s, item["results"][0]["delivery"])
            self.assertEqual(c.discussion("topic", "two")["results"][0]["state"], "revoked")
            wake.assert_not_called()

    def test_uncertain_after_reservation_is_not_retried_and_late_reply_is_visible(self):
        peer = self.bind("cd", "codex")
        c = Contact(self.lead, codex=peer)
        with patch.object(chats, "_launch"):
            delivery = c.discuss("topic", ["cd"], "test", "one")["results"][0]["delivery"]

        def uncertain(*args, **kw):
            native.reserve(peer, delivery)
            raise OSError("unconfirmed")

        with patch.object(background, "wake", side_effect=uncertain) as wake:
            topics.dispatch(self.s, delivery)
            topics.dispatch(self.s, delivery)
            self.assertEqual(c.discuss("topic", ["cd"], "test", "one")["results"][0]["dispatch"], "uncertain")
            self.assertEqual(wake.call_count, 1)
        self.answer(peer, "late")
        self.assertTrue(c.discussion("topic", "one")["complete"])

    def test_dead_worker_does_not_hold_the_next_round_or_resend(self):
        c = Contact(self.lead, codex=self.bind("cd", "codex"))
        with patch.object(chats, "_launch"), patch.object(background, "wake") as wake:
            old = c.discuss("topic", ["cd"], "test", "one")["results"][0]["delivery"]
            with self.s.tx() as db:
                db.execute("UPDATE discussion_rounds SET created=created-120")
            new = c.discuss("topic", ["cd"], "next", "two")
            self.assertEqual(new["pending"], ["cd"])
            self.assertEqual(c.discussion("topic", "one")["results"][0]["state"], "cancelled")
            topics.dispatch(self.s, old)
            wake.assert_not_called()

    def test_scoped_reconciliation_collects_only_the_right_topic(self):
        ag = self.bind("ag", "antigravity")
        c = Contact(self.lead, sidecar=ag)
        with patch.object(chats, "_launch"):
            row = c.discuss("topic", ["ag", "alpha"], "test", "one", notify="first")
        delivery = row["results"][0]["delivery"]
        job = native.reserve(ag, delivery)
        folder = self.s.root / ".gemini/antigravity/brain" / ag.binding["session"] / ".system_generated/logs"
        folder.mkdir(parents=True)
        log = folder / "transcript.jsonl"
        with patch.object(Path, "home", return_value=self.s.root):
            for prompt in ("unrelated", job["prompt"]):
                log.write_text(
                    json.dumps({"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": prompt})
                    + "\n"
                    + json.dumps(
                        {
                            "type": "PLANNER_RESPONSE",
                            "source": "MODEL",
                            "content": "AR-" + delivery + " correct",
                        }
                    ),
                    encoding="utf-8",
                )
                notices = c.updates()["events"]
                self.assertEqual(len(notices), int(prompt == job["prompt"]))
                result = c.discussion("topic", "one")["results"][0]
                self.assertEqual(result["confirmed"], prompt == job["prompt"])
            self.assertEqual(result["answer"], "correct")
            self.assertEqual(c.discussion("topic", "one")["pending"], ["alpha"])

    def test_cli_pins_both_sides_and_default_metadata_has_no_body(self):
        def run(*args):
            opts = ["-w", str(self.s.root), "--home", str(self.s.home), *args]
            return cli.run(cli.parser().parse_args(opts))

        for peer in ("beta:2", "beta"):
            with self.assertRaises(RoomError):
                run("discuss", "lead:1", "title", "k", "secret", "--to", "alpha:1", peer)
        run("discuss", "lead:1", "title", "k", "secret", "--to", "alpha:1", "beta:1")
        self.assertNotIn("secret", json.dumps(run("discussion", "lead:1")))
        self.answer(self.a, "ok")
        self.assertEqual(run("discussion", "lead:1", "title", "k")["results"][0]["answer"], "ok")
