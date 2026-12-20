"""Isolated Python entry point for clients whose working directory varies."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from agentroom.cli import main

    main()
