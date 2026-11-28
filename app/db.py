"""SQLite database schema and connection helpers."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    artisan TEXT NOT NULL,
    craft TEXT NOT NULL,
    story TEXT NOT NULL,
    photo_path TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    tag_id TEXT PRIMARY KEY,
    product_id INTEGER NOT NULL,
    uid TEXT NOT NULL UNIQUE,
    sim_counter INTEGER NOT NULL DEFAULT 0,
    last_verified_counter INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag_id TEXT,
    counter INTEGER,
    result TEXT NOT NULL,
    flag TEXT,
    ts TEXT NOT NULL,
    user_agent TEXT
);

CREATE INDEX IF NOT EXISTS idx_tags_product_id ON tags(product_id);
CREATE INDEX IF NOT EXISTS idx_scans_tag_id ON scans(tag_id);
CREATE INDEX IF NOT EXISTS idx_scans_ts ON scans(ts DESC);
"""


def get_connection(db_path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection configured for row dicts and safe concurrency."""
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(db_path: str | Path) -> None:
    """Create database tables if they do not exist."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


@contextmanager
def db_session(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    """Context manager yielding an initialized SQLite connection."""
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()
