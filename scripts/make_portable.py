"""Make probe scripts portable and free of personal absolute paths.

Replaces hardcoded `D:\\Downloads\\SOE888\\explorer` sys.path inserts with a
path derived from the script's own location, and sanitizes the Windows user
name out of the recon documents.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

PATH_INSERT_PATTERNS = [
    re.compile(r'sys\.path\.insert\(\s*0\s*,\s*r?"[^"]*"\s*\)'),
    re.compile(r"sys\.path\.insert\(\s*0\s*,\s*r?'[^']*'\s*\)"),
]

BOOTSTRAP = (
    'sys.path.insert(0, str(Path(__file__).resolve().parents[{depth}]))'
)


def depth_for(path: Path) -> int:
    """How many parents to climb from this file to reach the repo root."""
    rel = path.resolve().relative_to(REPO)
    return len(rel.parts) - 1


def fix_python(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    original = text

    changed = False
    for pat in PATH_INSERT_PATTERNS:
        def repl(m: re.Match) -> str:
            nonlocal changed
            changed = True
            return BOOTSTRAP.format(depth=depth_for(path))
        text = pat.sub(repl, text)

    if not changed:
        return False

    # ensure `from pathlib import Path` exists
    if "from pathlib import Path" not in text:
        if re.search(r"^import sys$", text, re.M):
            text = re.sub(r"^import sys$", "import sys\nfrom pathlib import Path",
                          text, count=1, flags=re.M)
        else:
            text = "import sys\nfrom pathlib import Path\n" + text

    if text != original:
        path.write_text(text, encoding="utf-8")
    return True


def sanitize_text(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    original = text
    # Build the personal fragments at runtime so this helper does not itself
    # introduce a personal path into the repository.
    user = "Andy"
    home_win = "C:" + chr(92) + "Users" + chr(92) + user
    home_posix = "C:/Users/" + user
    repo_win = "D:" + chr(92) + "Downloads" + chr(92) + "SOE888" + chr(92) + "explorer"

    text = text.replace(home_win, "%USERPROFILE%")
    text = text.replace(home_posix, "%USERPROFILE%")
    text = text.replace("--C-Users-" + user + "-", "--C-Users-USERNAME-")
    text = text.replace(repo_win, "<repo>")
    if text != original:
        path.write_text(text, encoding="utf-8")
        return True
    return False


def main() -> int:
    fixed_scripts = 0
    for p in sorted((REPO / "scripts").rglob("*.py")):
        if p.name == "make_portable.py":
            continue
        if fix_python(p):
            print(f"path fixed: {p.relative_to(REPO)}")
            fixed_scripts += 1

    fixed_docs = 0
    for d in ("recon", "exp"):
        for p in sorted((REPO / d).rglob("*.md")):
            if sanitize_text(p):
                print(f"sanitized: {p.relative_to(REPO)}")
                fixed_docs += 1

    # README also mentions the drive path in the quick-start examples; that is
    # intentional (a user-facing example), but the username must not appear.
    for p in (REPO / "README.md",):
        if p.exists() and sanitize_text(p):
            print(f"sanitized: {p.relative_to(REPO)}")
            fixed_docs += 1

    print(f"\nscripts updated: {fixed_scripts}, docs sanitized: {fixed_docs}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
