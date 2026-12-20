"""Opt-in real integration. Sends one numbered test to an already paired chat.

The MCP client is this test harness. The receiving application is unmodified.
This file is intentionally outside unittest discovery.
"""

import argparse
import asyncio
import json
import subprocess
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agentroom import native
from agentroom.store import Store, identifier, require


async def exercise(args):
    store = Store(args.workspace, args.home)
    target = store.agent(args.target)
    lead = store.agent(args.sender)
    client = target.binding["client"]
    require(client in {"cursor", "antigravity"}, "Choose a paired desktop agent")
    require(
        args.temporary_sidecar == (client == "antigravity"),
        "Only Antigravity requires --temporary-sidecar here",
    )
    require(not args.mcp_wake or args.temporary_sidecar, "MCP wake requires --temporary-sidecar")
    topic = identifier(args.topic)
    seed = identifier(args.seed)
    require(1 <= args.wait <= (60 if args.mcp_wake else 180), "wait must be 1..60 for MCP or 1..180 for CLI")
    left, right = args.add
    require(all(0 <= value < 10000 for value in args.add), "Use two small non-negative integers")
    async with AsyncExitStack() as stack:
        cfg = native.config(lead, "mcp", allow_sidecar=args.target if args.mcp_wake else None)["mcpServers"][
            "agentroom"
        ]
        streams = await stack.enter_async_context(stdio_client(StdioServerParameters(**cfg)))
        session = await stack.enter_async_context(ClientSession(*streams))
        await session.initialize()
        offered = {t.name for t in (await session.list_tools()).tools}
        require(("wake_antigravity" in offered) == args.mcp_wake, "Unexpected MCP grant")

        async def call(method, **kw):
            response = await session.call_tool(method, kw)
            require(not response.isError, "MCP call failed: " + method)
            return json.loads(response.content[0].text)

        result = await call(
            "send_message",
            topic=topic,
            targets=[args.target],
            body=f"After the required AR prefix, reply only {topic}, the word remembered from {seed} and the sum of {left} and {right}. No tools.",
            key="probe-" + topic,
        )
        delivery = result["deliveries"][0]["id"]
        if args.mcp_wake:
            status = await call("wake_antigravity", delivery=delivery)
            require(status["attempt"] != "blocked", "MCP wake blocked")
        else:
            cmd = [
                *native.command(store),
                "wake",
                args.target,
                "--delivery",
                delivery,
                "--wait",
                str(args.wait),
            ]
            if args.temporary_sidecar:
                cmd.append("--temporary-sidecar")
            resp = await asyncio.to_thread(
                subprocess.run, cmd, check=True, capture_output=True, timeout=args.wait + 75
            )
            status = json.loads(resp.stdout)
        print(
            json.dumps(
                {
                    "client": client,
                    "attempt": status["attempt"],
                    "confirmed": status["confirmed"],
                    "state": status["state"],
                    "attempts": status["attempts"],
                }
            )
        )
        require(
            args.mcp_wake or status["confirmed"],
            "No matching reply. Check events and close the test topic if abandoned.",
        )
        inbox = await call("receive", topic=topic, wait=min(args.wait, 60) if args.mcp_wake else 3)
        matching = [
            r
            for r in inbox["messages"]
            if r["sender"] == args.target
            and r["parent"] == result["seq"]
            and (args.mcp_wake or r["seq"] == status["answer_seq"])
            and r["kind"] == "reply"
        ]
        require(len(matching) == 1, "Expected a single matching reply over MCP")
        msg = matching[0]
        print(json.dumps({"transport": "mcp-stdio", "answer": msg["body"]}, ensure_ascii=False))
        require(
            msg["body"].strip() == f"{topic} {args.expect} {left + right}",
            "Unexpected context word or answer",
        )
        if args.mcp_wake:
            again = await call("wake_antigravity", delivery=delivery)
            require(
                again["confirmed"] and again["attempts"] == 1 and again["answer_seq"] == msg["seq"],
                "Repeated or mismatched delivery",
            )
            print("MCP wake verified exactly once")
        await call("acknowledge", delivery=msg["delivery"])
        await call(
            "close_discussion", topic=topic, conclusion="Verified the context word and calculation over MCP"
        )
        print("Matched and closed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--home")
    parser.add_argument("--sender", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--topic", required=True, help="Fresh, unique test topic")
    parser.add_argument("--seed", required=True, help="Earlier test label in the native chat")
    parser.add_argument("--expect", required=True, help="Non-sensitive synthetic test word, checked locally")
    parser.add_argument("--wait", type=int, default=45)
    parser.add_argument("--add", type=int, nargs=2, default=(28, 55))
    parser.add_argument("--temporary-sidecar", action="store_true")
    parser.add_argument(
        "--mcp-wake", action="store_true", help="Use the opt-in MCP wake tool for Antigravity"
    )
    asyncio.run(exercise(parser.parse_args()))
