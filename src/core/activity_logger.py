"""Application and user-activity logging."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.core.config_manager import ConfigManager

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class ActivityLogger:
    """Wraps Python's logging module with one shared, configured logger.

    - Everything at `level` and above goes to a rotating log file.
    - Only `console_level` and above is echoed to the terminal that runs the
      dashboard, so it is not cluttered with INFO messages.
    - `log_action` records what the user did, which satisfies the
      "log user activity" extension and gives an audit trail for testing.
    """

    LOGGER_NAME = "basket_analytics"

    def __init__(self, log_file: str | Path, level: str = "INFO",
                 console_level: str = "WARNING", max_bytes: int = 1_048_576,
                 backup_count: int = 3) -> None:
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(self.LOGGER_NAME)
        self.logger.setLevel(logging.DEBUG)   # handlers do the filtering
        self.logger.propagate = False

        # Re-creating the logger (e.g. in tests, or after a config reload)
        # must not stack handlers, or every message would be written twice.
        for handler in list(self.logger.handlers):
            handler.close()
            self.logger.removeHandler(handler)

        formatter = logging.Formatter(LOG_FORMAT, DATE_FORMAT)

        file_handler = RotatingFileHandler(self.log_file, maxBytes=max_bytes,
                                           backupCount=backup_count, encoding="utf-8")
        file_handler.setLevel(level.upper())
        file_handler.setFormatter(formatter)

        console_handler = logging.StreamHandler()
        console_handler.setLevel(console_level.upper())
        console_handler.setFormatter(formatter)

        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)

    @classmethod
    def from_config(cls, config: ConfigManager) -> ActivityLogger:
        return cls(
            log_file=config.path("log_file"),
            level=config.get("logging", "level"),
            console_level=config.get("logging", "console_level"),
            max_bytes=config.get("logging", "max_bytes"),
            backup_count=config.get("logging", "backup_count"),
        )

    @staticmethod
    def get_logger(component: str) -> logging.Logger:
        """Child logger for a component, e.g. get_logger('DataCleaner').

        Messages appear as 'basket_analytics.DataCleaner' in the log, so you
        can see which class wrote each line.
        """
        return logging.getLogger(f"{ActivityLogger.LOGGER_NAME}.{component}")

    def log_action(self, action: str, **details: Any) -> None:
        """Record a user action, e.g. log_action('search_member', member=1808)."""
        detail_text = ", ".join(f"{key}={value!r}" for key, value in details.items())
        self.logger.info("ACTION %s%s", action, f" | {detail_text}" if detail_text else "")

    def info(self, message: str) -> None:
        self.logger.info(message)

    def warning(self, message: str) -> None:
        self.logger.warning(message)

    def error(self, message: str, exc_info: bool = False) -> None:
        self.logger.error(message, exc_info=exc_info)

    def close(self) -> None:
        """Flush and release the log file (useful in tests)."""
        for handler in list(self.logger.handlers):
            handler.close()
            self.logger.removeHandler(handler)
