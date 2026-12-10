# Tests for the dashboard charts and the Excel export.

import io
from pathlib import Path

import altair as alt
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
from src.ui import charts
from tests.helpers import REQUIRED, make_cleaner


@pytest.fixture
def loaded(sample_csv_path: Path):
    result = make_cleaner().clean(DataLoader(sample_csv_path, REQUIRED).load())
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    repo = BasketRepository(db)
    repo.load_cleaned_data(result.data)
    analytics = BasketAnalytics(repo, default_n=5)
    graph = ItemCooccurrenceGraph.from_lines(analytics.lines)
    cleaning = {"Cleaning": pd.DataFrame(result.report.summary_rows(), columns=["step", "value"]),
                "Name fixes": result.report.name_mapping_frame()}
    yield analytics, graph, cleaning
    db.close()


def every_chart(analytics: BasketAnalytics, graph: ItemCooccurrenceGraph) -> dict[str, object]:
    recs = graph.to_frame(graph.recommend("whole milk", 5))
    return {
        "monthly": charts.monthly_trend(analytics.monthly_activity()),
        "years": charts.year_comparison(analytics.monthly_activity()),
        "daily": charts.daily_trend(analytics.daily_activity()),
        "heatmap": charts.activity_heatmap(analytics.activity_heatmap()),
        "weekday": charts.weekday_columns(analytics.weekday_activity()),
        "donut": charts.basket_size_donut(analytics.basket_size_distribution()),
        "top": charts.top_items_bars(analytics.top_items(5)),
        "bottom": charts.bottom_items_lollipop(analytics.bottom_items(5)),
        "concentration": charts.item_concentration(analytics.item_concentration()),
        "pairs_heatmap": charts.pair_heatmap(analytics.pair_matrix(5)),
        "pairs": charts.common_pairs_bars(analytics.common_pairs(5)),
        "members_hist": charts.member_histogram(analytics.member_frequency()),
        "bubbles": charts.member_bubbles(analytics.purchases_per_member()),
        "members": charts.top_members_bars(analytics.most_active_members(5)),
        "lift": charts.recommendation_bars(recs, "lift", "whole milk"),
        "confidence": charts.recommendation_bars(recs, "confidence", "whole milk"),
        "central": charts.central_items_bars(pd.DataFrame(graph.centrality(5))),
        "network": charts.network(graph),
    }


def test_every_chart_builds_a_valid_spec(loaded) -> None:
    analytics, graph, _ = loaded
    for name, chart in every_chart(analytics, graph).items():
        assert isinstance(chart, alt.TopLevelMixin), name
        spec = chart.to_dict()
        assert spec["$schema"].startswith("https://vega.github.io/schema/vega-lite"), name


def test_charts_use_the_macaron_palette(loaded) -> None:
    analytics, _, _ = loaded
    spec = str(charts.top_items_bars(analytics.top_items(5)).to_dict())
    assert charts.ROSE in spec


def test_charts_follow_a_filtered_selection(loaded) -> None:
    from src.services.basket_analytics import BasketFilter

    analytics, _, _ = loaded
    view = analytics.subset(BasketFilter(member_id=1001))
    data = charts.top_items_bars(view.top_items(5)).to_dict()["datasets"]
    rows = next(iter(data.values()))
    assert {row["item_name"] for row in rows} == {"whole milk", "rolls/buns", "yogurt"}


def test_full_excel_report(loaded) -> None:
    analytics, graph, cleaning = loaded
    sheets = ReportExporter().full_report_sheets(analytics, graph, n=5, cleaning=cleaning)
    data = io.BytesIO(ReportExporter.to_excel(sheets))
    workbook = load_workbook(data, read_only=True)
    assert workbook.sheetnames[:3] == ["Cleaning", "Name fixes", "Overview"]
    assert "Pairs by lift" in workbook.sheetnames
    top = pd.read_excel(data, sheet_name="Top items")
    assert top.loc[0, "item_name"] == "whole milk"
    assert pd.read_excel(data, sheet_name="Cleaning").loc[0, "step"] == "Raw rows"


def test_excel_with_only_empty_tables_rejected() -> None:
    with pytest.raises(DataValidationError, match="empty"):
        ReportExporter.to_excel({"Empty": pd.DataFrame()})


def test_excel_skips_empty_sheets() -> None:
    data = ReportExporter.to_excel({"Data": pd.DataFrame({"a": [1]}), "Empty": pd.DataFrame()})
    assert load_workbook(io.BytesIO(data), read_only=True).sheetnames == ["Data"]
