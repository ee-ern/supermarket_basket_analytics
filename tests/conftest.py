"""Shared pytest fixtures, available to every test file automatically."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml

from src.core.config_manager import DEFAULT_CONFIG_PATH, ConfigManager

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# --------------------------------------------------------------------- data
@pytest.fixture
def sample_csv_path() -> Path:
    """A 16-row CSV that deliberately contains every data problem we handle.

    Row-by-row traps:
      - 1001 / 01-01-2015 / whole milk appears twice   -> exact duplicate
      - 1003 / 20-03-2015 / soda appears twice         -> exact duplicate
      - 'Whole Milk', 'whole   milk', '  yogurt',
        'cream cheese ' and 'UHT-milk'                 -> name standardisation
      - 1004 / 31-02-2015                              -> invalid date
    """
    return FIXTURES_DIR / "sample_baskets.csv"


@pytest.fixture
def sample_expected() -> dict[str, int]:
    """Results worked out by hand for sample_baskets.csv.

    Cleaning order: standardise names -> drop invalid dates -> aggregate
    duplicates into a quantity column (duplicate_policy = aggregate_quantity).
    """
    return {
        "raw_rows": 16,
        "invalid_dates": 1,
        "rows_after_date_check": 15,
        "duplicate_rows": 2,          # extra copies, not counting the first
        "rows_after_aggregation": 13,
        "total_quantity": 15,
        "members": 5,
        "items": 7,                   # whole milk, rolls/buns, yogurt, cream cheese,
                                      # soda, tropical fruit, uht-milk
        "baskets": 6,
    }


# ------------------------------------------------------------------- config
@pytest.fixture
def config_data() -> dict:
    """A fresh, editable copy of the real config.yaml contents."""
    return yaml.safe_load(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def write_config(tmp_path: Path) -> Callable[[dict], Path]:
    """Write a config dict to a temporary YAML file and return its path."""
    def _write(data: dict) -> Path:
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        return path
    return _write


@pytest.fixture
def tmp_config(tmp_path: Path, config_data: dict,
               write_config: Callable[[dict], Path]) -> ConfigManager:
    """A ConfigManager whose paths all point inside a throwaway folder."""
    return ConfigManager(write_config(config_data), project_root=tmp_path)


# ----------------------------------------------------------------- database
@pytest.fixture
def memory_db() -> Iterator[sqlite3.Connection]:
    """An empty in-memory SQLite database with foreign keys enforced."""
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    yield connection
    connection.close()
