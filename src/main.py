# Starts the system: python src/main.py  (add --reload to clean and load the CSV again)

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.app import BasketApp  # noqa: E402
from src.ui import DASHBOARD_PATH  # noqa: E402

PROJECT_ROOT = DASHBOARD_PATH.parents[2]


def prepare_database(reload: bool = False, app: BasketApp | None = None) -> None:
    # backend step: load the CSV into SQLite when asked or when the database is empty
    app = app or BasketApp()
    try:
        if reload or not app.has_data():
            result = app.load_dataset()
            print("Loaded the dataset into SQLite:")
            for step, value in result.report.summary_rows():
                print(f"  {step:<38} {value}")
    finally:
        app.close()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    reload = "--reload" in args
    args = [a for a in args if a != "--reload"]
    prepare_database(reload)
    command = [sys.executable, "-m", "streamlit", "run", str(DASHBOARD_PATH), *args]
    try:
        return subprocess.call(command, cwd=PROJECT_ROOT)
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
