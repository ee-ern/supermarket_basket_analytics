# Basket analytics: summary statistics, rankings, trends and filters.

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import date
from typing import Any

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.config_manager import ConfigManager
from src.core.exceptions import DataValidationError
from src.data.data_cleaner import DataCleaner
from src.db.basket_repository import BasketRepository

logger = ActivityLogger.get_logger("BasketAnalytics")

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass(frozen=True)
class BasketFilter:
    # Filter criteria, combined with AND.

    member_id: int | None = None
    item: str | None = None          # part of an item name, e.g. "milk"
    date_from: date | str | None = None
    date_to: date | str | None = None
    year: int | None = None
    month: int | None = None         # 1-12
    min_size: int | None = None
    max_size: int | None = None

    def active(self) -> dict[str, Any]:
        # Only the criteria that were set.
        return {f.name: getattr(self, f.name) for f in fields(self)
                if getattr(self, f.name) not in (None, "")}

    def describe(self) -> str:
        return ", ".join(f"{name}={value}" for name, value in self.active().items()) \
            or "no filters"

    def validate(self) -> None:
        self._check_whole_numbers()
        self._check_ranges()
        self._check_dates()

    def _check_whole_numbers(self) -> None:
        for name in ("member_id", "year", "month", "min_size", "max_size"):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise DataValidationError(f"{name} must be a whole number, got {value!r}.")

    def _check_ranges(self) -> None:
        limits = {"member_id": (1, None), "year": (1, None), "month": (1, 12),
                  "min_size": (1, None), "max_size": (1, None)}
        for name, (low, high) in limits.items():
            value = getattr(self, name)
            if value is not None and (value < low or (high is not None and value > high)):
                allowed = f"{low}-{high}" if high else f">= {low}"
                raise DataValidationError(f"{name} must be {allowed}, got {value}.")
        if self.min_size and self.max_size and self.min_size > self.max_size:
            raise DataValidationError("min_size is larger than max_size.")

    def _check_dates(self) -> None:
        parsed = {}
        for name in ("date_from", "date_to"):
            value = getattr(self, name)
            if value is not None:
                try:
                    parsed[name] = pd.Timestamp(value)
                except ValueError as exc:
                    raise DataValidationError(f"Invalid {name}: '{value}'.") from exc
        if len(parsed) == 2 and parsed["date_from"] > parsed["date_to"]:
            raise DataValidationError("Start date is after end date.")


_FilterRule = Callable[[pd.DataFrame, Any, pd.Series], pd.Series]
FILTER_RULES: dict[str, _FilterRule] = {
    "member_id": lambda lines, value, sizes: lines["member_id"] == value,
    "item": lambda lines, value, sizes: lines["item_name"].str.contains(
        DataCleaner.standardise_item_name(value), regex=False),
    "date_from": lambda lines, value, sizes: lines["purchase_date"] >= pd.Timestamp(value),
    "date_to": lambda lines, value, sizes: lines["purchase_date"] <= pd.Timestamp(value),
    "year": lambda lines, value, sizes: lines["purchase_date"].dt.year == value,
    "month": lambda lines, value, sizes: lines["purchase_date"].dt.month == value,
    "min_size": lambda lines, value, sizes: sizes >= value,
    "max_size": lambda lines, value, sizes: sizes <= value,
}


