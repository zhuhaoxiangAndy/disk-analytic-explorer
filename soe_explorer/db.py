"""SQLite access layer.

Threading model
---------------
A SQLite connection may only be used from the thread that created it. This
application queries the index from the UI thread and writes to it from worker
threads, so a single shared connection is not safe: doing so raises
    sqlite3.ProgrammingError: SQLite objects created in a thread can only be
    used in that same thread
and, worse, that error is easy to swallow in a broad `except`, leaving the UI
with silently empty data.

`Database` therefore hands out one connection per thread and keeps them in
thread-local storage. WAL mode lets those connections read concurrently while a
single writer commits; `busy_timeout` makes writers wait instead of failing.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA_SQL = """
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
    size        INTEGER NOT NULL DEFAULT 0,   -- file size, or dir total
    mtime_ns    INTEGER NOT NULL DEFAULT 0,
    attrs       INTEGER NOT NULL DEFAULT 0,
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

CREATE TABLE IF NOT EXISTS snapshot (
    id           INTEGER PRIMARY KEY,
    started_at   INTEGER NOT NULL,
    finished_at  INTEGER,
    trigger      TEXT NOT NULL,
    root         TEXT NOT NULL,
    file_count   INTEGER NOT NULL DEFAULT 0,
    dir_count    INTEGER NOT NULL DEFAULT 0,
    total_bytes  INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'running'
);

CREATE TABLE IF NOT EXISTS snapshot_dir (
    snapshot_id  INTEGER NOT NULL REFERENCES snapshot(id) ON DELETE CASCADE,
    entry_id     INTEGER NOT NULL REFERENCES entry(id) ON DELETE CASCADE,
    size         INTEGER NOT NULL,
    file_count   INTEGER NOT NULL,
    PRIMARY KEY (snapshot_id, entry_id)
);

CREATE INDEX IF NOT EXISTS idx_snapdir_entry ON snapshot_dir(entry_id);

CREATE TABLE IF NOT EXISTS dup_group (
    id          INTEGER PRIMARY KEY,
    size        INTEGER NOT NULL,
    hash        TEXT NOT NULL,
    member_count INTEGER NOT NULL,
    wasted_bytes INTEGER NOT NULL,
    computed_at INTEGER NOT NULL,
    UNIQUE(size, hash)
);

CREATE TABLE IF NOT EXISTS dup_member (
    group_id   INTEGER NOT NULL REFERENCES dup_group(id) ON DELETE CASCADE,
    entry_id   INTEGER NOT NULL REFERENCES entry(id) ON DELETE CASCADE,
    PRIMARY KEY (group_id, entry_id)
);

CREATE TABLE IF NOT EXISTS volume_state (
    volume         TEXT PRIMARY KEY,
    usn_journal_id INTEGER,
    last_usn       INTEGER,
    last_full_scan INTEGER,
    fs_type        TEXT
);
"""


def connect(db_path: str | os.PathLike) -> sqlite3.Connection:
    """Open and configure one connection. Callers must stay on one thread.

    `PRAGMA journal_mode=WAL` needs an exclusive lock while it switches the
    database into WAL. Running it on every new connection means two windows
    opening at once fight over that lock and one fails with "database is
    locked". It only needs to happen once per database file, so it is skipped
    when the file is already in WAL mode.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    # busy_timeout first, so even the WAL switch below will wait instead of
    # failing immediately if another process is mid-switch.
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        current = conn.execute("PRAGMA journal_mode").fetchone()
        mode = (current[0] if current else "").lower()
        if mode != "wal":
            conn.execute("PRAGMA journal_mode=WAL").fetchone()
    except sqlite3.OperationalError:
        # Another connection is switching it right now; WAL will be in effect
        # for us once it finishes, so this is not fatal.
        pass
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-64000")
    return conn


class Database:
    """Per-thread SQLite connections to one database file."""

    def __init__(self, db_path: str | os.PathLike):
        self.path = Path(db_path)
        self._local = threading.local()
        self._all: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    def conn(self) -> sqlite3.Connection:
        """Return this thread's connection, creating it on first use."""
        existing = getattr(self._local, "conn", None)
        if existing is not None:
            return existing
        c = connect(self.path)
        init_schema(c)
        self._local.conn = c
        with self._lock:
            self._all.append(c)
        return c

    def close(self) -> None:
        """Close every connection this database handed out."""
        with self._lock:
            conns, self._all = self._all, []
        for c in conns:
            try:
                c.close()
            except Exception:
                pass
        self._local = threading.local()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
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
