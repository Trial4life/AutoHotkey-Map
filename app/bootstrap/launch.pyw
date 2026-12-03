"""AutoHotkey Map — portable, no-console entry point (Step 01)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from shell_core import run, show_fatal_error

if __name__ == "__main__":
    try:
        sys.exit(run())
    except Exception as exc:
        show_fatal_error(exc, HERE.parent.parent.parent)
        sys.exit(1)
