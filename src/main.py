"""Main entry point for the supermarket basket system."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow `python src/main.py` from the project root as well as `python -m src.main`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.activity_logger import ActivityLogger  # noqa: E402
from src.core.config_manager import ConfigError, ConfigManager  # noqa: E402
from src.core.exceptions import BasketAppError  # noqa: E402
from src.data.data_cleaner import DataCleaner  # noqa: E402
from src.data.data_loader import DataLoader  # noqa: E402
from src.db.basket_repository import BasketRepository  # noqa: E402
from src.db.database_manager import DatabaseManager  # noqa: E402


def main() -> int:
    try:
        config = ConfigManager()
    except ConfigError as exc:
        print(f"Configuration error: {exc}")
        return 1

    config.ensure_output_dirs()
    logger = ActivityLogger.from_config(config)
    logger.log_action("app_start", config=str(config.config_path))

    try:
        raw = DataLoader.from_config(config).load()
        result = DataCleaner.from_config(config).clean(raw)
    except BasketAppError as exc:
        logger.error(str(exc))
        print(f"ERROR: {exc}")
        return 1

    # Save the cleaned dataset and the item-name mapping as evidence.
    cleaned_path = config.path("processed_data")
    result.data.to_csv(cleaned_path, index=False, date_format="%Y-%m-%d")
    mapping_path = config.path("exports_dir") / "item_name_mapping.csv"
    result.report.name_mapping_frame().to_csv(mapping_path, index=False)
    logger.log_action("clean_dataset", rows=len(result.data), output=str(cleaned_path))

    # Build the SQLite database from the cleaned data.
    db = DatabaseManager.from_config(config)
    try:
        db.initialise_schema()
        counts = BasketRepository(db).load_cleaned_data(result.data)
    except BasketAppError as exc:
        logger.error(str(exc))
        print(f"ERROR: {exc}")
        return 1
    finally:
        db.close()
    logger.log_action("load_database", **counts)

    print("Cleaning report")
    print("-" * 62)
    for line in result.report.summary_lines():
        print(line)
    print("-" * 62)
    print("Database tables")
    for table, count in counts.items():
        print(f"  {table:<20}{count:>10,}")
    print("-" * 62)
    print(f"Cleaned data:      {cleaned_path}")
    print(f"Database:          {config.path('database')}")
    print(f"Name mapping:      {mapping_path}")
    print(f"Activity log:      {config.path('log_file')}")
    logger.log_action("app_exit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
