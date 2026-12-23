"""Explicit native new/continue operations. No current-window or most-recent selectors."""

import json
import re
import subprocess
import time
import uuid
from pathlib import Path

from . import antigravity, codex, native
from .store import RoomError, canonical, require


class PreflightError(RoomError):
    """agy rejected startup before emitting any turn or allocating a new ID."""


def _workspace(path, root):
    require(
        isinstance(path, str) and Path(path).is_absolute() and canonical(path) == str(root),
        "Native workspace mismatch",
    )


def codex_turn(exe, target, session, job, prompt, verify, label):
    root = target.store.root
    with codex.AppServer(exe) as server:
        if session:
            info = server.call("thread/read", {"threadId": session})["thread"]
            require(info["id"] == session, "Unexpected Codex thread")
            _workspace(info["cwd"], root)
            recent = server.call("thread/turns/list", {"threadId": session, "limit": 1, "itemsView": "full"})[
                "data"
            ]
            require(recent and recent[0]["status"] == "completed", "Codex thread not idle")
            thread = server.call(
                "thread/resume", {"threadId": session, "excludeTurns": True, "sandbox": "read-only"}
            )["thread"]
            require(thread["id"] == session, "Unexpected resumed thread")
        else:
            thread = server.call(
                "thread/start", {"cwd": str(root), "sandbox": "read-only", "ephemeral": False}
            )["thread"]
        _workspace(thread["cwd"], root)
        sid = thread["id"]
        verify(sid)
        turn = server.call(
            "turn/start", {"threadId": sid, "input": [{"type": "text", "text": prompt, "text_elements": []}]}
        )["turn"]
        deadline = time.monotonic() + 105
        while time.monotonic() < deadline:
            page = server.call("thread/turns/list", {"threadId": sid, "limit": 4, "itemsView": "full"})
            for item in page["data"]:
                if item["id"] == turn["id"] and item["status"] != "inProgress":
                    state, answer = codex.match([item], prompt, job)
                    require(state == "matched", "Codex did not return the expected final reply")
                    if not session:
                        # Older clients can lack the optional naming API. The answer is already final.
                        try:
                            server.call("thread/name/set", {"threadId": sid, "name": f"AgentRoom · {label}"})
                        except (OSError, RoomError):
                            pass
                    return answer
            time.sleep(1)
        raise RoomError("Timed out waiting for Codex")


def project(target):
    """Fail closed unless the bound Antigravity project has exactly this one local root."""
    project_id = target.binding["instance"]
    try:
        require(str(uuid.UUID(project_id)) == project_id, "Bind the Antigravity project UUID as --instance")
        path = Path.home() / ".gemini" / "config" / "projects" / (project_id + ".json")
        manifest = json.loads(path.read_bytes())
        resources = manifest["projectResources"]["resources"]
        require(
            manifest["id"] == project_id and isinstance(resources, list) and len(resources) == 1,
            "Ambiguous Antigravity project",
        )
        resource = resources[0]
        folders = [resource[k] for k in ("gitFolder", "localFolder", "folder") if k in resource]
        require(
            len(folders) == 1 and antigravity.matches_uri(folders[0]["folderUri"], target.store.root),
            "Antigravity workspace mismatch",
        )
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise RoomError("Check the paired Antigravity project UUID and its single local workspace") from exc
    return project_id


def agy_turn(exe, target, session, job, prompt, verify, label):
    args = [
        exe,
        "--project",
        project(target),
        "--sandbox",
        "--disable-slash-commands",
        "--output-format",
        "stream-json",
        "--print-timeout",
        "105s",
    ]
    if session:
        args.extend(["--conversation", session])
    proc = subprocess.run(
        [*args, "--print", prompt],
        cwd=target.store.root,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        timeout=130,
        creationflags=codex.FLAGS,
    )
    events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    starts = [ev["init"] for ev in events if ev.get("event") == "init"]
    results = [ev["result"] for ev in events if ev.get("event") == "result"]
    if proc.returncode or any(r.get("status") != "SUCCESS" for r in results):
        # Surface a category, never the provider's raw logs, prompt or account data.
        reason = proc.stderr.decode("utf-8", errors="replace") + " ".join(
            str(r.get("error", "")) for r in results
        )
        if (
            proc.returncode
            and len(events) == len(results) <= 1
            and all(
                r.get("status") == "ERROR"
                and not r.get("response")
                and r.get("conversation_id") in (None, "", session)
                for r in results
            )
            and re.search(
                r"eligibility check failed:[^\r\n]*(?:\bEOF\b|connection reset)", reason, re.IGNORECASE
            )
        ):
            raise PreflightError("agy could not connect during eligibility check")
        for code, message in (
            ("quota", "model quota reached"),
            ("rate limit", "rate limited"),
            ("unauthenticated", "sign in to agy"),
            ("permission", "permission required"),
            ("not found", "project or conversation not found"),
            ("already", "conversation busy"),
            ("timeout", "timeout"),
            ("unavailable", "service unavailable"),
        ):
            if code in reason.lower():
                raise RoomError("agy failed: " + message)
        raise RoomError(f"agy failed (exit {proc.returncode}). Check the native client")
    require(len(starts) == 1 and len(results) == 1, "Ambiguous agy response")
    _workspace(starts[0]["cwd"], target.store.root)
    result = results[0]
    verify(result["conversation_id"])
    match = native.MARKER.fullmatch(result["response"].strip())
    require(match and match[1] == job and match[2].strip(), "Antigravity did not return the expected reply")
    return match[2].strip()
