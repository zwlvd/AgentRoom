import json
import os
import subprocess
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from agentroom import antigravity as ag
from agentroom import background, listener, mcp, native, sidecar
from agentroom.store import RoomError, Store


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project = self.base / "test project"
        self.project.mkdir()
        self.store = Store(self.project, self.base / "state")
        self.store.bind("lead")
        self.pid = str(uuid.uuid4())
        self.sid = str(uuid.uuid4())
        self.store.bind("ag", "antigravity", self.sid, self.pid)
        self.store.bind("cu", "cursor", str(uuid.uuid4()))
        self.lead = self.store.agent("lead")
        self.ag = self.store.agent("ag")
        self.cu = self.store.agent("cu")
        self.uri = self.project.as_uri()
        self.meta = {
            "workspaceUris": [self.uri],
            "projectId": self.pid,
            "rootConversationId": self.sid,
            "workspaces": [{"workspaceFolderAbsoluteUri": self.uri}],
        }
        self.cfg = self.base / "config.json"
        (self.base / "sidecars").mkdir()
        self.cfg.write_bytes(b'{ "other" : [1,2] }\n')

    def ask(self, target="ag"):
        return self.lead.send_message("demo", [target], "review this")["deliveries"][0]["id"]

    def test_project_workspace_and_top_level_are_required(self):
        ag.verify(self.ag, self.meta)
        ag.verify(
            self.ag,
            dict(
                self.meta,
                workspaceUris=[self.uri[:9] + "%3A" + self.uri[10:] if os.name == "nt" else self.uri],
            ),
        )
        mismatch = self.base.as_uri()
        for update in (
            {"projectId": "other"},
            {"rootConversationId": "parent"},
            {"parentConversationId": "parent"},
            {"conversationId": "unrelated"},
            {"isBattleModeFork": True},
            {"subagentSpec": {"id": "child"}},
            {"nestingDepth": 1},
            {"workspaceUris": []},
            {"workspaceUris": [mismatch]},
            {"workspaceUris": [self.uri, self.uri]},
            {"workspaces": [{"workspaceFolderAbsoluteUri": mismatch}]},
            {"workspaceUris": ["https://example.invalid/test"]},
        ):
            with self.subTest(update=update), self.assertRaises(RoomError):
                ag.verify(self.ag, dict(self.meta, **update))

    def test_opt_in_mcp_tool_is_bound_to_sender_and_target(self):
        grant = native.config(self.lead, "mcp", allow_sidecar="ag")["mcpServers"]["agentroom"]
        self.assertEqual(grant["args"][-3:], ["--sidecar", "ag", "1"])
        self.assertNotIn("wake_antigravity", mcp.methods(self.lead))
        self.assertIn("wake_antigravity", mcp.methods(self.lead, self.ag))
        delivery = self.ask()
        other_sender = self.cu.send_message("demo", ["ag"], "different")["deliveries"][0]["id"]
        other_target = self.ask("cu")
        task = self.lead.assign_task("demo", "ag", "test", ["test.py"])["deliveries"][0]["id"]
        with patch.object(sidecar, "host_once", return_value={"status": "blocked"}) as send:
            for d in [other_sender, other_target, task]:
                with self.assertRaises(RoomError):
                    mcp.call(self.lead, "wake_antigravity", {"delivery": d}, self.ag)
            with self.assertRaises(RoomError):
                mcp.call(self.lead, "wake_antigravity", {"delivery": delivery})
            with self.assertRaises(RoomError):
                mcp.call(self.lead, "wake_antigravity", {"delivery": delivery, "sender": "cu"}, self.ag)
            send.assert_not_called()
            mcp.call(self.lead, "wake_antigravity", {"delivery": delivery}, self.ag)
            send.assert_called_once_with(self.ag, delivery)
            self.store.bind("ag", "antigravity", str(uuid.uuid4()), self.pid, replace=True)
            with self.assertRaises(RoomError):
                mcp.call(self.lead, "wake_antigravity", {"delivery": delivery}, self.ag)
            self.assertEqual(send.call_count, 1)

    def test_no_host_or_metadata_failure_never_reserves(self):
        delivery = self.ask()
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(RoomError):
            background.wake(self.ag, delivery, 0)
        with (
            patch.object(ag, "agentapi", return_value=["api"]),
            patch.object(ag, "api_call", return_value=subprocess.CompletedProcess([], 0, "{}")),
            self.assertRaises(RoomError),
        ):
            background.wake(self.ag, delivery, 0)
        self.assertEqual(background.status(self.ag, delivery)["attempts"], 0)

    def test_only_explicit_input_and_matching_reply_count(self):
        delivery = self.ask()

        def fake(argv):
            if argv[1] == "get-conversation-metadata":
                return subprocess.CompletedProcess(
                    argv, 0, json.dumps({"response": {"conversationMetadata": {"metadata": self.meta}}})
                )
            self.assertEqual(argv[1:4], ["send-message", "--as-user", self.sid])
            self.assertTrue(argv[4].startswith("[AgentRoom AR-" + delivery + "] From lead,"))
            return subprocess.CompletedProcess(
                argv, 0, json.dumps({"response": {"sendMessage": {"recipientId": self.sid}}})
            )

        with (
            patch.object(ag, "agentapi", return_value=["api"]),
            patch.object(ag, "api_call", side_effect=fake) as api,
            patch.object(Path, "home", return_value=self.base),
        ):
            sent = background.wake(self.ag, delivery, 0)
            self.assertEqual(sent["attempt"], "submitted_unconfirmed")
            self.assertFalse(sent["confirmed"])
            path = (
                self.base / ".gemini/antigravity/brain" / self.sid / ".system_generated/logs/transcript.jsonl"
            )
            path.parent.mkdir(parents=True)
            answer = {
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "content": "AR-" + delivery + " correct",
                "status": "DONE",
            }

            def log(*rows):
                path.write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")

            for line in (answer, dict(answer, status="RUNNING"), {"source": "MODEL", "type": "USER_INPUT"}):
                log({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "unrelated"}, line)
                self.assertFalse(background.wake(self.ag, delivery, 0)["confirmed"])
            log(
                {
                    "source": "USER_EXPLICIT",
                    "type": "USER_INPUT",
                    "content": "[AgentRoom AR-" + delivery + "]",
                },
                answer,
            )
            self.assertTrue(background.wake(self.ag, delivery, 0)["confirmed"])
            result = background.wake(self.ag, delivery, 0, True)
            self.assertEqual(result["attempts"], 1)
            self.assertEqual(result["answer"], "correct")
            self.assertEqual(api.call_count, 2)
            self.assertEqual(len(self.lead.receive()["messages"]), 1)

    def test_uncertain_delivery_cannot_be_repeated(self):
        delivery = self.ask()
        with (
            patch.object(ag, "verify_target", return_value=["api"]),
            patch.object(ag, "api_call", side_effect=subprocess.TimeoutExpired("api", 18)) as api,
        ):
            self.assertEqual(background.wake(self.ag, delivery, 0)["attempt"], "unknown")
            self.assertEqual(background.wake(self.ag, delivery, 0)["state"], "reserved")
            self.assertEqual(api.call_count, 1)

    def test_registration_cleanup_even_on_exception(self):
        original = self.cfg.read_bytes()
        with (
            self.assertRaises(TimeoutError),
            sidecar.temporary_registration(self.base, "agentroom-test", {"command": "demo"}),
        ):
            self.assertTrue(json.loads(self.cfg.read_bytes())["sidecars"]["agentroom-test"]["enabled"])
            raise TimeoutError()
        self.assertEqual(self.cfg.read_bytes(), original)
        self.assertFalse(list((self.base / "sidecars").iterdir()))

    def test_unrelated_edits_survive_cleanup(self):
        with sidecar.temporary_registration(self.base, "agentroom-test", {}):
            config = json.loads(self.cfg.read_bytes())
            config["other"].append(3)
            config["sidecars"]["another"] = {"enabled": False}
            self.cfg.write_text(json.dumps(config), encoding="utf-8")
        self.assertEqual(
            json.loads(self.cfg.read_bytes()),
            {"other": [1, 2, 3], "sidecars": {"another": {"enabled": False}}},
        )

    def test_expired_sidecar_does_not_call_agent(self):
        delivery = self.ask()
        with patch.dict(os.environ, {"ANTIGRAVITY_LS_ADDRESS": "test"}), patch.object(ag, "send") as send:
            sidecar.run_child(self.ag, delivery, "agentroom-" + uuid.uuid4().hex, time.time() - 1)
            send.assert_not_called()

    def test_registration_lock_released_after_owner_exits(self):
        with (
            sidecar.registration_lock(self.base),
            self.assertRaises(RoomError),
            sidecar.registration_lock(self.base),
        ):
            self.fail("Registration overlapped")
        with sidecar.registration_lock(self.base):
            pass

    def test_stop_armed_once_and_only_for_the_exact_conversation(self):
        config = native.config(self.cu, "hook", follow=True)
        self.assertGreater(config["hooks"]["stop"][0]["timeout"], 30)
        listener.arm(self.cu, seconds=4, ttl=30)
        stop = {
            "conversation_id": self.cu.binding["session"],
            "workspace_roots": [str(self.project)],
            "hook_event_name": "stop",
            "status": "completed",
        }
        self.assertFalse(native.hook(self.cu, dict(stop, conversation_id="different"), True))
        self.assertFalse(native.hook(self.cu, dict(stop, status="aborted"), True))

        def snapshot():
            return next(a for a in self.lead.list_agents()["agents"] if a["name"] == "cu")

        self.assertTrue(snapshot()["stop_armed"])
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(native.hook, self.cu, stop, True)
            deadline = time.monotonic() + 3
            while not snapshot()["listener_active"] and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(snapshot()["listener_active"])
            self.assertFalse(snapshot()["stop_armed"])
            delivery = self.ask("cu")
            self.assertIn(delivery, future.result(timeout=6)["followup_message"])
        self.assertFalse(snapshot()["listener_active"])
        self.assertFalse(native.hook(self.cu, stop, True))
        self.assertEqual(background.status(self.cu, delivery)["attempts"], 1)
        self.assertEqual(sum(e["outcome"] == "started" for e in self.store.events()), 1)

    def test_expired_or_rebound_stop_window_never_waits(self):
        with self.assertRaises(RoomError):
            listener.arm(self.ag)
        with self.assertRaises(RoomError):
            listener.arm(self.cu, 31)
        listener.arm(self.cu, seconds=3, ttl=1)
        with patch.object(listener, "listen") as listen:
            with patch("agentroom.listener.time.time", return_value=time.time() + 5):
                listener.on_stop(self.cu)
            listener.arm(self.cu)
            self.store.bind("cu", "cursor", str(uuid.uuid4()), replace=True)
            listener.on_stop(self.store.agent("cu"))
            listen.assert_not_called()

    def test_unarmed_cursor_is_only_queued(self):
        delivery = self.ask("cu")
        with patch.object(subprocess, "run") as invoke, patch.object(native, "dispatch") as dispatch:
            outcome = background.wake(self.cu, delivery, 0)
            self.assertEqual(outcome["state"], "queued")
            self.assertEqual(outcome["attempts"], 0)
            self.assertFalse(outcome["confirmed"])
            with self.assertRaises(RoomError):
                background.wake(self.cu, delivery, 0, True)
            invoke.assert_not_called()
            dispatch.assert_not_called()

    def test_listener_exit_is_only_a_signal(self):
        def running():
            return next(a for a in self.lead.list_agents()["agents"] if a["name"] == "cu")["listener_active"]

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(listener.listen, self.cu, 5)
            deadline = time.monotonic() + 3
            while not running() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(running())
            with self.assertRaises(RoomError):
                listener.listen(self.cu, 1)
            delivery = self.ask("cu")
            signal = future.result(timeout=6)
            self.assertEqual(signal["status"], "pending")
            self.assertNotIn("review this", str(signal))
        self.assertFalse(running())
        self.assertEqual(background.status(self.cu, delivery)["state"], "queued")
        stop = {
            "conversation_id": self.cu.binding["session"],
            "workspace_roots": [str(self.project)],
            "hook_event_name": "stop",
            "status": "completed",
        }
        self.assertIn(delivery, native.hook(self.cu, stop, True)["followup_message"])
        self.assertFalse(background.wake(self.cu, delivery, 0)["confirmed"])
        native.hook(
            self.cu, dict(stop, hook_event_name="afterAgentResponse", text="AR-" + delivery + " received")
        )
        self.assertTrue(background.wake(self.cu, delivery, 0)["confirmed"])
