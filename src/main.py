"""Starts the web dashboard: python src/main.py"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ui import DASHBOARD_PATH  # noqa: E402

PROJECT_ROOT = DASHBOARD_PATH.parents[2]


def main(argv: list[str] | None = None) -> int:
    """Run the dashboard with Streamlit; extra arguments are passed on to it."""
    extra = sys.argv[1:] if argv is None else argv
    command = [sys.executable, "-m", "streamlit", "run", str(DASHBOARD_PATH), *extra]
    try:
        return subprocess.call(command, cwd=PROJECT_ROOT)
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
