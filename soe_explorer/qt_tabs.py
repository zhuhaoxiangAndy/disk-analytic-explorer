"""Tab bar support for the Qt build.

Explorer's tabs each keep their own folder, history and scroll position. Rather
than instancing a whole window per tab (expensive, and Qt widgets cannot be
moved between windows cleanly), each tab stores a lightweight session record and
the single list is repopulated when the tab is activated.

That keeps memory flat regardless of how many tabs are open, which matters given
the Qt build already costs ~98 MB before any content.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class TabSession:
    """Everything one tab needs to be restored."""

    path: str
    history: list[str] = field(default_factory=list)
    history_index: int = -1
    scroll: int = 0
    title: str = ""

    def display_title(self) -> str:
        if self.title:
            return self.title
        name = os.path.basename(self.path.rstrip("\\/"))
        return name or self.path


class TabManager:
    """Ordered collection of tab sessions with an active index.

    Kept deliberately free of Qt types so it can be unit-tested without a
    QApplication.
    """

    def __init__(self, initial_path: str):
        self._tabs: list[TabSession] = [TabSession(path=initial_path)]
        self._active = 0

    # ---------- queries ----------
    def count(self) -> int:
        return len(self._tabs)

    def active_index(self) -> int:
        return self._active

    def active(self) -> TabSession:
        return self._tabs[self._active]

    def tabs(self) -> list[TabSession]:
        return list(self._tabs)

    # ---------- mutation ----------
    def add(self, path: str | None = None) -> int:
        """Open a new tab (defaults to the active tab's folder) and focus it."""
        base = path or self._tabs[self._active].path
        self._tabs.append(TabSession(path=base))
        self._active = len(self._tabs) - 1
        return self._active

    def close(self, index: int | None = None) -> bool:
        """Close a tab. Refuses to close the last one.

        Returns True when the active tab changed as a result, so the caller knows
        whether to reload the list.
        """
        idx = self._active if index is None else index
        if not (0 <= idx < len(self._tabs)):
            return False
        if len(self._tabs) == 1:
            return False
        was_active = (idx == self._active)
        self._tabs.pop(idx)
        if idx < self._active:
            self._active -= 1
        elif idx == self._active:
            self._active = min(idx, len(self._tabs) - 1)
        return was_active or idx < self._active + 1

    def activate(self, index: int) -> bool:
        """Focus a tab. Returns True when the active tab actually changed."""
        if not (0 <= index < len(self._tabs)):
            return False
        if index == self._active:
            return False
        self._active = index
        return True

    def set_path(self, path: str) -> None:
        self._tabs[self._active].path = path

    def next_tab(self) -> int:
        return self.activate((self._active + 1) % len(self._tabs)) and \
            self._active or self._active

    def prev_tab(self) -> int:
        self._active = (self._active - 1) % len(self._tabs)
        return self._active
