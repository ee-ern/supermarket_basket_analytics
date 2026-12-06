"""All SQL that reads or changes basket data: loading, CRUD, search, summaries."""

from __future__ import annotations

import numbers
import sqlite3
from datetime import date, datetime
from typing import Any

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DatabaseError, DataValidationError
from src.data.data_cleaner import CLEAN_COLUMNS, DataCleaner
from src.db.database_manager import DatabaseManager

logger = ActivityLogger.get_logger("BasketRepository")

# One row per product in a basket, with everything a caller needs to read it.
_LINES_SELECT = """
    SELECT b.basket_id, b.member_id, b.purchase_date, i.item_name, bi.quantity
    FROM basket_items AS bi
    JOIN baskets AS b ON b.basket_id = bi.basket_id
    JOIN items   AS i ON i.item_id   = bi.item_id
"""


# Ready-made queries offered by the "Run SQL queries" menu (read-only).
# They are also the project's example SQL deliverable: each shows a different technique.
EXAMPLE_QUERIES: dict[str, str] = {
    "Baskets and units per year (GROUP BY on a date part)": """
        SELECT strftime('%Y', b.purchase_date) AS year,
               COUNT(DISTINCT b.basket_id)     AS baskets,
               SUM(bi.quantity)                AS units
        FROM baskets AS b JOIN basket_items AS bi ON bi.basket_id = b.basket_id
        GROUP BY year ORDER BY year""",
    "Top 10 items by baskets (JOIN + GROUP BY + ORDER BY + LIMIT)": """
        SELECT i.item_name, COUNT(*) AS baskets, SUM(bi.quantity) AS units
        FROM basket_items AS bi JOIN items AS i ON i.item_id = bi.item_id
        GROUP BY i.item_id ORDER BY baskets DESC LIMIT 10""",
    "Members with more baskets than average (sub-query in HAVING)": """
        SELECT member_id, COUNT(*) AS baskets
        FROM baskets GROUP BY member_id
        HAVING COUNT(*) > (SELECT AVG(n) FROM
                           (SELECT COUNT(*) AS n FROM baskets GROUP BY member_id))
        ORDER BY baskets DESC, member_id LIMIT 20""",
    "Average basket size per month (nested aggregation)": """
        SELECT strftime('%Y-%m', b.purchase_date) AS month,
               ROUND(AVG(s.items), 2)             AS avg_items_per_basket
        FROM baskets AS b
        JOIN (SELECT basket_id, COUNT(*) AS items FROM basket_items GROUP BY basket_id) AS s
             ON s.basket_id = b.basket_id
        GROUP BY month ORDER BY month""",
    "Busiest 10 days (date ranking)": """
        SELECT purchase_date, COUNT(*) AS baskets
        FROM baskets GROUP BY purchase_date ORDER BY baskets DESC, purchase_date LIMIT 10""",
    "Items bought by only one member (rare items)": """
        SELECT i.item_name, COUNT(DISTINCT b.member_id) AS members
        FROM basket_items AS bi
        JOIN items AS i   ON i.item_id = bi.item_id
        JOIN baskets AS b ON b.basket_id = bi.basket_id
        GROUP BY i.item_id HAVING members = 1 ORDER BY i.item_name""",
}


