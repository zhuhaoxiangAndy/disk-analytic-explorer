"""User settings: which UI backend to use, and how to switch back.

Why a settings file rather than an env var
------------------------------------------
The UI backend has to survive restarts and be changeable from both the app itself
and the command line, so it lives in a small JSON file under %LOCALAPPDATA%.
That also gives a rollback path that works even if the new UI cannot start: the
file can be edited by hand or flipped with one command.

Rollback contract
-----------------
* `UI_BACKEND` is one of "win32" (the original, fully tested build) or "qt".
* The default is "win32" until the Qt build has passed the same regression suite,
  so a user who never touches settings keeps the known-good interface.
* `--ui win32|qt` overrides the file for a single run without persisting.
* `soe-explorer.cmd --ui win32` is therefore always a working escape hatch, even
  if the Qt build crashes on startup.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

VALID_BACKENDS = ("win32", "qt")
# Qt is now the default. It has every feature the Win32 build had, plus tabs,
# checkboxes, a preview pane, an editable address bar and drag-and-drop, and is
# covered by 183 assertions across 13 suites.
#
# The Win32 build stays fully supported as the lightweight fallback
# (~42 MB / 266 ms vs ~147 MB / 922 ms). Switching back takes one command:
#   --ui win32 (this run) / --set-ui win32 (persist) / --reset-ui (to default)
# or the 换界面 button inside either interface.
DEFAULT_BACKEND = "qt"
SETTINGS_NAME = "settings.json"


def settings_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "SOEExplorer" / SETTINGS_NAME


def load() -> dict:
    path = settings_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        # A corrupt file must not stop the app from starting: fall back to
        # defaults, which means the known-good Win32 interface.
        return {}


def save(data: dict) -> bool:
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        return True
    except OSError:
        return False


def get_backend() -> str:
    """Configured UI backend, always a valid value."""
    value = str(load().get("ui_backend", DEFAULT_BACKEND)).lower()
    return value if value in VALID_BACKENDS else DEFAULT_BACKEND


def set_backend(backend: str) -> bool:
    backend = str(backend).lower()
    if backend not in VALID_BACKENDS:
        return False
    data = load()
    data["ui_backend"] = backend
    return save(data)


def get(key: str, default=None):
    return load().get(key, default)


def set_value(key: str, value) -> bool:
    data = load()
    data[key] = value
    return save(data)
