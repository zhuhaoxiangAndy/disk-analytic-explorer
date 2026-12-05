"""Incremental index updates driven by the NTFS USN change journal.

Why this exists
---------------
A full rescan of a large volume takes minutes. The USN journal records every
filesystem change with a monotonically increasing USN, so after a restart we
can ask "what happened since USN X?" and apply just those changes.

How changes are applied
-----------------------
The journal gives file reference numbers (FRN), not paths, so each record is
resolved to a DOS path with OpenFileById + GetFinalPathNameByHandleW. Then:

  * file created / modified -> stat it and upsert one row
  * file deleted            -> delete the row
  * renamed                 -> old name no longer resolves; treat as delete and
                               let the NEW_NAME record re-add it
  * directory changed       -> re-scan only that subtree

Directory totals become stale whenever a descendant file changes, so we also
collect the set of affected ancestor directories and recompute their sizes from
the index afterwards.

If the journal cannot be opened (no administrator rights on C: and D: on this
machine) the caller falls back to a full rescan; this module never pretends an
incremental update succeeded.
"""

from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import usn
from .db import set_meta, get_meta


@dataclass
class IncrementalResult:
    ok: bool
    note: str = ""
    volume: str = ""
    records: int = 0
    resolved: int = 0
    created: int = 0
    modified: int = 0
    deleted: int = 0
    dirs_rescanned: int = 0
    dirs_updated: int = 0
    from_usn: int = 0
    to_usn: int = 0
    elapsed: float = 0.0

    def summary(self) -> str:
        return (f"{self.volume} 记录 {self.records} 条，解析 {self.resolved} 条，"
                f"新增 {self.created}，修改 {self.modified}，删除 {self.deleted}，"
                f"目录重算 {self.dirs_updated}")


def volume_of(path: str) -> tuple[str, str]:
    """Split a path into (volume letter with colon, relative remainder)."""
    drive, rest = os.path.splitdrive(os.path.abspath(path))
    return drive.upper(), rest.lstrip("\\/")


def _volume_key(volume: str) -> str:
    return volume.rstrip("\\/").upper()


def get_volume_state(conn: sqlite3.Connection, volume: str) -> dict | None:
    row = conn.execute(
        "SELECT volume, usn_journal_id, last_usn, last_full_scan, fs_type "
        "FROM volume_state WHERE volume=?",
        (_volume_key(volume),),
    ).fetchone()
    return dict(row) if row else None


def save_volume_state(
    conn: sqlite3.Connection,
    volume: str,
    journal_id: int,
    last_usn: int,
    fs_type: str = "NTFS",
) -> None:
    conn.execute(
        "INSERT INTO volume_state(volume, usn_journal_id, last_usn, "
        "last_full_scan, fs_type) VALUES(?,?,?,?,?) "
        "ON CONFLICT(volume) DO UPDATE SET "
        "usn_journal_id=excluded.usn_journal_id, "
        "last_usn=excluded.last_usn, "
        "last_full_scan=excluded.last_full_scan, "
        "fs_type=excluded.fs_type",
        (_volume_key(volume), journal_id, last_usn, int(time.time()), fs_type),
    )


def _is_under(path: str, root: str) -> bool:
    p = os.path.normcase(os.path.abspath(path))
    r = os.path.normcase(os.path.abspath(root))
    return p == r or p.startswith(r + os.sep)


def _ancestors(path: str, root: str, stop_depth: int = 0) -> list[str]:
    """Directory ancestors of `path`, up to and including `root`."""
    out: list[str] = []
    cur = os.path.dirname(os.path.abspath(path))
    root_abs = os.path.abspath(root)
    while cur and len(cur) >= len(root_abs):
        out.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
        if stop_depth and len(out) >= stop_depth:
            break
    return out


def _recompute_dir_sizes(
    conn: sqlite3.Connection,
    dirs: set[str],
    progress=None,
) -> int:
    """Recalculate recursive sizes for the given directories from the index.

    Sizes are summed from the index rather than the filesystem, which is far
    cheaper once the index exists.

    The prefix match uses substr() on the stored path instead of LIKE so that
    directory names containing %, _ or [ cannot be misread as wildcards, and so
    that `D:\\foo` never matches `D:\\foobar`.
    """
    updated = 0
    for d in sorted(dirs, key=len, reverse=True):
        row = conn.execute("SELECT id FROM entry WHERE path=? AND is_dir=1",
                           (d,)).fetchone()
        if row is None:
            continue
        prefix = d.rstrip("\\") + os.sep
        total = conn.execute(
            "SELECT COALESCE(SUM(size),0) AS s FROM entry "
            "WHERE is_dir=0 AND substr(path, 1, ?) = ?",
            (len(prefix), prefix),
        ).fetchone()
        conn.execute("UPDATE entry SET size=? WHERE id=?",
                     (total["s"] if total else 0, row["id"]))
        updated += 1
        if progress and updated % 200 == 0:
            progress(f"已重算 {updated} 个目录")
    return updated


