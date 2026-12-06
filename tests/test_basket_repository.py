"""Tests for BasketRepository, using the hand-checked sample CSV."""

from pathlib import Path

import pandas as pd
import pytest

from src.core.config_manager import ConfigManager
from src.core.exceptions import DatabaseError, DataValidationError
from src.data.data_cleaner import DataCleaner
from src.data.data_loader import DataLoader
from src.db.basket_repository import BasketRepository
from src.db.database_manager import DatabaseManager

REQUIRED = ["Member_number", "Date", "itemDescription"]


@pytest.fixture
def cleaned_sample(sample_csv_path: Path) -> pd.DataFrame:
    raw = DataLoader(sample_csv_path, REQUIRED).load()
    return DataCleaner("%d-%m-%Y", "aggregate_quantity").clean(raw).data


@pytest.fixture
def repo(cleaned_sample: pd.DataFrame):
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    repository = BasketRepository(db)
    repository.load_cleaned_data(cleaned_sample)
    yield repository
    db.close()


@pytest.fixture
def empty_repo():
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    yield BasketRepository(db)
    db.close()


def basket_id_for(repo: BasketRepository, member: int, day: str) -> int:
    return repo.db.query("SELECT basket_id FROM baskets WHERE member_id = ? "
                         "AND purchase_date = ?", (member, day))[0]["basket_id"]


# ======================================================================= load
def test_load_matches_hand_worked_counts(repo, sample_expected) -> None:
    assert repo.summary_counts() == {
        "members": sample_expected["members"],
        "items": sample_expected["items"],
        "baskets": sample_expected["baskets"],
        "basket_lines": sample_expected["rows_after_aggregation"],
        "total_quantity": sample_expected["total_quantity"],
    }


def test_load_twice_replaces_rather_than_duplicates(repo, cleaned_sample) -> None:
    first = repo.summary_counts()
    repo.load_cleaned_data(cleaned_sample)
    assert repo.summary_counts() == first


def test_load_keep_policy_data_merges_repeats(empty_repo, sample_csv_path, sample_expected) -> None:
    raw = DataLoader(sample_csv_path, REQUIRED).load()
    kept = DataCleaner("%d-%m-%Y", "keep").clean(raw).data       # repeated rows left in
    empty_repo.load_cleaned_data(kept)
    assert empty_repo.summary_counts()["total_quantity"] == sample_expected["total_quantity"]


def test_load_rejects_missing_columns(empty_repo) -> None:
    with pytest.raises(DataValidationError, match="missing columns"):
        empty_repo.load_cleaned_data(pd.DataFrame({"member_number": [1]}))


# ===================================================================== create
def test_add_basket_creates_new_member(repo) -> None:
    basket_id = repo.add_basket(2000, "2015-06-01")
    basket = repo.get_basket(basket_id)
    assert basket == {"basket_id": basket_id, "member_id": 2000,
                      "purchase_date": "2015-06-01", "items": []}


def test_add_basket_twice_same_day_is_rejected(repo) -> None:
    with pytest.raises(DataValidationError, match="already has basket"):
        repo.add_basket(1001, "2015-01-01")


def test_add_item_creates_item_and_cleans_name(repo) -> None:
    basket_id = repo.add_basket(2000, "2015-06-01")
    assert repo.add_item(basket_id, "  Brown   Bread ", 2) == 2
    assert repo.get_basket(basket_id)["items"] == [{"item_name": "brown bread", "quantity": 2}]


def test_add_existing_item_increases_quantity(repo) -> None:
    basket_id = basket_id_for(repo, 1001, "2015-01-01")
    assert repo.add_item(basket_id, "whole milk", 1) == 3       # was 2 after cleaning


def test_add_item_to_missing_basket_fails(repo) -> None:
    with pytest.raises(DatabaseError, match="does not exist"):
        repo.add_item(9999, "soda")


@pytest.mark.parametrize("bad_quantity", [0, -1, "abc", 2.5, True])
def test_add_item_rejects_bad_quantity(repo, bad_quantity) -> None:
    basket_id = basket_id_for(repo, 1001, "2015-01-01")
    with pytest.raises(DataValidationError):
        repo.add_item(basket_id, "soda", bad_quantity)


@pytest.mark.parametrize("bad_date", ["01-01-2015", "2015-02-31", "yesterday"])
def test_add_basket_rejects_bad_date(repo, bad_date) -> None:
    with pytest.raises(DataValidationError, match="Invalid date"):
        repo.add_basket(2000, bad_date)


# ======================================================================= read
def test_get_missing_basket_returns_none(repo) -> None:
    assert repo.get_basket(9999) is None


def test_get_member_baskets(repo) -> None:
    rows = repo.get_member_baskets(1001)
    assert [row["purchase_date"] for row in rows] == ["2015-02-15", "2015-01-01"]
    assert rows[1]["total_quantity"] == 3          # whole milk x2 + rolls/buns


def test_search_by_member(repo) -> None:
    assert {row["member_id"] for row in repo.search(member_id=1002)} == {1002}


def test_search_by_partial_item_name(repo) -> None:
    names = {row["item_name"] for row in repo.search(item="MILK")}
    assert names == {"whole milk", "uht-milk"}


def test_search_by_date_range(repo) -> None:
    rows = repo.search(date_from="2015-03-01", date_to="2015-04-30")
    assert rows and all("2015-03-01" <= row["purchase_date"] <= "2015-04-30" for row in rows)


