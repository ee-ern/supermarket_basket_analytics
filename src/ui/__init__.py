"""The web dashboard (Streamlit). main.py starts it with `streamlit run DASHBOARD_PATH`.

dashboard.py holds the pages; web_components.py the reusable charts and tables.
"""

from pathlib import Path

DASHBOARD_PATH = Path(__file__).resolve().with_name("dashboard.py")

__all__ = ["DASHBOARD_PATH"]