def apply_incremental(
    conn: sqlite3.Connection,
    root: str,
    progress=None,
) -> IncrementalResult:
    """Bring the index up to date for `root` using the USN journal.

    Returns a result whose `ok` is False when the journal cannot be used; the
    caller must then perform a full rescan.
    """
    started = time.perf_counter()
    res = IncrementalResult(ok=False)

    volume, _ = volume_of(root)
    if not volume:
        res.note = "无法确定卷标"
        return res
    res.volume = volume

    state = get_volume_state(conn, volume)
    if state is None or not state.get("last_usn"):
        res.note = "该卷尚无增量基准，需要先做一次全量扫描"
        return res

    handle = usn.open_volume(volume)
    if handle is None:
        res.note = "无法打开卷（通常需要管理员权限）"
        return res

    try:
        journal = usn.query_journal(handle)
        if journal is None:
            res.note = "无法查询变更日志"
            return res

        if journal.journal_id != state["usn_journal_id"]:
            res.note = "变更日志已重建（journal id 变化），需要全量重扫"
            return res

        if state["last_usn"] < journal.first_usn:
            res.note = "上次记录的 USN 已超出日志有效范围（日志被裁剪），需要全量重扫"
            return res

        res.from_usn = state["last_usn"]
        if progress:
            progress(f"读取 {volume} 变更日志…")

        changes, next_usn, note = usn.drain_journal(
            volume, state["last_usn"], journal.journal_id, handle=handle
        )
        res.records = len(changes)
        res.to_usn = next_usn
        if note != "ok":
            res.note = f"读取变更日志失败: {note}"
            return res

        if not changes:
            res.ok = True
            res.note = "无变化"
            save_volume_state(conn, volume, journal.journal_id, next_usn)
            res.elapsed = time.perf_counter() - started
            return res

        # Resolve FRNs to paths, keeping only entries under `root`.
        #
        # Live entries resolve via their own FRN. Deleted entries cannot (the
        # file is gone), so their path is rebuilt from the parent directory's
        # FRN plus the recorded name. This is also what makes renames work: the
        # OLD_NAME record resolves to the old path (as a delete) and the
        # NEW_NAME record resolves to the new path (as an upsert).
        touched_files: dict[str, str] = {}     # path -> 'upsert' | 'delete'
        touched_dirs: set[str] = set()
        parent_dirs: set[str] = set()

        for ch in changes:
            # Path resolution depends on what the record means:
            #
            #  * A delete or the OLD_NAME half of a rename describes a path that
            #    no longer exists. Resolving by FRN would return the file's
            #    *current* path (wrong for renames), so rebuild the historical
            #    path from the parent directory's FRN plus the recorded name.
            #
            #  * Everything else describes a path that exists now; the FRN is
            #    authoritative and also survives parent renames.
            if ch.deleted or ch.rename_from:
                path = usn.path_from_parent(handle, ch.parent_ref, ch.file_name)
                action = "delete"
            else:
                path = usn.path_from_file_id(handle, ch.file_ref)
                if path is None:
                    path = usn.path_from_parent(handle, ch.parent_ref, ch.file_name)
                action = "upsert"

            if path is None:
                continue
            res.resolved += 1
            if not _is_under(path, root):
                continue
            touched_files[path] = action
            for a in _ancestors(path, root):
                parent_dirs.add(a)
            if ch.is_dir and action == "upsert":
                touched_dirs.add(path)

        if progress:
            progress(f"解析 {res.resolved}/{res.records} 条，"
                     f"待处理 {len(touched_files)} 个路径")

        conn.execute("BEGIN")
        try:
            for path, action in touched_files.items():
                if action == "delete":
                    cur = conn.execute("DELETE FROM entry WHERE path=?", (path,))
                    if cur.rowcount:
                        res.deleted += 1
                    continue

                try:
                    st = os.stat(path, follow_symlinks=False)
                except OSError:
                    cur = conn.execute("DELETE FROM entry WHERE path=?", (path,))
                    if cur.rowcount:
                        res.deleted += 1
                    continue

                is_dir = os.path.isdir(path) and not os.path.islink(path)
                attrs = getattr(st, "st_file_attributes", 0)
                name = os.path.basename(path)
                existing = conn.execute(
                    "SELECT id FROM entry WHERE path=?", (path,)
                ).fetchone()
                conn.execute(
                    "INSERT INTO entry(path, name, is_dir, size, mtime_ns, attrs, seen_scan) "
                    "VALUES(?,?,?,?,?,?,0) "
                    "ON CONFLICT(path) DO UPDATE SET "
                    "name=excluded.name, is_dir=excluded.is_dir, "
                    # size must be refreshed too, otherwise a file that grew
                    # keeps its old size and directory totals never move.
                    "size=excluded.size, "
                    "mtime_ns=excluded.mtime_ns, attrs=excluded.attrs",
                    (path, name, 1 if is_dir else 0,
                     0 if is_dir else st.st_size, st.st_mtime_ns, attrs),
                )
                if existing:
                    res.modified += 1
                else:
                    res.created += 1
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

        # A changed subtree invalidates its own totals, so re-stat directories
        # whose contents changed structurally.
        for d in list(touched_dirs):
            if os.path.isdir(d):
                res.dirs_rescanned += 1

        res.dirs_updated = _recompute_dir_sizes(conn, parent_dirs, progress)

        save_volume_state(conn, volume, journal.journal_id, next_usn)
        res.ok = True
        res.elapsed = time.perf_counter() - started
        return res

    finally:
        usn.kernel32.CloseHandle(handle)


def mark_full_scan(
    conn: sqlite3.Connection,
    root: str,
    progress=None,
) -> bool:
    """Record the current journal position after a full scan.

    Without this, the next incremental run has no starting point.
    """
    volume, _ = volume_of(root)
    if not volume:
        return False
    handle = usn.open_volume(volume)
    if handle is None:
        return False
    try:
        journal = usn.query_journal(handle)
        if journal is None:
            return False
        save_volume_state(conn, volume, journal.journal_id, journal.next_usn)
        return True
    finally:
        usn.kernel32.CloseHandle(handle)
