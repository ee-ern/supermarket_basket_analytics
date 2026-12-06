"""Tests for BasketAnalytics, checked against hand-worked values for the sample.

The 6 cleaned sample baskets (13 lines, total quantity 15):
  B1 1001 2015-01-01 Thu  whole milk x2, rolls/buns
  B2 1001 2015-02-15 Sun  whole milk, yogurt
  B3 1002 2015-01-01 Thu  whole milk, cream cheese, rolls/buns
  B4 1003 2015-03-20 Fri  soda x2, yogurt
  B5 1004 2015-04-10 Fri  whole milk, tropical fruit
  B6 1005 2015-04-10 Fri  whole milk, uht-milk
"""

from pathlib import Path

import pandas as pd
import pytest

from src.core.exceptions import DataValidationError
from src.data.data_loader import DataLoader
from src.db.basket_repository import BasketRepository
from src.db.database_manager import DatabaseManager
from src.services.basket_analytics import BasketAnalytics, BasketFilter
from tests.helpers import REQUIRED, make_cleaner


@pytest.fixture
def analytics(sample_csv_path: Path):
    raw = DataLoader(sample_csv_path, REQUIRED).load()
    cleaned = make_cleaner().clean(raw).data
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    repo = BasketRepository(db)
    repo.load_cleaned_data(cleaned)
    yield BasketAnalytics(repo)
    db.close()


# ================================================================ overview
def test_overview(analytics, sample_expected) -> None:
    overview = analytics.overview()
    assert overview["basket_lines"] == sample_expected["rows_after_aggregation"]
    assert overview["total_quantity"] == sample_expected["total_quantity"]
    assert overview["members"] == sample_expected["members"]
    assert overview["items"] == sample_expected["items"]
    assert overview["baskets"] == sample_expected["baskets"]
    assert str(overview["first_date"]) == "2015-01-01"
    assert str(overview["last_date"]) == "2015-04-10"
    assert overview["avg_items_per_basket"] == 2.17          # 13 lines / 6 baskets
    assert overview["avg_baskets_per_member"] == 1.2         # 6 baskets / 5 members


# =================================================================== items
def test_top_items(analytics) -> None:
    top = analytics.top_items(3)
    assert top["item_name"].tolist() == ["whole milk", "rolls/buns", "yogurt"]
    assert top.loc[0, "baskets"] == 5 and top.loc[0, "total_quantity"] == 6
    assert top.loc[0, "basket_share_pct"] == pytest.approx(83.33)


def test_bottom_items(analytics) -> None:
    bottom = analytics.bottom_items(4)
    assert bottom["item_name"].tolist() == ["cream cheese", "soda", "tropical fruit", "uht-milk"]
    assert (bottom["baskets"] == 1).all()


def test_item_ranking_matches_sql(analytics) -> None:
    sql = analytics.repository.db.query(
        "SELECT i.item_name, COUNT(*) AS baskets, SUM(bi.quantity) AS total_quantity "
        "FROM basket_items AS bi JOIN items AS i ON i.item_id = bi.item_id GROUP BY i.item_id")
    pandas = analytics.item_frequencies().set_index("item_name")
    for row in sql:
        assert pandas.loc[row["item_name"], "baskets"] == row["baskets"]
        assert pandas.loc[row["item_name"], "total_quantity"] == row["total_quantity"]


@pytest.mark.parametrize("bad_n", [0, -3, "5", 2.5])
def test_bad_result_count_rejected(analytics, bad_n) -> None:
    with pytest.raises(DataValidationError):
        analytics.top_items(bad_n)


# ================================================================= members
def test_purchases_per_member(analytics) -> None:
    table = analytics.purchases_per_member()
    assert table["member_id"].tolist() == [1001, 1002, 1003, 1004, 1005]
    first = table.iloc[0]
    assert (first["baskets"], first["distinct_items"], first["total_quantity"]) == (2, 3, 5)


def test_most_active_members(analytics) -> None:
    assert analytics.most_active_members(1)["member_id"].tolist() == [1001]


def test_member_purchase_summary(analytics) -> None:
    assert analytics.member_purchase_summary() == {
        "members": 5, "mean": 1.2, "median": 1.0, "min": 1, "max": 2}


# ==================================================================== time
def test_monthly_activity(analytics) -> None:
    table = analytics.monthly_activity()
    assert table["month"].tolist() == ["2015-01", "2015-02", "2015-03", "2015-04"]
    assert table["baskets"].tolist() == [2, 1, 1, 2]


def test_monthly_activity_matches_sql(analytics) -> None:
    sql = {row["month"]: row["baskets"] for row in analytics.repository.db.query(
        "SELECT strftime('%Y-%m', purchase_date) AS month, COUNT(*) AS baskets "
        "FROM baskets GROUP BY month")}
    pandas = dict(zip(analytics.monthly_activity()["month"],
                      analytics.monthly_activity()["baskets"], strict=True))
    assert pandas == sql


