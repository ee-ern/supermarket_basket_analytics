# Tests for BasketApp (the component wiring), persistence of edits, and main.py.

from pathlib import Path

import pytest

from src.app import BasketApp
from src.core.config_manager import ConfigManager
from src.db.database_manager import DEFAULT_SCHEMA_DIR
from src.main import main, prepare_database, run_queries
from src.ui import DASHBOARD_PATH


@pytest.fixture
def app_config(tmp_path: Path, config_data: dict, write_config, sample_csv_path: Path):
    # Real schema files and the sample CSV as the dataset; every output in tmp_path.
    config_data["paths"]["schema_dir"] = str(DEFAULT_SCHEMA_DIR)
    config_data["paths"]["raw_data"] = str(sample_csv_path)
    return ConfigManager(write_config(config_data), project_root=tmp_path)


@pytest.fixture
def app(app_config):
    # A BasketApp loaded with the sample CSV.
    application = BasketApp(app_config)
    application.load_dataset()
    yield application
    application.close()


def test_app_loads_any_csv_with_configured_columns(app, sample_expected) -> None:
    assert app.repository.summary_counts()["baskets"] == sample_expected["baskets"]
    assert app.config.path("processed_data").is_file()
    cleaning = app.cleaning_tables()
    assert cleaning["Cleaning"].loc[0, "value"] == str(sample_expected["raw_rows"])
    assert "Whole Milk" in set(cleaning["Name fixes"].iloc[:, 0])


def test_selection_follows_filters(app) -> None:
    from src.services import BasketFilter

    analytics, graph = app.selection(BasketFilter(member_id=1001))
    assert analytics.overview()["baskets"] == 2 and graph.basket_count == 2
    assert app.selection(BasketFilter())[0] is app.analytics       # no filter: cached one
    assert app.report(BasketFilter(member_id=1001))[:2] == b"PK"   # xlsx is a zip file


def test_graph_rebuilds_only_after_changes(app) -> None:
    first = app.graph
    assert app.graph is first                       # cached: no change since
    basket_id = app.repository.add_basket(2000, "2015-06-01")
    app.repository.add_item(basket_id, "soda")
    assert app.graph is not first                   # data changed -> rebuilt
    assert app.graph.basket_count == 7


def test_edits_are_saved_to_disk_and_change_every_analysis(app_config) -> None:
    # Add, edit and delete through one app; a brand-new app (like a restart) sees it all.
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


def test_main_starts_the_dashboard(monkeypatch) -> None:
    calls, loads = [], []
    monkeypatch.setattr("src.main.prepare_database", loads.append)
    monkeypatch.setattr("src.main.subprocess.call",
                        lambda command, cwd: calls.append((command, cwd)) or 0)
    assert main(["--server.port", "8502", "--reload"]) == 0
    assert loads == [True]                                    # --reload goes to the loader
    command, cwd = calls[0]
    assert command[1:5] == ["-m", "streamlit", "run", str(DASHBOARD_PATH)]
    assert command[5:] == ["--server.port", "8502"]          # extra options passed on
    assert (cwd / ".streamlit" / "config.toml").is_file()     # runs where its config is
    assert DASHBOARD_PATH.is_file()


def test_main_ctrl_c_stops_cleanly(monkeypatch, capsys) -> None:
    def interrupted(command, cwd):
        raise KeyboardInterrupt
    monkeypatch.setattr("src.main.prepare_database", lambda reload: None)
    monkeypatch.setattr("src.main.subprocess.call", interrupted)
    assert main([]) == 0
    assert "Dashboard stopped" in capsys.readouterr().out


def test_prepare_database_loads_only_when_needed(app_config, capsys) -> None:
    prepare_database(app=BasketApp(app_config))                     # empty -> loads
    assert "Raw rows" in capsys.readouterr().out
    prepare_database(app=BasketApp(app_config))                     # has data -> skips
    assert capsys.readouterr().out == ""
    prepare_database(reload=True, app=BasketApp(app_config))        # forced reload
    assert "Final rows" in capsys.readouterr().out


def test_queries_flag_runs_sql_without_dashboard(monkeypatch) -> None:
    ran, started = [], []
    monkeypatch.setattr("src.main.prepare_database", lambda reload: None)
    monkeypatch.setattr("src.main.run_queries", lambda: ran.append(True))
    monkeypatch.setattr("src.main.subprocess.call", lambda *a, **k: started.append(a))
    assert main(["--queries"]) == 0
    assert ran == [True] and started == []


def test_run_queries_saves_every_result(app_config, capsys) -> None:
    app = BasketApp(app_config)
    app.load_dataset()
    out = run_queries(app=BasketApp(app_config))
    text = out.read_text(encoding="utf-8")
    assert text.count("-----") >= 6 and "whole milk" in text
    assert "Saved to" in capsys.readouterr().out
