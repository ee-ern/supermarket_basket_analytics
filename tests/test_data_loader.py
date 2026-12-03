"""Tests for DataLoader."""

from pathlib import Path

import pytest

from src.core.exceptions import DataValidationError
from src.data.data_loader import DataLoader

REQUIRED = ["Member_number", "Date", "itemDescription"]


def test_loads_sample_csv(sample_csv_path: Path, sample_expected: dict) -> None:
    df = DataLoader(sample_csv_path, REQUIRED).load()
    assert len(df) == sample_expected["raw_rows"]
    assert list(df.columns) == REQUIRED


def test_values_are_loaded_as_text(sample_csv_path: Path) -> None:
    # Loading everything as text means the cleaner, not pandas, decides how to
    # interpret each value (e.g. '  yogurt' keeps its spaces until cleaning).
    df = DataLoader(sample_csv_path, REQUIRED).load()
    assert "  yogurt" in set(df["itemDescription"])
    assert df["Member_number"].iloc[0] == "1001"


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError, match="not found"):
        DataLoader(tmp_path / "missing.csv", REQUIRED).load()


def test_empty_file_raises(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text("", encoding="utf-8")
    with pytest.raises(DataValidationError, match="empty"):
        DataLoader(path, REQUIRED).load()


def test_header_only_file_raises(tmp_path: Path) -> None:
    path = tmp_path / "header_only.csv"
    path.write_text("Member_number,Date,itemDescription\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="no data rows"):
        DataLoader(path, REQUIRED).load()


def test_missing_column_raises_and_names_it(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text("Member_number,Date\n1001,01-01-2015\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="itemDescription"):
        DataLoader(path, REQUIRED).load()


def test_column_names_with_spaces_are_accepted(tmp_path: Path) -> None:
    path = tmp_path / "spaced.csv"
    path.write_text(" Member_number , Date ,itemDescription\n1001,01-01-2015,soda\n",
                    encoding="utf-8")
    df = DataLoader(path, REQUIRED).load()
    assert list(df.columns) == REQUIRED


def test_extra_columns_are_dropped(tmp_path: Path) -> None:
    path = tmp_path / "extra.csv"
    path.write_text("Member_number,Date,itemDescription,Notes\n1001,01-01-2015,soda,x\n",
                    encoding="utf-8")
    df = DataLoader(path, REQUIRED).load()
    assert list(df.columns) == REQUIRED


def test_from_config_uses_configured_path(tmp_config) -> None:
    loader = DataLoader.from_config(tmp_config)
    assert loader.path == tmp_config.path("raw_data")
    assert loader.required_columns == tmp_config.required_columns
