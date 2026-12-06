"""Supermarket basket data management and AI-ready analytics system.

Packages (each __init__ lists what it offers to the rest of the system):
    core        configuration, activity logging, exception types
    data        loading and cleaning the raw CSV
    db          SQLite schema, connection and the repository (all SQL)
    algorithms  item co-occurrence graph and ranking strategies
    services    analytics, charts and report exports
    ui          terminal menu and web dashboard
"""

__version__ = "1.0.0"
