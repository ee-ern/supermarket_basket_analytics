"""Tests for ActivityLogger."""

from pathlib import Path

from src.core.activity_logger import ActivityLogger


def test_log_action_writes_to_file(tmp_path: Path) -> None:
    log_file = tmp_path / "logs" / "activity.log"
    logger = ActivityLogger(log_file)
    logger.log_action("search_member", member=1808)
    logger.close()

    text = log_file.read_text(encoding="utf-8")
    assert "ACTION search_member" in text
    assert "member=1808" in text


def test_level_filters_messages(tmp_path: Path) -> None:
    log_file = tmp_path / "activity.log"
    logger = ActivityLogger(log_file, level="WARNING")
    logger.info("hidden info")
    logger.warning("visible warning")
    logger.close()

    text = log_file.read_text(encoding="utf-8")
    assert "hidden info" not in text
    assert "visible warning" in text


def test_recreating_logger_does_not_duplicate_lines(tmp_path: Path) -> None:
    log_file = tmp_path / "activity.log"
    ActivityLogger(log_file)
    logger = ActivityLogger(log_file)   # second instance replaces handlers
    logger.info("only once")
    logger.close()

    assert log_file.read_text(encoding="utf-8").count("only once") == 1


def test_component_logger_writes_to_same_file(tmp_path: Path) -> None:
    log_file = tmp_path / "activity.log"
    logger = ActivityLogger(log_file)
    ActivityLogger.get_logger("DataCleaner").info("cleaning started")
    logger.close()

    assert "basket_analytics.DataCleaner | cleaning started" in log_file.read_text(encoding="utf-8")
