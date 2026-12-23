"""One project-scoped discussion API shared by MCP, CLI and the portable skill."""

from . import __version__, alerts, app_chats, background, chats, dialogue, standby, topics
from .room import content
from .store import identifier, one, require, uid


def _matches(grant, target):
    return grant is not None and (grant.store.path, grant.name, grant.version) == (
        target.store.path,
        target.name,
        target.version,
    )


def next_action(state, client):
    """A recovery hint is never permission to change a host's configuration."""
    if state in ("ready", "allowed"):
        return "send"
    if state == "mailbox":
        return "receiver_must_collect"
    if state in ("needs_sidecar", "needs_codex", "needs_chat", "wrong_sender"):
        return "report_missing_permission"
    if state in (
        "waiting_for_listener",
        "waiting_for_idle",
        "busy",
        "reserved",
        "received",
        "queued",
        "signaled",
    ):
        return "wait_for_readiness"
    if state in ("expired", "not_configured", "complete", "closed", "offline"):
        return "check_standby" if client == "cursor" else "check_app_listener"
    return "report_status"


class Contact:
    def __init__(self, agent, sidecar=None, codex=None, chat_target=None, *, pinned=None):
        self.agent = agent
        self.sidecar = sidecar
        self.codex = codex
        self.chat_target = chat_target
        self.pinned = pinned

    def list_agents(self):
        """Check this project's identity and each peer's original/new routes. Allowed is not proof of liveness."""
        return self._routes()

    def _routes(self, *, portable=False):
        info = self.agent.list_agents()
        info["version"] = __version__
        info["actions"] = ["send", "result", "discuss", "discussion", "report", "handoff", "updates"]
        info["receipts"] = {
            "policies": list(dialogue.POLICIES),
            "native_wake": self.agent.binding["client"] == "codex",
            "channel": "updates" if portable else "updates_or_mcp_logging",
            "max_clarifications": dialogue.MAX_FOLLOWUPS,
        }
        for peer in info["agents"]:
            name, client = peer["name"], peer["client"]
            peer["address"] = f"{name}:{peer['generation']}"
            if name == self.agent.name:
                continue
            target = self.agent.store.agent(name, peer["generation"])
            if client == "cursor":
                sub = peer.get("standby")
                if sub:
                    state = sub["state"] if self.agent.name in sub["senders"] else "wrong_sender"
                else:
                    state = peer.get("last_standby", {}).get("state", "not_configured")
            elif client == "antigravity":
                state = "allowed" if _matches(self.sidecar, target) else "needs_sidecar"
            elif client == "codex":
                state = "allowed" if portable or _matches(self.codex, target) else "needs_codex"
            else:
                state = "mailbox"
            peer["original"] = state
            peer["new"] = "unsupported"
            if {client, self.agent.binding["client"]} == {"codex", "antigravity"}:
                peer["new"] = "needs_chat"
                if portable or _matches(self.chat_target, target):
                    if client == "antigravity":
                        peer["app"] = app_chats.status(self.agent, target)
                        peer["new"] = peer["app"]["state"]
                    else:
                        peer["new"] = "allowed"
            peer["next_action"] = {k: next_action(peer[k], client) for k in ("original", "new")}
        return info

    def _target(self, to, chat):
        target = self.agent.store.agent(identifier(to))
        if self.pinned is not None:
            pins = self.pinned if isinstance(self.pinned, list) else [self.pinned]
            require(any(_matches(pin, target) for pin in pins), "Expired target binding")
        for grant in (self.codex, self.sidecar, self.chat_target):
            if grant is not None and grant.name == to:
                require(_matches(grant, target), "Target changed. Refresh the MCP configuration")
        require(target.name != self.agent.name, "Cannot send to self")
        if chat is not None:
            identifier(chat)
            require(_matches(self.chat_target, target), "Independent chat requires a matching --allow-chat")
        elif target.binding["client"] == "antigravity":
            require(_matches(self.sidecar, target), "Original App chat requires an explicit Sidecar grant")
        elif target.binding["client"] == "codex":
            require(_matches(self.codex, target), "Original Codex thread requires a matching --allow-codex")
        return target

    def send(self, to, body, key, new=False, chat=None, wait=45):
        """Ask one exact peer name. Default original. new=true opens a chat (label defaults to key). chat alone follows up. Fresh key per question, same arguments on retry."""
        require(type(new) is bool, "new must be boolean")
        content(body)
        identifier(key)
        chats._wait(wait)
        if new and chat is None:
            chat = key
        target = self._target(to, chat)
        if chat is not None:
            return chats.ask(
                self.agent,
                target,
                chat,
                body,
                key,
                wait,
                create=new,
                surface="app" if new and target.binding["client"] == "antigravity" else "auto",
                temporary_sidecar=_matches(self.sidecar, target),
            )

        # Only the process that inserted the request can wake the native client.
        # A duplicate must never call the transport, even if the first call is still queued.
        with self.agent.tx() as db:
            one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", to, target.version)
            previous = self._lookup(db, target, key)
            if previous:
                require(previous["body"] == body, "Key reused for another question")
                row = previous
            else:
                row = self._enqueue(db, target, body, key)
                if "delivery" not in row:
                    return row
        return self._answer(target, row, key, wait, dispatch=not previous)

    def _enqueue(self, db, target, body, key, *, topic=None, number=1):
        """Share the exact standby checks with group questions, before any transport is invoked."""
        to = target.name
        if target.binding["client"] == "cursor":
            sub = standby.current(db, to, target.version)
            if not sub:
                last = standby.last_inactive(db, to, target.version)
                return _blocked(to, key, last["state"] if last else "not_configured")
            if self.agent.name not in sub["senders"]:
                return _blocked(to, key, "wrong_sender")
            if sub["state"] != "ready":
                return _blocked(to, key, sub["state"])
            topic, number = sub["topic"], sub["sent"] + 1
        elif topic is None:
            topic = "direct-" + uid()
            db.execute("INSERT INTO discussions(topic,owner) VALUES(?,?)", (topic, self.agent.name))
        else:
            self.agent._open(db, topic)
        sent = self.agent._post(db, topic, [to], body, True, number, "request", key=key)
        return {"seq": sent["seq"], "delivery": sent["deliveries"][0]["id"]}

    def discuss(self, topic, targets, body, key, wait=0, answer_to=None, notify="off", wake=False):
        """Ask named peers. To resolve needs_input reuse topic, one target, fresh key, answer_to=delivery. notify: off/first/all/attention. wake=true only for explicit Codex return notification."""
        return topics.post(
            self, topic, targets, body, key, wait, answer_to=answer_to, notify=notify, wake=wake
        )

    def report(self, delivery, kind, body):
        """Respond to your claimed discussion request. progress is silent. ask, blocked and reply end this turn."""
        return dialogue.report(self.agent, delivery, kind, body)

    def handoff(
        self,
        to,
        topic,
        key,
        goal,
        next_step,
        summary="",
        constraints="",
        source=None,
        new=True,
        preview=False,
        wait=0,
    ):
        """Pass a bounded brief. Optional source is one completed discussion key, preview=true sends nothing. New chat by default. Set new=false only for an explicit original-chat handoff."""
        from .handoff import submit

        return submit(self, to, topic, key, goal, next_step, summary, constraints, source, new, preview, wait)

    def discussion(self, topic=None, key=None, wait=0, limit=10, before=None):
        """List topics, read a topic, or check your topic+key with wait=0..60. No resend. Only confirmed replies count. Pass next_before as before for older results."""
        return topics.read(self.agent, topic, key, wait, limit, before)

    def updates(self, after=0, wait=0, ack=None, limit=20):
        """New receipt pointers, no bodies. Check discussion(topic,key). ack=event token clears only that notice."""
        return alerts.read(self.agent, after, wait, ack, limit)

    def _lookup(self, db, target, key):
        rows = db.execute(
            """SELECT m.seq,m.body,m.kind,d.id AS delivery,d.target,d.generation
               FROM messages m JOIN deliveries d ON d.seq=m.seq
               WHERE m.sender=? AND m.generation=? AND m.request_key=?""",
            (self.agent.name, self.agent.version, key),
        ).fetchall()
        if not rows:
            return None
        row = rows[0]
        one(db, "SELECT 1 FROM agents WHERE name=? AND generation=?", target.name, target.version)
        require(
            len(rows) == 1
            and row["kind"] == "request"
            and row["target"] == target.name
            and row["generation"] == target.version,
            "This key belongs to another request or pairing",
        )
        return row

    def result(self, to, key, chat=None, wait=0):
        """Look up one answer without (re)sending. Include chat for independent turns. Only confirmed=true is an answer."""
        identifier(key)
        chats._wait(wait)
        target = self._target(to, chat)
        if chat is not None:
            return chats.status(self.agent, target, chat, key, wait)
        with self.agent.tx(False) as db:
            row = self._lookup(db, target, key)
            require(row, "Unknown request for this pairing")
        return self._answer(target, row, key, wait, dispatch=False)

    def _answer(self, target, row, key, wait, *, dispatch):
        if dispatch:
            info = background.wake(
                target,
                row["delivery"],
                int(wait),
                temporary_sidecar=target.binding["client"] == "antigravity",
            )
        else:
            info = background.read_answer(target, row["delivery"], wait)
        info = background.claim_answer(self.agent, row["seq"], info)
        if not info["confirmed"]:
            info.pop("answer", None)
        return {**info, "key": key, "surface": "original"}


