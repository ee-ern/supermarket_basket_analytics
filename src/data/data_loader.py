"""Load the raw basket CSV and check it has the expected structure."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DataValidationError

if TYPE_CHECKING:
    from src.core.config_manager import ConfigManager


class DataLoader:
    """Reads the dataset from CSV and validates its columns.

    The loader deliberately does *no* cleaning: every value is read as text,
    exactly as it appears in the file. Interpreting values (dates, member
    numbers, item spellings) is the DataCleaner's job, so each class has one
    responsibility and the raw data stays inspectable.
    """

    def __init__(self, path: str | Path, required_columns: list[str]) -> None:
        self.path = Path(path)
        self.required_columns = list(required_columns)
        self._log = ActivityLogger.get_logger("DataLoader")

    @classmethod
    def from_config(cls, config: ConfigManager) -> DataLoader:
        return cls(config.path("raw_data"), config.required_columns)

    def load(self) -> pd.DataFrame:
        """Return the required columns as a DataFrame of strings.

        Raises DataValidationError if the file is missing, empty, has no data
        rows, or lacks a required column.
        """
        df = self._read_csv()
        self._check_columns(df)
        self._log.info("Loaded %d rows from %s", len(df), self.path)
        return df[self.required_columns].copy()

    def _read_csv(self) -> pd.DataFrame:
        """Read the file with every value kept exactly as written."""
        if not self.path.is_file():
            raise DataValidationError(f"Dataset not found: {self.path}")
        try:
            # dtype=str + keep_default_na=False: otherwise pandas would turn "1001"
            # into an int and text such as "NA" or "null" into missing values
            # before the cleaner can inspect them.
            df = pd.read_csv(self.path, dtype=str, keep_default_na=False)
        except pd.errors.EmptyDataError as exc:
            raise DataValidationError(f"Dataset file is empty: {self.path}") from exc
        except (pd.errors.ParserError, UnicodeDecodeError) as exc:
            raise DataValidationError(f"Dataset could not be parsed as CSV: {exc}") from exc
        df.columns = [str(column).strip() for column in df.columns]
        return df

    def _check_columns(self, df: pd.DataFrame) -> None:
        """Required columns present and at least one data row; warn about extras."""
        missing = [column for column in self.required_columns if column not in df.columns]
        if missing:
            raise DataValidationError(f"Dataset is missing required column(s): {missing}. "
                                      f"Found: {list(df.columns)}")
        if df.empty:
            raise DataValidationError(f"Dataset has a header but no data rows: {self.path}")
        extra = [column for column in df.columns if column not in self.required_columns]
        if extra:
            self._log.warning("Ignoring unexpected column(s): %s", extra)
