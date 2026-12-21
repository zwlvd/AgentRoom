"""Build an allowlisted, pip-free skill from the same sources as the CLI and MCP server."""

import tempfile
import zipfile
from pathlib import Path

from . import __version__
from .store import require

NAME = "agentroom-collab"
ASSETS = ("SKILL.md", "agents/openai.yaml", "references/team.md", "scripts/room.py")
MODULES = ("__init__", "background", "listener", "mcp", "native", "room", "standby", "store")


def _text(path):
    # Keep exports identical across LF and CRLF checkouts.
    return path.read_text(encoding="utf-8").encode("utf-8")


def files():
    base = Path(__file__).resolve().parent
    payload = {name: _text(base / NAME / name) for name in ASSETS}
    for module in MODULES:
        payload[f"scripts/_runtime/agentroom/{module}.py"] = _text(base / f"{module}.py")
    return payload


def package(root=None, archive=None):
    """Do not overwrite a modified skill, or include project settings, databases or bytecode."""
    payload = files()
    info = {"name": NAME, "version": __version__}
    if archive is not None:
        archive = Path(archive).expanduser().absolute()
        archive.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive, "x") as output:
            for name, data in payload.items():
                entry = zipfile.ZipInfo(f"{NAME}/{name}")
                entry.external_attr = 0o100644 << 16
                output.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
        return {**info, "archive": str(archive)}

    parent = Path(root).expanduser().resolve() if root else Path.home() / ".agents" / "skills"
    dest = parent / NAME
    info["path"] = str(dest)
    require(not dest.is_symlink(), f"Skill destination is a symbolic link: {dest}")
    if dest.exists():
        require(
            all((dest / name).is_file() and _text(dest / name) == data for name, data in payload.items()),
            f"Different skill exists at {dest}. Back it up or choose another --root.",
        )
        return {**info, "status": "unchanged"}
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp) / NAME
        for name, data in payload.items():
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        stage.rename(dest)
    return {**info, "status": "installed"}
