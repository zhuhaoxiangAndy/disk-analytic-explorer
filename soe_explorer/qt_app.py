"""Qt user interface for SOE Explorer.

Why Qt exists alongside the Win32 build
---------------------------------------
The Win32 build is fully tested (107 assertions) and is the default. Its ceiling
is the comctl32 control set: list headers, scrollbars and selection are painted by
the OS and cannot be restyled, which is what made the UI feel dated.

Qt draws its own widgets, so a stylesheet gives a coherent, modern look. This
module reuses every backend piece unchanged — scanner, indexer, dedupe, usn,
incremental, fileops, watcher, assoc — and only replaces the view layer.

Safety
------
`settings.ui_backend` chooses the backend, defaulting to win32. `--ui win32` and
`--reset-ui` are always available, and a failure here falls back to Win32, so the
user can never be locked out of a working window.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import (Qt, QTimer, QDir, QModelIndex, Signal, QThread,
                            QRectF,
                            QSortFilterProxyModel, QSize)
from PySide6.QtGui import (QAction, QIcon, QKeySequence, QShortcut, QFont,
                           QColor, QPalette)
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                               QStyledItemDelegate,
                               QHBoxLayout, QTreeWidget, QTreeWidgetItem,
                               QTableView, QHeaderView, QLineEdit, QPushButton,
                               QToolButton, QTabBar,
                               QLabel, QSplitter, QAbstractItemView, QMenu,
                               QFileIconProvider, QInputDialog, QStyle)

from . import settings, qt_theme
from .qt_tabs import TabManager
from .qt_preview import PreviewPane
from .app import Controller
from . import fileops
from .watcher import DirectoryWatcher


APP_TITLE = "SOE Explorer"


class RowDelegate(QStyledItemDelegate):
    """Paint a full-width row background.

    Qt's default delegate fills only the cell rectangle it is given, so a selected
    row shows a band that stops at the last populated column. Painting the whole
    row rectangle here makes the highlight span the full width like Explorer.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dark = True

    def paint(self, painter, option, index):
        from PySide6.QtWidgets import QStyle
        # Ask the view for the full row rect instead of this cell's rect.
        opt = option
        view = self.parent()
        if view is not None and hasattr(view, "selectionModel"):
            model = index.model()
            first = model.index(index.row(), 0)
            rect = view.visualRect(first)
            rect.setRight(view.viewport().width())
            selected = bool(option.state & QStyle.State_Selected)
            hovered = bool(option.state & QStyle.State_MouseOver)
            # The delegate runs once per COLUMN. Filling the whole row on every
            # call meant the last column painted over the text the first column
            # had just drawn, which is why selected rows looked blank.
            # So: column 0 paints the full-width band (it runs first), and later
            # columns only repaint their own cell area.
            if selected or hovered:
                if self.dark:
                    colour = QColor("#2D2D2D")
                else:
                    colour = QColor("#E8F0FE") if selected else QColor("#F0F0F0")
                if index.column() == 0:
                    painter.fillRect(rect, colour)
                else:
                    painter.fillRect(QRectF(option.rect), colour)
        # Base paints text/icon inside option.rect, which our full-row fill does
        # not cover for non-zero columns, so nothing is erased.
        super().paint(painter, option, index)


