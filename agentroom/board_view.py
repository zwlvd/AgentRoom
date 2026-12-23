"""Small read-only board. No server until the operator explicitly starts one."""

import json
import secrets
import sqlite3
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, chats, contact, dialogue, topics
from .store import ACTIVE, Store, require

ASSETS = Path(__file__).with_name("board")
WINDOW = 80


def event(author, kind, body, when):
    return {"by": author, "type": kind, "text": body, "time": when}


def _rounds(db, actor):
    params = {
        "me": actor.name,
        "version": actor.version,
        "before": None,
        "size": WINDOW,
        "topic": None,
        "key": None,
    }
    rows = topics.page_rows(db, params)
    items = {}
    paths = {}
    for r in rows:
        kind = r.get("options", {}).get("kind", "ask")
        card = items.setdefault(
            r["id"],
            {
                "topic": r["topic"],
                "key": r["key"],
                "sender": r["sender"],
                "unread": False,
                "targets": [],
                "states": {},
                "events": [
                    event(
                        r["sender"], "handoff" if kind == "handoff" else "question", r["body"], r["created"]
                    )
                ],
            },
        )
        who = r["target"]
        card["targets"].append(who)
        state = r["state"]
        if r["delivery"]:
            paths[r["delivery"]] = (card, who)
        if r["blocked"]:
            status = "issue"
            card["events"].append(event(who, "unavailable", r["blocked"], r["created"]))
        elif state == "replied" and r["answer"] is not None:
            if r["sender"] == actor.name and r["shown"] is None:
                card["unread"] = True
            signal = r.get("signal")
            status = "done"
            if signal and not r.get("continued_by"):
                status = "input" if actor.name == r["sender"] else "waiting"
            card["events"].append(
                event(who, signal or "reply", r.get("question", r["answer"]), r["replied_at"])
            )
        elif state in ACTIVE:
            status = "waiting"
            if r["dispatch"] in ("uncertain", "unknown", "failed_or_unknown", "agentapi_rejected_or_unknown"):
                status = "issue"
        else:
            status = "issue"
        card["states"][who] = status
    if paths and dialogue.exists(db):
        placeholders = ",".join("?" for _ in paths)
        for row in db.execute(
            f"""SELECT * FROM discussion_reports WHERE delivery IN ({placeholders})
                AND kind='progress' ORDER BY id DESC LIMIT 300""",
            tuple(paths),
        ):
            card, who = paths[row["delivery"]]
            card["events"].append(event(who, "progress", row["body"], row["created"]))
    return list(items.values())


def _other_chats(db, actor, tables):
    """Include only this identity's own sends. Never read unrelated host conversations."""
    identity = (actor.name, actor.version)
    exclude = ""
    if "discussion_peers" in tables:
        exclude = "AND NOT EXISTS(SELECT 1 FROM discussion_peers p WHERE p.delivery=d.id)"
    for row in db.execute(
        """SELECT m.topic,m.body,m.created,m.request_key,d.target,d.state,r.body AS answer,r.created AS ended,
                  (d.state='replied' AND a.id IS NOT NULL AND a.shown IS NULL) AS unread
           FROM messages m JOIN deliveries d ON d.seq=m.seq
           LEFT JOIN messages r ON r.seq=d.answer AND r.parent=m.seq AND r.kind='reply'
           LEFT JOIN deliveries a ON a.seq=r.seq AND a.target=m.sender AND a.generation=m.generation
           WHERE m.sender=? AND m.generation=? AND m.kind='request' AND m.task IS NULL """
        + exclude
        + " ORDER BY m.seq DESC LIMIT ?",
        (*identity, WINDOW),
    ):
        title = row["topic"]
        if title.startswith("direct-"):
            title = "与 " + row["target"] + " 的单聊"
        yield _single(actor, row, title, "question")
    if "native_chats" not in tables:
        return
    handoffs = {}
    if "chat_handoffs" in tables:
        handoffs = dict(db.execute("SELECT chat,topic FROM chat_handoffs WHERE sender=?", (actor.name,)))
    for item in db.execute(
        """SELECT c.chat,t.body,t.started AS created,t.started,t.request_key,c.target,t.state,t.answer
           FROM native_chats c JOIN chat_turns t USING(sender,chat)
           WHERE c.sender=? AND c.generation=? ORDER BY t.started DESC LIMIT ?""",
        (*identity, WINDOW),
    ):
        row = chats._expiry(dict(item))
        title = handoffs.get(row["chat"])
        yield _single(
            actor,
            row,
            title or row["chat"],
            "handoff" if title and row["request_key"] == row["chat"] else "question",
        )


def _single(actor, row, title, kind):
    events = [event(actor.name, kind, row["body"], row["created"])]
    status = "waiting"
    if row["state"] == "replied":
        status = "done"
        events.append(event(row["target"], "reply", row["answer"], dict(row).get("ended") or row["created"]))
    elif row["state"] not in (*ACTIVE, "running"):
        status = "issue"
    return {
        "topic": title,
        "key": row["request_key"],
        "sender": actor.name,
        "unread": bool(dict(row).get("unread")),
        "targets": [row["target"]],
        "states": {row["target"]: status},
        "events": events,
    }


