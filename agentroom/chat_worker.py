"""Isolated, single-turn worker for the portable skill, MCP and CLI."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from agentroom.chats import work
    from agentroom.store import Store

    workspace, home, job, *rest = sys.argv[1:]
    store = Store(workspace, home, access="rw")
    if job == "_sidecar":
        from agentroom.sidecar import run_child

        name, flag, generation, delivery, key, expiry = rest
        if flag != "--generation":
            raise SystemExit(2)
        run_child(store.agent(name, int(generation)), delivery, key, int(expiry))
    elif job.startswith("receipt-") and not rest:
        from agentroom.alerts import dispatch

        dispatch(store, job.removeprefix("receipt-"))
    elif job.startswith("discussion-") and not rest:
        from agentroom.topics import dispatch

        dispatch(store, job.removeprefix("discussion-"))
    elif rest:
        from agentroom.sidecar import app_child

        app_child(store, job, *rest)
    else:
        work(store, job)
