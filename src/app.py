# Creates the app's components once and connects them.

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.algorithms import ItemCooccurrenceGraph
from src.core import ActivityLogger, ConfigManager
from src.data import CleaningResult, DataCleaner, DataLoader
from src.db import BasketRepository, DatabaseManager
from src.services import BasketAnalytics, BasketFilter, ReportExporter

RELIABLE_PAIR_SHARE = 0.001


class BasketApp:
    def __init__(self, config: ConfigManager | None = None, db_path: str | Path | None = None):
        self.config = config or ConfigManager()
        self.config.ensure_output_dirs()
        self.logger = ActivityLogger.from_config(self.config)
        self.db = (DatabaseManager(db_path, self.config.path("schema_dir")) if db_path
                   else DatabaseManager.from_config(self.config))
        self.db.initialise_schema()
        self.repository = BasketRepository(self.db)
        self.analytics = BasketAnalytics.from_config(self.repository, self.config)
        self.exporter = ReportExporter()
        self._graph: ItemCooccurrenceGraph | None = None
        self._graph_at_change: int | None = None

    @property
    def _report_dir(self) -> Path:
        return self.config.path("processed_data").parent

    def load_dataset(self, csv_path: str | Path | None = None) -> CleaningResult:
        # backend only: clean the CSV and replace the database contents
        path = Path(csv_path) if csv_path else self.config.path("raw_data")
        raw = DataLoader(path, self.config.required_columns).load()
        result = DataCleaner.from_config(self.config).clean(raw)
        result.data.to_csv(self.config.path("processed_data"), index=False,
                           date_format="%Y-%m-%d")
        pd.DataFrame(result.report.summary_rows(), columns=["step", "value"]).to_csv(
            self._report_dir / "cleaning_report.csv", index=False)
        result.report.name_mapping_frame().to_csv(
            self._report_dir / "item_name_fixes.csv", index=False)
        counts = self.repository.load_cleaned_data(result.data)
        self.logger.log_action("load_dataset", source=str(path), **counts)
        return result

    def cleaning_tables(self) -> dict[str, pd.DataFrame]:
        # cleaning report saved by the last load (empty if data was never loaded here)
        files = {"Cleaning": "cleaning_report.csv", "Name fixes": "item_name_fixes.csv"}
        return {title: pd.read_csv(self._report_dir / name, dtype=str)
                for title, name in files.items() if (self._report_dir / name).exists()}

    def has_data(self) -> bool:
        return self.repository.summary_counts()["baskets"] > 0

    @property
    def graph(self) -> ItemCooccurrenceGraph:
        # rebuilt only when the database has changed
        changes = self.db.connection.total_changes
        if self._graph is None or self._graph_at_change != changes:
            self._graph = ItemCooccurrenceGraph.from_lines(self.analytics.lines)
            self._graph_at_change = changes
        return self._graph

    def selection(self, criteria: BasketFilter) -> tuple[BasketAnalytics, ItemCooccurrenceGraph]:
        # analytics and graph for the filtered baskets (the cached ones when nothing is set)
        if not criteria.active():
            return self.analytics, self.graph
        analytics = self.analytics.subset(criteria)
        return analytics, ItemCooccurrenceGraph.from_lines(analytics.lines)

    def report(self, criteria: BasketFilter) -> bytes:
        # Excel workbook of every analysis for the current selection
        analytics, graph = self.selection(criteria)
        sheets = self.exporter.full_report_sheets(analytics, graph, self.top_k,
                                                  self.reliable_min_count, self.cleaning_tables())
        return self.exporter.to_excel(sheets)

    @property
    def top_k(self) -> int:
        return self.config.top_k

    @property
    def min_pair_count(self) -> int:
        return self.config.min_cooccurrence_count

    @property
    def reliable_min_count(self) -> int:
        # pairs in fewer than 0.1% of baskets give unreliable lift
        return max(self.min_pair_count, int(self.graph.basket_count * RELIABLE_PAIR_SHARE))

    def close(self) -> None:
        self.db.close()
