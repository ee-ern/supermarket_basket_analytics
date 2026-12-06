"""User interfaces: the terminal menu (here) and the web dashboard (ui/dashboard.py).

The dashboard is not imported here because Streamlit runs it as a script.
"""

from src.ui.console_io import BackToMenu, ConsoleIO
from src.ui.user_interface import UserInterface

__all__ = ["BackToMenu", "ConsoleIO", "UserInterface"]
