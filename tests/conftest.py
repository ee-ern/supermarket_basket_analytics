"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from src.core.config_manager import DEFAULT_CONFIG_PATH, ConfigManager

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_csv_path() -> Path:
    """16 rows with 2 duplicates, messy item names and one invalid date (31-02-2015)."""
    return FIXTURES_DIR / "sample_baskets.csv"


@pytest.fixture
def sample_expected() -> dict[str, int]:
    """Worked out by hand for sample_baskets.csv."""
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
