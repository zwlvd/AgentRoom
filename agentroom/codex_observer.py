"""Isolated entry point for the bounded Codex reply observer."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from agentroom.codex import monitor
    from agentroom.store import Store

    workspace, home, name, generation, delivery, token, exe = sys.argv[1:]
    agent = Store(workspace, home, access="rw").agent(name, int(generation))
    monitor(agent, delivery, token, exe)
