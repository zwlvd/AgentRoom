import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from agentroom import native, pairing
from agentroom.store import RoomError, Store


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        # Windows sandbox TEMP can contain shell metacharacters forbidden in hook commands.
        t = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(t.cleanup)
        self.root = Path(t.name) / "workspace"
        self.root.mkdir()
        self.s = Store(self.root, Path(t.name) / "data")
        self.s.bind("owner")
        self.owner = self.s.agent("owner")

    def test_automatic_pairing_bound_to_phrase_and_root(self):
        job = pairing.prepare(self.s, "desk", "cursor", "local", True)
        code = job["phrase"].split()[-1]
        sid = str(uuid.uuid4())
        data = {
            "workspace_roots": [str(self.root)],
            "conversation_id": sid,
            "hook_event_name": "beforeSubmitPrompt",
            "prompt": job["phrase"],
        }
        for altered in (
            {"prompt": "another"},
            {"workspace_roots": [str(self.root.parent)]},
            {"hook_event_name": "stop"},
        ):
            pairing.handle(self.s, "desk", code, dict(data, **altered))
            with self.assertRaises(RoomError):
                self.s.identity("desk")
        pairing.handle(self.s, "desk", code, data)
        self.assertEqual(self.s.identity("desk")["session"], sid)
        pairing.handle(self.s, "desk", code, dict(data, conversation_id=str(uuid.uuid4())))
        self.assertEqual(self.s.identity("desk")["session"], sid)
        self.assertEqual(self.s.events()[0]["operation"], "pair")

    def test_expired_challenge(self):
        job = pairing.prepare(self.s, "desk", "antigravity", "local", False)
        data = {
            "workspacePaths": [str(self.root)],
            "conversationId": str(uuid.uuid4()),
            "hookEventName": "PreInvocation",
            "lastUserInput": job["phrase"],
        }
        with patch("agentroom.pairing.time.time", return_value=10**11):
            pairing.handle(self.s, "desk", job["phrase"].split()[-1], data)
        with self.assertRaises(RoomError):
            self.s.identity("desk")

    def test_automatic_followup_is_not_idle_wake(self):
        sid = str(uuid.uuid4())
        self.s.bind("desk", "antigravity", sid)
        ag = self.s.agent("desk")
        self.owner.send_message("t", ["desk"], "review")
        stop = {
            "workspacePaths": [str(self.root)],
            "conversationId": sid,
            "hookEventName": "Stop",
            "fullyIdle": True,
            "terminationReason": "NO_TOOL_CALL",
            "executionNum": 0,
        }
        self.assertFalse(native.hook(ag, dict(stop, continuationActive=True), True))
        self.assertFalse(native.hook(ag, dict(stop, terminationReason="USER_CANCELED"), True))
        self.assertEqual(native.hook(ag, stop, True)["decision"], "continue")
        self.assertFalse(native.hook(ag, stop, True))

    def test_unsent_recovery_and_stop(self):
        self.s.bind("desk", "cursor", str(uuid.uuid4()))
        ag = self.s.agent("desk")
        self.owner.send_message("t", ["desk"], "review")
        d = native.dispatch(ag)["delivery"]
        native.unreserve(ag, d)
        self.assertEqual(native.dispatch(ag)["delivery"], d)
        ag.receive()
        with self.assertRaises(RoomError):
            native.unreserve(ag, d)
        self.owner.close_discussion("t", "stop")
        with self.assertRaises(RoomError):
            native.check(ag, d)
        ag.confirm_stopped(d)
        ag.reply(d, "late")
        self.assertFalse(self.owner.receive()["messages"])

    def test_stdio_uses_pinned_identity_outside_repo(self):
        server = native.config(self.owner, "mcp")["mcpServers"]["agentroom"]
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_agents"}},
        ]
        result = subprocess.run(
            [server["command"], *server["args"]],
            cwd=self.root,
            capture_output=True,
            input="\n".join(map(json.dumps, requests)) + "\n",
            text=True,
            encoding="utf8",
            timeout=15,
            check=True,
        )
        lines = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([r["id"] for r in lines], [1, 2, 3])
        self.assertEqual(json.loads(lines[-1]["result"]["content"][0]["text"])["self"], "owner")
        self.assertEqual(len(self.s.events()), 3)

    def test_three_process_roles_share_artifacts_and_test(self):
        # Three simulated participants write real independent files with an existing user-owned baseline.
        baseline = self.root / "notes.txt"
        baseline.write_text("keep", encoding="utf-8")
        changes = {
            "author": ("maths.py", "def double(x): return x * 2\n"),
            "reviewer": ("test_maths.py", "from maths import double\nassert double(21) == 42\n"),
            "writer": ("usage.md", "Call double(21) for 42."),
        }
        for name in changes:
            self.s.bind(name)
        self.owner.send_message("build", list(changes), "review only", needs_reply=False)
        self.assertEqual(set(self.root.iterdir()), {baseline})

        def edit(name):
            worker = self.s.agent(name)
            path, source = changes[name]
            info = self.owner.assign_task("build", name, "implement", [path])
            task = info["task"]
            delivery = info["deliveries"][0]["id"]
            worker.receive(delivery=delivery)
            worker.update_task(task, "running")
            self.assertTrue(worker.claim_file(task, path, expected="missing")["claimed"])
            (self.root / path).write_text(source, encoding="utf-8")
            worker.release_file(task, path)
            worker.update_task(task, "review", f"created {path}")
            worker.reply(delivery, path)
            return task

        with ThreadPoolExecutor(max_workers=3) as pool:
            tasks = list(pool.map(edit, changes))
        subprocess.run([sys.executable, "test_maths.py"], check=True, cwd=self.root, timeout=10)
        for task in tasks:
            self.owner.update_task(task, "done")
        self.assertEqual(baseline.read_text(encoding="utf-8"), "keep")
        self.assertEqual(len(self.owner.receive()["messages"]), 3)
