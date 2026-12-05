"""Remove the stray state block that a string replacement inserted into _fill_tree.

The block belongs in __init__ (where it already exists); a second copy ended up
inside _fill_tree. This script rewrites the file keeping only the intended copy.

Run: python scripts/fix_stray_state.py
"""

from __future__ import annotations

import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "soe_explorer" / "ui.py"
MARKER_START = "self._watcher: DirectoryWatcher | None = None"
MARKER_END = "self._splitter_x = 0"


def main() -> int:
    lines = TARGET.read_text(encoding="utf-8").splitlines()

    starts = [i for i, ln in enumerate(lines) if ln.strip() == MARKER_START]
    if len(starts) <= 1:
        print(f"只有 {len(starts)} 处状态块，无需处理")
        return 0

    # Keep the first (inside __init__), drop the later stray copies.
    drop_ranges: list[tuple[int, int]] = []
    for start in starts[1:]:
        end = start
        while end < len(lines) and MARKER_END not in lines[end]:
            end += 1
        drop_ranges.append((start, end))

    keep = []
    skip: set[int] = set()
    for s, e in drop_ranges:
        skip.update(range(s, e + 1))
    for i, ln in enumerate(lines):
        if i not in skip:
            keep.append(ln)

    TARGET.write_text("\n".join(keep) + "\n", encoding="utf-8")
    print(f"移除了 {len(drop_ranges)} 处多余状态块，共 {len(skip)} 行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
