"""Shared helpers for tests: build objects from config.yaml, not from copied values.

The sample CSV (tests/fixtures/sample_baskets.csv) uses the same headers as
the real dataset, so tests read the column names and date format from the
project config. If config.yaml changes, the tests follow it automatically.
"""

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
