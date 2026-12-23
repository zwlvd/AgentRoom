"""Same-project chats, with mocked host boundaries and real SQLite transactions."""

import json
import subprocess
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from agentroom import chat_hosts, chats, codex, mcp, native
from agentroom.store import RoomError, Store, uid


def sid():
    return str(uuid.uuid4())


class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "测试 project"
        self.root.mkdir()
        self.s = Store(self.root, self.base / "state")
        self.project = sid()
        self.s.bind("cd", "codex", sid())
        self.s.bind("ag", "antigravity", sid(), self.project)
        self.s.bind("other")
        self.cd, self.ag = self.s.agent("cd"), self.s.agent("ag")
        self.args = {"chat": "demo", "body": "review", "key": "q1", "wait": 0}
        self.launch = self.mock(chats, "_launch")
        self.mock(native, "executable").return_value = "exe"
        self.session = sid()

    def mock(self, obj, method):
        p = patch.object(obj, method)
        self.addCleanup(p.stop)
        return p.start()

    def ask(self, method="new_chat", **kwargs):
        return mcp.call(self.ag, method, {**self.args, **kwargs}, chat_target=self.cd)

    def answer(self, job, session=None):
        def fake(exe, target, old, job_id, prompt, verify, label):
            self.assertIn("[AgentRoom AR-" + job_id + "]", prompt)
            self.assertIn("no tools or edits", prompt)
            self.assertEqual(old, self.session if "round 2" in prompt else None)
            verify(session or self.session)
            return "OK"

        with patch.object(chat_hosts, "codex_turn", side_effect=fake) as host:
            chats.work(self.s, job)
            chats.work(self.s, job)
            host.assert_called_once()

    def test_mcp_new_capabilities_require_separate_grant(self):
        methods = {"new_chat", "continue_chat", "chat_status", "list_chats"}
        self.assertTrue(methods.isdisjoint(mcp.methods(self.ag, codex=self.cd)))
        self.assertTrue(methods.isdisjoint(mcp.methods(self.cd, sidecar=self.ag)))
        self.assertTrue(methods <= mcp.methods(self.ag, chat_target=self.cd).keys())
        cfg = native.config(self.cd, "mcp", allow_chat="ag")["mcpServers"]["agentroom"]
        self.assertEqual(cfg["args"][-3:], ["--chat", "ag", "1"])
        self.assertNotIn("--sidecar", cfg["args"])
        self.assertEqual(chats.recent(self.ag, self.cd)["chats"], [])
        with self.assertRaises(RoomError):
            chats.status(self.ag, self.cd, "demo", "q1")
        other = Store(self.base, self.base.parent / ("state-" + uid()), access="ro")
        with self.assertRaises(RoomError):
            chats.check_pair(self.ag, type(self.cd)(other, self.cd.binding))
        with self.assertRaises(RoomError):
            native.config(self.cd, "mcp", allow_chat="other")
        for bad in [
            {"session": sid()},
            {"target": "other"},
            {"body": ""},
            {"chat": "../bad"},
            {"wait": -1},
            {"wait": 61},
            {"wait": True},
        ]:
            with self.assertRaises((RoomError, ValueError)):
                self.ask(**bad)
        self.launch.assert_not_called()

    def test_duplicate_and_concurrent_requests_are_read_only(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(lambda _: self.ask(), range(6)))
        self.assertEqual(len({r["id"] for r in rows}), 1)
        self.launch.assert_called_once()
        for call in [
            lambda: self.ask(key="new"),
            lambda: self.ask(body="changed"),
            lambda: self.ask("continue_chat"),
            lambda: self.ask("continue_chat", key="q2"),
            lambda: self.ask("continue_chat", chat="missing"),
        ]:
            with self.assertRaises(RoomError):
                call()
        self.answer(rows[0]["id"])
        self.assertEqual(self.ask()["answer"], "OK")
        second = self.ask("continue_chat", key="q2", body="again")
        self.answer(second["id"])
        self.assertEqual(chats.status(self.ag, self.cd, "demo", "q2")["round"], 2)
        self.assertTrue(chats.status(self.ag, self.cd, "demo", "q2")["confirmed"])
        self.assertEqual(self.launch.call_count, 2)
        listing = mcp.call(self.ag, "list_chats", {}, chat_target=self.cd)["chats"]
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["key"], "q2")
        self.assertNotIn(self.session, json.dumps(listing))
        self.assertEqual(
            chats.recent(self.ag, self.cd, show_session=True)["chats"][0]["session"], self.session
        )
        self.assertEqual(chats.recent(self.cd, self.ag)["chats"], [])
        self.assertNotIn("review", json.dumps(self.s.events()))
        with self.s.tx(write=False) as db:
            for table in ("messages", "deliveries"):
                self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_rebinding_invalidates_worker_and_old_label(self):
        job = self.ask()["id"]
        self.s.bind("cd", "codex", sid(), replace=True)
        with patch.object(chat_hosts, "codex_turn") as host:
            chats.work(self.s, job)
            host.assert_not_called()
        with self.assertRaises(RoomError):
            self.ask()
        with self.assertRaises(RoomError):
            chats.status(self.ag, self.s.agent("cd"), "demo", "q1")
        self.assertEqual(chats.recent(self.ag, self.s.agent("cd"))["chats"], [])

    def test_reused_original_id_or_wrong_continuation_never_confirms(self):
        self.answer(self.ask()["id"], self.cd.binding["session"])
        self.assertEqual(self.ask()["state"], "unconfirmed")
        self.answer(self.ask(chat="valid")["id"])
        second = self.ask("continue_chat", chat="valid", key="q2")
        self.answer(second["id"], sid())
        self.assertFalse(chats.status(self.ag, self.cd, "valid", "q2")["confirmed"])
        with self.assertRaises(RoomError):
            self.ask("continue_chat", chat="valid", key="q3")
        self.assertEqual(self.launch.call_count, 3)

    def test_failed_or_expired_worker_never_relaunches(self):
        self.launch.side_effect = OSError()
        self.assertEqual(self.ask()["state"], "failed")
        self.launch.side_effect = None
        self.ask(chat="expired")
        with self.s.tx() as db:
            db.execute("UPDATE chat_turns SET started=0")
        self.assertEqual(self.ask(chat="expired")["state"], "unconfirmed")
        self.assertEqual(self.launch.call_count, 2)

    def test_codex_checks_project_before_writing(self):
        with patch.object(codex, "AppServer") as app:
            call = app.return_value.__enter__.return_value.call
            call.return_value = {"thread": {"id": self.session, "cwd": str(self.base)}}
            with self.assertRaisesRegex(RoomError, "workspace"):
                chat_hosts.codex_turn("exe", self.cd, None, uid(), "text", Mock(), "title")
            self.assertEqual(call.call_count, 1)
            self.assertEqual(
                call.call_args.args,
                ("thread/start", {"cwd": str(self.s.root), "sandbox": "read-only", "ephemeral": False}),
            )

    def test_ag_requires_exact_project_and_one_root(self):
        path = self.base / ".gemini" / "config" / "projects" / (self.project + ".json")
        path.parent.mkdir(parents=True)
        folder = {"gitFolder": {"folderUri": self.root.as_uri()}}
        with patch.object(Path, "home", return_value=self.base):
            for project, resources in [
                (sid(), [folder]),
                (self.project, []),
                (self.project, [folder, folder]),
                (self.project, [{"folder": {"folderUri": self.base.as_uri()}}]),
            ]:
                path.write_text(json.dumps({"id": project, "projectResources": {"resources": resources}}))
                with self.assertRaises(RoomError):
                    chat_hosts.project(self.ag)
            path.write_text(json.dumps({"id": self.project, "projectResources": {"resources": [folder]}}))
            self.assertEqual(chat_hosts.project(self.ag), self.project)

    def test_ag_body_is_one_argument_and_only_the_correlated_final_counts(self):
        job = uid()
        self.mock(chat_hosts, "project").return_value = self.project
        run = self.mock(subprocess, "run")

        def response(mark):
            result = {"status": "SUCCESS", "conversation_id": self.session, "response": "AR-" + mark + " OK"}
            lines = [
                {"event": "init", "init": {"cwd": str(self.root)}},
                {"event": "result", "result": result},
            ]
            return subprocess.CompletedProcess([], 0, "\n".join(json.dumps(v) for v in lines).encode(), b"")

        run.return_value = response(job)
        verify = Mock()
        args = ("exe", self.ag, self.session, job, "x\n--continue", verify, "t")
        self.assertEqual(chat_hosts.agy_turn(*args), "OK")
        verify.assert_called_once_with(self.session)
        argv = run.call_args.args[0]
        self.assertEqual(argv[-4:], ["--conversation", self.session, "--print", "x\n--continue"])
        self.assertEqual(argv[1:3], ["--project", self.project])
        self.assertNotIn("--dangerously-skip-permissions", argv)
        run.return_value = response(uid())
        with self.assertRaises(RoomError):
            chat_hosts.agy_turn(*args)
        run.return_value = subprocess.CompletedProcess([], 1, b"", b"private path: quota")
        with self.assertRaisesRegex(RoomError, "quota") as err:
            chat_hosts.agy_turn(*args)
        self.assertNotIn("private", str(err.exception))

    def test_antigravity_explicit_commands_require_grant_and_preserve_label(self):
        data = {
            "conversationId": self.ag.binding["session"],
            "hookEventName": "PreInvocation",
            "workspacePaths": [str(self.root)],
            "invocationNum": 0,
            "lastUserInput": "新开Codex Review1 简答",
        }
        cfg = native.config(self.ag, "hook", allow_chat="cd")
        self.assertIn("--chat cd 1", cfg["agentroom"]["PreInvocation"][0]["command"])
        self.assertEqual(native.hook(self.ag, data, codex_target=("cd", "1")), {})
        with patch.object(
            chats,
            "ask",
            return_value={"confirmed": True, "state": "replied", "answer": "hello", "key": "review1"},
        ) as ask:

            def invoke(text):
                return native.hook(self.ag, dict(data, lastUserInput=text), chat_target=("cd", "1"))

            self.assertFalse(invoke("问Codex Review1 简答"))
            self.assertIn("hello", str(invoke(data["lastUserInput"])))
            self.assertEqual(ask.call_args.args[2:], ("Review1", "简答", "review1"))
            self.assertTrue(ask.call_args.kwargs["create"])
            invoke("追问Codex Review1 Q2 再问")
            self.assertEqual(ask.call_args.args[2:], ("Review1", "再问", "q2"))
            self.assertFalse(ask.call_args.kwargs["create"])
            invoke("查询Codex Review1 Q2")
            self.assertEqual(ask.call_count, 2)

    def test_only_proven_preflight_disconnects_are_retried(self):
        self.mock(chat_hosts, "project").return_value = self.project
        run = self.mock(subprocess, "run")
        sleep = self.mock(chats.time, "sleep")
        failure = b"Eligibility check failed: Post service: EOF"
        run.return_value = subprocess.CompletedProcess([], 1, b"", failure)
        job = chats.ask(self.cd, self.ag, "first", "test", "q1", 0, create=True, surface="cli")
        chats.work(self.s, job["id"])
        self.assertEqual(chats.status(self.cd, self.ag, "first", "q1")["state"], "failed")
        self.assertEqual((run.call_count, sleep.call_count), (3, 2))
        run.reset_mock()
        run.return_value = subprocess.CompletedProcess([], 1, b'{"event":"init","init":{}}', failure)
        job = chats.ask(self.cd, self.ag, "second", "test", "q1", 0, create=True, surface="cli")
        chats.work(self.s, job["id"])
        self.assertEqual(chats.status(self.cd, self.ag, "second", "q1")["state"], "unconfirmed")
        run.assert_called_once()