class ExplorerWindow(QMainWindow):
    """Main window: command bar, breadcrumb, navigation tree, file table."""

    def __init__(self, controller: Controller, start_path: str):
        super().__init__()
        self.controller = controller
        self.current_path = os.path.abspath(start_path)
        self._history: list[str] = []
        self._clipboard: tuple[list[str], str] = ([], "")
        self._dark = qt_theme.system_prefers_dark()
        self._proxy: QSortFilterProxyModel | None = None
        self._view_mode = "detail"
        self._topmost = False
        self._treemap = None
        self._treemap_visible = False
        # Explorer's checkbox mode: rows carry a check box and operations act on
        # the ticked items, which is easier than Ctrl-clicking for bulk work.
        self._checkboxes = False
        self._sort_column = 0
        self._sort_ascending = True
        self._preview = None
        self._preview_visible = False
        self._tabs = TabManager(self.current_path)
        self._tab_switching = False
        # Address bar edit mode: the breadcrumb is the default, but Explorer lets
        # you click the empty area (or press Ctrl+L) and type a path.
        self._addr_edit = None
        self._addr_editing = False
        # Live refresh: the watcher runs on its own thread and only fills a
        # queue; a Qt timer drains it on the UI thread.
        # Live refresh: the watcher runs on its own thread and only fills a
        # queue; a Qt timer drains it on the UI thread.
        self._watcher = DirectoryWatcher()
        self._pending_refresh = False
        self._last_change = 0.0

        self.setWindowTitle(f"{os.path.basename(self.current_path) or self.current_path} - {APP_TITLE}")
        self.resize(1240, 780)
        self._icon_provider = QFileIconProvider()
        # Real per-type icons (Word, PDF, zip ...) come from the shell via
        # QFileIconProvider. Looking them up per row is expensive, so results are
        # cached by extension. A generic fallback keeps unknown types readable.
        self._icon_cache: dict[str, QIcon] = {}
        self._generic_dir = self.style().standardIcon(QStyle.SP_DirIcon)
        self._generic_file = self.style().standardIcon(QStyle.SP_FileIcon)

        self._build_ui()
        self._apply_theme()
        self.navigate_to(self.current_path, add_history=False)

        # Follow the system light/dark setting while running; Windows sends no
        # notification for that registry value to desktop apps.
        self._theme_timer = QTimer(self)
        self._theme_timer.timeout.connect(self._poll_theme)
        self._theme_timer.start(2000)

        # Drain filesystem changes on the UI thread; the watcher itself must not
        # touch widgets because Qt widgets are not thread-safe.
        self._start_watching(self.current_path)
        self._watch_timer = QTimer(self)
        self._watch_timer.timeout.connect(self._drain_watch)
        self._watch_timer.start(700)

    # ---------- construction ----------
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("centralRoot")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(8, 8, 8, 0)
        outer.setSpacing(6)

        # ---- tab bar ----
        self.tabbar = QTabBar()
        self.tabbar.setExpanding(False)
        self.tabbar.setTabsClosable(True)
        self.tabbar.setMovable(True)
        self.tabbar.setElideMode(Qt.ElideRight)
        self.tabbar.currentChanged.connect(self._on_tab_changed)
        self.tabbar.tabCloseRequested.connect(self._on_tab_close)
        self.tabbar.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabbar.customContextMenuRequested.connect(self._on_tab_menu)
        outer.addWidget(self.tabbar)
        self._new_tab_button = QToolButton()
        self._new_tab_button.setText("+")
        self._new_tab_button.setAutoRaise(True)
        self._new_tab_button.setToolTip("新建标签页 (Ctrl+T)")
        self._new_tab_button.clicked.connect(lambda: self.new_tab())
        self.tabbar.setTabButton(0, QTabBar.RightSide, None)

        # ---- command bar ----
        bar = QHBoxLayout()
        bar.setSpacing(1)
        self._cmd_buttons: list[QPushButton] = []

        # Explorer stacks a small icon above a one-line label in the command bar,
        # which is what makes it read as a toolbar rather than a row of links.
        ICONS = {
            "←": QStyle.SP_ArrowBack, "↑": QStyle.SP_ArrowUp,
            "新建": QStyle.SP_FileDialogNewFolder, "剪切": QStyle.SP_FileDialogDetailedView,
            "复制": QStyle.SP_FileIcon, "粘贴": QStyle.SP_DialogApplyButton,
            "重命名": QStyle.SP_FileDialogContentsView, "删除": QStyle.SP_TrashIcon,
            "刷新": QStyle.SP_BrowserReload, "分析磁盘": QStyle.SP_DriveHDIcon,
            "查重": QStyle.SP_FileDialogDetailedView, "增量": QStyle.SP_BrowserReload,
            "矩形图": QStyle.SP_TitleBarNormalButton, "视图": QStyle.SP_FileDialogListView,
            "复选框": QStyle.SP_DialogApplyButton,
            "预览": QStyle.SP_FileDialogInfoView,
            "换界面": QStyle.SP_DesktopIcon, "置顶": QStyle.SP_TitleBarMaxButton,
        }
        # Explorer's primary toolbar: navigation plus the everyday file verbs.
        # Everything else lives in the grouped 新建 / 排序 / 查看 / ⋯ menus, so the
        # two rows do not duplicate each other.
        for label, slot in (
            ("←", self.go_back),
            ("↑", self.go_up),
            ("剪切", self.cut_selected),
            ("复制", self.copy_selected),
            ("粘贴", self.paste_into_current),
            ("重命名", self.rename_selected),
            ("删除", self.delete_selected),
            ("刷新", lambda: self.navigate_to(self.current_path, add_history=False)),
        ):
            # QToolButton is the only Qt button that can stack icon above text,
            # which is the Explorer command-bar layout. A plain QPushButton would
            # put them side by side.
            b = QToolButton()
            b.setObjectName("cmd")
            b.setAutoRaise(True)          # the reliable way to drop the frame
            b.setCursor(Qt.PointingHandCursor)
            b.setText(label)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            sp = ICONS.get(label)
            if sp is not None:
                b.setIcon(self.style().standardIcon(sp))
                b.setIconSize(QSize(18, 18))
            b.clicked.connect(slot)
            bar.addWidget(b)
            self._cmd_buttons.append(b)
        bar.addStretch()

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索")
        self.search.setFixedWidth(230)
        self.search.returnPressed.connect(self._run_search)
        bar.addWidget(self.search)
        outer.addLayout(bar)

        # ---- grouped toolbar: New / Sort / View / More ----
        # Explorer splits actions into labelled groups with drop-down menus.
        # A single flat row of buttons is what made the earlier build look
        # unlike Explorer, so the groups are reproduced here.
        groups = QHBoxLayout()
        groups.setSpacing(2)
        groups.setContentsMargins(0, 2, 0, 2)

        def add_group(label: str, entries, icon=None) -> QToolButton:
            btn = QToolButton()
            btn.setObjectName("group")
            btn.setAutoRaise(True)
            btn.setText(label)
            btn.setPopupMode(QToolButton.InstantPopup)
            if icon is not None:
                btn.setIcon(self.style().standardIcon(icon))
                btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            menu = QMenu(btn)
            for text, slot in entries:
                if text == "-":
                    menu.addSeparator()
                    continue
                act = menu.addAction(text)
                act.triggered.connect(slot)
            btn.setMenu(menu)
            groups.addWidget(btn)
            return btn

        add_group("新建", [
            ("新建文件夹", self.new_folder),
            ("新标签页", lambda: self.new_tab()),
            ("-", None),
            ("打开新窗口", self._open_new_window),
        ], QStyle.SP_FileDialogNewFolder)

        add_group("排序", [
            ("名称", lambda: self._sort_from_menu(0)),
            ("修改日期", lambda: self._sort_from_menu(1)),
            ("类型", lambda: self._sort_from_menu(2)),
            ("大小", lambda: self._sort_from_menu(3)),
            ("-", None),
            ("升序", lambda: self._apply_sort(self._sort_column, True)),
            ("降序", lambda: self._apply_sort(self._sort_column, False)),
        ], QStyle.SP_FileDialogDetailedView)

        add_group("查看", [
            ("详细信息", lambda: self._set_view("detail")),
            ("列表", lambda: self._set_view("list")),
            ("小图标", lambda: self._set_view("small")),
            ("大图标", lambda: self._set_view("big")),
            ("-", None),
            ("显示复选框", self.toggle_checkboxes),
            ("显示预览窗格", self.toggle_preview),
        ], QStyle.SP_FileDialogListView)

        more = QToolButton()
        more.setObjectName("group")
        more.setAutoRaise(True)
        more.setText("⋯")
        more.setPopupMode(QToolButton.InstantPopup)
        more_menu = QMenu(more)
        for text, slot in (
            ("全选", self.check_all),
            ("取消全选", self.uncheck_all),
            ("-", None),
            ("矩形图", self.toggle_treemap),
            ("分析磁盘", self._run_scan),
            ("查找重复", self._run_dedupe),
            ("增量更新", self._run_incremental),
            ("-", None),
            ("置顶", self.toggle_topmost),
            ("切换界面", self.switch_ui_backend),
        ):
            if text == "-":
                more_menu.addSeparator()
                continue
            more_menu.addAction(text).triggered.connect(slot)
        more.setMenu(more_menu)
        groups.addWidget(more)
        groups.addStretch()
        outer.addLayout(groups)

        # ---- breadcrumb ----
        crumb_row = QHBoxLayout()
        crumb_row.setSpacing(0)
        self._crumb_layout = crumb_row
        self._crumbs: list[QPushButton] = []
        self._addr_edit = QLineEdit()
        self._addr_edit.setPlaceholderText("输入路径后回车")
        self._addr_edit.returnPressed.connect(self._commit_address)
        self._addr_edit.hide()
        # Esc leaves edit mode without navigating.
        self._addr_edit.installEventFilter(self)
        crumb_row.addWidget(self._addr_edit, 1)
        crumb_row.addStretch()
        outer.addLayout(crumb_row)

        # ---- body: tree | table ----
        splitter = QSplitter(Qt.Horizontal)
        self._splitter = splitter
        splitter.setChildrenCollapsible(False)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setFixedWidth(230)
        self.tree.itemClicked.connect(self._on_tree_clicked)
        splitter.addWidget(self.tree)

        self.table = QTableView()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        # Drag and drop: accept files dragged in from Explorer and let rows be
        # dragged out. Dropping onto a folder row targets that folder.
        self.table.setAcceptDrops(True)
        self.table.setDragEnabled(True)
        self.table.setDropIndicatorShown(True)
        self.table.setDragDropMode(QAbstractItemView.DragDrop)
        self.table.dragEnterEvent = self._on_drag_enter
        self.table.dragMoveEvent = self._on_drag_enter
        self.table.dropEvent = self._on_drop
        # Full-row highlight comes from SelectRows plus a palette entry; the
        # earlier per-item stylesheet made Qt paint only the cells that had
        # content, so the band stopped part-way across the row.
        self.table.setShowGrid(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.table.doubleClicked.connect(self._on_table_activated)
        self._row_delegate = RowDelegate(self.table)
        self.table.setItemDelegate(self._row_delegate)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        splitter.addWidget(self.table)
        splitter.setStretchFactor(1, 1)
        outer.addWidget(splitter, 1)

        self.setCentralWidget(root)

        # ---- status bar ----
        self._status_left = QLabel("")
        self._status_right = QLabel("")
        sb = self.statusBar()
        sb.addWidget(self._status_left, 1)
        sb.addPermanentWidget(self._status_right)

        # ---- shortcuts ----
        QShortcut(QKeySequence("Backspace"), self, activated=self.go_back)
        QShortcut(QKeySequence("F5"), self,
                  activated=lambda: self.navigate_to(self.current_path, add_history=False))
        QShortcut(QKeySequence("F2"), self, activated=self.rename_selected)
        QShortcut(QKeySequence("Delete"), self, activated=self.delete_selected)
        QShortcut(QKeySequence("Ctrl+C"), self, activated=self.copy_selected)
        QShortcut(QKeySequence("Ctrl+X"), self, activated=self.cut_selected)
        QShortcut(QKeySequence("Ctrl+V"), self, activated=self.paste_into_current)
        QShortcut(QKeySequence("Ctrl+Shift+N"), self, activated=self.new_folder)
        # ApplicationShortcut: these must fire no matter which child has focus
        # (the tree, the table, the search box all take focus).
        sc_l = QShortcut(QKeySequence("Ctrl+L"), self, activated=self.begin_address_edit)
        sc_l.setContext(Qt.ApplicationShortcut)
        sc_d = QShortcut(QKeySequence("Alt+D"), self, activated=self.begin_address_edit)
        sc_d.setContext(Qt.ApplicationShortcut)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=lambda: self.new_tab())
        QShortcut(QKeySequence("Ctrl+W"), self,
                  activated=lambda: self._on_tab_close(self._tabs.active_index()))
        QShortcut(QKeySequence("Ctrl+Tab"), self,
                  activated=lambda: self._cycle_tab(1))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self,
                  activated=lambda: self._cycle_tab(-1))

        self._build_tree()
        self._sync_tabbar()
        # Focus the file list at startup: QTabBar accepts focus and would then
        # swallow window shortcuts such as Ctrl+L.
        self.tabbar.setFocusPolicy(Qt.NoFocus)
        self.table.setFocus()

    def _build_tree(self) -> None:
        """Left pane: Quick access and This PC, expanded."""
        self.tree.clear()
        ico_folder = self.style().standardIcon(QStyle.SP_DirIcon)
        ico_drive = self.style().standardIcon(QStyle.SP_DriveHDIcon)

        quick = QTreeWidgetItem(self.tree, ["快速访问"])
        quick.setIcon(0, ico_folder)
        home = os.path.expanduser("~")
        for label, path in (("桌面", os.path.join(home, "Desktop")),
                            ("下载", os.path.join(home, "Downloads")),
                            ("文档", os.path.join(home, "Documents")),
                            ("图片", os.path.join(home, "Pictures")),
                            ("Downloads", r"D:\Downloads"),
                            ("Documents", r"D:\Documents")):
            if os.path.isdir(path):
                item = QTreeWidgetItem(quick, [label])
                item.setIcon(0, ico_folder)
                item.setData(0, Qt.UserRole, path)

        pc = QTreeWidgetItem(self.tree, ["此电脑"])
        pc.setIcon(0, ico_drive)
        for letter in "CDEFGHIJ":
            root = f"{letter}:\\"
            if os.path.exists(root):
                item = QTreeWidgetItem(pc, [f"{letter}:"])
                item.setIcon(0, ico_drive)
                item.setData(0, Qt.UserRole, root)

        quick.setExpanded(True)
        pc.setExpanded(True)

    # ---------- theme ----------
    def _apply_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qt_theme.stylesheet(self._dark))
        self._dark = qt_theme.system_prefers_dark()
        if getattr(self, "_row_delegate", None) is not None:
            self._row_delegate.dark = self._dark
        if getattr(self, "_preview", None) is not None:
            self._preview.set_dark(self._dark)

    def _poll_theme(self) -> None:
        pref = qt_theme.system_prefers_dark()
        if pref != self._dark:
            self._dark = pref
            app = QApplication.instance()
            if app is not None:
                app.setStyleSheet(qt_theme.stylesheet(pref))
            if getattr(self, "_row_delegate", None) is not None:
                self._row_delegate.dark = pref

    # ---------- navigation ----------
    def navigate_to(self, path: str, add_history: bool = True) -> None:
        if not path or not str(path).strip():
            self._set_status("路径为空")
            return
        path = os.path.abspath(path)
        if not os.path.isdir(path):
            self._set_status(f"目录不存在: {path}")
            return
        if add_history and os.path.normcase(path) != os.path.normcase(self.current_path):
            self._history.append(self.current_path)
        self.current_path = path
        self.setWindowTitle(f"{os.path.basename(path) or path} - {APP_TITLE}")
        if getattr(self, "_addr_editing", False):
            self._addr_editing = False
            self._addr_edit.hide()
        self._rebuild_breadcrumb(path)
        self._load_directory(path)
        if getattr(self, "_tabs", None) is not None and not self._tab_switching:
            self._tabs.set_path(path)
            # Update the active tab's caption only. Calling _sync_tabbar() here
            # re-added tabs that _on_tab_close had just removed, because the bar
            # is rebuilt from the session list and the list no longer matched the
            # control's idea of the count.
            idx = self._tabs.active_index()
            if 0 <= idx < self.tabbar.count():
                self.tabbar.setTabText(idx, self._tabs.active().display_title())
                self.tabbar.setTabToolTip(idx, path)
        self._start_watching(path)
        if getattr(self, "_treemap_visible", False) and self._treemap is not None:
            self._refresh_treemap()

    def go_back(self) -> None:
        if not self._history:
            self._set_status("没有可返回的历史")
            return
        self.navigate_to(self._history.pop(), add_history=False)

    def go_up(self) -> None:
        parent = os.path.dirname(self.current_path)
        if parent and parent != self.current_path:
            self.navigate_to(parent)

    def _on_tree_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        path = item.data(0, Qt.UserRole)
        if path and os.path.isdir(path):
            self.navigate_to(path)

    # ---------- address bar ----------
    def eventFilter(self, obj, event):
        """Esc in the address box cancels editing."""
        from PySide6.QtCore import QEvent
        if (obj is self._addr_edit and self._addr_editing
                and event.type() == QEvent.KeyPress
                and event.key() == Qt.Key_Escape):
            self._end_address_edit(commit=False)
            return True
        return super().eventFilter(obj, event)

    def begin_address_edit(self) -> None:
        """Switch the breadcrumb into a text box holding the current path."""
        if self._addr_editing:
            self._addr_edit.setFocus()
            self._addr_edit.selectAll()
            return
        self._addr_editing = True
        for b in self._crumbs:
            b.hide()
        self._addr_edit.setText(self.current_path)
        self._addr_edit.show()
        self._addr_edit.setFocus()
        self._addr_edit.selectAll()

    def _end_address_edit(self, commit: bool) -> None:
        text = self._addr_edit.text().strip() if commit else ""
        self._addr_editing = False
        self._addr_edit.hide()
        for b in self._crumbs:
            b.show()
        if not commit:
            return
        target = self._resolve_address(text)
        if target:
            self.navigate_to(target)
        else:
            self._set_status(f"路径不存在：{text}")

    def _commit_address(self) -> None:
        self._end_address_edit(commit=True)

    def _resolve_address(self, text: str) -> str | None:
        """Turn typed input into a real directory, accepting Explorer shorthands.

        Supports absolute paths, %USERPROFILE%-style variables, and relative names
        resolved against the current folder.
        """
        if not text:
            return None
        expanded = os.path.expandvars(os.path.expanduser(text))
        candidates = [expanded]
        if not os.path.isabs(expanded):
            candidates.append(os.path.join(self.current_path, expanded))
        # A bare drive letter like "d:" means the drive root.
        if len(expanded) == 2 and expanded[1] == ":":
            candidates.insert(0, expanded + os.sep)
        for cand in candidates:
            try:
                norm = os.path.abspath(cand)
            except (OSError, ValueError):
                continue
            if os.path.isdir(norm):
                return norm
        return None

    def _rebuild_breadcrumb(self, path: str) -> None:
        # Remove only the crumb buttons and separators. The old loop cleared every
        # widget in the row, which destroyed the address QLineEdit as well and left
        # a dangling reference (Internal C++ object already deleted).
        for b in self._crumbs:
            self._crumb_layout.removeWidget(b)
            b.deleteLater()
        self._crumbs.clear()
        while self._crumb_layout.count() > 0:
            it = self._crumb_layout.takeAt(0)
            w = it.widget()
            if w is not None and w is not self._addr_edit:
                w.deleteLater()
            elif w is None:
                # spacer item: nothing to delete
                continue
        self._crumb_layout.addWidget(self._addr_edit, 1)

        drive, rest = os.path.splitdrive(path)
        parts: list[tuple[str, str]] = []
        cur = drive + os.sep if drive else os.sep
        if drive:
            parts.append((drive, cur))
        for piece in [p for p in rest.split(os.sep) if p]:
            cur = os.path.join(cur, piece)
            parts.append((piece, cur))

        pos = 0
        for label, full in parts:
            b = QPushButton(label)
            b.setObjectName("crumb")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, p=full: self.navigate_to(p))
            self._crumb_layout.insertWidget(pos, b)
            self._crumbs.append(b)
            pos += 1
            sep = QLabel("›")
            sep.setStyleSheet("color:#8A8A8A; padding:0 1px;")
            self._crumb_layout.insertWidget(pos, sep)
            pos += 1

    # ---------- file list ----------
    def _refresh_treemap(self) -> None:
        """Re-feed the treemap after navigation or a file change."""
        if self._treemap is None:
            return
        try:
            rows = self.controller.children(self.current_path, order="size")
        except Exception:
            rows = []
        if not rows:
            rows = [dict(e) for e in self._entries]
        self._treemap.set_data(self.current_path, rows, self._dark)

    def _load_directory(self, path: str) -> None:
        entries: list[dict] = []
        try:
            with os.scandir(path) as it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                        is_dir = e.is_dir(follow_symlinks=False)
                        entries.append({
                            "name": e.name, "path": e.path, "is_dir": is_dir,
                            "size": 0 if is_dir else st.st_size,
                            "mtime": st.st_mtime_ns,
                        })
                    except OSError:
                        continue
        except OSError as exc:
            self._entries = []
            self._fill_table([])
            reason = "拒绝访问" if isinstance(exc, PermissionError) else str(exc)
            self._set_status(f"无法读取目录（{reason}）：{path}")
            # Remember that the failure is already reported so the watcher's own
            # message cannot overwrite the real reason with a secondary warning
            # (e.g. "cannot watch: err=5") and hide it from the user.
            self._load_failed = True
            return

        # Directory sizes come from the index; look them up in one batch.
        dir_paths = [e["path"] for e in entries if e["is_dir"]]
        sizes: dict[str, tuple[int, int]] = {}
        if dir_paths:
            try:
                sizes = self.controller.sizes_for_paths(dir_paths)
            except Exception:
                sizes = {}
        for e in entries:
            if e["is_dir"]:
                hit = sizes.get(e["path"])
                e["size"] = hit[0] if hit else 0
                e["indexed"] = hit is not None
            else:
                e["indexed"] = True

        self._load_failed = False
        entries.sort(key=lambda d: (not d["is_dir"], d["name"].lower()))
        self._entries = entries
        self._fill_table(entries)

        self._status_left.setText("")
        self._status_right.setText("")
        self._update_selection_status()

    def _fill_table(self, entries: list[dict], resort: bool = True) -> None:
        from PySide6.QtGui import QStandardItemModel, QStandardItem
        # Explorer groups the list by date with a full-width header row. That
        # band is one of the most recognisable parts of its look, so the model is
        # built with interspersed header rows that get spanned across columns.
        groups = _group_by_date(entries)
        n_rows = len(entries) + len(groups)
        model = QStandardItemModel(n_rows, 4)
        model.setHorizontalHeaderLabels(["名称", "修改日期", "类型", "大小"])
        self._data_rows: dict[int, int] = {}
        self._entries_seen = 0
        row = 0
        for title, group in groups:
            header = QStandardItem(title)
            header.setEditable(False)
            header.setData(True, Qt.UserRole + 9)     # marks a group header row
            f = header.font()
            f.setBold(True)
            header.setFont(f)
            model.setItem(row, 0, header)
            for c in range(1, 4):
                model.setItem(row, c, QStandardItem(""))
            row += 1
            for e in group:
                name_item = QStandardItem(e["name"])
                name_item.setIcon(self._icon_for(e["name"], e["is_dir"]))
                name_item.setEditable(False)
                if self._checkboxes:
                    name_item.setCheckable(True)
                    name_item.setCheckState(Qt.Unchecked)
                if e["is_dir"]:
                    size_text = _fmt_size(e["size"]) if e.get("indexed") else "未分析"
                else:
                    size_text = _fmt_size(e["size"])
                time_item = QStandardItem(_fmt_time(e["mtime"]))
                time_item.setEditable(False)
                ext = os.path.splitext(e["name"])[1].lstrip(".").upper()
                kind_item = QStandardItem("文件夹" if e["is_dir"] else (ext or "文件"))
                kind_item.setEditable(False)
                size_item = QStandardItem(size_text)
                size_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                size_item.setEditable(False)

                # Raw values let sorting use numbers, not formatted text.
                name_item.setData(e["size"], Qt.UserRole + 1)
                name_item.setData(e["mtime"], Qt.UserRole + 2)
                name_item.setData(e["path"], Qt.UserRole + 3)
                name_item.setData(e["is_dir"], Qt.UserRole + 4)

                model.setItem(row, 0, name_item)
                model.setItem(row, 1, time_item)
                model.setItem(row, 2, kind_item)
                model.setItem(row, 3, size_item)
                self._data_rows[row] = self._entries_seen
                self._entries_seen += 1
                row += 1

        self._model = model
        self.table.setModel(model)
        sel = self.table.selectionModel()
        if sel is not None:
            sel.selectionChanged.connect(lambda *_: self._refresh_preview())
            sel.selectionChanged.connect(lambda *_: self._update_selection_status())
        hh = self.table.horizontalHeader()
        # Stretch the LAST column so the row highlight reaches the right edge;
        # otherwise selection stops at the last column and looks truncated.
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(0, max(320, int(self.width() * 0.42)))
        for col, width in ((1, 180), (2, 120)):
            hh.setSectionResizeMode(col, QHeaderView.Fixed)
            self.table.setColumnWidth(col, width)
        # Right-align the size column header to match its values.
        model.setHeaderData(3, Qt.Horizontal, Qt.AlignRight | Qt.AlignVCenter,
                            Qt.TextAlignmentRole)
        self.table.setWordWrap(False)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        # Span each group header across all columns so it reads as a band.
        row = 0
        for _title, group in groups:
            self.table.setSpan(row, 0, 1, 4)
            row += 1 + len(group)
        # Column visibility is per-view state in Qt and survives a model swap, so
        # it must be re-applied explicitly: after visiting an icon mode the extra
        # columns stayed hidden even in detail mode.
        for c in range(4):
            self.table.setColumnHidden(c, False)
        # Re-apply whatever the current view mode requires.
        self._sync_columns_to_mode()

        # Sort explicitly rather than relying on the header's current indicator:
        # the view keeps whatever sort state it had, which made the list order
        # disagree with the arrow shown in the header.
        if resort:
            self.table.horizontalHeader().setSortIndicator(0, Qt.AscendingOrder)
            self._apply_sort(0, True)

    def _apply_sort(self, column: int, ascending: bool) -> None:
        self._sort_column = column
        self._sort_ascending = ascending
        """Sort _entries, keeping folders above files.

        Sorting the Python list (not the Qt model) keeps the row index aligned with
        self._entries, which the selection and file operations depend on. Sorting
        also uses the raw size/mtime values, so "9 KB" never sorts above "10 KB".
        """
        def key(e):
            if column == 1:
                return (not e["is_dir"], e["size"])
            if column == 2:
                return (not e["is_dir"], e["mtime"])
            if column == 3:
                return (not e["is_dir"],
                        os.path.splitext(e["name"])[1].lower(), e["name"].lower())
            return (not e["is_dir"], e["name"].lower())

        folders = [e for e in self._entries if e["is_dir"]]
        files = [e for e in self._entries if not e["is_dir"]]
        folders.sort(key=key, reverse=not ascending)
        files.sort(key=key, reverse=not ascending)
        self._entries = folders + files

        # Reorder the existing model rows instead of rebuilding the model:
        # setModel() resets column widths and re-shows columns the current view
        # mode had hidden, which made sorting silently switch the layout back.
        model = self.table.model()
        if model is None or model.rowCount() != len(self._entries):
            self._fill_table(self._entries, resort=False)
            return
        self._fill_existing_model(model, self._entries)

    def _fill_existing_model(self, model, entries: list[dict]) -> None:
        """Overwrite model rows in place, leaving column state untouched."""
        for row, e in enumerate(entries):
            name_item = model.item(row, 0)
            if name_item is None:
                self._fill_table(entries, resort=False)
                return
            name_item.setText(e["name"])
            name_item.setIcon(self._icon_for(e["name"], e["is_dir"]))
            name_item.setData(e["size"], Qt.UserRole + 1)
            name_item.setData(e["mtime"], Qt.UserRole + 2)
            name_item.setData(e["path"], Qt.UserRole + 3)
            name_item.setData(e["is_dir"], Qt.UserRole + 4)
            if e["is_dir"]:
                size_text = _fmt_size(e["size"]) if e.get("indexed") else "未分析"
            else:
                size_text = _fmt_size(e["size"])
            model.item(row, 1).setText(size_text)
            model.item(row, 2).setText(_fmt_time(e["mtime"]))
            ext = os.path.splitext(e["name"])[1].lstrip(".").upper()
            model.item(row, 3).setText("文件夹" if e["is_dir"] else (ext or "文件"))

    def _on_header_clicked(self, column: int) -> None:
        asc = self.table.horizontalHeader().sortIndicatorOrder() == Qt.AscendingOrder
        self._apply_sort(column, asc)

    # ---------- grouped toolbar helpers ----------
    def _update_selection_status(self) -> None:
        """Show selected count and total size, like Explorer's status bar.

        Explorer switches the left text from "N items" to "N items selected" and
        shows the combined size on the right, which is the fastest way to answer
        "how big is what I just picked".
        """
        if not hasattr(self, "_status_left"):
            return
        total_all = sum(e.get("size") or 0 for e in self._entries)
        checked = self._checked_entries()
        selected = checked if checked else self._selected_entries()
        if not selected:
            dirs = sum(1 for e in self._entries if e["is_dir"])
            files = len(self._entries) - dirs
            self._status_left.setText(f"{len(self._entries)} 项"
                                      f"（{dirs} 个文件夹，{files} 个文件）")
            self._status_right.setText(_fmt_size(total_all))
            return
        sel_size = sum(e.get("size") or 0 for e in selected)
        dirs = sum(1 for e in selected if e["is_dir"])
        files = len(selected) - dirs
        prefix = "已勾选" if checked else "已选择"
        self._status_left.setText(f"{prefix} {len(selected)} 项"
                                  f"（{dirs} 个文件夹，{files} 个文件）")
        if total_all > 0:
            pct = sel_size * 100.0 / total_all
            self._status_right.setText(f"{_fmt_size(sel_size)}  ({pct:.0f}%)")
        else:
            self._status_right.setText(_fmt_size(sel_size))

    def _open_new_window(self) -> None:
        """Open another window on the same folder via the launcher command."""
        import subprocess
        try:
            from .assoc_fast import build_command
            cmd = build_command(self.current_path)
            if cmd:
                subprocess.Popen(cmd, shell=False,
                                 creationflags=getattr(subprocess,
                                                       "DETACHED_PROCESS", 0))
                self._set_status("已打开新窗口")
            else:
                self._set_status("无法构造启动命令")
        except Exception as exc:
            self._set_status(f"打开新窗口失败：{exc}")

    def _sort_from_menu(self, column: int) -> None:
        """Sort from the 排序 menu, toggling when the same column is picked."""
        if column == self._sort_column:
            self._apply_sort(column, not self._sort_ascending)
        else:
            # Sizes and dates read best largest/newest first.
            self._apply_sort(column, column not in (1, 3) and False
                             or column == 0)

    def _set_view(self, mode: str) -> None:
        """Jump straight to a view mode from the 查看 menu."""
        order = ["detail", "list", "small", "big"]
        if mode not in order:
            return
        while self._view_mode != mode:
            self.cycle_view_mode()

    # ---------- drag and drop ----------
    def _drop_target_path(self, event) -> str:
        """Folder a drop should land in: the hovered folder row, else the cwd."""
        idx = self.table.indexAt(event.position().toPoint())
        if idx.isValid():
            entry = self._entry_at_row(idx.row())
            if entry and entry.get("is_dir"):
                return entry["path"]
        return self.current_path

    def _on_drag_enter(self, event) -> None:
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def _on_drop(self, event) -> None:
        """Copy or move dropped files into the target folder.

        Shift forces a move, the default is copy; this matches Explorer so the
        same muscle memory works.
        """
        if not event.mimeData().hasUrls():
            event.ignore()
            return
        sources = []
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if local and os.path.exists(local):
                sources.append(local)
        if not sources:
            event.ignore()
            return

        target = self._drop_target_path(event)
        if not os.path.isdir(target):
            event.ignore()
            return
        # Refuse to drop a folder into itself or its own subtree: doing so would
        # copy a folder into its own descendant and recurse.
        for src in sources:
            if os.path.isdir(src):
                try:
                    t = os.path.normcase(os.path.abspath(target))
                    s_abs = os.path.normcase(os.path.abspath(src))
                    if t == s_abs or t.startswith(s_abs + os.sep):
                        self._set_status("不能把文件夹拖进它自己")
                        event.ignore()
                        return
                except OSError:
                    pass

        # Shift forces a move; otherwise copy. Both go through fileops so the
        # recycle-bin / long-path safety rules still apply.
        move = bool(event.modifiers() & Qt.ShiftModifier)
        if move:
            self._run_op(fileops.move_items, sources, target,
                         owner_hwnd=int(self.winId()), label="移动")
            event.setDropAction(Qt.MoveAction)
        else:
            self._run_op(fileops.copy_items, sources, target,
                         owner_hwnd=int(self.winId()), label="复制")
            event.setDropAction(Qt.CopyAction)
        event.accept()

    # ---------- tabs ---------
    def _sync_tabbar(self) -> None:
        """Mirror the tab sessions onto the QTabBar.

        Every mutation here is wrapped in _tab_switching: QTabBar emits
        currentChanged for removeTab/setCurrentIndex, and the handler would
        otherwise re-enter and rebuild the bar mid-sync (which resurrected
        closed tabs).
        """
        self._tab_switching = True
        try:
            # 1) match the count first
            while self.tabbar.count() > self._tabs.count():
                self.tabbar.removeTab(self.tabbar.count() - 1)
            # 2) then captions
            for i, sess in enumerate(self._tabs.tabs()):
                title = sess.display_title()
                if i < self.tabbar.count():
                    self.tabbar.setTabText(i, title)
                    self.tabbar.setTabToolTip(i, sess.path)
                else:
                    self.tabbar.addTab(title)
                    self.tabbar.setTabToolTip(i, sess.path)
            # 3) selection last, so any signal it emits sees the final state
            idx = self._tabs.active_index()
            if 0 <= idx < self.tabbar.count():
                self.tabbar.setCurrentIndex(idx)
            self.tabbar.setTabsClosable(self._tabs.count() > 1)
        finally:
            self._tab_switching = False

    def new_tab(self, path: str | None = None) -> None:
        self._tabs.add(path or self.current_path)
        self._sync_tabbar()
        self.navigate_to(self._tabs.active().path, add_history=False)

    def _on_tab_changed(self, index: int) -> None:
        if self._tab_switching or not (0 <= index < self._tabs.count()):
            return
        if index == self._tabs.active_index():
            return
        # Remember where the tab we are leaving was pointing before switching.
        self._tabs.set_path(self.current_path)
        self._tabs.activate(index)
        # Suppress the caption sync inside navigate_to: it would fight with the
        # tab bar we are in the middle of switching.
        self._tab_switching = True
        try:
            self.navigate_to(self._tabs.active().path, add_history=False)
        finally:
            self._tab_switching = False

    def _on_tab_close(self, index: int) -> None:
        """Close one tab.

        Implemented by mutating the QTabBar directly and keeping the session list
        in step, rather than going through _sync_tabbar(). Rebuilding the bar from
        the session list kept re-adding the tab that had just been removed, because
        removeTab() emits currentChanged and the handler re-entered.
        """
        if self._tabs.count() <= 1:
            self._set_status("至少要保留一个标签页")
            return
        if not (0 <= index < self._tabs.count()):
            return

        self._tab_switching = True
        try:
            self._tabs.close(index)
            if 0 <= index < self.tabbar.count():
                self.tabbar.removeTab(index)
            # Re-point the bar at the surviving active tab without letting the
            # currentChanged handler navigate a second time.
            idx = self._tabs.active_index()
            if 0 <= idx < self.tabbar.count():
                self.tabbar.setCurrentIndex(idx)
            self.tabbar.setTabsClosable(self._tabs.count() > 1)
            self.navigate_to(self._tabs.active().path, add_history=False)
        finally:
            self._tab_switching = False

    def _cycle_tab(self, step: int) -> None:
        n = self._tabs.count()
        if n < 2:
            return
        idx = (self._tabs.active_index() + step) % n
        self.tabbar.setCurrentIndex(idx)

    def _on_tab_menu(self, pos) -> None:
        menu = QMenu(self)
        menu.addAction("新建标签页", lambda: self.new_tab())
        menu.addAction("复制当前标签页",
                       lambda: self.new_tab(self.current_path))
        if self._tabs.count() > 1:
            idx = self.tabbar.tabAt(pos)
            if idx >= 0:
                menu.addSeparator()
                menu.addAction("关闭此标签页",
                               lambda: self._on_tab_close(idx))
        menu.exec(self.tabbar.mapToGlobal(pos))

    # ---------- preview ---------
    def toggle_preview(self) -> None:
        """Show or hide the preview pane (Explorer's 预览 button)."""
        if self._preview is None:
            self._preview = PreviewPane(self)
            self._preview.set_dark(self._dark)
            self._splitter.addWidget(self._preview)
        if self._preview_visible:
            self._preview.hide()
            self._preview_visible = False
            self._set_status("预览窗格已关闭")
            return
        self._preview.show()
        self._preview_visible = True
        total = max(self._splitter.width(), 900)
        self._splitter.setSizes([int(total * 0.18), int(total * 0.62),
                                 int(total * 0.20)])
        self._refresh_preview()
        self._set_status("预览窗格已打开")

    def _refresh_preview(self) -> None:
        if self._preview is None or not self._preview_visible:
            return
        sel = self._selected_entries()
        self._preview.show_entry(sel[0] if sel else None)

    # ---------- checkboxes ---------
    def toggle_checkboxes(self) -> None:
        """Turn Explorer-style check boxes on or off."""
        self._checkboxes = not self._checkboxes
        btn = self._cmd_buttons[-2] if self._cmd_buttons else None
        self._fill_table(list(self._entries), resort=False)
        self._set_status("复选框：开（勾选的项目才会被操作）" if self._checkboxes
                         else "复选框：关")

    def _checked_entries(self) -> list[dict]:
        """Entries whose check box is ticked (empty when checkboxes are off)."""
        if not self._checkboxes:
            return []
        out: list[dict] = []
        model = self.table.model()
        if model is None:
            return out
        for tr, ei in getattr(self, "_data_rows", {}).items():
            item = model.item(tr, 0)
            if item is not None and item.checkState() == Qt.Checked:
                if 0 <= ei < len(self._entries):
                    out.append(self._entries[ei])
        return out

    def _action_targets(self) -> list[dict]:
        """Items an operation should act on.

        When check boxes are on and something is ticked, those win; otherwise the
        normal row selection is used. This mirrors Explorer, where ticking boxes
        narrows the operation without clearing the selection.
        """
        checked = self._checked_entries()
        return checked if checked else self._selected_entries()

    def check_all(self) -> None:
        self._set_all_check(Qt.Checked)

    def uncheck_all(self) -> None:
        self._set_all_check(Qt.Unchecked)

    def _set_all_check(self, state) -> None:
        if not self._checkboxes:
            self._set_status("请先开启复选框")
            return
        model = self.table.model()
        if model is None:
            return
        for tr in getattr(self, "_data_rows", {}):
            item = model.item(tr, 0)
            if item is not None:
                item.setCheckState(state)
        n = len(getattr(self, "_data_rows", {}))
        self._update_selection_status()
        if n:
            self._status_left.setText(
                f"{'已全选' if state == Qt.Checked else '已取消全选'} {n} 项")

    # ---------- icons ---------
    def _icon_for(self, name: str, is_dir: bool) -> QIcon:
        """Real shell icon for a file type, cached by extension.

        Explorer shows a distinct coloured icon per type (Word, PDF, zip ...).
        A generic file glyph made the list look like a prototype, and this lookup
        is cheap once cached.
        """
        from PySide6.QtCore import QFileInfo
        key = "dir" if is_dir else (os.path.splitext(name)[1].lower() or "noext")
        hit = self._icon_cache.get(key)
        if hit is not None:
            return hit
        try:
            if is_dir:
                # Ask for a real folder icon rather than the flat style one.
                icon = self._icon_provider.icon(QFileIconProvider.Folder)
            else:
                # A bare extension still resolves because the shell maps types
                # from the registry, no file access needed.
                icon = self._icon_provider.icon(QFileInfo("x" + key[3:] if key.startswith("noe") else "x" + key))
            if icon.isNull():
                icon = self._generic_dir if is_dir else self._generic_file
        except Exception:
            icon = self._generic_dir if is_dir else self._generic_file
        self._icon_cache[key] = icon
        return icon

    # ---------- selection ---------
    def _entry_at_row(self, row: int) -> dict | None:
        """Map a table row to its entry, skipping group-header rows.

        Group headers occupy real rows, so table row N is not entry N. Without
        this mapping, selection and double-click returned the wrong file.
        """
        if row < 0:
            return None
        mapping = getattr(self, "_data_rows", None)
        if mapping is None:
            return self._entries[row] if row < len(self._entries) else None
        idx = mapping.get(row)
        if idx is None or idx >= len(self._entries):
            return None
        return self._entries[idx]

    def _selected_entries(self) -> list[dict]:
        sel = self.table.selectionModel()
        if sel is None:
            return []
        out = []
        for idx in sel.selectedRows():
            e = self._entry_at_row(idx.row())
            if e is not None:
                out.append(e)
        return out

    def _selected_paths(self) -> list[str]:
        return [e["path"] for e in self._action_targets()]

    def _on_table_activated(self, index: QModelIndex) -> None:
        e = self._entry_at_row(index.row())
        if e is None:
            return
        if e["is_dir"]:
            self.navigate_to(e["path"])
        else:
            try:
                os.startfile(e["path"])
            except OSError as exc:
                self._set_status(f"无法打开文件: {exc}")

    # ---------- file operations ----------
    def _run_op(self, fn, *args, label: str = "", **kwargs) -> None:
        self._set_status(f"{label or '操作'}中…")
        def done(result) -> None:
            # Worker thread: hop back to the UI thread before touching widgets.
            QTimer.singleShot(0, lambda: self._on_op_done(result))
        fileops.run_async(fn, *args, on_done=done, **kwargs)

    def _on_op_done(self, result) -> None:
        self._set_status(result.message())
        self.navigate_to(self.current_path, add_history=False)

    def delete_selected(self) -> None:
        paths = self._selected_paths()
        if not paths:
            self._set_status("没有选中任何项目")
            return
        self._run_op(fileops.delete_items, paths, owner_hwnd=int(self.winId()),
                     label="移至回收站")

    def copy_selected(self) -> None:
        paths = self._selected_paths()
        if paths:
            self._clipboard = (paths, "copy")
            self._set_status(f"已复制 {len(paths)} 项")

    def cut_selected(self) -> None:
        paths = self._selected_paths()
        if paths:
            self._clipboard = (paths, "cut")
            self._set_status(f"已剪切 {len(paths)} 项")

    def paste_into_current(self) -> None:
        paths, mode = self._clipboard
        if not paths:
            self._set_status("剪贴板为空")
            return
        if mode == "cut":
            self._run_op(fileops.move_items, paths, self.current_path,
                         owner_hwnd=int(self.winId()), label="移动")
            self._clipboard = ([], "")
        else:
            self._run_op(fileops.copy_items, paths, self.current_path,
                         owner_hwnd=int(self.winId()), label="复制")

    def rename_selected(self) -> None:
        sel = self._action_targets()
        if not sel:
            self._set_status("没有选中任何项目")
            return
        e = sel[0]
        base, ext = os.path.splitext(e["name"])
        new_name, ok = QInputDialog.getText(self, "重命名", "新名称:", text=base)
        if not ok or not new_name:
            return
        if ext and not new_name.lower().endswith(ext.lower()):
            new_name = new_name + ext
        if new_name == e["name"]:
            return
        self._run_op(fileops.rename_item, e["path"], new_name,
                     owner_hwnd=int(self.winId()), label="重命名")

    def new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "新建文件夹", "文件夹名称:",
                                        text="新建文件夹")
        if not ok or not name.strip():
            return
        self._run_op(fileops.make_folder, self.current_path, name.strip(),
                     owner_hwnd=int(self.winId()), label="新建文件夹")

    # ---------- background tasks ----------
    def _run_scan(self) -> None:
        self._set_status("正在扫描…")
        self.controller.start_scan(self.current_path)
        self._watch_scan()

    def _run_dedupe(self) -> None:
        self._set_status("正在查找重复文件…")
        self.controller.start_dedupe(self.current_path)

    def _run_incremental(self) -> None:
        self._set_status("正在用变更日志增量更新…")
        self.controller.start_incremental(self.current_path)

    def _watch_scan(self) -> None:
        def poll():
            if self.controller._busy:
                QTimer.singleShot(300, poll)
            else:
                summary = self.controller.last_scan_summary or {}
                if summary.get("ok"):
                    self._set_status(
                        f"扫描完成：{summary.get('files', 0)} 文件，"
                        f"{summary.get('seconds', 0)} 秒")
                else:
                    self._set_status(summary.get("note") or "扫描结束")
                self.navigate_to(self.current_path, add_history=False)
        QTimer.singleShot(400, poll)

    # ---------- search ----------
    def _run_search(self) -> None:
        query = self.search.text().strip()
        if not query:
            self.navigate_to(self.current_path, add_history=False)
            return
        try:
            rows = self.controller.search(query, root=self.current_path)
        except Exception as exc:
            print(f"索引搜索失败: {exc}", file=sys.stderr)
            rows = []

        entries = [{
            "name": r.get("name", ""), "path": r.get("path", ""),
            "is_dir": bool(r.get("is_dir")),
            "size": int(r.get("size") or 0),
            "mtime": int(r.get("mtime_ns") or 0),
            "indexed": True,
        } for r in rows]

        if not entries:
            # The folder may never have been analysed, in which case the index
            # holds nothing and the user would see an empty result for a file
            # that is clearly there. Fall back to matching the live listing, and
            # say so, because that only covers the current folder.
            q = query.lower()
            entries = [dict(e) for e in self._entries
                       if q in e["name"].lower()]
            if entries:
                self._entries = entries
                self._fill_table(entries)
                self._set_status(f"搜索「{query}」：{len(entries)} 个结果"
                                 f"（仅当前目录，未使用索引）")
                return

        self._entries = entries
        self._fill_table(entries)
        self._set_status(f"搜索「{query}」：{len(entries)} 个结果")

    # ---------- context menu ----------
    def _show_context_menu(self, pos) -> None:
        menu = QMenu(self)
        has_sel = bool(self._selected_entries())
        if has_sel:
            menu.addAction("打开", self._activate_selected)
            menu.addSeparator()
            menu.addAction("重命名\tF2", self.rename_selected)
            menu.addAction("复制\tCtrl+C", self.copy_selected)
            menu.addAction("剪切\tCtrl+X", self.cut_selected)
            menu.addAction("移到回收站\tDel", self.delete_selected)
        menu.addAction("粘贴\tCtrl+V", self.paste_into_current)
        menu.addAction("新建文件夹", self.new_folder)
        menu.addSeparator()
        menu.addAction("刷新\tF5",
                       lambda: self.navigate_to(self.current_path, add_history=False))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _activate_selected(self) -> None:
        sel = self._selected_entries()
        if not sel:
            return
        e = sel[0]
        if e["is_dir"]:
            self.navigate_to(e["path"])
        else:
            try:
                os.startfile(e["path"])
            except OSError as exc:
                self._set_status(f"无法打开文件: {exc}")

    # ---------- UI backend switching ----------
    def switch_ui_backend(self) -> None:
        """Switch to the classic interface and restart.

        The backend is fixed at process start, so this writes the setting and
        launches a new process, then closes this window. Exposing it as a button
        keeps the rollback path available without a terminal.
        """
        from . import settings
        current = settings.get_backend()
        target = "qt" if current == "win32" else "win32"
        label = {"qt": "Qt 界面", "win32": "经典界面"}[target]

        from PySide6.QtWidgets import QMessageBox
        answer = QMessageBox.question(
            self, "切换界面",
            "切换到" + label + "并重启窗口？" + chr(10) + chr(10)
            + "当前：" + ("Qt 界面" if current == "qt" else "经典界面") + chr(10)
            + "切换后可在新窗口用「换界面」按钮切回。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if answer != QMessageBox.Yes:
            return
        if not settings.set_backend(target):
            self._set_status("切换失败：无法写入设置")
            return
        if self._launch_new_instance():
            self._set_status(f"正在切换到{label}…")
            self.close()
        else:
            self._set_status(f"已设为{label}，下次打开生效")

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
            print(f"启动新实例失败: {exc}", file=sys.stderr)
            return False

    # ---------- live refresh ---------
    def _start_watching(self, path: str) -> None:
        """Point the filesystem watcher at the current folder."""
        if self._watcher is None:
            return
        try:
            if not self._watcher.start(path):
                # Do not clobber a directory-read error: watching failing is a
                # consequence of the same access denial, and showing only the
                # watcher message would hide why the folder is empty.
                if not getattr(self, "_load_failed", False):
                    self._set_status(f"实时监听不可用：{self._watcher.error}")
        except Exception as exc:
            print(f"监听启动失败: {exc}", file=sys.stderr)

    def _drain_watch(self) -> None:
        """Reload the folder shortly after the last filesystem change.

        A single save emits several notifications, so the reload waits for a
        quiet moment instead of running once per event.
        """
        if self._watcher is None:
            return
        changes = self._watcher.drain()
        now = time.monotonic()
        if changes:
            self._pending_refresh = True
            self._last_change = now
            return
        if self._pending_refresh and (now - getattr(self, "_last_change", 0)) >= 0.25:
            self._pending_refresh = False
            self.navigate_to(self.current_path, add_history=False)

    # ---------- view mode / topmost / treemap ---------
    def _sync_columns_to_mode(self) -> None:
        """Hide the non-name columns in icon modes, show them otherwise."""
        icon_mode = self._view_mode in ("small", "big")
        for c in (1, 2, 3):
            self.table.setColumnHidden(c, icon_mode)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch)

    def cycle_view_mode(self) -> None:
        """Cycle detail -> list -> small icons -> big icons.

        Qt's QTableView only does tables, so each mode is realised by changing
        the icon size, row height and which columns are visible. That keeps one
        widget and one model instead of swapping views and losing selection.
        """
        order = ["detail", "list", "small", "big"]
        labels = {"detail": "详细信息", "list": "列表",
                  "small": "小图标", "big": "大图标"}
        self._view_mode = order[(order.index(self._view_mode) + 1) % len(order)]
        mode = self._view_mode

        if mode == "detail":
            self.table.setIconSize(QSize(16, 16))
            self.table.verticalHeader().setDefaultSectionSize(30)
            for c in range(4):
                self.table.setColumnHidden(c, False)
            self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        elif mode == "list":
            self.table.setIconSize(QSize(16, 16))
            self.table.verticalHeader().setDefaultSectionSize(26)
            for c in range(4):
                self.table.setColumnHidden(c, False)
            self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        elif mode == "small":
            self.table.setIconSize(QSize(24, 24))
            self.table.verticalHeader().setDefaultSectionSize(34)
            self.table.setColumnHidden(1, True)
            self.table.setColumnHidden(2, True)
            self.table.setColumnHidden(3, True)
        elif mode == "big":
            self.table.setIconSize(QSize(48, 48))
            self.table.verticalHeader().setDefaultSectionSize(66)
            self.table.setColumnHidden(1, True)
            self.table.setColumnHidden(2, True)
            self.table.setColumnHidden(3, True)
            self.table.setWordWrap(True)
        self._set_status(f"视图：{labels[mode]}")

    def toggle_topmost(self) -> None:
        """Pin or unpin the window above others (off by default)."""
        self._topmost = not self._topmost
        flags = self.windowFlags()
        if self._topmost:
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()
        btn = self._cmd_buttons[-1] if self._cmd_buttons else None
        if btn is not None:
            btn.setText("取消置顶" if self._topmost else "置顶")
        self._set_status("窗口已置顶" if self._topmost else "已取消置顶")

    def toggle_treemap(self) -> None:
        """Show or hide the treemap panel for the current folder.

        Visibility is tracked with an explicit flag rather than isVisible():
        a freshly parented widget reports False until it has been laid out, so
        asking the widget made the first toggle open-then-close.
        """
        from .qt_treemap import TreemapPanel
        if self._treemap is None:
            self._treemap = TreemapPanel(self)
            self._treemap.item_activated.connect(self.navigate_to)
            self._splitter.addWidget(self._treemap)

        if self._treemap_visible:
            self._treemap.hide()
            self._treemap_visible = False
            self._set_status("矩形图已关闭")
            return

        rows: list[dict] = []
        try:
            rows = self.controller.children(self.current_path, order="size")
        except Exception as exc:
            print(f"矩形图取数失败: {exc}", file=sys.stderr)
        if not rows:
            # Not indexed yet: fall back to the live listing so the panel is not
            # empty on first use.
            rows = [dict(e) for e in self._entries]
        self._treemap.set_data(self.current_path, rows, self._dark)
        self._treemap.show()
        self._treemap_visible = True
        # Three panes now: tree, table, treemap. Recompute from the widget's own
        # width because the previous sizes only described two panes.
        total = max(self._splitter.width(), 900)
        self._splitter.setSizes([int(total * 0.18), int(total * 0.52),
                                 int(total * 0.30)])
        self._set_status(f"矩形图：{self.current_path}（{len(rows)} 项）")

    # ---------- status ---------
    def _set_status(self, left: str, right: str | None = None) -> None:
        self._status_left.setText(left)
        if right is not None:
            self._status_right.setText(right)
        elif not hasattr(self, "_status_right"):
            self._status_right.setText("")


