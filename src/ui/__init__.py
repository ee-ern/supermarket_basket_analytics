"""Web dashboard. dashboard.py has the pages, web_components.py the charts and tables."""

from pathlib import Path

DASHBOARD_PATH = Path(__file__).resolve().with_name("dashboard.py")

__all__ = ["DASHBOARD_PATH"]
