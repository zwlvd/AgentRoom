"""Project catalog for the Windows desktop. Only the operator's own catalog is writable."""

import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from . import __version__, board_view
from .store import Store, canonical, require, uid


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def default_home():
    return Path(os.environ.get("AGENTROOM_HOME") or Path.home() / ".agentroom").resolve()


def read_config(path):
    if not path.exists():
        return {"projects": [], "homes": []}
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(config, dict), "Invalid desktop catalog")
    for key in ("homes", "projects"):
        require(isinstance(config.get(key), list), "Invalid desktop catalog")
    return config


def save_config(path, config):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.with_name(uid() + ".tmp")
    try:
        with stage.open("x", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)


def remember(config, folder, name=None):
    path = Path(folder).resolve()
    require(path.is_dir(), "Unavailable project folder")
    if any(canonical(entry["path"]) == canonical(path) for entry in config["projects"]):
        return
    config["projects"].append({"path": str(path), "name": name or path.name or str(path)})


def _discover(homes, known):
    """Resolve only hash-matching folders. No filesystem crawl or reading native chat storage."""
    for home in homes:
        if not home.is_dir():
            continue
        for db in sorted(home.glob("*/room.sqlite3")):
            folder = db.parent
            key = folder.name
            if not re.fullmatch("[a-f0-9]{64}", key) or folder.is_symlink() or db.is_symlink():
                continue
            if db.resolve().parent.parent != home:
                continue
            marker = folder / "workspace.txt"
            if key not in known and marker.is_file() and not marker.is_symlink():
                try:
                    if marker.stat().st_size > 32768:
                        continue
                    raw = marker.read_text(encoding="utf-8")
                    if not raw.startswith(("\\\\", "//")) and digest(raw) == key and Path(raw).is_absolute():
                        known[key] = {"name": Path(raw).name, "path": raw}
                except (OSError, ValueError):
                    pass
            yield key, home


class Catalog:
    def __init__(self, config_path, home=None):
        self.path = Path(config_path)
        self.home = Path(home or default_home()).resolve()
        self.pinned = {}
        self.roots = {}

    def _project(self, key, item, home):
        suffix = digest(str(home))[:12] if home else ""
        project_id = key + suffix
        path = Path(item["path"]) if item else None
        result = {
            "id": project_id,
            "name": item["name"] if item else "历史项目 · " + key[:6],
            "path": str(path) if path else "",
            "status": "unpaired" if path else "unlinked",
            "members": [],
            "items": [],
            "me": "",
            "generation": 0,
        }
        if not path:
            return result
        try:
            if not path.is_dir():
                result["status"] = "missing"
                return result
            if not home:
                return result
            store = Store(path, home, access="ro")
            require(store.workspace == key, "Project moved")
            self.roots[project_id] = store
            with store.tx(write=False) as db:
                members = [
                    dict(r)
                    for r in db.execute(
                        """SELECT name,client,generation FROM agents
                       ORDER BY CASE client WHEN 'codex' THEN 0 WHEN 'antigravity' THEN 1
                       WHEN 'cursor' THEN 2 ELSE 3 END, name"""
                    )
                ]
                typed = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='discussion_options'"
                ).fetchone()
                recent = typed and db.execute("SELECT 1 FROM discussion_options LIMIT 1").fetchone()
            if not members:
                return result
            result["members"] = members
            pin = self.pinned.setdefault(project_id, (members[0]["name"], members[0]["generation"]))
            if not any((m["name"], m["generation"]) == pin for m in members):
                result["status"] = "changed"
                return result
            actor = store.agent(*pin)
            view = board_view.snapshot(actor)
            result.update(
                status="connected",
                legacy=bool(view["items"] and not recent),
                me=actor.name,
                generation=actor.version,
                items=view["items"],
            )
        except (sqlite3.Error, OSError, ValueError):
            result["status"] = "unavailable"
        return result

    def snapshot(self):
        config = read_config(self.path)
        known = {}
        for row in config["projects"]:
            key = digest(canonical(row["path"]))
            known[key] = row
        homes = list(dict.fromkeys([self.home, *(Path(h).resolve() for h in config["homes"])]))
        self.roots = {}
        found = list(_discover(homes, known))
        projects = [self._project(key, known.get(key), home) for key, home in found]
        used = {key for key, _ in found}
        projects.extend(self._project(k, row, None) for k, row in known.items() if k not in used)
        return {"version": __version__, "generated": time.time(), "projects": projects}

    def command(self, message):
        action = message["action"]
        if action == "view":
            key = message["id"]
            store = self.roots[key]
            actor = store.agent(message["name"], int(message["generation"]))
            self.pinned[key] = actor.name, actor.version
        elif action in ("folder", "home"):
            # Only the native picker supplies paths. The renderer can never submit a path.
            config = read_config(self.path)
            root = Path(message["folder"]).resolve()
            require(root.is_dir(), "Missing folder")
            if action == "folder":
                remember(config, root)
            else:
                if (root / "room.sqlite3").is_file() and re.fullmatch("[a-f0-9]{64}", root.name):
                    root = root.parent
                require(next(_discover([root], {}), None), "Not a state directory")
                if str(root) not in config["homes"]:
                    config["homes"].append(str(root))
            save_config(self.path, config)
        else:
            require(action == "refresh", "Unsupported action")
        return self.snapshot()


def shell():
    """Generate a static, data-free WebView. Project contents only cross a private pipe."""
    assets = board_view.ASSETS
    template = board_view.render(
        {"live": False, "members": [], "items": [], "me": "", "version": __version__}
    )
    return (
        template.replace("<body>", '<body class="desktop">')
        .replace(
            '<meta charset="utf-8">',
            '<meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            "script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
            "connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'\">",
        )
        .replace("</style>", (assets / "hub.css").read_text(encoding="utf-8") + "</style>")
        .replace("<!--DESK-->", '<div id="projects"></div>')
        .replace(
            "<!--DESK-SCRIPT-->", "<script>" + (assets / "hub.js").read_text(encoding="utf-8") + "</script>"
        )
    )


def serve(path):
    catalog = Catalog(path)
    for line in sys.stdin.buffer:
        try:
            payload = catalog.command(json.loads(line))
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
            payload = {"error": "无法读取目录或绑定已变化。请核实后刷新。"}
        print(json.dumps(payload, ensure_ascii=True, separators=(",", ":")), flush=True)
