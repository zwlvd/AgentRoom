"""Official Antigravity App agentapi in an App terminal or a Sidecar."""

import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .store import RoomError, canonical, require


def agentapi():
    require(os.getenv("ANTIGRAVITY_LS_ADDRESS"), "Run from the Antigravity App project terminal or Sidecar")
    if os.name == "nt":
        server = Path.home() / "AppData/Local/Programs/antigravity/resources/bin/language_server.exe"
        require(server.is_file(), "Antigravity App executable unavailable")
        return [str(server), "agentapi"]
    from .native import executable

    return [executable("agentapi")]


def matches_uri(uri, root):
    if not isinstance(uri, str):
        return False
    u = urlsplit(uri)
    if u.scheme != "file" or u.netloc not in ("", "localhost") or u.query or u.fragment:
        return False
    # The App percent-encodes the Windows drive colon. Python 3.11 checks it before decoding.
    raw = re.sub(r"^/([a-zA-Z])%3[Aa]/", r"/\1:/", u.path) if os.name == "nt" else u.path
    path = url2pathname(raw)
    return Path(path).is_absolute() and canonical(path) == canonical(root)


def verify(agent, metadata, session=None):
    binding = agent.binding
    sid = session or binding["session"]
    require(binding["client"] == "antigravity", "Wrong host")
    require(isinstance(metadata, dict) and metadata, "Missing conversation metadata")
    project = metadata.get("projectId")
    require(
        project and project == binding["instance"] and project != "local",
        "Project mismatch. Bind the Antigravity project UUID as --instance",
    )
    require(
        metadata.get("rootConversationId") in (None, "", sid)
        and metadata.get("conversationId", sid) == sid
        and not metadata.get("parentConversationId")
        and metadata.get("nestingDepth", 0) == 0
        and not metadata.get("isBattleModeFork")
        and not metadata.get("subagentSpec"),
        "Refusing nested or unrelated chat",
    )
    require(
        not any(metadata.get(key) for key in ("archived", "hidden", "isArchived", "isHidden", "isEphemeral")),
        "Conversation is hidden or archived",
    )
    uris = metadata.get("workspaceUris")
    require(
        isinstance(uris, list) and len(uris) == 1 and matches_uri(uris[0], agent.store.root),
        "Antigravity workspace mismatch",
    )
    if metadata.get("workspaces"):
        folders = metadata["workspaces"]
        require(
            isinstance(folders, list)
            and len(folders) == 1
            and isinstance(folders[0], dict)
            and matches_uri(folders[0].get("workspaceFolderAbsoluteUri"), agent.store.root),
            "Ambiguous Antigravity workspace",
        )


def api_call(argv):
    return subprocess.run(
        argv,
        check=False,
        timeout=18,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        shell=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def verify_target(agent, session=None):
    cmd = agentapi()
    try:
        result = api_call(cmd + ["get-conversation-metadata", session or agent.binding["session"]])
        data = json.loads(result.stdout)
        metadata = data["response"]["conversationMetadata"]["metadata"]
    except (KeyError, ValueError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        raise RoomError("agentapi metadata lookup failed") from exc
    require(result.returncode == 0 and not data.get("error"), "agentapi rejected metadata request")
    verify(agent, metadata, session)
    agent.store.record(agent.binding, "agentapi", "get-conversation-metadata", "verified")
    return cmd


def send(agent, delivery):
    """Require the visible, attributed user-input mode. Never elevate peer data into a system message."""
    from .native import check, reserve

    cmd = verify_target(agent)
    job = reserve(agent, delivery, discussion_only=True)
    if not job:
        return None
    delivery = job["delivery"]
    check(agent, delivery)
    status = "unknown"
    try:
        result = api_call([*cmd, "send-message", "--as-user", job["session"], job["prompt"]])
        if result.returncode:
            status = "agentapi_rejected_or_unknown"
        else:
            data = json.loads(result.stdout)
            message = data["response"]["sendMessage"]
            if message.get("recipientId") == job["session"] and not data.get("error"):
                status = "submitted_unconfirmed"
    except (KeyError, ValueError, TypeError, AttributeError, OSError, subprocess.TimeoutExpired):
        # A command timeout, malformed acknowledgement or child error is not proof of non-delivery.
        pass
    agent.store.record(agent.binding, "agentapi", "send-message", status)
    with agent.tx() as db:
        db.execute("UPDATE deliveries SET detail=? WHERE id=?", (status, delivery))
    return {"delivery": delivery, "status": status}
