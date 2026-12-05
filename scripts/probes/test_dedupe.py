import sys
from pathlib import Path
import sys, os, time, random
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soe_explorer.db import connect, init_schema
from soe_explorer.scanner import scan_dir_tree
from soe_explorer.indexer import upsert_entries, start_snapshot, finish_snapshot
from soe_explorer.dedupe import find_duplicates, persist_duplicates

DB = r"D:\Downloads\SOE888\explorer\.probe\dedupe.db"
D = r"D:\Downloads\SOE888\explorer\.probe\duptest"

def make_fixtures():
    os.makedirs(D, exist_ok=True)
    blob = bytes(random.getrandbits(8) for _ in range(1024*256))
    for i in range(3):
        open(os.path.join(D, f"copy{i}.bin"), "wb").write(blob)
    for i in range(2):
        open(os.path.join(D, f"diff{i}.bin"), "wb").write(bytes([i]) * len(blob))
    for i in range(2):
        open(os.path.join(D, f"small{i}.txt"), "w", encoding="utf-8").write("hello duplicate")
    open(os.path.join(D, "unique.bin"), "wb").write(b"unique")
    return len(blob)

def main():
    size = make_fixtures()
    print(f"fixture blob size={size}")
    if os.path.exists(DB): os.replace(DB, DB+".old")
    conn = connect(DB); init_schema(conn)
    # index the fixture dir first
    res = scan_dir_tree(D)
    snap = start_snapshot(conn, D, "test")
    upsert_entries(conn, res, snap); finish_snapshot(conn, snap, res)
    print(f"indexed files={res.files}")
    # now dedupe
    groups = find_duplicates(conn, roots=[D], progress=lambda m: print("  [prog]", m))
    print(f"\nfound {len(groups)} groups")
    for g in groups:
        print(f"  size={g.size:>8,} wasted={g.wasted:>8,} members={len(g.paths)}")
        for p in g.paths: print(f"      {os.path.basename(p)}")
    n = persist_duplicates(conn, groups)
    print(f"\npersisted {n}")

if __name__ == "__main__":
    main()
