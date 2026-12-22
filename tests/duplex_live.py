"""Opt-in live two-way test. Requires a dedicated paired test project and the MCP v1 SDK."""

import argparse
import asyncio
import json
import time
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agentroom import native
from agentroom.store import Store, identifier, require


async def exercise(store, codex, ag, topic):
    """Run both MCP clients and verify their original requests overlapped."""
    identifier(topic)
    c, a = store.agent(codex), store.agent(ag)
    with store.tx(write=False) as db:
        require(
            not db.execute("SELECT 1 FROM discussions WHERE topic=?", (topic,)).fetchone(),
            "Use a fresh topic. Check existing deliveries before retrying.",
        )
    async with AsyncExitStack() as stack:

        async def connect(agent, **kwargs):
            conf = native.config(agent, "mcp", **kwargs)["mcpServers"]["agentroom"]
            pipes = await stack.enter_async_context(stdio_client(StdioServerParameters(**conf)))
            session = await stack.enter_async_context(ClientSession(*pipes))
            await session.initialize()
            return session

        async def call(client, method, **params):
            result = await client.call_tool(method, params)
            if result.isError:
                raise RuntimeError(result.content[0].text)
            return json.loads(result.content[0].text)

        forward = await connect(c, allow_sidecar=ag)
        reverse = await connect(a, allow_codex=codex)
        for client, who in ((forward, codex), (reverse, ag)):
            info = await call(client, "list_agents")
            require(info["workspace"] == store.workspace and info["self"] == who, "Wrong client")

        async def question(client, method, key, arithmetic, expected):
            args = {
                "topic": topic,
                "key": topic + "-" + key,
                "body": f"Test {topic}. After the delivery prefix answer with only the number. {arithmetic}?",
            }
            result = await call(client, method, **args, wait=55)
            require(result["confirmed"] and result["answer"].strip() == expected, method + " did not match")
            check = await call(client, method, **args, wait=0)
            require(check["delivery"] == result["delivery"] and check["attempts"] == 1, "Retried a delivery")
            await call(client, "acknowledge", delivery=result["reply_delivery"])
            return result

        started = time.monotonic()
        ack, result = await asyncio.gather(
            question(forward, "ask_antigravity", "f", "23 plus 48", "71"),
            question(reverse, "ask_codex", "r", "39 plus 44", "83"),
        )
        history = await call(forward, "get_history", topic=topic)
        rows = history["messages"]
        reqs = [m for m in rows if m["kind"] == "request"]
        require(
            len(rows) == 4
            and len(reqs) == 2
            and all(m["deliveries"][0]["attempts"] == 1 for m in reqs)
            and max(r["seq"] for r in reqs) < min(r["seq"] for r in rows if r["kind"] == "reply"),
            "Requests did not overlap or an attempt was duplicated",
        )
        closed = await call(
            forward if history["discussion"]["owner"] == codex else reverse,
            "close_discussion",
            topic=topic,
            conclusion="Bidirectional test complete",
        )
        return {
            "topic": topic,
            "channel": "two MCP clients",
            "forward": ack["answer"],
            "reverse": result["answer"],
            "overlap": True,
            "messages": len(rows),
            "attempts": [1, 1],
            "sidecar": ack["attempt"],
            "in_flight": len(closed["in_flight"]),
            "seconds": round(time.monotonic() - started, 2),
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("-w", "--workspace", required=True)
    p.add_argument("--home")
    p.add_argument("--codex", default="codex")
    p.add_argument("--antigravity", default="antigravity")
    p.add_argument("--topic", required=True)
    p.add_argument("--temporary-sidecar", action="store_true", required=True)
    args = p.parse_args()
    print(
        json.dumps(
            asyncio.run(exercise(Store(args.workspace, args.home), args.codex, args.antigravity, args.topic))
        )
    )
