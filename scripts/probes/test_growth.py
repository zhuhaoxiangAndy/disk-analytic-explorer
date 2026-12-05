import sys
from pathlib import Path
import sys, os, time
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soe_explorer.app import Controller
from soe_explorer.scanner import scan_parallel
from soe_explorer.indexer import start_snapshot, upsert_entries, finish_snapshot

DB = r"D:\Downloads\SOE888\explorer\.probe\growth.db"
ROOT = r"D:\Downloads\SOE888\explorer"

def main():
    if os.path.exists(DB): os.replace(DB, DB + ".old")
    ctl = Controller(db_path=DB); ctl.init_db()

    # snapshot 1
    r1 = scan_parallel(ROOT, workers=4)
    s1 = start_snapshot(ctl.conn, ROOT, "startup")
    upsert_entries(ctl.conn, r1, s1); finish_snapshot(ctl.conn, s1, r1)
    print(f"snapshot 1: files={r1.files} dirs={r1.dirs} bytes={r1.total_bytes:,}")

    # create a 5 MB file, then snapshot 2
    big = os.path.join(ROOT, ".probe", "growth-marker.bin")
    with open(big, "wb") as f:
        f.write(b"\0" * (5 * 1024 * 1024))
    r2 = scan_parallel(ROOT, workers=4)
    s2 = start_snapshot(ctl.conn, ROOT, "manual")
    upsert_entries(ctl.conn, r2, s2); finish_snapshot(ctl.conn, s2, r2)
    print(f"snapshot 2: files={r2.files} dirs={r2.dirs} bytes={r2.total_bytes:,}")

    delta = r2.total_bytes - r1.total_bytes
    print(f"总大小变化: {delta:+,} 字节 ({(delta)/1024/1024:+.2f} MB)")

    print("\n=== 各大小的目录变化（快照1 → 快照2）===")
    rows = ctl.growth(s1, s2, limit=6)
    for r in rows:
        print(f"  {r['delta']:>+12,} B  {r['path']}")

    ctl.close()

if __name__ == "__main__":
    main()
