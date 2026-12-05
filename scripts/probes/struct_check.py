import ctypes, ctypes.wintypes as w
class TVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", w.UINT), ("hItem", w.HANDLE), ("state", w.UINT),
        ("stateMask", w.UINT), ("pszText", w.LPWSTR),
        ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int),
        ("iSelectedImage", ctypes.c_int), ("cChildren", ctypes.c_int),
        ("lParam", w.LPARAM),
    ]
print("TVITEMW size:", ctypes.sizeof(TVITEMW), "(expected 56 on x64)")
for f,_ in TVITEMW._fields_:
    print("  ", f, getattr(TVITEMW, f).offset)

class TVINSERTSTRUCTW(ctypes.Structure):
    _fields_ = [("hParent", w.HANDLE), ("hInsertAfter", w.HANDLE), ("item", TVITEMW)]
print("TVINSERTSTRUCTW size:", ctypes.sizeof(TVINSERTSTRUCTW), "(expected 72)")
print("  item offset:", TVINSERTSTRUCTW.item.offset)
