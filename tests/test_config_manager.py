"""Tests for ConfigManager."""

from pathlib import Path

import pytest

from src.core.config_manager import ConfigManager
from src.core.exceptions import BasketAppError, ConfigError


def test_project_config_loads() -> None:
    config = ConfigManager()
    assert config.date_format == "%d-%m-%Y"
    assert config.required_columns == ["Member_number", "Date", "itemDescription"]
    assert config.duplicate_policy in {"aggregate_quantity", "drop", "keep"}


def test_paths_are_absolute_and_under_project_root(tmp_path: Path, tmp_config) -> None:
    raw = tmp_config.path("raw_data")
    assert raw.is_absolute()
    assert raw == tmp_path / "data/raw/Supermarket_dataset_PAI.csv"


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        ConfigManager(tmp_path / "nope.yaml")


def test_invalid_yaml_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("paths: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        ConfigManager(path)


def test_missing_section_raises(config_data, write_config) -> None:
    del config_data["cleaning"]
    with pytest.raises(ConfigError, match="cleaning"):
        ConfigManager(write_config(config_data))


def test_missing_key_raises(config_data, write_config) -> None:
    del config_data["paths"]["database"]
    with pytest.raises(ConfigError, match="database"):
        ConfigManager(write_config(config_data))


def test_invalid_duplicate_policy_raises(config_data, write_config) -> None:
    config_data["cleaning"]["duplicate_policy"] = "undecided"
    with pytest.raises(ConfigError, match="duplicate_policy"):
        ConfigManager(write_config(config_data))


@pytest.mark.parametrize("bad_value", [-1, "ten", True])
def test_invalid_top_k_raises(config_data, write_config, bad_value) -> None:
    config_data["analytics"]["top_k"] = bad_value
    with pytest.raises(ConfigError, match="top_k"):
        ConfigManager(write_config(config_data))


def test_config_error_is_an_app_error() -> None:
    # The CLI relies on catching BasketAppError for every expected failure.
    assert issubclass(ConfigError, BasketAppError)


def test_ensure_output_dirs_creates_folders(tmp_config) -> None:
    tmp_config.ensure_output_dirs()
    assert tmp_config.path("charts_dir").is_dir()
    assert tmp_config.path("exports_dir").is_dir()
    assert tmp_config.path("log_file").parent.is_dir()
