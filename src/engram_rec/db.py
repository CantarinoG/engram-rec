"""SQLite schema (with FTS5) and connection helpers."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

_SCHEMA_V1 = """
CREATE TABLE captures (
    id         INTEGER PRIMARY KEY,
    ts         REAL NOT NULL,          -- unix seconds
    source     TEXT NOT NULL,          -- 'screen', later 'audio', 'file', device ids
    device     TEXT NOT NULL DEFAULT 'local',
    app_id     TEXT,
    title      TEXT,
    url        TEXT,
    text       TEXT NOT NULL DEFAULT '',
    phash      TEXT,                   -- perceptual hash of the frame
    frame_path TEXT,                   -- NULL once the frame is expired
    content_hash TEXT,                 -- idempotent uploads: device + hash
    UNIQUE (device, content_hash)
);
CREATE INDEX captures_ts ON captures (ts);
CREATE INDEX captures_frame ON captures (frame_path) WHERE frame_path IS NOT NULL;

CREATE VIRTUAL TABLE captures_fts USING fts5(
    text, title, app_id,
    content='captures', content_rowid='id'
);
CREATE TRIGGER captures_ai AFTER INSERT ON captures BEGIN
    INSERT INTO captures_fts (rowid, text, title, app_id)
    VALUES (new.id, new.text, new.title, new.app_id);
END;
CREATE TRIGGER captures_ad AFTER DELETE ON captures BEGIN
    INSERT INTO captures_fts (captures_fts, rowid, text, title, app_id)
    VALUES ('delete', old.id, old.text, old.title, old.app_id);
END;
CREATE TRIGGER captures_au AFTER UPDATE OF text, title, app_id ON captures BEGIN
    INSERT INTO captures_fts (captures_fts, rowid, text, title, app_id)
    VALUES ('delete', old.id, old.text, old.title, old.app_id);
    INSERT INTO captures_fts (rowid, text, title, app_id)
    VALUES (new.id, new.text, new.title, new.app_id);
END;
"""

_MIGRATIONS = {1: _SCHEMA_V1}


def connect(path: Path | str, *, read_only: bool = False) -> sqlite3.Connection:
    """Open the database, creating and migrating it unless read_only."""
    if read_only:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    if not read_only:
        migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"database schema v{current} is newer than this build (v{SCHEMA_VERSION})"
        )
    for version in range(current + 1, SCHEMA_VERSION + 1):
        with conn:
            conn.executescript(f"BEGIN;{_MIGRATIONS[version]}PRAGMA user_version={version};COMMIT;")
