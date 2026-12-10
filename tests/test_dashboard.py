# Dashboard tests using Streamlit's AppTest.

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.core.config_manager import ConfigManager
from src.db.database_manager import DEFAULT_SCHEMA_DIR
from src.ui.dashboard import nav_key

DASHBOARD = str(Path(__file__).resolve().parents[1] / "src" / "ui" / "dashboard.py")
PAGES = ["Dashboard", "Recommendations", "Manage baskets"]


def make_config(tmp_path: Path, config_data: dict, write_config, sample_csv_path) -> ConfigManager:
    # absolute paths, otherwise they point at the real project folder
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
    # The dashboard running on the sample CSV, with every output in tmp_path.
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


def test_only_three_pages_and_no_sql_or_upload(dashboard) -> None:
    app_test, _ = dashboard
    nav = [b.label for b in app_test.button if b.key and b.key.startswith("nav_")]
    assert nav == PAGES
    assert not app_test.text_area                       # no SQL box anywhere


def test_overview_metrics_come_from_the_data(dashboard, sample_expected) -> None:
    app_test, _ = dashboard
    values = {m.label: m.value for m in app_test.metric}
    assert values["Baskets"] == str(sample_expected["baskets"])
    assert values["Members"] == str(sample_expected["members"])
    findings = app_test.info[0].value
    assert "whole milk" in findings and "busiest month" in findings


def test_sidebar_filters_drive_the_dashboard(dashboard) -> None:
    app_test, _ = dashboard
    app_test.number_input(key="f_member").set_value(1001).run()
    assert "member_id=1001" in app_test.caption[0].value
    assert {m.label: m.value for m in app_test.metric}["Baskets"] == "2"
    app_test.text_input(key="f_item").set_value("cheese").run()
    assert not app_test.exception
    assert any("No baskets match" in w.value for w in app_test.warning)


def test_clear_filters_puts_every_control_back(dashboard) -> None:
    app_test, _ = dashboard
    app_test.selectbox(key="f_year").set_value(2015).run()
    app_test.selectbox(key="f_month").set_value(1).run()
    app_test.number_input(key="f_member").set_value(1001).run()
    app_test.text_input(key="f_item").set_value("milk").run()
    app_test.slider(key="f_size").set_value((2, 3)).run()
    next(b for b in app_test.button if b.label == "Clear filters").click().run()
    assert app_test.selectbox(key="f_year").value == "All"
    assert app_test.selectbox(key="f_month").value == "All"
    assert app_test.number_input(key="f_member").value == 0
    assert app_test.text_input(key="f_item").value == ""
    assert app_test.slider(key="f_size").value == (1, 3)        # 3 = largest sample basket
    assert app_test.date_input(key="f_dates").value == ()
    assert "all baskets" in app_test.caption[0].value


def test_basket_search_lists_whole_baskets(dashboard) -> None:
    app_test = open_page(dashboard[0], "Manage baskets")
    app_test.number_input(key="m_member").set_value(1001).run()
    assert len(app_test.dataframe[0].value) == 2
    app_test.text_input(key="m_item").set_value("yogurt").run()
    assert len(app_test.dataframe[0].value) == 1


def open_basket(app_test: AppTest, basket_id: int) -> AppTest:
    open_page(app_test, "Manage baskets")
    app_test.session_state["basket_id"] = basket_id
    return app_test.run()


def test_edit_quantity_remove_and_add_items(dashboard) -> None:
    app_test, config = dashboard
    open_basket(app_test, 1)
    assert "Basket #1" in "".join(m.value for m in app_test.markdown)
    app_test.number_input(key="qty_1_whole milk").set_value(4).run()
    app_test.button(key="del_1_rolls/buns").click().run()
    form_item = next(s for s in app_test.selectbox if s.placeholder.startswith("Search"))
    form_item.set_value("soda")
    next(b for b in app_test.button if b.label == "Add to basket").click().run()
    assert not app_test.exception
    from src.app import BasketApp

    app = BasketApp(config)
    items = {line["item_name"]: line["quantity"] for line in app.repository.get_basket(1)["items"]}
    app.close()
    assert items == {"whole milk": 4, "soda": 1}


def test_suggestion_adds_item_in_one_click(dashboard) -> None:
    app_test, config = dashboard
    open_basket(app_test, 6)                                  # uht-milk + whole milk
    app_test.button(key="sug_6_rolls/buns").click().run()     # whole milk's usual partner
    from src.app import BasketApp

    app = BasketApp(config)
    names = {line["item_name"] for line in app.repository.get_basket(6)["items"]}
    app.close()
    assert "rolls/buns" in names


def test_new_basket_dialog(dashboard) -> None:
    app_test = open_page(dashboard[0], "Manage baskets")
    next(b for b in app_test.button if b.label == "New basket").click().run()
    next(n for n in app_test.number_input if n.label == "Member number" and n.key is None
         ).set_value(2000)
    next(b for b in app_test.button if b.label == "Create basket").click().run()
    assert app_test.session_state["basket_id"] == 7
    assert "Basket #7" in "".join(m.value for m in app_test.markdown)


def test_delete_asks_first(dashboard) -> None:
    app_test, _ = dashboard
    open_basket(app_test, 2)
    next(b for b in app_test.button if b.label == "Delete basket").click().run()
    assert any("can't be undone" in m.value for m in app_test.markdown)
    next(b for b in app_test.button if b.label == "Delete").click().run()
    assert "basket_id" not in app_test.session_state
    app_test.number_input(key="m_member").set_value(1001).run()
    assert len(app_test.dataframe[0].value) == 1


def test_recommendations_use_selected_ranking(dashboard) -> None:
    app_test = open_page(dashboard[0], "Recommendations")
    app_test.session_state["ranking"] = "count"
    app_test.run()
    assert any("**count**" in c.value for c in app_test.caption)
    assert not app_test.exception


def test_sidebar_link_keys() -> None:
    assert nav_key("Manage baskets") == "nav_manage_baskets"
    assert nav_key("Filter & analyse") == "nav_filter_analyse"


def test_user_activity_is_logged(dashboard) -> None:
    app_test, config = dashboard
    open_basket(app_test, 1)
    app_test.number_input(key="qty_1_whole milk").set_value(3).run()
    log = config.path("log_file").read_text(encoding="utf-8")
    assert "ACTION open_page | page='Manage baskets'" in log
    assert "ACTION update_quantity" in log
