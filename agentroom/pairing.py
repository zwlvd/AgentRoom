"""One-time native pairing. Only a matching, fresh challenge may create a binding."""

import json
import os
import time

from .native import command, hook, hook_config, hook_path
from .store import identifier, require, uid


def _file(store, name):
    return store.path.parent / f"pair-{identifier(name)}.json"


def prepare(store, name, client, instance, follow):
    with store.tx(False) as db:
        require(
            not db.execute("SELECT 1 FROM agents WHERE name=?", (name,)).fetchone(),
            "Already bound. Use config or explicitly replace the binding",
        )
    path = _file(store, name)
    code = uid()[:16]
    phrase = "AgentRoom pair " + code
    args = [*command(store), "pair-hook", name, code]
    settings = hook_config(client, args, follow)
    temp = path.with_suffix(".tmp-" + uid())
    with temp.open("x", encoding="utf-8") as f:
        json.dump(
            {
                "client": client,
                "instance": instance,
                "phrase": phrase,
                "expires": time.time() + 600,
                "follow": follow,
            },
            f,
        )
    os.replace(temp, path)
    location = ".cursor/hooks.json" if client == "cursor" else ".agents/hooks.json"
    return {"file": location, "merge": settings, "phrase": phrase, "expires_in": 600}


def handle(store, name, code, data):
    path = _file(store, name)
    entry = json.loads(path.read_text(encoding="utf-8"))
    if entry["phrase"] != "AgentRoom pair " + code:
        return {}
    client = entry["client"]
    if "generation" in entry:
        return hook(store.agent(name, entry["generation"]), data, entry["follow"])
    cursor = client == "cursor"
    event = data.get("hook_event_name" if cursor else "hookEventName")
    if time.time() >= entry["expires"] or event != ("beforeSubmitPrompt" if cursor else "PreInvocation"):
        return {}
    roots = data.get("workspace_roots" if cursor else "workspacePaths", [])
    if len(roots) != 1 or hook_path(roots[0]) != str(store.root):
        return {}
    session = data.get("conversation_id" if cursor else "conversationId")
    if not session or data.get("rootConversationId") not in (None, "", session):
        return {}
    text = data.get("prompt" if cursor else "lastUserInput", "")
    if not isinstance(text, str) or text.strip() != entry["phrase"]:
        return {}
    binding = store.bind(name, client, session, entry["instance"])
    entry["generation"] = binding["generation"]
    temp = path.with_suffix(".tmp-" + uid())
    temp.write_text(json.dumps(entry), encoding="utf-8")
    os.replace(temp, path)
    store.observe(binding, data.get("model" if cursor else "modelName"))
    store.record(binding, "hook", "pair", "matched")
    return {}
