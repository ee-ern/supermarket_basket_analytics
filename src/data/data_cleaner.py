"""Clean and standardise raw basket data, recording what each step changed."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DataValidationError

if TYPE_CHECKING:
    from src.core.config_manager import ConfigManager

# Internal names for the three raw fields. The real CSV headers come from
# config.yaml (dataset.columns) and are renamed to these at the start of clean().
RAW_MEMBER, RAW_DATE, RAW_ITEM = "raw_member", "raw_date", "raw_item"
ROLE_TO_RAW = {"member": RAW_MEMBER, "date": RAW_DATE, "item": RAW_ITEM}

# Columns of the cleaned dataset, in order.
CLEAN_COLUMNS = ["basket_id", "member_number", "purchase_date", "item", "quantity"]
KEY_COLUMNS = ["member_number", "purchase_date", "item"]

DUPLICATE_POLICIES = ("aggregate_quantity", "drop", "keep")
_WHITESPACE = re.compile(r"\s+")
_POSITIVE_INTEGER = re.compile(r"\d+")


@dataclass
class CleaningReport:
    """Counts recorded at each cleaning step, so every raw row is accounted for.

    raw_rows
      - missing_values_dropped - invalid_members_dropped - invalid_dates_dropped
      = rows that passed validation (= total_quantity)
      - duplicate_rows (merged or dropped, depending on the policy)
      = final_rows
    """

    duplicate_policy: str
    raw_rows: int = 0
    missing_values_dropped: int = 0
    invalid_members_dropped: int = 0
    invalid_dates_dropped: int = 0
    item_names_standardised: int = 0
    unique_items_before: int = 0
    unique_items_after: int = 0
    duplicate_rows: int = 0
    final_rows: int = 0
    total_quantity: int = 0
    members: int = 0
    baskets: int = 0
    single_item_baskets: int = 0
    first_date: pd.Timestamp | None = None
    last_date: pd.Timestamp | None = None
    name_mapping: dict[str, str] = field(default_factory=dict)

    def summary_rows(self) -> list[tuple[str, str]]:
        """(step, value) pairs, used for the printed report, the UI and Excel export."""
        def date_text(value: pd.Timestamp | None) -> str:
            return value.strftime("%d-%m-%Y") if value is not None else "n/a"

        return [
            ("Raw rows", f"{self.raw_rows:,}"),
            ("Missing values dropped", f"{self.missing_values_dropped:,}"),
            ("Invalid member numbers dropped", f"{self.invalid_members_dropped:,}"),
            ("Invalid dates dropped", f"{self.invalid_dates_dropped:,}"),
            ("Item names standardised (rows)", f"{self.item_names_standardised:,}"),
            ("Item spellings before / after",
             f"{self.unique_items_before:,} / {self.unique_items_after:,}"),
            (f"Duplicate rows ({self.duplicate_policy})", f"{self.duplicate_rows:,}"),
            ("Final rows", f"{self.final_rows:,}"),
            ("Total quantity", f"{self.total_quantity:,}"),
            ("Members", f"{self.members:,}"),
            ("Baskets", f"{self.baskets:,}"),
            ("Single-item baskets", f"{self.single_item_baskets:,}"),
            ("Date range", f"{date_text(self.first_date)} to {date_text(self.last_date)}"),
        ]

    def summary_lines(self) -> list[str]:
        """Aligned text lines for the terminal and the log."""
        return [f"{label:<38}{value:>24}" for label, value in self.summary_rows()]

    def name_mapping_frame(self) -> pd.DataFrame:
        """Original -> cleaned item names, for export as cleaning evidence."""
        return (pd.DataFrame(sorted(self.name_mapping.items()),
                             columns=["original_name", "cleaned_name"]))


@dataclass
class CleaningResult:
    data: pd.DataFrame
    report: CleaningReport


class DataCleaner:
    """Turns raw basket rows into a clean, analysis-ready table.

    Steps, in order:
      1. Treat empty or whitespace-only values as missing and drop those rows.
      2. Drop rows whose member number is not a positive whole number.
      3. Standardise item names (trim, lower-case, collapse inner spaces).
      4. Parse dates with the configured format; drop impossible dates.
      5. Handle repeated member-date-item rows according to the policy.
      6. Add a basket_id ("<member>_<YYYY-MM-DD>") and sort.

    Names are standardised *before* duplicates are checked, otherwise
    "Whole Milk" and "whole milk" in one basket would not be recognised as
    the same item.
    """

    def __init__(self, date_format: str, duplicate_policy: str,
                 columns: dict[str, str]) -> None:
        """columns maps each field to its CSV header, e.g. {'member': 'Member_number',
        'date': 'Date', 'item': 'itemDescription'} (from config.yaml)."""
        if duplicate_policy not in DUPLICATE_POLICIES:
            raise DataValidationError(
                f"Unknown duplicate policy '{duplicate_policy}'. "
                f"Choose one of {list(DUPLICATE_POLICIES)}."
            )
        if set(columns) != set(ROLE_TO_RAW):
            raise DataValidationError(f"columns must map exactly {sorted(ROLE_TO_RAW)}.")
        self.date_format = date_format
        self.duplicate_policy = duplicate_policy
        self.columns = dict(columns)
        self._log = ActivityLogger.get_logger("DataCleaner")

    @classmethod
    def from_config(cls, config: ConfigManager) -> DataCleaner:
        return cls(config.date_format, config.duplicate_policy, config.column_map)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def standardise_item_name(name: str) -> str:
        """'  Whole   Milk ' -> 'whole milk'."""
        return _WHITESPACE.sub(" ", str(name)).strip().lower()

    @staticmethod
    def _is_blank(series: pd.Series) -> pd.Series:
        return series.isna() | (series.astype(str).str.strip() == "")

    # --------------------------------------------------------------------- main
    def clean(self, raw: pd.DataFrame) -> CleaningResult:
        """Run the cleaning steps in order; each step records what it changed."""
        df, report = self._prepare(raw)
        for step in (self._drop_missing, self._check_members, self._standardise_items,
                     self._parse_dates):
            df = step(df, report)
        if df.empty:
            raise DataValidationError("No valid rows remain after cleaning.")
        df = self._handle_duplicates(df, report)
        df = self._add_basket_ids(df)
        self._fill_summary(report, df)
        self._log.info("Cleaning complete: %s", "; ".join(
            line.strip() for line in report.summary_lines()))
        return CleaningResult(data=df, report=report)

    # ------------------------------------------------------------------ steps
    def _prepare(self, raw: pd.DataFrame) -> tuple[pd.DataFrame, CleaningReport]:
        """Check the columns, copy them (never modify the caller's data), rename."""
        headers = [self.columns[role] for role in ROLE_TO_RAW]
        missing = [column for column in headers if column not in raw.columns]
        if missing:
            raise DataValidationError(f"Cannot clean: missing column(s) {missing}")
        df = raw[headers].rename(columns={self.columns[role]: internal
                                          for role, internal in ROLE_TO_RAW.items()})
        report = CleaningReport(duplicate_policy=self.duplicate_policy, raw_rows=len(df))
        report.unique_items_before = df[RAW_ITEM].dropna().nunique()
        return df, report

    def _drop_missing(self, df: pd.DataFrame, report: CleaningReport) -> pd.DataFrame:
        """Step 1: drop rows with a blank member, date or item."""
        blank = (self._is_blank(df[RAW_MEMBER]) | self._is_blank(df[RAW_DATE])
                 | self._is_blank(df[RAW_ITEM]))
        report.missing_values_dropped = int(blank.sum())
        return df[~blank]

    @staticmethod
    def _check_members(df: pd.DataFrame, report: CleaningReport) -> pd.DataFrame:
        """Step 2: member numbers must be digits only and greater than zero."""
        members = df[RAW_MEMBER].astype(str).str.strip()
        valid = members.str.fullmatch(_POSITIVE_INTEGER) & (members.str.lstrip("0") != "")
        report.invalid_members_dropped = int((~valid).sum())
        df = df[valid].copy()
        df["member_number"] = members[valid].astype("int64")
        return df

    def _standardise_items(self, df: pd.DataFrame, report: CleaningReport) -> pd.DataFrame:
        """Step 3: one spelling per item; remember which names changed."""
        df["item"] = df[RAW_ITEM].map(self.standardise_item_name)
        changed = df[RAW_ITEM] != df["item"]
        report.item_names_standardised = int(changed.sum())
        report.name_mapping = dict(zip(df.loc[changed, RAW_ITEM], df.loc[changed, "item"],
                                       strict=True))
        return df

    def _parse_dates(self, df: pd.DataFrame, report: CleaningReport) -> pd.DataFrame:
        """Step 4: the configured format only, so '2015-01-01' or '31-02-2015' fail."""
        df["purchase_date"] = pd.to_datetime(df[RAW_DATE].str.strip(),
                                             format=self.date_format, errors="coerce")
        bad = df["purchase_date"].isna()
        report.invalid_dates_dropped = int(bad.sum())
        return df[~bad]

    def _handle_duplicates(self, df: pd.DataFrame, report: CleaningReport) -> pd.DataFrame:
        """Step 5: count repeated member-date-item rows, then apply the policy."""
        report.duplicate_rows = int(df.duplicated(KEY_COLUMNS).sum())
        return self._apply_duplicate_policy(df[KEY_COLUMNS])

    @staticmethod
    def _add_basket_ids(df: pd.DataFrame) -> pd.DataFrame:
        """Step 6: basket id = member + ISO date; final column order and sort."""
        df["basket_id"] = (df["member_number"].astype(str) + "_"
                           + df["purchase_date"].dt.strftime("%Y-%m-%d"))
        return (df.sort_values(["purchase_date", "member_number", "item"])
                  .reset_index(drop=True)[CLEAN_COLUMNS])

    def _apply_duplicate_policy(self, df: pd.DataFrame) -> pd.DataFrame:
        if self.duplicate_policy == "aggregate_quantity":
            return (df.groupby(KEY_COLUMNS, as_index=False, sort=False)
                      .size().rename(columns={"size": "quantity"}))
        if self.duplicate_policy == "drop":
            df = df.drop_duplicates(KEY_COLUMNS)
        return df.assign(quantity=1)

    @staticmethod
    def _fill_summary(report: CleaningReport, df: pd.DataFrame) -> None:
        items_per_basket = df.groupby("basket_id")["item"].nunique()
        report.final_rows = len(df)
        report.total_quantity = int(df["quantity"].sum())
        report.unique_items_after = df["item"].nunique()
        report.members = df["member_number"].nunique()
        report.baskets = len(items_per_basket)
        report.single_item_baskets = int((items_per_basket == 1).sum())
        report.first_date = df["purchase_date"].min()
        report.last_date = df["purchase_date"].max()