def _blocked(to, key, state):
    return {
        "target": to,
        "key": key,
        "surface": "original",
        "state": state,
        "confirmed": False,
        "sent": False,
        "reason": "Cursor standby unavailable. Check list_agents before sending.",
    }


def status(store, sender, generation=None):
    """Read routes for an explicitly named portable-script or CLI identity, without granting a send."""
    if ":" in sender:
        require(generation is None, "Specify the generation once")
        agent = address(store, sender)
    else:
        agent = store.agent(sender, generation)
    return Contact(agent)._routes(portable=True)


def address(store, value):
    name, _, version = value.partition(":")
    require(version.isdecimal(), "Use name:generation from status")
    return store.agent(identifier(name), int(version))


def commands(sub, *, skill=False):
    if not skill:
        sub.add_parser("status", help="Show communication routes from a paired name").add_argument("sender")
    for name in ("send" if skill else "ask", "result"):
        cmd = sub.add_parser(name, help="Contact one paired agent" if name != "result" else "Read a reply")
        if not skill:
            cmd.add_argument("sender", help="Your name:generation")
        cmd.add_argument("target", help="Peer name:generation")
        cmd.add_argument("key")
        if name != "result":
            cmd.add_argument("body")
            cmd.add_argument("--new", action="store_true", help="Create an independent native chat")
            cmd.add_argument(
                "--temporary-sidecar", action="store_true", help="Allow one Antigravity App send"
            )
        cmd.add_argument("--chat", help="Independent chat label")
        cmd.add_argument("--wait", type=float, default=0 if name == "result" else 45)
    post = sub.add_parser("discuss", help="Ask selected original chats in one asynchronous round")
    read = sub.add_parser("discussion", help="List topics, read a topic or look up one round")
    for cmd in (post, read):
        if not skill:
            cmd.add_argument("sender", help="Your name:generation")
        cmd.add_argument("--wait", type=float, default=0)
    post.add_argument("topic")
    post.add_argument("key")
    post.add_argument("body")
    post.add_argument("--to", nargs="+", required=True, help="One or more name:generation addresses")
    post.add_argument("--temporary-sidecar", action="store_true", help="Allow one Antigravity App send")
    post.add_argument("--answer-to", help="Delivery ID of the original question that needs clarification")
    post.add_argument("--notify", choices=dialogue.POLICIES, default="off")
    post.add_argument("--wake", action="store_true", help="Allow one return notice to your own Codex thread")
    read.add_argument("topic", nargs="?")
    read.add_argument("key", nargs="?")
    read.add_argument("--before", type=int)
    read.add_argument("--limit", type=int, default=10)
    report = sub.add_parser("report", help="Respond to a claimed discussion")
    handoff = sub.add_parser("handoff", help="Hand off a bounded discussion brief")
    for cmd in (report, handoff):
        if not skill:
            cmd.add_argument("sender", help="Your name:generation")
    report.add_argument("delivery")
    report.add_argument("kind", choices=("progress", "ask", "blocked", "reply"))
    report.add_argument("body")
    handoff.add_argument("target", help="Peer name:generation")
    handoff.add_argument("topic")
    handoff.add_argument("key")
    handoff.add_argument("goal")
    handoff.add_argument("next_step")
    handoff.add_argument("--constraints", default="")
    handoff.add_argument("--summary", default="")
    handoff.add_argument("--source", help="Include excerpts of one completed key")
    handoff.add_argument("--original", action="store_true")
    handoff.add_argument("--preview", action="store_true")
    handoff.add_argument("--temporary-sidecar", action="store_true")
    handoff.add_argument("--wait", type=float, default=0)
    updates = sub.add_parser("updates", help="Read receipt pointers or wait up to one hour")
    if not skill:
        updates.add_argument("sender", help="Your name:generation")
    updates.add_argument("--after", type=int, default=0)
    updates.add_argument("--limit", type=int, default=20)
    updates.add_argument("--wait", type=float, default=0)
    updates.add_argument("--ack")


