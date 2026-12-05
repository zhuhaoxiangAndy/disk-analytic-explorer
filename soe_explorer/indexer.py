"""Index layer: persist scan results into SQLite, create snapshots, query sizes.

Everything here is plain sqlite3 (native C module, not blocked by policy).
Bulk writes go through executemany inside a single transaction for speed.
"""

from __future__ import annotations

import os
import time
from typing import Iterable, Iterator

from .db import connect, init_schema, get_meta, set_meta
from .scanner import ScanResult, rollup_dir_sizes


def _split_parent(path: str) -> tuple[str, str]:
    parent = os.path.dirname(path)
    if not parent or parent == path:
        parent = ""
    return parent, os.path.basename(path)


def upsert_entries(
    conn,
    res: ScanResult,
    scan_id: int,
    batch: int = 20000,
) -> int:
    """Insert/update all entries from one scan. Returns number of rows touched.

    Uses ON CONFLICT on path so repeated scans update in place and keep ids
    stable (important: snapshot_dir rows reference entry ids).
    """
    totals = rollup_dir_sizes(res)

    rows: list[tuple] = []
    for path, (size, mtime_ns, attrs) in res.files_map.items():
        parent, name = _split_parent(path)
        rows.append((path, name, 0, size, mtime_ns, attrs, scan_id))

    for path, rec in res.dirs_map.items():
        parent, name = _split_parent(path)
        rows.append((path, name, 1, totals.get(path, 0), rec.mtime_ns, rec.attrs, scan_id))

    sql = """
    INSERT INTO entry(path, name, is_dir, size, mtime_ns, attrs, seen_scan)
    VALUES (?,?,?,?,?,?,?)
    ON CONFLICT(path) DO UPDATE SET
        name=excluded.name,
        is_dir=excluded.is_dir,
        size=excluded.size,
        mtime_ns=excluded.mtime_ns,
        attrs=excluded.attrs,
        seen_scan=excluded.seen_scan
    """
    touched = 0
    conn.execute("BEGIN")
    try:
        for i in range(0, len(rows), batch):
            conn.executemany(sql, rows[i:i + batch])
            touched += len(rows[i:i + batch])
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    _link_parents(conn)
    return touched