def test_daily_activity(analytics) -> None:
    table = analytics.daily_activity()
    assert table["baskets"].sum() == 6
    assert table.loc[table["date"].astype(str) == "2015-01-01", "baskets"].item() == 2


def test_weekday_activity(analytics) -> None:
    counts = dict(zip(*analytics.weekday_activity().to_dict("list").values(), strict=True))
    assert counts["Thursday"] == 2 and counts["Friday"] == 3 and counts["Sunday"] == 1
    assert sum(counts.values()) == 6


# ================================================================= baskets
def test_basket_size_distribution(analytics) -> None:
    table = analytics.basket_size_distribution()
    assert table.to_dict("list") == {"basket_size": [2, 3], "baskets": [5, 1],
                                     "share_pct": [83.33, 16.67]}


def test_basket_size_stats(analytics) -> None:
    assert analytics.basket_size_stats() == {
        "baskets": 6, "mean": 2.17, "median": 2.0, "min": 2, "max": 3}


# =========================================================== relationships
def test_common_pairs(analytics) -> None:
    pairs = analytics.common_pairs(1)
    assert pairs.loc[0, ["item_a", "item_b", "baskets"]].tolist() == \
        ["rolls/buns", "whole milk", 2]


def test_also_bought(analytics) -> None:
    table = analytics.also_bought("Whole Milk", 2)
    assert table.loc[0, "item_name"] == "rolls/buns"
    assert table.loc[0, "baskets_together"] == 2
    assert table.loc[0, "confidence"] == 0.4                 # 2 of whole milk's 5 baskets
    assert "whole milk" not in table["item_name"].tolist()


def test_also_bought_unknown_item(analytics) -> None:
    with pytest.raises(DataValidationError, match="No baskets contain"):
        analytics.also_bought("caviar")


# ================================================================= filters
@pytest.mark.parametrize("criteria, expected_lines", [
    (BasketFilter(), 13),
    (BasketFilter(member_id=1001), 4),
    (BasketFilter(item="MILK"), 6),                         # 5 whole milk + 1 uht-milk
    (BasketFilter(date_from="2015-03-01", date_to="2015-04-30"), 6),
    (BasketFilter(year=2015), 13),
    (BasketFilter(year=2014), 0),
    (BasketFilter(month=1), 5),
    (BasketFilter(min_size=3), 3),
    (BasketFilter(max_size=2), 10),
    (BasketFilter(item="milk", min_size=3), 1),             # whole milk in B3 only
    (BasketFilter(member_id=1001, month=2), 2),
])
def test_filter(analytics, criteria, expected_lines) -> None:
    assert len(analytics.filter(criteria)) == expected_lines


def test_filter_summary(analytics) -> None:
    # 5 milk baskets but only 4 members: 1001 has two of them.
    assert analytics.filter_summary(BasketFilter(item="milk")) == {
        "basket_lines": 6, "baskets": 5, "members": 4, "items": 2, "total_quantity": 7}


@pytest.mark.parametrize("criteria", [
    BasketFilter(month=13),
    BasketFilter(year=0),
    BasketFilter(month="3"),                               # text, not a number
    BasketFilter(min_size=0),
    BasketFilter(min_size=4, max_size=2),
    BasketFilter(date_from="2015-05-01", date_to="2015-01-01"),
    BasketFilter(date_from="not a date"),
])
def test_invalid_filters_rejected(analytics, criteria) -> None:
    with pytest.raises(DataValidationError):
        analytics.filter(criteria)


def test_filter_describe() -> None:
    assert BasketFilter().describe() == "no filters"
    assert BasketFilter(member_id=1, month=3).describe() == "member_id=1, month=3"
    assert BasketFilter().active() == {}
    assert BasketFilter(year=2015, item="").active() == {"year": 2015}


# ================================================================= refresh
def test_analytics_follows_database_changes_automatically(analytics) -> None:
    basket_id = analytics.repository.add_basket(2000, "2015-06-01")
    analytics.repository.add_item(basket_id, "soda", 3)
    assert analytics.overview()["baskets"] == 7             # no manual refresh needed
    assert analytics.overview()["total_quantity"] == 18
    analytics.repository.delete_basket(basket_id)
    assert analytics.overview()["baskets"] == 6


def test_available_range_comes_from_the_data(analytics) -> None:
    coverage = analytics.available_range()
    assert coverage["years"] == [2015]
    assert coverage["months"] == ["2015-01", "2015-02", "2015-03", "2015-04"]


def test_empty_database_overview() -> None:
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    analytics = BasketAnalytics(BasketRepository(db))
    assert analytics.overview()["baskets"] == 0
    assert isinstance(analytics.lines, pd.DataFrame)
    db.close()
