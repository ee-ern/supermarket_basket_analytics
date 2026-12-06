"""Basket analytics: summary statistics, rankings, trends and filters."""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import date
from typing import Any

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DataValidationError
from src.data.data_cleaner import DataCleaner
from src.db.basket_repository import BasketRepository

logger = ActivityLogger.get_logger("BasketAnalytics")


@dataclass(frozen=True)
class BasketFilter:
    """Criteria for filtering basket lines. Every field is optional.

    Filters combine with AND. Basket size is the number of distinct items in
    the whole basket, measured before any item filter is applied, so
    "baskets of 3+ items that contain milk" works as expected.
    """

    member_id: int | None = None
    item: str | None = None          # part of an item name, e.g. "milk"
    date_from: date | str | None = None
    date_to: date | str | None = None
    year: int | None = None
    month: int | None = None         # 1-12
    min_size: int | None = None
    max_size: int | None = None

    def is_empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self))

    def describe(self) -> str:
        """Readable summary, e.g. 'member_id=1001, month=3'."""
        parts = [f"{f.name}={getattr(self, f.name)}" for f in fields(self)
                 if getattr(self, f.name) is not None]
        return ", ".join(parts) or "no filters"


class BasketAnalytics:
    """Answers the brief's analytical questions from the data in the database.

    It reads every basket line once through the repository (lines_frame) and
    works on that DataFrame with pandas, which is fast for 38,000 rows. Call
    refresh() after records are added, changed or deleted.
    Every method returns a DataFrame or dict, ready for the CLI, charts or export.
    """

    def __init__(self, repository: BasketRepository) -> None:
        self.repository = repository
        self.lines = pd.DataFrame()
        self.refresh()

    def refresh(self) -> None:
        """Reload all basket lines from the database."""
        self.lines = self.repository.lines_frame()
        logger.info("Loaded %s basket lines for analysis", len(self.lines))

    # ------------------------------------------------------------- helpers
    def _basket_sizes(self, lines: pd.DataFrame | None = None) -> pd.Series:
        """Distinct items per basket, indexed by basket_id."""
        data = self.lines if lines is None else lines
        return data.groupby("basket_id")["item_name"].nunique()

    @staticmethod
    def _limit(n: int) -> int:
        if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
            raise DataValidationError(f"Number of results must be a positive whole number: {n}")
        return n

    # ============================================================ overview
    def overview(self) -> dict[str, Any]:
        """Headline numbers for the whole dataset."""
        if self.lines.empty:
            return {"basket_lines": 0, "total_quantity": 0, "members": 0, "items": 0,
                    "baskets": 0, "first_date": None, "last_date": None,
                    "avg_items_per_basket": 0.0, "avg_baskets_per_member": 0.0}
        baskets = self.lines["basket_id"].nunique()
        members = self.lines["member_id"].nunique()
        return {
            "basket_lines": len(self.lines),
            "total_quantity": int(self.lines["quantity"].sum()),
            "members": members,
            "items": self.lines["item_name"].nunique(),
            "baskets": baskets,
            "first_date": self.lines["purchase_date"].min().date(),
            "last_date": self.lines["purchase_date"].max().date(),
            "avg_items_per_basket": round(float(self._basket_sizes().mean()), 2),
            "avg_baskets_per_member": round(baskets / members, 2),
        }

    # =============================================================== items
    def item_frequencies(self) -> pd.DataFrame:
        """Every item with the number of baskets it appears in and units bought."""
        table = (self.lines.groupby("item_name")
                 .agg(baskets=("basket_id", "nunique"), total_quantity=("quantity", "sum"))
                 .reset_index())
        table["basket_share_pct"] = (100 * table["baskets"]
                                     / max(self.lines["basket_id"].nunique(), 1)).round(2)
        return table

    def top_items(self, n: int = 10) -> pd.DataFrame:
        """Most frequently purchased items (by number of baskets)."""
        return (self.item_frequencies()
                .sort_values(["baskets", "item_name"], ascending=[False, True])
                .head(self._limit(n)).reset_index(drop=True))

    def bottom_items(self, n: int = 10) -> pd.DataFrame:
        """Least frequently purchased items (by number of baskets)."""
        return (self.item_frequencies()
                .sort_values(["baskets", "item_name"], ascending=[True, True])
                .head(self._limit(n)).reset_index(drop=True))

    # ============================================================= members
    def purchases_per_member(self) -> pd.DataFrame:
        """Baskets, distinct items and units bought by each member, most active first."""
        return (self.lines.groupby("member_id")
                .agg(baskets=("basket_id", "nunique"),
                     distinct_items=("item_name", "nunique"),
                     total_quantity=("quantity", "sum"))
                .reset_index()
                .sort_values(["baskets", "total_quantity", "member_id"],
                             ascending=[False, False, True])
                .reset_index(drop=True))

    def most_active_members(self, n: int = 10) -> pd.DataFrame:
        return self.purchases_per_member().head(self._limit(n))

    def member_purchase_summary(self) -> dict[str, float]:
        """Spread of baskets per member (mean, median, min, max)."""
        baskets = self.purchases_per_member()["baskets"]
        return {"members": int(baskets.count()), "mean": round(float(baskets.mean()), 2),
                "median": float(baskets.median()), "min": int(baskets.min()),
                "max": int(baskets.max())}

    # ================================================================ time
    def monthly_activity(self) -> pd.DataFrame:
        """Baskets, active members and units per calendar month."""
        data = self.lines.assign(month=self.lines["purchase_date"].dt.to_period("M").astype(str))
        return (data.groupby("month")
                .agg(baskets=("basket_id", "nunique"), members=("member_id", "nunique"),
                     total_quantity=("quantity", "sum"))
                .reset_index())

    def daily_activity(self) -> pd.DataFrame:
        """Baskets per day."""
        return (self.lines.groupby(self.lines["purchase_date"].dt.date)
                .agg(baskets=("basket_id", "nunique"))
                .rename_axis("date").reset_index())

    def weekday_activity(self) -> pd.DataFrame:
        """Baskets per day of the week (Monday first)."""
        baskets = self.lines.drop_duplicates("basket_id")
        order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        counts = baskets["purchase_date"].dt.day_name().value_counts()
        return pd.DataFrame({"weekday": order,
                             "baskets": [int(counts.get(day, 0)) for day in order]})

    # ============================================================= baskets
    def basket_size_distribution(self) -> pd.DataFrame:
        """How many baskets have 1, 2, 3 ... distinct items, with percentages."""
        sizes = self._basket_sizes()
        table = (sizes.value_counts().sort_index()
                 .rename_axis("basket_size").reset_index(name="baskets"))
        table["share_pct"] = (100 * table["baskets"] / max(len(sizes), 1)).round(2)
        return table

    def basket_size_stats(self) -> dict[str, float]:
        sizes = self._basket_sizes()
        return {"baskets": int(sizes.count()), "mean": round(float(sizes.mean()), 2),
                "median": float(sizes.median()), "min": int(sizes.min()),
                "max": int(sizes.max())}

    # ======================================================= relationships
    def common_pairs(self, n: int = 10, min_count: int = 1) -> pd.DataFrame:
        """Most common item pairs, computed in SQL by the repository (self-join)."""
        rows = self.repository.item_pairs(limit=self._limit(n), min_count=min_count)
        return pd.DataFrame([dict(row) for row in rows],
                            columns=["item_a", "item_b", "baskets"])

    def also_bought(self, item: str, n: int = 10) -> pd.DataFrame:
        """"Customers who bought X also bought ..." with confidence.

        confidence = baskets with X and Y / baskets with X
        (the share of X's baskets that also contain Y). Phase 5's graph adds
        lift, which corrects for items that are popular everywhere.
        """
        name = DataCleaner.standardise_item_name(item)
        baskets_with_item = self.lines.loc[self.lines["item_name"] == name, "basket_id"].unique()
        if len(baskets_with_item) == 0:
            raise DataValidationError(f"No baskets contain '{name}'.")
        together = self.lines[self.lines["basket_id"].isin(baskets_with_item)
                              & (self.lines["item_name"] != name)]
        table = (together.groupby("item_name")["basket_id"].nunique()
                 .rename("baskets_together").reset_index())
        table["confidence"] = (table["baskets_together"] / len(baskets_with_item)).round(4)
        return (table.sort_values(["baskets_together", "item_name"], ascending=[False, True])
                .head(self._limit(n)).reset_index(drop=True))

    # ============================================================= filters
    def filter(self, criteria: BasketFilter) -> pd.DataFrame:
        """Basket lines matching every given criterion (see BasketFilter)."""
        self._validate(criteria)
        data = self.lines
        sizes = self._basket_sizes()                       # measured on whole baskets
        mask = pd.Series(True, index=data.index)
        if criteria.member_id is not None:
            mask &= data["member_id"] == int(criteria.member_id)
        if criteria.item:
            text = DataCleaner.standardise_item_name(criteria.item)
            mask &= data["item_name"].str.contains(text, regex=False)
        if criteria.date_from is not None:
            mask &= data["purchase_date"] >= pd.Timestamp(criteria.date_from)
        if criteria.date_to is not None:
            mask &= data["purchase_date"] <= pd.Timestamp(criteria.date_to)
        if criteria.year is not None:
            mask &= data["purchase_date"].dt.year == criteria.year
        if criteria.month is not None:
            mask &= data["purchase_date"].dt.month == criteria.month
        if criteria.min_size is not None:
            mask &= data["basket_id"].map(sizes) >= criteria.min_size
        if criteria.max_size is not None:
            mask &= data["basket_id"].map(sizes) <= criteria.max_size
        result = data[mask].reset_index(drop=True)
        logger.info("Filter (%s) -> %s lines", criteria.describe(), len(result))
        return result

    @staticmethod
    def _validate(criteria: BasketFilter) -> None:
        def check_dates() -> None:
            for label in ("date_from", "date_to"):
                value = getattr(criteria, label)
                if value is not None:
                    try:
                        pd.Timestamp(value)
                    except ValueError as exc:
                        raise DataValidationError(f"Invalid {label}: '{value}'.") from exc
            if (criteria.date_from is not None and criteria.date_to is not None
                    and pd.Timestamp(criteria.date_from) > pd.Timestamp(criteria.date_to)):
                raise DataValidationError("Start date is after end date.")

        check_dates()
        if criteria.month is not None and not 1 <= criteria.month <= 12:
            raise DataValidationError(f"Month must be 1-12, got {criteria.month}.")
        if criteria.year is not None and not 1900 <= criteria.year <= 2100:
            raise DataValidationError(f"Year looks wrong: {criteria.year}.")
        for label in ("min_size", "max_size"):
            value = getattr(criteria, label)
            if value is not None and value < 1:
                raise DataValidationError(f"{label} must be at least 1, got {value}.")
        if (criteria.min_size is not None and criteria.max_size is not None
                and criteria.min_size > criteria.max_size):
            raise DataValidationError("min_size is larger than max_size.")

    def filter_summary(self, criteria: BasketFilter) -> dict[str, int]:
        """Counts for a filtered selection (lines, baskets, members, items)."""
        data = self.filter(criteria)
        return {"basket_lines": len(data), "baskets": data["basket_id"].nunique(),
                "members": data["member_id"].nunique(),
                "items": data["item_name"].nunique(),
                "total_quantity": int(data["quantity"].sum())}