def snapshot(actor):
    # Never call receive(), discussion(), reconcile() or a host transport from this reader.
    with actor.tx(False) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        members = [dict(row) for row in db.execute("SELECT name,client FROM agents ORDER BY name")]
        cards = _rounds(db, actor) if "discussion_rounds" in tables else []
        cards.extend(_other_chats(db, actor, tables))
    for item in cards:
        item["events"].sort(key=lambda e: e["time"])
    cards.sort(key=lambda item: item["events"][-1]["time"], reverse=True)
    return {
        "version": __version__,
        "project": actor.store.root.name,
        "me": actor.name,
        "members": members,
        "items": cards[:WINDOW],
        "generated": time.time(),
        "demo": False,
    }


def demo():
    """Use real deliveries and reports; no native agent, workspace, account or model is touched."""
    with tempfile.TemporaryDirectory(prefix="agentroom-board-") as tmp:
        project = Path(tmp) / "Lumen"
        project.mkdir()
        store = Store(project, project.parent / "state")
        for name in ("codex", "cursor", "antigravity"):
            store.bind(name, "mcp")
        c = contact.Contact(store.agent("codex"))
        a, b = "antigravity", "cursor"

        def post(label, key, text, answers, handoff=False):
            if handoff:
                c.handoff(
                    a,
                    label,
                    key,
                    text,
                    "复核入口文案，提出精简建议。",
                    new=False,
                    summary="已决定保留一步登录。",
                )
            else:
                c.discuss(label, list(answers), text, key)
            for peer, notes in answers.items():
                agent = store.agent(peer)
                [message] = agent.receive()["messages"]
                for kind, note in notes:
                    contact.Contact(agent).report(message["delivery"], kind, note)

        post(
            "首屏加载性能",
            "l01",
            "图片和字体哪个更影响首屏？",
            {
                a: [("reply", "优先压缩首图，非首屏素材可以延迟加载。")],
                b: [("reply", "建议保留系统字体，避免额外的字体请求。")],
            },
        )
        post(
            "空状态文案",
            "l02",
            "收藏为空时应该展示什么？",
            {b: [("reply", "用一句提示说明用途，并提供一个「去发现」入口。")]},
        )
        post(
            "新用户引导",
            "l03",
            "让首次访问的用户快速完成登录。",
            {a: [("reply", "建议去掉重复的欢迎页，登录成功后直接进入首页。")]},
            True,
        )
        post(
            "搜索结果排序",
            "l04",
            "精确匹配与热度如何取舍？",
            {
                b: [("reply", "优先完整词匹配，同等相关度再看热度。")],
                a: [("reply", "建议增加最近使用作为次级排序条件。")],
            },
        )
        post(
            "深色模式适配",
            "l05",
            "请复核深色主题的对比度，重点看按钮和辅助文字。",
            {a: [("progress", "已检查主色和按钮，正在核对辅助文字的对比度。")]},
        )
        post(
            "登录方式设计",
            "l06",
            "首版登录需要支持哪些方式？请分别从体验和实现成本考虑。",
            {
                a: [("reply", "建议先上邮箱验证码，减少首次使用时的操作步骤。")],
                b: [("ask", "首版需要同时支持微信登录吗？这会影响回调页的设计。")],
            },
        )
        data = snapshot(store.agent("codex"))
    # Place fixture events on a human-readable clock for the standalone tour.
    now = data["generated"]
    for entry, age in zip(data["items"], [42, 210, 780, 1560, 3480, 7200]):
        for i, e in enumerate(reversed(entry["events"])):
            e["time"] = now - age - 65 * i
    data["items"][1]["events"][-1]["time"] = now - 95
    data.update(demo=True, project="Lumen")
    return data


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def render(data, live=False):
    template = (ASSETS / "index.html").read_text(encoding="utf-8")
    return (
        template.replace("/*STYLE*/", (ASSETS / "style.css").read_text(encoding="utf-8"))
        .replace("/*SCRIPT*/", (ASSETS / "app.js").read_text(encoding="utf-8"))
        .replace("<!--SEED-->", encode({**data, "live": live}))
    )


def server(source, port=0):
    prefix = "/" + secrets.token_urlsafe(24) + "/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            host = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get("Host") != host or self.path not in (prefix, prefix + "data"):
                self.send_error(404)
                return
            try:
                data = source()
            except (OSError, ValueError, sqlite3.Error):
                self.send_error(409)
                return
            page = self.path == prefix
            payload = (render(data, live=True) if page else encode(data)).encode("utf-8")
            self.send_response(200)
            self.send_header(
                "Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8"
            )
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                "connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(payload)

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return httpd, f"http://127.0.0.1:{httpd.server_port}{prefix}"


def run(args):
    require(bool(args.sender) != args.demo, "Choose board name:generation or board --demo")
    require(0 <= args.port <= 65535 and 1 <= args.ttl <= 86400, "Invalid port or lifetime")
    if args.demo:
        data = demo()

        def source():
            return data
    else:
        actor = contact.address(Store(args.workspace, args.home, access="ro"), args.sender)

        def source():
            return snapshot(actor)

    if args.export:
        html = render(source())
        with args.export.open("x", encoding="utf-8") as dest:
            dest.write(html)
        return {"snapshot": str(args.export.absolute()), "demo": args.demo}

    httpd, url = server(source, args.port)
    print(json.dumps({"url": url, "read_only": True, "expires_in": args.ttl}), flush=True)
    deadline = time.monotonic() + args.ttl
    with httpd:
        httpd.timeout = 0.5
        try:
            while time.monotonic() < deadline:
                httpd.handle_request()
        except KeyboardInterrupt:
            pass
