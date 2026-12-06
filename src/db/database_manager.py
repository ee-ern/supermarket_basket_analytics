"""SQLite connection, schema set-up and transactions."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from src.core.activity_logger import ActivityLogger
from src.core.config_manager import ConfigManager
from src.core.exceptions import DatabaseError

DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parent / "schema"
MIN_SQLITE_VERSION = (3, 37, 0)   # needed for STRICT tables

logger = ActivityLogger.get_logger("DatabaseManager")


class DatabaseManager:
    """Owns the single SQLite connection used by the application.

    Responsibilities (and nothing else):
      - open the database file (or ":memory:" for tests)
      - switch on foreign-key enforcement for every connection
      - create the schema by running the .sql files in name order
      - provide transactions that commit on success and roll back on error
      - turn low-level sqlite3 errors into the app's own DatabaseError

    All SQL that reads or changes basket data lives in BasketRepository.
    """

    def __init__(self, db_path: str | Path, schema_dir: str | Path = DEFAULT_SCHEMA_DIR) -> None:
        self.db_path = str(db_path)
        self.schema_dir = Path(schema_dir)
        self._connection: sqlite3.Connection | None = None

    @classmethod
    def from_config(cls, config: ConfigManager) -> DatabaseManager:
        return cls(config.path("database"), config.path("schema_dir"))

    # ---------------------------------------------------------------- connect
    @property
    def connection(self) -> sqlite3.Connection:
        """The open connection; connects on first use."""
        if self._connection is None:
            self.connect()
        assert self._connection is not None
        return self._connection

    def connect(self) -> None:
        if sqlite3.sqlite_version_info < MIN_SQLITE_VERSION:
            raise DatabaseError(
                f"SQLite {sqlite3.sqlite_version} is too old; 3.37 or newer is required."
            )
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            # check_same_thread=False: the web dashboard (Streamlit) may run each
            # page refresh on a different thread. The app has one user, and every
            # write goes through transaction(), so sharing the connection is safe.
            self._connection = sqlite3.connect(self.db_path, check_same_thread=False)
            self._connection.row_factory = sqlite3.Row      # rows behave like dicts
            # SQLite ignores foreign keys unless this is set on EVERY connection.
            self._connection.execute("PRAGMA foreign_keys = ON")
        except sqlite3.Error as exc:
            raise DatabaseError(f"Could not open database {self.db_path}: {exc}") from exc
        logger.info("Connected to %s", self.db_path)

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
            logger.info("Closed %s", self.db_path)

    def __enter__(self) -> DatabaseManager:
        self.connect()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ----------------------------------------------------------------- schema
    def initialise_schema(self) -> list[str]:
        """Run every .sql file in schema_dir in name order; return the file names.

        The files use CREATE ... IF NOT EXISTS, so running this twice is safe.
        """
        sql_files = sorted(self.schema_dir.glob("*.sql"))
        if not sql_files:
            raise DatabaseError(f"No .sql schema files found in {self.schema_dir}")
        for sql_file in sql_files:
            try:
                self.connection.executescript(sql_file.read_text(encoding="utf-8"))
            except sqlite3.Error as exc:
                raise DatabaseError(f"Error in schema file {sql_file.name}: {exc}") from exc
        names = [sql_file.name for sql_file in sql_files]
        logger.info("Schema ready: %s", ", ".join(names))
        return names

    # ------------------------------------------------------------ transactions
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Group several statements so they all succeed or all fail.

            with db.transaction() as con:
                con.execute(...)
                con.execute(...)
        """
        con = self.connection
        try:
            with con:              # commits on success, rolls back on any exception
                yield con
        except sqlite3.Error as exc:
            logger.warning("Transaction rolled back: %s", exc)
            raise DatabaseError(f"Database operation failed: {exc}") from exc

    # ---------------------------------------------------------------- queries
    def query(self, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> list[sqlite3.Row]:
        """Run a read-only query and return all rows."""
        try:
            return self.connection.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise DatabaseError(f"Query failed: {exc}") from exc

    def table_counts(self) -> dict[str, int]:
        """Row count for every table, e.g. {'members': 3898, ...}."""
        tables = [row["name"] for row in self.query(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        # Table names come from sqlite_master, not from the user, so the
        # f-string here is safe; user values always go through ? parameters.
        return {table: self.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                for table in tables}
