"""Read-only views, offline assets and a loopback server on a temporary project."""

import http.client
import json
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from agentroom import board_view as board
from agentroom import chats, cli
from agentroom.contact import Contact
from agentroom.store import RoomError, Store


class BoardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "board project"
        self.root.mkdir()
        self.s = Store(self.root, self.root.parent / "state")
        for name in ("lead", "a", "b", "guest"):
            self.s.bind(name, "mcp")
        self.ro = Store(self.root, self.s.home, access="ro")
        self.c = Contact(self.s.agent("lead"))
        self.viewer = self.ro.agent("lead")

    def test_visibility_without_claim_or_reconciliation(self):
        self.c.discuss("hello", ["a", "b"], "question", "p1", notify="attention")
        self.assertFalse(board.snapshot(self.ro.agent("a"))["items"])
        for name, mode in (("a", "ask"), ("b", "reply")):
            actor = self.s.agent(name)
            msg = actor.receive()["messages"][0]
            peer = Contact(actor)
            peer.report(msg["delivery"], "progress", "progress-" + name)
            peer.report(msg["delivery"], mode, "answer-" + name)
        with patch("agentroom.native.reconcile", side_effect=AssertionError):
            before = self.c.updates()
            view = board.snapshot(self.viewer)
            [item] = view["items"]
            self.assertEqual(item["states"], {"a": "input", "b": "done"})
            self.assertEqual(len(item["events"]), 5)
            self.assertFalse(board.snapshot(self.ro.agent("guest"))["items"])
            scoped = board.snapshot(self.ro.agent("a"))
            self.assertNotIn("answer-b", str(scoped))
            self.assertNotIn("progress-b", str(scoped))
            self.assertNotIn(before["events"][0]["token"], str(view))
            self.assertEqual(before, self.c.updates())
        self.assertEqual(len(self.c.agent.receive()["messages"]), 2)

    def test_legacy_single_and_standalone_html(self):
        text = '</script><i>literal</i> & "file"'
        self.c.send("a", text, "direct", wait=0)
        a = self.s.agent("a")
        a.reply(a.receive()["messages"][0]["delivery"], "ok")
        view = board.snapshot(self.viewer)
        self.assertEqual(view["items"][0]["events"][0]["text"], text)
        html = board.render(view)
        self.assertNotIn(text, html)
        self.assertNotIn("/*SCRIPT*/", html)
        self.assertNotIn("<!--SEED-->", html)
        self.assertNotIn(str(self.root.parent), html)
        seed = html.split('id="seed">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(seed)["items"], view["items"])
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

    def test_new_chat_handoff_visible_only_to_originating_identity(self):
        self.s.bind("ag", "antigravity", str(uuid.uuid4()), str(uuid.uuid4()))
        self.s.bind("cd", "codex", str(uuid.uuid4()))
        ag, cd = map(self.s.agent, ("ag", "cd"))
        with patch.object(chats, "_launch"):
            Contact(ag, chat_target=cd).handoff("cd", "handoff", "r1", "goal", "next")
        [item] = board.snapshot(self.ro.agent("ag"))["items"]
        self.assertEqual(item["events"][0]["type"], "handoff")
        self.assertEqual(item["states"]["cd"], "waiting")
        self.assertFalse(board.snapshot(self.ro.agent("cd"))["items"])
        self.assertFalse(board.snapshot(self.viewer)["items"])

    def test_snapshot_export_is_exclusive_and_no_implicit_identity(self):
        dest = self.root.parent / "sample.html"

        def run(*args):
            return cli.run(cli.parser().parse_args(["board", *args, "--export", str(dest)]))

        with self.assertRaises(RoomError):
            run()
        result = run("--demo")
        self.assertTrue(result["demo"])
        self.assertIn("登录方式设计", dest.read_text(encoding="utf-8"))
        with self.assertRaises(FileExistsError):
            run("--demo")

    def test_live_server_is_local_scoped_and_closes_on_rebind(self):
        httpd, url = board.server(lambda: board.snapshot(self.viewer))
        self.addCleanup(httpd.server_close)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(httpd.shutdown)
        parts = urlsplit(url)
        self.assertEqual(parts.hostname, "127.0.0.1")

        def request(path, headers=None, method="GET"):
            conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=5)
            try:
                conn.request(method, path, headers=headers or {})
                response = conn.getresponse()
                return response.status, response.read(), response.getheader("Cache-Control")
            finally:
                conn.close()

        self.assertEqual(request("/")[0], 404)
        self.assertEqual(request(parts.path, {"Host": "localhost"})[0], 404)
        self.assertEqual(request(parts.path, method="POST")[0], 501)
        self.assertEqual(request(parts.path)[2], "no-store")
        self.assertFalse(json.loads(request(parts.path + "data")[1])["items"])
        self.c.discuss("book", ["a"], "question", "k")
        self.assertEqual(len(json.loads(request(parts.path + "data")[1])["items"]), 1)
        self.s.bind("lead", session="new", replace=True)
        self.assertEqual(request(parts.path + "data")[0], 409)
