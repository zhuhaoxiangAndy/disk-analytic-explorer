"""SQLite schema for SOE Explorer: file index, snapshots, dup groups."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA temp_store=MEMORY;
PRAGMA cache_size=-64000;      -- 64 MB page cache
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- One row per filesystem entry ever seen.
CREATE TABLE IF NOT EXISTS entry (
    id          INTEGER PRIMARY KEY,
    path        TEXT NOT NULL UNIQUE,
    parent_id   INTEGER REFERENCES entry(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    is_dir      INTEGER NOT NULL,
    size        INTEGER NOT NULL DEFAULT 0,   -- file size, or dir total (filled by analyze)
    mtime_ns    INTEGER NOT NULL DEFAULT 0,
    attrs       INTEGER NOT NULL DEFAULT 0,
    -- content hash for duplicate detection; NULL until computed
    hash        TEXT,
    hash_algo   TEXT,
    hash_size   INTEGER,
    volume      TEXT,
    seen_scan   INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_entry_parent ON entry(parent_id);
CREATE INDEX IF NOT EXISTS idx_entry_size   ON entry(size DESC);
CREATE INDEX IF NOT EXISTS idx_entry_hash   ON entry(hash) WHERE hash IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_entry_name   ON entry(name);
CREATE INDEX IF NOT EXISTS idx_entry_scan   ON entry(seen_scan);

-- Snapshot = one full analysis pass at a point in time.
CREATE TABLE IF NOT EXISTS snapshot (
    id           INTEGER PRIMARY KEY,
    started_at   INTEGER NOT NULL,   -- unix epoch seconds
    finished_at  INTEGER,
    trigger      TEXT NOT NULL,      -- 'startup' | 'manual' | 'scheduled'
    root         TEXT NOT NULL,
    file_count   INTEGER NOT NULL DEFAULT 0,
    dir_count    INTEGER NOT NULL DEFAULT 0,
    total_bytes  INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'running'  -- running|done|aborted
);

-- Per-directory sizes captured in each snapshot (for growth tracking).
CREATE TABLE IF NOT EXISTS snapshot_dir (
    snapshot_id  INTEGER NOT NULL REFERENCES snapshot(id) ON DELETE CASCADE,
    entry_id     INTEGER NOT NULL REFERENCES entry(id) ON DELETE CASCADE,
    size         INTEGER NOT NULL,
    file_count   INTEGER NOT NULL,
    PRIMARY KEY (snapshot_id, entry_id)
);

CREATE INDEX IF NOT EXISTS idx_snapdir_entry ON snapshot_dir(entry_id);

-- Duplicate groups: same (size, hash) with >1 member.
CREATE TABLE IF NOT EXISTS dup_group (
    id          INTEGER PRIMARY KEY,
    size        INTEGER NOT NULL,
    hash        TEXT NOT NULL,
    member_count INTEGER NOT NULL,
    wasted_bytes INTEGER NOT NULL,      -- size * (member_count - 1)
    computed_at INTEGER NOT NULL,
    UNIQUE(size, hash)
);

CREATE TABLE IF NOT EXISTS dup_member (
    group_id   INTEGER NOT NULL REFERENCES dup_group(id) ON DELETE CASCADE,
    entry_id   INTEGER NOT NULL REFERENCES entry(id) ON DELETE CASCADE,
    PRIMARY KEY (group_id, entry_id)
);

-- Per-volume scan bookkeeping, for USN incremental updates.
CREATE TABLE IF NOT EXISTS volume_state (
    volume        TEXT PRIMARY KEY,     -- e.g. 'D:'
    usn_journal_id INTEGER,
    last_usn       INTEGER,
    last_full_scan INTEGER,
    fs_type        TEXT
);
"""


def connect(db_path: str | os.PathLike) -> sqlite3.Connection:
    """Open (and initialize) the database."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL").fetchone()
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-64000")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    cur = conn.execute("SELECT value FROM meta WHERE key='schema_version'")
    row = cur.fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
