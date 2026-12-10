# Path to the dashboard, used by main.py to start Streamlit.

from pathlib import Path

DASHBOARD_PATH = Path(__file__).resolve().with_name("dashboard.py")

__all__ = ["DASHBOARD_PATH"]
