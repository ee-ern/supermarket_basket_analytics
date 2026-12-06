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


def main(argv: list[str] | None = None) -> int:
    """Run `streamlit run src/ui/dashboard.py`, forwarding any extra options."""
    extra = sys.argv[1:] if argv is None else argv
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(DASHBOARD_PATH),
                            *extra])


if __name__ == "__main__":
    sys.exit(main())
