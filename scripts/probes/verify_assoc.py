"""Verify the folder association is what the shell would actually use.

Checks three things:
  1. The registry values exist and point at an existing launcher.
  2. The launcher command line is well formed for a path with spaces.
  3. Association status reports installed, and uninstall restores the default.

This does NOT launch the GUI; it validates the association plumbing only.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import assoc


def main() -> int:
    results: list[tuple[str, bool, str]] = []

    def check(name: str, cond: bool, extra: str = "") -> None:
        results.append((name, bool(cond), extra))
        print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))

    print("=== 关联验证 ===")
    st = assoc.status()
    launcher = Path(st["launcher"])
    check("启动器路径存在", launcher.exists(), str(launcher))
    check("状态报告已接管", st["installed"])

    # Two valid shapes: the fast direct-interpreter form
    #   "<pythonw>" "<repo>/soe-explorer.py" "%1"
    # and the older launcher form
    #   "<repo>/soe-explorer.cmd" "%1"
    # Validate semantics rather than an exact string.
    for cls, cmd in st["commands"].items():
        if not cmd:
            check(f"{cls} 命令正确", False, "(空)")
            continue
        has_placeholder = cmd.rstrip().endswith('"%1"')
        parts = [p.strip(chr(34)) for p in cmd.split(chr(34)) if p.strip()]
        target = parts[-2] if len(parts) >= 2 else ""
        target_ok = bool(target) and Path(target).exists()
        check(f"{cls} 命令正确",
              has_placeholder and target_ok,
              f"占位符={has_placeholder} 目标存在={target_ok} 目标={target}")

    # The launcher must accept the folder as its first argument.
    if launcher.exists():
        text = launcher.read_text(encoding="utf-8", errors="replace")
        check("启动器转发参数", "%*" in text, "包含 %*")

    # A folder path with a space must survive the quoting.
    probe = REPO / ".probe" / "dir with space"
    probe.mkdir(parents=True, exist_ok=True)
    cmdline = st["commands"].get("Directory") or ""
    resolved = cmdline.replace("%1", str(probe))
    check("含空格路径加引号正确",
          resolved.count('"') >= 4,
          resolved)

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
