"""Load and validate the project's YAML configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from src.core.exceptions import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"

VALID_DUPLICATE_POLICIES = {"aggregate_quantity", "drop", "keep"}
VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
COLUMN_ROLES = ("member", "date", "item")   # fields every basket dataset must provide

# Settings that must be whole numbers, with their smallest allowed value.
WHOLE_NUMBER_SETTINGS: dict[tuple[str, str], int] = {
    ("analytics", "top_k"): 1,
    ("analytics", "min_cooccurrence_count"): 1,
    ("logging", "max_bytes"): 0,
    ("logging", "backup_count"): 0,
}

# Section -> keys that must be present for the application to run.
REQUIRED_KEYS: dict[str, set[str]] = {
    "paths": {"raw_data", "processed_data", "database", "schema_dir", "charts_dir",
              "exports_dir", "log_file"},
    "dataset": {"columns"},
    "cleaning": {"date_format", "duplicate_policy"},
    "analytics": {"top_k", "min_cooccurrence_count"},
    "logging": {"level", "console_level", "max_bytes", "backup_count"},
}


class ConfigManager:
    """Reads config.yaml once, validates it, and exposes typed accessors.

    Validating at start-up means a typo in the config fails immediately with a
    clear message, instead of surfacing later as an obscure KeyError deep in
    the cleaning or database code.
    """

    def __init__(self, config_path: str | Path = DEFAULT_CONFIG_PATH,
                 project_root: str | Path = PROJECT_ROOT) -> None:
        self.config_path = Path(config_path)
        self.project_root = Path(project_root)
        self._config = self._load()
        self._validate()

    # ------------------------------------------------------------------ loading
    def _load(self) -> dict[str, Any]:
        if not self.config_path.is_file():
            raise ConfigError(f"Config file not found: {self.config_path}")
        try:
            with self.config_path.open(encoding="utf-8") as handle:
                data = yaml.safe_load(handle)
        except yaml.YAMLError as exc:
            raise ConfigError(f"Config file is not valid YAML: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError("Config file must contain a mapping of sections.")
        return data

    def _validate(self) -> None:
        """Run every check; the first problem found stops start-up with a clear message."""
        self._check_sections()
        self._check_choices()
        self._check_whole_numbers()
        self._check_columns()

    def _check_sections(self) -> None:
        for section, keys in REQUIRED_KEYS.items():
            values = self._config.get(section)
            if not isinstance(values, dict):
                raise ConfigError(f"Missing config section: '{section}'")
            missing = keys - values.keys()
            if missing:
                raise ConfigError(f"Missing keys in '{section}': {sorted(missing)}")

    def _check_choices(self) -> None:
        policy = self.get("cleaning", "duplicate_policy")
        if policy not in VALID_DUPLICATE_POLICIES:
            raise ConfigError(f"Invalid duplicate_policy '{policy}'. "
                              f"Choose one of {sorted(VALID_DUPLICATE_POLICIES)}.")
        for key in ("level", "console_level"):
            level = str(self.get("logging", key)).upper()
            if level not in VALID_LOG_LEVELS:
                raise ConfigError(f"Invalid logging.{key} '{level}'.")

    def _check_whole_numbers(self) -> None:
        for (section, key), minimum in WHOLE_NUMBER_SETTINGS.items():
            value = self.get(section, key)
            if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
                raise ConfigError(f"{section}.{key} must be a whole number >= {minimum}.")

    def _check_columns(self) -> None:
        columns = self.get("dataset", "columns")
        if not isinstance(columns, dict) or set(columns) != set(COLUMN_ROLES):
            raise ConfigError(f"dataset.columns must map exactly {list(COLUMN_ROLES)} "
                              "to CSV header names.")
        names = [str(name).strip() for name in columns.values()]
        if any(not name for name in names) or len(set(names)) != len(names):
            raise ConfigError("dataset.columns must give three different, non-empty names.")

    # ---------------------------------------------------------------- accessors
    def get(self, section: str, key: str) -> Any:
        """Return a raw config value, e.g. get('analytics', 'top_k')."""
        try:
            return self._config[section][key]
        except KeyError as exc:
            raise ConfigError(f"Unknown config value: {section}.{key}") from exc

    def path(self, key: str) -> Path:
        """Return a path from the 'paths' section as an absolute Path."""
        path = Path(self.get("paths", key))
        return path if path.is_absolute() else self.project_root / path

    def ensure_output_dirs(self) -> None:
        """Create output folders (and the log/database parents) if missing."""
        for key in ("charts_dir", "exports_dir"):
            self.path(key).mkdir(parents=True, exist_ok=True)
        for key in ("log_file", "database", "processed_data"):
            self.path(key).parent.mkdir(parents=True, exist_ok=True)

    @property
    def date_format(self) -> str:
        return self.get("cleaning", "date_format")

    @property
    def duplicate_policy(self) -> str:
        return self.get("cleaning", "duplicate_policy")

    @property
    def column_map(self) -> dict[str, str]:
        """{'member': <CSV header>, 'date': <CSV header>, 'item': <CSV header>}."""
        columns = self.get("dataset", "columns")
        return {role: str(columns[role]).strip() for role in COLUMN_ROLES}

    @property
    def required_columns(self) -> list[str]:
        """The CSV headers the loader must find, in member, date, item order."""
        return list(self.column_map.values())

    @property
    def top_k(self) -> int:
        return self.get("analytics", "top_k")

    @property
    def min_cooccurrence_count(self) -> int:
        return self.get("analytics", "min_cooccurrence_count")