class BasketRepository:
    """The only class that writes SQL about baskets (the repository pattern).

    Analytics, algorithms and the CLI call these methods instead of writing
    SQL themselves, so the database design can change in one place.
    Every value that comes from outside goes through a ? parameter, never
    string formatting, which prevents SQL injection.
    """

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    # ================================================================ helpers
    @staticmethod
    def _iso_date(value: str | date | datetime) -> str:
        """Accept a date, datetime or 'YYYY-MM-DD' text; return 'YYYY-MM-DD'."""
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        try:
            return datetime.strptime(str(value).strip(), "%Y-%m-%d").date().isoformat()
        except ValueError as exc:
            raise DataValidationError(f"Invalid date '{value}': use YYYY-MM-DD.") from exc

    @staticmethod
    def _positive_int(value: Any, label: str) -> int:
        """Accept 5 or '5' (e.g. typed in the menu); reject 0, -1, 2.5, 'abc', True."""
        if isinstance(value, numbers.Integral) and not isinstance(value, bool):
            number = int(value)          # also accepts numpy integers from pandas
        elif isinstance(value, str) and value.strip().isdigit():
            number = int(value.strip())
        else:
            raise DataValidationError(f"{label} must be a whole number, got '{value}'.")
        if number <= 0:
            raise DataValidationError(f"{label} must be greater than 0, got {number}.")
        return number

    @staticmethod
    def _clean_name(item_name: str) -> str:
        name = DataCleaner.standardise_item_name(item_name)
        if not name:
            raise DataValidationError("Item name cannot be blank.")
        return name

    def _item_id(self, con: sqlite3.Connection, item_name: str, create: bool) -> int:
        """Look up an item's id; optionally create the item if it is new."""
        if create:
            con.execute("INSERT OR IGNORE INTO items (item_name) VALUES (?)", (item_name,))
        row = con.execute("SELECT item_id FROM items WHERE item_name = ?", (item_name,)).fetchone()
        if row is None:
            raise DatabaseError(f"Item '{item_name}' does not exist.")
        return row["item_id"]

    def _require_basket(self, con: sqlite3.Connection, basket_id: int) -> None:
        row = con.execute("SELECT 1 FROM baskets WHERE basket_id = ?", (basket_id,)).fetchone()
        if row is None:
            raise DatabaseError(f"Basket {basket_id} does not exist.")

    # =================================================================== load
    def load_cleaned_data(self, cleaned: pd.DataFrame) -> dict[str, int]:
        """Replace all data with the cleaned dataset, in one transaction.

        Steps: clear tables -> members -> items -> baskets -> basket_items.
        executemany sends each table in one batch, and the single transaction
        means a failure part-way leaves the previous data untouched.
        """
        missing = set(CLEAN_COLUMNS) - set(cleaned.columns)
        if missing:
            raise DataValidationError(f"Cleaned data is missing columns: {sorted(missing)}")

        df = cleaned.copy()
        df["purchase_date"] = pd.to_datetime(df["purchase_date"]).dt.strftime("%Y-%m-%d")
        # The table stores one row per item per basket. If the 'keep' policy left
        # repeated rows, their quantities are added together here.
        lines = (df.groupby(["member_number", "purchase_date", "item"], as_index=False)
                   ["quantity"].sum())
        basket_keys = lines[["member_number", "purchase_date"]].drop_duplicates()

        with self.db.transaction() as con:
            for table in ("basket_items", "baskets", "items", "members"):   # children first
                con.execute(f"DELETE FROM {table}")                        # fixed names, safe
            con.executemany("INSERT INTO members (member_id) VALUES (?)",
                            [(int(m),) for m in sorted(lines["member_number"].unique())])
            con.executemany("INSERT INTO items (item_name) VALUES (?)",
                            [(name,) for name in sorted(lines["item"].unique())])
            con.executemany("INSERT INTO baskets (member_id, purchase_date) VALUES (?, ?)",
                            [(int(m), d) for m, d in basket_keys.itertuples(index=False)])

            # Map the natural keys to the ids SQLite just generated.
            basket_ids = {(r["member_id"], r["purchase_date"]): r["basket_id"]
                          for r in con.execute("SELECT basket_id, member_id, purchase_date "
                                               "FROM baskets")}
            item_ids = {r["item_name"]: r["item_id"]
                        for r in con.execute("SELECT item_id, item_name FROM items")}
            con.executemany(
                "INSERT INTO basket_items (basket_id, item_id, quantity) VALUES (?, ?, ?)",
                [(basket_ids[(int(m), d)], item_ids[item], int(q))
                 for m, d, item, q in lines.itertuples(index=False)])

        counts = self.db.table_counts()
        logger.info("Loaded cleaned data: %s", counts)
        return counts

    # ================================================================= create
    def add_basket(self, member_id: int, purchase_date: str | date) -> int:
        """Create an empty basket (and the member if new); return its basket_id."""
        member = self._positive_int(member_id, "Member number")
        day = self._iso_date(purchase_date)
        with self.db.transaction() as con:
            existing = con.execute("SELECT basket_id FROM baskets WHERE member_id = ? "
                                   "AND purchase_date = ?", (member, day)).fetchone()
            if existing is not None:
                raise DataValidationError(
                    f"Member {member} already has basket {existing['basket_id']} on {day}.")
            con.execute("INSERT OR IGNORE INTO members (member_id) VALUES (?)", (member,))
            basket_id = con.execute("INSERT INTO baskets (member_id, purchase_date) "
                                    "VALUES (?, ?)", (member, day)).lastrowid
        logger.info("Added basket %s for member %s on %s", basket_id, member, day)
        return int(basket_id)

    def add_item(self, basket_id: int, item_name: str, quantity: int = 1) -> int:
        """Add an item to a basket (creating the item if new); return its new quantity.

        If the item is already in the basket, the quantity is added to it
        (an "upsert"), matching how repeated purchases were cleaned.
        """
        qty = self._positive_int(quantity, "Quantity")
        name = self._clean_name(item_name)
        with self.db.transaction() as con:
            self._require_basket(con, basket_id)
            item_id = self._item_id(con, name, create=True)
            con.execute(
                "INSERT INTO basket_items (basket_id, item_id, quantity) VALUES (?, ?, ?) "
                "ON CONFLICT (basket_id, item_id) "
                "DO UPDATE SET quantity = quantity + excluded.quantity",
                (basket_id, item_id, qty))
            new_qty = con.execute("SELECT quantity FROM basket_items WHERE basket_id = ? "
                                  "AND item_id = ?", (basket_id, item_id)).fetchone()["quantity"]
        logger.info("Basket %s: %s quantity now %s", basket_id, name, new_qty)
        return int(new_qty)

    # =================================================================== read
    def get_basket(self, basket_id: int) -> dict[str, Any] | None:
        """One basket with its items, or None if it does not exist."""
        header = self.db.query("SELECT basket_id, member_id, purchase_date FROM baskets "
                               "WHERE basket_id = ?", (basket_id,))
        if not header:
            return None
        items = self.db.query("SELECT i.item_name, bi.quantity FROM basket_items AS bi "
                              "JOIN items AS i ON i.item_id = bi.item_id "
                              "WHERE bi.basket_id = ? ORDER BY i.item_name", (basket_id,))
        return {**dict(header[0]), "items": [dict(row) for row in items]}

    def get_member_baskets(self, member_id: int) -> list[sqlite3.Row]:
        """A member's baskets, newest first, with item and quantity totals."""
        return self.db.query(
            "SELECT b.basket_id, b.purchase_date, COUNT(bi.item_id) AS distinct_items, "
            "       COALESCE(SUM(bi.quantity), 0) AS total_quantity "
            "FROM baskets AS b LEFT JOIN basket_items AS bi ON bi.basket_id = b.basket_id "
            "WHERE b.member_id = ? GROUP BY b.basket_id ORDER BY b.purchase_date DESC",
            (member_id,))

    def search(self, member_id: int | None = None, item: str | None = None,
               date_from: str | date | None = None, date_to: str | date | None = None,
               limit: int | None = None) -> list[sqlite3.Row]:
        """Basket lines matching every filter given (all optional, combined with AND).

        item matches part of a name ('milk' finds 'whole milk' and 'uht-milk').
        The WHERE clause is built from fixed text; only ? placeholders carry values.
        """
        conditions: list[str] = []
        params: list[Any] = []
        if member_id is not None:
            conditions.append("b.member_id = ?")
            params.append(self._positive_int(member_id, "Member number"))
        if item:
            conditions.append("i.item_name LIKE ?")
            params.append(f"%{self._clean_name(item)}%")
        if date_from is not None:
            conditions.append("b.purchase_date >= ?")
            params.append(self._iso_date(date_from))
        if date_to is not None:
            conditions.append("b.purchase_date <= ?")
            params.append(self._iso_date(date_to))
        if date_from is not None and date_to is not None and params[-2] > params[-1]:
            raise DataValidationError("Start date is after end date.")

        sql = _LINES_SELECT
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY b.purchase_date, b.member_id, i.item_name"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(self._positive_int(limit, "Limit"))
        return self.db.query(sql, tuple(params))

    def lines_frame(self) -> pd.DataFrame:
        """Every basket line as a DataFrame (input for analytics and the graph)."""
        return pd.read_sql_query(_LINES_SELECT + " ORDER BY b.basket_id, i.item_name",
                                 self.db.connection, parse_dates=["purchase_date"])

    # ================================================================= update
    def update_quantity(self, basket_id: int, item_name: str, quantity: int) -> None:
        """Set the quantity of an item already in a basket."""
        qty = self._positive_int(quantity, "Quantity")
        name = self._clean_name(item_name)
        with self.db.transaction() as con:
            item_id = self._item_id(con, name, create=False)
            changed = con.execute("UPDATE basket_items SET quantity = ? WHERE basket_id = ? "
                                  "AND item_id = ?", (qty, basket_id, item_id)).rowcount
        if changed == 0:
            raise DatabaseError(f"'{name}' is not in basket {basket_id}.")
        logger.info("Basket %s: %s quantity set to %s", basket_id, name, qty)

    def update_basket_date(self, basket_id: int, new_date: str | date) -> None:
        """Move a basket to another date (e.g. to correct a data-entry error)."""
        day = self._iso_date(new_date)
        with self.db.transaction() as con:
            changed = con.execute("UPDATE baskets SET purchase_date = ? WHERE basket_id = ?",
                                  (day, basket_id)).rowcount
        if changed == 0:
            raise DatabaseError(f"Basket {basket_id} does not exist.")
        logger.info("Basket %s moved to %s", basket_id, day)

    # ================================================================= delete
    def remove_item(self, basket_id: int, item_name: str) -> None:
        """Remove one item from a basket."""
        name = self._clean_name(item_name)
        with self.db.transaction() as con:
            item_id = self._item_id(con, name, create=False)
            changed = con.execute("DELETE FROM basket_items WHERE basket_id = ? AND item_id = ?",
                                  (basket_id, item_id)).rowcount
        if changed == 0:
            raise DatabaseError(f"'{name}' is not in basket {basket_id}.")
        logger.info("Basket %s: removed %s", basket_id, name)

    def delete_basket(self, basket_id: int) -> None:
        """Delete a basket; its lines are removed by ON DELETE CASCADE."""
        with self.db.transaction() as con:
            changed = con.execute("DELETE FROM baskets WHERE basket_id = ?",
                                  (basket_id,)).rowcount
        if changed == 0:
            raise DatabaseError(f"Basket {basket_id} does not exist.")
        logger.info("Deleted basket %s", basket_id)

    # ========================================================= summary SQL
    def summary_counts(self) -> dict[str, int]:
        """Headline numbers for the dataset as stored."""
        row = self.db.query(
            "SELECT (SELECT COUNT(*) FROM members)             AS members, "
            "       (SELECT COUNT(*) FROM items)               AS items, "
            "       (SELECT COUNT(*) FROM baskets)             AS baskets, "
            "       (SELECT COUNT(*) FROM basket_items)        AS basket_lines, "
            "       (SELECT COALESCE(SUM(quantity), 0) FROM basket_items) AS total_quantity")[0]
        return dict(row)

    def _limit_clause(self, limit: int | None) -> tuple[str, tuple[int, ...]]:
        """' LIMIT ?' and its parameter, or nothing when limit is None (all rows)."""
        if limit is None:
            return "", ()
        return " LIMIT ?", (self._positive_int(limit, "Limit"),)

    def item_frequencies(self, limit: int | None = None,
                         ascending: bool = False) -> list[sqlite3.Row]:
        """Items ranked by how many baskets contain them (all items unless limited)."""
        order = "ASC" if ascending else "DESC"          # chosen from two fixed words
        limit_sql, limit_params = self._limit_clause(limit)
        return self.db.query(
            "SELECT i.item_name, COUNT(*) AS baskets, SUM(bi.quantity) AS total_quantity "
            "FROM basket_items AS bi JOIN items AS i ON i.item_id = bi.item_id "
            f"GROUP BY i.item_id ORDER BY baskets {order}, i.item_name{limit_sql}",
            limit_params)

    def member_activity(self, limit: int | None = None) -> list[sqlite3.Row]:
        """Members ranked by baskets, then units bought (all members unless limited)."""
        limit_sql, limit_params = self._limit_clause(limit)
        return self.db.query(
            "SELECT b.member_id, COUNT(DISTINCT b.basket_id) AS baskets, "
            "       SUM(bi.quantity) AS total_quantity "
            "FROM baskets AS b JOIN basket_items AS bi ON bi.basket_id = b.basket_id "
            "GROUP BY b.member_id ORDER BY baskets DESC, total_quantity DESC, b.member_id"
            f"{limit_sql}", limit_params)

    def monthly_basket_counts(self) -> list[sqlite3.Row]:
        """Number of baskets per calendar month ('YYYY-MM')."""
        return self.db.query(
            "SELECT strftime('%Y-%m', purchase_date) AS month, COUNT(*) AS baskets "
            "FROM baskets GROUP BY month ORDER BY month")

    def basket_size_distribution(self) -> list[sqlite3.Row]:
        """How many baskets contain 1, 2, 3 ... distinct items."""
        return self.db.query(
            "SELECT basket_size, COUNT(*) AS baskets FROM ("
            "    SELECT basket_id, COUNT(*) AS basket_size FROM basket_items GROUP BY basket_id"
            ") GROUP BY basket_size ORDER BY basket_size")

    def item_pairs(self, limit: int | None = None, min_count: int = 1) -> list[sqlite3.Row]:
        """Pairs of items bought in the same basket, most common first (self-join).

        a.item_id < b.item_id counts each pair once, not as (A,B) and (B,A).
        min_count = 1 keeps every pair; all pairs are returned unless limited.
        """
        limit_sql, limit_params = self._limit_clause(limit)
        return self.db.query(
            "SELECT ia.item_name AS item_a, ib.item_name AS item_b, COUNT(*) AS baskets "
            "FROM basket_items AS a "
            "JOIN basket_items AS b ON a.basket_id = b.basket_id AND a.item_id < b.item_id "
            "JOIN items AS ia ON ia.item_id = a.item_id "
            "JOIN items AS ib ON ib.item_id = b.item_id "
            "GROUP BY a.item_id, b.item_id HAVING COUNT(*) >= ? "
            f"ORDER BY baskets DESC, item_a, item_b{limit_sql}",
            (self._positive_int(min_count, "Minimum count"), *limit_params))

    # ================================================== user-written SQL (menu)
    def run_read_only_query(self, sql: str) -> list[sqlite3.Row]:
        """Run SQL typed by the user, with writes blocked.

        PRAGMA query_only makes SQLite itself refuse INSERT/UPDATE/DELETE/DROP,
        which is safer than trying to inspect the text of the query.
        """
        if not sql or not sql.strip():
            raise DataValidationError("Query is empty.")
        con = self.db.connection
        con.execute("PRAGMA query_only = ON")
        try:
            return con.execute(sql).fetchall()
        except sqlite3.Error as exc:
            raise DatabaseError(f"Query rejected: {exc}") from exc
        finally:
            con.execute("PRAGMA query_only = OFF")
