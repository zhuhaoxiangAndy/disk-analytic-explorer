"""SOE Explorer entry point.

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