def _link_parents(conn) -> None:
    """Fill parent_id by matching dirname(path) against known directories.

    Done in SQL over the whole table; cheap relative to scanning.
    """
    conn.execute("BEGIN")
    try:
        conn.execute(
            """
            UPDATE entry
               SET parent_id = (
                     SELECT p.id FROM entry p
                      WHERE p.is_dir = 1
                        AND p.path = substr(entry.path, 1, length(entry.path) - length(entry.name) - 1)
                   )
             WHERE parent_id IS NULL
            """
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def start_snapshot(conn, root: str, trigger: str = "manual") -> int:
    cur = conn.execute(
        "INSERT INTO snapshot(started_at, trigger, root, status) VALUES(?,?,?, 'running')",
        (int(time.time()), trigger, root),
    )
    return int(cur.lastrowid)


def finish_snapshot(conn, snapshot_id: int, res: ScanResult) -> None:
    """Record aggregate counts and per-directory sizes for this snapshot."""
    totals = rollup_dir_sizes(res)
    conn.execute("BEGIN")
    try:
        conn.execute(
            "UPDATE snapshot SET finished_at=?, file_count=?, dir_count=?, "
            "total_bytes=?, status='done' WHERE id=?",
            (int(time.time()), res.files, res.dirs, res.total_bytes, snapshot_id),
        )
        rows = []
        for path, size in totals.items():
            row = conn.execute("SELECT id FROM entry WHERE path=?", (path,)).fetchone()
            if row is None:
                continue
            file_count = res.dirs_map[path].file_count if path in res.dirs_map else 0
            rows.append((snapshot_id, row["id"], size, file_count))
        conn.executemany(
            "INSERT OR REPLACE INTO snapshot_dir(snapshot_id, entry_id, size, file_count) "
            "VALUES (?,?,?,?)",
            rows,
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def dir_children(conn, path: str, order: str = "size") -> list[dict]:
    """List immediate children of a directory, sorted."""
    row = conn.execute("SELECT id FROM entry WHERE path=?", (path,)).fetchone()
    if row is None:
        return []
    order_sql = {
        "size": "is_dir DESC, size DESC, name COLLATE NOCASE",
        "name": "name COLLATE NOCASE",
        "mtime": "mtime_ns DESC",
    }.get(order, "size DESC")
    cur = conn.execute(
        f"SELECT id, path, name, is_dir, size, mtime_ns, attrs, hash FROM entry "
        f"WHERE parent_id=? ORDER BY {order_sql}",
        (row["id"],),
    )
    return [dict(r) for r in cur]


def biggest_dirs(conn, limit: int = 50, min_size: int = 0) -> list[dict]:
    cur = conn.execute(
        "SELECT id, path, name, size, mtime_ns FROM entry "
        "WHERE is_dir=1 AND size >= ? AND parent_id IS NOT NULL "
        "ORDER BY size DESC LIMIT ?",
        (min_size, limit),
    )
    return [dict(r) for r in cur]


def biggest_files(conn, limit: int = 50, min_size: int = 0) -> list[dict]:
    cur = conn.execute(
        "SELECT id, path, name, size, mtime_ns FROM entry "
        "WHERE is_dir=0 AND size >= ? ORDER BY size DESC LIMIT ?",
        (min_size, limit),
    )
    return [dict(r) for r in cur]


def growth_between(conn, snap_a: int, snap_b: int, limit: int = 50) -> list[dict]:
    """Directories whose size changed most between two snapshots."""
    cur = conn.execute(
        """
        SELECT e.path, e.name,
               a.size AS size_a, b.size AS size_b,
               (b.size - a.size) AS delta
          FROM snapshot_dir a
          JOIN snapshot_dir b ON a.entry_id = b.entry_id
          JOIN entry e ON e.id = a.entry_id
         WHERE a.snapshot_id = ? AND b.snapshot_id = ?
         ORDER BY ABS(b.size - a.size) DESC
         LIMIT ?
        """,
        (snap_a, snap_b, limit),
    )
    return [dict(r) for r in cur]


def list_snapshots(conn, limit: int = 50) -> list[dict]:
    cur = conn.execute(
        "SELECT id, started_at, finished_at, trigger, root, file_count, dir_count, "
        "total_bytes, status FROM snapshot ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in cur]


def sizes_for_paths(conn, paths: list[str]) -> dict[str, tuple[int, int]]:
    """Look up indexed (recursive size, file_count) for a batch of paths.

    Returns {path: (size, file_count)} for paths present in the index. Missing
    paths are simply absent, which lets callers fall back to filesystem data.
    """
    if not paths:
        return {}
    out: dict[str, tuple[int, int]] = {}
    # SQLite has a variable limit (999 by default); chunk to stay well inside.
    CHUNK = 400
    for i in range(0, len(paths), CHUNK):
        batch = paths[i:i + CHUNK]
        placeholders = ",".join("?" * len(batch))
        cur = conn.execute(
            f"SELECT path, size FROM entry WHERE path IN ({placeholders})",
            batch,
        )
        for row in cur:
            out[row["path"]] = (row["size"], 0)
    return out


def index_coverage(conn) -> dict:
    """Summarise how much is indexed, so the UI can warn about stale data."""
    row = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(size),0) AS total "
        "FROM entry WHERE is_dir = 0"
    ).fetchone()
    snap = conn.execute(
        "SELECT id, started_at, root FROM snapshot "
        "WHERE status='done' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return {
        "files": row["n"] if row else 0,
        "total_bytes": row["total"] if row else 0,
        "last_snapshot_id": snap["id"] if snap else None,
        "last_snapshot_at": snap["started_at"] if snap else None,
        "last_root": snap["root"] if snap else None,
    }


def search_entries(
    conn,
    query: str,
    root: str | None = None,
    limit: int = 500,
    include_dirs: bool = True,
) -> list[dict]:
    """Find entries whose name matches `query`.

    Matching is case-insensitive substring on the file name, which is what
    Explorer's search box does for a plain word. `substr`-style matching (rather
    than LIKE) keeps `%` and `_` in the query literal instead of treating them
    as wildcards.

    `root` limits results to a subtree; without it the whole index is searched.
    """
    q = (query or "").strip()
    if not q:
        return []

    sql = ("SELECT id, path, name, is_dir, size, mtime_ns FROM entry "
           "WHERE instr(lower(name), lower(?)) > 0")
    params: list = [q]

    if not include_dirs:
        sql += " AND is_dir = 0"

    if root:
        prefix = os.path.normpath(root).rstrip("\\") + os.sep
        sql += " AND substr(path, 1, ?) = ?"
        params.extend([len(prefix), prefix])

    sql += " ORDER BY is_dir DESC, size DESC, name COLLATE NOCASE LIMIT ?"
    params.append(limit)

    return [dict(r) for r in conn.execute(sql, params)]
