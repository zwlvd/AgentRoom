"""Local chat-only participants and an isolated end-to-end demonstration."""

import http.client
import json
import multiprocessing as mp
import tempfile
import time
from pathlib import Path

from .store import RoomError, Store, require


def chat(model, messages, timeout):
    require("cloud" not in model.lower(), "Use a local Ollama model")
    # Deliberately use only loopback. Do not honor proxies, follow redirects, or pull models.
    client = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        client.request("GET", "/api/tags")
        tags = client.getresponse()
        require(tags.status == 200, "Cannot list local models")
        models = json.load(tags).get("models", [])
        require(
            any(
                m.get("name") == model and not m.get("remote_host") and not m.get("remote_model")
                for m in models
            ),
            "Specify an installed local model including its tag",
        )
        data = json.dumps(
            {
                "model": model,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {"num_predict": 180, "temperature": 0.1},
            }
        )
        client.request("POST", "/api/chat", data, {"Content-Type": "application/json"})
        result = client.getresponse()
        require(result.status == 200, f"Ollama HTTP {result.status}")
        body = json.load(result)
        text = body.get("message", {}).get("content", "").strip()
        require(body.get("done") and text, "No completed Ollama answer")
        return text
    finally:
        client.close()


def worker(agent, model, role, timeout, *, simulated=False, stop=None):
    require(1 <= timeout <= 3600, "timeout must be 1..3600")
    require(agent.binding["client"] == ("local" if simulated else "ollama"), "Wrong worker binding")
    until = time.monotonic() + timeout
    threads, count = {}, 0
    agent.store.observe(agent.binding, "fixture" if simulated else model)
    while time.monotonic() < until and not (stop and stop.is_set()):
        batch = agent.receive(wait=min(0.5, max(0, until - time.monotonic())))
        for m in batch["messages"]:
            if not m["needs_reply"]:
                continue
            history = threads.setdefault(m["topic"], [])
            message = {"role": "user", "content": f"From {m['sender']}: {m['body']}"}
            if m["task"]:
                answer = "Chat-only worker. No file actions performed."
                agent.update_task(m["task"], "blocked", answer)
            elif simulated:
                answer = f"fixture {agent.name}, round {m['round']}, request {m['seq']}"
            else:
                context = [
                    {"role": "system", "content": role + " Reply briefly. No tools or file actions."},
                    *history[-8:],
                    message,
                ]
                answer = chat(model, context, max(1, until - time.monotonic()))
            history.extend([message, {"role": "assistant", "content": answer}])
            agent.reply(m["delivery"], answer)
            count += 1
    return {"replies": count}


def _run(root, home, name, role, model, timeout, stop):
    worker(Store(root, home).agent(name), model, role, timeout, simulated=model is None, stop=stop)


def demo(model=None, timeout=150):
    require(5 <= timeout <= 900, "demo timeout must be 5..900 seconds")
    ctx = mp.get_context("spawn")
    stop = ctx.Event()
    with tempfile.TemporaryDirectory(prefix="agentroom-") as tmp:
        root = Path(tmp) / "demo"
        root.mkdir()
        store = Store(root, Path(tmp) / "state")
        store.bind("lead")
        lead = store.agent("lead")
        roles = {
            "design": "You are a Python developer. Propose precise code or an API contract.",
            "review": "You are a test engineer. Give concrete test inputs and expected results.",
        }
        children = []
        end = time.monotonic() + timeout
        try:
            for name, role in roles.items():
                store.bind(name, "ollama" if model else "local")
                child = ctx.Process(target=_run, args=(root, store.home, name, role, model, timeout, stop))
                child.start()
                children.append(child)

            def collect(expected):
                replies = {}
                while set(replies) != set(expected):
                    require(
                        time.monotonic() < end,
                        "Demo timeout waiting for " + str(set(expected) - set(replies)),
                    )
                    require(not any(p.exitcode for p in children), "Worker failed. Inspect stderr")
                    for m in lead.receive("mean", wait=0.6)["messages"]:
                        require(m["kind"] == "reply" and m["sender"] not in replies, "Unexpected response")
                        replies[m["sender"]] = m["body"]
                        lead.acknowledge(m["delivery"])
                return replies

            lead.send_message(
                "mean",
                list(roles),
                "Python mean(xs) uses sum(xs)/len(xs). For an empty list "
                "it must raise ValueError. Propose a patch or a test in <= 50 words.",
                key="first",
            )
            first = collect(roles)
            for name, peer in (("design", "review"), ("review", "design")):
                lead.send_message(
                    "mean",
                    [name],
                    "Review this other answer against the original requirement. "
                    "One concise sentence, mention ValueError: " + first[peer],
                    round=2,
                    key=name,
                )
            second = collect(roles)
            lead.close_discussion("mean", "Both independent contributions and cross-reviews received.")
            return {
                "mode": "ollama" if model else "protocol-fixture",
                "model": model,
                "workers": len(children),
                "rounds": [first, second],
                "messages": len(lead.get_history("mean")["messages"]),
            }
        finally:
            stop.set()
            for p in children:
                p.join(2)
                if p.is_alive():
                    p.terminate()
                    p.join(3)
                if p.is_alive():
                    raise RoomError("A demo worker did not stop")
