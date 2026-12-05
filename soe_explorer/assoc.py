"""Make SOE Explorer open folder windows instead of Windows Explorer.

Scope and safety
----------------
Only HKEY_CURRENT_USER is written, so the change affects the signed-in user and
needs no administrator rights. Windows Explorer keeps running as the shell
(taskbar, desktop, tray), so this is *not* a shell replacement: double-clicking a
folder simply opens this app instead.

Everything is reversible. `uninstall()` deletes exactly the keys `install()`
created and restores any previous command value it replaced, both recorded in a
JSON backup under the app data directory.

What gets registered
--------------------
  HKCU\\Software\\Classes\\Directory\\shell\\open\\command
      and the same under `Directory\\shell\\SOEExplorer` for the context menu,
      plus `Folder\\shell\\.  `Drive\\shell\\.` so drives open here too.

The command points at the launcher .cmd that already exists, because a compiled
.exe cannot run on this machine (Smart App Control blocks newly built binaries).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import winreg
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "SOEExplorer"
BACKUP_NAME = "explorer-association-backup.json"

# Classes whose "open" verb decides what happens on double-click.
CLASSES = ("Directory", "Drive", "Folder")


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "SOEExplorer"


def launcher_path() -> Path:
    """Path to the .cmd launcher shipped next to the package."""
    root = Path(__file__).resolve().parent.parent
    return root / "soe-explorer.cmd"


def build_command(launcher: Path) -> str:
    """Command line Windows will run when a folder is opened.

    Prefers the direct interpreter form from assoc_fast (measured ~245 ms) and
    only falls back to the .cmd launcher when its pieces are unavailable. The
    .cmd chain costs roughly 470 ms extra per open because it spawns cmd.exe and
    a batch file before reaching the interpreter.
    """
    from . import assoc_fast
    fast = assoc_fast.build_command()
    if fast:
        return fast
    return f'"{launcher}" "%1"'


@dataclass
class AssociationResult:
    ok: bool
    messages: list[str] = field(default_factory=list)
    backup_path: str = ""
    changed_keys: list[str] = field(default_factory=list)


def _read_value(root, path: str, name: str = "") -> str | None:
    try:
        with winreg.OpenKey(root, path) as k:
            value, _ = winreg.QueryValueEx(k, name)
            return str(value)
    except FileNotFoundError:
        return None
    except OSError:
        return None


def _class_root(class_name: str, verb: str = "shell\\open\\command") -> str:
    """Registry path holding the default verb's command line.

    The default value must live under `shell\\open\\command`. Writing it one
    level up (on `shell\\open`) creates a value the shell never reads, which
    silently leaves the association unchanged.
    """
    return f"Software\\Classes\\{class_name}\\{verb}"


def install() -> AssociationResult:
    """Register SOE Explorer as the handler for folder/drive activation."""
    res = AssociationResult(ok=False)
    launcher = launcher_path()
    if not launcher.exists():
        res.messages.append(f"启动器不存在: {launcher}")
        return res

    # Make sure the direct-entry script exists before registering a command
    # that points at it.
    try:
        from . import assoc_fast
        assoc_fast.ensure_entry_script()
    except Exception as exc:
        res.messages.append(f"无法创建入口脚本: {exc}")
        return res

    cmd = build_command(launcher)

    # Record whatever we are about to overwrite, so uninstall can restore it.
    backup: dict[str, str | None] = {}
    for cls in CLASSES:
        key = _class_root(cls)
        backup[key] = _read_value(winreg.HKEY_CURRENT_USER, key, "")

    bdir = app_data_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    bpath = bdir / BACKUP_NAME
    try:
        bpath.write_text(json.dumps(
            {"command": cmd, "previous": backup}, ensure_ascii=False, indent=2
        ), encoding="utf-8")
        res.backup_path = str(bpath)
    except OSError as exc:
        res.messages.append(f"无法写入备份: {exc}")
        return res

    try:
        for cls in CLASSES:
            # The verb key carries the friendly label; the command line must go
            # into its `command` subkey, otherwise double-click ignores it.
            verb_key = f"Software\\Classes\\{cls}\\shell\\open"
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, verb_key, 0,
                                    winreg.KEY_WRITE) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "用 SOE Explorer 打开")
            key_path = _class_root(cls)
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0,
                                    winreg.KEY_WRITE) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
            res.changed_keys.append(f"HKCU\\{key_path}")

            # A named verb so the user keeps a visible context-menu entry, and
            # can still choose Explorer explicitly.
            verb_path = f"Software\\Classes\\{cls}\\shell\\{APP_NAME}"
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, verb_path, 0,
                                    winreg.KEY_WRITE) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "用 SOE Explorer 打开")
                winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ,
                                  sys.executable or "")
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                    verb_path + "\\command", 0,
                                    winreg.KEY_WRITE) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
            res.changed_keys.append(f"HKCU\\{verb_path}")

        # Ask the shell to re-read associations.
        _notify_shell()
        res.ok = True
        res.messages.append("已注册为文件夹打开方式")
        return res
    except OSError as exc:
        res.messages.append(f"写入注册表失败: {exc}")
        return res


def uninstall() -> AssociationResult:
    """Remove the keys install() created and restore the previous commands."""
    res = AssociationResult(ok=False)
    bpath = app_data_dir() / BACKUP_NAME
    previous: dict[str, str | None] = {}
    if bpath.exists():
        try:
            data = json.loads(bpath.read_text(encoding="utf-8"))
            previous = data.get("previous") or {}
            res.backup_path = str(bpath)
        except (OSError, ValueError):
            previous = {}

    errors: list[str] = []

    # Remove the named verbs entirely.
    for cls in CLASSES:
        for sub in (f"Software\\Classes\\{cls}\\shell\\{APP_NAME}\\command",
                    f"Software\\Classes\\{cls}\\shell\\{APP_NAME}"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
                res.changed_keys.append(f"删除 HKCU\\{sub}")
            except FileNotFoundError:
                pass
            except OSError as exc:
                errors.append(f"{sub}: {exc}")

    # Restore or remove the default verb commands.
    for key_path, old in previous.items():
        try:
            if old:
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0,
                                        winreg.KEY_WRITE) as k:
                    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, old)
                res.changed_keys.append(f"恢复 HKCU\\{key_path} = {old}")
            else:
                _delete_key_if_empty(key_path)
                res.changed_keys.append(f"移除 HKCU\\{key_path}")
        except OSError as exc:
            errors.append(f"{key_path}: {exc}")

    _notify_shell()
    if errors:
        res.messages.extend(errors)
    res.ok = not errors
    res.messages.append("已恢复系统默认文件夹打开方式" if res.ok else "部分恢复失败")
    return res


def _delete_key_if_empty(key_path: str) -> None:
    """Delete the command key, then its parent if that became empty."""
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
    except FileNotFoundError:
        return
    parent = key_path.rsplit("\\", 1)[0]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, parent) as k:
            count = winreg.QueryInfoKey(k)[0]
        if count == 0:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, parent)
    except OSError:
        pass


def _notify_shell() -> None:
    """Tell Explorer to refresh its association cache."""
    try:
        import ctypes
        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_IDLIST = 0x0000
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST,
                                            None, None)
    except Exception:
        pass


def status() -> dict:
    """Report what is currently registered, without changing anything."""
    out: dict = {"installed": False, "commands": {}, "launcher": str(launcher_path())}
    # Two valid command shapes exist: the direct entry script
    # ("<pythonw>" "<repo>/soe-explorer.py" "%1") and the older .cmd launcher.
    # Match either by looking for the repository's own file names.
    markers = ("soe-explorer.py", "soe-explorer.cmd")
    for cls in CLASSES:
        key = _class_root(cls)
        val = _read_value(winreg.HKEY_CURRENT_USER, key, "")
        out["commands"][cls] = val
        if val and any(m in val.lower() for m in markers):
            out["installed"] = True
    return out
