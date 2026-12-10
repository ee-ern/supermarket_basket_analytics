"""Test helpers. Column names and date format come from config.yaml."""

from __future__ import annotations

from src.core.config_manager import ConfigManager
from src.data.data_cleaner import DataCleaner

CONFIG = ConfigManager()
COLUMNS = CONFIG.column_map                 # {'member': ..., 'date': ..., 'item': ...}
REQUIRED = CONFIG.required_columns          # the CSV headers, in member, date, item order


def make_cleaner(duplicate_policy: str | None = None) -> DataCleaner:
    """A DataCleaner using the project config, optionally with another policy."""
    return DataCleaner(CONFIG.date_format, duplicate_policy or CONFIG.duplicate_policy,
                       COLUMNS)
