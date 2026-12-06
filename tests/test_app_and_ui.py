"""Tests for BasketApp (pipeline wiring), main.py and the menu, driven by scripted input."""

from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from src.app import BasketApp
from src.core.config_manager import ConfigManager
from src.db.database_manager import DEFAULT_SCHEMA_DIR
from src.main import main
from src.ui.console_io import ConsoleIO
from src.ui.user_interface import UserInterface


@pytest.fixture
def app_config(tmp_path: Path, config_data: dict, write_config, sample_csv_path: Path):
    """Real schema files and the sample CSV as the dataset; every output in tmp_path."""
    config_data["paths"]["schema_dir"] = str(DEFAULT_SCHEMA_DIR)
    config_data["paths"]["raw_data"] = str(sample_csv_path)
    return ConfigManager(write_config(config_data), project_root=tmp_path)


@pytest.fixture
def app(app_config):
    """A BasketApp loaded with the sample CSV."""
    application = BasketApp(app_config)
    application.load_dataset()
    yield application
    application.close()


def run_ui(app: BasketApp, answers: list[str], monkeypatch=None) -> str:
    """Run the menu with scripted answers; return everything it printed."""
    if monkeypatch is not None:
        monkeypatch.setattr("webbrowser.open", lambda *args, **kwargs: None)
    script = iter(answers)
    output = StringIO()
    console = Console(file=output, width=120, force_terminal=False)
    UserInterface(app, ConsoleIO(console, lambda prompt: next(script))).run()
    return output.getvalue()


# ==================================================================== app
def test_app_loads_any_csv_with_configured_columns(app, sample_expected) -> None:
    assert app.repository.summary_counts()["baskets"] == sample_expected["baskets"]
    assert app.last_cleaning.raw_rows == sample_expected["raw_rows"]
    assert app.config.path("processed_data").is_file()


def test_graph_rebuilds_only_after_changes(app) -> None:
    first = app.graph
    assert app.graph is first                       # cached: no change since
    basket_id = app.repository.add_basket(2000, "2015-06-01")
    app.repository.add_item(basket_id, "soda")
    assert app.graph is not first                   # data changed -> rebuilt
    assert app.graph.baskets_with("soda") == 2


def test_main_batch_mode(app_config, monkeypatch) -> None:
    monkeypatch.setattr("src.main.BasketApp", lambda: BasketApp(app_config))
    assert main(["--no-ui"]) == 0
    assert len(list(app_config.path("charts_dir").glob("*.png"))) == 6
    assert len(list(app_config.path("exports_dir").glob("*.xlsx"))) == 1


