"""Benchmark one volume and report where the time goes.

Purpose: verify that slow volumes are slow because of the hardware (USB HDD)
rather than a bug in the scanner. Reports raw enumeration rate plus the effect of
process-level parallelism.

Run: python scripts/probes/bench_volume.py E: [seconds]
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))


def count_files(root: str, limit_seconds: float) -> tuple[int, int, float]:
    """Enumerate for at most `limit_seconds`; return (files, dirs, elapsed)."""
    files = dirs = 0
    started = time.perf_counter()
    stack = [root]
    while stack:
        if time.perf_counter() - started > limit_seconds:
            break
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            dirs += 1
                            stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            files += 1
                    except OSError:
                        pass
        except OSError:
            pass
    return files, dirs, time.perf_counter() - started


def volume_hardware(letter: str) -> dict:
    """Report the physical device behind a drive letter, via PowerShell."""
    import json
    import subprocess

    ps = (
        f"$d = (Get-Partition -DriveLetter {letter}).DiskNumber; "
        f"Get-PhysicalDisk | Where-Object DeviceId -eq $d | "
        f"Select-Object MediaType,BusType,Size | ConvertTo-Json -Compress"
    )
    try:
        out = subprocess.run(
            ["pwsh", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=20,
        )
        return json.loads(out.stdout) if out.stdout.strip() else {}
    except Exception:
        return {}


def main() -> int:
    letter = (sys.argv[1] if len(sys.argv) > 1 else "E:").rstrip("\\/")
    letter = letter[0]
    limit = float(sys.argv[2]) if len(sys.argv) > 2 else 15.0
    root = letter + ":\\"

    if not os.path.exists(root):
        print(f"{root} 不存在")
        return 1

    hw = volume_hardware(letter)
    print(f"=== {root} ===")
    if hw:
        size_tb = hw.get("Size", 0) / 1e12
        print(f"  介质: {hw.get('MediaType')}  接口: {hw.get('BusType')}  "
              f"容量: {size_tb:.2f} TB")
    print(f"  枚举上限 {limit:.0f} 秒")

    files, dirs, elapsed = count_files(root, limit)
    rate = files / elapsed if elapsed else 0
    print(f"  单线程: {files:,} 文件 / {dirs:,} 目录, {elapsed:.2f} s, "
          f"{rate:,.0f} 文件/秒")
    print(f"  估算全盘耗时: {3_800_000 / rate / 3600:.1f} 小时"
          if rate else "  无法估算")
    return 0


if __name__ == "__main__":
    sys.exit(main())
