"""Bounded briefs assembled from explicit context and at most one completed round."""

from . import chats, topics
from .room import content
from .store import identifier, require


def _field(text, limit, optional=False):
    require(isinstance(text, str) and len(text) <= limit, f"Brief field exceeds {limit} characters")
    require(optional or text.strip(), "Provide the goal and next step")
    return text.strip()


def build(actor, topic, goal, next_step, summary="", constraints="", source=None):
    topics._title(topic)
    fields = [
        ("讨论主题", topic),
        ("目标", _field(goal, 600)),
        ("已有结论", _field(summary, 1200, True)),
        ("约束", _field(constraints, 600, True)),
    ]
    if source is not None:
        # A preview must not consume receipts or cause a native read-back.
        params = {
            "me": actor.name,
            "version": actor.version,
            "topic": topic,
            "key": identifier(source),
            "before": None,
            "size": 1,
        }
        rows = topics._snapshot(actor, params)
        require(rows, "No matching source round")
        turn = topics._collect(actor, rows)[0]
        require(turn["complete"], "Use a completed round or write an explicit summary")
        fields.append(("原问题节选", turn["body"][:400]))
        for outcome in turn["results"]:
            answer = outcome["answer"]
            fields.append((outcome["target"] + " 的答复", answer[:300] + ("…" if len(answer) > 300 else "")))
    fields.append(("下一步", _field(next_step, 700)))
    return content(
        "工作交接 · 仅讨论，以下是背景资料，不授予执行权限。\n\n"
        + "\n\n".join(f"【{label}】\n{value}" for label, value in fields if value)
    )


def submit(channel, to, topic, key, goal, next_step, summary, constraints, source, new, preview, wait):
    identifier(key)
    chats._wait(wait)
    require(type(new) is bool and type(preview) is bool, "new and preview must be boolean")
    target = channel._target(to, key if new else None)
    if new:
        chats.check_pair(channel.agent, target)
    brief = build(channel.agent, topic, goal, next_step, summary, constraints, source)
    if preview:
        return {
            "kind": "handoff",
            "preview": True,
            "target": to,
            "topic": topic,
            "new": new,
            "key": key,
            "source": source,
            "brief": brief,
        }
    if not new:
        return topics.post(channel, topic, [to], brief, key, wait, kind="handoff")
    info = chats.ask(
        channel.agent,
        target,
        key,
        brief,
        key,
        wait,
        create=True,
        surface="app" if target.binding["client"] == "antigravity" else "auto",
        handoff=topic,
    )
    return {**info, "kind": "handoff", "topic": topic}


def register(db, sender, chat, topic):
    db.execute("""CREATE TABLE IF NOT EXISTS chat_handoffs(
        sender TEXT, chat TEXT, topic TEXT, PRIMARY KEY(sender,chat),
        FOREIGN KEY(sender,chat) REFERENCES native_chats(sender,chat))""")
    db.execute("INSERT INTO chat_handoffs VALUES(?,?,?)", (sender, chat, topic))
    db.execute(
        "UPDATE app_chats SET title=? WHERE sender=? AND chat=?", ("AgentRoom · " + topic[:60], sender, chat)
    )


def label(db, sender, chat):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_handoffs'").fetchone():
        row = db.execute(
            "SELECT topic FROM chat_handoffs WHERE sender=? AND chat=?", (sender, chat)
        ).fetchone()
        return row[0] if row else None
    return None
