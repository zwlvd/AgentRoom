"""Run exactly the portable scripts that a skill consumer gets, outside the checkout."""

import json
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from agentroom import native, skill, standby
from agentroom.store import RoomError, Store


class SkillTests(unittest.TestCase):
    def setUp(self):
        # Install outside the checkout so file watchers cannot index a half-written skill.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "项目 #1"
        self.root.mkdir()
        self.home = self.base / "room data"
        self.parent = self.base / "skills"
        self.install = self.parent / skill.NAME
        self.script = self.install / "scripts" / "room.py"
        self.me = ("--as", "lead", "--generation", "1")

    def cli(self, *args, stdin=None, error=None):
        p = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                str(self.script),
                "-w",
                str(self.root),
                "--home",
                str(self.home),
                *args,
            ],
            input=stdin,
            check=False,
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        if error:
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertIn(error, p.stderr)
        else:
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(p.stdout)

    def test_install_idempotent_preserves_edits_and_never_creates_project(self):
        self.assertEqual(skill.package(self.parent)["status"], "installed")
        self.script.write_bytes(self.script.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(skill.package(self.parent)["status"], "unchanged")
        (self.root / "agentroom.py").write_text("raise RuntimeError('shadow')", encoding="utf-8")
        self.assertEqual(self.cli("status")["state"], "not_configured")
        self.cli(*self.me, "call", "list_agents", error="not configured")
        self.assertFalse(self.home.exists())
        path = self.install / "SKILL.md"
        path.write_text("local edit", encoding="utf-8")
        with self.assertRaises(RoomError):
            skill.package(self.parent)
        self.assertEqual(path.read_text(encoding="utf-8"), "local edit")
        upgraded = skill.package(self.parent, upgrade=True)
        self.assertEqual((Path(upgraded["backup"]) / "SKILL.md").read_text(encoding="utf-8"), "local edit")
        self.assertEqual(skill.package(self.parent)["status"], "unchanged")

    def test_install_retries_only_transient_windows_rename_failure(self):
        source = Mock()
        error = PermissionError("temporarily locked")
        error.winerror = 5
        source.rename.side_effect = [error, self.install]
        with patch.object(skill.time, "sleep") as wait:
            self.assertEqual(skill._rename(source, self.install), self.install)
            wait.assert_called_once()
        self.install.mkdir(parents=True)
        source.rename.side_effect = error
        with self.assertRaises(PermissionError):
            skill._rename(source, self.install)
        self.assertEqual(source.rename.call_count, 3)

    def test_zip_can_exchange_and_acknowledge_messages_without_pip(self):
        archive = self.base / "agentroom.zip"
        skill.package(archive=archive)
        with self.assertRaises(FileExistsError):
            skill.package(archive=archive)
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
            self.assertEqual(set(names), {f"{skill.NAME}/{name}" for name in skill.files()})
            self.assertFalse(any("guard.js" in name or ".sqlite" in name for name in names))
            z.extractall(self.parent)
        s = Store(self.root, self.home)
        self.assertEqual(self.cli("status")["state"], "unpaired")
        s.bind("lead")
        s.bind("peer")
        msg = {"topic": "q", "targets": ["peer"], "body": "复核空输入", "key": "q1"}
        sent = self.cli(*self.me, "call", "send_message", "-", stdin=json.dumps(msg, ensure_ascii=False))
        got = self.cli("--as", "peer", "call", "receive", '{"topic":"q"}')["messages"][0]
        self.assertEqual(got["body"], msg["body"])
        self.assertEqual(got["delivery"], sent["deliveries"][0]["id"])
        self.cli("--as", "peer", "call", "reply", json.dumps({"delivery": got["delivery"], "body": "OK"}))
        reply = self.cli(*self.me, "call", "receive", '{"topic":"q"}')["messages"][0]
        self.assertEqual((reply["sender"], reply["parent"], reply["body"]), ("peer", sent["seq"], "OK"))
        ack = self.cli(*self.me, "call", "acknowledge", json.dumps({"delivery": reply["delivery"]}))
        self.assertTrue(ack["first"])
        self.cli(*self.me, "call", "dispatch", error="invalid choice")
        s.bind("lead", session="new", replace=True)
        self.cli(*self.me, "call", "list_agents", error="Expired binding")

    def test_portable_clarification_receipt_and_handoff(self):
        skill.package(self.parent)
        store = Store(self.root, self.home)
        for name in ("lead", "one", "two"):
            store.bind(name)
        lead, one, two = [("--as", name + ":1") for name in ("lead", "one", "two")]
        self.cli(*lead, "discuss", "登录", "q", "设计流程", "--to", "one:1", "--notify", "attention")
        item = self.cli(*one, "call", "receive")["messages"][0]
        self.cli(*one, "report", item["delivery"], "ask", "范围？")
        [receipt] = self.cli(*lead, "updates")["events"]
        self.assertEqual(receipt["key"], "q")
        self.assertFalse(self.cli(*lead, "updates", "--ack", receipt["token"])["events"])
        self.cli(*lead, "discuss", "登录", "q2", "仅邮箱", "--to", "one:1", "--answer-to", item["delivery"])
        item = self.cli(*one, "call", "receive")["messages"][0]
        self.assertIn("设计流程", item["body"])
        self.cli(*one, "report", item["delivery"], "reply", "邮箱验证码")
        handoff = (*lead, "handoff", "two:1", "登录", "h", "测试", "列出用例", "--original", "--source", "q2")
        preview = self.cli(*handoff, "--preview")
        self.assertFalse(self.cli(*two, "call", "receive")["messages"])
        self.cli(*handoff)
        [item] = self.cli(*two, "call", "receive")["messages"]
        self.assertIn("邮箱验证码", item["body"])
        self.assertEqual(item["body"], preview["brief"])

    def test_portable_discussion_survives_process_exit(self):
        archive = self.base / "agentroom.zip"
        skill.package(archive=archive)
        with zipfile.ZipFile(archive) as z:
            z.extractall(self.parent)
        s = Store(self.root, self.home)
        for name in ("lead", "one", "two"):
            s.bind(name)
        args = ("--as", "lead:1")
        send = (*args, "discuss", "空值", "q1", "空输入？", "--to", "one:1", "two:1")
        self.assertEqual(self.cli(*send)["pending"], ["one", "two"])
        # Every invocation runs in a separate isolated interpreter outside the source checkout.
        for name in ("one", "two"):
            peer = ("--as", name + ":1", "call")
            [item] = self.cli(*peer, "receive")["messages"]
            self.cli(*peer, "reply", json.dumps({"delivery": item["delivery"], "body": name}))
        self.assertEqual(self.cli(*args, "discussion")["topics"][0]["unread"], 2)
        done = self.cli(*args, "discussion", "空值", "q1")
        self.assertTrue(done["complete"])
        self.assertEqual([r["answer"] for r in done["results"]], ["one", "two"])
        self.assertEqual(self.cli(*send)["id"], done["id"])
        for row in done["results"]:
            self.cli(*args, "ack", row["reply_delivery"])
        self.assertEqual(self.cli(*args, "discussion")["topics"][0]["unread"], 0)
        self.assertFalse(s.agent("one").receive()["messages"])

    def test_packaged_native_worker_exits_on_expired_job_without_starting_a_host(self):
        from agentroom import chats, contact

        skill.package(self.parent)
        s = Store(self.root, self.home)
        s.bind("lead")
        s.bind("ag", "antigravity", str(uuid.uuid4()))
        channel = contact.Contact(s.agent("lead"), sidecar=s.agent("ag"))
        with patch.object(chats, "_launch") as launch:
            channel.discuss("test", ["ag"], "expired", "k")
        with s.tx() as db:
            db.execute("UPDATE discussion_rounds SET created=created-120")
        worker = self.script.parent / "_runtime" / "agentroom" / "chat_worker.py"
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                str(worker),
                str(self.root),
                str(self.home),
                launch.call_args.args[1],
            ],
            cwd=self.root,
            check=True,
            timeout=12,
            capture_output=True,
        )
        result = self.cli("--as", "lead:1", "discussion", "test", "k")
        self.assertEqual(result["results"][0]["state"], "cancelled")
        self.assertFalse(s.agent("ag").receive()["messages"])

    def test_codex_retry_in_the_installed_skill_requires_no_further_dispatch(self):
        skill.package(self.parent)
        s = Store(self.root, self.home)
        s.bind("lead")
        s.bind("cd", "codex", str(uuid.uuid4()))
        cd = s.agent("cd")
        item = s.agent("lead").send_message("demo", ["cd"], "review", key="k")
        d = item["deliveries"][0]["id"]
        native.reserve(cd, d)
        native._accept(cd, d)
        cd.reply(d, "verified")
        command = (*self.me, "ask-codex", "cd", "demo", "k", "review", "--target-generation")
        self.cli(*command, "2", error="Expired binding")
        result = self.cli(*command, "1")
        self.assertEqual((result["answer"], result["attempts"], result["confirmed"]), ("verified", 1, True))

    def paired(self):
        skill.package(self.parent)
        s = Store(self.root, self.home)
        s.bind("lead")
        s.bind("cu", "cursor", str(uuid.uuid4()))
        cu = s.agent("cu")
        standby.start(cu, "review", "lead", ttl=60, rounds=2, window=15)
        return s.agent("lead"), cu

    def test_app_skill_reports_readiness_and_reserves_without_a_cli_fallback(self):
        from agentroom import app_chats, chats

        skill.package(self.parent)
        s = Store(self.root, self.home)
        s.bind("cd", "codex", str(uuid.uuid4()))
        s.bind("ag", "antigravity", str(uuid.uuid4()), str(uuid.uuid4()))
        who = ("--as", "cd", "--generation", "1")
        target = ("--target-generation", "1")
        status = (*who, "app-status", "ag", *target)
        self.assertEqual(self.cli(*status)["state"], "not_configured")
        command = (*who, "new-chat", "ag", "topic", "q1", "Question", *target, "--wait", "0")
        self.cli(*command, error="not_configured")
        with s.tx() as db:
            chats._tables(db)
        app_chats._register(s.agent("cd"), s.agent("ag"), 120, 2)
        self.assertEqual(self.cli(*status)["state"], "ready")
        first = self.cli(*command)
        self.assertEqual((first["surface"], first["title"]), ("app", "AgentRoom topic"))
        self.assertEqual(self.cli(*command)["id"], first["id"])
        self.assertEqual(self.cli(*status)["remaining"], 1)
        self.cli("--as", "ag", "--generation", "1", "app-stop", "cd", "--sender-generation", "1")
        self.assertEqual(self.cli(*status)["state"], "stopped")

    def test_standalone_chat_tools_read_pinned_results_without_relaunching(self):
        from agentroom import chats

        skill.package(self.parent)
        s = Store(self.root, self.home)
        s.bind("ag", "antigravity", str(uuid.uuid4()), str(uuid.uuid4()))
        s.bind("cd", "codex", str(uuid.uuid4()))
        who = ("--as", "ag", "--generation", "1")
        dest = ("--target-generation", "1")
        self.assertFalse(self.cli(*who, "list-chats", "cd", *dest)["chats"])
        self.cli(*who, "continue-chat", "cd", "demo", "q2", "hello", *dest, error="Unknown chat")
        self.cli(
            *who,
            "new-chat",
            "cd",
            "demo",
            "q1",
            "review",
            "--target-generation",
            "2",
            error="Expired binding",
        )
        with patch.object(chats, "_launch"):
            sent = chats.ask(s.agent("ag"), s.agent("cd"), "demo", "review", "q1", 0, create=True)
        check = self.cli(*who, "new-chat", "cd", "demo", "q1", "review", *dest, "--wait", "0")
        self.assertEqual(check["id"], sent["id"])
        self.assertEqual(self.cli(*who, "chat-status", "cd", "demo", "q1", *dest), check)
        self.assertNotIn("session", self.cli(*who, "list-chats", "cd", *dest)["chats"][0])

    def test_compact_skill_status_send_result_and_receipt_without_pip(self):
        skill.package(self.parent)
        s = Store(self.root, self.home)
        s.bind("cd", "codex", str(uuid.uuid4()))
        s.bind("ag", "antigravity", str(uuid.uuid4()), str(uuid.uuid4()))
        s.bind("peer")
        status = self.cli("--as", "cd", "status")
        ag = next(row for row in status["agents"] if row["name"] == "ag")
        self.assertEqual(
            (ag["address"], ag["original"], ag["new"]), ("ag:1", "needs_sidecar", "not_configured")
        )
        actor = ("--as", "cd:1")
        self.cli(*actor, "send", "ag:1", "r9", "问", error="Sidecar")
        self.cli(*actor, "send", "peer:2", "r9", "问", error="Expired binding")
        sent = self.cli(*actor, "send", "peer:1", "r9", "问", "--wait", "0")
        peer = s.agent("peer")
        only = peer.receive()["messages"]
        self.assertEqual([sent["delivery"]], [r["delivery"] for r in only])
        peer.reply(only[0]["delivery"], "答")
        result = self.cli(*actor, "result", "peer:1", "r9")
        self.assertEqual(result["answer"], "答")
        self.assertTrue(self.cli(*actor, "ack", result["reply_delivery"])["first"])

    def test_expiry_never_enqueues_or_reveals_session(self):
        lead, cu = self.paired()
        with cu.tx() as db:
            db.execute("UPDATE cursor_standby SET expires=0")
        status = self.cli("status")
        self.assertNotIn(cu.binding["session"], json.dumps(status))
        self.assertEqual(status["agents"][0]["last_standby"]["state"], "expired")
        self.cli(*self.me, "ask", "review", "r0", "hello", "--wait", "0", error="expired")
        self.assertEqual(lead.standby_status("review")["sent"], 0)

    def test_standby_timeout_retry_and_second_round_with_simulated_hook(self):
        lead, cu = self.paired()
        data = {
            "conversation_id": cu.binding["session"],
            "workspace_roots": [str(self.root)],
            "status": "completed",
        }

        def hook(event, **fields):
            return native.hook(cu, dict(data, hook_event_name=event, **fields), True)

        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                for i in range(2):
                    waiter = pool.submit(hook, "stop", loop_count=i)
                    deadline = time.monotonic() + 7
                    while time.monotonic() < deadline and lead.standby_status("review")["state"] != "ready":
                        time.sleep(0.05)
                    peer = self.cli("status")["agents"][0]
                    self.assertEqual(peer["standby"]["state"], "ready")
                    args = (*self.me, "ask", "review", f"r{i}", f"测试 {i}", "--wait", "0")
                    first = self.cli(*args)
                    self.assertFalse(first["confirmed"])
                    prompt = waiter.result(timeout=5)["followup_message"]
                    tag = "AR-" + first["delivery"]
                    self.assertIn(tag, prompt)
                    hook("beforeSubmitPrompt", prompt=prompt)
                    hook("afterAgentResponse", text=f"{tag} 答案 {i}")
                    retry = self.cli(*args)
                    self.assertTrue(retry["confirmed"])
                    self.assertEqual(retry["delivery"], first["delivery"])
                    self.assertEqual(retry["answer"], f"答案 {i}")
                    self.assertEqual(retry["attempts"], 1)
                    self.assertFalse(lead.receive("review")["messages"])
                self.assertEqual(lead.standby_status("review")["sent"], 2)
            finally:
                lead.close_discussion("review", "test ended")
