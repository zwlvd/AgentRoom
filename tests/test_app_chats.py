"""App surface contract. No interactive clients, network or personal data."""

import json
import os
import subprocess
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from agentroom import antigravity, app_chats, chat_hosts, chats, mcp, native, sidecar
from agentroom.store import RoomError, Store, uid


def fresh():
    return str(uuid.uuid4())


class AppChats(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "测试 lab"
        self.root.mkdir()
        self.s = Store(self.root, self.base / "state")
        self.s.bind("codex", "codex", fresh())
        self.s.bind("ag", "antigravity", fresh(), fresh())
        self.cd, self.ag = self.s.agent("codex"), self.s.agent("ag")
        self.sid = fresh()
        self.args = {"chat": "Design42", "key": "q1", "body": "First question", "wait": 0}
        self.launch = self.mock(chats, "_launch")
        self.mock(chat_hosts, "project").return_value = self.ag.binding["instance"]
        self.mock(antigravity, "agentapi").return_value = ["agentapi"]
        self.mock(Path, "home").return_value = self.base
        self.api = self.mock(antigravity, "api_call")
        self.api.side_effect = self.reply
        self.meta = {"projectId": self.ag.binding["instance"], "workspaceUris": [self.root.as_uri()]}

    def mock(self, obj, name):
        p = patch.object(obj, name)
        self.addCleanup(p.stop)
        return p.start()

    def reply(self, args):
        if args[1] == "new-conversation":
            self.assertEqual(args[2], "--title=AgentRoom Design42")
            self.assertIn("First question", args[3])
            job = native.WAKE.match(args[3])[1]
            self.transcript(job)
            response = {"newConversation": {"conversationId": self.sid}}
        elif args[1] == "get-conversation-metadata":
            response = {"conversationMetadata": {"metadata": self.meta}}
        else:
            self.assertEqual(args[1:4], ["send-message", "--as-user", self.sid])
            response = {"sendMessage": {"recipientId": self.sid}}
        return subprocess.CompletedProcess([], 0, json.dumps({"response": response}), "")

    def transcript(self, job):
        log = self.base / ".gemini/antigravity/brain" / self.sid / ".system_generated/logs/transcript.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        entries = [
            {
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\n[AgentRoom AR-" + job + "] demo",
            },
            {
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "content": "AR-" + job + " response",
                "status": "DONE",
            },
        ]
        log.write_text("\n".join(map(json.dumps, entries)), encoding="utf-8")
        return log

    def register(self, budget=4):
        with self.cd.tx() as db:
            chats._tables(db)
        return app_chats._register(self.cd, self.ag, 120, budget)

    def ask(self, **kwargs):
        return mcp.call(self.cd, "new_chat", {**self.args, **kwargs}, chat_target=self.ag)

    def test_app_default_no_silent_cli_fallback(self):
        self.assertNotIn("app_status", mcp.methods(self.cd))
        self.assertNotIn("app_status", mcp.methods(self.ag, chat_target=self.cd))
        self.assertEqual(mcp.call(self.cd, "app_status", {}, chat_target=self.ag)["state"], "not_configured")
        with self.assertRaisesRegex(RoomError, "not_configured"):
            self.ask()
        self.launch.assert_not_called()
        self.assertEqual(self.ask(surface="cli")["surface"], "cli")
        self.launch.assert_called_once()
        self.register()
        self.assertEqual(self.ask()["surface"], "cli")  # old key still belongs to its CLI chat
        with self.assertRaisesRegex(RoomError, "surface"):
            self.ask(surface="app")

    def test_app_only_claim_once_and_original_pair_preserved(self):
        token = self.register(1)
        before = self.ag.binding.copy()
        first = self.ask()
        self.assertEqual(first["surface"], "app")
        self.assertEqual(first["title"], "AgentRoom Design42")
        self.assertEqual(self.ask()["id"], first["id"])
        with self.assertRaisesRegex(RoomError, "exhausted"):
            self.ask(chat="another")
        self.launch.assert_not_called()
        self.assertEqual(app_chats._tick(self.cd, self.ag, token, 3), [first["id"]])
        chats.work(self.s, first["id"])
        chats.work(self.s, first["id"], "wrong")
        self.api.assert_not_called()
        chats.work(self.s, first["id"], token)
        chats.work(self.s, first["id"], token)
        self.assertEqual(self.api.call_count, 2)
        self.assertEqual(self.ask()["answer"], "response")
        self.assertEqual(self.s.identity("ag"), before)
        listing = chats.recent(self.cd, self.ag)["chats"]
        self.assertEqual(listing[0]["surface"], "app")
        self.assertNotIn(self.sid, str(listing))
        with self.s.tx(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 0)

    def test_listener_offline_stop_and_rebind(self):
        token = self.register()
        first = self.ask()
        self.assertEqual(app_chats.stop(self.cd, self.ag)["state"], "stopped")
        self.assertEqual(self.ask()["state"], "failed")
        chats.work(self.s, first["id"], token)
        self.api.assert_not_called()
        with self.assertRaisesRegex(RoomError, "stopped"):
            self.ask(chat="second")
        token = self.register()
        with self.cd.tx() as db:
            db.execute("UPDATE app_listeners SET heartbeat=0")
        self.assertIsNone(app_chats._tick(self.cd, self.ag, token, 3))
        with self.assertRaisesRegex(RoomError, "offline"):
            self.ask(chat="second")
        self.s.bind("ag", "antigravity", fresh(), fresh(), replace=True)
        with self.assertRaisesRegex(RoomError, "Expired"):
            app_chats._tick(self.cd, self.ag, token, 3)
        self.launch.assert_not_called()

    def test_wrong_project_or_nested_or_hidden_cannot_bind(self):
        for bad in (
            {"rootConversationId": fresh()},
            {"parentConversationId": fresh()},
            {"projectId": fresh()},
            {"workspaceUris": [self.base.as_uri()]},
            {"isArchived": True},
            {"isHidden": True},
        ):
            with self.subTest(bad=bad), self.assertRaises(RoomError):
                antigravity.verify(self.ag, {**self.meta, **bad}, self.sid)
        token = self.register()
        self.meta["projectId"] = fresh()
        job = self.ask()
        chats.work(self.s, job["id"], token)
        self.assertEqual(self.ask()["state"], "unconfirmed")
        self.assertIsNone(chats.recent(self.cd, self.ag, show_session=True)["chats"][0]["session"])

    def test_follow_uses_separate_grant_and_ignores_human_text(self):
        token = self.register()
        chats.work(self.s, self.ask()["id"], token)
        second = {**self.args, "key": "q2", "body": "Ask again"}
        with self.assertRaisesRegex(RoomError, "temporary-sidecar"):
            mcp.call(self.cd, "continue_chat", second, chat_target=self.ag)
        follow = mcp.call(self.cd, "continue_chat", second, sidecar=self.ag, chat_target=self.ag)
        job = follow["id"]
        key = "agentroom-" + uid()
        with self.cd.tx() as db:
            db.execute("UPDATE chat_turns SET state='running' WHERE id=?", (job,))
            db.execute("INSERT INTO app_followups VALUES(?,?,?,0)", (job, key, time.time() + 40))
        with patch.dict(os.environ, ANTIGRAVITY_LS_ADDRESS="test"):
            sidecar.app_child(self.s, job, key)
            sidecar.app_child(self.s, job, key)
        self.assertEqual(len([a for a in self.api.call_args_list if a.args[0][1] == "send-message"]), 1)
        self.assertIn("Ask again", self.api.call_args.args[0][-1])
        log = self.transcript(job)
        with log.open("a", encoding="utf-8") as f:
            for item in (
                {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "My next question"},
                {"type": "PLANNER_RESPONSE", "source": "MODEL", "content": "AR-" + job + " unrelated"},
            ):
                f.write("\n" + json.dumps(item))
        self.assertFalse(native._last_answer({"transcriptPath": log}, self.sid, job))
        self.assertEqual(app_chats.await_answer(self.sid, job), "response")

    def test_app_listener_proves_destination_before_accepting_work(self):
        with (
            patch.object(Path, "cwd", return_value=self.root),
            patch.object(app_chats, "create", side_effect=RoomError("wrong project")),
            self.assertRaisesRegex(RoomError, "wrong project"),
        ):
            app_chats.listen(self.cd, self.ag, 600, 1)
        self.assertEqual(app_chats.status(self.cd, self.ag)["state"], "not_configured")
