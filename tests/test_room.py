import concurrent.futures
import json
import os
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from agentroom import mcp, native
from agentroom.store import RoomError, Store


class RoomTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.root = base / "项目 with spaces"
        self.root.mkdir()
        self.s = Store(self.root, base / "state")
        for name in ("lead", "x", "y"):
            self.s.bind(name)
        self.lead, self.x, self.y = [self.s.agent(name) for name in ("lead", "x", "y")]

    def send(self, targets=None, **kw):
        return self.lead.send_message("topic", targets or ["x"], "test", **kw)

    def bind_native(self, name, client):
        self.s.bind(name, client, str(uuid.uuid4()), replace=True)
        return self.s.agent(name)

    def test_isolation(self):
        other = self.root.parent / "other"
        other.mkdir()
        s = Store(other, self.s.home)
        s.bind("x")
        self.send()
        self.assertEqual(s.agent("x").receive()["messages"], [])
        self.assertEqual(self.s.path, Store(self.root / ".", self.s.home).path)
        with self.assertRaises(RoomError):
            Store(self.root, self.root / "data")

    def test_group_and_idempotency(self):
        first = self.send(["x", "x", "y"], key="same")
        self.assertEqual(first, self.send(["y", "x"], key="same"))
        self.assertEqual(len(first["deliveries"]), 2)
        with self.assertRaises(RoomError):
            self.send(key="same")
        msg = self.x.receive()["messages"][0]
        self.assertEqual(self.x.receive()["messages"], [])
        self.assertEqual(self.x.receive(replay=True)["messages"][0]["delivery"], msg["delivery"])
        with self.assertRaises(RoomError):
            self.y.reply(msg["delivery"], "other")
        result = self.x.reply(msg["delivery"], "done")
        self.assertEqual(result, self.x.reply(msg["delivery"], "done"))
        with self.assertRaises(RoomError):
            self.x.reply(msg["delivery"], "changed")
        batch = self.lead.receive("topic")
        self.assertEqual([q["target"] for q in batch["pending"]], ["y"])
        d = batch["messages"][0]["delivery"]
        self.assertTrue(self.lead.acknowledge(d)["first"])
        self.assertFalse(self.lead.acknowledge(d)["first"])
        with self.assertRaises(RoomError):
            self.lead.reply(d, "loop")

    def test_atomic_missing_recipient(self):
        with self.assertRaises(RoomError):
            self.send(["x", "zz"])
        self.assertFalse(self.x.receive()["messages"])
        with self.assertRaises(RoomError):
            self.lead.get_history("topic")

    def test_restart_and_atomic_receive(self):
        self.send()

        def claim(_):
            fresh = Store(self.root, self.s.home).agent("x")
            return len(fresh.receive()["messages"])

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(claim, range(10))), 1)
        msg = self.x.receive(replay=True)["messages"][0]
        self.x.reply(msg["delivery"], "saved")
        self.assertEqual(
            Store(self.root, self.s.home).agent("lead").receive()["messages"][0]["body"], "saved"
        )

    def test_wait_does_not_hold_write_lock(self):
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(self.x.receive, "topic", 3)
            time.sleep(0.12)
            self.send()
            self.assertEqual(future.result()["messages"][0]["sender"], "lead")

    def test_unread_topics_peer_review_and_history(self):
        self.send()
        self.lead.send_message("second", ["x"], "other", False)
        self.x.send_message("topic", ["y"], "check", round=2)
        r = self.y.receive()["messages"][0]
        self.y.reply(r["delivery"], "OK")
        self.assertEqual([r["body"] for r in self.x.receive("topic")["messages"]], ["test", "OK"])
        self.assertEqual(self.x.receive()["messages"][0]["topic"], "second")
        page = self.lead.get_history("topic", round=2, participant="y", limit=1)
        self.assertEqual(page["messages"][0]["body"], "check")
        self.assertEqual(self.lead.get_history("topic", after=page["cursor"])["messages"][0]["body"], "OK")

    def test_rebind_while_working(self):
        d = self.send()["deliveries"][0]
        self.x.receive()
        with self.assertRaises(RoomError):
            self.s.bind("x", session="replacement")
        self.s.bind("x", session="replacement", replace=True)
        with self.assertRaises(RoomError):
            self.x.reply(d["id"], "late")
        self.assertFalse(self.s.agent("x").receive(replay=True)["messages"])
        with self.assertRaises(RoomError):
            self.s.agent("x", 1)

    def test_close_and_late_archive(self):
        self.send(["x", "y"])
        d = self.x.receive()["messages"][0]["delivery"]
        with self.assertRaises(RoomError):
            self.y.close_discussion("topic", "stop")
        self.assertEqual(len(self.lead.close_discussion("topic", "stop")["in_flight"]), 1)
        self.x.reply(d, "late")
        self.assertTrue(self.y.receive("topic")["closed"])
        self.assertFalse(self.lead.receive()["messages"])
        self.assertEqual(self.lead.get_history("topic")["messages"][-1]["kind"], "late")
        with self.assertRaises(RoomError):
            self.send()

    def test_claims_and_evidence(self):
        self.send(["x", "y"], needs_reply=False)
        f = self.root / "shared.py"
        f.write_text("initial")
        a = self.lead.assign_task("topic", "x", "edit", ["shared.py"])["task"]
        b = self.lead.assign_task("topic", "y", "edit", ["shared.py"])["task"]
        for ag, t in ((self.x, a), (self.y, b)):
            ag.update_task(t, "running")
        first = self.x.claim_file(a, "./shared.py")
        self.assertTrue(first["claimed"])
        self.assertEqual(self.y.claim_file(b, "shared.py")["conflict"]["holder"], "x")
        self.assertFalse(self.y.release_file(a, "shared.py")["released"])
        f.write_text("user edit")
        self.assertTrue(self.x.claim_file(a, "shared.py")["changed"])
        self.assertFalse(self.x.claim_file(a, "shared.py", expected=first["baseline"])["claimed"])
        with self.assertRaises(RoomError):
            self.x.update_task(a, "done")
        with self.assertRaises(RoomError):
            self.x.update_task(a, "review")
        self.x.update_task(a, "review", "python -m unittest passed")
        self.lead.update_task(a, "done")
        self.assertTrue(self.y.claim_file(b, "shared.py")["claimed"])
        self.assertEqual(f.read_text(), "user edit")
        self.assertTrue(self.y.release_file(b, "shared.py")["released"])

    def test_dependencies_and_scope(self):
        self.send(needs_reply=False)
        a = self.lead.assign_task("topic", "x", "a", ["a"])["task"]
        b = self.lead.assign_task("topic", "y", "b", ["b"], [a])["task"]
        with self.assertRaises(RoomError):
            self.y.update_task(b, "running")
        self.x.update_task(a, "running")
        for path in ("../outside", str(self.root / "a"), "b", "."):
            with self.assertRaises(RoomError):
                self.x.claim_file(a, path)
        self.x.update_task(a, "review", "evidence")
        self.lead.update_task(a, "done")
        self.y.update_task(b, "running")
        self.lead.update_task(b, "cancelled")
        with self.assertRaises(RoomError):
            self.y.claim_file(b, "b")

    def test_no_sender_override_or_private_tool(self):
        for name, args in (
            ("bind", {}),
            ("_post", {}),
            ("send_message", {"sender": "y"}),
            ("receive", {"wait": -1}),
            ("receive", {"wait": 61}),
        ):
            with self.assertRaises(RoomError):
                mcp.call(self.x, name, args)

    def test_desktop_reservation_and_wrong_session(self):
        x = self.bind_native("x", "cursor")
        self.send()
        job = native.dispatch(x)
        self.assertIsNone(native.dispatch(x))
        self.assertTrue(native.check(x, job["delivery"])["ready"])
        data = {
            "workspace_roots": [str(self.root)],
            "hook_event_name": "afterAgentResponse",
            "text": "AR-" + job["delivery"] + " Cedar",
            "conversation_id": "different",
        }
        native.hook(x, data)
        self.assertFalse(self.lead.receive()["messages"])
        data["conversation_id"] = x.binding["session"]
        native.hook(x, {**data, "workspace_roots": [str(self.root.parent)]})
        self.assertFalse(self.lead.receive()["messages"])
        native.hook(x, data)
        native.hook(x, data)
        self.assertEqual([r["body"] for r in self.lead.receive()["messages"]], ["Cedar"])

    def test_follow_is_opt_in_and_bounded(self):
        x = self.bind_native("x", "cursor")
        self.send()
        data = {
            "workspace_roots": [str(self.root)],
            "hook_event_name": "stop",
            "conversation_id": x.binding["session"],
            "status": "completed",
            "loop_count": 0,
        }
        self.assertFalse(native.hook(x, data))
        self.assertFalse(native.hook(x, {**data, "loop_count": 2}, True))
        self.assertIn("followup_message", native.hook(x, data, True))
        self.assertFalse(native.hook(x, data, True))

    def test_antigravity_ignores_unrelated_transcript(self):
        x = self.bind_native("x", "antigravity")
        self.send()
        job = native.dispatch(x)
        sid = x.binding["session"]
        file = self.root.parent / "transcript.jsonl"
        file.write_text(
            json.dumps(
                {"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "AR-" + job["delivery"] + " Maple"}
            )
        )
        d = {
            "conversationId": sid,
            "workspacePaths": [str(self.root)],
            "hookEventName": "Stop",
            "transcriptPath": str(file),
            "fullyIdle": True,
            "terminationReason": "NO_TOOL_CALL",
        }
        native.hook(x, d)
        self.assertFalse(self.lead.receive()["messages"])
        with patch.object(Path, "home", return_value=self.root.parent):
            path = (
                self.root.parent
                / ".gemini/antigravity/brain"
                / sid
                / ".system_generated/logs/transcript.jsonl"
            )
            path.parent.mkdir(parents=True)
            path.write_bytes(file.read_bytes())
            d["transcriptPath"] = str(path)
            native.hook(x, {**d, "rootConversationId": "child"})
            self.assertFalse(self.lead.receive()["messages"])
            native.hook(x, d)
            self.assertEqual(self.lead.receive()["messages"][0]["body"], "Maple")

    def test_native_missing_runtime_does_not_reserve(self):
        x = self.bind_native("x", "antigravity")
        self.send()
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(RoomError):
            native.dispatch(x, via="native")
        self.assertIsNotNone(native.dispatch(x))

    @patch("agentroom.native.executable", return_value="codex")
    @patch("agentroom.native.invoke", return_value="queued_with_warning")
    def test_codex_notice_once(self, invoke, exe):
        self.lead = self.bind_native("lead", "codex")
        self.send()
        self.x.reply(self.x.receive()["messages"][0]["delivery"], "example")
        result = native.notify_codex(self.lead, "topic")
        self.assertEqual(result["status"], "queued_with_warning")
        self.assertFalse(native.notify_codex(self.lead, "topic")["notified"])
        self.assertEqual(invoke.call_count, 1)
        self.assertNotIn("example", str(invoke.call_args))
        self.assertEqual(len(self.lead.receive()["messages"]), 1)
