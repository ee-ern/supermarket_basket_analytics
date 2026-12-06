"""Composition root: creates every component once and connects them.

The UI (and main.py) only talk to BasketApp, so no other class needs to know
how the others are built. Everything is configured from config.yaml.
"""

from __future__ import annotations

from pathlib import Path

from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph
from src.core.activity_logger import ActivityLogger
from src.core.config_manager import ConfigManager
from src.data.data_cleaner import CleaningReport, CleaningResult, DataCleaner
from src.data.data_loader import DataLoader
from src.db.basket_repository import BasketRepository
from src.db.database_manager import DatabaseManager
from src.services.basket_analytics import BasketAnalytics
from src.services.report_exporter import ReportExporter
from src.services.visualisation_service import VisualisationService


class BasketApp:
    """Holds the configured components and runs the load -> clean -> store pipeline."""

    def __init__(self, config: ConfigManager | None = None, db_path: str | Path | None = None):
        self.config = config or ConfigManager()
        self.config.ensure_output_dirs()
        self.logger = ActivityLogger.from_config(self.config)
        self.db = (DatabaseManager(db_path, self.config.path("schema_dir")) if db_path
                   else DatabaseManager.from_config(self.config))
        self.db.initialise_schema()
        self.repository = BasketRepository(self.db)
        self.analytics = BasketAnalytics.from_config(self.repository, self.config)
        self.charts = VisualisationService(self.config.path("charts_dir"))
        self.exporter = ReportExporter(self.config.path("exports_dir"))
        self.last_cleaning: CleaningReport | None = None
        self._graph: ItemCooccurrenceGraph | None = None
        self._graph_at_change: int | None = None

    # ------------------------------------------------------------- pipeline
    def load_dataset(self, csv_path: str | Path | None = None) -> CleaningResult:
        """Load a CSV (default: paths.raw_data), clean it, save it and store it in SQLite.

        Any file with the configured member/date/item columns can be loaded;
        the database is replaced with its contents.
        """
        path = Path(csv_path) if csv_path else self.config.path("raw_data")
        raw = DataLoader(path, self.config.required_columns).load()
        result = DataCleaner.from_config(self.config).clean(raw)
        result.data.to_csv(self.config.path("processed_data"), index=False,
                           date_format="%Y-%m-%d")
        result.report.name_mapping_frame().to_csv(
            self.config.path("exports_dir") / "item_name_mapping.csv", index=False)
        counts = self.repository.load_cleaned_data(result.data)
        self.last_cleaning = result.report
        self.logger.log_action("load_dataset", source=str(path), **counts)
        return result

    def has_data(self) -> bool:
        return self.repository.summary_counts()["baskets"] > 0

    # ---------------------------------------------------------------- graph
    @property
    def graph(self) -> ItemCooccurrenceGraph:
        """Co-occurrence graph of the current data, rebuilt only when the data changed."""
        changes = self.db.connection.total_changes
        if self._graph is None or self._graph_at_change != changes:
            self._graph = ItemCooccurrenceGraph.from_lines(self.analytics.lines)
            self._graph_at_change = changes
        return self._graph

    # ------------------------------------------------------------- settings
    @property
    def top_k(self) -> int:
        return self.config.top_k

    @property
    def min_pair_count(self) -> int:
        return self.config.min_cooccurrence_count

    def close(self) -> None:
        self.db.close()
