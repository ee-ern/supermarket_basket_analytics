"""Entry point: opens the web dashboard in your browser.

    python src/main.py                      start the dashboard (http://localhost:8501)
    python src/main.py --server.port 8502   any extra options are passed to Streamlit

Stop it with Ctrl+C in the terminal. On first start an empty database is
filled from the CSV set in config/config.yaml.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Allow `python src/main.py` from the project root as well as `python -m src.main`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ui import DASHBOARD_PATH  # noqa: E402

PROJECT_ROOT = DASHBOARD_PATH.parents[2]


def main(argv: list[str] | None = None) -> int:
    """Run `streamlit run src/ui/dashboard.py`, forwarding any extra options.

    Streamlit starts in the project folder so it always finds
    .streamlit/config.toml (theme, and no first-run email prompt), wherever
    this command is run from. Ctrl+C stops it without an error trace.
    """
    extra = sys.argv[1:] if argv is None else argv
    command = [sys.executable, "-m", "streamlit", "run", str(DASHBOARD_PATH), *extra]
    try:
        return subprocess.call(command, cwd=PROJECT_ROOT)
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
