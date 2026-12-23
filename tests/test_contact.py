"""Compact tools, real SQLite and isolated transport boundaries."""

import json
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from agentroom import background, chats, cli, contact, mcp, standby
from agentroom.store import RoomError, Store


def session():
    return str(uuid.uuid4())


class ContactTests(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        root = Path(base.name) / "协作"
        root.mkdir()
        self.store = Store(root, root.parent / "state")
        for name, client in (("cd", "codex"), ("ag", "antigravity"), ("cu", "cursor")):
            self.store.bind(name, client, session(), session())
        self.cd, self.ag, self.cu = (self.store.agent(n) for n in ("cd", "ag", "cu"))
        self.store.bind("mail", "mcp")
        self.mail = self.store.agent("mail")
        self.args = {"body": "hello", "key": "q1", "wait": 0}

    def count(self):
        with self.store.tx(write=False) as db:
            return db.execute("SELECT count(*) FROM messages").fetchone()[0]

    def test_compact_config_enforces_allowed_tools_and_pins(self):
        def config(*args):
            opts = cli.parser().parse_args(
                [
                    "-w",
                    str(self.store.root),
                    "--home",
                    str(self.store.home),
                    "config",
                    "cu",
                    "mcp",
                    "--allow-codex",
                    "cd",
                    *args,
                ]
            )
            return cli.run(opts)["mcpServers"]["agentroom"]["args"]

        self.assertIn("--simple", config())
        self.assertNotIn("--simple", config("--full"))
        self.assertEqual(
            set(mcp.methods(self.cu, simple=True)),
            {
                "send",
                "result",
                "list_agents",
                "acknowledge",
                "discuss",
                "discussion",
                "handoff",
                "report",
                "updates",
            },
        )
        self.assertIn("assign_task", mcp.methods(self.cu))
        with self.assertRaises(RoomError):
            mcp.call(self.cu, "assign_task", {}, simple=True)
        for args in [
            {"to": "cu"},
            {"to": "ag"},
            {"to": "cd"},
            {"to": "mail", "new": "true"},
            {"to": "mail", "wait": True},
            {"to": "mail", "sender": "ag"},
            {"to": "mail", "chat": ""},
        ]:
            with self.assertRaises(RoomError):
                mcp.call(self.cu, "send", {**self.args, **args}, simple=True)
        self.assertEqual(self.count(), 0)

    def test_routes_are_metadata_not_presence_or_grants(self):
        methods = mcp.methods(self.cd, chat_target=self.ag, simple=True)
        self.assertIn("list_chats", methods)
        rows = methods["list_agents"]()["agents"]
        ag = next(p for p in rows if p["name"] == "ag")
        self.assertEqual((ag["original"], ag["new"]), ("needs_sidecar", "not_configured"))
        self.assertEqual(ag["next_action"]["original"], "report_missing_permission")
        self.assertTrue(methods["list_agents"]()["receipts"]["native_wake"])
        self.assertIn("receive", mcp.methods(self.mail, simple=True))
        self.assertNotIn(self.ag.binding["session"], json.dumps(rows))
        with self.assertRaises(RoomError):
            methods["send"]("ag", **self.args)
        with self.assertRaisesRegex(RoomError, "not_configured"):
            methods["send"]("ag", new=True, **self.args)
        with self.assertRaises(RoomError):
            mcp.call(self.cd, "send", dict(to="ag", new=True, **self.args), sidecar=self.ag, simple=True)
        self.assertEqual(self.count(), 0)

    def test_result_never_wakes_and_retries_share_one_request(self):
        tool = contact.Contact(self.cu, codex=self.cd)
        with patch.object(
            background, "wake", side_effect=lambda t, d, w, **kw: background.read_answer(t, d, 0)
        ) as wake:
            with ThreadPoolExecutor(6) as pool:
                replies = list(pool.map(lambda _: tool.send("cd", **self.args), range(6)))
            self.assertEqual(len({r["delivery"] for r in replies}), 1)
            self.assertFalse(tool.result("cd", "q1")["confirmed"])
            self.assertNotIn("answer", replies[0])
            self.assertEqual(wake.call_count, 1)
        self.mail.send_message("separate", ["cu"], "noise", False)
        msg = self.cd.receive()["messages"][0]
        self.cd.reply(msg["delivery"], "answer")
        result = tool.result("cd", "q1")
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["answer"], "answer")
        self.assertEqual(tool.send("cd", **self.args)["reply_delivery"], result["reply_delivery"])
        self.assertTrue(self.cu.acknowledge(result["reply_delivery"])["first"])
        self.assertEqual([m["body"] for m in self.cu.receive()["messages"]], ["noise"])
        for change in [{"body": "changed"}, {"to": "mail"}]:
            with self.assertRaises(RoomError):
                tool.send(**{**self.args, "to": "cd", **change})

    def test_changed_binding_cannot_reuse_old_grants_or_results(self):
        tool = contact.Contact(self.cu, codex=self.cd)
        with patch.object(background, "wake", side_effect=OSError("uncertain")):
            with self.assertRaises(OSError):
                tool.send("cd", **self.args)
            self.assertEqual(tool.send("cd", **self.args)["state"], "queued")
        self.store.bind("cd", "codex", session(), replace=True)
        with self.assertRaises(RoomError):
            tool.send("cd", **self.args)
        again = contact.Contact(self.cu, codex=self.store.agent("cd"))
        with self.assertRaises(RoomError):
            again.result("cd", "q1")
        with self.assertRaises(RoomError):
            again.send("cd", **self.args)
        self.assertEqual(self.count(), 1)

    def test_grant_cannot_silently_become_mailbox_after_rebind(self):
        tools = mcp.methods(self.cu, codex=self.cd, simple=True)
        self.store.bind("cd", "mcp", replace=True)
        with self.assertRaises(RoomError):
            tools["send"]("cd", **self.args)
        self.assertEqual(self.count(), 0)

    def test_no_offline_queue_or_implicit_switch_to_other_sender(self):
        tool = contact.Contact(self.ag)
        self.assertEqual(tool.send("cu", **self.args)["state"], "not_configured")
        standby.start(self.cu, "only", "cd")
        self.assertEqual(tool.send("cu", **self.args)["state"], "wrong_sender")
        self.assertEqual(contact.Contact(self.cd).send("cu", **self.args)["state"], "waiting_for_listener")
        self.assertEqual(self.count(), 0)

    def test_new_chat_and_follow_up_do_not_touch_original(self):
        tools = mcp.methods(self.ag, chat_target=self.cd, simple=True)
        with patch.object(chats, "_launch") as launch:
            result = tools["send"]("cd", new=True, **self.args)
            self.assertEqual((result["chat"], result["surface"]), ("q1", "codex"))
            self.assertEqual(tools["result"]("cd", "q1", chat="q1")["id"], result["id"])
            self.assertEqual(tools["send"]("cd", new=True, **self.args)["id"], result["id"])
            with self.assertRaises(RoomError):
                tools["send"]("cd", "again", "q2", chat="q1", wait=0)
            with self.ag.tx() as db:
                db.execute("UPDATE native_chats SET session=?", (session(),))
                db.execute("UPDATE chat_turns SET state='replied',answer='ok'")
            self.assertEqual(tools["send"]("cd", "again", "q2", chat="q1", wait=0)["round"], 2)
            self.assertEqual(launch.call_count, 2)
        self.assertEqual(self.count(), 0)

    def test_portable_addresses_never_guessed_and_mailbox_roundtrip(self):
        opts = ["-w", str(self.store.root), "--home", str(self.store.home)]

        def run(*args):
            return cli.run(cli.parser().parse_args([*opts, *args]))

        self.assertEqual(run("status", "ag")["self"], "ag")
        for who in ["cu", "cu:2"]:
            with self.assertRaises(RoomError):
                run("ask", who, "mail:1", "a", "hello", "--wait", "0")
        with self.assertRaises(RoomError):
            run("ask", "cu:1", "ag:1", "a", "hello", "--wait", "0")
        self.assertEqual(self.count(), 0)
        sent = run("ask", "cu:1", "mail:1", "a", "hello", "--wait", "0")
        self.assertFalse(sent["confirmed"])
        msg = self.mail.receive()["messages"][0]
        self.mail.reply(msg["delivery"], "ok")
        self.assertEqual(run("result", "cu:1", "mail:1", "a")["answer"], "ok")
        self.assertEqual(self.count(), 2)
