"""Receipt policy, delivery races and pinning, with no live desktop calls."""

import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from agentroom import alerts, chats, native
from agentroom.contact import Contact
from agentroom.store import RoomError, Store


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "project"
        project.mkdir()
        self.s = Store(project, project.parent / "state")
        for name in ("lead", "a", "b"):
            self.s.bind(name, "mcp")
        self.c = Contact(self.s.agent("lead"))

    def respond(self, who, kind="reply"):
        actor = self.s.agent(who)
        [item] = actor.receive()["messages"]
        return Contact(actor).report(item["delivery"], kind, "private response " + who)

    def test_first_all_and_off(self):
        for i, policy in enumerate(("first", "all", "off", "attention")):
            key = f"x{i}"
            self.c.discuss("draft", ["a", "b"], "question", key, notify=policy)
            self.respond("a")
            self.assertEqual(bool(self.c.updates()["events"]), policy == "first")
            self.respond("b")
            result = self.c.updates()
            if policy in ("off", "attention"):
                self.assertFalse(result["events"])
                continue
            [event] = result["events"]
            self.assertEqual(event["reason"], policy)
            self.assertNotIn("private", str(event))
            self.assertFalse(self.c.updates(after=result["cursor"])["events"])
            with self.assertRaises(RoomError):
                Contact(self.s.agent("b")).updates(ack=event["token"])
            self.assertFalse(self.c.updates(ack=event["token"])["events"])
            self.assertTrue(self.c.discussion("draft", key)["complete"])
            self.assertEqual(self.c.discussion()["topics"][0]["unread"], (i + 1) * 2)

    def test_blocked_and_quiet_reports_and_restart(self):
        self.c.discuss("design", ["a", "b"], "q", "k", notify="attention")
        actor = self.s.agent("a")
        d = actor.receive()["messages"][0]["delivery"]
        Contact(actor).report(d, "progress", "silent")
        self.assertFalse(self.c.updates()["events"])
        with ThreadPoolExecutor(2) as pool:
            waiting = pool.submit(self.c.updates, wait=3)
            Contact(actor).report(d, "blocked", "not enough information")
            self.respond("b", "ask")
            [event] = waiting.result(timeout=4)["events"]
        again = Contact(Store(self.s.root, self.s.home, access="rw").agent("lead"))
        self.assertEqual(again.updates()["events"], [event])
        self.s.bind("lead", session="new", replace=True)
        self.assertFalse(Contact(self.s.agent("lead")).updates()["events"])

    def test_unavailable_peer_does_not_look_like_a_reply(self):
        self.s.bind("cu", "cursor", str(uuid.uuid4()))
        self.c.discuss("text", ["cu"], "test", "x", notify="attention")
        [notice] = self.c.updates()["events"]
        self.assertEqual(notice["reason"], "attention")
        with self.assertRaises(RoomError):
            self.c.discuss("text", ["cu"], "test", "x", notify="first")
        with self.assertRaises(RoomError):
            self.c.discuss("text", ["cu"], "test", "xy", notify="first", wake=True)

    def test_old_receivers_and_revocation_can_be_recovered_without_replaying_wake(self):
        self.s.bind("cd", "codex", str(uuid.uuid4()))
        c = Contact(self.s.agent("cd"))
        with patch.object(chats, "_launch") as launch:
            c.discuss("legacy", ["a", "b"], "question", "old", notify="all", wake=True)
            with patch.object(alerts, "record", return_value=None):
                self.respond("a")
                self.assertFalse(c.updates()["events"])
                self.respond("b")
            [event] = c.updates()["events"]
            self.assertEqual((event["key"], event["callback"]), ("old", "inbox"))
            self.assertFalse(c.updates(ack=event["token"])["events"])
            c.discuss("legacy", ["a", "b"], "question", "rev", notify="attention", wake=True)
            self.s.bind("a", session="another", replace=True)
            [event] = c.updates()["events"]
            self.assertEqual((event["key"], event["reason"]), ("rev", "attention"))
            launch.assert_not_called()

    def test_callback_only_once_to_pinned_sender_without_body(self):
        self.s.bind("cd", "codex", str(uuid.uuid4()))
        c = Contact(self.s.agent("cd"))
        with patch.object(chats, "_launch") as launch:
            c.discuss("sensitive", ["a", "b"], "private question", "x", notify="all", wake=True)
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(self.respond, ("a", "b")))
            [event] = c.updates()["events"]
            launch.assert_called_once_with(self.s, "receipt-" + event["token"])
        with (
            patch.object(native, "executable", return_value="mock"),
            patch.object(native, "invoke", return_value="submitted_unconfirmed") as invoke,
        ):
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(lambda _: alerts.dispatch(self.s, event["token"]), range(2)))
            self.assertEqual(invoke.call_count, 1)
            cmd = invoke.call_args.args[0]
            self.assertIn(c.agent.binding["session"], cmd)
            self.assertNotIn("private", str(cmd))
            self.assertNotIn("sensitive", str(cmd))
            self.assertEqual(c.updates()["events"][0]["callback"], "submitted_unconfirmed")
            with patch.object(chats, "_launch"):
                c.discuss("x", ["a"], "test", "y", notify="first", wake=True)
                self.respond("a")
            second = c.updates()["events"][1]
            self.s.bind("cd", "codex", str(uuid.uuid4()), replace=True)
            alerts.dispatch(self.s, second["token"])
            self.assertEqual(invoke.call_count, 1)
