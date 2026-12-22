"""Duplex transport tests. No real accounts, subprocess model calls or desktop needed."""

import json
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, patch

from agentroom import codex, mcp, native, sidecar
from agentroom.store import RoomError, Store


class CodexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.root.mkdir()
        self.s = Store(self.root, self.root.parent / "state")
        self.s.bind("ag", "antigravity", str(uuid.uuid4()), str(uuid.uuid4()))
        self.s.bind("cd", "codex", str(uuid.uuid4()))
        self.s.bind("peer")
        self.ag, self.cd = self.s.agent("ag"), self.s.agent("cd")
        self.args = {"topic": "demo", "body": "review", "key": "q1", "wait": 0}

    def reserve(self):
        d = self.ag.send_message("demo", ["cd"], "review", key="q1")["deliveries"][0]["id"]
        job = native.reserve(self.cd, d)
        return d, job["prompt"]

    def turn(self, prompt, delivery):
        return {
            "status": "completed",
            "items": [
                {"type": "userMessage", "content": [{"type": "text", "text": prompt}]},
                {"type": "agentMessage", "phase": "commentary", "text": f"AR-{delivery} wrong"},
                {"type": "agentMessage", "phase": "final_answer", "text": f"AR-{delivery} OK"},
            ],
        }

    def test_delivery_requires_exact_same_completed_turn_and_final_answer(self):
        d, p = self.reserve()
        good = self.turn(p, d)
        self.assertEqual(codex.match([good], p, d), ("matched", "OK"))
        cases = [
            self.turn(p + " extra", d),
            self.turn(p, uuid.uuid4().hex),
            dict(good, status="inProgress"),
            dict(good, status="failed"),
            dict(good, items=good["items"][:-1]),
            dict(good, items=good["items"][1:]),
            dict(good, items=good["items"] * 2),
        ]
        for turn in cases:
            with self.subTest(turn=turn):
                self.assertIsNone(codex.match([turn], p, d)[1])

    def test_resume_warning_does_not_submit_a_second_turn(self):
        d, p = self.reserve()
        with self.cd.tx() as db:
            db.execute("UPDATE deliveries SET detail='queued_with_warning' WHERE id=?", (d,))
        server = Mock()
        head = {"thread": {"id": self.cd.binding["session"]}}
        server.call.side_effect = [head, {"data": []}, head, {"data": [self.turn(p, d)]}]
        with patch.object(time, "sleep"):
            self.assertEqual(codex.observe(self.cd, d, server, time.monotonic() + 5), "matched")
        self.assertEqual(
            [c.args[0] for c in server.call.call_args_list],
            ["thread/read", "thread/turns/list", "thread/resume", "thread/turns/list"],
        )
        self.assertEqual(self.ag.receive("demo")["messages"][0]["body"], "OK")

    def test_no_resume_for_other_thread_or_stopped_request(self):
        d, p = self.reserve()
        server = Mock()
        server.call.return_value = {"thread": {"id": str(uuid.uuid4())}}
        with self.assertRaises(RoomError):
            codex.observe(self.cd, d, server, time.monotonic() + 5)
        self.ag.close_discussion("demo", "stop")
        server.call.side_effect = [
            {"thread": {"id": self.cd.binding["session"]}},
            {"data": [self.turn(p, d)]},
        ]
        codex.observe(self.cd, d, server, time.monotonic() + 5)
        self.assertFalse(self.ag.receive("demo")["messages"])
        self.assertEqual(self.ag.get_history("demo")["messages"][-1]["kind"], "late")

    def test_only_the_pinned_target_can_be_asked(self):
        self.assertNotIn("ask_codex", mcp.methods(self.ag))
        self.assertNotIn("ask_antigravity", mcp.methods(self.cd))
        self.assertIn("ask_codex", mcp.methods(self.ag, codex=self.cd))
        self.assertIn("ask_antigravity", mcp.methods(self.cd, sidecar=self.ag))
        cfg = native.config(self.ag, "mcp", allow_codex="cd")
        self.assertEqual(cfg["mcpServers"]["agentroom"]["args"][-3:], ["--codex", "cd", "1"])
        for bad in ({"sender": "peer"}, {"target": "peer"}, {"wait": 61}, {"wait": True}):
            with self.assertRaises(RoomError):
                mcp.call(self.ag, "ask_codex", {**self.args, **bad}, codex=self.cd)
        self.s.bind("cd", "codex", str(uuid.uuid4()), replace=True)
        with self.assertRaises(RoomError):
            mcp.call(self.ag, "ask_codex", self.args, codex=self.cd)
        with self.s.tx(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM messages").fetchone()[0], 0)

    def test_timeout_retry_does_not_repeat_or_take_unrelated_messages(self):
        self.s.agent("peer").send_message("demo", ["ag"], "unrelated")
        with (
            patch.object(native, "executable", return_value="codex"),
            patch.object(native, "invoke", return_value="queued_with_warning") as submit,
            patch.object(codex, "follow"),
        ):
            result = mcp.call(self.ag, "ask_codex", self.args, codex=self.cd)
            self.assertFalse(result["confirmed"])
            self.assertEqual(result["state"], "reserved")
            retry = mcp.call(self.ag, "ask_codex", self.args, codex=self.cd)
            self.assertEqual(result["delivery"], retry["delivery"])
            self.assertEqual(submit.call_count, 1)
            self.assertIn("--resume", submit.call_args.args[0])
            with self.assertRaises(RoomError):
                mcp.call(self.ag, "ask_codex", {**self.args, "body": "different"}, codex=self.cd)
            native._accept(self.cd, result["delivery"])
            self.cd.reply(result["delivery"], "answer")
            done = mcp.call(self.ag, "ask_codex", self.args, codex=self.cd)
            self.assertEqual((done["confirmed"], done["answer"], done["attempts"]), (True, "answer", 1))
            self.assertTrue(self.ag.acknowledge(done["reply_delivery"])["first"])
            self.assertEqual([m["body"] for m in self.ag.receive("demo")["messages"]], ["unrelated"])
        self.s.bind("cd", "codex", str(uuid.uuid4()), replace=True)
        with self.assertRaises(RoomError):
            mcp.call(self.ag, "ask_codex", self.args, codex=self.s.agent("cd"))

    def test_simultaneous_questions_on_same_topic_and_same_key(self):
        both = Barrier(2, timeout=8)

        def exchange(target, d):
            both.wait()
            native._accept(target, d)
            target.reply(d, "from " + target.name)

        def forward(target, d):
            native.reserve(target, d)
            exchange(target, d)
            return {"status": "submitted_unconfirmed"}

        with (
            patch.object(native, "executable", return_value="codex"),
            patch.object(native, "invoke", return_value="submitted_unconfirmed"),
            patch.object(codex, "follow", side_effect=exchange),
            patch.object(sidecar, "host_once", side_effect=forward),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            a = pool.submit(mcp.call, self.ag, "ask_codex", self.args, codex=self.cd)
            b = pool.submit(mcp.call, self.cd, "ask_antigravity", self.args, sidecar=self.ag)
            self.assertEqual(a.result()["answer"], "from cd")
            self.assertEqual(b.result()["answer"], "from ag")
        self.assertFalse(self.ag.receive("demo")["messages"])
        self.assertFalse(self.cd.receive("demo")["messages"])
        messages = self.ag.get_history("demo")["messages"]
        self.assertEqual([m["kind"] for m in messages], ["request", "request", "reply", "reply"])
        for reply in messages[2:]:
            req = next(m for m in messages if m["seq"] == reply["parent"])
            self.assertEqual(reply["sender"], req["deliveries"][0]["target"])

    def test_antigravity_explicit_first_invocation_only(self):
        config = native.config(self.ag, "hook", allow_codex="cd")
        self.assertIn("--codex cd 1", config["agentroom"]["PreInvocation"][0]["command"])
        data = {
            "hookEventName": "PreInvocation",
            "conversationId": self.ag.binding["session"],
            "workspacePaths": [str(self.root)],
            "invocationNum": 0,
            "lastUserInput": "问Codex Q1 仅讨论边界",
        }
        with patch.object(codex, "ask", return_value={"confirmed": True, "answer": "test"}) as ask:
            self.assertEqual(native.hook(self.ag, data), {})
            for kv in (
                {"invocationNum": 1},
                {"continuationActive": True},
                {"lastUserInput": "普通提问"},
                {"lastUserInput": "[AgentRoom AR-" + "a" * 32 + "] 问Codex Q1 仅讨论"},
                {"conversationId": "other"},
                {"rootConversationId": "other"},
                {"workspacePaths": []},
                {"lastUserInput": "问Codex 缺少编号"},
            ):
                self.assertFalse(native.hook(self.ag, dict(data, **kv), codex_target=("cd", "1")))
            ask.assert_not_called()
            result = native.hook(self.ag, data, codex_target=("cd", "1"))
            self.assertIn("test", result["injectSteps"][0]["userMessage"])
            self.assertNotIn("systemMessage", json.dumps(result))
            self.assertEqual(ask.call_args.args[2:5], ("Q1", "仅讨论边界", "q1"))

    def test_background_callback_reuses_numbered_question_from_skill(self):
        sent = self.ag.send_message("Q1", ["cd"], "Q1 review", key="q1")
        d = sent["deliveries"][0]["id"]
        native.reserve(self.cd, d)
        native._accept(self.cd, d)
        self.cd.reply(d, "OK")
        with patch.object(native, "invoke") as submit:
            notice = codex.from_antigravity(self.ag, ("cd", "1"), "问Codex Q1 review")
            self.assertIn("OK", notice["injectSteps"][0]["userMessage"])
            self.assertNotIn("OK", str(codex.from_antigravity(self.ag, ("cd", "1"), "问Codex Q1 changed")))
            submit.assert_not_called()
        self.assertEqual(len(self.ag.get_history("Q1")["messages"]), 2)

    @patch.object(native, "executable", return_value="codex")
    @patch.object(codex.subprocess, "Popen")
    def test_only_one_reply_observer_per_delivery(self, run, _):
        d, _ = self.reserve()
        codex.follow(self.cd, d)
        codex.follow(self.cd, d)
        self.assertEqual(run.call_count, 1)
        with self.s.tx() as db:
            db.execute("UPDATE codex_watch SET expires=0")
        codex.follow(self.cd, d)
        self.assertEqual(run.call_count, 2)
