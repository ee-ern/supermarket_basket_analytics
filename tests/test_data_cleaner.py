"""Tests for DataCleaner and CleaningReport."""

from pathlib import Path

import pandas as pd
import pytest

from src.core.exceptions import DataValidationError
from src.data.data_cleaner import CLEAN_COLUMNS, DataCleaner
from src.data.data_loader import DataLoader
from tests.helpers import COLUMNS, CONFIG, REQUIRED, make_cleaner


@pytest.fixture
def raw_sample(sample_csv_path: Path) -> pd.DataFrame:
    return DataLoader(sample_csv_path, REQUIRED).load()


def make_raw(rows: list[tuple[str, str, str]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=REQUIRED, dtype="string").astype(object)


# --------------------------------------------------------- whole-pipeline counts
def test_report_matches_hand_worked_counts(raw_sample, sample_expected) -> None:
    result = make_cleaner().clean(raw_sample)
    report = result.report

    assert report.raw_rows == sample_expected["raw_rows"]
    assert report.invalid_dates_dropped == sample_expected["invalid_dates"]
    assert report.duplicate_rows == sample_expected["duplicate_rows"]
    assert report.final_rows == sample_expected["rows_after_aggregation"]
    assert report.total_quantity == sample_expected["total_quantity"]
    assert report.members == sample_expected["members"]
    assert report.unique_items_after == sample_expected["items"]
    assert report.baskets == sample_expected["baskets"]
    assert len(result.data) == sample_expected["rows_after_aggregation"]


def test_output_columns_and_types(raw_sample) -> None:
    data = make_cleaner().clean(raw_sample).data
    assert list(data.columns) == CLEAN_COLUMNS
    assert pd.api.types.is_integer_dtype(data["member_number"])
    assert pd.api.types.is_datetime64_any_dtype(data["purchase_date"])
    assert pd.api.types.is_integer_dtype(data["quantity"])


def test_input_dataframe_is_not_modified(raw_sample) -> None:
    before = raw_sample.copy()
    make_cleaner().clean(raw_sample)
    pd.testing.assert_frame_equal(raw_sample, before)


# ------------------------------------------------------------ item standardising
@pytest.mark.parametrize("raw, expected", [
    ("Whole Milk", "whole milk"),
    ("whole   milk", "whole milk"),
    ("  yogurt", "yogurt"),
    ("cream cheese ", "cream cheese"),
    ("UHT-milk", "uht-milk"),
    ("rolls/buns", "rolls/buns"),
])
def test_standardise_item_name(raw: str, expected: str) -> None:
    assert DataCleaner.standardise_item_name(raw) == expected


def test_name_mapping_records_only_changed_names(raw_sample) -> None:
    report = make_cleaner().clean(raw_sample).report
    assert report.name_mapping["Whole Milk"] == "whole milk"
    assert report.name_mapping["cream cheese "] == "cream cheese"
    assert "soda" not in report.name_mapping          # unchanged names are not listed
    assert report.item_names_standardised == 5        # rows whose name changed


def test_unique_items_before_and_after(raw_sample) -> None:
    report = make_cleaner().clean(raw_sample).report
    # 10 spellings before cleaning collapse to 7 real items.
    assert report.unique_items_before == 10
    assert report.unique_items_after == 7


# ------------------------------------------------------------------ duplicates
def test_aggregate_policy_sets_quantity(raw_sample) -> None:
    data = make_cleaner("aggregate_quantity").clean(raw_sample).data
    milk = data[(data["member_number"] == 1001)
                & (data["purchase_date"] == "2015-01-01")
                & (data["item"] == "whole milk")]
    assert len(milk) == 1
    assert milk["quantity"].iloc[0] == 2


def test_drop_policy_keeps_one_row_with_quantity_one(raw_sample, sample_expected) -> None:
    result = make_cleaner("drop").clean(raw_sample)
    assert len(result.data) == sample_expected["rows_after_aggregation"]
    assert set(result.data["quantity"]) == {1}
    assert result.report.duplicate_rows == sample_expected["duplicate_rows"]


def test_keep_policy_leaves_repeated_rows(raw_sample, sample_expected) -> None:
    result = make_cleaner("keep").clean(raw_sample)
    assert len(result.data) == sample_expected["rows_after_date_check"]
    assert set(result.data["quantity"]) == {1}


def test_same_item_in_different_baskets_is_not_a_duplicate() -> None:
    raw = make_raw([("1001", "01-01-2015", "soda"), ("1001", "02-01-2015", "soda"),
                    ("1002", "01-01-2015", "soda")])
    report = make_cleaner().clean(raw).report
    assert report.duplicate_rows == 0
    assert report.final_rows == 3


def test_invalid_policy_raises() -> None:
    with pytest.raises(DataValidationError, match="duplicate policy"):
        DataCleaner(CONFIG.date_format, "undecided", COLUMNS)


# --------------------------------------------------------------- invalid values
def test_missing_values_are_dropped_and_counted() -> None:
    raw = make_raw([("1001", "01-01-2015", "soda"), ("1001", "01-01-2015", "yogurt"),
                    ("1002", "", "soda"), ("", "01-01-2015", "soda"),
                    ("1003", "01-01-2015", "   ")])
    raw.loc[1, "itemDescription"] = None
    report = make_cleaner().clean(raw).report
    # empty date, empty member, None item and whitespace-only item
    assert report.missing_values_dropped == 4
    assert report.final_rows == 1


@pytest.mark.parametrize("bad_member", ["abc", "-5", "0", "12.5"])
def test_invalid_member_numbers_are_dropped(bad_member: str) -> None:
    raw = make_raw([("1001", "01-01-2015", "soda"), (bad_member, "01-01-2015", "soda")])
    report = make_cleaner().clean(raw).report
    assert report.invalid_members_dropped == 1
    assert report.final_rows == 1


def test_member_number_with_spaces_is_accepted() -> None:
    raw = make_raw([(" 1001 ", "01-01-2015", "soda")])
    data = make_cleaner().clean(raw).data
    assert data["member_number"].iloc[0] == 1001


@pytest.mark.parametrize("bad_date", ["31-02-2015", "2015-01-01", "1/1/15", "tomorrow"])
def test_invalid_dates_are_dropped(bad_date: str) -> None:
    raw = make_raw([("1001", "01-01-2015", "soda"), ("1001", bad_date, "soda")])
    report = make_cleaner().clean(raw).report
    assert report.invalid_dates_dropped == 1
    assert report.final_rows == 1


def test_missing_required_column_raises() -> None:
    raw = pd.DataFrame({"Member_number": ["1001"], "Date": ["01-01-2015"]})
    with pytest.raises(DataValidationError, match="itemDescription"):
        make_cleaner().clean(raw)


def test_no_valid_rows_raises() -> None:
    raw = make_raw([("abc", "01-01-2015", "soda")])
    with pytest.raises(DataValidationError, match="No valid rows"):
        make_cleaner().clean(raw)


# -------------------------------------------------------------------- baskets
def test_basket_id_combines_member_and_iso_date(raw_sample) -> None:
    data = make_cleaner().clean(raw_sample).data
    ids = set(data["basket_id"])
    assert "1001_2015-01-01" in ids
    assert "1001_2015-02-15" in ids
    assert len(ids) == 6


def test_single_item_baskets_are_counted() -> None:
    raw = make_raw([("1001", "01-01-2015", "soda"), ("1001", "01-01-2015", "soda"),
                    ("1002", "01-01-2015", "soda"), ("1002", "01-01-2015", "yogurt")])
    report = make_cleaner().clean(raw).report
    # 1001's basket was two rows of soda: after aggregation it holds one item.
    assert report.single_item_baskets == 1
    assert report.baskets == 2


def test_output_is_sorted_by_date_member_item(raw_sample) -> None:
    data = make_cleaner().clean(raw_sample).data
    expected = data.sort_values(["purchase_date", "member_number", "item"])
    pd.testing.assert_frame_equal(data, expected.reset_index(drop=True))


# --------------------------------------------------------------------- report
def test_report_summary_lists_every_step(raw_sample) -> None:
    rows = make_cleaner().clean(raw_sample).report.summary_rows()
    text = "\n".join(label for label, _ in rows)
    for label in ("Raw rows", "Invalid dates", "Duplicate rows", "Baskets"):
        assert label in text


def test_report_steps_reconcile(raw_sample) -> None:
    # Every raw row is accounted for: dropped at a step, merged, or kept.
    r = make_cleaner().clean(raw_sample).report
    rows_after_checks = (r.raw_rows - r.missing_values_dropped
                         - r.invalid_members_dropped - r.invalid_dates_dropped)
    assert rows_after_checks == r.total_quantity
    assert rows_after_checks - r.duplicate_rows == r.final_rows


def test_from_config_reads_policy_and_format(tmp_config) -> None:
    cleaner = DataCleaner.from_config(tmp_config)
    assert cleaner.duplicate_policy == tmp_config.duplicate_policy
    assert cleaner.date_format == tmp_config.date_format
