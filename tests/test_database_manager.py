"""Tests for DatabaseManager and the SQL schema."""

from pathlib import Path

import pytest

from src.core.exceptions import DatabaseError
from src.db.database_manager import DatabaseManager

TABLES = {"members", "items", "baskets", "basket_items"}


@pytest.fixture
def db():
    manager = DatabaseManager(":memory:")
    manager.initialise_schema()
    yield manager
    manager.close()


def test_schema_creates_all_tables(db) -> None:
    assert set(db.table_counts()) == TABLES
    assert all(count == 0 for count in db.table_counts().values())


def test_schema_can_run_twice(db) -> None:
    assert db.initialise_schema() == ["01_tables.sql", "02_indexes.sql"]


def test_indexes_exist(db) -> None:
    names = {row["name"] for row in db.query("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"idx_baskets_purchase_date", "idx_basket_items_item_id"} <= names


def test_foreign_keys_are_enforced(db) -> None:
    with pytest.raises(DatabaseError, match="FOREIGN KEY"):
        with db.transaction() as con:
            con.execute("INSERT INTO baskets (member_id, purchase_date) VALUES (999, '2015-01-01')")


@pytest.mark.parametrize("bad_sql", [
    "INSERT INTO members VALUES (0)",                                         # not positive
    "INSERT INTO members VALUES ('abc')",                                     # STRICT type
    "INSERT INTO items (item_name) VALUES ('Whole Milk')",                    # not cleaned
    "INSERT INTO baskets (member_id, purchase_date) VALUES (1, '2015-02-31')",  # impossible
    "INSERT INTO baskets (member_id, purchase_date) VALUES (1, '01-01-2015')",  # wrong format
])
def test_check_constraints_reject_bad_rows(db, bad_sql: str) -> None:
    with db.transaction() as con:
        con.execute("INSERT INTO members VALUES (1)")
    with pytest.raises(DatabaseError):
        with db.transaction() as con:
            con.execute(bad_sql)


def test_failed_transaction_rolls_back_everything(db) -> None:
    with pytest.raises(DatabaseError):
        with db.transaction() as con:
            con.execute("INSERT INTO members VALUES (1)")
            con.execute("INSERT INTO members VALUES (1)")    # duplicate key -> error
    assert db.table_counts()["members"] == 0                # first insert undone too


def test_cascade_delete_removes_baskets_and_lines(db) -> None:
    with db.transaction() as con:
        con.execute("INSERT INTO members VALUES (1)")
        con.execute("INSERT INTO items (item_name) VALUES ('soda')")
        con.execute("INSERT INTO baskets (member_id, purchase_date) VALUES (1, '2015-01-01')")
        con.execute("INSERT INTO basket_items VALUES (1, 1, 2)")
        con.execute("DELETE FROM members WHERE member_id = 1")
    counts = db.table_counts()
    assert counts["baskets"] == 0 and counts["basket_items"] == 0
    assert counts["items"] == 1                              # products are kept


def test_missing_schema_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(DatabaseError, match="No .sql schema files"):
        DatabaseManager(":memory:", tmp_path).initialise_schema()


def test_bad_query_raises_database_error(db) -> None:
    with pytest.raises(DatabaseError, match="Query failed"):
        db.query("SELECT * FROM no_such_table")


def test_file_database_is_created_on_disk(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "test.db"
    with DatabaseManager(path) as manager:
        manager.initialise_schema()
    assert path.is_file()


def test_from_config_uses_configured_paths(tmp_config) -> None:
    manager = DatabaseManager.from_config(tmp_config)
    assert manager.db_path == str(tmp_config.path("database"))
    assert manager.schema_dir == tmp_config.path("schema_dir")
