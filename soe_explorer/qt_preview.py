"""Preview pane for the Qt build.

Explorer's preview pane shows text and images inline so you can confirm a file is
the right one without opening it. That is a core part of the look being copied.

Design notes
------------
* Nothing is rendered eagerly: the pane only reads a file when the selection
  changes, and caps how much it reads, so a 4 GB video cannot stall the UI.
* Binary files are detected and summarised rather than dumped, because writing
  raw bytes into a text widget produces a wall of replacement characters.
* Image decoding goes through QPixmap, which returns a null pixmap on failure
  instead of raising.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPixmap, QImageReader, QFont
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QTextEdit,
                               QScrollArea, QSizePolicy)

# Read at most this many bytes for a text preview. Enough for a glance, small
# enough that opening a log file cannot hang the window.
MAX_TEXT_BYTES = 64 * 1024
# Images larger than this on disk are summarised instead of decoded.
MAX_IMAGE_BYTES = 32 * 1024 * 1024

TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".log", ".ini", ".cfg", ".conf", ".json",
    ".xml", ".yaml", ".yml", ".toml", ".csv", ".tsv", ".py", ".js", ".ts",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".go", ".rs", ".rb", ".php",
    ".html", ".htm", ".css", ".scss", ".sql", ".sh", ".bat", ".cmd", ".ps1",
    ".gitignore", ".gitattributes", ".env", ".properties", ".gradle",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".ico", ".tif",
              ".tiff", ".svg"}


def _human(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    v = float(n)
    for unit in ("KB", "MB", "GB", "TB"):
        v /= 1024.0
        if v < 1024:
            return f"{v:,.1f} {unit}"
    return f"{v:,.1f} PB"


class PreviewPane(QWidget):
    """Right-hand pane showing a preview of the selected file."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(240)
        self._dark = True
        self._path = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self._title = QLabel("选择要预览的文件")
        f = self._title.font()
        f.setBold(True)
        self._title.setFont(f)
        self._title.setWordWrap(True)
        layout.addWidget(self._title)

        self._meta = QLabel("")
        self._meta.setWordWrap(True)
        layout.addWidget(self._meta)

        # Image view and text view share the space; only one is visible.
        self._image = QLabel()
        self._image.setAlignment(Qt.AlignCenter)
        self._image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self._image.setMinimumSize(QSize(1, 1))
        self._image.hide()
        layout.addWidget(self._image, 1)

        self._text = QTextEdit()
        self._text.setReadOnly(True)
        self._text.setLineWrapMode(QTextEdit.NoWrap)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSizeF(9.0)
        self._text.setFont(mono)
        layout.addWidget(self._text, 1)

        self.clear()

    # ---------- theme ----------
    def set_dark(self, dark: bool) -> None:
        self._dark = dark
        if dark:
            self._title.setStyleSheet("color:#E8E8E8;")
            self._meta.setStyleSheet("color:#9A9A9A; font-size:11px;")
            self._text.setStyleSheet(
                "background:#202020; color:#D0D0D0; border:none;")
        else:
            self._title.setStyleSheet("color:#1A1A1A;")
            self._meta.setStyleSheet("color:#6A6A6A; font-size:11px;")
            self._text.setStyleSheet(
                "background:#FFFFFF; color:#202020; border:none;")

    # ---------- content ----------
    def clear(self) -> None:
        self._path = ""
        self._title.setText("选择要预览的文件")
        self._meta.setText("")
        self._image.hide()
        self._image.clear()
        self._text.clear()
        self._text.show()

    def show_entry(self, entry: dict | None) -> None:
        """Render a preview for one entry (folder, image, text or summary)."""
        if not entry:
            self.clear()
            return
        path = entry.get("path") or ""
        name = entry.get("name") or os.path.basename(path)
        if not path or not os.path.exists(path):
            self.clear()
            return
        if path == self._path:
            return
        self._path = path
        self._title.setText(name)

        try:
            st = os.stat(path, follow_symlinks=False)
            size = st.st_size
        except OSError as exc:
            self._meta.setText(f"无法读取：{exc.strerror}")
            self._text.setPlainText("")
            self._image.hide()
            self._text.show()
            return

        if entry.get("is_dir") or os.path.isdir(path):
            self._show_folder(path)
            return

        ext = os.path.splitext(name)[1].lower()
        self._meta.setText(f"{_human(size)}   {ext.upper() or '文件'}")

        if ext in IMAGE_EXTS:
            if self._show_image(path, size):
                return
        if ext in TEXT_EXTS or self._looks_like_text(path):
            if self._show_text(path, size):
                return
        self._show_summary(path, size)

    # ---------- specialised views ----------
    def _show_folder(self, path: str) -> None:
        try:
            with os.scandir(path) as it:
                entries = list(it)
        except OSError as exc:
            self._meta.setText(f"无法读取目录：{exc.strerror}")
            return
        dirs = sum(1 for e in entries if e.is_dir(follow_symlinks=False))
        files = len(entries) - dirs
        self._meta.setText(f"文件夹   {dirs} 个文件夹，{files} 个文件")
        self._image.hide()
        self._text.show()
        names = sorted(e.name for e in entries)[:200]
        self._text.setPlainText("\n".join(names) if names else "（空文件夹）")

    def _show_image(self, path: str, size: int) -> bool:
        if size > MAX_IMAGE_BYTES:
            return False
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        # Downscale while decoding so a huge photo does not allocate a full-size
        # buffer just to be shrunk for display.
        target = self._image.size()
        if target.width() > 8 and target.height() > 8:
            reader.setScaledSize(reader.size().scaled(
                target, Qt.KeepAspectRatio))
        img = reader.read()
        if img.isNull():
            return False
        self._text.hide()
        self._image.show()
        self._image.setPixmap(QPixmap.fromImage(img))
        return True

    def _looks_like_text(self, path: str) -> bool:
        """Sniff for NUL bytes, which reliably mark a binary file."""
        try:
            with open(path, "rb") as fh:
                chunk = fh.read(2048)
        except OSError:
            return False
        return b"\x00" not in chunk

    def _show_text(self, path: str, size: int) -> bool:
        try:
            with open(path, "rb") as fh:
                raw = fh.read(MAX_TEXT_BYTES)
        except OSError:
            return False
        if b"\x00" in raw[:2048]:
            return False
        for enc in ("utf-8", "gbk", "utf-16", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        else:
            return False
        self._image.hide()
        self._text.show()
        if size > MAX_TEXT_BYTES:
            text += f"\n\n…（仅显示前 {_human(MAX_TEXT_BYTES)}，共 {_human(size)}）"
        self._text.setPlainText(text)
        return True

    def _show_summary(self, path: str, size: int) -> None:
        self._image.hide()
        self._text.show()
        try:
            import time as _t
            st = os.stat(path, follow_symlinks=False)
            mtime = _t.strftime("%Y-%m-%d %H:%M:%S",
                                _t.localtime(st.st_mtime))
        except OSError:
            mtime = "未知"
        self._text.setPlainText(
            f"{os.path.basename(path)}\n\n"
            f"大小：{_human(size)}\n"
            f"修改：{mtime}\n"
            f"位置：{os.path.dirname(path)}\n\n"
            f"该类型没有内置预览。"
        )
