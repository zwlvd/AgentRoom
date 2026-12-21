"""Opt-in, live, multi-round Cursor acceptance test. Start a fresh standby first.

Sends test questions via the official Python MCP client. Read-only transcript
evidence is optional and restricted to the exact paired test session.
"""

import argparse
import asyncio
import json
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agentroom.native import config
from agentroom.store import Store, identifier, require


def read_tail(path):
    if path is None:
        return {"turn_ended_before_send": None}
    with path.open("rb") as source:
        source.seek(max(0, path.stat().st_size - 65536))
        data = source.read().splitlines()
    last = json.loads(data[-1]) if data else {}
    return {
        "turn_ended_before_send": last.get("type") == "turn_ended" and last.get("status") == "success",
        "last_record": last.get("type", last.get("role")),
        "bytes": path.stat().st_size,
    }


async def test(args):
    store = Store(args.workspace, args.home)
    sender = store.agent(args.sender)
    target = store.agent(args.target)
    info = sender.standby_status(args.topic)
    require(
        info["target"] == target.name
        and info["sender"] == sender.name
        and target.binding["client"] == "cursor",
        "Verify standby names",
    )
    require(
        info["sent"] == 0 and len(args.delays) <= info["budget"], "Use a fresh standby with enough rounds"
    )
    require(
        2 <= len(args.delays) <= 10 and all(3 <= n <= 1800 for n in args.delays),
        "Choose 2..10 idle delays in 3..1800 seconds",
    )
    require(10 <= args.timeout <= 600, "Set timeout to 10..600")
    seed = identifier(args.seed)
    word = identifier(args.expect)
    path = None
    if args.project_transcripts:
        folder = identifier(args.project_transcripts)
        sid = target.binding["session"]
        path = Path.home() / ".cursor/projects" / folder / "agent-transcripts" / sid / (sid + ".jsonl")
        require(path.is_file(), "No transcript at the paired path")
    server = config(sender, "mcp")["mcpServers"]["agentroom"]
    async with stdio_client(StdioServerParameters(**server)) as streams, ClientSession(*streams) as client:
        await client.initialize()
        require(
            "standby_status" in {item.name for item in (await client.list_tools()).tools}, "Update the server"
        )

        async def call(tool, **kwargs):
            r = await client.call_tool(tool, kwargs)
            require(not r.isError, tool + " failed: " + r.content[0].text)
            return json.loads(r.content[0].text)

        expected = 53
        for i, delay in enumerate(args.delays, 1):
            until = time.monotonic() + args.timeout + delay
            while True:
                state = await call("standby_status", topic=args.topic)
                if state["state"] == "ready" and time.time() - state["idle_since"] >= delay:
                    break
                require(
                    state["state"] in ("waiting_for_listener", "waiting_for_idle", "ready"),
                    "Standby inactive: " + state["state"],
                )
                require(time.monotonic() < until, "No live listener after the prior turn")
                if state["state"] == "ready":
                    remaining = max(0, delay - (time.time() - state["idle_since"]))
                    print(json.dumps({"round": i, "sleep_without_mcp": round(remaining, 2)}), flush=True)
                    await asyncio.sleep(remaining)
                else:
                    await asyncio.sleep(1)
            record = {
                "round": i,
                "mode": state["mode"],
                "quiet_seconds": round(time.time() - state["idle_since"], 2),
                "listeners": state["waiters"],
                **read_tail(path),
            }
            print(json.dumps(record), flush=True)
            if path:
                require(record["turn_ended_before_send"], "Previous native turn has not ended")
            if i == 1:
                question = "calculate 26 plus 27"
            else:
                delta = 12 + i
                question = (
                    f"use the numeric result of your previous answer in this discussion and add {delta}"
                )
                expected += delta
            label = f"{args.topic}R{i}"
            body = (
                f"Recall your word from {seed} in this chat and {question}. "
                f"After the required delivery prefix, output only {label} followed by the word and result, space separated. No tools."
            )
            result = await call(
                "send_message",
                topic=args.topic,
                targets=[target.name],
                body=body,
                round=i,
                key="test-" + label,
            )
            d = result["deliveries"][0]
            until = time.monotonic() + args.timeout
            while True:
                response = await call("receive", topic=args.topic, wait=5)
                if response["messages"]:
                    break
                require(not response["closed"] and time.monotonic() < until, "No paired reply")
            require(len(response["messages"]) == 1, "Expected one answer")
            reply = response["messages"][0]
            info = await call("standby_status", topic=args.topic)
            last = info["latest"]
            require(
                reply["kind"] == "reply"
                and reply["parent"] == result["seq"]
                and reply["sender"] == target.name
                and reply["seq"] == last["answer"]
                and d["id"] == last["id"]
                and last["attempts"] == 1
                and last["signaled"]
                and last["state"] == "replied",
                "Wrong reply, signal or attempt count",
            )
            text = reply["body"].strip()
            print(
                json.dumps(
                    {
                        "round": i,
                        "answer": text[:120],
                        "attempts": last["attempts"],
                        "strict_match": text == f"{label} {word} {expected}",
                    }
                ),
                flush=True,
            )
            require(text.splitlines()[0] == f"{label} {word} {expected}", "Incorrect first line or memory")
            await call("acknowledge", delivery=reply["delivery"])
        await call(
            "close_discussion", topic=args.topic, conclusion="Verified multiple same-chat responses via MCP"
        )
        print("All rounds matched. Standby closed.", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", required=True)
    p.add_argument("--home")
    p.add_argument("--sender", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--topic", required=True)
    p.add_argument("--seed", required=True)
    p.add_argument("--expect", required=True)
    p.add_argument("--delays", nargs="+", type=int, default=[10, 45, 70])
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--project-transcripts", help="Optional project folder name under ~/.cursor/projects")
    asyncio.run(test(p.parse_args()))
