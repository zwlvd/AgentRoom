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
            # A round crosses three real stdio servers. Both recipients reply independently.
            topic = "空列表"
            question = {"topic": topic, "key": "p1", "targets": ["alpha", "beta"], "body": "空列表怎么办？"}
            batch = await call("lead", "discuss", **question)
            assert batch["pending"] == ["alpha", "beta"]
            assert (await call("lead", "discuss", **question))["id"] == batch["id"]

            async def respond(who, prompt, text):
                [msg] = (await call(who, "receive"))["messages"]
                assert msg["body"] == prompt
                assert msg["discussion"] == topic
                await call(who, "reply", delivery=msg["delivery"], body=text)

            await respond("beta", question["body"], "ValueError")
            partial = await call("lead", "discussion", topic=topic, key="p1")
            assert partial["pending"] == ["alpha"] and not partial["complete"]
            assert partial["results"][1]["answer"] == "ValueError"
            await respond("alpha", question["body"], "None")
            done = await call("lead", "discussion", topic=topic, key="p1")
            assert done["complete"] and len(done["results"]) == 2
            for row in done["results"]:
                await call("lead", "acknowledge", delivery=row["reply_delivery"])
            assert (await call("lead", "discussion"))["topics"][0]["unread"] == 0
            await call("lead", "discuss", topic=topic, key="p2", targets=["alpha"], body="理由？")
            await respond("alpha", "理由？", "缺省值")
            assert not (await call("beta", "receive"))["messages"]
            assert len((await call("lead", "discussion", topic=topic))["rounds"]) == 2
            assert len((await call("beta", "discussion", topic=topic))["rounds"]) == 1
            assert not (await call("lead", "receive"))["messages"]
            print(
                json.dumps(
                    {
                        "transport": "mcp-stdio",
                        "clients": len(clients),
                        "legacy_messages": 5,
                        "discussion_rounds": 2,
                        "discussion_replies": 3,
                        "partial_and_directed": True,
                        "direct_peer_reply": True,
                        "spoof_rejected": True,
                        "events": len(s.events()),
                    }
                )
            )


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(exercise(), 60))