def command(store, args):
    sender = address(store, args.sender)
    if args.cmd == "updates":
        return alerts.read(sender, args.after, args.wait, args.ack, args.limit, max_wait=3600)
    if args.cmd == "report":
        return Contact(sender).report(args.delivery, args.kind, args.body)
    if args.cmd == "discussion":
        return Contact(sender).discussion(args.topic, args.key, args.wait, args.limit, args.before)
    if args.cmd == "discuss":
        targets = [address(store, value) for value in args.to]
        grants = {}
        for peer in targets:
            client = peer.binding["client"]
            if client in ("antigravity", "codex"):
                require(client not in grants, "Choose one original chat per native application")
                grants[client] = peer
        channel = Contact(
            sender,
            pinned=targets,
            codex=grants.get("codex"),
            sidecar=grants.get("antigravity") if args.temporary_sidecar else None,
        )
        return channel.discuss(
            args.topic,
            [t.name for t in targets],
            args.body,
            args.key,
            args.wait,
            args.answer_to,
            args.notify,
            args.wake,
        )
    target = address(store, args.target)
    client = target.binding["client"]
    read = args.cmd == "result"
    channel = Contact(
        sender,
        pinned=target,
        sidecar=target if client == "antigravity" and (read or args.temporary_sidecar) else None,
        codex=target if client == "codex" else None,
        chat_target=target,
    )
    if read:
        return channel.result(target.name, args.key, args.chat, args.wait)
    if args.cmd == "handoff":
        return channel.handoff(
            target.name,
            args.topic,
            args.key,
            args.goal,
            args.next_step,
            args.summary,
            args.constraints,
            args.source,
            not args.original,
            args.preview,
            args.wait,
        )
    return channel.send(target.name, args.body, args.key, args.new, args.chat, args.wait)
