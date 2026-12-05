"""Minimal repro: why does TreeView item text come back as mojibake?

Inserts three items with different buffer strategies and reads them back, so the
working approach can be identified instead of guessed.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import theme

theme.apply_all(dark=False)

from soe_explorer.win32 import (init_common_controls, send_message, user32,
                                kernel32, WNDPROC, WNDCLASSW, TVITEMW,
                                TVINSERTSTRUCTW, TVM_INSERTITEMW, TVM_GETITEMW,
                                TVM_GETNEXTITEM, TVIF_TEXT, TVIF_PARAM,
                                TVI_ROOT, TVI_LAST, TVGN_ROOT, TVGN_NEXT,
                                WS_CHILD, WS_VISIBLE, WS_BORDER, LRESULT)

TVM_GETCOUNT = 0x1105


def make_window(hinst):
    def wndproc(hwnd, msg, wp, lp):
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    proc = WNDPROC(wndproc)
    wc = WNDCLASSW()
    wc.hInstance = hinst
    wc.lpfnWndProc = proc
    wc.lpszClassName = "MojibakeProbe"
    user32.RegisterClassW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(0, "MojibakeProbe", "probe",
                                  WS_VISIBLE, 50, 50, 300, 300,
                                  None, None, hinst, None)
    return hwnd, proc


def read_all(tree) -> list[str]:
    out = []
    h = send_message(tree, TVM_GETNEXTITEM, TVGN_ROOT, 0)
    guard = 0
    while h and guard < 20:
        it = TVITEMW()
        buf = ctypes.create_unicode_buffer(512)
        it.mask = TVIF_TEXT
        it.pszText = ctypes.cast(buf, w.LPWSTR)
        it.cchTextMax = 512
        it.hItem = ctypes.c_void_p(h)
        send_message(tree, TVM_GETITEMW, 0, ctypes.byref(it))
        out.append(buf.value)
        h = send_message(tree, TVM_GETNEXTITEM, TVGN_NEXT, ctypes.c_void_p(h))
        guard += 1
    return out


def main() -> int:
    init_common_controls()
    hinst = kernel32.GetModuleHandleW(None)
    parent, _proc = make_window(hinst)
    tree = user32.CreateWindowExW(
        0x200, "SysTreeView32", "",
        WS_CHILD | WS_VISIBLE | WS_BORDER, 5, 5, 280, 280,
        parent, None, hinst, None)
    print(f"tree hwnd = {tree}")

    labels = ["快速访问", "此电脑", "C:", "D:"]
    keep: list = []

    def insert(text: str, strategy: str):
        item = TVITEMW()
        item.mask = TVIF_TEXT
        if strategy == "buffer":
            buf = ctypes.create_unicode_buffer(text, len(text) + 1)
            keep.append(buf)
            item.pszText = ctypes.cast(buf, w.LPWSTR)
        elif strategy == "c_wchar_p":
            ref = ctypes.c_wchar_p(text)
            keep.append(ref)
            item.pszText = ctypes.cast(ref, w.LPWSTR)
        else:  # "plain_str"
            item.pszText = text
        ins = TVINSERTSTRUCTW()
        ins.hParent = ctypes.c_void_p(TVI_ROOT)
        ins.hInsertAfter = ctypes.c_void_p(TVI_LAST)
        ins.item = item
        return send_message(tree, TVM_INSERTITEMW, 0, ctypes.byref(ins))

    for label in labels:
        insert(label, "buffer")
    print("策略 buffer 读回:", read_all(tree))
    # Dump the raw bytes the control returns, to tell "wrong text stored" from
    # "right text read with wrong codec".
    h = send_message(tree, TVM_GETNEXTITEM, TVGN_ROOT, 0)
    it = TVITEMW()
    raw = ctypes.create_unicode_buffer(512)
    it.mask = TVIF_TEXT
    it.pszText = ctypes.cast(raw, w.LPWSTR)
    it.cchTextMax = 512
    it.hItem = ctypes.c_void_p(h)
    send_message(tree, TVM_GETITEMW, 0, ctypes.byref(it))
    print("  原始字节:", bytes(raw)[:32].hex())
    print("  期望字节:", "快速访问".encode("utf-16-le").hex())

    send_message(tree, 0x1101, 0, ctypes.c_void_p(0xFFFF0000))
    keep.clear()

    for label in labels:
        insert(label, "c_wchar_p")
    print("策略 c_wchar_p 读回:", read_all(tree))

    send_message(tree, 0x1101, 0, ctypes.c_void_p(0xFFFF0000))
    keep.clear()

    for label in labels:
        insert(label, "plain_str")
    print("策略 plain_str 读回:", read_all(tree))

    user32.DestroyWindow(parent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
