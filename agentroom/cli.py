"""AgentRoom operator CLI. Adapter identities are pinned at process startup."""

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from . import __version__, chats, contact, mcp, native
from .store import CLIENTS, Store, require


def parser():
    p = argparse.ArgumentParser(prog="agentroom", description="Local project-scoped agent collaboration")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-w", "--workspace", default=".")
    p.add_argument("--home", help="State directory outside the workspace")
    sub = p.add_subparsers(dest="cmd", required=True)
    chats.commands(sub)
    contact.commands(sub)
    board = sub.add_parser("board", help="Read-only local collaboration board")
    board.add_argument("sender", nargs="?", help="Your name:generation from status")
    board.add_argument("--demo", action="store_true", help="Use a synthetic project in a temporary folder")
    board.add_argument("--export", type=Path, help="Write a standalone HTML snapshot to a new file")
    board.add_argument("--port", type=int, default=0)
    board.add_argument("--ttl", type=int, default=1800, help="Stop after this many seconds")
    sub.add_parser("doctor", help="Check local executables without reading chat histories")
    sub.add_parser("events", help="Show recent transport metadata without prompts or responses")
    sub.add_parser("skill-path", help="Locate the bundled AgentRoom skill source")
    skill = sub.add_parser("skill-install", help="Install the portable agentroom-collab skill or export it")
    skill.add_argument("--upgrade", action="store_true", help="Keep a backup outside the skills directory")
    dest = skill.add_mutually_exclusive_group()
    dest.add_argument("--root", type=Path, help="Parent skills directory (default ~/.agents/skills)")
    dest.add_argument("--zip", type=Path, help="Create a standalone skill archive instead of installing")
    ask = sub.add_parser("ask-codex", help="Ask a paired Codex thread and return its matching answer")
    ask.add_argument("name", help="Your paired sender name")
    ask.add_argument("target", help="Paired Codex name")
    ask.add_argument("topic")
    ask.add_argument("body")
    ask.add_argument("--key", required=True)
    ask.add_argument("--generation", type=int)
    ask.add_argument("--target-generation", type=int)
    ask.add_argument("--wait", type=int, default=45)
    pair = sub.add_parser("pair", help="Generate a workspace hook and 10-minute pairing phrase")
    pair.add_argument("name")
    pair.add_argument("--client", choices=("cursor", "antigravity"), required=True)
    pair.add_argument("--instance", default="local")
    pair.add_argument("--follow", action="store_true")
    listen = sub.add_parser("pair-hook", help="Internal hook invoked by the paired client")
    listen.add_argument("name")
    listen.add_argument("code")
    watch_cursor = sub.add_parser(
        "listen", help="Run from a paired Cursor chat as a one-shot background command"
    )
    watch_cursor.add_argument("name")
    watch_cursor.add_argument("--generation", required=True, type=int)
    watch_cursor.add_argument("--timeout", default=300, type=int)
    arm = sub.add_parser("arm", help="Wait briefly at the next completed Cursor stop hook")
    arm.add_argument("name")
    arm.add_argument("--seconds", type=int, default=4)
    arm.add_argument("--ttl", type=int, default=120)
    standby = sub.add_parser("standby", help="Manage a bounded Cursor background subscription")
    steps = standby.add_subparsers(dest="step", required=True)
    for step in ("start", "wait", "status", "stop", "ask"):
        arg = steps.add_parser(step)
        arg.add_argument("name")
        arg.add_argument("topic")
        arg.add_argument("--generation", type=int, required=step == "wait")
        if step == "ask":
            arg.add_argument("body")
            arg.add_argument("--key", required=True)
            arg.add_argument("--wait", type=int, default=45)
        if step == "start":
            arg.add_argument("--sender", required=True)
            arg.add_argument("--also-sender", action="append", default=[], help="Additional paired sender")
            arg.add_argument("--ttl", type=int, default=28800)
            arg.add_argument("--rounds", type=int, default=20)
            arg.add_argument("--mode", choices=["hook", "terminal"], default="hook")
            arg.add_argument(
                "--window", type=int, help="Maximum seconds at each stop hook (default: remaining TTL)"
            )
    wake = sub.add_parser("wake", help="Attempt a background delivery without desktop input")
    wake.add_argument("name", help="Target binding")
    wake.add_argument("--delivery", required=True)
    wake.add_argument("--wait", type=int, default=30, help="Wait for the matching answer in seconds")
    wake.add_argument(
        "--temporary-sidecar", action="store_true", help="Register one expiring Antigravity App Sidecar"
    )
    child = sub.add_parser("_sidecar", help="Internal one-shot App Sidecar")
    child.add_argument("name")
    child.add_argument("--generation", type=int, required=True)
    child.add_argument("delivery")
    child.add_argument("key")
    child.add_argument("expiry", type=int)
    demo = sub.add_parser("demo", help="Isolated three-party protocol demo or real local inference")
    demo.add_argument("--model", help="Local Ollama model to use for both independent workers")
    demo.add_argument("--timeout", type=int, default=150)
    bind = sub.add_parser("bind", help="Register one native chat or logical agent")
    bind.add_argument("name")
    bind.add_argument("--client", choices=CLIENTS, default="local")
    bind.add_argument("--session")
    bind.add_argument("--instance", default="local")
    bind.add_argument("--replace", action="store_true")
    for action in (
        "mcp",
        "hook",
        "config",
        "send",
        "receive",
        "history",
        "call",
        "reply",
        "dispatch",
        "notify",
        "check",
        "unreserve",
        "worker",
        "watch",
    ):
        c = sub.add_parser(action)
        c.add_argument("name", help="Local binding name")
        c.add_argument("--generation", type=int, required=action in ("mcp", "hook"))
        if action in ("hook", "config"):
            c.add_argument(
                "--follow", action="store_true", help="Enable bounded stop continuation for discussions"
            )
        if action == "config":
            c.add_argument("--full", action="store_true", help="Include advanced and legacy MCP tools")
            c.add_argument(
                "--allow-chat", metavar="TARGET", help="Allow new same-project discussions with one peer"
            )
            c.add_argument(
                "--allow-codex", metavar="TARGET", help="Allow questions to one paired Codex thread"
            )
            c.add_argument(
                "--standby", action="store_true", help="Allow bounded multi-round waits in a Cursor stop hook"
            )
            c.add_argument("kind", choices=["mcp", "hook", "toml", "listener"])
            c.add_argument(
                "--allow-sidecar",
                metavar="TARGET",
                help="Opt in to the MCP wake tool for one paired Antigravity App chat",
            )
        if action in ("mcp", "hook"):
            c.add_argument("--chat", nargs=2, metavar=("TARGET", "GENERATION"), help="Pin a new-chat target")
            c.add_argument(
                "--codex", nargs=2, metavar=("TARGET", "GENERATION"), help="Pin a Codex question target"
            )
        if action == "mcp":
            c.add_argument("--simple", action="store_true", help="Only expose everyday communication tools")
            c.add_argument(
                "--sidecar",
                nargs=2,
                metavar=("TARGET", "GENERATION"),
                help="Pin an optional Antigravity wake target",
            )
        if action in ("send", "history", "notify", "watch"):
            c.add_argument("topic")
        if action == "send":
            c.add_argument("targets", help="Comma-separated names")
            c.add_argument("body")
            c.add_argument("--round", type=int, default=1)
            c.add_argument("--key")
            c.add_argument("--note", action="store_true")
        if action == "receive":
            c.add_argument("--topic")
            c.add_argument("--wait", type=float, default=0)
            c.add_argument("--replay", action="store_true")
        if action in ("reply", "check", "unreserve"):
            c.add_argument("delivery")
        if action == "unreserve":
            c.add_argument("--verified-unsent", required=True, action="store_true")
        if action == "reply":
            c.add_argument("body")
        if action == "call":
            c.add_argument("tool", choices=mcp.TOOLS)
            c.add_argument("args", nargs="?", default="{}", help="JSON arguments or '-' for stdin")
        if action == "dispatch":
            c.add_argument("--delivery")
            c.add_argument("--via", choices=["desktop", "native"], default="desktop")
        if action in ("dispatch", "notify", "watch"):
            c.add_argument("--resume", action="store_true")
        if action == "worker":
            c.add_argument("--model", required=True)
            c.add_argument("--role", default="Review this request carefully.")
        if action in ("worker", "watch"):
            c.add_argument("--timeout", type=int, default=120)
        if action in ("notify", "watch"):
            c.add_argument(
                "--digest", action="store_true", help="Include up to 3000 characters of peer results"
            )
        if action == "watch":
            c.add_argument(
                "--wait-all", action="store_true", help="Group replies until peers finish or time runs out"
            )
    return p


