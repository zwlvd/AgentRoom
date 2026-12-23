"""Exercise real temporary projects, with no dependency on any installed desktop clients."""

import json
import tempfile
import unittest
import uuid
from pathlib import Path

from agentroom import hub
from agentroom.contact import Contact
from agentroom.store import RoomError, Store


class DesktopCatalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "private"
        self.config = self.root / "user/catalog.json"
        self.catalog = hub.Catalog(self.config, self.home)

    def project(self, name="工程 A", home=None):
        root = self.root / name
        root.mkdir(exist_ok=True)
        store = Store(root, home or self.home)
        store.bind("lead", "codex", str(uuid.uuid4()))
        store.bind("review", "mcp")
        return store

    def projects(self):
        return self.catalog.command({"action": "refresh"})["projects"]

    def test_no_project_and_no_automatic_binding(self):
        self.assertEqual(self.projects(), [])
        self.assertFalse(self.home.exists())
        folder = self.root / "independent"
        folder.mkdir()
        for _ in range(2):
            self.catalog.command({"action": "folder", "folder": str(folder)})
        [p] = self.projects()
        self.assertEqual(p["status"], "unpaired")
        self.assertFalse(self.home.exists())
        self.assertEqual(list(folder.iterdir()), [])
        folder.rmdir()
        self.assertEqual(self.projects()[0]["status"], "missing")

    def test_real_discussions_unread_and_rebind(self):
        store = self.project()
        lead = Contact(store.agent("lead"))
        lead.discuss("登录", ["review"], "前提", "q1", notify="all")
        review = store.agent("review")
        [question] = review.receive()["messages"]
        Contact(review).report(question["delivery"], "ask", "还需要什么条件")
        [p] = self.projects()
        self.assertEqual(p["status"], "connected")
        self.assertEqual(p["me"], "lead")
        self.assertTrue(p["items"][0]["unread"])
        self.assertEqual(p["items"][0]["states"]["review"], "input")
        self.assertNotIn(store.identity("lead")["session"], str(p))
        self.assertEqual(lead.discussion()["topics"][0]["unread"], 1)
        self.assertEqual(len(lead.updates()["events"]), 1)
        store.bind("lead", "codex", str(uuid.uuid4()), replace=True)
        [p] = self.projects()
        self.assertEqual(p["status"], "changed")
        self.assertFalse(p["items"])
        with self.assertRaises(RoomError):
            self.catalog.command({"action": "view", "id": p["id"], "name": "lead", "generation": 1})
        self.catalog.command({"action": "view", "id": p["id"], "name": "review", "generation": "1"})
        self.assertEqual(self.projects()[0]["me"], "review")

    def test_hash_only_legacy_store_is_matched_only_to_exact_project(self):
        store = self.project()
        marker = store.path.parent / "workspace.txt"
        marker.unlink()
        c = Contact(store.agent("lead"))
        c.send("review", "旧版单聊", "a1", wait=0)
        review = store.agent("review")
        review.reply(review.receive()["messages"][0]["delivery"], "确认")
        [p] = self.projects()
        self.assertEqual(p["status"], "unlinked")
        self.assertNotIn("旧版单聊", str(p))
        self.catalog.command({"action": "folder", "folder": str(store.root)})
        [p] = self.projects()
        self.assertTrue(p["legacy"])
        self.assertTrue(p["items"][0]["unread"])
        self.assertFalse(marker.exists())
        self.assertEqual(len(c.agent.receive()["messages"]), 1)

    def test_custom_state_and_disjoint_workspaces(self):
        a = self.project()
        b = self.project("B", self.root / "custom state")
        for s, text in ((a, "alpha"), (b, "beta")):
            Contact(s.agent("lead")).discuss("same", ["review"], text, "same")
        self.assertEqual(len(self.projects()), 1)
        self.catalog.command({"action": "home", "folder": str(b.home)})
        data = self.projects()
        self.assertEqual(len(data), 2)
        self.assertNotEqual(data[0]["id"], data[1]["id"])
        self.assertNotIn("beta", json.dumps(data[0]))
        self.assertNotIn("alpha", json.dumps(data[1]))
        self.assertNotIn("alpha", self.config.read_text(encoding="utf-8"))
        with self.assertRaises(RoomError):
            self.catalog.command({"action": "send", "body": "never"})

    def test_shell_has_no_client_data_or_network(self):
        html = hub.shell()
        self.assertIn("Ctrl K", html)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn(str(self.root), html)
        self.assertNotIn("登录方式设计", html)
        self.assertNotIn("<!--DESK", html)
        self.assertNotIn("/*SCRIPT*/", html)
