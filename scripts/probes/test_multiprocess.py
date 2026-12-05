"""Verify several app instances can share one index database.

Daily use opens multiple windows at once, and each is a separate process with
its own connections. A shared SQLite file plus concurrent scans used to fail
with "database is locked" during the WAL switch, which surfaced to the user as
a random "扫描失败".

Run: python scripts/probes/test_multiprocess.py
"""
from __future__ import annotations
import os, shutil, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DB = REPO / ".probe" / "mp.db"
WORK = REPO / ".probe" / "mpwork"

CHILD = r'''
import sys, os
sys.path.insert(0, r"{repo}")
from soe_explorer.app import Controller
from soe_explorer.scanner import scan_dir_tree
from soe_explorer.indexer import start_snapshot, upsert_entries, finish_snapshot

db, work, tag = sys.argv[1], sys.argv[2], sys.argv[3]
ctl = Controller(db_path=db)
ctl.init_db()
for i in range(4):
    res = scan_dir_tree(work)
    snap = start_snapshot(ctl.conn, work, tag)
    upsert_entries(ctl.conn, res, snap)
    finish_snapshot(ctl.conn, snap, res)
    kids = ctl.children(work, order="size")
ctl.close()
print("CHILD_OK")
'''


def main() -> int:
    if DB.exists():
        os.replace(DB, str(DB) + ".old")
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    for i in range(40):
        (WORK / f"file{i:03d}.txt").write_text("x" * i, encoding="utf-8")

    # Prepare the database once so the first WAL switch is not part of the race.
    prep = subprocess.run([sys.executable, "-c", CHILD.format(repo=REPO), str(DB),
                           str(WORK), "prep"], capture_output=True, text=True, timeout=120)
    if "CHILD_OK" not in prep.stdout:
        print("准备阶段失败:", prep.stderr[-400:])
        return 1
    print("  准备完成（数据库已进入 WAL）")

    script = CHILD.format(repo=REPO)
    procs = []
    for n in range(4):
        procs.append(subprocess.Popen(
            [sys.executable, "-c", script, str(DB), str(WORK), f"p{n}"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    ok = 0
    for n, p in enumerate(procs):
        out, err = p.communicate(timeout=180)
        if "CHILD_OK" in out:
            ok += 1
            print(f"  进程{n}: 成功")
        else:
            print(f"  进程{n}: 失败 -> {err.strip().splitlines()[-1] if err.strip() else '(无输出)'}")

    print(f"\n=== {ok}/4 进程成功 ===")
    return 0 if ok == 4 else 1


if __name__ == "__main__":
    sys.exit(main())
