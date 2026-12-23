"""Run AgentRoom tools against an existing project without bootstrapping or desktop access."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path


def runtime():
    script = Path(__file__).resolve()
    base = script.parent / "_runtime"
    if not base.exists() and script.parents[2].name == "agentroom":
        base = script.parents[3]  # skill-path in a checkout or wheel
    if not (base / "agentroom" / "__init__.py").is_file():
        raise SystemExit("Missing AgentRoom runtime. Install the complete skill archive.")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(base))


def run():
    runtime()
    from agentroom import __version__, chats, contact, mcp
    from agentroom.room import peers
    from agentroom.store import Store, require

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("-w", "--workspace", required=True, help="Exact paired project root")
    cli.add_argument("--home", help="Custom AgentRoom state directory, if configured")
    cli.add_argument("--as", dest="sender", help="Your own paired name")
    cli.add_argument("--generation", type=int, help="Pin your binding to the generation returned by status")
    cmds = cli.add_subparsers(dest="cmd", required=True)
    chats.commands(cmds, skill=True)
    contact.commands(cmds, skill=True)
    cmds.add_parser("ack", help="Acknowledge a displayed reply").add_argument("delivery")
    cmds.add_parser("status", help="Read project participants and listener metadata only")
    ask = cmds.add_parser("ask", help="Ask the Cursor bound to one standby topic")
    ask.add_argument("topic")
    ask.add_argument("key")
    ask.add_argument("body")
    ask.add_argument("--wait", type=float, default=45)
    codex = cmds.add_parser("ask-codex", help="Ask a paired Codex thread via the local Codex CLI")
    codex.add_argument("target")
    codex.add_argument("topic")
    codex.add_argument("key")
    codex.add_argument("body")
    codex.add_argument("--target-generation", type=int, required=True)
    codex.add_argument("--wait", type=int, default=45)
    call = cmds.add_parser("call", help="Run a core MCP method with JSON arguments")
    call.add_argument("method", choices=mcp.TOOLS)
    call.add_argument("arguments", nargs="?", default="{}", help="JSON object or - for UTF-8 stdin")
    a = cli.parse_args()
    read_only = a.cmd in ("status", "chat-status", "list-chats", "app-status") or (
        a.cmd == "call" and a.method in ("list_agents", "standby_status", "get_history")
    )
    store = Store(a.workspace, a.home, access="ro" if read_only else "rw")
    if a.cmd == "status":
        info = {"root": str(store.root), "workspace": store.workspace, "version": __version__}
        if not store.path.is_file():
            return {**info, "state": "not_configured", "agents": []}
        with store.tx(write=False) as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cursor_standby'"
            ).fetchone():
                return {**info, "state": "upgrade_required", "agents": []}
            agents = peers(db)
        if agents and a.sender:
            return {**info, "state": "configured", **contact.status(store, a.sender, a.generation)}
        for peer in agents:
            peer["address"] = f"{peer['name']}:{peer['generation']}"
        return {**info, "state": "configured" if agents else "unpaired", "agents": agents}

    require(a.sender, "Specify your own paired name with --as before the command")
    require(store.path.is_file(), "Project not configured. Check -w and --home with status")
    if a.cmd in ("send", "result", "discuss", "discussion", "ack", "report", "handoff", "updates"):
        require(a.generation is None, "Use --as name:generation with this command")
        if a.cmd == "ack":
            return contact.address(store, a.sender).acknowledge(a.delivery)
        return contact.command(store, a)
    if ":" in a.sender:
        require(a.generation is None, "Specify the generation once")
        agent = contact.address(store, a.sender)
        a.generation = agent.version
    else:
        agent = store.agent(a.sender, a.generation)
    if a.cmd in chats.COMMANDS:
        return chats.command(agent, a)
    if a.cmd == "ask":
        return agent.ask_cursor(a.topic, a.body, a.key, a.wait)
    if a.cmd == "ask-codex":
        from agentroom.codex import ask as question

        require(a.generation is not None, "Pin your own --generation from status")
        return question(agent, store.agent(a.target, a.target_generation), a.topic, a.body, a.key, a.wait)
    raw = sys.stdin.buffer.read().decode("utf-8-sig") if a.arguments == "-" else a.arguments
    return mcp.call(agent, a.method, json.loads(raw))


if __name__ == "__main__":
    try:
        result = run()
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    except (ValueError, OSError, sqlite3.Error, TypeError, OverflowError) as exc:
        print(f"AgentRoom: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
