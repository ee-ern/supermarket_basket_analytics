"""Tests for the Streamlit dashboard, run headlessly with streamlit's AppTest."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.core.config_manager import ConfigManager
from src.db.database_manager import DEFAULT_SCHEMA_DIR

DASHBOARD = str(Path(__file__).resolve().parents[1] / "src" / "ui" / "dashboard.py")
PAGES = ["Overview", "Filter & analyse", "Search records (SQL)", "Manage baskets",
         "Items & members", "Trends", "Recommendations", "SQL queries", "Charts & exports",
         "Load data"]


@pytest.fixture
def dashboard(tmp_path: Path, config_data: dict, write_config, sample_csv_path, monkeypatch):
    """The dashboard running on the sample CSV, with every output in tmp_path."""
    # Absolute paths: the dashboard builds its own ConfigManager from the file,
    # so relative paths would point at the real project folder.
    paths = config_data["paths"]
    for key, value in paths.items():
        paths[key] = str(tmp_path / value)
    paths["schema_dir"] = str(DEFAULT_SCHEMA_DIR)
    paths["raw_data"] = str(sample_csv_path)
    config = ConfigManager(write_config(config_data))
    monkeypatch.setenv("BASKET_CONFIG", str(config.config_path))
    st.cache_resource.clear()
    app_test = AppTest.from_file(DASHBOARD, default_timeout=60).run()
    yield app_test, config
    st.cache_resource.clear()


def open_page(app_test: AppTest, page: str) -> AppTest:
    app_test.sidebar.radio(key="page").set_value(page).run()
    assert not app_test.exception, app_test.exception
    return app_test


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_errors(dashboard, page) -> None:
    app_test, _ = dashboard
    open_page(app_test, page)
    assert not app_test.error
    assert app_test.title[0].value == page


def test_overview_metrics_come_from_the_data(dashboard, sample_expected) -> None:
    app_test, _ = dashboard
    values = {m.label: m.value for m in app_test.metric}
    assert values["Baskets"] == str(sample_expected["baskets"])
    assert values["Members"] == str(sample_expected["members"])


def test_filter_form(dashboard) -> None:
    app_test, _ = open_page(dashboard[0], "Filter & analyse"), None
    app_test.text_input[0].set_value("milk")
    app_test.button[0].click().run()
    assert "item=milk" in app_test.subheader[0].value
    assert len(app_test.dataframe[0].value) == 6          # 5 whole milk + 1 uht-milk


def test_sql_search_form(dashboard) -> None:
    app_test = open_page(dashboard[0], "Search records (SQL)")
    app_test.number_input[0].set_value(1001)
    app_test.button[0].click().run()
    assert len(app_test.dataframe[0].value) == 4


def test_crud_forms(dashboard) -> None:
    app_test = open_page(dashboard[0], "Manage baskets")
    # Add tab: the first form creates a basket for member 2000 on today's date.
    add_member = next(n for n in app_test.number_input if n.label == "Member number"
                      and n.key is None)
    add_member.set_value(2000)
    next(b for b in app_test.button if b.label == "Create basket").click().run()
    assert any("Created basket 7" in s.value for s in app_test.success)
    # Delete without ticking the confirmation box is refused.
    delete_id = next(n for n in app_test.number_input if n.key == "delete_basket_id")
    delete_id.set_value(7)
    next(b for b in app_test.button if b.label == "Delete basket").click().run()
    assert any("Tick the box" in e.value for e in app_test.error)


def test_recommendations_use_selected_ranking(dashboard) -> None:
    app_test = open_page(dashboard[0], "Recommendations")
    app_test.radio(key="ranking").set_value("count").run()
    assert "count" in app_test.caption[0].value
    assert not app_test.exception


def test_custom_sql_is_read_only(dashboard) -> None:
    app_test = open_page(dashboard[0], "SQL queries")
    app_test.text_area[0].set_value("DELETE FROM items")
    app_test.button[0].click().run()
    assert any("Query rejected" in e.value for e in app_test.error)


def test_charts_and_excel_buttons(dashboard) -> None:
    app_test, config = dashboard
    open_page(app_test, "Charts & exports")
    next(b for b in app_test.button if b.label == "Create PNG charts").click().run()
    next(b for b in app_test.button if b.label == "Create Excel report").click().run()
    assert len(list(config.path("charts_dir").glob("*.png"))) == 6
    assert len(list(config.path("exports_dir").glob("*.xlsx"))) == 1
