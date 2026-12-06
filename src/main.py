"""Entry point.

    python src/main.py                 start the interactive menu
    python src/main.py --reload        reload the CSV from config.yaml, then start the menu
    python src/main.py --data FILE     load another CSV (same columns), then start the menu
    python src/main.py --no-ui         run the pipeline, create charts + Excel report, exit
    python src/main.py --web           open the web dashboard in the browser (Streamlit)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

# Allow `python src/main.py` from the project root as well as `python -m src.main`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import __version__  # noqa: E402
from src.app import BasketApp  # noqa: E402
from src.core import BasketAppError  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Supermarket basket analytics system")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--data", type=Path, help="CSV file to load (default: config.yaml)")
    parser.add_argument("--reload", action="store_true",
                        help="reload the CSV into the database before starting")
    parser.add_argument("--no-ui", action="store_true",
                        help="run the pipeline, create charts and the Excel report, then exit")
    parser.add_argument("--web", action="store_true",
                        help="open the web dashboard in the browser instead of the terminal menu")
    return parser.parse_args(argv)


def run_web() -> int:
    """Start the Streamlit dashboard (same as: streamlit run src/ui/dashboard.py)."""
    dashboard = Path(__file__).resolve().parent / "ui" / "dashboard.py"
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(dashboard)])


def run_batch(app: BasketApp) -> None:
    """Non-interactive run: everything the menu can produce, in one go."""
    result = None if app.has_data() else app.load_dataset()   # load only if empty
    if result is not None:
        print("\n".join(result.report.summary_lines()))
    for table, count in app.db.table_counts().items():
        print(f"  {table:<20}{count:>10,}")
    charts = app.charts.create_all(app.analytics, app.graph, n=app.top_k)
    report = app.exporter.export_full_report(app.analytics, app.graph, app.top_k,
                                             app.min_pair_count, app.last_cleaning)
    print(f"Charts: {charts[0].parent}  ({len(charts)} files)")
    print(f"Excel report: {report}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.web:
        return run_web()
    try:
        app = BasketApp()
    except BasketAppError as exc:
        print(f"Start-up error: {exc}")
        return 1
    app.logger.log_action("app_start", ui=not args.no_ui)
    try:
        if args.data or args.reload:
            result = app.load_dataset(args.data)
            print("\n".join(result.report.summary_lines()))
        if args.no_ui:
            run_batch(app)
        else:
            from src.ui import UserInterface  # needs `rich`
            UserInterface(app).run()
    except BasketAppError as exc:
        app.logger.error(str(exc))
        print(f"ERROR: {exc}")
        return 1
    finally:
        app.logger.log_action("app_exit")
        app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