def _group_by_date(entries: list[dict]) -> list[tuple[str, list[dict]]]:
    """Split entries into Explorer's date buckets, preserving order.

    Explorer labels these 今天 / 昨天 / 本月 / 上月 / 更早 based on mtime. Folders
    are grouped the same way rather than forced to the top, which is what
    Explorer does when this grouping is active.
    """
    import time as _t

    now = _t.localtime()
    today = (now.tm_year, now.tm_mon, now.tm_mday)
    buckets: dict[str, list[dict]] = {}
    order = ["今天", "昨天", "本月", "上月", "更早", "未知"]
    for e in entries:
        ns = e.get("mtime") or 0
        if not ns:
            label = "未知"
        else:
            try:
                lt = _t.localtime(ns / 1e9)
            except (OSError, OverflowError, ValueError):
                label = "未知"
            else:
                d = (lt.tm_year, lt.tm_mon, lt.tm_mday)
                if d == today:
                    label = "今天"
                elif (lt.tm_year, lt.tm_mon) == (now.tm_year, now.tm_mon):
                    label = "本月"
                elif _months_back(lt, now) == 1:
                    label = "上月"
                else:
                    label = "更早"
                # Yesterday must be computed separately from "this month": the
                # 1st of a month makes yesterday fall into last month.
                if _is_yesterday(lt, now):
                    label = "昨天"
        buckets.setdefault(label, []).append(e)
    return [(k, buckets[k]) for k in order if k in buckets]


