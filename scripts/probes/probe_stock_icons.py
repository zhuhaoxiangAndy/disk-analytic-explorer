"""Find valid shell stock icon IDs and which DLL backs them.

SHGetStockIconInfo rejects unknown SHSTOCKICONID values with 0x80070057, and an
invalid ID silently yields no icon (which renders as a red X on a button). This
probe enumerates the valid range so toolbar icons can be chosen from IDs that
actually exist, preferring the modern imagesp1.dll set.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w

sh = ctypes.WinDLL("shell32")
u = ctypes.WinDLL("user32")


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("hIcon", w.HICON), ("iSysImageIndex", ctypes.c_int),
        ("iIcon", ctypes.c_int), ("szPath", w.WCHAR * 260),
    ]


sh.SHGetStockIconInfo.argtypes = [ctypes.c_int, w.UINT, ctypes.POINTER(ICONINFO)]
sh.SHGetStockIconInfo.restype = ctypes.c_long
u.DestroyIcon.argtypes = [w.HICON]


def main() -> None:
    found: list[tuple[int, int, str]] = []
    for sid in range(0, 350):
        info = ICONINFO()
        info.cbSize = ctypes.sizeof(ICONINFO)
        hr = sh.SHGetStockIconInfo(sid, 0x100 | 0x1, ctypes.byref(info))
        if hr == 0:
            dll = info.szPath.rsplit("\\", 1)[-1] if info.szPath else ""
            found.append((sid, info.iIcon, dll))
        if info.hIcon:
            u.DestroyIcon(info.hIcon)

    print(f"有效图标总数: {len(found)}")
    modern = [f for f in found if "imagesp1" in f[2]]
    print(f"来自 imagesp1.dll（现代风格）: {len(modern)}")
    for sid, idx, dll in modern:
        print(f"  SIID {sid:3d}  iIcon={idx:4d}  {dll}")

    print("\n来自 imageres.dll 的前 25 个（经典但可靠）:")
    classic = [f for f in found if "imageres" in f[2]]
    for sid, idx, dll in classic[:25]:
        print(f"  SIID {sid:3d}  iIcon={idx:4d}")


if __name__ == "__main__":
    main()
