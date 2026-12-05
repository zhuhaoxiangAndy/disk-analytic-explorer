"""Main application window.

Layout:
  +----------------------------------------------------------+
  | address bar  [ < ] [ > ] [ ^ ]  path...      [Scan] [Dup] |
  +-------------+--------------------------------------------+
  | tree        |  list view (name / size / modified / kind)  |
  | (dirs)      |                                             |
  +-------------+--------------------------------------------+
  | status bar: items, total size, scan speed                  |
  +----------------------------------------------------------+

All widgets are plain Win32 common controls created through ctypes. No .pyd,
no .dll, nothing that Smart App Control would block.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import time

from . import theme
from .treemap_view import TreemapView
from .watcher import DirectoryWatcher
from . import fileops
from .icons import (IconCache, stock_icon, SIID_FOLDER, SIID_DELETE,
                    SIID_RENAME, SIID_COPY, SIID_PASTE, SIID_CUT,
                    SIID_REFRESH, SIID_NEWFOLDER,
                    LVM_SETIMAGELIST, TVM_SETIMAGELIST, LVSIL_SMALL, TVSIL_NORMAL)
from .win32 import (
    comctl32,
    user32, gdi32, kernel32, comctl32, shell32, send_message, post_message,
    WNDPROC, WNDCLASSW, MSG, RECT, PAINTSTRUCT, MINMAXINFO,
    LVCOLUMNW, LVITEMW, TVITEMW, TVINSERTSTRUCTW, NMHDR, NMLISTVIEW,
    LRESULT, init_common_controls, loword, hiword,
    WS_OVERLAPPEDWINDOW, WS_CHILD, WS_VISIBLE, WS_CLIPCHILDREN,
    WS_VSCROLL, WS_HSCROLL, WS_BORDER, WS_TABSTOP, WS_EX_CLIENTEDGE,
    WS_EX_STATICEDGE, CW_USEDEFAULT, SW_SHOW, SW_MAXIMIZE, SW_HIDE,
    WM_CREATE, WM_DESTROY, WM_SIZE, WM_CLOSE, WM_COMMAND, WM_TIMER,
    WM_NOTIFY, WM_PAINT, WM_ERASEBKGND, WM_GETMINMAXINFO, WM_SETFOCUS,
    WM_KEYDOWN, WM_LBUTTONDBLCLK, WM_MOUSEMOVE, WM_MOUSEWHEEL, WM_APP,
    WM_GETDLGCODE, WM_CTLCOLORSTATIC, WM_DRAWITEM, WM_MEASUREITEM, WM_RBUTTONDOWN, NM_DBLCLK, LVN_ITEMACTIVATE, TVN_SELCHANGEDW, WM_CTLCOLOREDIT, WM_CTLCOLORBTN,
    IDC_ARROW, DEFAULT_GUI_FONT, COLOR_WINDOW,
    LVM_FIRST, LVM_SETEXTENDEDLISTVIEWSTYLE, LVM_INSERTCOLUMNW,
    LVM_DELETEALLITEMS, LVM_INSERTITEMW, LVM_SETITEMTEXTW, LVM_GETNEXTITEM,
    LVM_GETSELECTEDCOUNT, LVM_ENSUREVISIBLE, LVM_SCROLL,
    LVS_REPORT, LVS_SHOWSELALWAYS, LVS_EX_FULLROWSELECT, LVS_EX_GRIDLINES,
    LVS_EX_DOUBLEBUFFER, LVIF_TEXT, LVIF_PARAM, LVIF_IMAGE, LVNI_SELECTED,
    TVIF_IMAGE, TVIF_SELECTEDIMAGE, NM_CUSTOMDRAW, CDDS_PREPAINT,
    LVS_OWNERDATA, LVS_ICON, LVS_SMALLICON, LVS_LIST,
    LVN_GETDISPINFOW, NMLVDISPINFOW,
    LVN_COLUMNCLICK, LVN_HOTTRACK, NMLVCOLUMN, LVM_SETCOLUMNW, TVN_ITEMEXPANDINGW, NMTREEVIEWW, TVE_EXPAND,
    LVM_SETITEMCOUNT,
    CDDS_ITEMPREPAINT, CDRF_DODEFAULT, CDRF_NOTIFYITEMDRAW,
    CDRF_SKIPDEFAULT, CDRF_NOTIFYPOSTPAINT, CDDS_ITEM, CDDS_SUBITEM,
    NMLVCUSTOMDRAW,
    LVCF_FMT, LVCF_WIDTH, LVCF_TEXT, LVCF_SUBITEM, LVCFMT_LEFT,
    LVCFMT_RIGHT,
    TVS_HASBUTTONS, TVS_HASLINES, TVS_LINESATROOT, TVS_SHOWSELALWAYS,
    TVM_INSERTITEMW, TVM_DELETEITEM, TVM_GETNEXTITEM, TVM_EXPAND,
    TVIF_TEXT, TVIF_PARAM, TVIF_CHILDREN, TVI_ROOT, TVI_LAST, TVE_EXPAND,
    TVGN_CARET, TVGN_ROOT, TVGN_NEXT, TVGN_CHILD,
    SB_SETTEXTW, SB_SETPARTS, BM_SETCHECK, BM_GETCHECK, BST_CHECKED,
    PBM_SETRANGE32, PBM_SETPOS, PBM_SETMARQUEE, PROGRESS_CLASS,
    ES_AUTOHSCROLL, ES_READONLY, MF_STRING, MF_SEPARATOR, TPM_LEFTALIGN,
    TPM_RIGHTBUTTON, TPM_RETURNCMD,
)

# list view column ids
COL_NAME = 0
COL_SIZE = 1
COL_MODIFIED = 2
COL_KIND = 3

# control ids
ID_TREE = 1001
ID_LIST = 1002
ID_ADDR = 1003
ID_SEARCH = 1006
ID_STATUS = 1004
ID_PROGRESS = 1005
ID_BTN_SCAN = 1010
ID_BTN_DUPS = 1011
ID_BTN_UP = 1012
ID_BTN_REFRESH = 1013
ID_BTN_UPDATE = 1014
ID_BTN_TOP = 1015
ID_BTN_VIEW = 1016
ID_BTN_UP = 1017
ID_BTN_BACK = 1018
ID_DIALOG_EDIT = 1100
ID_DIALOG_OK = 1101
ID_DIALOG_CANCEL = 1102
ID_MENU_OPEN = 1200
ID_MENU_RENAME = 1201
ID_MENU_DELETE = 1202
ID_MENU_COPY = 1203
ID_MENU_CUT = 1204
ID_MENU_PASTE = 1205
ID_MENU_NEWFOLDER = 1206
ID_MENU_REFRESH = 1207
# Command bar (Win11-style icon row)
ID_CMD_NEW = 1300
ID_CMD_CUT = 1301
ID_CMD_COPY = 1302
ID_CMD_PASTE = 1303
ID_CMD_RENAME = 1304
ID_CMD_DELETE = 1305
ID_CMD_REFRESH = 1306
ID_CMD_UP = 1307
ID_CMD_BACK = 1308
ID_CMD_SCAN = 1309
ID_CMD_DUPLICATE = 1310
ID_CMD_INCREMENTAL = 1311
ID_CMD_TREEMAP = 1312
ID_CMD_TOPMOST = 1313
ID_CMD_VIEWMODE = 1314
ID_CMD_SWITCH_UI = 1315
ID_CMD_LOOK = 1316
# Breadcrumb segments: ids from ID_CRUMB_BASE upward, one per path component.
ID_CRUMB_BASE = 1400
MAX_CRUMBS = 12

WM_APP_SCAN_DONE = WM_APP + 1
WM_APP_PROGRESS = WM_APP + 2


# Colour palette. BGR order, matching Win32 COLORREF.
LIGHT = {
    "bg":        0x00FFFFFF,
    "fg":        0x00000000,
    "panel":     0x00F3F3F3,
    "accent":    0x00D77800,
}
DARK = {
    "bg":        0x00202020,
    "fg":        0x00E8E8E8,
    "panel":     0x002B2B2B,
    "accent":    0x00D77800,
}


class _DRAWITEMSTRUCT(ctypes.Structure):
    """DRAWITEMSTRUCT for WM_DRAWITEM (owner-drawn buttons)."""

    _fields_ = [
        ("CtlType", w.UINT), ("CtlID", w.UINT), ("itemID", w.UINT),
        ("itemAction", w.UINT), ("itemState", w.UINT),
        ("hwndItem", w.HWND), ("hDC", w.HDC),
        ("rcItem", RECT), ("itemData", ctypes.c_size_t),
    ]


def palette(dark: bool) -> dict:
    return DARK if dark else LIGHT


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024:
            return f"{n:,.1f} {unit}"
    return f"{n:,.1f} PB"


def format_time(ns: int) -> str:
    if not ns:
        return ""
    try:
        t = time.localtime(ns / 1_000_000_000)
        return time.strftime("%Y-%m-%d %H:%M", t)
    except (OSError, OverflowError, ValueError):
        return ""


class ExplorerWindow:
    def __init__(self, controller=None, start_path: str | None = None):
        self.controller = controller
        self.current_path = start_path or os.path.expanduser("~")
        self.hwnd = None
        self.hwnd_tree = None
        self.hwnd_list = None
        self.hwnd_addr = None
        self.hwnd_search = None
        self.hwnd_status = None
        self.hwnd_progress = None
        self._wndproc = WNDPROC(self._on_message)
        self._class_name = "SOEExplorerMainWindow"
        self._items: list[dict] = []
        self._entries: list[dict] = []
        self._font = None
        self._brush_bg = None
        self._scan_running = False
        # keep ctypes string/struct refs alive: Windows keeps raw pointers
        self._col_text_refs: list = []
        self._list_text_refs: list = []
        self._tree_text_refs: list = []
        self._tree_paths: dict[int, str] = {}
        self._tree_expanded: set[str] = set()
        self._tree_next_key = 1
        self._icons: IconCache | None = None
        self._dark = False
        self._pal = palette(False)
        self._brush_panel = None
        self._history: list[str] = []
        self._history_index = 0
        self._old_list_proc = None
        self._list_proc_ref = None
        self._old_addr_proc = None
        self._addr_proc_ref = None
        self._suppress_tree_nav = False
        self._watcher: DirectoryWatcher | None = None
        self._watch_timer_id = 1
        self._pending_refresh = False
        self._last_change_ts = 0.0
        self._row_text_cache: dict[tuple[int, int], str] = {}
        # Internal clipboard: (paths, mode) where mode is 'copy' or 'cut'.
        self._clipboard: tuple[list[str], str] = ([], "")
        # Dialog state for the inline rename / new-folder prompt.
        self._dialog_action = ""
        self._dialog_value = ""
        self._dialog_hwnd = None
        self._dialog_edit = None
        self._dialog_ok = None
        self._dialog_cancel = None
        self._dialog_on_ok = None
        self._dialog_proc_ref = None
        self._dialog_old_proc = None
        self._op_result = None
        self._topmost = False
        self.treemap: TreemapView | None = None
        self._show_treemap = False
        self._splitter_x = 0

    # ---------- window creation ----------
    def create(self) -> bool:
        hinst = kernel32.GetModuleHandleW(None)

        wc = WNDCLASSW()
        wc.style = 0x0002 | 0x0020   # CS_HREDRAW | CS_DBLCLKS
        wc.lpfnWndProc = self._wndproc
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = hinst
        wc.hIcon = user32.LoadIconW(None, ctypes.c_void_p(32512))  # IDI_APPLICATION
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        wc.hbrBackground = gdi32.CreateSolidBrush(palette(bool(theme.state().get("dark")))["bg"])
        wc.lpszMenuName = None
        wc.lpszClassName = self._class_name
        self._brush_bg = wc.hbrBackground

        atom = user32.RegisterClassW(ctypes.byref(wc))
        if not atom:
            err = ctypes.get_last_error()
            if err != 1410:      # ERROR_CLASS_ALREADY_EXISTS is fine
                print(f"RegisterClassW failed err={err}", file=__import__("sys").stderr)
                return False

        # GetSystemMetrics returns physical pixels once the process is DPI
        # aware, so the size caps must be scaled too or the window ends up
        # physically large but logically cramped.
        scale = theme.get_dpi_scale()
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
        width = min(int(1400 * scale), int(screen_w * 0.85))
        height = min(int(900 * scale), int(screen_h * 0.85))
        x = (screen_w - width) // 2
        y = (screen_h - height) // 2

        self.hwnd = user32.CreateWindowExW(
            0, self._class_name, "SOE Explorer",
            WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
            x, y, width, height,
            None, None, hinst, None,
        )
        if not self.hwnd:
            print(f"CreateWindowExW failed err={ctypes.get_last_error()}",
                  file=__import__("sys").stderr)
            return False

        # Window chrome (dark title bar + rounded corners) must be applied
        # after the HWND exists but before ShowWindow to avoid a visible flash.
        self._dark = bool(theme.state().get("dark"))
        self._pal = palette(self._dark)
        if self._dark:
            theme.apply_dark_chrome(self.hwnd)
        else:
            theme.apply_light_chrome(self.hwnd)

        # Create the child controls explicitly. WM_CREATE is not reliably
        # delivered for windows created from Python (the CREATESTRUCT pointer
        # path is fragile through ctypes), so build children directly here.
        self._create_children()

        # Live refresh: watch the browsed folder and drain the change queue on a
        # UI-thread timer. The watcher runs on its own thread and never touches
        # controls, because Win32 controls may only be used from their creating
        # thread.
        self._watcher = DirectoryWatcher()
        self._start_watching(self.current_path)
        user32.SetTimer(self.hwnd, self._watch_timer_id, 700, None)
        return True

    def _create_children(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)

        # ---- Win11-style command bar: icon buttons with system icons ----
        # BS_BITMAP + BM_SETIMAGE renders a real icon instead of text, which is
        # what makes the bar read as a modern toolbar rather than a row of
        # plain buttons.
        # Command bar buttons carry short text labels rather than icons.
        #
        # Why not icons: the shell's stock icon set exposes ~181 IDs and none of
        # them are cut/copy/paste/delete in the modern style. Loading icons from
        # imageres.dll by index looked promising but the indices are not stable
        # across Windows builds (index 54 is a padlock, 84 is a red cross), and a
        # wrong guess renders as a red X, which looks far worse than a word.
        # Compact text is honest and stays legible at any DPI.
        BS_OWNERDRAW_CMD = 0x000B
        def add_cmd(cid: int, label: str) -> int:
            h = user32.CreateWindowExW(
                0, "BUTTON", label,
                WS_CHILD | WS_VISIBLE | WS_TABSTOP | BS_OWNERDRAW_CMD,
                0, 0, 10, 10, self.hwnd, ctypes.c_void_p(cid), hinst, None,
            )
            self._cmd_buttons[cid] = h
            return h

        self._cmd_buttons: dict[int, int] = {}
        self._crumbs: list[tuple[int, str]] = []
        self._crumb_hwnds: list[int] = []
        self._crumb_paths: list[str] = []
        self._cmd_icons: dict[int, int] = {}
        # Sort state for clicking column headers: (-1) means "no explicit sort",
        # which keeps the default folders-first ordering.
        self._sort_col = -1
        self._sort_desc = False
        # Row under the cursor, for hover highlight.
        self._hot_row = -1
        self._search_active = False
        # Current ListView view mode; REPORT keeps the multi-column layout.
        self._view_mode = LVS_REPORT
        # "classic" lets comctl32 draw and only tints colours (stable, default).
        # "modern" paints every row by hand; it is EXPERIMENTAL: icons, grid
        # lines and the header still need work, so it is not the default and is
        # only reachable through the 外观 button.
        self._look = "classic"
        self._search_results: list[dict] = []
        self._search_proc_ref = None
        self._search_old_proc = None
        add_cmd(ID_CMD_BACK, "←")
        add_cmd(ID_CMD_UP, "↑")
        add_cmd(ID_CMD_NEW, "新建")
        add_cmd(ID_CMD_CUT, "剪切")
        add_cmd(ID_CMD_COPY, "复制")
        add_cmd(ID_CMD_PASTE, "粘贴")
        add_cmd(ID_CMD_RENAME, "重命名")
        add_cmd(ID_CMD_DELETE, "删除")
        add_cmd(ID_CMD_REFRESH, "刷新")
        add_cmd(ID_CMD_SCAN, "分析磁盘")
        add_cmd(ID_CMD_DUPLICATE, "查重")
        add_cmd(ID_CMD_INCREMENTAL, "增量")
        add_cmd(ID_CMD_TREEMAP, "矩形图")
        add_cmd(ID_CMD_VIEWMODE, "视图")
        add_cmd(ID_CMD_LOOK, "外观")
        add_cmd(ID_CMD_SWITCH_UI, "换界面")
        add_cmd(ID_CMD_TOPMOST, "置顶")

        # Address row: a breadcrumb made of flat buttons, like Explorer.
        # The plain EDIT stays available for typing a path; it is swapped in by
        # clicking empty space in the breadcrumb row.
        self.hwnd_addr = user32.CreateWindowExW(
            WS_EX_CLIENTEDGE, "EDIT", self.current_path,
            WS_CHILD | WS_TABSTOP | ES_AUTOHSCROLL,
            0, 0, 10, 10, self.hwnd, ctypes.c_void_p(ID_ADDR), hinst, None,
        )
        # Pre-create crumb buttons; they are repositioned and relabelled on
        # every navigation instead of being created and destroyed each time.
        # OWNERDRAW is required: with visual styles active, comctl32 paints
        # buttons from the theme and ignores BS_FLAT, so a plain BUTTON always
        # shows a raised border. Drawing them ourselves is the only way to get
        # Explorer's borderless crumb look.
        BS_OWNERDRAW = 0x000B
        for i in range(MAX_CRUMBS):
            h = user32.CreateWindowExW(
                0, "BUTTON", "",
                WS_CHILD | WS_TABSTOP | BS_OWNERDRAW,
                0, 0, 0, 0, self.hwnd,
                ctypes.c_void_p(ID_CRUMB_BASE + i), hinst, None,
            )
            self._crumbs.append((ID_CRUMB_BASE + i, ""))
            self._crumb_hwnds.append(h)

        # Search box on the address row, like Explorer's top-right field.
        self.hwnd_search = user32.CreateWindowExW(
            WS_EX_CLIENTEDGE, "EDIT", "",
            WS_CHILD | WS_VISIBLE | WS_TABSTOP | ES_AUTOHSCROLL,
            0, 0, 10, 10, self.hwnd, ctypes.c_void_p(ID_SEARCH), hinst, None,
        )
        # Cue text so an empty box explains itself.
        EM_SETCUEBANNER = 0x1501
        send_message(self.hwnd_search, EM_SETCUEBANNER, 1,
                     ctypes.c_wchar_p("搜索"))

        # tree
        self.hwnd_tree = user32.CreateWindowExW(
            WS_EX_CLIENTEDGE, "SysTreeView32", "",
            WS_CHILD | WS_VISIBLE | WS_TABSTOP | TVS_HASBUTTONS | TVS_HASLINES
            | TVS_LINESATROOT | TVS_SHOWSELALWAYS,
            0, 0, 10, 10, self.hwnd, ctypes.c_void_p(ID_TREE), hinst, None,
        )

        # list
        self.hwnd_list = user32.CreateWindowExW(
            WS_EX_CLIENTEDGE, "SysListView32", "",
            WS_CHILD | WS_VISIBLE | WS_TABSTOP | LVS_REPORT | LVS_SHOWSELALWAYS
            | LVS_OWNERDATA,
            0, 0, 10, 10, self.hwnd, ctypes.c_void_p(ID_LIST), hinst, None,
        )
        send_message(self.hwnd_list, LVM_SETEXTENDEDLISTVIEWSTYLE,
                            0, LVS_EX_FULLROWSELECT | LVS_EX_GRIDLINES | LVS_EX_DOUBLEBUFFER)

        # columns
        # LVCOLUMNW.mask must include LVCF_WIDTH|LVCF_TEXT (and LVCF_SUBITEM);
        # using LVIF_TEXT here silently drops the width and title.
        scale = theme.get_dpi_scale()
        cols = [("名称", int(420 * scale)), ("大小", int(120 * scale)),
                ("修改时间", int(160 * scale)), ("类型", int(160 * scale))]
        self._col_text_refs = []
        for i, (title, width) in enumerate(cols):
            col = LVCOLUMNW()
            col.mask = LVCF_FMT | LVCF_WIDTH | LVCF_TEXT | LVCF_SUBITEM
            col.fmt = LVCFMT_RIGHT if i == COL_SIZE else LVCFMT_LEFT
            col.cx = width
            col.iSubItem = i
            ref = ctypes.c_wchar_p(title)
            self._col_text_refs.append(ref)      # keep alive
            col.pszText = ctypes.cast(ref, w.LPWSTR)
            send_message(self.hwnd_list, LVM_INSERTCOLUMNW, i, ctypes.byref(col))

        # progress
        self.hwnd_progress = user32.CreateWindowExW(
            0, PROGRESS_CLASS, "",
            WS_CHILD | WS_VISIBLE,
            0, 0, 10, 10, self.hwnd, ctypes.c_void_p(ID_PROGRESS), hinst, None,
        )

        # status bar
        self.hwnd_status = user32.CreateWindowExW(
            0, "msctls_statusbar32", "",
            WS_CHILD | WS_VISIBLE,
            0, 0, 10, 10, self.hwnd, ctypes.c_void_p(ID_STATUS), hinst, None,
        )
        self._update_status_parts()

        self._apply_font()
        self._attach_icons()
        self._subclass_list()
        self._subclass_address()
        self._subclass_search()
        self._apply_list_extended_style()
        self._layout()
        self._fill_tree()
        self.load_directory(self.current_path)

    def _attach_icons(self) -> None:
        """Create the icon cache and bind it to the ListView and TreeView."""
        # Use the size the shell itself is using; a mismatch between the
        # extracted icon size and the image list size makes ListView silently
        # stop drawing icons.
        self._icons = IconCache(small=True)
        if self.hwnd_list and self._icons.himl:
            # Attach to both the small and normal slots. A report-mode ListView
            # draws from LVSIL_SMALL; attaching to LVSIL_NORMAL as well costs
            # nothing and covers builds that fall back to it.
            send_message(self.hwnd_list, LVM_SETIMAGELIST,
                         LVSIL_SMALL, self._icons.himl)
            send_message(self.hwnd_list, LVM_SETIMAGELIST,
                         1, self._icons.himl)
        if self.hwnd_tree and self._icons.himl:
            send_message(self.hwnd_tree, TVM_SETIMAGELIST,
                         TVSIL_NORMAL, self._icons.himl)
        if self._dark:
            theme.theme_control(self.hwnd_list, "DarkMode_Explorer")
            theme.theme_control(self.hwnd_tree, "DarkMode_Explorer")
            theme.theme_control(self.hwnd_addr, "DarkMode_CFD")
            # Custom draw only colours item rows; the empty area below the last
            # row and the column header keep the control's own background
            # colour, which must be set through messages.
            LVM_SETBKCOLOR = 0x1001
            LVM_SETTEXTBKCOLOR = 0x1026
            TVM_SETBKCOLOR = 0x111D
            TVM_SETTEXTCOLOR = 0x111E
            bg = 0x00202020
            fg = 0x00E8E8E8
            send_message(self.hwnd_list, LVM_SETBKCOLOR, 0, bg)
            send_message(self.hwnd_list, LVM_SETTEXTBKCOLOR, 0, bg)
            send_message(self.hwnd_tree, TVM_SETBKCOLOR, 0, bg)
            send_message(self.hwnd_tree, TVM_SETTEXTCOLOR, 0, fg)

    def _on_custom_draw(self, which, lparam) -> int:
        """Paint rows either by hand (modern look) or by tinting the default."""
        cd = NMLVCUSTOMDRAW.from_address(lparam)
        # `which` is the HWND the notification came from, not a name; comparing
        # it against the string "list" silently disabled modern drawing.
        is_list = (which == self.hwnd_list)
        if is_list and self._look == "modern":
            return self._custom_draw_modern(cd)
        stage = cd.nmcd.dwDrawStage
        if stage == CDDS_PREPAINT:
            # Ask to be called again for every item.
            return CDRF_NOTIFYITEMDRAW
        if stage == CDDS_ITEMPREPAINT:
            if self._dark:
                cd.clrTextBk = 0x00202020        # background (COLORREF, BGR)
                cd.clrText = 0x00E8E8E8          # text
                hot = 0x002A2A2A
            else:
                cd.clrTextBk = 0x00FFFFFF
                cd.clrText = 0x00000000
                hot = 0x00F0F0F0
            # Rows already selected keep the selection colour; only the rest
            # get the hover tint, so the two never fight.
            LVIS_SELECTED = 0x0002
            if (self._hot_row >= 0
                    and cd.nmcd.dwItemSpec == self._hot_row
                    and not (cd.nmcd.uItemState & LVIS_SELECTED)):
                cd.clrTextBk = hot
            return CDRF_DODEFAULT
        return CDRF_DODEFAULT

    def _custom_draw_modern(self, cd) -> int:
        """Draw ListView rows ourselves for a flat, Explorer-like appearance.

        CDRF_SKIPDEFAULT means comctl32 draws nothing, so every visual detail
        (row background, hover, selection, text) is ours. That is the only way to
        escape the control's fixed 3D-era chrome without pulling in Qt.
        """
        stage = cd.nmcd.dwDrawStage
        self._stages = getattr(self, "_stages", {})
        self._stages[stage] = self._stages.get(stage, 0) + 1
        if stage == CDDS_PREPAINT:
            # Paint the empty area so the control never shows its white default.
            hdc = cd.nmcd.hdc
            bg = 0x001F1F1F if self._dark else 0x00FFFFFF
            brush = gdi32.CreateSolidBrush(bg)
            user32.FillRect(hdc, ctypes.pointer(cd.nmcd.rc), brush)
            gdi32.DeleteObject(brush)
            # Ask for item-level and sub-item-level notifications.
            return CDRF_NOTIFYITEMDRAW

        if stage == (CDDS_ITEMPREPAINT | CDDS_SUBITEM):
            self._draw_row_item(cd)
            return CDRF_SKIPDEFAULT

        # Item pre-paint: claim POSTPAINT so we get a chance to draw the icon
        # ourselves. SKIPDEFAULT on the sub-item stage suppresses comctl32's own
        # painting entirely, which also suppresses the icon, so it must be drawn
        # here instead.
        if stage == CDDS_ITEMPREPAINT:
            self._draw_item_icon(cd)
            return CDRF_NOTIFYPOSTPAINT | CDRF_NOTIFYITEMDRAW

        return CDRF_DODEFAULT

    def _draw_item_icon(self, cd) -> None:
        """Draw the file/folder icon for one row.

        Our sub-item handler returns CDRF_SKIPDEFAULT, so comctl32 paints nothing
        and the icon must come from us.
        """
        row = int(cd.nmcd.dwItemSpec)
        if not (0 <= row < len(self._entries)) or self._icons is None:
            return
        entry = self._entries[row]
        try:
            idx = self._icons.for_kind(entry["name"], entry["is_dir"])
        except Exception:
            return

        LVM_GETIMAGELIST = 0x1002
        LVSIL_SMALL = 0
        himl = send_message(self.hwnd_list, LVM_GETIMAGELIST, LVSIL_SMALL, 0)
        if not himl:
            return
        ILCF_MASK = 0x00000000
        IMAGE_LIST_DRAW = 0x0002
        if not hasattr(comctl32, "ImageList_Draw"):
            return
        size = IconCache.system_icon_size(small=True)
        x = cd.nmcd.rc.left + 2
        y = cd.nmcd.rc.top + max(0, ((cd.nmcd.rc.bottom - cd.nmcd.rc.top) - size) // 2)
        comctl32.ImageList_Draw.argtypes = [w.HANDLE, ctypes.c_int, w.HDC,
                                            ctypes.c_int, ctypes.c_int, w.UINT]
        comctl32.ImageList_Draw(himl, idx, cd.nmcd.hdc, x, y, 0)

    def _draw_row_item(self, cd) -> None:
        """Paint one cell of one row."""
        self._draw_calls = getattr(self, "_draw_calls", 0) + 1
        row = int(cd.nmcd.dwItemSpec)
        col = int(cd.iSubItem)
        hdc = cd.nmcd.hdc
        rc = cd.nmcd.rc

        if not (0 <= row < len(self._entries)):
            return
        entry = self._entries[row]

        LVIS_SELECTED = 0x0002
        LVIS_FOCUSED = 0x0001
        selected = bool(cd.nmcd.uItemState & LVIS_SELECTED)
        hovered = (self._hot_row == row)

        if self._dark:
            bg_normal, bg_hover, bg_sel = 0x001F1F1F, 0x002D2D2D, 0x003A3A3A
            fg, fg_dim = 0x00E8E8E8, 0x00A0A0A0
        else:
            bg_normal, bg_hover, bg_sel = 0x00FFFFFF, 0x00F0F0F0, 0x00E8F0FE
            fg, fg_dim = 0x001A1A1A, 0x006A6A6A

        bg = bg_sel if selected else (bg_hover if hovered else bg_normal)
        brush = gdi32.CreateSolidBrush(bg)
        user32.FillRect(hdc, ctypes.pointer(rc), brush)
        gdi32.DeleteObject(brush)

        text = self._cell_text(entry, col)
        if not text:
            return

        gdi32.SetBkMode(hdc, 1)                       # TRANSPARENT
        # Alignment: size is right-aligned like Explorer; the rest left.
        DT_LEFT, DT_RIGHT = 0x0000, 0x0002
        DT_VCENTER, DT_SINGLELINE = 0x0004, 0x0020
        DT_NOPREFIX, DT_END_ELLIPSIS = 0x0800, 0x8000
        fmt = DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX | DT_END_ELLIPSIS
        if col == COL_SIZE:
            fmt |= DT_RIGHT
            gdi32.SetTextColor(hdc, fg_dim if entry.get("not_indexed") else fg)
        else:
            fmt |= DT_LEFT
            gdi32.SetTextColor(hdc, fg)

        # Column 0 must clear the icon we draw ourselves.
        left_pad = 6
        if col == COL_NAME:
            left_pad = IconCache.system_icon_size(small=True) + 10
        r = RECT(rc.left + left_pad, rc.top, rc.right - 6, rc.bottom)
        if self._font:
            gdi32.SelectObject(hdc, self._font)
        try:
            user32.DrawTextW(hdc, text, -1, ctypes.byref(r), fmt)
        except (TypeError, OSError) as exc:
            import sys as _s
            print(f"[draw] col={col} text={text!r} font={self._font} hdc={hdc}: {exc}",
                  file=_s.stderr)

    # ---------- treemap view ---------
    def ensure_treemap(self) -> TreemapView | None:
        """Create the treemap child window on first use."""
        if self.treemap is not None:
            return self.treemap
        view = TreemapView(self.hwnd, self.controller,
                           on_navigate=self.navigate_to)
        if not view.create():
            self.set_status(0, "无法创建矩形图视图")
            return None
        self.treemap = view
        return view

    def toggle_view(self) -> None:
        """Switch between the file list and the treemap of the same directory."""
        if not self._show_treemap:
            view = self.ensure_treemap()
            if view is None:
                return
            self._show_treemap = True
            self._refresh_treemap()
            btn = self._cmd_buttons.get(ID_CMD_TREEMAP)
            if btn:
                user32.SetWindowTextW(btn, "列表")
        else:
            self._show_treemap = False
            btn = self._cmd_buttons.get(ID_CMD_TREEMAP)
            if btn:
                user32.SetWindowTextW(btn, "矩形图")
        self._layout()
        if self._show_treemap and self.treemap and self.treemap.hwnd:
            user32.InvalidateRect(self.treemap.hwnd, None, True)

    def _refresh_treemap(self) -> None:
        """Feed the treemap with indexed sizes for the current directory."""
        if self.treemap is None or self.controller is None:
            return
        rows: list[dict] = []
        try:
            rows = self.controller.children(self.current_path, order="size")
        except Exception as exc:
            print(f"矩形图取数失败: {exc}", file=__import__("sys").stderr)
        if not rows:
            # Not indexed yet: fall back to the live directory listing so the
            # view still shows something instead of an empty frame.
            rows = [dict(e) for e in self._entries]
        self.treemap.set_path(self.current_path, rows)

    # ---------- look ----------
    def toggle_look(self) -> None:
        """Switch between hand-painted (modern) and native (classic) rows."""
        self._look = "classic" if self._look == "modern" else "modern"
        btn = self._cmd_buttons.get(ID_CMD_LOOK)
        if btn:
            user32.SetWindowTextW(btn, "外观✓" if self._look == "modern" else "外观")
        # Row height differs: hand-painted rows need room for the padding.
        self._apply_font()
        self._apply_list_extended_style()
        # The header is drawn by comctl32 even in modern mode, so it needs the
        # dark visual-style name to stop showing a white bar.
        try:
            theme.theme_control(self.hwnd_list,
                                "DarkMode_Explorer" if self._dark else "Explorer")
        except Exception:
            pass
        self._layout()
        user32.InvalidateRect(self.hwnd_list, None, True)
        self.set_status(0, "外观：现代（自绘）" if self._look == "modern"
                        else "外观：经典（系统绘制）")

    def _apply_list_extended_style(self) -> None:
        """Grid lines belong to the classic look only.

        In modern mode the rows are painted by us, and comctl32's grid lines
        would be drawn on top of our background, producing a table that looks
        even older than the default.
        """
        LVM_SETEXTENDEDLISTVIEWSTYLE = 0x1036
        if not self.hwnd_list:
            return
        style = LVS_EX_FULLROWSELECT | LVS_EX_DOUBLEBUFFER
        if self._look == "classic":
            style |= LVS_EX_GRIDLINES
        send_message(self.hwnd_list, LVM_SETEXTENDEDLISTVIEWSTYLE, style, style)

    # ---------- UI backend switching ---------
    def switch_ui_backend(self) -> None:
        """Switch to the Qt interface and restart.

        The backend is chosen at process start, so switching means writing the
        setting and launching a new process; this window then closes. Keeping it
        a visible button (rather than a command-line flag only) means the user can
        try the other interface — and get back — without touching a terminal.
        """
        from . import settings
        current = settings.get_backend()
        target = "qt" if current == "win32" else "win32"
        label = {"qt": "Qt 界面", "win32": "经典界面"}[target]

        MB_YESNO = 0x00000004
        MB_ICONQUESTION = 0x00000020
        MB_SETFOREGROUND = 0x00010000
        IDYES = 6
        nl = chr(10)
        text = (f"切换到{label}并重启窗口？" + nl + nl
                + f"当前：{'Qt 界面' if current == 'qt' else '经典界面'}" + nl
                + "切换后可在新窗口用「换界面」按钮切回。")
        if user32.MessageBoxW(self.hwnd, text, "切换界面",
                              MB_YESNO | MB_ICONQUESTION
                              | MB_SETFOREGROUND) != IDYES:
            return
        if not settings.set_backend(target):
            self.set_status(0, "切换失败：无法写入设置")
            return
        if self._launch_new_instance():
            self.set_status(0, f"正在切换到{label}…")
            user32.PostMessageW(self.hwnd, 0x0010, 0, 0)   # WM_CLOSE
        else:
            self.set_status(0, f"已设为{label}，下次打开生效")

    def _launch_new_instance(self) -> bool:
        """Start a detached copy of the app so this window can close."""
        import subprocess
        try:
            from .assoc_fast import build_command
            cmd = build_command(self.current_path or "%1")
            if not cmd:
                return False
            subprocess.Popen(cmd, shell=False,
                             creationflags=getattr(subprocess,
                                                   "DETACHED_PROCESS", 0))
            return True
        except Exception as exc:
            print(f"启动新实例失败: {exc}", file=__import__("sys").stderr)
            return False

    # ---------- view modes ----------
    def cycle_view_mode(self) -> None:
        """Switch the list between report / list / small icons / icons.

        The view mode is a window style (LVS_*), not a message, so it is changed
        with SetWindowLongPtr + SetWindowPos(SWP_FRAMECHANGED) to make the
        control rebuild its internal layout.
        """
        order = [LVS_REPORT, LVS_LIST, LVS_SMALLICON, LVS_ICON]
        labels = {LVS_REPORT: "详细信息", LVS_LIST: "列表",
                  LVS_SMALLICON: "小图标", LVS_ICON: "大图标"}
        idx = order.index(self._view_mode) if self._view_mode in order else 0
        self._view_mode = order[(idx + 1) % len(order)]
        self._apply_view_mode()
        self.set_status(0, f"视图：{labels[self._view_mode]}")

    def _apply_view_mode(self) -> None:
        """Write the LVS_* style bits onto the ListView and refresh it."""
        if not self.hwnd_list:
            return
        GWL_STYLE = -16
        LVS_TYPEMASK = 0x0003
        SWP_FRAMECHANGED = 0x0020
        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010

        user32.GetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_void_p
        user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_void_p]
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p

        style = int(user32.GetWindowLongPtrW(self.hwnd_list, GWL_STYLE) or 0)
        style = (style & ~LVS_TYPEMASK) | (self._view_mode & LVS_TYPEMASK)
        user32.SetWindowLongPtrW(self.hwnd_list, GWL_STYLE,
                                 ctypes.c_void_p(style))
        user32.SetWindowPos(self.hwnd_list, None, 0, 0, 0, 0,
                            SWP_FRAMECHANGED | SWP_NOSIZE | SWP_NOMOVE
                            | SWP_NOZORDER | SWP_NOACTIVATE)

        # Icon modes need an image list of the matching size: LVS_ICON draws
        # from LVSIL_NORMAL (large) while report/list draw from LVSIL_SMALL.
        # Rebuilding the cache per mode keeps the icons crisp instead of
        # upscaling 16 px glyphs and clipping the captions.
        self._rebuild_icons_for_view()
        user32.InvalidateRect(self.hwnd_list, None, True)

    def _rebuild_icons_for_view(self) -> None:
        """Attach an icon list sized for the current view mode."""
        if not self.hwnd_list:
            return
        LVM_SETIMAGELIST = 0x1003
        LVSIL_SMALL = 0
        LVSIL_NORMAL = 1
        large = self._view_mode == LVS_ICON

        if self._icons is not None:
            self._icons.destroy()
            self._icons = None
        try:
            # system_icon_size(False) returns SM_CXICON, e.g. 32 at 100% DPI
            # which comes out as 48 at 150%.
            self._icons = IconCache(small=not large)
        except Exception as exc:
            print(f"重建图标缓存失败: {exc}", file=__import__("sys").stderr)
            return
        if self._icons and self._icons.himl:
            send_message(self.hwnd_list, LVM_SETIMAGELIST,
                         LVSIL_NORMAL if large else LVSIL_SMALL,
                         self._icons.himl)
        self._row_text_cache.clear()

        # In icon modes the first column's width becomes the cell width, so the
        # narrow name column from report mode clips every caption. Widen it and
        # shrink the rest, which do not participate in icon layout.
        scale = theme.get_dpi_scale()
        LVM_SETCOLUMNW = 0x1057
        LVCF_WIDTH = 0x0002

        class _COL(ctypes.Structure):
            _fields_ = [("mask", w.UINT), ("fmt", ctypes.c_int),
                        ("cx", ctypes.c_int), ("pszText", w.LPWSTR),
                        ("cchTextMax", ctypes.c_int), ("iSubItem", ctypes.c_int),
                        ("iImage", ctypes.c_int), ("iOrder", ctypes.c_int),
                        ("cxMin", ctypes.c_int), ("cxDefault", ctypes.c_int),
                        ("cxIdeal", ctypes.c_int)]

        if large:
            # Wide enough for typical long names; Explorer uses roughly
            # 2.5x the icon size for the label column.
            widths = (int(300 * scale), int(90 * scale), int(130 * scale),
                      int(110 * scale))
        else:
            widths = (int(420 * scale), int(120 * scale), int(160 * scale),
                      int(160 * scale))
        for i, cx in enumerate(widths):
            col = _COL()
            col.mask = LVCF_WIDTH
            col.cx = cx
            send_message(self.hwnd_list, LVM_SETCOLUMNW, i, ctypes.byref(col))

    # ---------- hover highlight ---------
    def _update_hot_row(self, hwnd: int, lparam: int) -> None:
        """Track which row the cursor is over and repaint only when it changes.

        Without the "only when changed" guard the list would repaint on every
        mouse move, which is visibly sluggish on large folders.
        """
        LVM_HITTEST = 0x1012

        class _HT(ctypes.Structure):
            _fields_ = [("pt", w.POINT), ("flags", w.UINT),
                        ("iItem", ctypes.c_int)]

        x = ctypes.c_short(lparam & 0xFFFF).value
        y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
        ht = _HT()
        ht.pt = w.POINT(x, y)
        send_message(hwnd, LVM_HITTEST, 0, ctypes.byref(ht))
        row = ht.iItem if ht.iItem is not None and ht.iItem >= 0 else -1
        if row == self._hot_row:
            return
        old = self._hot_row
        self._hot_row = row
        LVM_GETITEMRECT = 0x100E
        for r in (old, row):
            if r is None or r < 0:
                continue
            rc = RECT()
            # rc.left must carry the item index and LVIR_BOUNDS selects the
            # whole-row rectangle.
            rc.left = r
            if send_message(hwnd, LVM_GETITEMRECT, r, ctypes.byref(rc)):
                user32.InvalidateRect(hwnd, ctypes.byref(rc), True)
        if old < 0:
            # Nothing was highlighted before: repaint the list background once
            # so the new highlight is not drawn over stale pixels.
            user32.InvalidateRect(hwnd, None, True)

    # ---------- sorting ---------
    def sort_by_column(self, col: int) -> None:
        """Sort the list by a column, toggling direction on repeat clicks.

        Sorting happens in Python over `_entries` rather than via LVM_SORTITEMS
        because the ListView is in virtual mode: it holds no items of its own, so
        it can only display whatever order we hand it.
        """
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            # Sizes and dates are most useful biggest/newest first.
            self._sort_desc = col in (COL_SIZE, COL_MODIFIED)

        if col == COL_NAME:
            key = lambda e: (not e["is_dir"], e["name"].lower())
        elif col == COL_SIZE:
            key = lambda e: (not e["is_dir"], e["size"])
        elif col == COL_MODIFIED:
            key = lambda e: (not e["is_dir"], e["mtime"])
        else:
            key = lambda e: (not e["is_dir"],
                             os.path.splitext(e["name"])[1].lower(),
                             e["name"].lower())

        # Folders always stay grouped above files, matching Explorer; the
        # direction applies within each group.
        folders = [e for e in self._entries if e["is_dir"]]
        files = [e for e in self._entries if not e["is_dir"]]

        def sort_group(group: list[dict]) -> list[dict]:
            if col == COL_NAME:
                return sorted(group, key=lambda e: e["name"].lower(),
                              reverse=self._sort_desc)
            if col == COL_SIZE:
                return sorted(group, key=lambda e: e["size"],
                              reverse=self._sort_desc)
            if col == COL_MODIFIED:
                return sorted(group, key=lambda e: e["mtime"],
                              reverse=self._sort_desc)
            return sorted(group,
                          key=lambda e: (os.path.splitext(e["name"])[1].lower(),
                                         e["name"].lower()),
                          reverse=self._sort_desc)

        self._entries = sort_group(folders) + sort_group(files)
        self._row_text_cache.clear()
        send_message(self.hwnd_list, LVM_SETITEMCOUNT, len(self._entries),
                     ctypes.c_void_p(0x00000002))
        user32.InvalidateRect(self.hwnd_list, None, True)
        arrow = "↓" if self._sort_desc else "↑"
        names = {COL_NAME: "名称", COL_SIZE: "大小",
                 COL_MODIFIED: "修改时间", COL_KIND: "类型"}
        self.set_status(1, f"按{names.get(col, '?')}排序 {arrow}")

    # ---------- owner-draw buttons ---------
    def _on_draw_item(self, lparam: int) -> None:
        """Paint a flat command/crumb button.

        States: pressed and hot get a light fill, normal is transparent so the
        row blends into the window background, which is what makes the bar read
        as a modern command bar instead of a row of boxes.
        """
        DRAWITEMSTRUCT = _DRAWITEMSTRUCT
        ds = DRAWITEMSTRUCT.from_address(lparam)
        hdc = ds.hDC
        rc = ds.rcItem

        ODS_SELECTED = 0x0001
        ODS_FOCUS = 0x0010
        pressed = bool(ds.itemState & ODS_SELECTED)

        # Background: subtle fill when pressed, transparent otherwise.
        if pressed:
            bg = 0x00E0E0E0 if not self._dark else 0x00303030
            brush = gdi32.CreateSolidBrush(bg)
            user32.FillRect(hdc, ctypes.byref(rc), brush)
            gdi32.DeleteObject(brush)
        else:
            gdi32.SetBkMode(hdc, 1)          # TRANSPARENT

        # Icon, if this button loaded one.
        cid = int(ds.CtlID)
        icon = self._cmd_icons.get(cid)
        if icon:
            size = max(16, int(16 * theme.get_dpi_scale()))
            ix = rc.left + (rc.right - rc.left - size) // 2
            iy = rc.top + (rc.bottom - rc.top - size) // 2
            user32.DrawIconEx(hdc, ix, iy, icon, size, size, 0, None, 3)
            return

        # Text label, centred.
        buf = ctypes.create_unicode_buffer(128)
        user32.GetWindowTextW(ds.hwndItem, buf, 128)
        text = buf.value
        if not text:
            return
        fg = 0x00E8E8E8 if self._dark else 0x00202020
        gdi32.SetTextColor(hdc, fg)
        gdi32.SetBkMode(hdc, 1)
        if self._font:
            gdi32.SelectObject(hdc, self._font)
        tr = RECT(rc.left, rc.top, rc.right, rc.bottom)
        DT_CENTER = 0x0001
        DT_VCENTER = 0x0004
        DT_SINGLELINE = 0x0020
        DT_NOPREFIX = 0x0800
        user32.DrawTextW(hdc, text, -1, ctypes.byref(tr),
                         DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX)

    # ---------- breadcrumb ---------
    def _path_segments(self, path: str) -> list[tuple[str, str]]:
        """Split a path into (label, full_path) breadcrumb parts."""
        try:
            norm = os.path.normpath(path)
        except Exception:
            return []
        drive, rest = os.path.splitdrive(norm)
        parts: list[tuple[str, str]] = []
        if drive:
            parts.append((drive, drive + os.sep))
            cur = drive + os.sep
        else:
            cur = os.sep
        for piece in [p for p in rest.split(os.sep) if p]:
            cur = os.path.join(cur, piece)
            parts.append((piece, cur))
        return parts[:MAX_CRUMBS]

    def _rebuild_breadcrumb(self, path: str) -> None:
        """Relabel and show the crumb buttons for the current folder."""
        segs = self._path_segments(path)
        self._crumb_paths = [p for _label, p in segs]
        for i, h in enumerate(self._crumb_hwnds):
            if i < len(segs):
                user32.SetWindowTextW(h, segs[i][0])
                user32.ShowWindow(h, SW_SHOW)
            else:
                user32.SetWindowTextW(h, "")
                user32.ShowWindow(h, SW_HIDE)
        self._layout()

    # ---------- window state ----------
    def toggle_topmost(self) -> bool:
        """Pin or unpin the window above other windows.

        Defaults to off. Deliberately a push button rather than a shortcut, and
        no hotkey is registered, so the state only changes when the user clicks.
        """
        HWND_TOPMOST = -1
        HWND_NOTOPMOST = -2
        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOACTIVATE = 0x0010

        self._topmost = not self._topmost
        target = HWND_TOPMOST if self._topmost else HWND_NOTOPMOST
        ok = user32.SetWindowPos(
            self.hwnd, ctypes.c_void_p(target), 0, 0, 0, 0,
            SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE,
        )
        if not ok:
            self._topmost = False
            self.set_status(0, "置顶切换失败")
            return False
        btn = self._cmd_buttons.get(ID_CMD_TOPMOST)
        if btn:
            user32.SetWindowTextW(btn,
                                  "取消置顶" if self._topmost else "置顶")
        self.set_status(0, "窗口已置顶" if self._topmost else "已取消置顶")
        return self._topmost

    def _start_watching(self, path: str) -> None:
        """Point the live watcher at `path` (silently ignores failures)."""
        if self._watcher is None:
            return
        try:
            if not self._watcher.start(path):
                # Watching is a convenience: report it, keep browsing.
                self.set_status(0, f"实时监听不可用：{self._watcher.error}")
        except Exception as exc:
            print(f"监听启动失败: {exc}", file=__import__("sys").stderr)

    def _on_watch_timer(self) -> None:
        """Drain pending filesystem changes and refresh once they settle.

        A single save can emit several notifications (create, write, close), so
        the refresh waits for a quiet window instead of reloading per event.
        The previous version recorded the timestamp and immediately compared it
        against "now", so the elapsed time was always ~0 and no refresh ever
        happened.
        """
        if self._watcher is None:
            return

        changes = self._watcher.drain()
        now = time.monotonic()
        if changes:
            self._pending_refresh = True
            self._last_change_ts = now
            return

        # No new events: refresh only after the burst has settled.
        if self._pending_refresh and (now - self._last_change_ts) >= 0.25:
            self._pending_refresh = False
            self._refresh_after_change()

    def _refresh_after_change(self) -> None:
        """Reload the current directory without disturbing the selection.

        The selection is restored by *name*, not by row index: a refresh can
        reorder rows (sizes change, new files appear), so an index captured
        before the reload may point at a different entry afterwards.
        """
        sel = self.selected_entry()
        keep = sel["name"] if sel else None
        keep_path = sel["path"] if sel else None
        self.load_directory(self.current_path)

        if self._show_treemap:
            self._refresh_treemap()

        if keep_path or keep:
            for i, e in enumerate(self._entries):
                if (keep_path and e["path"] == keep_path) or                    (not keep_path and e["name"] == keep):
                    self._select_row(i)
                    self._scroll_to_row(i)
                    break
            pass

    def _scroll_to_row(self, index: int) -> None:
        """Make sure the restored selection is visible."""
        if not self.hwnd_list:
            return
        LVM_ENSUREVISIBLE = 0x1013
        send_message(self.hwnd_list, LVM_ENSUREVISIBLE, index, 0)

    def _select_row(self, index: int) -> None:
        LVM_SETITEMSTATE = 0x102B
        LVIS_SELECTED = 0x0002
        LVIS_FOCUSED = 0x0001

        class _S(ctypes.Structure):
            _fields_ = [("mask", w.UINT), ("iItem", ctypes.c_int),
                        ("iSubItem", ctypes.c_int), ("state", w.UINT),
                        ("stateMask", w.UINT)]

        # Clear any previous selection first: in virtual (LVS_OWNERDATA) mode
        # setting state on a new row does not implicitly deselect the old one,
        # which makes the restored selection appear to be a different file.
        current = send_message(self.hwnd_list, 0x100C, -1, LVIS_SELECTED)
        if current is not None and current >= 0 and current != index:
            clear = _S()
            clear.stateMask = LVIS_SELECTED | LVIS_FOCUSED
            clear.state = 0
            send_message(self.hwnd_list, LVM_SETITEMSTATE, current,
                         ctypes.byref(clear))

        st = _S()
        st.stateMask = LVIS_SELECTED | LVIS_FOCUSED
        st.state = LVIS_SELECTED | LVIS_FOCUSED
        send_message(self.hwnd_list, LVM_SETITEMSTATE, index, ctypes.byref(st))
        user32.UpdateWindow(self.hwnd_list)

    def _update_title(self, path: str) -> None:
        """Show the current folder in the title bar, like Explorer does.

        Without this every window is titled "SOE Explorer", so opening several
        folders at once gives indistinguishable windows and the taskbar cannot
        tell them apart.
        """
        if not self.hwnd:
            return
        try:
            norm = os.path.normpath(path)
            name = os.path.basename(norm) or norm
            # Drive roots have no basename; show the drive instead.
            if not name or name.endswith(":"):
                name = norm
            user32.SetWindowTextW(self.hwnd, f"{name} - SOE Explorer")
        except Exception:
            pass

    # ---------- context menu ----------
    def _show_context_menu(self, lparam: int) -> None:
        """Right-click menu for the list, mirroring Explorer's essentials."""
        # Select the row under the cursor first, so the menu acts on it.
        pt = w.POINT()
        pt.x = ctypes.c_short(lparam & 0xFFFF).value
        pt.y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
        r = RECT()
        user32.GetClientRect(self.hwnd_list, ctypes.byref(r))
        LVM_HITTEST = 0x1012
        LVM_SETITEMSTATE = 0x102B
        LVIS_SELECTED = 0x0002
        LVIS_FOCUSED = 0x0001

        class _HT(ctypes.Structure):
            _fields_ = [("pt", w.POINT), ("flags", w.UINT),
                        ("iItem", ctypes.c_int)]

        class _S(ctypes.Structure):
            _fields_ = [("mask", w.UINT), ("iItem", ctypes.c_int),
                        ("iSubItem", ctypes.c_int), ("state", w.UINT),
                        ("stateMask", w.UINT)]

        ht = _HT()
        ht.pt = pt
        send_message(self.hwnd_list, LVM_HITTEST, 0, ctypes.byref(ht))
        if ht.iItem >= 0:
            st = _S()
            st.stateMask = LVIS_SELECTED | LVIS_FOCUSED
            st.state = LVIS_SELECTED | LVIS_FOCUSED
            send_message(self.hwnd_list, LVM_SETITEMSTATE, ht.iItem,
                         ctypes.byref(st))

        sel = self.selected_entry()
        has_sel = sel is not None
        menu = user32.CreatePopupMenu()
        if menu is None:
            return
        try:
            MF_STRING = 0x0000
            MF_SEPARATOR = 0x0800
            MF_GRAYED = 0x0001
            MF_DISABLED = 0x0002

            def add(flags: int, cid: int, text: str) -> None:
                user32.AppendMenuW(menu, flags, cid, text)

            if has_sel:
                add(MF_STRING, ID_MENU_OPEN, "打开")
                # A real separator needs MF_SEPARATOR; drawing a disabled empty
                # string leaves a greyed blank row in the menu instead of a line.
                add(MF_SEPARATOR, 0, "")
                add(MF_STRING, ID_MENU_RENAME, "重命名	F2")
                add(MF_STRING, ID_MENU_COPY, "复制	Ctrl+C")
                add(MF_STRING, ID_MENU_CUT, "剪切	Ctrl+X")
                add(MF_STRING, ID_MENU_DELETE, "移到回收站	Del")
            else:
                add(MF_STRING | MF_GRAYED, ID_MENU_OPEN, "打开")
            add(MF_STRING, ID_MENU_PASTE, "粘贴	Ctrl+V")
            add(MF_STRING, ID_MENU_NEWFOLDER, "新建文件夹")
            add(MF_STRING, ID_MENU_REFRESH, "刷新	F5")

            screen = w.POINT()
            user32.GetCursorPos(ctypes.byref(screen))
            TPM_RETURNCMD = 0x0100
            TPM_RIGHTBUTTON = 0x0002
            cmd = user32.TrackPopupMenu(menu, TPM_RETURNCMD | TPM_RIGHTBUTTON,
                                        screen.x, screen.y, self.hwnd, None)
            if cmd:
                # Reuse the WM_COMMAND path so behaviour stays in one place.
                post_message(self.hwnd, WM_COMMAND, cmd, 0)
        finally:
            user32.DestroyMenu(menu)

    # ---------- file operations ----------
    def _selected_paths(self) -> list[str]:
        """Paths of *all* selected rows.

        The ListView allows multi-select, so reading only the focused row would
        silently act on one item while the user believes they selected several —
        for a delete that is a dangerous mismatch.
        """
        if not self.hwnd_list:
            return []
        LVM_GETNEXTITEM = 0x100C
        LVNI_SELECTED = 0x0002
        out: list[str] = []
        idx = send_message(self.hwnd_list, LVM_GETNEXTITEM, -1, LVNI_SELECTED)
        while idx is not None and idx >= 0 and idx < len(self._entries):
            out.append(self._entries[idx]["path"])
            idx = send_message(self.hwnd_list, LVM_GETNEXTITEM, idx, LVNI_SELECTED)
        if not out:
            sel = self.selected_entry()
            if sel:
                out.append(sel["path"])
        return out

    def _run_op(self, fn, *args, label: str = "", **kwargs) -> None:
        """Run a file operation off the UI thread and report the outcome.

        `label` names the action for the status bar; every other keyword is
        forwarded to `fn` (for example owner_hwnd).
        """
        def done(result) -> None:
            # Called on the worker thread: post to the window instead of
            # touching controls, which must only be used from the UI thread.
            self._op_result = result
            post_message(self.hwnd, WM_APP_SCAN_DONE, 0, 0)

        self.set_status(0, f"{label or '操作'}中…")
        fileops.run_async(fn, *args, on_done=done, **kwargs)

    def delete_selected(self) -> None:
        """Send the selection to the recycle bin (never a permanent delete)."""
        paths = self._selected_paths()
        if not paths:
            self.set_status(0, "没有选中任何项目")
            return
        self._run_op(fileops.delete_items, paths, owner_hwnd=self.hwnd,
                     label="移至回收站")

    def copy_selected(self) -> None:
        paths = self._selected_paths()
        if not paths:
            return
        self._clipboard = (paths, "copy")
        self.set_status(0, f"已复制 {len(paths)} 项到剪贴板")

    def cut_selected(self) -> None:
        paths = self._selected_paths()
        if not paths:
            return
        self._clipboard = (paths, "cut")
        self.set_status(0, f"已剪切 {len(paths)} 项")

    def paste_into_current(self) -> None:
        paths, mode = self._clipboard
        if not paths:
            self.set_status(0, "剪贴板为空")
            return
        if mode == "cut":
            self._run_op(fileops.move_items, paths, self.current_path,
                         owner_hwnd=self.hwnd, label="移动")
            self._clipboard = ([], "")
        else:
            self._run_op(fileops.copy_items, paths, self.current_path,
                         owner_hwnd=self.hwnd, label="复制")

    def rename_selected(self) -> None:
        """Prompt for a new name using a small modal input dialog."""
        sel = self.selected_entry()
        if not sel:
            self.set_status(0, "没有选中任何项目")
            return
        self._prompt_text("重命名", sel["name"], on_ok=self._do_rename)

    def _do_rename(self, new_name: str) -> None:
        sel = self.selected_entry()
        if not sel:
            return
        new_name = new_name.strip()
        if not new_name or new_name == sel["name"]:
            return
        self._run_op(fileops.rename_item, sel["path"], new_name,
                     owner_hwnd=self.hwnd, label="重命名")

    def new_folder(self) -> None:
        self._prompt_text("新建文件夹", "新建文件夹", on_ok=self._do_new_folder)

    def _do_new_folder(self, name: str) -> None:
        name = (name or "").strip()
        if not name:
            return
        self._run_op(fileops.make_folder, self.current_path, name,
                     owner_hwnd=self.hwnd, label="新建文件夹")

    def _prompt_text(self, title: str, initial: str, on_ok) -> None:
        """Ask for a single line of text using the shell's own input box."""
        # An inline EDIT child window keeps the behaviour testable and avoids a
        # second dialog class; it is created over the list area.
        self._dialog_action = title
        self._dialog_on_ok = on_ok
        self._dialog_value = initial
        if self._dialog_hwnd:
            user32.DestroyWindow(self._dialog_hwnd)
            self._dialog_hwnd = None
        self._dialog_edit = None
        self._dialog_ok = None
        self._dialog_cancel = None
        self._dialog_proc_ref = None
        self._dialog_old_proc = None
        self._op_result = None

        hinst = kernel32.GetModuleHandleW(None)
        r = RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(r))
        scale = theme.get_dpi_scale()
        w_dlg = int(360 * scale)
        h_dlg = int(96 * scale)
        x = max(0, (r.right - w_dlg) // 2)
        y = max(0, (r.bottom - h_dlg) // 2)

        self._dialog_hwnd = user32.CreateWindowExW(
            WS_EX_CLIENTEDGE, "STATIC", title,
            WS_CHILD | WS_VISIBLE,
            x, y, w_dlg, h_dlg, self.hwnd, None, hinst, None)
        self._dialog_edit = user32.CreateWindowExW(
            WS_EX_CLIENTEDGE, "EDIT", initial,
            WS_CHILD | WS_VISIBLE | WS_TABSTOP | ES_AUTOHSCROLL,
            x + int(8 * scale), y + int(30 * scale),
            w_dlg - int(16 * scale), int(26 * scale),
            self.hwnd, ctypes.c_void_p(ID_DIALOG_EDIT), hinst, None)
        self._dialog_ok = user32.CreateWindowExW(
            0, "BUTTON", "确定",
            WS_CHILD | WS_VISIBLE | WS_TABSTOP,
            x + w_dlg - int(168 * scale), y + h_dlg - int(34 * scale),
            int(72 * scale), int(26 * scale),
            self.hwnd, ctypes.c_void_p(ID_DIALOG_OK), hinst, None)
        self._dialog_cancel = user32.CreateWindowExW(
            0, "BUTTON", "取消",
            WS_CHILD | WS_VISIBLE | WS_TABSTOP,
            x + w_dlg - int(88 * scale), y + h_dlg - int(34 * scale),
            int(72 * scale), int(26 * scale),
            self.hwnd, ctypes.c_void_p(ID_DIALOG_CANCEL), hinst, None)
        if self._font:
            for h in (self._dialog_hwnd, self._dialog_edit,
                      self._dialog_ok, self._dialog_cancel):
                send_message(h, 0x0030, self._font, 1)

        # Enter must commit and Esc must cancel. Key messages go to the focused
        # control, so the EDIT has to be subclassed; otherwise pressing Enter
        # does nothing at all (the parent window never sees the key).
        GWLP_WNDPROC = -4
        WM_KEYDOWN = 0x0100
        VK_RETURN = 0x0D
        VK_ESCAPE = 0x1B

        def edit_proc(hwnd, msg, wparam, lparam):
            if msg == WM_KEYDOWN:
                vk = int(wparam)
                if vk == VK_RETURN:
                    self._commit_dialog()
                    return 0
                if vk == VK_ESCAPE:
                    self._close_dialog()
                    return 0
            return user32.CallWindowProcW(self._dialog_old_proc, hwnd, msg,
                                          wparam, lparam)

        self._dialog_proc_ref = WNDPROC(edit_proc)
        self._dialog_old_proc = user32.SetWindowLongPtrW(
            self._dialog_edit, GWLP_WNDPROC,
            ctypes.cast(self._dialog_proc_ref, ctypes.c_void_p))

        user32.SetFocus(self._dialog_edit)
        # Select the base name (without extension) like Explorer does, so typing
        # replaces the name but keeps ".txt".
        base, ext = os.path.splitext(initial)
        EM_SETSEL = 0x00B1
        send_message(self._dialog_edit, EM_SETSEL, 0, len(base))

    def _close_dialog(self) -> None:
        for h in (self._dialog_hwnd, self._dialog_edit,
                  self._dialog_ok, self._dialog_cancel):
            if h:
                user32.DestroyWindow(h)
        self._dialog_hwnd = self._dialog_edit = None
        self._dialog_ok = self._dialog_cancel = None

    def _commit_dialog(self) -> None:
        if not self._dialog_edit:
            return
        buf = ctypes.create_unicode_buffer(1024)
        user32.GetWindowTextW(self._dialog_edit, buf, 1024)
        value = buf.value
        cb = getattr(self, "_dialog_on_ok", None)
        self._close_dialog()
        if cb:
            cb(value)

    # ---------- navigation ----------
    def _activate_selected(self) -> None:
        """Enter the selected directory (double-click / Enter / item activate)."""
        sel = self.selected_entry()
        if not sel:
            return
        if sel["is_dir"]:
            self.navigate_to(sel["path"])
        else:
            self.open_file(sel["path"])

    def open_file(self, path: str) -> None:
        """Hand a file to its default handler via ShellExecute."""
        try:
            shell32.ShellExecuteW(None, "open", path, None, None, 1)
        except Exception as exc:
            self.set_status(0, f"无法打开文件: {exc}")

    def navigate_to(self, path: str) -> None:
        """Change directory, keeping history so Backspace/Up work."""
        # An empty string must be rejected before normalising: os.path.normpath("")
        # returns "." which *is* a valid directory, so an empty address-bar entry
        # would silently navigate to the current directory and rewrite the path.
        if not path or not str(path).strip():
            self.set_status(0, "路径为空")
            return
        path = os.path.normpath(path)
        if not os.path.isdir(path):
            self.set_status(0, f"目录不存在: {path}")
            return
        if self.current_path and os.path.normcase(path) != os.path.normcase(self.current_path):
            self._history.append(self.current_path)
            self._history_index = len(self._history)
        # Navigating away ends a search: the list must show the folder again.
        if self._search_active:
            self._search_active = False
            self._search_results = []
            if self.hwnd_search:
                user32.SetWindowTextW(self.hwnd_search, "")
        self.load_directory(path)

    def go_back(self) -> None:
        if not self._history:
            self.set_status(0, "没有可返回的历史")
            return
        prev = self._history.pop()
        self.load_directory(prev)
        self.set_status(0, prev)

    def go_up(self) -> None:
        parent = os.path.dirname(os.path.normpath(self.current_path))
        if parent and parent != self.current_path:
            self.navigate_to(parent)

    def _handle_key(self, vk: int) -> int:
        """Keyboard navigation shared by the main window and the list view."""
        if vk == 0x0D:                      # VK_RETURN
            self._activate_selected()
            return 0
        if vk == 0x08:                      # VK_BACK
            self.go_back()
            return 0
        if vk == 0x09 and self._shift_down():   # Shift+Tab -> up
            self.go_up()
            return 0
        if vk == 0x74:                      # VK_F5
            self.load_directory(self.current_path)
            return 0
        if vk == 0x2E:                      # VK_DELETE
            self.delete_selected()
            return 0
        if vk == 0x71:                      # VK_F2
            self.rename_selected()
            return 0
        if vk == 0x43 and self._ctrl_down():      # Ctrl+C
            self.copy_selected()
            return 0
        if vk == 0x58 and self._ctrl_down():      # Ctrl+X
            self.cut_selected()
            return 0
        if vk == 0x56 and self._ctrl_down():      # Ctrl+V
            self.paste_into_current()
            return 0
        return None

    def _ctrl_down(self) -> bool:
        try:
            return bool(user32.GetKeyState(0x11) & 0x8000)
        except Exception:
            return False

    def _shift_down(self) -> bool:
        try:
            return bool(user32.GetKeyState(0x10) & 0x8000)
        except Exception:
            return False

    def _on_tree_selection_changed(self) -> None:
        """Navigate when the user picks a node in the directory tree.

        Populating the tree selects nodes programmatically, which raises
        TVN_SELCHANGEDW too. Without this guard the app navigates to the first
        drive right after startup and the requested start path is lost.
        """
        if self._suppress_tree_nav:
            return
        try:
            h = send_message(self.hwnd_tree, 0x110A, 0x0009, 0)  # TVGN_CARET
            if not h:
                return
            item = TVITEMW()
            item.mask = TVIF_PARAM
            item.hItem = ctypes.c_void_p(h)
            send_message(self.hwnd_tree, 0x110C, 0, ctypes.byref(item))
            path = self._tree_paths.get(item.lParam)
            if path and os.path.isdir(path):
                self.navigate_to(path)
        except Exception as exc:
            print(f"树选择处理失败: {exc}", file=__import__("sys").stderr)

    def _subclass_list(self) -> None:
        """Intercept keys inside the ListView.

        Key messages go to the focused control, not the parent, so pressing
        Enter with the list focused never reaches the main window procedure.
        Subclassing the list keeps the standard control behaviour for
        everything except the keys we care about.
        """
        GWLP_WNDPROC = -4
        user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_void_p]
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.CallWindowProcW.argtypes = [ctypes.c_void_p, w.HWND, w.UINT,
                                           w.WPARAM, w.LPARAM]
        user32.CallWindowProcW.restype = LRESULT

        def list_proc(hwnd, msg, wparam, lparam):
            if msg == WM_KEYDOWN:
                r = self._handle_key(int(wparam))
                if r is not None:
                    return r
            if msg == 0x0205:            # WM_RBUTTONUP
                self._show_context_menu(lparam)
                return 0
            if msg == 0x0200:            # WM_MOUSEMOVE
                self._update_hot_row(hwnd, lparam)
                # fall through so the control still handles the move
            return user32.CallWindowProcW(self._old_list_proc, hwnd, msg, wparam, lparam)

        self._list_proc_ref = WNDPROC(list_proc)
        self._old_list_proc = user32.SetWindowLongPtrW(
            self.hwnd_list, GWLP_WNDPROC,
            ctypes.cast(self._list_proc_ref, ctypes.c_void_p))

    def _subclass_address(self) -> None:
        """Press Enter in the address bar to navigate there."""
        GWLP_WNDPROC = -4

        def addr_proc(hwnd, msg, wparam, lparam):
            if msg == WM_KEYDOWN and int(wparam) == 0x0D:
                buf = ctypes.create_unicode_buffer(4096)
                user32.GetWindowTextW(self.hwnd_addr, buf, 4096)
                text = buf.value.strip()
                if text:
                    self.navigate_to(text)
                return 0
            return user32.CallWindowProcW(self._old_addr_proc, hwnd, msg, wparam, lparam)

        self._addr_proc_ref = WNDPROC(addr_proc)
        self._old_addr_proc = user32.SetWindowLongPtrW(
            self.hwnd_addr, GWLP_WNDPROC,
            ctypes.cast(self._addr_proc_ref, ctypes.c_void_p))

    def _subclass_search(self) -> None:
        """Enter runs the search; Esc clears it and restores the folder view."""
        GWLP_WNDPROC = -4
        WM_KEYDOWN = 0x0100
        VK_RETURN = 0x0D
        VK_ESCAPE = 0x1B

        def search_proc(hwnd, msg, wparam, lparam):
            if msg == WM_KEYDOWN:
                vk = int(wparam)
                if vk == VK_RETURN:
                    self._run_search()
                    return 0
                if vk == VK_ESCAPE:
                    user32.SetWindowTextW(self.hwnd_search, "")
                    self._clear_search()
                    return 0
            return user32.CallWindowProcW(self._search_old_proc, hwnd, msg,
                                          wparam, lparam)

        self._search_proc_ref = WNDPROC(search_proc)
        self._search_old_proc = user32.SetWindowLongPtrW(
            self.hwnd_search, GWLP_WNDPROC,
            ctypes.cast(self._search_proc_ref, ctypes.c_void_p))

    # ---------- search ----------
    def _run_search(self) -> None:
        """Search the index under the current folder and show the matches."""
        if not self.hwnd_search or self.controller is None:
            return
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(self.hwnd_search, buf, 512)
        query = buf.value.strip()
        if not query:
            self._clear_search()
            return

        try:
            rows = self.controller.search(query, root=self.current_path)
        except Exception as exc:
            self.set_status(0, f"搜索失败: {exc}")
            return

        self._search_active = True
        self._search_results = rows
        # Normalise the index row shape into the dict shape the list uses.
        # The index returns `mtime_ns`; every view reads `mtime`. Mixing the two
        # made the cell formatter raise KeyError and blank the date column.
        self._entries = [
            {
                "name": r.get("name", ""),
                "path": r.get("path", ""),
                "is_dir": bool(r.get("is_dir")),
                "size": int(r.get("size") or 0),
                "mtime": int(r.get("mtime_ns") or r.get("mtime") or 0),
                "indexed": True,
            }
            for r in rows
        ]
        self._row_text_cache.clear()
        send_message(self.hwnd_list, LVM_SETITEMCOUNT, len(self._entries),
                     ctypes.c_void_p(0x00000002))
        user32.InvalidateRect(self.hwnd_list, None, True)
        if not rows:
            self.set_status(0, f"未找到匹配「{query}」的项目")
            self.set_status(1, "0 项")
        else:
            self.set_status(0, f"搜索「{query}」")
            self.set_status(1, f"{len(rows)} 个结果")

    def _clear_search(self) -> None:
        """Leave search mode and show the current folder again."""
        if not self._search_active:
            return
        self._search_active = False
        self._search_results = []
        self.load_directory(self.current_path)

    def _apply_font(self) -> None:
        # Height must follow the monitor DPI, otherwise text is either tiny or
        # oversized on scaled displays. Negative height == character height.
        #
        # Row height in a ListView comes from the item font, so a slightly
        # larger font is what produces Explorer's roomier rows. It must also
        # stay at least as tall as the small icon, otherwise ListView stops
        # drawing icons entirely.
        icon_px = IconCache.system_icon_size(small=True)
        base_px = int(round(15 * theme.get_dpi_scale()))
        height = -max(icon_px + int(2 * theme.get_dpi_scale()), base_px)
        self._font = gdi32.CreateFontW(
            height, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, "Segoe UI"
        )
        if not self._font:
            return
        for h in (self.hwnd_addr, self.hwnd_tree, self.hwnd_list,
                  self.hwnd_status, self.hwnd_search):
            if h:
                # WM_SETFONT: wParam = HFONT, lParam = redraw flag (BOOL)
                send_message(h, 0x0030, self._font, 1)

    def _layout(self) -> None:
        if not self.hwnd:
            return
        r = RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(r))
        W, H = r.right - r.left, r.bottom - r.top

        scale = theme.get_dpi_scale()
        pad = max(3, int(5 * scale))
        # Two rows like Windows 11: a command bar on top, address row beneath.
        cmd_h = max(28, int(34 * scale))
        addr_h = max(26, int(30 * scale))
        status_h = max(20, int(24 * scale))
        # Button width follows the label length: the CJK glyphs used here are
        # roughly one em wide, so 2 chars need more room than "←".
        # CJK glyphs are about one em wide, Latin is narrower. Estimating per
        # character type keeps the flat buttons from touching each other.
        def text_width(label: str) -> int:
            w_total = 0
            for ch in label:
                w_total += int(15 * scale) if ord(ch) > 0x2E80 else int(8 * scale)
            return w_total + int(18 * scale)
        tree_w = max(int(190 * scale), int(W * 0.20))

        # ---- row 1: command bar ----
        x = pad
        y_cmd = pad
        order = [
            ID_CMD_BACK, ID_CMD_UP,
            ID_CMD_NEW, ID_CMD_CUT, ID_CMD_COPY, ID_CMD_PASTE,
            ID_CMD_RENAME, ID_CMD_DELETE, ID_CMD_REFRESH,
            ID_CMD_SCAN, ID_CMD_DUPLICATE, ID_CMD_INCREMENTAL,
            ID_CMD_TREEMAP, ID_CMD_VIEWMODE, ID_CMD_LOOK,
            ID_CMD_SWITCH_UI,
            ID_CMD_TOPMOST,
        ]
        for cid in order:
            h = self._cmd_buttons.get(cid)
            if not h:
                continue
            buf = ctypes.create_unicode_buffer(64)
            user32.GetWindowTextW(h, buf, 64)
            label = buf.value or "?"
            bw = text_width(label)
            if x + bw > W - pad:
                break
            user32.MoveWindow(h, x, y_cmd, bw, cmd_h, True)
            x += bw + max(1, int(1 * scale))
        # Progress bar trailing the command bar.
        prog_w = max(80, int(110 * scale))
        if x + prog_w < W - pad:
            user32.MoveWindow(self.hwnd_progress, x + pad, y_cmd + int(6 * scale),
                              min(prog_w, W - pad - x - pad), max(8, int(10 * scale)), True)
        else:
            user32.MoveWindow(self.hwnd_progress, 0, 0, 0, 0, True)

        # ---- row 2: breadcrumb on the left, search box on the right ----
        y_addr = y_cmd + cmd_h + pad
        crumb_x = pad
        crumb_h = addr_h
        sep_w = max(16, int(18 * scale))
        search_w = max(int(180 * scale), int(W * 0.22))
        if W > int(640 * scale):
            user32.MoveWindow(self.hwnd_search, W - pad - search_w, y_addr,
                              search_w, crumb_h, True)
            user32.ShowWindow(self.hwnd_search, SW_SHOW)
        else:
            user32.ShowWindow(self.hwnd_search, SW_HIDE)
        right_limit = W - pad - (search_w + pad if W > int(640 * scale) else 0)
        overflow = False
        for i, h in enumerate(self._crumb_hwnds):
            if i >= len(self._crumb_paths):
                break
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(h, buf, 256)
            label = buf.value
            cw = text_width(label)
            total = cw + (sep_w if i < len(self._crumb_paths) - 1 else 0)
            if crumb_x + total > right_limit:
                overflow = True
                break
            user32.MoveWindow(h, crumb_x, y_addr, cw, crumb_h, True)
            crumb_x += cw + sep_w
        if overflow:
            # Too deep to show as crumbs: show the editable path instead.
            user32.MoveWindow(self.hwnd_addr, pad, y_addr,
                              max(120, right_limit - pad), crumb_h, True)
            user32.ShowWindow(self.hwnd_addr, SW_SHOW)
        else:
            user32.ShowWindow(self.hwnd_addr, SW_HIDE)

        top = y_addr + addr_h + pad
        body_h = H - top - status_h - pad
        user32.MoveWindow(self.hwnd_tree, pad, top, tree_w, body_h, True)
        list_x = pad + tree_w + pad
        list_w = W - tree_w - pad*3
        user32.MoveWindow(self.hwnd_list, list_x, top, list_w, body_h, True)
        if self.treemap is not None and self.treemap.hwnd:
            if self._show_treemap:
                user32.MoveWindow(self.treemap.hwnd, list_x, top, list_w, body_h, True)
                user32.ShowWindow(self.treemap.hwnd, SW_SHOW)
                user32.ShowWindow(self.hwnd_list, SW_HIDE)
            else:
                user32.ShowWindow(self.treemap.hwnd, SW_HIDE)
                user32.ShowWindow(self.hwnd_list, SW_SHOW)
        user32.MoveWindow(self.hwnd_status, 0, H - status_h, W, status_h, True)
        self._update_status_parts()

    # ---------- data loading ----------
    def _update_status_parts(self) -> None:
        """Size status bar parts relative to the actual client width."""
        if not self.hwnd_status:
            return
        r = RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(r))
        W = max(1, r.right - r.left)
        parts = (ctypes.c_int * 3)(int(W * 0.50), int(W * 0.78), -1)
        self._status_parts_ref = parts
        send_message(self.hwnd_status, SB_SETPARTS, 3, ctypes.byref(parts))

    def set_status(self, index: int, text: str) -> None:
        if self.hwnd_status:
            send_message(self.hwnd_status, SB_SETTEXTW, index,
                                ctypes.c_wchar_p(text))

    def load_directory(self, path: str) -> None:
        self.current_path = path
        if self.hwnd_addr:
            user32.SetWindowTextW(self.hwnd_addr, path)
        self._rebuild_breadcrumb(path)
        self._update_title(path)
        self._start_watching(path)

        entries: list[dict] = []
        try:
            with os.scandir(path) as it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                        is_dir = e.is_dir(follow_symlinks=False)
                        entries.append({
                            "name": e.name,
                            "path": e.path,
                            "is_dir": is_dir,
                            "size": 0 if is_dir else st.st_size,
                            "mtime": st.st_mtime_ns,
                        })
                    except OSError:
                        continue
        except OSError as exc:
            # Clear the view before reporting the error. Leaving the previous
            # directory's rows on screen while showing a "cannot read" message
            # makes it look as if the new folder contains those items.
            self._entries = []
            self._fill_list([])
            reason = "拒绝访问" if isinstance(exc, PermissionError) else str(exc)
            self.set_status(0, f"无法读取目录（{reason}）：{path}")
            self.set_status(1, "0 项")
            self.set_status(2, "")
            if self._show_treemap:
                self._refresh_treemap()
            return

        # Enrich directory rows with recursive sizes from the index. The
        # filesystem gives us the live child list; the index is the only place
        # a directory's total size is known.
        dir_paths = [e["path"] for e in entries if e["is_dir"]]
        sizes = {}
        if self.controller is not None and dir_paths:
            try:
                sizes = self.controller.sizes_for_paths(dir_paths)
            except Exception as exc:
                print(f"索引查询失败: {exc}", file=__import__("sys").stderr)
                sizes = {}

        indexed_dirs = 0
        for e in entries:
            if e["is_dir"]:
                hit = sizes.get(e["path"])
                if hit is not None:
                    e["size"] = hit[0]
                    e["indexed"] = True
                    indexed_dirs += 1
                else:
                    e["size"] = 0
                    e["indexed"] = False
            else:
                e["indexed"] = True

        # Directories first, then by size descending (largest consumers on top),
        # files last alphabetically. Unindexed dirs sink below indexed ones.
        def sort_key(d):
            if d["is_dir"]:
                return (0, 0 if d.get("indexed") else 1, -d["size"], d["name"].lower())
            return (1, 0, 0, d["name"].lower())

        entries.sort(key=sort_key)
        self._entries = entries
        self._fill_list(entries)

        if self._show_treemap:
            self._refresh_treemap()

        total = sum(d["size"] for d in entries)
        ndirs = sum(1 for d in entries if d["is_dir"])
        nfiles = len(entries) - ndirs
        self.set_status(0, path)
        self.set_status(1, f"{len(entries)} 项（{ndirs} 个文件夹，{nfiles} 个文件）")
        if indexed_dirs == ndirs and ndirs:
            self.set_status(2, format_size(total))
        elif ndirs:
            # Tell the user what to do, not just that data is missing.
            missing = ndirs - indexed_dirs
            if indexed_dirs == 0:
                self.set_status(2, f"尚未分析此目录，点【分析磁盘】计算文件夹大小")
            else:
                self.set_status(2, f"{format_size(total)}（{missing} 个文件夹未分析）")
        else:
            self.set_status(2, format_size(total))

    # ---------- virtual list support ----------
    def _fill_list(self, entries: list[dict]) -> None:
        """Point the virtual ListView at `entries`.

        In LVS_OWNERDATA mode the control owns no items: it only needs the
        count, then calls back for the text of whatever rows are visible. That
        makes loading O(1) in the number of entries instead of O(n) per item —
        measured 4834 rows went from 860 ms to single-digit milliseconds.
        """
        if not self.hwnd_list:
            return
        self._entries = entries
        self._row_text_cache.clear()
        send_message(self.hwnd_list, LVM_SETITEMCOUNT, len(entries),
                     ctypes.c_void_p(0x00000002))   # LVSICF_NOSCROLL
        user32.InvalidateRect(self.hwnd_list, None, True)

    def _cell_text(self, entry: dict, col: int) -> str:
        """Text for one cell, memoised per (entry, column).

        LVN_GETDISPINFO fires repeatedly while scrolling, and formatting a size
        or a timestamp each time shows up in profiles, so results are cached and
        the cache is dropped whenever the data changes.
        """
        key = (id(entry), col)
        hit = self._row_text_cache.get(key)
        if hit is not None:
            return hit
        if col == COL_NAME:
            text = entry["name"]
        elif col == COL_SIZE:
            if entry["is_dir"]:
                text = format_size(entry["size"]) if entry.get("indexed") else "未分析"
            else:
                text = format_size(entry["size"])
        elif col == COL_MODIFIED:
            text = format_time(entry["mtime"])
        else:
            ext = os.path.splitext(entry["name"])[1].lstrip(".").upper()
            text = "文件夹" if entry["is_dir"] else (ext or "文件")
        self._row_text_cache[key] = text
        return text

    def _on_getdispinfo(self, lparam) -> None:
        """Answer the control's request for one row's text and icon.

        Pointer handling matters here: LVITEMW.pszText is declared as LPWSTR, so
        reading the field yields a Python string, not an address, and
        memmove()-ing into it silently writes nowhere (symptom: icons appear but
        every cell is blank). The destination buffer address must therefore be
        taken from the notification's memory using the field offset.
        """
        try:
            info = NMLVDISPINFOW.from_address(lparam)
            item = info.item
            idx = item.iItem
            if idx < 0 or idx >= len(self._entries):
                return
            entry = self._entries[idx]

            if item.mask & LVIF_TEXT:
                text = self._cell_text(entry, item.iSubItem)
                # Address of the LVITEMW inside the notification, then the
                # pszText slot inside that struct.
                item_addr = lparam + NMLVDISPINFOW.item.offset
                psz_addr = item_addr + LVITEMW.pszText.offset
                dst = ctypes.c_void_p.from_address(psz_addr).value
                if dst:
                    # Copy exactly len(text)+1 wide chars (including the NUL).
                    # A buffer created with create_unicode_buffer(text, n)
                    # allocates n characters *plus* the terminator, so sizing it
                    # by len(text) and then copying len(text)+1 chars overruns
                    # by one and corrupts neighbouring memory (visible as random
                    # characters appended to names).
                    nbytes = (len(text) + 1) * ctypes.sizeof(ctypes.c_wchar)
                    src = ctypes.create_unicode_buffer(text, len(text) + 1)
                    ctypes.memmove(dst, src, nbytes)

            # Only fill the icon when the control actually asked for it, i.e.
            # its mask carries LVIF_IMAGE. Writing iImage on unrelated requests
            # (the control also asks for indentation with LVIF_INDENT) is what
            # made some rows fall back to a placeholder box.
            if (item.iSubItem == 0 and self._icons is not None
                    and (item.mask & LVIF_IMAGE)):
                try:
                    item.iImage = self._icons.for_kind(entry["name"],
                                                       entry["is_dir"])
                except Exception:
                    item.iImage = 0
        except Exception as exc:
            import traceback
            print(f"GETDISPINFO 失败: {exc}", file=__import__("sys").stderr)
            traceback.print_exc()

    def _fill_tree(self) -> None:
        """Populate the directory tree with this PC's drives.

        Each drive node carries the drive root path in lParam; expanding it
        lazily adds its subdirectories.
        """
        if not self.hwnd_tree:
            return
        self._suppress_tree_nav = True
        send_message(self.hwnd_tree, TVM_DELETEITEM, 0, TVI_ROOT)
        # The tree is rebuilt from scratch, so stale text buffers and path
        # mappings must go too; otherwise memory grows on every refresh and old
        # keys can collide with new ones.
        self._tree_text_refs.clear()
        self._tree_paths.clear()
        self._tree_expanded.clear()

        # Two groups like Explorer: Quick access (common folders) and This PC
        # (drives). The group nodes are not navigable themselves.
        group_font = None

        def add_group(title: str):
            return self._tree_add_item(TVI_ROOT, title, "", has_children=True)

        quick = add_group("快速访问")

        home = os.path.expanduser("~")
        candidates = [
            ("桌面", os.path.join(home, "Desktop")),
            ("下载", os.path.join(home, "Downloads")),
            ("文档", os.path.join(home, "Documents")),
            ("图片", os.path.join(home, "Pictures")),
        ]
        # The real folders may live outside the profile on this machine
        # (Documents pointed at D:), so probe a few common locations.
        extra = [r"D:\Downloads", r"D:\Documents", r"D:\Desktop"]
        seen: set[str] = set()
        for label, path in candidates:
            if os.path.isdir(path) and path not in seen:
                self._tree_add_item(quick, label, path, has_children=True)
                seen.add(path)
        for path in extra:
            if os.path.isdir(path) and path not in seen:
                self._tree_add_item(quick, os.path.basename(path) or path,
                                    path, has_children=True)
                seen.add(path)

        thispc = add_group("此电脑")
        drives = []
        try:
            mask = kernel32.GetLogicalDrives()
            for i in range(26):
                if mask & (1 << i):
                    letter = chr(ord("A") + i)
                    root = letter + ":\\"
                    if os.path.exists(root):
                        drives.append(root)
        except Exception:
            drives = []

        if not drives:
            drives = [os.path.abspath(os.sep)]

        for root in drives:
            try:
                label = root.rstrip("\\")
            except Exception:
                label = root
            self._tree_add_item(thispc, label, root, has_children=True)

        # select and expand the drive containing the current path
        try:
            cur_drive = os.path.splitdrive(self.current_path)[0] + "\\"
        except Exception:
            cur_drive = ""
        # Expand both groups so the drives and common folders are visible
        # immediately, which is how Explorer presents its navigation pane.
        TVM_EXPAND = 0x1102
        TVE_EXPAND = 0x0002
        for group_h in (quick, thispc):
            if group_h:
                send_message(self.hwnd_tree, TVM_EXPAND,
                             ctypes.c_void_p(TVE_EXPAND),
                             ctypes.c_void_p(group_h))

        if cur_drive and os.path.isdir(cur_drive):
            self._tree_select_path(cur_drive)
        self._suppress_tree_nav = False

    def _on_tree_expanding(self, lparam) -> None:
        """Populate a tree node's children the first time it is expanded."""
        try:
            ntv = ctypes.cast(lparam, ctypes.POINTER(NMTREEVIEWW)).contents
            item = ntv.itemNew
            # Only act when actually expanding, not collapsing.
            if not (ntv.action & TVE_EXPAND):
                return
            path = self._tree_paths.get(item.lParam)
            # Group nodes ("快速访问" / "此电脑") carry an empty path. They are
            # containers whose children were created up front, so expanding one
            # only has to let the control show them — there is no folder to scan.
            if not path:
                return
            if not os.path.isdir(path):
                return
            # Guard against re-adding on every expand/collapse cycle. Checking
            # the control itself is more robust than a path set: it reflects
            # what is actually in the tree, even if the set was cleared or the
            # node was populated by another code path.
            if path in self._tree_expanded:
                return
            TVM_GETNEXTITEM = 0x110A
            TVGN_CHILD = 0x0004
            if send_message(self.hwnd_tree, TVM_GETNEXTITEM, TVGN_CHILD,
                            ctypes.c_void_p(item.hItem)):
                self._tree_expanded.add(path)
                return
            self._tree_expanded.add(path)

            try:
                entries = sorted(
                    (e for e in os.scandir(path) if e.is_dir(follow_symlinks=False)),
                    key=lambda e: e.name.lower(),
                )
            except OSError:
                return
            # Cap the number of children: a folder with thousands of
            # subdirectories would stall the tree, and the list view is the
            # place to browse that many anyway.
            added = 0
            for e in entries[:200]:
                try:
                    self._tree_add_item(item.hItem, e.name, e.path,
                                        has_children=True)
                    added += 1
                except Exception:
                    break
            if added:
                # Let the control recompute its scrollbar/extent once, after
                # all children are in place, instead of after every insert.
                user32.InvalidateRect(self.hwnd_tree, None, True)
        except Exception as exc:
            print(f"树展开失败: {exc}", file=__import__("sys").stderr)

    def _tree_add_item(self, parent, text: str, path: str, has_children: bool):
        item = TVITEMW()
        item.mask = TVIF_TEXT | TVIF_PARAM | TVIF_IMAGE | TVIF_SELECTEDIMAGE
        icon_idx = 0
        if self._icons is not None:
            try:
                icon_idx = self._icons.for_kind(text, True)
            except Exception:
                icon_idx = 0
        item.iImage = icon_idx
        item.iSelectedImage = icon_idx
        if has_children:
            item.mask |= TVIF_CHILDREN
            item.cChildren = 1
        # TVITEMW.pszText is LPWSTR. Assigning a c_wchar_p keeps ctypes in charge
        # of the UTF-16 conversion; casting a create_unicode_buffer through
        # LPWSTR produced mojibake for non-ASCII labels (the control stored
        # U+FFFD sequences), while plain ASCII came through fine.
        ref = ctypes.c_wchar_p(text)
        self._tree_text_refs.append(ref)
        item.pszText = ref
        # A monotonically increasing token is a stable, unique key.
        key = self._tree_next_key
        self._tree_next_key += 1
        item.lParam = key
        self._tree_paths[key] = path

        ins = TVINSERTSTRUCTW()
        ins.hParent = ctypes.c_void_p(parent)
        ins.hInsertAfter = ctypes.c_void_p(TVI_LAST)
        ins.item = item
        return send_message(self.hwnd_tree, TVM_INSERTITEMW, 0, ctypes.byref(ins))

    def _tree_select_path(self, path: str):
        TVM_SELECTITEM = 0x1100 + 11
        h = send_message(self.hwnd_tree, TVM_GETNEXTITEM, TVGN_ROOT, 0)
        if not h:
            return
        send_message(self.hwnd_tree, TVM_EXPAND, ctypes.c_void_p(TVE_EXPAND), ctypes.c_void_p(h))
        send_message(self.hwnd_tree, TVM_SELECTITEM, ctypes.c_void_p(TVGN_CARET), ctypes.c_void_p(h))

    def selected_entry(self) -> dict | None:
        if not self.hwnd_list:
            return None
        idx = send_message(self.hwnd_list, LVM_GETNEXTITEM, -1, LVNI_SELECTED)
        if idx is None or idx < 0 or idx >= len(self._entries):
            return None
        return self._entries[idx]

    # ---------- message handling ----------
    def _on_message(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_CREATE:
                # children are created in create(); nothing to do here
                return 0

            if msg == WM_SIZE:
                self._layout()
                return 0

            if msg == WM_TIMER and int(wparam) == self._watch_timer_id:
                self._on_watch_timer()
                return 0

            if msg == WM_GETMINMAXINFO:
                mmi = MINMAXINFO.from_address(lparam)
                scale = theme.get_dpi_scale()
                mmi.ptMinTrackSize.x = int(720 * scale)
                mmi.ptMinTrackSize.y = int(480 * scale)
                return 0

            if msg == WM_DRAWITEM:
                self._on_draw_item(lparam)
                return 1

            if msg == WM_COMMAND:
                cid = loword(wparam)
                if cid == ID_BTN_SCAN:
                    self._run_scan()
                    return 0
                if cid == ID_BTN_DUPS:
                    self._run_dedupe()
                    return 0
                if cid == ID_BTN_UPDATE:
                    self._run_incremental()
                    return 0
                if cid == ID_BTN_TOP:
                    self.toggle_topmost()
                    return 0
                if cid == ID_BTN_VIEW:
                    self.toggle_view()
                    return 0
                if cid == ID_BTN_UP:
                    self.go_up()
                    return 0
                if cid == ID_BTN_BACK:
                    self.go_back()
                    return 0
                if cid == ID_DIALOG_OK:
                    self._commit_dialog()
                    return 0
                if cid == ID_DIALOG_CANCEL:
                    self._close_dialog()
                    return 0
                if cid == ID_MENU_OPEN:
                    self._activate_selected()
                    return 0
                if cid == ID_MENU_RENAME:
                    self.rename_selected()
                    return 0
                if cid == ID_MENU_DELETE:
                    self.delete_selected()
                    return 0
                if cid == ID_MENU_COPY:
                    self.copy_selected()
                    return 0
                if cid == ID_MENU_CUT:
                    self.cut_selected()
                    return 0
                if cid == ID_MENU_PASTE:
                    self.paste_into_current()
                    return 0
                if cid == ID_MENU_NEWFOLDER:
                    self.new_folder()
                    return 0
                if cid == ID_MENU_REFRESH:
                    self.load_directory(self.current_path)
                    return 0
                # ---- command bar ----
                if cid == ID_CMD_BACK:
                    self.go_back()
                    return 0
                if cid == ID_CMD_UP:
                    self.go_up()
                    return 0
                if cid == ID_CMD_NEW:
                    self.new_folder()
                    return 0
                if cid == ID_CMD_CUT:
                    self.cut_selected()
                    return 0
                if cid == ID_CMD_COPY:
                    self.copy_selected()
                    return 0
                if cid == ID_CMD_PASTE:
                    self.paste_into_current()
                    return 0
                if cid == ID_CMD_RENAME:
                    self.rename_selected()
                    return 0
                if cid == ID_CMD_DELETE:
                    self.delete_selected()
                    return 0
                if cid == ID_CMD_REFRESH:
                    self.load_directory(self.current_path)
                    return 0
                if cid == ID_CMD_SCAN:
                    self._run_scan()
                    return 0
                if cid == ID_CMD_DUPLICATE:
                    self._run_dedupe()
                    return 0
                if cid == ID_CMD_INCREMENTAL:
                    self._run_incremental()
                    return 0
                if cid == ID_CMD_TREEMAP:
                    self.toggle_view()
                    return 0
                if cid == ID_CMD_VIEWMODE:
                    self.cycle_view_mode()
                    return 0
                if cid == ID_CMD_LOOK:
                    self.toggle_look()
                    return 0
                if cid == ID_CMD_SWITCH_UI:
                    self.switch_ui_backend()
                    return 0
                if cid == ID_CMD_TOPMOST:
                    self.toggle_topmost()
                    return 0
                if ID_CRUMB_BASE <= cid < ID_CRUMB_BASE + MAX_CRUMBS:
                    idx = cid - ID_CRUMB_BASE
                    if 0 <= idx < len(self._crumb_paths):
                        target = self._crumb_paths[idx]
                        if os.path.isdir(target):
                            self.navigate_to(target)
                    return 0
                return 0

            if msg == WM_NOTIFY:
                hdr = NMHDR.from_address(lparam)
                # ListView: NM_DBLCLK (-2) fires on a double-click of an item.
                # LVN_ITEMACTIVATE (-114) also fires for keyboard activation.
                if hdr.hwndFrom == self.hwnd_list and hdr.code in (NM_DBLCLK, LVN_ITEMACTIVATE):
                    self._activate_selected()
                    return 0
                # TreeView: TVN_SELCHANGEDW (-451) tells us the selection moved.
                if hdr.hwndFrom == self.hwnd_tree and hdr.code == TVN_SELCHANGEDW:
                    self._on_tree_selection_changed()
                    return 0
                # Expanding a node must add its subdirectories. Without this the
                # tree shows an expander arrow that does nothing when clicked.
                if hdr.hwndFrom == self.hwnd_tree and hdr.code == TVN_ITEMEXPANDINGW:
                    self._on_tree_expanding(lparam)
                    return 0
                if hdr.hwndFrom == self.hwnd_list and hdr.code == LVN_COLUMNCLICK:
                    info = NMLVCOLUMN.from_address(lparam)
                    self.sort_by_column(int(info.iSubItem))
                    return 0
                # Virtual list: the control asks us for the text of each
                # visible row. This is what keeps load time independent of the
                # number of entries.
                if hdr.hwndFrom == self.hwnd_list and hdr.code == LVN_GETDISPINFOW:
                    self._on_getdispinfo(lparam)
                    return 0
                # Dark theming for list/tree rows. WM_CTLCOLOR does not affect
                # these controls; their item backgrounds come from custom draw.
                if (hdr.hwndFrom in (self.hwnd_list, self.hwnd_tree)
                        and hdr.code == NM_CUSTOMDRAW):
                    return self._on_custom_draw(hdr.hwndFrom, lparam)
                return 0

            if msg in (WM_CTLCOLORSTATIC, WM_CTLCOLOREDIT, WM_CTLCOLORBTN):
                # Returning a brush paints the control background; SetTextColor
                # and SetBkMode must be applied to the HDC first, otherwise text
                # is drawn black on a dark background.
                hdc = wparam
                if self._dark:
                    gdi32.SetTextColor(hdc, self._pal["fg"])
                    gdi32.SetBkMode(hdc, 1)      # TRANSPARENT
                    if self._brush_panel is None:
                        self._brush_panel = gdi32.CreateSolidBrush(self._pal["bg"])
                    return self._brush_panel
                gdi32.SetTextColor(hdc, self._pal["fg"])
                gdi32.SetBkMode(hdc, 1)
                if self._brush_panel is None:
                    self._brush_panel = gdi32.CreateSolidBrush(self._pal["bg"])
                return self._brush_panel

            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0

            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0

            if msg == WM_APP_SCAN_DONE:
                # A file operation finished on a worker thread.
                if self._op_result is not None:
                    res = self._op_result
                    self._op_result = None
                    self.set_status(0, res.message())
                    self.load_directory(self.current_path)
                    return 0
                self._on_scan_done()
                return 0

            if msg == WM_APP_PROGRESS:
                if self.hwnd_progress:
                    send_message(self.hwnd_progress, PBM_SETPOS, int(wparam), 0)
                return 0

            if msg == WM_KEYDOWN:
                return self._handle_key(int(wparam))

        except Exception as exc:  # never let an exception kill the window
            print(f"message handler error (msg=0x{msg:X}): {exc}",
                  file=__import__("sys").stderr)

        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # ---------- actions ----------
    def _run_scan(self) -> None:
        if self._scan_running or self.controller is None:
            return
        self._scan_running = True
        self.set_status(0, "正在扫描…")
        if self.hwnd_progress:
            send_message(self.hwnd_progress, PBM_SETMARQUEE, 1, 0)
        self.controller.start_scan(self.current_path)

    def _run_incremental(self) -> None:
        if self._scan_running or self.controller is None:
            return
        self._scan_running = True
        self.set_status(0, "正在用变更日志增量更新…")
        if self.hwnd_progress:
            send_message(self.hwnd_progress, PBM_SETMARQUEE, 1, 0)
        self.controller.start_incremental(self.current_path)

    def _run_dedupe(self) -> None:
        if self.controller is None:
            return
        self.set_status(0, "正在查找重复文件…")
        self.controller.start_dedupe(self.current_path)

    def _on_scan_done(self) -> None:
        self._scan_running = False
        if self.hwnd_progress:
            send_message(self.hwnd_progress, PBM_SETMARQUEE, 0, 0)
        self.load_directory(self.current_path)

        summary = self.controller.last_scan_summary if self.controller else None
        if not summary:
            return
        if summary.get("mode") == "incremental":
            if summary.get("ok"):
                note = summary.get("note") or "已更新"
                self.set_status(0, f"增量更新完成：新增 {summary.get('created',0)}，"
                                   f"修改 {summary.get('modified',0)}，"
                                   f"删除 {summary.get('deleted',0)}，"
                                   f"{summary.get('seconds',0)} 秒")
            else:
                reason = summary.get("note") or summary.get("error") or "未知原因"
                self.set_status(0, f"增量更新不可用（{reason}），请点“分析磁盘”做全量扫描")

    def run(self) -> int:
        user32.ShowWindow(self.hwnd, SW_SHOW)
        user32.UpdateWindow(self.hwnd)
        msg = MSG()
        while True:
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        return 0


def screen_part(frac: float) -> int:
    """Status bar part boundary as a fraction of screen width (approximate)."""
    return int(user32.GetSystemMetrics(0) * frac)
