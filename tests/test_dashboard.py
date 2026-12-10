"""Tests for the Streamlit dashboard, run headlessly with streamlit's AppTest."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.core.config_manager import ConfigManager
from src.db.database_manager import DEFAULT_SCHEMA_DIR
from src.ui.dashboard import nav_key

DASHBOARD = str(Path(__file__).resolve().parents[1] / "src" / "ui" / "dashboard.py")
PAGES = ["Overview", "Filter & analyse", "Search records (SQL)", "Manage baskets",
         "Items & members", "Trends", "Recommendations", "SQL queries", "Charts & exports",
         "Load data"]


def make_config(tmp_path: Path, config_data: dict, write_config, sample_csv_path) -> ConfigManager:
    # Absolute paths: the dashboard builds its own ConfigManager from the file,
    # so relative paths would point at the real project folder.
    paths = config_data["paths"]
    for key, value in paths.items():
        paths[key] = str(tmp_path / value)
    paths["schema_dir"] = str(DEFAULT_SCHEMA_DIR)
    paths["raw_data"] = str(sample_csv_path)
    return ConfigManager(write_config(config_data))


@pytest.fixture
def app_config_for_editor(tmp_path, config_data, write_config, sample_csv_path):
    return make_config(tmp_path, config_data, write_config, sample_csv_path)


@pytest.fixture
def dashboard(tmp_path: Path, config_data: dict, write_config, sample_csv_path, monkeypatch):
    """The dashboard running on the sample CSV, with every output in tmp_path."""
    config = make_config(tmp_path, config_data, write_config, sample_csv_path)
    monkeypatch.setenv("BASKET_CONFIG", str(config.config_path))
    st.cache_resource.clear()
    app_test = AppTest.from_file(DASHBOARD, default_timeout=60).run()
    yield app_test, config
    st.cache_resource.clear()


def open_page(app_test: AppTest, page: str) -> AppTest:
    app_test.button(key=nav_key(page)).click().run()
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
    findings = app_test.info[0].value
    assert "whole milk" in findings and "busiest month" in findings


def test_filter_form(dashboard) -> None:
    app_test, _ = open_page(dashboard[0], "Filter & analyse"), None
    app_test.text_input[0].set_value("milk")
    next(b for b in app_test.button if b.label == "Apply filters").click().run()
    assert "item=milk" in app_test.subheader[0].value
    assert len(app_test.dataframe[0].value) == 6          # 5 whole milk + 1 uht-milk


def test_sql_search_form(dashboard) -> None:
    app_test = open_page(dashboard[0], "Search records (SQL)")
    app_test.number_input[0].set_value(1001)
    next(b for b in app_test.button if b.label == "Search").click().run()
    assert len(app_test.dataframe[0].value) == 4


def test_create_basket_and_add_item(dashboard) -> None:
    app_test = open_page(dashboard[0], "Manage baskets")
    member = next(n for n in app_test.number_input if n.label == "Member number")
    member.set_value(2000).run()
    assert any("has no baskets yet" in i.value for i in app_test.info)
    next(b for b in app_test.button if b.label == "Create basket").click().run()
    assert any("Created basket 7 for member 2000" in s.value for s in app_test.success)
    assert "Basket #7" in "".join(m.value for m in app_test.markdown)
    app_test.selectbox(key="add_item_7").set_value("soda")
    app_test.number_input(key="qty_7").set_value(3)
    app_test.button(key="add_7").click().run()
    assert not app_test.exception


def test_delete_button_needs_confirmation(dashboard) -> None:
    app_test = open_page(dashboard[0], "Manage baskets")
    basket = app_test.session_state["basket_choice"]           # newest basket of member 1001
    assert app_test.button(key=f"delete_{basket}").disabled
    app_test.checkbox(key=f"sure_{basket}").check().run()
    app_test.button(key=f"delete_{basket}").click().run()
    assert any(f"Deleted basket {basket}" in s.value for s in app_test.success)


def test_basket_editor_saves_quantity_and_removal(app_config_for_editor) -> None:
    """The editor's save logic, called directly with an edited table."""
    import pandas as pd

    from src.app import BasketApp
    from src.ui.dashboard import Dashboard

    app = BasketApp(app_config_for_editor)
    app.load_dataset()
    original = pd.DataFrame(app.repository.get_basket(1)["items"]).assign(remove=False)
    edited = original.copy()
    edited.loc[edited["item_name"] == "whole milk", "quantity"] = 5
    edited.loc[edited["item_name"] == "rolls/buns", "remove"] = True
    changes = Dashboard(app).apply_basket_edits(1, original, edited)
    assert changes == ["Removed rolls/buns.", "whole milk: quantity 5."]
    assert app.repository.get_basket(1)["items"] == [{"item_name": "whole milk", "quantity": 5}]
    assert Dashboard(app).apply_basket_edits(1, edited.iloc[1:], edited.iloc[1:]) == []
    app.close()


def test_recommendations_use_selected_ranking(dashboard) -> None:
    app_test = open_page(dashboard[0], "Recommendations")
    app_test.session_state["ranking"] = "count"
    app_test.run()
    assert any("**count**" in c.value for c in app_test.caption)
    assert any("bought together in" in s.value for s in app_test.success)
    assert not app_test.exception


def test_custom_sql_is_read_only(dashboard) -> None:
    app_test = open_page(dashboard[0], "SQL queries")
    app_test.text_area[0].set_value("DELETE FROM items")
    next(b for b in app_test.button if b.label == "Run query").click().run()
    assert any("Query rejected" in e.value for e in app_test.error)


def test_charts_and_excel_buttons(dashboard) -> None:
    app_test, config = dashboard
    open_page(app_test, "Charts & exports")
    next(b for b in app_test.button if b.label == "Create PNG charts").click().run()
    next(b for b in app_test.button if b.label == "Create Excel report").click().run()
    assert len(list(config.path("charts_dir").glob("*.png"))) == 6
    assert len(list(config.path("exports_dir").glob("*.xlsx"))) == 1


def test_sidebar_link_keys() -> None:
    assert nav_key("Filter & analyse") == "nav_filter_analyse"
    assert nav_key("Search records (SQL)") == "nav_search_records_sql"


def test_user_activity_is_logged(dashboard) -> None:
    app_test, config = dashboard
    open_page(app_test, "Trends")
    open_page(app_test, "Search records (SQL)")
    next(b for b in app_test.button if b.label == "Search").click().run()
    log = config.path("log_file").read_text(encoding="utf-8")
    assert "ACTION open_page | page='Trends'" in log
    assert "ACTION search_records" in log
