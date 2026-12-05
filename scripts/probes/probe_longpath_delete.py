"""Investigate deleting paths longer than MAX_PATH.

SHFileOperationW is documented to be unreliable past 260 characters; in practice
it can block forever waiting on a hidden prompt. This probe checks whether adding
the extended-length path prefix makes the call succeed, which decides how the
app should handle long paths.

Run: python scripts/probes/probe_longpath_delete.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import fileops

EXT_PREFIX = "\\\\?\\"


def deep_dir() -> str:
    base = str(REPO / ".probe" / "longpath2")
    p = base
    for i in range(12):
        p = os.path.join(p, f"d{i:02d}_" + "x" * 18)
    os.makedirs(p, exist_ok=True)
    return p


def try_delete(path: str, prefix: bool, timeout_note: str) -> None:
    target = (EXT_PREFIX + path) if prefix else path
    op = fileops.SHFILEOPSTRUCTW()
    op.wFunc = fileops.FO_DELETE
    # Double-NUL terminated list
    op.pFrom = target + "\0\0"
    op.fFlags = (fileops.FOF_ALLOWUNDO | fileops.FOF_NOCONFIRMATION
                 | fileops.FOF_NOERRORUI | fileops.FOF_SILENT)
    t0 = time.perf_counter()
    rc = fileops.shell32.SHFileOperationW(ctypes.byref(op))
    el = time.perf_counter() - t0
    exists = os.path.exists(path)
    print(f"  {timeout_note}: rc={rc} 耗时 {el:.2f}s  文件仍存在={exists}")


def main() -> int:
    p = deep_dir()
    print(f"深层目录长度: {len(p)}")

    # Case 1: plain path (expected to hang or fail)
    f1 = os.path.join(p, "plain.txt")
    with open(f1, "w", encoding="utf-8") as fh:
        fh.write("x")
    print(f"\n案例 1：不带前缀（长度 {len(f1)}）")
    try_delete(f1, prefix=False, timeout_note="plain")

    # Case 2: extended-length prefix
    f2 = os.path.join(p, "prefixed.txt")
    with open(f2, "w", encoding="utf-8") as fh:
        fh.write("x")
    print(f"\n案例 2：带 \\\\?\\ 前缀（长度 {len(f2)}）")
    try_delete(f2, prefix=True, timeout_note="prefixed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
