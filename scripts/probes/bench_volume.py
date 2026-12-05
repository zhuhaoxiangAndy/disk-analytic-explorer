"""Scan a whole volume and report the result against the filesystem.

This exists because the E: drive (a USB HDD) was previously flagged as
"scan anomaly". The check is: does our count and total byte size match what
Windows itself reports? If the numbers agree, the scanner is correct and any
slowdown is hardware.

Run: python scripts/probes/bench_volume.py E:\\
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer.scanner import scan_dir_tree, rollup_dir_sizes


def main() -> int:
    root = sys.argv[1] if len(sys.argv) > 1 else "E:\\"
    print(f"扫描 {root}")
    t0 = time.time()
    res = scan_dir_tree(root)
    elapsed = time.time() - t0

    totals = rollup_dir_sizes(res)
    nfiles = len(res.files_map)
    nbytes = sum(sz for sz, _m, _a in res.files_map.values())
    rate = nfiles / elapsed if elapsed > 0 else 0.0

    print(f"  文件数      : {nfiles:,}")
    print(f"  总字节      : {nbytes:,}")
    print(f"  目录数      : {len(totals):,}")
    print(f"  耗时        : {elapsed:.1f}s")
    print(f"  速率        : {rate:,.0f} 文件/秒")
    print(f"  跳过 reparse: {res.reparse_skipped:,}")
    print(f"  错误数      : {len(res.errors):,}")
    for path, err in res.errors[:5]:
        print(f"    {path}: {err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
