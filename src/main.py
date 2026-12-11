# Starts the system: python src/main.py
#   --reload   clean and load the CSV again
#   --queries  run the example SQL queries and save the results (no dashboard)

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


def run_queries(app: BasketApp | None = None) -> Path:
    # backend check: run the example SQL and save the results for the report
    app = app or BasketApp()
    try:
        out = app.config.path("log_file").parent / "example_queries.txt"
        blocks = []
        for title, frame in app.repository.run_example_queries().items():
            blocks.append(f"{title}\n{'-' * len(title)}\n{frame.to_string(index=False)}\n")
        out.write_text("\n".join(blocks), encoding="utf-8")
        print("\n".join(blocks))
        print(f"Saved to {out}")
        return out
    finally:
        app.close()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    reload, queries = "--reload" in args, "--queries" in args
    args = [a for a in args if a not in ("--reload", "--queries")]
    prepare_database(reload)
    if queries:
        run_queries()
        return 0
    command = [sys.executable, "-m", "streamlit", "run", str(DASHBOARD_PATH), *args]
    try:
        return subprocess.call(command, cwd=PROJECT_ROOT)
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
