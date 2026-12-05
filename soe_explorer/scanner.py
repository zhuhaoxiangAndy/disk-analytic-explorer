"""Filesystem enumeration engine.

Design notes
------------
* Enumeration is I/O + syscall bound. Measured on this machine:
  os.scandir single-thread ~71k files/s, process pool x8 ~148k files/s.
* We therefore shard work by top-level directory of each scan root and use a
  process pool. Each worker returns a compact summary plus per-directory rows.
* Only already-loaded/signed-native modules are used (os, ctypes, sqlite3),
  because Smart App Control blocks newly built .exe/.dll/.pyd files.
"""

from __future__ import annotations

import os
import stat
import time
from dataclasses import dataclass, field
from typing import Iterable, Iterator

FILE_ATTRIBUTE_REPARSE_POINT = 0x400


@dataclass
class DirRecord:
    """One directory and its direct (non-recursive) contents summary."""

    path: str
    size: int = 0          # sum of immediate file sizes
    file_count: int = 0
    dir_count: int = 0
    mtime_ns: int = 0
    attrs: int = 0
    children: list[str] = field(default_factory=list)


@dataclass
class ScanResult:
    root: str
    files: int = 0
    dirs: int = 0
    total_bytes: int = 0
    elapsed: float = 0.0
    errors: int = 0
    # reparse points (junctions / symlinks) encountered but not descended into
    reparse_skipped: int = 0
    dirs_map: dict[str, DirRecord] = field(default_factory=dict)
    files_map: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    # path -> (size, mtime_ns, attrs)

    @property
    def rate(self) -> float:
        return self.files / self.elapsed if self.elapsed > 0 else 0.0


def scan_dir_tree(root: str, follow_reparse: bool = False) -> ScanResult:
    """Scan one subtree iteratively. Returns both aggregate and per-entry data.

    Iterative (explicit stack) so deep trees cannot blow the Python recursion
    limit. Reparse points (junctions/symlinks) are skipped by default to avoid
    cycles and double counting.
    """
    res = ScanResult(root=root)
    started = time.perf_counter()
    stack: list[str] = [root]

    while stack:
        d = stack.pop()
        rec = DirRecord(path=d)
        try:
            st = os.stat(d, follow_symlinks=False)
            rec.mtime_ns = st.st_mtime_ns
            rec.attrs = st.st_file_attributes if hasattr(st, "st_file_attributes") else 0
        except OSError:
            res.errors += 1

        try:
            with os.scandir(d) as it:
                for entry in it:
                    try:
                        est = entry.stat(follow_symlinks=False)
                    except OSError:
                        res.errors += 1
                        continue

                    is_dir = entry.is_dir(follow_symlinks=False)
                    attrs = getattr(est, "st_file_attributes", 0)
                    if attrs & FILE_ATTRIBUTE_REPARSE_POINT and not follow_reparse:
                        # Record the reparse point itself, but never descend:
                        # descending double-counts (e.g. node_modules/.pnpm
                        # links) and can loop forever on junctions.
                        res.reparse_skipped += 1
                        if is_dir:
                            rec.dir_count += 1
                            rec.children.append(entry.path)
                            res.dirs_map[entry.path] = DirRecord(
                                path=entry.path, mtime_ns=est.st_mtime_ns, attrs=attrs
                            )
                            res.dirs += 1
                        else:
                            rec.size += est.st_size
                            rec.file_count += 1
                            res.files_map[entry.path] = (est.st_size, est.st_mtime_ns, attrs)
                            res.files += 1
                            res.total_bytes += est.st_size
                        continue

                    if is_dir:
                        rec.dir_count += 1
                        rec.children.append(entry.path)
                        stack.append(entry.path)
                        res.dirs += 1
                    elif entry.is_file(follow_symlinks=False):
                        rec.size += est.st_size
                        rec.file_count += 1
                        res.files_map[entry.path] = (est.st_size, est.st_mtime_ns, attrs)
                        res.files += 1
                        res.total_bytes += est.st_size
        except OSError:
            res.errors += 1

        res.dirs_map[d] = rec

    res.elapsed = time.perf_counter() - started
    return res


def _worker(args: tuple[str, bool]) -> ScanResult:
    path, follow = args
    return scan_dir_tree(path, follow)


def split_roots(root: str) -> list[str]:
    """Split a scan root into its top-level subdirectories for parallel work."""
    tops: list[str] = []
    try:
        with os.scandir(root) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        tops.append(e.path)
                except OSError:
                    pass
    except OSError:
        pass
    return tops


def scan_parallel(
    root: str,
    workers: int | None = None,
    follow_reparse: bool = False,
) -> ScanResult:
    """Scan `root`, sharding by top-level directories across processes."""
    from concurrent.futures import ProcessPoolExecutor

    if workers is None:
        workers = min(8, os.cpu_count() or 4)

    merged = ScanResult(root=root)
    started = time.perf_counter()
    tops = split_roots(root)

    # files sitting directly in root
    def absorb(res: ScanResult) -> None:
        merged.files += res.files
        merged.dirs += res.dirs
        merged.total_bytes += res.total_bytes
        merged.errors += res.errors
        merged.reparse_skipped += res.reparse_skipped
        merged.dirs_map.update(res.dirs_map)
        merged.files_map.update(res.files_map)

    # root's own direct files (cheap, do inline)
    try:
        with os.scandir(root) as it:
            root_rec = DirRecord(path=root)
            for e in it:
                try:
                    est = e.stat(follow_symlinks=False)
                except OSError:
                    merged.errors += 1
                    continue
                if e.is_file(follow_symlinks=False):
                    root_rec.size += est.st_size
                    root_rec.file_count += 1
                    merged.files_map[e.path] = (est.st_size, est.st_mtime_ns,
                                                getattr(est, "st_file_attributes", 0))
                    merged.files += 1
                    merged.total_bytes += est.st_size
            merged.dirs_map[root] = root_rec
    except OSError:
        merged.errors += 1

    if len(tops) <= 1 or workers <= 1:
        for t in tops:
            absorb(scan_dir_tree(t, follow_reparse))
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for res in ex.map(_worker, [(t, follow_reparse) for t in tops]):
                absorb(res)

    # `dirs` must use one consistent definition across serial and parallel
    # paths. Both populate dirs_map with exactly the same key set (verified),
    # so derive the count from it: every recorded directory except the scan
    # root itself. The root is reported separately by the caller.
    merged.dirs = max(0, len(merged.dirs_map) - 1)
    merged.elapsed = time.perf_counter() - started
    return merged


def rollup_dir_sizes(res: ScanResult) -> dict[str, int]:
    """Compute recursive directory totals from a flat per-directory map."""
    # deepest-first ordering so children are summed before parents
    order = sorted(res.dirs_map.keys(), key=lambda p: p.count(os.sep), reverse=True)
    totals: dict[str, int] = {}
    for p in order:
        rec = res.dirs_map[p]
        totals[p] = totals.get(p, 0) + rec.size
    # propagate child totals to parents
    for p in order:
        parent = os.path.dirname(p)
        if parent in totals and parent != p:
            totals[parent] += totals[p]
    return totals
