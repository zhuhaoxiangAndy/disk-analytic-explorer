import sys
from pathlib import Path
import sys, os
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soe_explorer.scanner import scan_dir_tree, scan_parallel, rollup_dir_sizes

def main():
    root = r"D:\Downloads"
    r1 = scan_dir_tree(root)
    resp = r1.reparse_skipped
    print(f"serial  : files={r1.files} dirs={r1.dirs} reparse_skipped={resp} bytes={r1.total_bytes/1e9:.2f}GB {r1.elapsed:.2f}s")
    r2 = scan_parallel(root, workers=8)
    print(f"parallel: files={r2.files} dirs={r2.dirs} reparse_skipped={r2.reparse_skipped} bytes={r2.total_bytes/1e9:.2f}GB {r2.elapsed:.2f}s")
    print(f"speedup={r1.elapsed/r2.elapsed:.2f}x")
    print(f"files match={r1.files==r2.files} bytes match={r1.total_bytes==r2.total_bytes} dirs match={r1.dirs==r2.dirs}")
    roll = rollup_dir_sizes(r2)
    top = sorted(roll.items(), key=lambda kv:-kv[1])[:8]
    print("\ntop 8 dirs:")
    for p,s in top: print(f"  {s/1e9:8.3f} GB  {p}")

if __name__ == "__main__":
    main()
