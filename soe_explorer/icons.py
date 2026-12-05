"""System file icons for the list and tree views.

Getting icons
-------------
SHGetFileInfoW returns an HICON that Windows owns; we must copy it into our
ImageList and then destroy the HICON ourselves, or the process leaks GDI
handles until it hits the 10,000 handle limit and drawing starts to fail.

Icons are cached per (extension, is_dir, large?) so a directory with thousands
of .py files resolves the icon once.

Threading: ImageList handles belong to the thread that created them, so every
call here happens on the UI thread.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os

shell32 = ctypes.WinDLL("shell32", use_last_error=True)
comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

SHGFI_ICON = 0x00000100
SHGFI_SMALLICON = 0x00000001
SHGFI_LARGEICON = 0x00000000
SHGFI_USEFILEATTRIBUTES = 0x00000010
SHGFI_SYSICONINDEX = 0x00004000

FILE_ATTRIBUTE_DIRECTORY = 0x00000010
FILE_ATTRIBUTE_NORMAL = 0x00000080

ILC_COLOR32 = 0x00000020
ILC_MASK = 0x00000001

# ImageList index for "unknown"; always index 0 so a failed lookup still draws.
ICON_UNKNOWN = 0


# ---- stock shell icons (used by the toolbar) ----
SHGSI_ICON = 0x00000100
SHGSI_SMALLICON = 0x00000001
SHGSI_LARGEICON = 0x00000000

# SHSTOCKICONID values
SIID_FOLDER = 3
SIID_DELETE = 84
SIID_RENAME = 100
SIID_COPY = 133
SIID_PASTE = 134
SIID_CUT = 135
SIID_UNDO = 136
SIID_REFRESH = 137
SIID_NEWFOLDER = 99
SIID_DRIVE = 77
SIID_FOLDEROPEN = 8
SIID_SEARCH = 23


class SHSTOCKICONINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("hIcon", w.HICON), ("iSysImageIndex", ctypes.c_int),
        ("iIcon", ctypes.c_int), ("szPath", w.WCHAR * 260),
    ]


shell32.SHGetStockIconInfo.argtypes = [ctypes.c_int, w.UINT,
                                       ctypes.POINTER(SHSTOCKICONINFO)]
shell32.SHGetStockIconInfo.restype = ctypes.c_long


def stock_icon(siid: int, small: bool = True) -> int:
    """Return an HICON for a shell stock icon, or 0 on failure.

    The caller owns the icon and must destroy it with DestroyIcon.
    """
    info = SHSTOCKICONINFO()
    info.cbSize = ctypes.sizeof(SHSTOCKICONINFO)
    flags = SHGSI_ICON | (SHGSI_SMALLICON if small else SHGSI_LARGEICON)
    hr = shell32.SHGetStockIconInfo(siid, flags, ctypes.byref(info))
    return int(info.hIcon) if hr == 0 else 0


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", w.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", w.DWORD),
        ("szDisplayName", w.WCHAR * 260),
        ("szTypeName", w.WCHAR * 80),
    ]


shell32.SHGetFileInfoW.argtypes = [
    w.LPCWSTR, w.DWORD, ctypes.POINTER(SHFILEINFOW), w.UINT, w.UINT,
]
shell32.SHGetFileInfoW.restype = ctypes.c_size_t
# DestroyIcon lives in user32, not shell32.
user32.DestroyIcon.argtypes = [w.HICON]
user32.DestroyIcon.restype = w.BOOL

comctl32.ImageList_Create.argtypes = [ctypes.c_int, ctypes.c_int, w.UINT,
                                      ctypes.c_int, ctypes.c_int]
comctl32.ImageList_Create.restype = w.HANDLE
comctl32.ImageList_AddIcon.argtypes = [w.HANDLE, w.HICON]
comctl32.ImageList_AddIcon.restype = ctypes.c_int
comctl32.ImageList_Destroy.argtypes = [w.HANDLE]
comctl32.ImageList_GetImageCount.argtypes = [w.HANDLE]
comctl32.ImageList_GetImageCount.restype = ctypes.c_int


class IconCache:
    """Maps a file kind to an ImageList index, creating icons on demand."""

    @staticmethod
    def system_icon_size(small: bool = True) -> int:
        """Icon size the shell is currently using, in physical pixels.

        On a 150% display this is 24, not 16. Extracting a 16px icon and
        putting it into a 24px image list makes Explorer controls drop it.
        """
        idx = 49 if small else 11        # SM_CXSMICON / SM_CXICON
        try:
            n = user32.GetSystemMetrics(idx)
            return n if n > 0 else (16 if small else 32)
        except Exception:
            return 16 if small else 32

    def __init__(self, small: bool = True, size: int | None = None,
                 cell_height: int | None = None):
        """Create the image list.

        `cell_height` may exceed `size`: a ListView sizes its rows to the image
        list cell height, which is how Explorer gets roomier rows than the bare
        font height allows. Icons stay at their native size and are centred.
        """
        # ILC_COLOR32 alone: 32-bit icons carry their own alpha channel, and
        # adding ILC_MASK to a 32-bit list makes some shell icons vanish.
        flags = ILC_COLOR32
        self.size = size if size else self.system_icon_size(small)
        # IMPORTANT: the ListView/TreeView normal (small) image list must have
        # the same height as the icons it holds (16 at 100% DPI). A taller cell
        # silently stops icons being drawn at all, so row spacing is handled by
        # the control's font/spacing instead of the image list height.
        self.cell_height = cell_height if cell_height else self.size
        self.small = small
        self.himl = comctl32.ImageList_Create(
            self.size, self.cell_height, flags, 16, 128)
        self._index: dict[str, int] = {}
        # index 0 is the generic fallback so an unknown kind never yields -1
        self._index["?"] = self._add("file", use_attributes=True)

    # ---- internals ----
    def _add(self, path: str, use_attributes: bool) -> int:
        fi = SHFILEINFOW()
        attrs = 0
        if use_attributes:
            # Treat `path` as a bare extension/name: no disk access needed.
            attrs = FILE_ATTRIBUTE_DIRECTORY if path == "folder" else FILE_ATTRIBUTE_NORMAL
        flags = (SHGFI_ICON | SHGFI_USEFILEATTRIBUTES * int(use_attributes)
                 | (SHGFI_SMALLICON if self.small else SHGFI_LARGEICON))
        ok = shell32.SHGetFileInfoW(
            path, attrs, ctypes.byref(fi), ctypes.sizeof(fi), flags
        )
        if not ok or not fi.hIcon:
            return ICON_UNKNOWN
        try:
            idx = comctl32.ImageList_AddIcon(self.himl, fi.hIcon)
        finally:
            # The ImageList copies the icon; the original must be released or
            # we leak one GDI handle per icon request.
            user32.DestroyIcon(fi.hIcon)
        return idx if idx >= 0 else ICON_UNKNOWN

    # ---- public ----
    def for_kind(self, name: str, is_dir: bool) -> int:
        """Return the ImageList index for a directory or a file by extension."""
        if is_dir:
            key = "dir"
        else:
            ext = os.path.splitext(name)[1].lower()
            key = ext or "noext"
        hit = self._index.get(key)
        if hit is not None:
            return hit

        if is_dir:
            idx = self._add("folder", use_attributes=True)
        elif key == "noext":
            idx = self._add("file", use_attributes=True)
        else:
            # Pass a representative name with the extension; USEFILEATTRIBUTES
            # means Windows resolves the icon from the registry only.
            idx = self._add("placeholder" + key, use_attributes=True)

        self._index[key] = idx
        return idx

    def count(self) -> int:
        return comctl32.ImageList_GetImageCount(self.himl)

    def destroy(self) -> None:
        if self.himl:
            comctl32.ImageList_Destroy(self.himl)
            self.himl = None


# ListView / TreeView message to attach an image list
LVM_SETIMAGELIST = 0x1000 + 3
TVM_SETIMAGELIST = 0x1100 + 9
LVSIL_SMALL = 0
LVSIL_NORMAL = 1
TVSIL_NORMAL = 0
