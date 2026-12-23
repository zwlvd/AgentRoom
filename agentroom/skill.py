"""Build an allowlisted, pip-free skill from the same sources as the CLI and MCP server."""

import tempfile
import time
import zipfile
from pathlib import Path

from . import __version__
from .store import require, uid

NAME = "agentroom-collab"
ASSETS = ("SKILL.md", "agents/openai.yaml", "references/team.md", "references/dialogue.md", "scripts/room.py")
MODULES = (
    "__init__",
    "alerts",
    "antigravity",
    "app_chats",
    "background",
    "chat_hosts",
    "chat_worker",
    "chats",
    "codex",
    "codex_observer",
    "contact",
    "dialogue",
    "handoff",
    "listener",
    "mcp",
    "native",
    "room",
    "sidecar",
    "standby",
    "store",
    "topics",
)


def _text(path):
    # Keep exports identical across LF and CRLF checkouts.
    return path.read_text(encoding="utf-8").encode("utf-8")


def files():
    base = Path(__file__).resolve().parent
    payload = {name: _text(base / NAME / name) for name in ASSETS}
    for module in MODULES:
        payload[f"scripts/_runtime/agentroom/{module}.py"] = _text(base / f"{module}.py")
    return payload


def _rename(source, destination):
    """Windows may briefly hold newly staged files. Never replace a concurrent install."""
    for attempt in range(5):
        try:
            return source.rename(destination)
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32) or destination.exists() or attempt == 4:
                raise
            time.sleep(0.05 * 2**attempt)


def package(root=None, archive=None, *, upgrade=False):
    """Do not overwrite a modified skill, or include project settings, databases or bytecode."""
    payload = files()
    info = {"name": NAME, "version": __version__}
    if archive is not None:
        require(not upgrade, "Choose either --upgrade or --zip")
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
    backup = None
    if dest.exists():
        if all((dest / name).is_file() and _text(dest / name) == data for name, data in payload.items()):
            return {**info, "status": "unchanged"}
        require(
            upgrade and dest.is_dir() and dest.resolve() == dest and (dest / "SKILL.md").is_file(),
            f"Different skill exists at {dest}. Use --upgrade to back it up or choose another --root.",
        )
        backup = parent.parent / f".{NAME}-backup-{uid()}"
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp) / NAME
        for name, data in payload.items():
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        if backup:
            _rename(dest, backup)
        try:
            _rename(stage, dest)
        except OSError:
            if backup and not dest.exists():
                _rename(backup, dest)
            raise
    if backup:
        return {**info, "status": "upgraded", "backup": str(backup)}
    return {**info, "status": "installed"}