def test_main_reports_bad_data_file(app_config, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("src.main.BasketApp", lambda: BasketApp(app_config))
    assert main(["--data", str(tmp_path / "missing.csv"), "--no-ui"]) == 1


# ===================================================================== UI
def test_menu_overview_and_exit(app) -> None:
    out = run_ui(app, ["2", "0"])
    assert "Dataset overview" in out and "Co-occurrence graph" in out and "Goodbye" in out


def test_invalid_menu_choice_is_reported(app) -> None:
    out = run_ui(app, ["99", "abc", "0"])
    assert out.count("is not an option") == 2


def test_sql_search_with_paging(app) -> None:
    out = run_ui(app, ["3", "", "milk", "", "", "2", "", "q", "0"])
    assert "Basket lines 1-2 of 6" in out and "Basket lines 3-4 of 6" in out
    assert "Basket lines 5-6" not in out                    # stopped with q


def test_sql_search_no_match(app) -> None:
    out = run_ui(app, ["3", "1005", "soda", "", "", "0"])
    assert "No matching records" in out


def test_filter_and_export(app) -> None:
    out = run_ui(app, ["4", "", "milk", "", "", "", "", "", "", "y", "0"])
    assert "item_id=" not in out and "item=milk" in out
    exported = list(app.config.path("exports_dir").glob("filtered_basket_lines_*.csv"))
    assert len(exported) == 1


def test_bad_inputs_are_re_asked_not_crashing(app) -> None:
    out = run_ui(app, ["4", "abc", "", "", "2015-13-45", "", "", "", "", "", "", "n", "0"])
    assert "is not a whole number" in out and "is not a valid date" in out


def test_crud_through_the_menu(app) -> None:
    out = run_ui(app, ["5", "3", "2000", "2015-06-01",       # add basket -> id 7
                       "4", "7", "Brown Bread", "2",           # add item
                       "5", "7", "brown bread", "5",           # change quantity
                       "8", "7", "y",                          # delete
                       "1", "7",                               # view deleted -> error
                       "b", "0"])
    assert "Created basket 7" in out and "quantity of 'Brown Bread' is now 2" in out
    assert "Quantity updated" in out and "Deleted basket 7" in out
    assert "Basket 7 does not exist" in out
    assert app.repository.get_basket(7) is None


def test_insights_trends_and_recommendations(app) -> None:
    out = run_ui(app, ["6", "1", "3", "6", "whole milk", "b",
                       "7", "1", "4", "b",
                       "8", "1", "lift", "3", "1", "rolls/buns", "3", "3",
                       "4", "soda", "2", "1", "b", "0"])
    for text in ("Top 3 items", "Bought with 'whole milk'", "Monthly activity",
                 "Basket size statistics", "Bought with 'rolls/buns' (by lift)",
                 "Most connected items", "Items within 2 steps of 'soda'"):
        assert text in out


def test_sql_menu_blocks_writes(app) -> None:
    out = run_ui(app, ["9", "1", "c", "DELETE FROM items", "b", "0"])
    assert "Result" in out and "Query rejected" in out and "SELECT" in out
    assert app.repository.summary_counts()["items"] == 7


def test_charts_and_excel_from_menu(app, monkeypatch) -> None:
    run_ui(app, ["10", "y", "11", "1", "b", "0"], monkeypatch)
    assert len(list(app.config.path("charts_dir").glob("*.png"))) == 6
    assert len(list(app.config.path("exports_dir").glob("*.xlsx"))) == 1


def test_ranking_rules_are_explained_by_each_strategy(app) -> None:
    out = run_ui(app, ["8", "5", "b", "0"])
    assert "lift:" in out and "confidence:" in out and "count:" in out


def test_unknown_item_suggests_match(app) -> None:
    out = run_ui(app, ["8", "1", "lift", "3", "1", "yoghurt", "b", "0"])
    assert "Did you mean: yogurt" in out


def test_back_key_returns_to_menu(app) -> None:
    out = run_ui(app, ["4", "b", "0"])
    assert "Back to the main menu" in out


def test_empty_database_offers_to_load(app_config) -> None:
    application = BasketApp(app_config)
    out = run_ui(application, ["n", "2", "0"])
    assert "The database is empty" in out and "No data loaded yet" in out
    application.close()


def test_main_web_starts_streamlit(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr("src.main.subprocess.call", lambda command: calls.append(command) or 0)
    assert main(["--web"]) == 0
    assert calls[0][1:4] == ["-m", "streamlit", "run"]
    assert calls[0][4].endswith("dashboard.py")


def test_edits_are_saved_to_disk_and_change_every_analysis(app_config) -> None:
    """Add, edit and delete through one app; a brand-new app (like a restart) sees it all."""
    first = BasketApp(app_config)
    first.load_dataset()
    before = first.analytics.overview()
    soda_before = first.analytics.item_frequencies().set_index("item_name").loc["soda"]

    basket_id = first.repository.add_basket(2000, "2015-06-01")      # create
    first.repository.add_item(basket_id, "soda", 3)
    first.repository.add_item(basket_id, "whole milk", 1)
    first.repository.update_quantity(basket_id, "soda", 4)            # update
    first.repository.delete_basket(1)                                 # delete another
    # The same app's analytics follow immediately (no manual refresh).
    assert first.analytics.overview()["baskets"] == before["baskets"]  # +1 new, -1 deleted
    first.close()

    second = BasketApp(app_config)                                    # "restart"
    assert second.repository.summary_counts()["baskets"] != 0        # not reloaded from CSV
    assert second.repository.get_basket(basket_id)["items"] == [
        {"item_name": "soda", "quantity": 4}, {"item_name": "whole milk", "quantity": 1}]
    assert second.repository.get_basket(1) is None
    soda_after = second.analytics.item_frequencies().set_index("item_name").loc["soda"]
    assert soda_after["baskets"] == soda_before["baskets"] + 1
    assert soda_after["total_quantity"] == soda_before["total_quantity"] + 4
    assert second.graph.weight("soda", "whole milk") >= 1             # graph sees the new pair
    assert 2000 in second.analytics.purchases_per_member()["member_id"].tolist()
    second.close()