def test_search_filters_combine(repo) -> None:
    rows = repo.search(member_id=1001, item="milk", date_to="2015-01-31")
    assert [(r["item_name"], r["quantity"]) for r in rows] == [("whole milk", 2)]


def test_search_rejects_reversed_date_range(repo) -> None:
    with pytest.raises(DataValidationError, match="after end date"):
        repo.search(date_from="2015-12-31", date_to="2015-01-01")


def test_search_treats_input_as_data_not_sql(repo) -> None:
    assert repo.search(item="x' OR '1'='1") == []           # injection attempt finds nothing
    assert repo.summary_counts()["baskets"] == 6            # and changes nothing


def test_lines_frame_has_every_line(repo, sample_expected) -> None:
    frame = repo.lines_frame()
    assert len(frame) == sample_expected["rows_after_aggregation"]
    assert pd.api.types.is_datetime64_any_dtype(frame["purchase_date"])


# ===================================================================== update
def test_update_quantity(repo) -> None:
    basket_id = basket_id_for(repo, 1001, "2015-01-01")
    repo.update_quantity(basket_id, "Whole Milk", 5)
    items = {i["item_name"]: i["quantity"] for i in repo.get_basket(basket_id)["items"]}
    assert items["whole milk"] == 5


def test_update_quantity_of_item_not_in_basket_fails(repo) -> None:
    basket_id = basket_id_for(repo, 1001, "2015-01-01")
    with pytest.raises(DatabaseError, match="not in basket"):
        repo.update_quantity(basket_id, "soda", 1)


def test_update_basket_date(repo) -> None:
    basket_id = basket_id_for(repo, 1001, "2015-01-01")
    repo.update_basket_date(basket_id, "2015-01-02")
    assert repo.get_basket(basket_id)["purchase_date"] == "2015-01-02"


# ===================================================================== delete
def test_remove_item(repo) -> None:
    basket_id = basket_id_for(repo, 1001, "2015-01-01")
    repo.remove_item(basket_id, "rolls/buns")
    assert [i["item_name"] for i in repo.get_basket(basket_id)["items"]] == ["whole milk"]


def test_delete_basket_cascades_to_lines(repo) -> None:
    basket_id = basket_id_for(repo, 1001, "2015-01-01")
    before = repo.summary_counts()
    repo.delete_basket(basket_id)
    after = repo.summary_counts()
    assert repo.get_basket(basket_id) is None
    assert after["baskets"] == before["baskets"] - 1
    assert after["basket_lines"] == before["basket_lines"] - 2


def test_delete_missing_basket_fails(repo) -> None:
    with pytest.raises(DatabaseError, match="does not exist"):
        repo.delete_basket(9999)


# ================================================================ summary SQL
def test_item_frequencies_most_and_least(repo) -> None:
    top = repo.item_frequencies(limit=1)[0]
    assert (top["item_name"], top["baskets"]) == ("whole milk", 5)   # 1001 x2, 1002, 1004, 1005
    assert repo.item_frequencies(limit=1, ascending=True)[0]["baskets"] == 1


def test_member_activity(repo) -> None:
    top = repo.member_activity(limit=1)[0]
    assert (top["member_id"], top["baskets"]) == (1001, 2)


def test_monthly_basket_counts_total(repo, sample_expected) -> None:
    assert sum(row["baskets"] for row in repo.monthly_basket_counts()) == sample_expected["baskets"]


def test_basket_size_distribution_total(repo, sample_expected) -> None:
    rows = repo.basket_size_distribution()
    assert sum(row["baskets"] for row in rows) == sample_expected["baskets"]
    assert sum(r["basket_size"] * r["baskets"] for r in rows) == \
        sample_expected["rows_after_aggregation"]


def test_item_pairs_match_pandas(repo) -> None:
    frame = repo.lines_frame()
    by_basket = frame.groupby("basket_id")["item_name"].apply(sorted)
    expected: dict[tuple[str, str], int] = {}
    for items in by_basket:
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                expected[(a, b)] = expected.get((a, b), 0) + 1
    got = {tuple(sorted((r["item_a"], r["item_b"]))): r["baskets"]
           for r in repo.item_pairs(limit=100)}
    assert got == expected


# ========================================================= read-only SQL box
def test_read_only_query_runs_select(repo) -> None:
    rows = repo.run_read_only_query("SELECT COUNT(*) AS n FROM members")
    assert rows[0]["n"] == 5


@pytest.mark.parametrize("sql", ["DELETE FROM members", "DROP TABLE items",
                                 "UPDATE basket_items SET quantity = 99"])
def test_read_only_query_blocks_writes(repo, sql) -> None:
    with pytest.raises(DatabaseError, match="rejected"):
        repo.run_read_only_query(sql)
    assert repo.summary_counts()["members"] == 5
    repo.add_basket(3000, "2015-07-01")                     # writes work again afterwards


# ============================================================== real dataset
def test_real_dataset_loads_completely() -> None:
    config = ConfigManager()
    if not config.path("raw_data").is_file():
        pytest.skip("real dataset not present")
    cleaned = DataCleaner.from_config(config).clean(DataLoader.from_config(config).load()).data
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    repository = BasketRepository(db)
    repository.load_cleaned_data(cleaned)
    assert repository.summary_counts() == {"members": 3898, "items": 167, "baskets": 14963,
                                           "basket_lines": 38006, "total_quantity": 38765}
    db.close()
