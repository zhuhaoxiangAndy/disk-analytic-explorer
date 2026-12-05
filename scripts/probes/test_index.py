import sys
from pathlib import Path
import sys, time, os
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soe_explorer.db import connect, init_schema
from soe_explorer.scanner import scan_dir_tree
from soe_explorer.indexer import (upsert_entries, start_snapshot, finish_snapshot,
                                  dir_children, biggest_dirs, biggest_files, list_snapshots)

DB = r"D:\Downloads\SOE888\explorer\.probe\test.db"

def main():
    if os.path.exists(DB):
        os.replace(DB, DB + ".old")
    conn = connect(DB); init_schema(conn)
    root = r"D:\Downloads\SOE888"
    res = scan_dir_tree(root)
    print(f"scanned files={res.files} dirs={res.dirs} {res.elapsed:.2f}s")

    snap = start_snapshot(conn, root, "startup")
    t=time.perf_counter()
    n = upsert_entries(conn, res, scan_id=snap)
    print(f"upserted {n} rows in {time.perf_counter()-t:.2f}s")
    finish_snapshot(conn, snap, res)

    print("\n=== dir_children of SOE888 by size ===")
    for r in dir_children(conn, root)[:8]:
        print(f"  {'DIR ' if r['is_dir'] else 'FILE'} {r['size']:>12,}  {r['name']}")

    print("\n=== biggest dirs ===")
    for r in biggest_dirs(conn, 5):
        print(f"  {r['size']:>12,}  {r['path']}")

    print("\n=== biggest files ===")
    for r in biggest_files(conn, 5):
        print(f"  {r['size']:>12,}  {r['path']}")

    print("\n=== snapshots ===")
    for s in list_snapshots(conn):
        print(f"  #{s['id']} {s['trigger']} files={s['file_count']} dirs={s['dir_count']} bytes={s['total_bytes']:,} {s['status']}")

    print("\n=== db size ===")
    print(f"  {os.path.getsize(DB)/1024/1024:.2f} MB")

if __name__ == "__main__":
    main()
