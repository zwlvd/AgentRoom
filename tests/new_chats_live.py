"""Opt-in live test. Create one native conversation per host in a dedicated paired project."""

import argparse
import asyncio
import json
import secrets
import time
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agentroom import native
from agentroom.store import Store, identifier, require


async def exercise(store, codex, ag, label, *, app=False):
    identifier(label)
    c, a = store.agent(codex), store.agent(ag)
    require(c.binding["client"] == "codex" and a.binding["client"] == "antigravity", "Check paired clients")
    with store.tx(write=False) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='native_chats'").fetchone():
            require(
                not db.execute("SELECT 1 FROM native_chats WHERE chat=?", (label,)).fetchone(),
                "Use a fresh test label",
            )
        before = db.execute("SELECT count(*) FROM deliveries").fetchone()[0]
    started = time.monotonic()
    async with AsyncExitStack() as stack:

        async def connect(sender, target):
            grant = target.name if app and target.binding["client"] == "antigravity" else None
            conf = native.config(sender, "mcp", allow_chat=target.name, allow_sidecar=grant, simple=app)[
                "mcpServers"
            ]["agentroom"]
            stream = await stack.enter_async_context(stdio_client(StdioServerParameters(**conf)))
            client = await stack.enter_async_context(ClientSession(*stream))
            await client.initialize()
            info = await call(client, "list_agents")
            require(info["workspace"] == store.workspace and info["self"] == sender.name, "Wrong room")
            return client

        async def call(client, method, **params):
            response = await client.call_tool(method, params)
            if response.isError:
                raise RuntimeError(response.content[0].text)
            return json.loads(response.content[0].text)

        async def question(client, method, key, body, expected, surface):
            args = {"chat": label, "key": key, "body": body, "wait": 0}
            query = {"chat": label, "key": key}
            if app:
                query["to"] = ag if surface == "app" else codex
                args.update(to=query["to"], new=method == "new_chat")
                method = "send"
            if method == "new_chat" and surface == "cli":
                args["surface"] = "cli"
            result = await call(client, method, **args)
            require(result["surface"] == surface, "Wrong native client")
            check = await call(client, method, **args)
            require(result["id"] == check["id"], "Duplicate turn")
            for _ in range(4):
                if result["state"] not in ("queued", "running"):
                    break
                result = await call(client, "result" if app else "chat_status", **query, wait=42)
            require(
                result["confirmed"] and result["answer"] == expected,
                f"{method} {key} {result['state']}: {result['detail'] or 'unexpected answer'}",
            )
            return result["answer"]

        async def exchange(cli, sender, target):
            token = secrets.token_hex(4)
            surface = "codex" if target.name == codex else ("app" if app else "cli")
            first = await question(
                cli,
                "new_chat",
                "q1",
                f"Test {label}. Remember the test code {token}. After the required AR prefix answer only 14 plus 9 as digits.",
                "23",
                surface,
            )
            second = await question(
                cli,
                "continue_chat",
                "q2",
                "After the required AR prefix give only the exact test code you remembered last turn.",
                token,
                surface,
            )
            return {
                "from": sender.name,
                "to": target.name,
                "surface": surface,
                "first": first,
                "recall": second == token,
            }

        forward, reverse = await connect(c, a), await connect(a, c)
        results = await asyncio.gather(
            exchange(forward, c, a), exchange(reverse, a, c), return_exceptions=True
        )
    for item in results:
        if isinstance(item, BaseException):
            raise item
    with store.tx(write=False) as db:
        rows = db.execute(
            """SELECT sender,session,count(*) AS n,min(started) AS start FROM native_chats JOIN chat_turns
            USING(sender,chat) WHERE chat=? GROUP BY sender,session""",
            (label,),
        ).fetchall()
        require(
            len(rows) == 2
            and len({r["session"] for r in rows}) == 2
            and all(
                r["n"] == 2
                and r["session"]
                and r["session"] not in (c.binding["session"], a.binding["session"])
                for r in rows
            ),
            "Session or turn count mismatch",
        )
        require(
            db.execute("SELECT count(*) FROM deliveries").fetchone()[0] == before, "Original inbox changed"
        )
        require(all(store.identity(v.name) == v.binding for v in (a, c)), "Original pairing changed")
    return {
        "label": label,
        "results": results,
        "fresh_sessions": 2,
        "distinct_turns": 4,
        "original_deliveries": 0,
        "seconds": round(time.monotonic() - started, 2),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("-w", "--workspace", required=True)
    p.add_argument("--home")
    p.add_argument("--codex", default="codex")
    p.add_argument("--antigravity", default="antigravity")
    p.add_argument("--label", required=True)
    p.add_argument("--create-test-chats", action="store_true", required=True)
    p.add_argument(
        "--app-with-sidecar",
        action="store_true",
        help="Require the App listener and allow one temporary follow-up Sidecar",
    )
    args = p.parse_args()
    print(
        json.dumps(
            asyncio.run(
                exercise(
                    Store(args.workspace, args.home, access="rw"),
                    args.codex,
                    args.antigravity,
                    args.label,
                    app=args.app_with_sidecar,
                )
            )
        )
    )