def doctor():
    programs = {p: shutil.which(p) for p in ("codex", "cursor", "agy", "agentapi", "ollama")}
    for client in ("cursor", "antigravity"):
        exe = Path.home() / "AppData/Local/Programs" / client / f"{client}.exe"
        if exe.is_file():
            programs[f"{client}_default_install"] = str(exe)
    return {
        "python": sys.version.split()[0],
        "sqlite": sqlite3.sqlite_version,
        "programs": programs,
        "sidecar_environment": bool(os.getenv("ANTIGRAVITY_LS_ADDRESS")),
        "note": "An installation is not proof of a running or paired client.",
    }


def run(a):
    if a.cmd == "board":
        from .board_view import run as show

        return show(a)
    if a.cmd == "skill-path":
        return str(Path(__file__).resolve().with_name("agentroom-collab"))
    if a.cmd == "skill-install":
        from .skill import package

        return package(a.root, a.zip, upgrade=a.upgrade)
    if a.cmd == "doctor":
        return doctor()
    if a.cmd == "demo":
        from .workers import demo

        return demo(a.model, a.timeout)
    if a.cmd == "status":
        return contact.status(Store(a.workspace, a.home, access="ro"), a.sender)
    if a.cmd in ("ask", "result", "discuss", "discussion", "report", "handoff", "updates"):
        return contact.command(Store(a.workspace, a.home, access="rw"), a)
    store = Store(a.workspace, a.home)
    if a.cmd == "events":
        return store.events()
    if a.cmd in ("pair", "pair-hook"):
        from . import pairing

        if a.cmd == "pair":
            return pairing.prepare(store, a.name, a.client, a.instance, a.follow)
        return pairing.handle(store, a.name, a.code, json.load(sys.stdin.buffer))
    if a.cmd == "bind":
        return store.bind(a.name, a.client, a.session, a.instance, a.replace)
    agent = store.agent(a.name, getattr(a, "generation", None))
    if a.cmd in chats.COMMANDS:
        return chats.command(agent, a)
    if a.cmd == "ask-codex":
        from .codex import ask

        return ask(agent, store.agent(a.target, a.target_generation), a.topic, a.body, a.key, a.wait)
    if a.cmd == "standby":
        from . import standby

        if a.step == "start":
            return standby.start(
                agent, a.topic, a.sender, a.ttl, a.rounds, a.mode, a.window, also=a.also_sender
            )
        if a.step == "ask":
            result = agent.ask_cursor(a.topic, a.body, a.key, a.wait)
            store.record(agent.binding, "cli", "ask_cursor", result["state"])
            return result
        return {"status": standby.status, "wait": standby.wait, "stop": standby.stop}[a.step](agent, a.topic)
    if a.cmd == "arm":
        from .listener import arm

        return arm(agent, a.seconds, a.ttl)
    if a.cmd == "listen":
        from .listener import listen

        return listen(agent, a.timeout)
    if a.cmd == "_sidecar":
        from .sidecar import run_child

        return run_child(agent, a.delivery, a.key, a.expiry)
    if a.cmd == "wake":
        from .background import wake

        return wake(agent, a.delivery, a.wait, a.temporary_sidecar)
    if a.cmd == "mcp":
        target = store.agent(a.sidecar[0], int(a.sidecar[1])) if a.sidecar else None
        codex = store.agent(a.codex[0], int(a.codex[1])) if a.codex else None
        chat = store.agent(a.chat[0], int(a.chat[1])) if a.chat else None
        mcp.serve(agent, target, codex, chat, simple=a.simple)
        return None
    if a.cmd == "hook":
        return native.hook(agent, json.load(sys.stdin.buffer), a.follow, a.codex, a.chat)
    if a.cmd == "config":
        simple = (
            a.kind in ("mcp", "toml")
            and not a.full
            and agent.binding["client"] in ("codex", "antigravity", "cursor")
        )
        require(
            not a.allow_chat
            or a.kind in ("mcp", "toml")
            or (a.kind == "hook" and agent.binding["client"] == "antigravity"),
            "New chats require MCP or the Antigravity project hook",
        )
        require(
            not a.allow_codex
            or a.kind in ("mcp", "toml")
            or (a.kind == "hook" and agent.binding["client"] == "antigravity"),
            "Codex questions require MCP or the Antigravity hook",
        )
        if a.standby:
            require(
                a.kind == "hook" and agent.binding["client"] == "cursor" and not a.allow_sidecar,
                "Standby requires a Cursor hook",
            )
            return native.config(agent, "hook", True, standby=True)
        require(not a.allow_sidecar or a.kind in ("mcp", "toml"), "Sidecar grants require an MCP config")
        if a.kind == "listener":
            require(agent.binding["client"] == "cursor", "Cursor binding required")
            return native.shell_command(
                [*native.command(store), "listen", agent.name, "--generation", str(agent.version)]
            )
        if a.kind == "toml":
            server = native.config(
                agent,
                "mcp",
                simple=simple,
                allow_sidecar=a.allow_sidecar,
                allow_codex=a.allow_codex,
                allow_chat=a.allow_chat,
            )["mcpServers"]["agentroom"]
            return (
                "[mcp_servers.agentroom]\ncommand = "
                + json.dumps(server["command"], ensure_ascii=False)
                + "\nargs = "
                + json.dumps(server["args"], ensure_ascii=False)
            )
        return native.config(
            agent,
            a.kind,
            a.follow,
            a.allow_sidecar,
            allow_codex=a.allow_codex,
            allow_chat=a.allow_chat,
            simple=simple,
        )
    if a.cmd == "call":
        return mcp.call(agent, a.tool, json.loads(a.args) if a.args != "-" else json.load(sys.stdin.buffer))
    if a.cmd == "send":
        result = agent.send_message(a.topic, a.targets.split(","), a.body, not a.note, a.round, a.key)
        store.record(agent.binding, "cli", "send_message", "ok")
        return result
    if a.cmd == "receive":
        return agent.receive(a.topic, a.wait, a.replay)
    if a.cmd == "reply":
        return agent.reply(a.delivery, a.body)
    if a.cmd == "history":
        return agent.get_history(a.topic)
    if a.cmd == "dispatch":
        return native.dispatch(agent, a.delivery, a.via, a.resume) or {"idle": True}
    if a.cmd == "check":
        return native.check(agent, a.delivery)
    if a.cmd == "unreserve":
        return native.unreserve(agent, a.delivery)
    if a.cmd in ("notify", "watch"):
        if a.cmd == "notify":
            return native.notify_codex(agent, a.topic, a.resume, a.digest)
        require(1 <= a.timeout <= 3600, "timeout must be 1..3600")
        until = time.monotonic() + a.timeout
        while time.monotonic() < until:
            native.reconcile(agent, a.topic)
            with agent.tx(False) as db:
                pending = agent._pending(db, a.topic)
                closed = db.execute("SELECT closed FROM discussions WHERE topic=?", (a.topic,)).fetchone()
            if closed and closed["closed"]:
                return {"notified": [], "closed": True}
            if not (a.wait_all and pending):
                result = native.notify_codex(agent, a.topic, a.resume, a.digest)
                if result["notified"]:
                    return result
            time.sleep(0.75)
        result = native.notify_codex(agent, a.topic, a.resume, a.digest)
        with agent.tx(False) as db:
            return {**result, "timeout": True, "pending": agent._pending(db, a.topic)}
    if a.cmd == "worker":
        from .workers import worker

        return worker(agent, a.model, a.role, a.timeout)


def main():
    a = parser().parse_args()
    try:
        result = run(a)
        if result is not None:
            output = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)
            sys.stdout.buffer.write((output + "\n").encode())
    except (ValueError, OSError, sqlite3.Error, RuntimeError, TypeError, OverflowError) as exc:
        if a.cmd in ("hook", "pair-hook"):
            print("{}")
            return
        print(f"AgentRoom: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
