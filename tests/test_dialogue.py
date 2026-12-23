"""Conversation lifecycle, scoping and bounded handoffs with real temporary databases."""

import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from agentroom import chats, mcp
from agentroom.contact import Contact
from agentroom.store import RoomError, Store


class DialogueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "project"
        root.mkdir()
        self.s = Store(root, root.parent / "state")
        for name in ("lead", "peer", "other"):
            self.s.bind(name, "mcp")
        self.me, self.peer, self.other = map(self.s.agent, ("lead", "peer", "other"))
        self.c = Contact(self.me)
        self.reply = Contact(self.peer).report

    def ask(self, **args):
        turn = self.c.discuss("登录", ["peer"], "检查接口", "p1", **args)
        [msg] = self.peer.receive()["messages"]
        self.assertEqual(msg["delivery"], turn["results"][0]["delivery"])
        return msg["delivery"]

    def test_clarification_is_not_an_answer_and_cannot_be_implicitly_forwarded(self):
        d = self.ask()
        self.assertTrue(self.reply(d, "progress", "核对中")["silent"])
        self.assertFalse(self.reply(d, "progress", "核对中")["saved"])
        pending = self.c.discussion("登录", "p1")
        self.assertEqual(pending["results"][0]["progress"]["body"], "核对中")
        self.assertFalse(self.me.receive()["messages"])
        self.reply(d, "ask", "支持微信吗？")
        item = self.c.discussion("登录", "p1")["results"][0]
        self.assertEqual(item["state"], "needs_input")
        self.assertNotIn("answer", item)
        self.assertFalse(item["confirmed"])
        self.assertTrue(self.me.acknowledge(item["reply_delivery"])["first"])
        self.assertEqual(self.c.discussion()["topics"][0]["needs_input"], 1)
        self.assertEqual(Contact(self.peer).discussion()["topics"][0]["needs_input"], 0)
        self.assertFalse(Contact(self.peer).discussion("登录")["rounds"][0]["results"][0]["can_continue"])
        for names in (["other"], ["peer", "other"]):
            with self.assertRaises(RoomError):
                self.c.discuss("登录", names, "支持", "k", answer_to=d)
        with self.assertRaises(RoomError):
            self.c.discuss("不同主题", ["peer"], "支持", "k", answer_to=d)
        with self.assertRaises(RoomError):
            Contact(self.other).discuss("登录", ["peer"], "支持", "k", answer_to=d)
        args = ("登录", ["peer"], "支持", "p2")
        second = self.c.discuss(*args, answer_to=d)
        self.assertEqual(second["depth"], 1)
        self.assertEqual(self.c.discuss(*args, answer_to=d)["id"], second["id"])
        with self.assertRaises(RoomError):
            self.c.discuss(*args)
        with self.assertRaises(RoomError):
            self.c.discuss("登录", ["peer"], "支持", "k", answer_to=d)
        self.assertEqual(self.c.discussion("登录", "p1")["results"][0]["continued_by"], "p2")
        self.assertEqual(self.c.discussion()["topics"][0]["needs_input"], 0)
        [msg] = self.peer.receive()["messages"]
        self.assertIn("支持微信吗", msg["body"])
        self.assertFalse(self.other.receive()["messages"])
        self.reply(msg["delivery"], "reply", "使用微信登录")
        self.assertTrue(self.c.discussion("登录", "p2")["complete"])

    def test_chain_limit_even_for_native_markers(self):
        d = self.ask()
        for i in range(4):
            self.peer.reply(d, f"[BLOCKED] 需要补充{i}")
            outcome = self.c.discussion("登录", f"p{i + 1}")["results"][0]
            self.assertEqual(outcome["kind"], "blocked")
            self.assertEqual(outcome["can_continue"], i < 3)
            if i < 3:
                self.c.discuss("登录", ["peer"], f"回应{i}", f"p{i + 2}", answer_to=d)
                [request] = self.peer.receive()["messages"]
                self.assertEqual(request["body"].count("检查接口"), 1)
                for n in range(i + 1):
                    self.assertIn(f"需要补充{n}", request["body"])
                    self.assertIn(f"回应{n}", request["body"])
                d = request["delivery"]
        with self.assertRaisesRegex(RoomError, "limit"):
            self.c.discuss("登录", ["peer"], "补充", "last", answer_to=d)

    def test_unclaimed_and_cross_identity_reports_fail(self):
        d = self.c.discuss("登录", ["peer"], "问题", "p1")["results"][0]["delivery"]
        with self.assertRaises(RoomError):
            self.reply(d, "progress", "no")
        self.peer.receive()
        for kind, body in (("launch", "no"), ("progress", "x" * 501), ("reply", "[ASK] spoof")):
            with self.assertRaises(RoomError):
                self.reply(d, kind, body)
        with self.assertRaises(RoomError):
            Contact(self.other).report(d, "blocked", "no")
        self.reply(d, "reply", "done")
        with self.assertRaises(RoomError):
            self.reply(d, "progress", "late")
        self.c.send("peer", "direct", "single", wait=0)
        d = self.peer.receive()["messages"][0]["delivery"]
        self.peer.reply(d, "[ASK] literal")
        self.assertEqual(self.c.result("peer", "single")["answer"], "[ASK] literal")

    def test_handoff_only_explicit_source_and_preview_never_claims(self):
        d = self.ask()
        self.reply(d, "reply", "evidence" + "abc" * 400)
        self.c.discuss("登录", ["peer"], "private", "hidden")
        args = {
            "to": "other",
            "topic": "登录",
            "key": "pack",
            "goal": "完善登录",
            "next_step": "列出风险",
            "new": False,
        }
        preview = self.c.handoff(**args, preview=True)
        self.assertNotIn("evidence", preview["brief"])
        with self.assertRaises(RoomError):
            self.c.handoff(**args, source="hidden", preview=True)
        preview = self.c.handoff(**args, preview=True, source="p1")
        self.assertIn("evidence", preview["brief"])
        self.assertNotIn("private", preview["brief"])
        self.assertLess(len(preview["brief"]), 550)
        self.assertFalse(self.other.receive()["messages"])
        self.assertEqual(len(self.me.receive()["messages"]), 1)
        sent = self.c.handoff(**args, source="p1")
        self.assertEqual(sent["kind"], "handoff")
        self.assertEqual(self.other.receive()["messages"][0]["body"], preview["brief"])

    def test_handoff_to_new_chat_is_pinned_and_idempotent(self):
        self.s.bind("ag", "antigravity", str(uuid.uuid4()), str(uuid.uuid4()))
        self.s.bind("cd", "codex", str(uuid.uuid4()))
        ag, cd = map(self.s.agent, ("ag", "cd"))
        args = {"to": "cd", "topic": "登录", "key": "login", "goal": "测试", "next_step": "列出用例"}
        with self.assertRaises(RoomError):
            mcp.call(ag, "handoff", args, simple=True)
        with patch.object(chats, "_launch") as launch:
            for _ in range(2):
                result = mcp.call(ag, "handoff", args, chat_target=cd, simple=True)
                self.assertEqual((result["chat"], result["kind"]), ("login", "handoff"))
            self.assertEqual(launch.call_count, 1)
            self.assertFalse(cd.receive()["messages"])
            self.assertEqual(chats.recent(ag, cd)["chats"][0]["topic"], "登录")
