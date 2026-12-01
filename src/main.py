"""Main entry point for the supermarket basket system."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow `python src/main.py` from the project root as well as `python -m src.main`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.activity_logger import ActivityLogger  # noqa: E402
from src.core.config_manager import ConfigError, ConfigManager  # noqa: E402


def main() -> int:
    try:
        config = ConfigManager()
    except ConfigError as exc:
        print(f"Configuration error: {exc}")
        return 1

    config.ensure_output_dirs()
    logger = ActivityLogger.from_config(config)
    logger.log_action("app_start", config=str(config.config_path))

    print(f"Project ready at: {config.project_root}")
    dataset_path = config.path("raw_data")
    if not dataset_path.is_file():
        logger.error(f"Dataset not found at {dataset_path}")
        print("WARNING: Dataset not found!")
        return 1

    logger.info(f"Dataset located at {dataset_path}")
    print("Dataset successfully located!")
    print(f"Duplicate policy: {config.duplicate_policy}")
    print(f"Activity log: {config.path('log_file')}")
    logger.log_action("app_exit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