def _is_yesterday(lt, now) -> bool:
    import datetime as _dt
    try:
        d = _dt.date(lt.tm_year, lt.tm_mon, lt.tm_mday)
        t = _dt.date(now.tm_year, now.tm_mon, now.tm_mday)
        return (t - d).days == 1
    except ValueError:
        return False


def _months_back(lt, now) -> int:
    return (now.tm_year - lt.tm_year) * 12 + (now.tm_mon - lt.tm_mon)


def _fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    n = float(n)
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024:
            return f"{n:,.1f} {unit}"
    return f"{n:,.1f} PB"


def _fmt_time(ns: int) -> str:
    if not ns:
        return ""
    try:
        # Match Explorer's compact form so the column fits without eliding.
        lt = time.localtime(ns / 1e9)
        return time.strftime("%Y/%m/%d %H:%M", lt)
    except (OSError, OverflowError, ValueError):
        return ""


def run(args) -> int:
    """Launch the Qt interface."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_TITLE)
    app.setStyle("Fusion")

    ctl = Controller(db_path=getattr(args, "db", None))
    ctl.init_db()

    start = getattr(args, "path", None) or os.path.expanduser("~")
    win = ExplorerWindow(ctl, start)
    win.show()

    try:
        return app.exec()
    finally:
        if win.controller is not None:
            win.controller.close()
