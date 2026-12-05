"""Minimal Win32 GUI toolkit built on ctypes only.

Why hand-rolled: tkinter (_tkinter.pyd) and any newly built .pyd/.dll are
blocked by Smart App Control on this machine. ctypes calls into user32 /
comctl32 / gdi32, which are Microsoft-signed and already trusted, so nothing
new needs to be loaded from disk.

Everything here is deliberately small and explicit. Widgets are child HWNDs
created with CreateWindowExW; text/colors are drawn by the system.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import sys

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

# ---------------- constants ----------------
WS_OVERLAPPED = 0x00000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_OVERLAPPEDWINDOW = (WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU |
                       WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_CLIPCHILDREN = 0x02000000
WS_VSCROLL = 0x00200000
WS_HSCROLL = 0x00100000
WS_BORDER = 0x00800000
WS_TABSTOP = 0x00010000
WS_EX_CLIENTEDGE = 0x00000200
WS_EX_STATICEDGE = 0x00020000

CW_USEDEFAULT = 0x80000000

WM_CREATE = 0x0001
WM_DESTROY = 0x0002
WM_SIZE = 0x0005
WM_SETFOCUS = 0x0007
WM_PAINT = 0x000F
WM_CLOSE = 0x0010
WM_QUIT = 0x0012
WM_GETMINMAXINFO = 0x0024
WM_COMMAND = 0x0111
WM_TIMER = 0x0113
WM_NOTIFY = 0x004E
WM_USER = 0x0400
WM_APP = 0x8000
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONDOWN = 0x0204
WM_MOUSEMOVE = 0x0200
WM_MOUSEWHEEL = 0x020A
WM_MEASUREITEM = 0x002C
WM_DRAWITEM = 0x002B
WM_CTLCOLORSTATIC = 0x0138
WM_CTLCOLOREDIT = 0x0133
WM_CTLCOLORBTN = 0x0135
WM_ERASEBKGND = 0x0014
WM_NCCALCSIZE = 0x0083
WM_DPICHANGED = 0x02E0
WM_SETCURSOR = 0x0020
WM_GETDLGCODE = 0x0087
WM_SETFONT = 0x0030

SW_SHOW = 5
SW_SHOWNORMAL = 1
SW_MAXIMIZE = 3
SW_HIDE = 0

IDC_ARROW = 32512
COLOR_WINDOW = 5
COLOR_BTNFACE = 15

DEFAULT_CHARSET = 1
FW_NORMAL = 400
FW_BOLD = 700
DEFAULT_GUI_FONT = 17

# Common controls
ICC_LISTVIEW_CLASSES = 0x00000001
ICC_TREEVIEW_CLASSES = 0x00000002
ICC_BAR_CLASSES = 0x00000004
ICC_TAB_CLASSES = 0x00000008
ICC_PROGRESS_CLASS = 0x00000020
ICC_ALL = (ICC_LISTVIEW_CLASSES | ICC_TREEVIEW_CLASSES | ICC_BAR_CLASSES |
           ICC_TAB_CLASSES | ICC_PROGRESS_CLASS)

LVM_FIRST = 0x1000
LVM_SETITEMCOUNT = LVM_FIRST + 47
LVM_SETCOLUMNW = LVM_FIRST + 96
LVM_GETCOLUMNW = LVM_FIRST + 95
LVM_GETSELECTEDCOUNT_MSG = LVM_FIRST + 50
LVM_INSERTCOLUMNW = LVM_FIRST + 97
LVM_DELETEALLITEMS = LVM_FIRST + 9
LVM_INSERTITEMW = LVM_FIRST + 77
LVM_SETITEMTEXTW = LVM_FIRST + 116
LVM_GETNEXTITEM = LVM_FIRST + 12
LVM_SETEXTENDEDLISTVIEWSTYLE = LVM_FIRST + 54
LVM_GETSELECTEDCOUNT = LVM_FIRST + 50
LVM_ENSUREVISIBLE = LVM_FIRST + 19
LVM_GETITEMSTATE = LVM_FIRST + 44
LVM_SCROLL = LVM_FIRST + 20

# ListView view modes (window styles, set via SetWindowLong GWL_STYLE).
LVS_ICON = 0x0000
LVS_SMALLICON = 0x0002
LVS_LIST = 0x0003
LVS_REPORT = 0x0001
LVS_SINGLESEL = 0x0004
LVS_SHOWSELALWAYS = 0x0008
LVS_NOSORTHEADER = 0x8000
# Virtual list mode: the control stores no items, it asks the owner for the
# text of visible rows. Loading cost becomes independent of item count.
LVS_OWNERDATA = 0x1000
LVS_EX_FULLROWSELECT = 0x00000020
LVS_EX_GRIDLINES = 0x00000001
LVS_EX_DOUBLEBUFFER = 0x00010000
LVNI_SELECTED = 0x0002
LVIF_TEXT = 0x0001
LVIF_IMAGE = 0x0002
LVIF_PARAM = 0x0004
LVIF_STATE = 0x0008
LVCF_FMT = 0x0001
LVCF_WIDTH = 0x0002
LVCF_TEXT = 0x0004
LVCF_SUBITEM = 0x0008
LVCF_IMAGE = 0x0010
LVCF_ORDER = 0x0020
LVCFMT_LEFT = 0x0000
LVCFMT_RIGHT = 0x0001
LVCFMT_CENTER = 0x0002
LVSIL_SMALL = 0

TVS_HASBUTTONS = 0x0001
TVS_HASLINES = 0x0002
TVS_LINESATROOT = 0x0004
TVS_SHOWSELALWAYS = 0x0020
TVS_DISABLEDRAGDROP = 0x0010
# TreeView messages. The W (Unicode) variants start at WM_USER + 50, while the
# A (ANSI) ones start at WM_USER. Using the A constants with wide strings makes
# every non-ASCII label turn into U+FFFD replacement characters, because the
# control then treats the UTF-16 buffer as single-byte text.
TVM_INSERTITEMA = 0x1100
TVM_INSERTITEMW = 0x1132
TVM_DELETEITEM = 0x1101
TVM_GETNEXTITEM = 0x110A
TVM_EXPAND = 0x1102
TVM_SETIMAGELIST = 0x1109
TVM_GETITEMA = 0x110C
TVM_GETITEMW = 0x113E
TVIF_TEXT = 0x0001
TVIF_IMAGE = 0x0002
TVIF_PARAM = 0x0004
TVIF_STATE = 0x0008
TVIF_CHILDREN = 0x0040
TVIF_SELECTEDIMAGE = 0x0020
# TreeView special handles. These are negative values cast to HTREEITEM:
#   TVI_ROOT  = (HTREEITEM)-0x10000
#   TVI_LAST  = (HTREEITEM)-0xFFFE
# On 64-bit they must be sign-extended, otherwise Windows treats them as
# ordinary (invalid) handles and TVM_INSERTITEM silently returns 0.
TVI_ROOT = 0xFFFFFFFFFFFF0000
TVI_LAST = 0xFFFFFFFFFFFF0002
TVI_FIRST = 0xFFFFFFFFFFFF0001
TVI_SORT = 0xFFFFFFFFFFFF0003
TVE_EXPAND = 0x0002
TVGN_CARET = 0x0009
TVGN_ROOT = 0x0000
TVGN_NEXT = 0x0001
TVGN_CHILD = 0x0004

BST_CHECKED = 0x0001
BM_SETCHECK = 0x00F1
BM_GETCHECK = 0x00F0
BM_SETSTATE = 0x00F3
BM_CLICK = 0x00F5

SB_SETTEXTW = 0x040B
SB_GETTEXTLENGTHW = 0x040C
SB_SETPARTS = 0x0404

ES_AUTOHSCROLL = 0x0080
ES_READONLY = 0x0800

PROGRESS_CLASS = "msctls_progress32"
PBM_SETRANGE32 = 0x0406
PBM_SETPOS = 0x0402
PBM_SETMARQUEE = 0x040A

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_POPUP = 0x00000010
MF_GRAYED = 0x00000001
MF_CHECKED = 0x00000008
TPM_LEFTALIGN = 0x0000
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100

# ---------------- structures ----------------
class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE),
        ("hIcon", w.HICON),
        ("hCursor", w.HANDLE),
        ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", w.HWND), ("message", w.UINT), ("wParam", w.WPARAM),
        ("lParam", w.LPARAM), ("time", w.DWORD), ("pt", w.POINT),
    ]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", w.HDC), ("fErase", w.BOOL), ("rcPaint", RECT),
                ("fRestore", w.BOOL), ("fIncUpdate", w.BOOL),
                ("rgbReserved", ctypes.c_byte * 32)]


class MINMAXINFO(ctypes.Structure):
    _fields_ = [("ptReserved", w.POINT), ("ptMaxSize", w.POINT),
                ("ptMaxPosition", w.POINT), ("ptMinTrackSize", w.POINT),
                ("ptMaxTrackSize", w.POINT)]


class LVCOLUMNW(ctypes.Structure):
    _fields_ = [
        ("mask", w.UINT), ("fmt", ctypes.c_int), ("cx", ctypes.c_int),
        ("pszText", w.LPWSTR), ("cchTextMax", ctypes.c_int),
        ("iSubItem", ctypes.c_int), ("iImage", ctypes.c_int),
        ("iOrder", ctypes.c_int), ("cxMin", ctypes.c_int),
        ("cxDefault", ctypes.c_int), ("cxIdeal", ctypes.c_int),
    ]


class LVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", w.UINT), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
        ("state", w.UINT), ("stateMask", w.UINT),
        ("pszText", w.LPWSTR), ("cchTextMax", ctypes.c_int),
        ("iImage", ctypes.c_int), ("lParam", w.LPARAM),
        ("iIndent", ctypes.c_int), ("iGroupId", ctypes.c_int),
        ("cColumns", w.UINT), ("puColumns", ctypes.c_void_p),
        ("piColFmt", ctypes.c_void_p), ("iGroup", ctypes.c_int),
    ]


class TVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", w.UINT), ("hItem", w.HANDLE), ("state", w.UINT),
        ("stateMask", w.UINT), ("pszText", w.LPWSTR),
        ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int),
        ("iSelectedImage", ctypes.c_int), ("cChildren", ctypes.c_int),
        ("lParam", w.LPARAM),
    ]


class TVINSERTSTRUCTW(ctypes.Structure):
    _fields_ = [("hParent", w.HANDLE), ("hInsertAfter", w.HANDLE),
                ("item", TVITEMW)]


# Notification codes. These are negative by design; NMHDR.code is signed.
NM_CLICK = -2
NM_DBLCLK = -2
NM_RETURN = -4
LVN_FIRST = -100
LVN_ITEMCHANGED = -101
LVN_ITEMACTIVATE = -114
LVN_COLUMNCLICK = -108
LVN_HOTTRACK = -121
LVN_GETDISPINFOW = -177
LVN_ODFINDITEMW = -179
NM_CUSTOMDRAW = -12
CDDS_PREPAINT = 0x00000001
CDDS_ITEMPREPAINT = 0x00010001
CDRF_DODEFAULT = 0x00000000
CDRF_NEWFONT = 0x00000002
CDRF_SKIPDEFAULT = 0x00000004
CDRF_NOTIFYPOSTPAINT = 0x00000010
CDDS_ITEM = 0x00010000
CDDS_SUBITEM = 0x00020000
CDDS_ITEMPREPAINT_SUB = 0x00010001 | 0x00020000
CDRF_NOTIFYITEMDRAW = 0x00000020
CDRF_NEWFONT = 0x00000002
TVN_FIRST = -400
TVN_ITEMEXPANDINGW = -402
TVN_ITEMEXPANDEDW = -404
TVN_SELCHANGEDW = -451

class NMHDR(ctypes.Structure):
    """Notification header.

    `code` is a *signed* int in the SDK (e.g. NM_DBLCLK == -2, TVN_SELCHANGEDW
    == -451). Declaring it unsigned makes negative codes read back as
    4294967294 and every comparison against the negative constant silently
    fails, so notification handlers never run.
    """

    _fields_ = [("hwndFrom", w.HWND), ("idFrom", ctypes.c_size_t),
                ("code", ctypes.c_int)]


LVIF_DI_SETITEM = 0x1000


class NMLVDISPINFOW(ctypes.Structure):
    """LVN_GETDISPINFOW payload: NMHDR followed by an LVITEMW."""

    _fields_ = [
        ("hdr", NMHDR),
        ("item", LVITEMW),
    ]


class NMTREEVIEWW(ctypes.Structure):
    """TVN_ITEMEXPANDINGW / TVN_SELCHANGEDW payload.

    action holds TVE_EXPAND when the node is opening, TVE_COLLAPSE when closing.
    """

    _fields_ = [
        ("hdr", NMHDR),
        ("action", w.UINT),
        ("itemOld", TVITEMW),
        ("itemNew", TVITEMW),
        ("ptDrag", w.POINT),
    ]


class NMCUSTOMDRAW(ctypes.Structure):
    _fields_ = [("hdr", NMHDR), ("dwDrawStage", w.DWORD),
                ("hdc", w.HDC), ("rc", RECT), ("dwItemSpec", ctypes.c_size_t),
                ("uItemState", w.UINT), ("lItemlParam", w.LPARAM)]


class NMLVCUSTOMDRAW(ctypes.Structure):
    _fields_ = [("nmcd", NMCUSTOMDRAW), ("clrText", w.DWORD),
                ("clrTextBk", w.DWORD), ("iSubItem", ctypes.c_int),
                ("dwItemType", w.DWORD), ("clrFace", w.DWORD),
                ("iIconEffect", ctypes.c_int), ("iIconPhase", ctypes.c_int),
                ("iPartId", ctypes.c_int), ("iStateId", ctypes.c_int),
                ("rcText", RECT), ("uAlign", w.UINT)]


class NMLVCOLUMN(ctypes.Structure):
    """LVN_COLUMNCLICK payload: hdr + the column index in iSubItem."""

    _fields_ = [("hdr", NMHDR), ("iItem", ctypes.c_int),
                ("iSubItem", ctypes.c_int), ("uNewState", w.UINT),
                ("uOldState", w.UINT), ("uChanged", w.UINT),
                ("ptAction", w.POINT), ("lParam", w.LPARAM)]


class NMLISTVIEW(ctypes.Structure):
    _fields_ = [("hdr", NMHDR), ("iItem", ctypes.c_int),
                ("iSubItem", ctypes.c_int), ("uNewState", w.UINT),
                ("uOldState", w.UINT), ("uChanged", w.UINT),
                ("ptAction", w.POINT), ("lParam", w.LPARAM)]


# ---------------- prototypes ----------------
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = w.ATOM
user32.CreateWindowExW.argtypes = [
    w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    w.HWND, w.HMENU, w.HINSTANCE, ctypes.c_void_p,
]
user32.CreateWindowExW.restype = w.HWND
user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CallWindowProcW.argtypes = [ctypes.c_void_p, w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.CallWindowProcW.restype = LRESULT
user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user32.UpdateWindow.argtypes = [w.HWND]
user32.DestroyWindow.argtypes = [w.HWND]
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), w.HWND, w.UINT, w.UINT]
user32.GetMessageW.restype = ctypes.c_int   # BOOL; -1 signals an error
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.SendMessageW.argtypes = [w.HWND, w.UINT, ctypes.c_void_p, ctypes.c_void_p]
user32.SendMessageW.restype = LRESULT
user32.PostMessageW.argtypes = [w.HWND, w.UINT, ctypes.c_void_p, ctypes.c_void_p]
user32.PostMessageW.restype = w.BOOL
user32.SetWindowTextW.argtypes = [w.HWND, w.LPCWSTR]
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(RECT)]
user32.GetClientRect.restype = w.BOOL
user32.MoveWindow.argtypes = [w.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, w.BOOL]
user32.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
user32.KillTimer.argtypes = [w.HWND, ctypes.c_size_t]
user32.InvalidateRect.argtypes = [w.HWND, ctypes.c_void_p, w.BOOL]
user32.RedrawWindow.argtypes = [w.HWND, ctypes.c_void_p, ctypes.c_void_p, w.UINT]
user32.RedrawWindow.restype = w.BOOL
user32.LoadCursorW.argtypes = [w.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = w.HANDLE
user32.LoadIconW.argtypes = [w.HINSTANCE, ctypes.c_void_p]
user32.LoadIconW.restype = w.HICON
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_void_p]
user32.SetWindowLongPtrW.restype = ctypes.c_void_p
user32.GetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_void_p
user32.BeginPaint.argtypes = [w.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.BeginPaint.restype = w.HDC
user32.EndPaint.argtypes = [w.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.FillRect.argtypes = [w.HDC, ctypes.POINTER(RECT), w.HBRUSH]
user32.GetDC.argtypes = [w.HWND]
user32.GetDC.restype = w.HDC
user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
user32.SetWindowPos.argtypes = [w.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, w.UINT]
user32.SetWindowPos.restype = w.BOOL
user32.MessageBoxW.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT]
user32.CreatePopupMenu.restype = w.HMENU
user32.AppendMenuW.argtypes = [w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR]
user32.TrackPopupMenuEx.argtypes = [w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int,
                                    w.HWND, ctypes.c_void_p]
user32.DestroyMenu.argtypes = [w.HMENU]
user32.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
user32.SetCapture.argtypes = [w.HWND]
user32.ReleaseCapture.argtypes = []
user32.SendMessageTimeoutW = getattr(user32, "SendMessageTimeoutW", None)

gdi32.CreateSolidBrush.argtypes = [w.DWORD]
gdi32.CreateSolidBrush.restype = w.HBRUSH
gdi32.DeleteObject.argtypes = [w.HANDLE]
gdi32.SetTextColor.argtypes = [w.HDC, w.DWORD]
gdi32.SetBkMode.argtypes = [w.HDC, ctypes.c_int]
gdi32.CreateFontW.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, w.DWORD, w.DWORD,
                              w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.DWORD,
                              w.DWORD, w.LPCWSTR]
gdi32.CreateFontW.restype = w.HFONT
gdi32.SelectObject.argtypes = [w.HDC, w.HANDLE]
gdi32.SelectObject.restype = w.HANDLE
gdi32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, w.DWORD]
gdi32.CreatePen.restype = w.HANDLE
gdi32.Rectangle.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
gdi32.Rectangle.restype = w.BOOL
# FillRect belongs to user32, not gdi32.
user32.FillRect.argtypes = [w.HDC, ctypes.POINTER(RECT), w.HBRUSH]
user32.FillRect.restype = ctypes.c_int
gdi32.SetBkMode.argtypes = [w.HDC, ctypes.c_int]
gdi32.SetBkMode.restype = ctypes.c_int
gdi32.SetTextColor.argtypes = [w.HDC, w.DWORD]
gdi32.SetTextColor.restype = w.DWORD
user32.DrawTextW.argtypes = [w.HDC, w.LPCWSTR, ctypes.c_int, ctypes.POINTER(RECT), w.UINT]
user32.DrawTextW.restype = ctypes.c_int
gdi32.GetStockObject.argtypes = [ctypes.c_int]
gdi32.GetStockObject.restype = w.HANDLE

user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.IsWindow.argtypes = [w.HWND]

kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.GetModuleHandleW.restype = w.HINSTANCE
kernel32.GetCurrentProcessId.restype = w.DWORD

comctl32.InitCommonControlsEx.argtypes = [ctypes.c_void_p]
shell32.ShellExecuteW.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR,
                                  w.LPCWSTR, ctypes.c_int]


class INITCOMMONCONTROLSEX(ctypes.Structure):
    _fields_ = [("dwSize", w.DWORD), ("dwICC", w.DWORD)]


def init_common_controls() -> bool:
    icc = INITCOMMONCONTROLSEX()
    icc.dwSize = ctypes.sizeof(INITCOMMONCONTROLSEX)
    icc.dwICC = ICC_ALL
    return bool(comctl32.InitCommonControlsEx(ctypes.byref(icc)))


def loword(v: int) -> int:
    return v & 0xFFFF


def hiword(v: int) -> int:
    return (v >> 16) & 0xFFFF


def make_int_resource(v: int):
    return ctypes.c_void_p(v)


def send_message(hwnd, msg, wparam=0, lparam=0):
    """SendMessageW with pointer-friendly arguments.

    Windows messages carry WPARAM/LPARAM as pointer-sized integers, but many
    of them are really addresses (LVITEMW*, strings, structs). Declaring the
    parameters as c_void_p accepts plain ints, ctypes pointers and byref
    objects uniformly, which keeps call sites simple.

    Pass ints for numeric args, ctypes.byref(x) / ctypes.cast(...) for pointers.
    """
    if isinstance(wparam, int):
        wp = ctypes.c_void_p(wparam)
    else:
        wp = ctypes.cast(wparam, ctypes.c_void_p) if not isinstance(wparam, ctypes.c_void_p) else wparam
    if isinstance(lparam, int):
        lp = ctypes.c_void_p(lparam)
    else:
        lp = ctypes.cast(lparam, ctypes.c_void_p) if not isinstance(lparam, ctypes.c_void_p) else lparam
    return user32.SendMessageW(hwnd, msg, wp, lp)


def post_message(hwnd, msg, wparam=0, lparam=0):
    return user32.PostMessageW(hwnd, msg,
                               ctypes.c_void_p(wparam if isinstance(wparam, int) else ctypes.cast(wparam, ctypes.c_void_p)),
                               ctypes.c_void_p(lparam if isinstance(lparam, int) else ctypes.cast(lparam, ctypes.c_void_p)))
