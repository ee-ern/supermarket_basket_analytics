"""Sanity checks that the shared fixtures behave as documented.

If someone edits sample_baskets.csv, these fail first, which points straight
at the fixture rather than at the cleaner or database code that uses it.
"""

import pandas as pd


def test_sample_csv_matches_expected_counts(sample_csv_path, sample_expected) -> None:
    df = pd.read_csv(sample_csv_path)
    assert len(df) == sample_expected["raw_rows"]

    dates = pd.to_datetime(df["Date"], format="%d-%m-%Y", errors="coerce")
    assert dates.isna().sum() == sample_expected["invalid_dates"]

    df = df[dates.notna()].copy()
    df["item"] = (df["itemDescription"].str.strip().str.lower()
                  .str.replace(r"\s+", " ", regex=True))
    keys = ["Member_number", "Date", "item"]
    assert df.duplicated(keys).sum() == sample_expected["duplicate_rows"]

    aggregated = df.groupby(keys).size()
    assert len(aggregated) == sample_expected["rows_after_aggregation"]
    assert aggregated.sum() == sample_expected["total_quantity"]
    assert df["Member_number"].nunique() == sample_expected["members"]
    assert df["item"].nunique() == sample_expected["items"]
    assert df.groupby(["Member_number", "Date"]).ngroups == sample_expected["baskets"]


def test_memory_db_enforces_foreign_keys(memory_db) -> None:
    assert memory_db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
