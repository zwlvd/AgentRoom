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
    if rest:
        from agentroom.sidecar import app_child

        app_child(store, job, *rest)
    else:
        work(store, job)
