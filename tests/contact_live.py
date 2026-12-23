"""Six directions through three pinned MCP clients. Only for a dedicated test room."""

import argparse
import asyncio
import json
import time
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agentroom import native
from agentroom.store import Store, identifier, require

ROUTES = (
    ("codex", "cursor"),
    ("antigravity", "cursor"),
    ("cursor", "codex"),
    ("cursor", "antigravity"),
    ("antigravity", "codex"),
    ("codex", "antigravity"),
)


async def exercise(store, prefix, choices):
    identifier(prefix)
    people = {name: store.agent(name) for name in ("cursor", "antigravity", "codex")}
    require(all(who.binding["client"] == name for name, who in people.items()), "Use canonical test bindings")
    async with AsyncExitStack() as stack:
        clients = {}
        for name, who in people.items():
            cfg = native.config(
                who,
                "mcp",
                simple=True,
                allow_codex="codex" if name != "codex" else None,
                allow_sidecar="antigravity" if name != "antigravity" else None,
            )["mcpServers"]["agentroom"]
            pipes = await stack.enter_async_context(stdio_client(StdioServerParameters(**cfg)))
            peer = await stack.enter_async_context(ClientSession(*pipes))
            await peer.initialize()
            tools = await peer.list_tools()
            require(
                {tool.name for tool in tools.tools}
                == {
                    "list_agents",
                    "send",
                    "result",
                    "acknowledge",
                    "discuss",
                    "discussion",
                    "handoff",
                    "report",
                    "updates",
                },
                "Expected compact MCP",
            )
            clients[name] = peer

        async def call(name, method, **args):
            result = await clients[name].call_tool(method, args)
            require(not result.isError, result.content[0].text)
            return json.loads(result.content[0].text)

        failed = []
        for i, (sender, target) in enumerate(ROUTES, 1):
            if i not in choices:
                continue
            started = time.monotonic()
            key = identifier(f"{prefix}r{i}")
            try:
                with store.tx(write=False) as db:
                    require(
                        not db.execute("SELECT 1 FROM messages WHERE request_key=?", (key,)).fetchone(),
                        "Key already used. Check result before any new test.",
                    )
                for n in range(31):
                    room = await call(sender, "list_agents")
                    require(room["workspace"] == store.workspace and room["self"] == sender, "Wrong project")
                    info = next(row for row in room["agents"] if row["name"] == target)
                    if info["original"] not in ("waiting_for_listener", "waiting_for_idle"):
                        break
                    await asyncio.sleep(1)
                require(info["original"] in ("ready", "allowed"), "Unavailable: " + info["original"])
                print(f"{sender} -> {target} {key} sending", flush=True)
                expected = f"{key} {31 + 8 * i}"
                args = {
                    "to": target,
                    "key": key,
                    "body": f"Test {key}. After the required AR- prefix, answer only {key} and the sum of {20 + i} plus {11 + 7 * i}, separated by one space.",
                }
                first = await call(sender, "send", **args, wait=0)
                for _ in range(2):
                    answer = await call(sender, "result", to=target, key=key, wait=50)
                    if answer["confirmed"] or answer["state"] not in ("queued", "reserved", "received"):
                        break
                require(
                    answer["confirmed"] and answer["answer"].strip() == expected,
                    f"No matching answer. State {answer['state']}, attempt {first.get('attempt')}",
                )
                repeat = await call(sender, "send", **args, wait=0)
                require(
                    first["delivery"] == answer["delivery"] == repeat["delivery"]
                    and repeat["attempts"] == 1
                    and repeat["answer"] == answer["answer"],
                    "Delivery mismatch",
                )
                await call(sender, "acknowledge", delivery=answer["reply_delivery"])
                print(
                    json.dumps(
                        {
                            "from": sender,
                            "to": target,
                            "reply": expected,
                            "attempts": repeat["attempts"],
                            "seconds": round(time.monotonic() - started, 2),
                        }
                    ),
                    flush=True,
                )
            except (ValueError, OSError) as e:
                failed.append(i)
                print(f"Route {i} failed: {e}", flush=True)
        require(not failed, f"Check routes {failed}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("-w", "--workspace", required=True)
    p.add_argument("--home")
    p.add_argument("--prefix", required=True)
    p.add_argument("--routes", type=int, nargs="+", choices=range(1, 7), default=list(range(1, 7)))
    p.add_argument("--real-clients", action="store_true", required=True)
    p.add_argument("--temporary-sidecar", action="store_true", required=True)
    args = p.parse_args()
    asyncio.run(exercise(Store(args.workspace, args.home, access="rw"), args.prefix, args.routes))
