"""Tests for ConfigManager."""

from pathlib import Path

import pytest
import yaml

from src.config_manager import DEFAULT_CONFIG_PATH, ConfigError, ConfigManager


def write_config(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


@pytest.fixture
def valid_data() -> dict:
    return yaml.safe_load(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))


def test_project_config_loads() -> None:
    config = ConfigManager()
    assert config.date_format == "%d-%m-%Y"
    assert config.required_columns == ["Member_number", "Date", "itemDescription"]
    assert config.duplicate_policy in {"aggregate_quantity", "drop", "keep"}


def test_paths_are_absolute_and_under_project_root(tmp_path: Path, valid_data: dict) -> None:
    config = ConfigManager(write_config(tmp_path, valid_data), project_root=tmp_path)
    raw = config.path("raw_data")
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


def test_missing_section_raises(tmp_path: Path, valid_data: dict) -> None:
    del valid_data["cleaning"]
    with pytest.raises(ConfigError, match="cleaning"):
        ConfigManager(write_config(tmp_path, valid_data))


def test_missing_key_raises(tmp_path: Path, valid_data: dict) -> None:
    del valid_data["paths"]["database"]
    with pytest.raises(ConfigError, match="database"):
        ConfigManager(write_config(tmp_path, valid_data))


def test_invalid_duplicate_policy_raises(tmp_path: Path, valid_data: dict) -> None:
    valid_data["cleaning"]["duplicate_policy"] = "undecided"
    with pytest.raises(ConfigError, match="duplicate_policy"):
        ConfigManager(write_config(tmp_path, valid_data))


@pytest.mark.parametrize("bad_value", [-1, "ten", True])
def test_invalid_top_k_raises(tmp_path: Path, valid_data: dict, bad_value) -> None:
    valid_data["analytics"]["top_k"] = bad_value
    with pytest.raises(ConfigError, match="top_k"):
        ConfigManager(write_config(tmp_path, valid_data))


def test_ensure_output_dirs_creates_folders(tmp_path: Path, valid_data: dict) -> None:
    config = ConfigManager(write_config(tmp_path, valid_data), project_root=tmp_path)
    config.ensure_output_dirs()
    assert config.path("charts_dir").is_dir()
    assert config.path("exports_dir").is_dir()
    assert config.path("log_file").parent.is_dir()
