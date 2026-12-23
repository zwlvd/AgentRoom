"""Desktop-only entry point. Isolated CPython with stdin/stdout connected to the parent window."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agentroom.hub import serve

serve(Path(sys.argv[1]))
