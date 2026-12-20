"""Optional black-box test. Requires the official MCP v1 Python SDK."""

import asyncio
import json
import tempfile
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agentroom.native import config
from agentroom.store import Store


async def exercise():
    with tempfile.TemporaryDirectory(prefix="ar-sdk-") as tmp:
        project = Path(tmp) / "workspace"
        project.mkdir()
        s = Store(project, Path(tmp) / "state")
        async with AsyncExitStack() as stack:
            clients = {}
            for name in ("lead", "alpha", "beta"):
                s.bind(name, "mcp")
                cfg = config(s.agent(name), "mcp")["mcpServers"]["agentroom"]
                pipes = await stack.enter_async_context(stdio_client(StdioServerParameters(**cfg)))
                cli = await stack.enter_async_context(ClientSession(*pipes))
                init = await cli.initialize()
                assert init.serverInfo.name == "agentroom"
                tools = await cli.list_tools()
                assert "reply" in {tool.name for tool in tools.tools}
                clients[name] = cli

            async def call(who, method, **args):
                result = await clients[who].call_tool(method, args)
                assert not result.isError, result.content
                return json.loads(result.content[0].text)

            async def answer(who, expected, output):
                batch = await call(who, "receive", topic="sdk", wait=5)
                assert len(batch["messages"]) == 1
                msg = batch["messages"][0]
                assert msg["body"] == expected
                return await call(who, "reply", delivery=msg["delivery"], body=output)

            await call(
                "lead", "send_message", topic="sdk", targets=["alpha", "beta"], body="复核空列表", key="t1"
            )
            await asyncio.gather(answer("alpha", "复核空列表", "A1"), answer("beta", "复核空列表", "B1"))
            await call("alpha", "send_message", topic="sdk", targets=["beta"], body="direct", round=2)
            await answer("beta", "direct", "B2")
            assert (await call("alpha", "receive"))["messages"][0]["body"] == "B2"
            received = (await call("lead", "receive"))["messages"]
            assert {r["body"] for r in received} == {"A1", "B1"}
            for m in received:
                await call("lead", "acknowledge", delivery=m["delivery"])
            assert not (await call("lead", "receive"))["messages"]
            history = await call("lead", "get_history", topic="sdk")
            assert len(history["messages"]) == 5
            invalid = await clients["alpha"].call_tool(
                "send_message", {"sender": "beta", "topic": "sdk", "targets": ["lead"], "body": "spoof"}
            )
            assert invalid.isError
            print(
                json.dumps(
                    {
                        "transport": "mcp-stdio",
                        "clients": len(clients),
                        "messages": 5,
                        "direct_peer_reply": True,
                        "spoof_rejected": True,
                        "events": len(s.events()),
                    }
                )
            )


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(exercise(), 60))
