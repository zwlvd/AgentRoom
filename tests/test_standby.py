"""Concurrency and fail-closed checks. No desktop application is used here."""

import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from agentroom import mcp, native, standby
from agentroom.store import RoomError, Store


class StandbyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "project"
        project.mkdir()
        self.s = Store(project, Path(tmp.name) / "db")
        self.s.bind("lead")
        self.s.bind("other")
        self.s.bind("cu", "cursor", str(uuid.uuid4()))
        self.cu = self.s.agent("cu")
        self.lead = self.s.agent("lead")
        self.data = {
            "conversation_id": self.cu.binding["session"],
            "workspace_roots": [str(project)],
            "status": "completed",
            "loop_count": 0,
        }
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.addCleanup(self.pool.shutdown)
        self.addCleanup(self.close)
        grace = patch.object(standby, "QUIET", 0)
        grace.start()
        self.addCleanup(grace.stop)

    def close(self):
        try:
            self.lead.close_discussion("demo", "test ended")
        except RoomError:
            pass

    def start(self, rounds=3, mode="hook"):
        return standby.start(self.cu, "demo", "lead", 60, rounds, mode, 5)

    def state(self):
        return mcp.call(self.lead, "standby_status", {"topic": "demo"})

    def hook(self, event, **fields):
        return native.hook(self.cu, dict(self.data, hook_event_name=event, **fields), True)

    def ready(self, n=1):
        limit = time.monotonic() + 4
        while time.monotonic() < limit:
            s = self.state()
            if s["state"] == "ready" and s["waiters"] == n:
                return
            time.sleep(0.025)
        self.fail(str(self.state()))

    def send(self, key):
        return self.lead.send_message("demo", ["cu"], "test", key=key)["deliveries"][0]["id"]

    def answer(self, delivery, result):
        prompt = result["followup_message"]
        self.assertIn("AR-" + delivery, prompt)
        self.hook("beforeSubmitPrompt", prompt=prompt)
        self.hook("afterAgentResponse", text="AR-" + delivery + " result")
        self.assertEqual(self.lead.receive("demo")["messages"][0]["body"], "result")

    def test_three_rounds_one_subscription(self):
        self.start()
        with self.assertRaises(RoomError):
            self.send("early")
        for i in range(3):
            hook = self.pool.submit(self.hook, "stop", loop_count=i)
            self.ready()
            key = "r" + str(i)
            d = self.send(key)
            self.assertEqual(self.send(key), d)
            with self.assertRaises(RoomError):
                self.send("concurrent")
            self.assertFalse(self.cu.receive("demo")["messages"])
            self.assertIsNone(native.dispatch(self.cu, d))
            self.answer(d, hook.result(timeout=4))
            self.assertEqual(self.state()["latest"]["attempts"], 1)
        self.assertEqual(self.state()["state"], "complete")
        self.assertFalse(self.hook("stop", loop_count=3))
        with self.assertRaises(RoomError):
            self.send("past-budget")

    def test_group_round_uses_existing_standby_and_separate_mailbox(self):
        from agentroom.contact import Contact

        self.start()
        hook = self.pool.submit(self.hook, "stop")
        self.ready()
        channel = Contact(self.lead)
        sent = channel.discuss("评审", ["cu", "other"], "question", "p1")
        prompt = hook.result(timeout=4)["followup_message"]
        self.assertIn("[评审]", prompt)
        delivery = sent["results"][0]["delivery"]
        self.assertIn("AR-" + delivery, prompt)
        self.assertFalse(self.cu.receive()["messages"])
        self.hook("beforeSubmitPrompt", prompt=prompt)
        self.hook("afterAgentResponse", text="AR-" + delivery + " cursor answer")
        self.assertEqual(channel.discussion("评审", "p1")["pending"], ["other"])
        other = self.s.agent("other")
        other.reply(other.receive()["messages"][0]["delivery"], "mail answer")
        answers = channel.discussion("评审", "p1")["results"]
        self.assertEqual([a["answer"] for a in answers], ["cursor answer", "mail answer"])
        self.assertEqual(self.state()["sent"], 1)
        self.assertFalse(self.lead.receive()["messages"])

    def test_shared_waiter_only_accepts_named_current_bindings(self):
        standby.start(self.cu, "demo", "lead", 60, 3, window=5, also=["other"])
        other = self.s.agent("other")
        self.assertEqual(other.standby_status("demo")["senders"], ["lead", "other"])
        listening = self.pool.submit(self.hook, "stop")
        self.ready()
        d = other.send_message("demo", ["cu"], "question", key="share")["deliveries"][0]["id"]
        with self.assertRaises(RoomError):
            self.send("busy")
        self.assertIn("From other,", listening.result(timeout=4)["followup_message"])
        self.hook("afterAgentResponse", text="AR-" + d + " matched")
        self.assertFalse(self.lead.receive("demo")["messages"])
        self.assertEqual(other.receive("demo")["messages"][0]["body"], "matched")
        self.s.bind("other", session="new", replace=True)
        with self.assertRaises(RoomError):
            self.s.agent("other").standby_status("demo")
        self.assertEqual(self.state()["senders"], ["lead"])
        self.assertEqual(self.state()["remaining"], 2)

    def test_session_sender_type_and_generation_are_pinned(self):
        self.start()
        self.assertFalse(self.hook("stop", conversation_id="different"))
        self.assertFalse(self.hook("stop", workspace_roots=[]))
        with self.assertRaises(RoomError):
            standby.start(self.cu, "extra", "lead")
        with self.assertRaises(RoomError):
            standby.wait(self.cu, "demo")
        with self.assertRaises(RoomError):
            self.s.agent("other").standby_status("demo")
        hook = self.pool.submit(self.hook, "stop")
        self.ready()
        with self.assertRaises(RoomError):
            self.s.agent("other").send_message("demo", ["cu"], "wrong")
        with self.assertRaises(RoomError):
            self.lead.assign_task("demo", "cu", "edit", ["sample"])
        with self.assertRaises(RoomError):
            self.lead.send_message("demo", ["cu"], "note", needs_reply=False)
        self.s.bind("lead", session="new", replace=True)
        self.assertFalse(hook.result(timeout=3))
        self.assertEqual(standby.status(self.cu, "demo")["state"], "revoked")

    def test_single_call_ask_deduplicates_and_only_receives_its_own_answer(self):
        self.start()
        args = {"topic": "demo", "body": "test", "key": "ask1", "wait": 4}
        self.s.agent("other").send_message("separate", ["lead"], "untouched", needs_reply=False)
        with self.assertRaises(RoomError):
            mcp.call(self.cu, "ask_cursor", args)
        waiting = self.pool.submit(mcp.call, self.lead, "ask_cursor", args)
        followup = self.hook("stop")["followup_message"]
        delivery = native.WAKE.match(followup)[1]
        self.hook("beforeSubmitPrompt", prompt=followup)
        self.hook("afterAgentResponse", text="AR-" + delivery + " correct")
        first = waiting.result(timeout=5)
        repeated = mcp.call(self.lead, "ask_cursor", args)
        self.assertTrue(first["confirmed"])
        self.assertEqual(first["answer"], "correct")
        self.assertEqual(repeated["reply_delivery"], first["reply_delivery"])
        self.assertEqual(repeated["attempts"], 1)
        self.assertEqual([m["body"] for m in self.lead.receive()["messages"]], ["untouched"])
        self.assertEqual(len(self.lead.get_history("demo")["messages"]), 2)
        with self.assertRaises(RoomError):
            mcp.call(self.lead, "ask_cursor", dict(args, body="changed"))

    def test_ask_without_a_listener_does_not_enqueue(self):
        self.start()
        with self.assertRaises(RoomError):
            self.lead.ask_cursor("demo", "test", "ask1", 0)
        self.assertEqual(self.state()["sent"], 0)

    def test_stopping_ends_an_active_wait(self):
        self.start()
        hook = self.pool.submit(self.hook, "stop")
        self.ready()
        standby.stop(self.cu, "demo")
        self.assertFalse(hook.result(timeout=3))
        self.assertEqual(self.state()["state"], "closed")
        self.assertEqual(self.state()["waiters"], 0)

    def test_duplicate_stop_cannot_displace_an_active_waiter(self):
        self.start()
        hook = self.pool.submit(self.hook, "stop")
        self.ready()
        before = self.state()["idle_since"]
        self.assertFalse(self.hook("stop"))
        self.assertEqual(self.state()["idle_since"], before)
        peer = next(x for x in self.lead.list_agents()["agents"] if x["name"] == "cu")
        self.assertTrue(peer["listener_active"])
        self.assertEqual(peer["standby"]["remaining"], 3)
        self.answer(self.send("one"), hook.result(timeout=4))
        self.assertEqual(self.state()["remaining"], 2)

    def test_new_manual_turn_interrupts_old_waiter(self):
        self.start()
        old = self.pool.submit(self.hook, "stop")
        self.ready()
        self.hook("beforeSubmitPrompt", prompt="manual input")
        self.assertFalse(old.result(timeout=3))
        self.assertEqual(self.state()["waiters"], 0)
        with self.assertRaises(RoomError):
            self.send("late")
        new = self.pool.submit(self.hook, "stop")
        self.ready()
        self.answer(self.send("new"), new.result(timeout=4))

    def test_stale_waiter_is_not_a_live_chat(self):
        self.start()
        with self.s.tx() as db:
            db.execute("INSERT INTO cursor_waiters VALUES('stale','demo',1)")
            db.execute("UPDATE cursor_standby SET idle_since=2")
        self.assertEqual(self.state()["state"], "waiting_for_listener")
        with self.assertRaises(RoomError):
            self.send("stale")
        self.assertEqual(len(self.lead.get_history("demo")["messages"]), 0)

    def test_standby_config_is_explicit_and_bounded(self):
        plain = native.config(self.cu, "hook", True)["hooks"]["stop"][0]
        long = native.config(self.cu, "hook", True, standby=True)["hooks"]["stop"][0]
        self.assertEqual(long["command"], plain["command"])
        self.assertGreater(long["timeout"], 86400)
        self.assertEqual(long["loop_limit"], 100)
        self.assertNotIn("loop_limit", plain)
        for args in ({"ttl": 0}, {"ttl": 86401}, {"rounds": 101}, {"window": 0}):
            with self.assertRaises(RoomError):
                standby.start(self.cu, "demo", "lead", **args)

    def test_abort_and_expiry_do_not_dispatch(self):
        self.start()
        self.assertFalse(self.hook("stop", status="aborted"))
        self.assertEqual(self.state()["state"], "closed")
        standby.start(self.cu, "expired", "lead")
        with self.s.tx() as db:
            db.execute("UPDATE cursor_standby SET expires=1 WHERE topic='expired'")
        self.assertEqual(self.lead.standby_status("expired")["state"], "expired")
        self.assertFalse(self.hook("stop"))

    def test_parallel_terminal_waiters_signal_once_and_never_return_content(self):
        self.start(2, "terminal")
        self.hook("stop")
        tasks = [self.pool.submit(standby.wait, self.cu, "demo") for _ in range(2)]
        self.ready(2)
        with self.assertRaises(RoomError):
            standby.wait(self.cu, "demo")
        d = self.send("r1")
        until = time.monotonic() + 4
        while not any(t.done() for t in tasks) and time.monotonic() < until:
            time.sleep(0.02)
        self.assertEqual(sum(t.done() for t in tasks), 1)
        self.assertEqual(self.state()["state"], "signaled")
        self.assertFalse(self.cu.receive("demo")["messages"])
        self.answer(d, self.hook("stop"))
        self.close()
        results = [t.result(timeout=3) for t in tasks]
        self.assertEqual(sorted(r["status"] for r in results), ["closed", "signaled"])
        self.assertNotIn(d, str(results))
