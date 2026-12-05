"""End-to-end test for USN-driven incremental index updates.

Scenario:
  1. Create a temp tree under a volume whose journal is readable.
  2. Full-scan it and record the journal position (mark_full_scan).
  3. Mutate the tree: add a file, grow a file, delete a file, rename a file.
  4. Run apply_incremental and check the index matches the filesystem.

The test picks a volume it can actually open; on this machine E: is readable
without elevation while C: and D: are not.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer.db import connect, init_schema
from soe_explorer.scanner import scan_dir_tree
from soe_explorer.indexer import (
    upsert_entries, start_snapshot, finish_snapshot, dir_children,
)
from soe_explorer import incremental, usn


def pick_readable_volume() -> str | None:
    for vol in usn.list_fixed_volumes():
        cap = usn.volume_capabilities(vol)
        if cap.get("can_open") and cap.get("has_journal"):
            return vol
    return None


def make_tree(root: Path) -> None:
    (root / "a").mkdir(parents=True, exist_ok=True)
    (root / "b").mkdir(parents=True, exist_ok=True)
    (root / "a" / "keep.txt").write_text("keep", encoding="utf-8")
    (root / "a" / "grow.txt").write_text("0123456789", encoding="utf-8")
    (root / "b" / "remove-me.txt").write_text("bye", encoding="utf-8")
    (root / "b" / "rename-me.txt").write_text("old name", encoding="utf-8")


def index_tree(conn, root: str) -> None:
    res = scan_dir_tree(root)
    snap = start_snapshot(conn, root, "test")
    upsert_entries(conn, res, snap)
    finish_snapshot(conn, snap, res)


def index_file_total(conn, root: str) -> int:
    prefix = root.rstrip("\\") + os.sep
    row = conn.execute(
        "SELECT COALESCE(SUM(size),0) AS s FROM entry "
        "WHERE is_dir=0 AND substr(path,1,?)=?",
        (len(prefix), prefix),
    ).fetchone()
    return row["s"]


def fs_file_total(root: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for f in filenames:
            try:
                total += (Path(dirpath) / f).stat().st_size
            except OSError:
                pass
    return total


def main() -> int:
    vol = pick_readable_volume()
    if vol is None:
        print("没有可读的卷（所有卷都需要管理员权限），无法测试增量更新")
        return 2
    print(f"使用卷: {vol}")

    base = Path(vol + "\\" + "_soe_inc_test")
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True)
    make_tree(base)
    print(f"测试目录: {base}")

    db_path = REPO / ".probe" / "incremental.db"
    if db_path.exists():
        db_path.unlink()
    conn = connect(db_path)
    init_schema(conn)

    # --- step 1: baseline full scan ---
    index_tree(conn, str(base))
    marked = incremental.mark_full_scan(conn, str(base))
    print(f"全量扫描完成，记录日志基准: {marked}")
    before_db = index_file_total(conn, str(base))
    before_fs = fs_file_total(base)
    print(f"  基准: 索引 {before_db} 字节, 文件系统 {before_fs} 字节, "
          f"一致={before_db == before_fs}")

    # --- step 2: mutate the tree ---
    time.sleep(0.5)
    (base / "a" / "added.txt").write_text("A" * 500, encoding="utf-8")
    with open(base / "a" / "grow.txt", "a", encoding="utf-8") as f:
        f.write("X" * 2000)
    (base / "b" / "remove-me.txt").unlink()
    (base / "b" / "rename-me.txt").rename(base / "b" / "renamed.txt")
    print("\n已做变更: 新增 added.txt(500B), grow.txt +2000B, "
          "删除 remove-me.txt, rename-me.txt → renamed.txt")
    time.sleep(1.0)

    # --- step 3: incremental update ---
    print()
    result = incremental.apply_incremental(conn, str(base),
                                          progress=lambda m: print("  [进度]", m))
    print(f"增量结果: ok={result.ok} note={result.note}")
    print(f"  {result.summary()}")
    print(f"  耗时 {result.elapsed:.2f}s")

    # --- step 4: verify index matches filesystem ---
    after_db = index_file_total(conn, str(base))
    after_fs = fs_file_total(base)
    print(f"\n验证: 索引 {after_db} 字节, 文件系统 {after_fs} 字节, "
          f"一致={after_db == after_fs}")

    rows = {r["path"]: r for r in conn.execute(
        "SELECT path, size, is_dir FROM entry WHERE substr(path,1,?)=?",
        (len(str(base)) + 1, str(base) + os.sep))}
    expect_present = ["added.txt", "grow.txt", "renamed.txt", "keep.txt"]
    expect_absent = ["remove-me.txt", "rename-me.txt"]
    ok = True
    for name in expect_present:
        hit = [p for p in rows if p.endswith(os.sep + name)]
        status = "✓" if hit else "✗"
        if not hit:
            ok = False
        print(f"  {status} 应存在: {name}")
    for name in expect_absent:
        hit = [p for p in rows if p.endswith(os.sep + name)]
        status = "✓" if not hit else "✗"
        if hit:
            ok = False
        print(f"  {status} 应不存在: {name}")

    # directory totals must reflect the changes
    kids = dir_children(conn, str(base), order="size")
    print("\n目录大小（增量更新后）:")
    for k in kids:
        kind = "目录" if k["is_dir"] else "文件"
        print(f"  {kind} {k['size']:>8,}  {k['name']}")

    conn.close()
    ok = ok and (after_db == after_fs)
    print(f"\n{'增量更新验证通过' if ok else '增量更新验证失败'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
