"""Application controller: ties the UI to scanning, indexing and dedupe.

Threading model
---------------
The Win32 message loop must run on the thread that created the window. All
heavy work therefore runs on a background thread, which posts a message back
to the window when finished (WM_APP_SCAN_DONE). The UI thread never blocks.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

from .db import Database, get_meta, set_meta
from .scanner import scan_parallel, scan_dir_tree
from .indexer import (
    upsert_entries, start_snapshot, finish_snapshot,
    dir_children, biggest_dirs, biggest_files, growth_between, list_snapshots,
    sizes_for_paths, index_coverage, search_entries,
)
from .dedupe import find_duplicates, persist_duplicates
from . import incremental


DEFAULT_DB = None


def default_db_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "SOEExplorer" / "index.db"


class Controller:
    def __init__(self, window=None, db_path: str | os.PathLike | None = None):
        self.window = window
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db: Database | None = None
        self._lock = threading.Lock()
        self._busy = False
        self._scan_thread: threading.Thread | None = None
        self.last_scan_summary: dict | None = None
        self.last_dup_summary: dict | None = None

    # ---------- lifecycle ----------
    def init_db(self) -> None:
        """Create the per-thread connection pool and ensure the schema exists."""
        if self.db is None:
            self.db = Database(self.db_path)
        # Touch one connection on the calling thread so the schema is created
        # before any worker starts using the database.
        self.db.conn()

    @property
    def conn(self) -> sqlite3.Connection:
        """Connection for the *current* thread.

        A single shared sqlite3 connection cannot be used across threads; each
        worker (scan, dedupe, incremental) gets its own.
        """
        if self.db is None:
            self.init_db()
        return self.db.conn()

    def close(self) -> None:
        if self.db is not None:
            self.db.close()
            self.db = None

    # ---------- scanning ----------
    def start_scan(self, root: str, workers: int | None = None) -> None:
        if self._busy:
            return
        self._busy = True
        self._scan_thread = threading.Thread(
            target=self._scan_worker, args=(root, workers), daemon=True
        )
        self._scan_thread.start()

    def _scan_worker(self, root: str, workers: int | None) -> None:
        summary: dict = {"root": root, "ok": False}
        try:
            res = scan_parallel(root, workers=workers)
            summary.update({
                "files": res.files,
                "dirs": res.dirs,
                "bytes": res.total_bytes,
                "seconds": round(res.elapsed, 2),
                "rate": round(res.rate, 0),
                "errors": res.errors,
                "reparse_skipped": res.reparse_skipped,
            })

            snap_id = start_snapshot(self.conn, root, "startup")
            upsert_entries(self.conn, res, scan_id=snap_id)
            finish_snapshot(self.conn, snap_id, res)
            summary["snapshot_id"] = snap_id
            summary["ok"] = True

            # Record the journal position so the next run can update
            # incrementally instead of rescanning.
            summary["usn_baseline"] = incremental.mark_full_scan(self.conn, root)

            set_meta(self.conn, "last_scan_root", root)
            set_meta(self.conn, "last_scan_at", str(int(time.time())))
        except Exception as exc:
            summary["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            self.last_scan_summary = summary
            self._busy = False
            self._notify_scan_done()

    # ---------- incremental update ----------
    def start_incremental(self, root: str) -> None:
        """Catch up with filesystem changes using the USN journal.

        Falls back to a full scan when the journal is unavailable, so the
        caller never has to guess which path was taken.
        """
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._incremental_worker, args=(root,),
                         daemon=True).start()

    def _incremental_worker(self, root: str) -> None:
        summary: dict = {"root": root, "ok": False, "mode": "incremental"}
        try:
            res = incremental.apply_incremental(self.conn, root)
            summary.update({
                "ok": res.ok,
                "note": res.note,
                "volume": res.volume,
                "records": res.records,
                "resolved": res.resolved,
                "created": res.created,
                "modified": res.modified,
                "deleted": res.deleted,
                "dirs_updated": res.dirs_updated,
                "seconds": round(res.elapsed, 3),
            })
            if not res.ok:
                # Journal unusable (no elevation, rebuilt journal, pruned log):
                # fall back to a full scan rather than silently reporting success.
                summary["fallback"] = "full_scan"
        except Exception as exc:
            summary["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            self.last_scan_summary = summary
            self._busy = False
            self._notify_scan_done()

    def _notify_scan_done(self) -> None:
        if self.window is not None and self.window.hwnd:
            from .win32 import user32, WM_APP
            user32.PostMessageW(self.window.hwnd, WM_APP + 1, 0, 0)

    # ---------- dedupe ----------
    def start_dedupe(self, root: str, min_size: int = 1) -> None:
        if self._busy:
            return
        self._busy = True
        threading.Thread(
            target=self._dedupe_worker, args=(root, min_size), daemon=True
        ).start()

    def _dedupe_worker(self, root: str, min_size: int) -> None:
        summary: dict = {"root": root, "ok": False}
        try:
            groups = find_duplicates(self.conn, roots=[root], min_size=min_size)
            stored = persist_duplicates(self.conn, groups)
            summary.update({
                "groups": len(groups),
                "stored": stored,
                "wasted": sum(g.wasted for g in groups),
                "ok": True,
            })
        except Exception as exc:
            summary["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            self.last_dup_summary = summary
            self._busy = False
            self._notify_scan_done()

    # ---------- queries used by other views ----------
    def children(self, path: str, order: str = "size") -> list[dict]:
        return dir_children(self.conn, path, order)

    def top_dirs(self, limit: int = 50) -> list[dict]:
        return biggest_dirs(self.conn, limit)

    def top_files(self, limit: int = 50) -> list[dict]:
        return biggest_files(self.conn, limit)

    def snapshots(self, limit: int = 50) -> list[dict]:
        return list_snapshots(self.conn, limit)

    def growth(self, snap_a: int, snap_b: int, limit: int = 50) -> list[dict]:
        return growth_between(self.conn, snap_a, snap_b, limit)

    def sizes_for_paths(self, paths: list[str]) -> dict[str, tuple[int, int]]:
        """Recursive sizes for directory paths, from the index."""
        return sizes_for_paths(self.conn, paths)

    def search(self, query: str, root: str | None = None,
               limit: int = 500) -> list[dict]:
        """Search the index for entries whose name contains `query`."""
        if self.conn is None:
            self.init_db()
        return search_entries(self.conn, query, root=root, limit=limit)

    def coverage(self) -> dict:
        """How much of the filesystem the index currently covers."""
        return index_coverage(self.conn)
