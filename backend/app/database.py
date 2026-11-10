import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("OFFER_DB", Path(__file__).resolve().parent.parent / "data" / "offers.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS offers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    company        TEXT    NOT NULL,
    position       TEXT    NOT NULL DEFAULT '',
    source         TEXT    NOT NULL DEFAULT '其他',
    source_url     TEXT    NOT NULL DEFAULT '',
    status         TEXT    NOT NULL DEFAULT 'new',
    salary_min     INTEGER,
    salary_max     INTEGER,
    location       TEXT    NOT NULL DEFAULT '',
    work_style     TEXT    NOT NULL DEFAULT '',
    contact        TEXT    NOT NULL DEFAULT '',
    received_at    TEXT,
    deadline       TEXT,
    next_action    TEXT    NOT NULL DEFAULT '',
    next_action_at TEXT,
    rating         INTEGER NOT NULL DEFAULT 0,
    tags           TEXT    NOT NULL DEFAULT '',
    notes          TEXT    NOT NULL DEFAULT '',
    created_at     TEXT    NOT NULL,
    updated_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_id    INTEGER NOT NULL REFERENCES offers(id) ON DELETE CASCADE,
    type        TEXT    NOT NULL DEFAULT 'note',
    title       TEXT    NOT NULL,
    happened_at TEXT    NOT NULL,
    note        TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_offers_status ON offers(status);
CREATE INDEX IF NOT EXISTS idx_events_offer ON events(offer_id, happened_at);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)


def get_db():
    """FastAPI dependency: one connection per request."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
