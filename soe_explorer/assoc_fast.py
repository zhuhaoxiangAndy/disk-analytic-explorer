"""Locating the fastest reliable way to start the app from a shell invocation.

The registered folder handler runs with an arbitrary working directory (Explorer
passes its own). That rules out `-m soe_explorer`, because `-m` resolves modules
from the current directory: it only worked in testing because the test set
`cwd=<repo>`.

So the handler is built as:

    "<pythonw.exe>" "<repo>/soe-explorer.py" "<folder>"

* pythonw.exe instead of python.exe: no console window flashes on every open,
  and it starts slightly faster.
* an absolute script path instead of `-m`: independent of the working directory.
* the script itself puts its own directory on sys.path, so the package is found
  no matter where it is launched from.

Measured on this machine: ~244 ms versus ~712-864 ms for the .cmd chain.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ENTRY_SCRIPT_NAME = "soe-explorer.py"


def repo_root() -> Path:
    """Repository/installation root that contains the package."""
    return Path(__file__).resolve().parent.parent


def entry_script() -> Path:
    return repo_root() / ENTRY_SCRIPT_NAME


def pythonw() -> Path | None:
    """The windowed interpreter, falling back to whatever is running us."""
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    if candidate.exists():
        return candidate
    return exe if exe.exists() else None


def build_command(folder_placeholder: str = "%1") -> str | None:
    """Return the command line to register, or None if the pieces are missing."""
    py = pythonw()
    script = entry_script()
    if py is None or not script.exists():
        return None
    return f'"{py}" "{script}" "{folder_placeholder}"'


def is_fast_command(cmd: str | None) -> bool:
    """True when a registered command already uses the direct form."""
    if not cmd:
        return False
    return ENTRY_SCRIPT_NAME.lower() in cmd.lower()


def entry_script_source() -> str:
    """Contents for the entry script (kept here so it can be regenerated)."""
    return '''"""SOE Explorer entry point.

Launched by the registered folder handler as:

    "<pythonw.exe>" "<this file>" "<folder>"

Kept as a standalone script (rather than `-m soe_explorer`) so it works
regardless of the working directory the shell happens to use.
"""

import sys
from pathlib import Path

# Make the package importable no matter where this is launched from.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from soe_explorer.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
'''


def ensure_entry_script() -> Path:
    """Create the entry script if it is missing. Returns its path."""
    script = entry_script()
    if not script.exists():
        script.write_text(entry_script_source(), encoding="utf-8")
    return script
