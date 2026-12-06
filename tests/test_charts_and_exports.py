"""Tests for VisualisationService and ReportExporter (files are written to tmp_path)."""

from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph
from src.core.exceptions import DataValidationError
from src.data.data_loader import DataLoader
from src.db.basket_repository import BasketRepository
from src.db.database_manager import DatabaseManager
from src.services.basket_analytics import BasketAnalytics
from src.services.report_exporter import ReportExporter
from src.services.visualisation_service import VisualisationService
from tests.helpers import REQUIRED, make_cleaner

PNG_SIGNATURE = b"\x89PNG"


@pytest.fixture
def loaded(sample_csv_path: Path):
    result = make_cleaner().clean(DataLoader(sample_csv_path, REQUIRED).load())
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    repo = BasketRepository(db)
    repo.load_cleaned_data(result.data)
    analytics = BasketAnalytics(repo, default_n=5)
    graph = ItemCooccurrenceGraph.from_lines(analytics.lines)
    yield analytics, graph, result.report
    db.close()


# ================================================================= charts
def test_create_all_charts(loaded, tmp_path: Path) -> None:
    analytics, graph, _ = loaded
    paths = VisualisationService(tmp_path / "charts").create_all(analytics, graph, n=5)
    assert [p.name for p in paths] == ["top_items.png", "monthly_trend.png",
                                       "basket_sizes.png", "active_members.png",
                                       "weekday_activity.png", "cooccurrence_network.png"]
    for path in paths:
        assert path.read_bytes()[:4] == PNG_SIGNATURE and path.stat().st_size > 5_000


def test_chart_rejects_empty_table(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError, match="No data"):
        VisualisationService(tmp_path).top_items_chart(pd.DataFrame(), 0)


def test_chart_rejects_wrong_columns(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError, match="needs columns"):
        VisualisationService(tmp_path).basket_size_chart(pd.DataFrame({"x": [1]}))


def test_create_all_on_empty_database(tmp_path: Path) -> None:
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    analytics = BasketAnalytics(BasketRepository(db))
    with pytest.raises(DataValidationError, match="empty"):
        VisualisationService(tmp_path).create_all(analytics, ItemCooccurrenceGraph())
    db.close()


# ================================================================ exports
def test_export_csv(loaded, tmp_path: Path) -> None:
    analytics, _, _ = loaded
    path = ReportExporter(tmp_path).export_csv(analytics.lines, "filtered lines!")
    assert path.name.startswith("filtered_lines_") and path.suffix == ".csv"
    assert len(pd.read_csv(path)) == len(analytics.lines)


def test_export_never_overwrites(loaded, tmp_path: Path) -> None:
    analytics, _, _ = loaded
    exporter = ReportExporter(tmp_path)
    first = exporter.export_csv(analytics.top_items(), "top")
    second = exporter.export_csv(analytics.top_items(), "top")
    assert first != second and first.exists() and second.exists()


def test_export_empty_table_rejected(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError, match="empty"):
        ReportExporter(tmp_path).export_csv(pd.DataFrame(), "nothing")


def test_full_excel_report(loaded, tmp_path: Path) -> None:
    analytics, graph, cleaning = loaded
    path = ReportExporter(tmp_path).export_full_report(analytics, graph, n=5,
                                                       cleaning=cleaning)
    workbook = load_workbook(path, read_only=True)
    assert workbook.sheetnames == ["Cleaning", "Overview", "Top items", "Bottom items",
                                   "Active members", "Member spread", "Monthly", "Weekday",
                                   "Basket sizes", "Common pairs", "Pairs by lift",
                                   "Central items"]
    top = pd.read_excel(path, sheet_name="Top items")
    assert top.loc[0, "item_name"] == "whole milk"
    cleaning_sheet = pd.read_excel(path, sheet_name="Cleaning")
    assert cleaning_sheet.loc[0, "step"] == "Raw rows"


def test_excel_skips_empty_sheets(tmp_path: Path) -> None:
    path = ReportExporter(tmp_path).export_excel(
        {"Data": pd.DataFrame({"a": [1]}), "Empty": pd.DataFrame()}, "test")
    assert load_workbook(path, read_only=True).sheetnames == ["Data"]
