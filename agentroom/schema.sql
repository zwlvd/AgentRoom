CREATE TABLE IF NOT EXISTS agents (
    name TEXT PRIMARY KEY, client TEXT NOT NULL, instance TEXT NOT NULL,
    session TEXT NOT NULL, generation INTEGER NOT NULL, model TEXT, effort TEXT, seen REAL,
    UNIQUE(client,instance,session)
);
CREATE TABLE IF NOT EXISTS discussions (
    topic TEXT PRIMARY KEY, owner TEXT NOT NULL, closed REAL, conclusion TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL REFERENCES discussions,
    sender TEXT NOT NULL, generation INTEGER NOT NULL, body TEXT NOT NULL,
    round INTEGER NOT NULL, parent INTEGER REFERENCES messages, kind TEXT NOT NULL,
    created REAL NOT NULL, request_key TEXT, task TEXT,
    UNIQUE(sender,generation,request_key)
);
CREATE TABLE IF NOT EXISTS deliveries (
    id TEXT PRIMARY KEY, seq INTEGER NOT NULL REFERENCES messages, target TEXT NOT NULL,
    generation INTEGER NOT NULL, needs_reply INTEGER NOT NULL, state TEXT NOT NULL,
    attempts INTEGER DEFAULT 0, detail TEXT, accepted REAL, shown REAL, answer INTEGER REFERENCES messages,
    UNIQUE(seq,target)
);
CREATE INDEX IF NOT EXISTS inbox ON deliveries(target,generation,state,seq);
CREATE INDEX IF NOT EXISTS timeline ON messages(topic,seq);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, topic TEXT NOT NULL REFERENCES discussions, assignee TEXT NOT NULL,
    generation INTEGER NOT NULL, scope TEXT NOT NULL, depends TEXT NOT NULL, status TEXT NOT NULL,
    evidence TEXT, deadline REAL, updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS leases (
    path TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES tasks, holder TEXT NOT NULL,
    generation INTEGER NOT NULL, baseline TEXT NOT NULL, expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notices (
    seq INTEGER NOT NULL REFERENCES messages, agent TEXT NOT NULL, generation INTEGER NOT NULL,
    status TEXT NOT NULL, PRIMARY KEY(seq,agent,generation)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, generation INTEGER NOT NULL, transport TEXT NOT NULL,
    operation TEXT NOT NULL, outcome TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS listeners (
    agent TEXT PRIMARY KEY REFERENCES agents, generation INTEGER NOT NULL,
    token TEXT NOT NULL, expires REAL NOT NULL, heartbeat REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS stop_windows (
    agent TEXT PRIMARY KEY REFERENCES agents, generation INTEGER NOT NULL,
    expires REAL NOT NULL, seconds INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cursor_standby (
    topic TEXT PRIMARY KEY REFERENCES discussions, target TEXT NOT NULL REFERENCES agents,
    generation INTEGER NOT NULL, sender TEXT NOT NULL REFERENCES agents, source_version INTEGER NOT NULL,
    expires REAL NOT NULL, budget INTEGER NOT NULL, idle_since REAL
);
CREATE TABLE IF NOT EXISTS cursor_holds (
    topic TEXT PRIMARY KEY REFERENCES cursor_standby, window_seconds INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cursor_waiters (
    token TEXT PRIMARY KEY, topic TEXT NOT NULL REFERENCES cursor_standby, heartbeat REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS waiters_by_topic ON cursor_waiters(topic, heartbeat);
CREATE TABLE IF NOT EXISTS cursor_signals (
    delivery TEXT PRIMARY KEY REFERENCES deliveries, topic TEXT NOT NULL REFERENCES cursor_standby,
    signaled REAL NOT NULL, idle_since REAL NOT NULL
);
