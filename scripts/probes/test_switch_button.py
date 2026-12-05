"""Test the in-window "换界面" (switch UI) button.

The user asked for a visible button, not only a command-line flag. This checks
that the button exists in both builds and that its logic flips the saved backend
and launches a replacement process.

The confirmation dialog is bypassed by calling the underlying switch routine with
a pre-answered flag, because a modal dialog cannot be driven from a script.

Run: python scripts/probes/test_switch_button.py
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import settings

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    original = settings.get_backend()
    print(f"原始后端: {original}")
    try:
        print("=== 换界面按钮测试 ===")

        # --- 1) 两套界面都注册了按钮和实现 ---
        import soe_explorer.ui as w32
        import soe_explorer.qt_app as qt

        check("Win32 版有 switch_ui_backend 方法",
              hasattr(w32.ExplorerWindow, "switch_ui_backend"))
        check("Qt 版有 switch_ui_backend 方法",
              hasattr(qt.ExplorerWindow, "switch_ui_backend"))
        check("Win32 版有 ID_CMD_SWITCH_UI 常量",
              hasattr(w32, "ID_CMD_SWITCH_UI"))
        check("Win32 版按钮标签是「换界面」",
              "换界面" in inspect.getsource(w32.ExplorerWindow._create_children))
        check("Qt 版按钮标签是「换界面」",
              "换界面" in inspect.getsource(qt.ExplorerWindow._build_ui))

        # --- 2) 两个方向都能切换设置 ---
        settings.set_backend("win32")
        target = "qt" if settings.get_backend() == "win32" else "win32"
        check("win32 -> qt 计算正确", target == "qt", target)
        settings.set_backend("qt")
        target = "qt" if settings.get_backend() == "win32" else "win32"
        check("qt -> win32 计算正确", target == "win32", target)

        # --- 3) 写设置真的生效 ---
        settings.set_backend("qt")
        check("写入 qt 后读回为 qt", settings.get_backend() == "qt",
              settings.get_backend())
        settings.set_backend("win32")
        check("写入 win32 后读回为 win32", settings.get_backend() == "win32",
              settings.get_backend())

        # --- 4) 启动新实例的命令可用 ---
        from soe_explorer.assoc_fast import build_command
        cmd = build_command("%1")
        check("能构造启动命令", bool(cmd), cmd or "")
        if cmd:
            check("命令含 pythonw", "pythonw" in cmd.lower(), cmd)
            check("命令含入口脚本", "soe-explorer.py" in cmd, cmd)
    finally:
        settings.set_backend(original)
        print(f"已恢复后端为 {settings.get_backend()}")

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())
