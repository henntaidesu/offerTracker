import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

# 打包成 exe 后数据放在 exe 同级的 data 目录；别用 __file__，那是每次启动现解压的临时目录
DATA_DIR = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent) / "data"
DB_PATH = Path(os.environ.get("OFFER_DB", DATA_DIR / "offers.db"))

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

-- latest DeepSeek background check per company (report is JSON)
CREATE TABLE IF NOT EXISTS company_reports (
    company    TEXT    PRIMARY KEY,
    offer_id   INTEGER,
    score      INTEGER,
    report     TEXT    NOT NULL,
    model      TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);

-- job postings (募集要項) fetched from a site; data is the site's raw JSON
CREATE TABLE IF NOT EXISTS job_postings (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_id       INTEGER NOT NULL REFERENCES offers(id) ON DELETE CASCADE,
    source         TEXT    NOT NULL,
    external_id    TEXT    NOT NULL,
    title          TEXT    NOT NULL DEFAULT '',
    url            TEXT    NOT NULL DEFAULT '',
    salary_monthly INTEGER,
    summary        TEXT    NOT NULL DEFAULT '',
    data           TEXT    NOT NULL DEFAULT '{}',
    published_at   TEXT,
    fetched_at     TEXT    NOT NULL,
    UNIQUE (source, external_id)
);

-- message threads with companies; direction is 'in' (from company) or 'out' (from me)
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_id    INTEGER NOT NULL REFERENCES offers(id) ON DELETE CASCADE,
    source      TEXT    NOT NULL,
    external_id TEXT    NOT NULL,
    direction   TEXT    NOT NULL DEFAULT 'in',
    sender      TEXT    NOT NULL DEFAULT '',
    category    TEXT    NOT NULL DEFAULT '',
    body        TEXT    NOT NULL DEFAULT '',
    sent_at     TEXT,
    fetched_at  TEXT    NOT NULL,
    UNIQUE (source, external_id)
);

-- user preferences (key -> JSON value)
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_offers_status ON offers(status);
CREATE INDEX IF NOT EXISTS idx_events_offer ON events(offer_id, happened_at);
CREATE INDEX IF NOT EXISTS idx_postings_offer ON job_postings(offer_id);
CREATE INDEX IF NOT EXISTS idx_messages_offer ON messages(offer_id, sent_at);
"""


# columns added after the first release: (name, definition)
MIGRATIONS = [
    ("external_source", "TEXT"),
    ("external_id", "TEXT"),
    ("external_status", "TEXT NOT NULL DEFAULT ''"),
    ("postings_checked_at", "TEXT"),  # when the site's 募集要項 list was last read; set -> skipped on sync
    ("messages_synced_at", "TEXT"),   # when the message thread was last read
    ("favorite", "INTEGER NOT NULL DEFAULT 0"),  # 关注: companies I especially like
]


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def add_event(db: sqlite3.Connection, offer_id: int, type_: str, title: str, happened_at: str, note: str = "") -> None:
    db.execute(
        "INSERT INTO events (offer_id, type, title, happened_at, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (offer_id, type_, title, happened_at, note, now_iso()),
    )


DEFAULT_SETTINGS = {
    "degree": "master",  # bachelor / master / doctor — picks the matching 初任給 row when syncing salaries
    "deepseek_model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),  # model for company research; settings page picks it
}


def get_settings(db: sqlite3.Connection) -> dict:
    stored = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT key, value FROM settings")}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in stored.items() if k in DEFAULT_SETTINGS}}


def save_settings(db: sqlite3.Connection, values: dict) -> None:
    for key, value in values.items():
        db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        existing = {r["name"] for r in conn.execute("PRAGMA table_info(offers)")}
        for name, definition in MIGRATIONS:
            if name not in existing:
                conn.execute(f"ALTER TABLE offers ADD COLUMN {name} {definition}")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_offers_external ON offers(external_source, external_id) "
            "WHERE external_id IS NOT NULL"
        )


def get_db():
    """FastAPI dependency: one connection per request."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
