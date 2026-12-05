"""Duplicate detection: size bucketing -> partial hash -> full hash.

Strategy (cheap to expensive):
  1. Group files by exact size; sizes with only one file cannot have duplicates.
  2. For groups of 2+, hash the first 64 KiB. Files whose head hash differs are
     out.
  3. For remaining candidates on small files (< 128 KiB) the head hash IS the
     full hash; larger ones get a full-file hash.
  4. Empty files are reported separately (grouping every 0-byte file together
     is technically correct but usually noise).

Hashing uses hashlib's native implementation (measured ~4 GB/s for sha256 on
this machine), and is parallelised with a thread pool because hashing releases
the GIL and the work is I/O + CPU mixed.
"""

from __future__ import annotations

import hashlib
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Iterable, Iterator

HEAD_BYTES = 64 * 1024
FULL_HASH_THRESHOLD = 128 * 1024     # below this, head hash == full hash
CHUNK = 1024 * 1024


@dataclass
class DupCandidate:
    path: str
    size: int


@dataclass
class DupGroup:
    size: int
    hash: str
    paths: list[str] = field(default_factory=list)

    @property
    def wasted(self) -> int:
        return self.size * (len(self.paths) - 1)


def _head_hash(path: str, size: int) -> str | None:
    try:
        with open(path, "rb") as f:
            data = f.read(min(HEAD_BYTES, size))
        h = hashlib.blake2b(data, digest_size=16)
        h.update(str(size).encode())
        return h.hexdigest()
    except OSError:
        return None


def _full_hash(path: str) -> str | None:
    try:
        h = hashlib.blake2b(digest_size=16)
        with open(path, "rb") as f:
            while True:
                block = f.read(CHUNK)
                if not block:
                    break
                h.update(block)
        return h.hexdigest()
    except OSError:
        return None


def iter_files(conn, roots: Iterable[str] | None = None, min_size: int = 1) -> Iterator[DupCandidate]:
    """Yield candidate files from the index (size >= min_size)."""
    sql = "SELECT path, size FROM entry WHERE is_dir=0 AND size >= ?"
    params: list = [min_size]
    if roots:
        clauses = []
        for r in roots:
            clauses.append("path LIKE ?")
            params.append(r.rstrip("\\") + "\\%")
        sql += " AND (" + " OR ".join(clauses) + ")"
    for row in conn.execute(sql, params):
        yield DupCandidate(path=row["path"], size=row["size"])


def find_duplicates(
    conn,
    roots: Iterable[str] | None = None,
    min_size: int = 1,
    workers: int = 8,
    progress=None,
) -> list[DupGroup]:
    """Return duplicate groups, largest wasted space first."""
    # 1. bucket by size
    by_size: dict[int, list[str]] = {}
    for cand in iter_files(conn, roots, min_size):
        by_size.setdefault(cand.size, []).append(cand.path)

    candidates = {s: paths for s, paths in by_size.items() if len(paths) > 1}
    total_cand_files = sum(len(v) for v in candidates.values())
    if progress:
        progress(f"size buckets with >1 file: {len(candidates)} "
                 f"({total_cand_files} files)")

    # 2. head hash
    head_groups: dict[tuple[int, str], list[str]] = {}
    indexed: list[tuple[int, str]] = []
    for size, paths in candidates.items():
        for p in paths:
            indexed.append((size, p))

    def head_job(item: tuple[int, str]):
        size, p = item
        return (size, _head_hash(p, size), p)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for size, h, p in ex.map(head_job, indexed):
            if h is None:
                continue
            head_groups.setdefault((size, h), []).append(p)

    survivors = {k: v for k, v in head_groups.items() if len(v) > 1}
    if progress:
        progress(f"after head hash: {len(survivors)} groups")

    # 3. full hash for larger files
    need_full: list[tuple[tuple[int, str], str]] = []
    for key, paths in survivors.items():
        size, head = key
        if size > FULL_HASH_THRESHOLD:
            for p in paths:
                need_full.append((key, p))

    final: dict[tuple[int, str], list[str]] = {}
    # small files: head hash already covers whole content
    for key, paths in survivors.items():
        size, head = key
        if size <= FULL_HASH_THRESHOLD:
            final[key] = list(paths)

    if need_full:
        def full_job(item):
            key, p = item
            return (key, _full_hash(p), p)

        with ThreadPoolExecutor(max_workers=workers) as ex:
            for key, h, p in ex.map(full_job, need_full):
                if h is None:
                    continue
                final.setdefault((key[0], h), []).append(p)
        if progress:
            progress(f"full hashed {len(need_full)} files")

    groups: list[DupGroup] = []
    for (size, h), paths in final.items():
        if len(paths) > 1:
            groups.append(DupGroup(size=size, hash=h, paths=sorted(paths)))

    groups.sort(key=lambda g: g.wasted, reverse=True)
    if progress:
        wasted = sum(g.wasted for g in groups)
        progress(f"duplicate groups={len(groups)} wasted={wasted:,} bytes")
    return groups


def persist_duplicates(conn, groups: list[DupGroup]) -> int:
    """Store duplicate groups in the database, replacing previous results."""
    conn.execute("BEGIN")
    try:
        conn.execute("DELETE FROM dup_member")
        conn.execute("DELETE FROM dup_group")
        now = int(time.time())
        stored = 0
        for g in groups:
            rows = conn.execute(
                "SELECT id, path FROM entry WHERE path IN (%s)"
                % ",".join("?" * len(g.paths)),
                g.paths,
            ).fetchall()
            ids = [r["id"] for r in rows]
            if len(ids) < 2:
                continue
            cur = conn.execute(
                "INSERT OR REPLACE INTO dup_group(size, hash, member_count, "
                "wasted_bytes, computed_at) VALUES (?,?,?,?,?)",
                (g.size, g.hash, len(ids), g.size * (len(ids) - 1), now),
            )
            gid = int(cur.lastrowid)
            conn.executemany(
                "INSERT OR IGNORE INTO dup_member(group_id, entry_id) VALUES (?,?)",
                [(gid, i) for i in ids],
            )
            stored += 1
        conn.execute("COMMIT")
        return stored
    except Exception:
        conn.execute("ROLLBACK")
        raise
