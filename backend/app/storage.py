import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, active INTEGER NOT NULL, minute INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'GATHERING', delayed INTEGER NOT NULL DEFAULT 1,
    seeded INTEGER NOT NULL DEFAULT 0, clarification TEXT, created TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS active_run ON runs(active) WHERE active = 1;
CREATE TABLE IF NOT EXISTS orders (
    run TEXT REFERENCES runs(id) ON DELETE CASCADE, order_id TEXT, items TEXT NOT NULL,
    total INTEGER NOT NULL, current_items TEXT NOT NULL, PRIMARY KEY(run, order_id)
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, run TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    role TEXT NOT NULL, source TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
    last_seq INTEGER NOT NULL DEFAULT 0, spoken_offer TEXT, spoken_choices TEXT,
    expires TEXT, language TEXT NOT NULL DEFAULT 'en'
);
CREATE TABLE IF NOT EXISTS inbound (
    run TEXT REFERENCES runs(id) ON DELETE CASCADE, scope TEXT, event_id TEXT, request TEXT NOT NULL,
    response TEXT NOT NULL, PRIMARY KEY(run, scope, event_id)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    role TEXT NOT NULL, source TEXT NOT NULL, event_id TEXT NOT NULL,
    real TEXT NOT NULL, minute INTEGER NOT NULL, kind TEXT NOT NULL, details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
    run TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE, role TEXT NOT NULL, field TEXT NOT NULL,
    value TEXT NOT NULL, supersedes INTEGER REFERENCES observations(id)
);
CREATE TABLE IF NOT EXISTS effective (
    run TEXT REFERENCES runs(id) ON DELETE CASCADE, role TEXT, field TEXT,
    observation INTEGER NOT NULL REFERENCES observations(id), PRIMARY KEY(run, role, field)
);
CREATE TABLE IF NOT EXISTS offers (
    id TEXT PRIMARY KEY, run TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    session TEXT NOT NULL REFERENCES sessions(id), number INTEGER NOT NULL,
    issued TEXT NOT NULL, expires TEXT NOT NULL, snapshot TEXT NOT NULL,
    immediate INTEGER NOT NULL, reason TEXT, UNIQUE(run, number)
);
CREATE TABLE IF NOT EXISTS consents (
    id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
    offer TEXT REFERENCES offers(id), choice TEXT, outcome TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resolutions (
    run TEXT NOT NULL, order_id TEXT NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(run, order_id),
    FOREIGN KEY (run, order_id) REFERENCES orders(run, order_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS refunds (
    run TEXT NOT NULL, order_id TEXT NOT NULL, paise INTEGER NOT NULL CHECK(paise > 0),
    PRIMARY KEY(run, order_id), FOREIGN KEY (run, order_id) REFERENCES resolutions(run, order_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS reviews (
    run TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE, id TEXT NOT NULL, reason TEXT NOT NULL,
    summary TEXT NOT NULL, created TEXT NOT NULL
);
"""


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load(value):
    return json.loads(value)


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def transaction(self, *, write=False):
        conn = sqlite3.connect(self.path, timeout=4, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 4000")
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