class BasketAnalytics:
    # Analysis of the basket data. Reloads when the database changes.

    def __init__(self, repository: BasketRepository, default_n: int | None = None,
                 min_pair_count: int = 1) -> None:
        self.repository = repository
        self.default_n = default_n
        self.min_pair_count = min_pair_count
        self._lines = pd.DataFrame()
        self._loaded_at_change: int | None = None
        self._fixed = False             # True for a filtered selection
        self.refresh()

    @classmethod
    def from_config(cls, repository: BasketRepository, config: ConfigManager) -> BasketAnalytics:
        return cls(repository, default_n=config.top_k,
                   min_pair_count=config.min_cooccurrence_count)

    def _change_counter(self) -> int:
        return self.repository.db.connection.total_changes

    def refresh(self) -> None:
        self._lines = self.repository.lines_frame()
        self._loaded_at_change = self._change_counter()
        logger.info("Loaded %s basket lines for analysis", len(self._lines))

    @property
    def lines(self) -> pd.DataFrame:
        if not self._fixed and self._loaded_at_change != self._change_counter():
            self.refresh()
        return self._lines

    def _basket_sizes(self, lines: pd.DataFrame | None = None) -> pd.Series:
        # Distinct items per basket.
        data = self.lines if lines is None else lines
        return data.groupby("basket_id")["item_name"].nunique()

    def _head(self, table: pd.DataFrame, n: int | None) -> pd.DataFrame:
        n = self.default_n if n is None else n
        if n is None:
            return table.reset_index(drop=True)
        if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
            raise DataValidationError(f"Number of results must be a positive whole number: {n}")
        return table.head(n).reset_index(drop=True)

    def available_range(self) -> dict[str, Any]:
        if self.lines.empty:
            return {"first_date": None, "last_date": None, "years": [], "months": []}
        dates = self.lines["purchase_date"]
        return {"first_date": dates.min().date(), "last_date": dates.max().date(),
                "years": sorted(int(year) for year in dates.dt.year.unique()),
                "months": sorted(dates.dt.to_period("M").astype(str).unique())}

    def overview(self) -> dict[str, Any]:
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

    def item_frequencies(self, lines: pd.DataFrame | None = None) -> pd.DataFrame:
        # Baskets and units per item.
        lines = self.lines if lines is None else lines
        table = (lines.groupby("item_name")
                 .agg(baskets=("basket_id", "nunique"), total_quantity=("quantity", "sum"))
                 .reset_index())
        table["basket_share_pct"] = (100 * table["baskets"]
                                     / max(lines["basket_id"].nunique(), 1)).round(2)
        return table

    def top_items(self, n: int | None = None) -> pd.DataFrame:
        # Counted by baskets, not units.
        return self._head(self.item_frequencies()
                          .sort_values(["baskets", "item_name"], ascending=[False, True]), n)

    def bottom_items(self, n: int | None = None) -> pd.DataFrame:
        return self._head(self.item_frequencies()
                          .sort_values(["baskets", "item_name"], ascending=[True, True]), n)

    def item_concentration(self) -> pd.DataFrame:
        # cumulative share of all purchases (basket lines), best seller first
        table = self.top_items(len(self.item_frequencies()) or None)
        table.insert(0, "rank", range(1, len(table) + 1))
        lines = max(int(table["baskets"].sum()), 1)
        table["cumulative_share_pct"] = (100 * table["baskets"].cumsum() / lines).round(2)
        return table[["rank", "item_name", "baskets", "cumulative_share_pct"]]

    def purchases_per_member(self) -> pd.DataFrame:
        return (self.lines.groupby("member_id")
                .agg(baskets=("basket_id", "nunique"),
                     distinct_items=("item_name", "nunique"),
                     total_quantity=("quantity", "sum"))
                .reset_index()
                .sort_values(["baskets", "total_quantity", "member_id"],
                             ascending=[False, False, True])
                .reset_index(drop=True))

    def most_active_members(self, n: int | None = None) -> pd.DataFrame:
        return self._head(self.purchases_per_member(), n)

    def member_purchase_summary(self) -> dict[str, float]:
        baskets = self.purchases_per_member()["baskets"]
        return {"members": int(baskets.count()), "mean": round(float(baskets.mean()), 2),
                "median": float(baskets.median()), "min": int(baskets.min()),
                "max": int(baskets.max())}

    def monthly_activity(self) -> pd.DataFrame:
        data = self.lines.assign(month=self.lines["purchase_date"].dt.to_period("M").astype(str))
        return (data.groupby("month")
                .agg(baskets=("basket_id", "nunique"), members=("member_id", "nunique"),
                     total_quantity=("quantity", "sum"))
                .reset_index())

    def daily_activity(self) -> pd.DataFrame:
        table = (self.lines.groupby(self.lines["purchase_date"].dt.date)
                 .agg(baskets=("basket_id", "nunique"))
                 .rename_axis("date").reset_index())
        table["rolling_7_day"] = table["baskets"].rolling(7, min_periods=1).mean().round(1)
        return table

    def weekday_activity(self) -> pd.DataFrame:
        baskets = self.lines.drop_duplicates("basket_id")
        counts = baskets["purchase_date"].dt.day_name().value_counts()
        return pd.DataFrame({"weekday": WEEKDAYS,
                             "baskets": [int(counts.get(day, 0)) for day in WEEKDAYS]})

    def activity_heatmap(self) -> pd.DataFrame:
        # baskets per weekday in each calendar month (all years added together)
        dates = self.lines.drop_duplicates("basket_id")["purchase_date"]
        counts = pd.crosstab(dates.dt.dayofweek, dates.dt.month)
        counts = (counts.reindex(index=range(7), columns=range(1, 13), fill_value=0)
                  .rename_axis(index="weekday_number", columns="month_number"))
        table = counts.stack().rename("baskets").reset_index()
        table["weekday"] = table["weekday_number"].map(dict(enumerate(WEEKDAYS)))
        table["month"] = table["month_number"].map(dict(enumerate(MONTHS, start=1)))
        return table[["weekday", "month", "baskets", "weekday_number", "month_number"]]

    def member_frequency(self) -> pd.DataFrame:
        # how many members shopped once, twice, three times ...
        baskets = self.purchases_per_member()["baskets"]
        table = (baskets.value_counts().sort_index()
                 .rename_axis("baskets_per_member").reset_index(name="members"))
        table["share_pct"] = (100 * table["members"] / max(len(baskets), 1)).round(2)
        return table

    def pair_matrix(self, n: int = 10) -> pd.DataFrame:
        # baskets containing both items, for every pair of the n most bought items
        items = self.top_items(n)["item_name"].tolist()
        lines = self.lines[self.lines["item_name"].isin(items)]
        grid = pd.crosstab(lines["basket_id"], lines["item_name"]).clip(upper=1)
        both = (grid.T @ grid).rename_axis(index="item_a", columns="item_b")
        table = both.stack().rename("baskets").reset_index()
        return table[table["item_a"] != table["item_b"]].reset_index(drop=True)

    def basket_size_distribution(self) -> pd.DataFrame:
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

    def common_pairs(self, n: int | None = None, min_count: int | None = None) -> pd.DataFrame:
        # SQL self-join on the whole database; the same join in pandas for a selection
        min_count = self.min_pair_count if min_count is None else min_count
        if self._fixed:
            table = self._pairs_in_lines(min_count)
        else:
            rows = self.repository.item_pairs(min_count=min_count)
            table = pd.DataFrame([dict(row) for row in rows],
                                 columns=["item_a", "item_b", "baskets"])
        return self._head(table, n)

    def _pairs_in_lines(self, min_count: int) -> pd.DataFrame:
        items = self.lines[["basket_id", "item_name"]].drop_duplicates()
        pairs = items.merge(items, on="basket_id", suffixes=("_a", "_b"))
        pairs = pairs[pairs["item_name_a"] < pairs["item_name_b"]]
        table = (pairs.groupby(["item_name_a", "item_name_b"]).size()
                 .reset_index(name="baskets")
                 .rename(columns={"item_name_a": "item_a", "item_name_b": "item_b"}))
        return (table[table["baskets"] >= min_count]
                .sort_values(["baskets", "item_a", "item_b"], ascending=[False, True, True]))

    def filter(self, criteria: BasketFilter) -> pd.DataFrame:
        criteria.validate()
        data = self.lines
        sizes = data["basket_id"].map(self._basket_sizes())   # size of each line's basket
        mask = pd.Series(True, index=data.index)
        for name, value in criteria.active().items():
            mask &= FILTER_RULES[name](data, value, sizes)
        result = data[mask].reset_index(drop=True)
        logger.info("Filter (%s) -> %s lines", criteria.describe(), len(result))
        return result

    def subset(self, criteria: BasketFilter) -> BasketAnalytics:
        # Same analyses on the matching baskets. Whole baskets are kept so that
        # basket sizes and pairs still make sense when filtering by item.
        matched = self.filter(criteria)["basket_id"].unique()
        view = copy.copy(self)
        view._lines = self.lines[self.lines["basket_id"].isin(matched)].reset_index(drop=True)
        view._fixed = True
        return view
