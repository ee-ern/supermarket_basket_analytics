"""Custom exceptions shared across the application.

One base class lets the CLI catch every expected application error in one
place (`except BasketAppError`) and show a friendly message, while genuine
bugs (TypeError, AttributeError, ...) still surface with a full traceback.
"""


class BasketAppError(Exception):
    """Base class for all expected application errors."""


class ConfigError(BasketAppError):
    """The configuration file is missing or invalid."""


class DataValidationError(BasketAppError):
    """The input dataset does not have the expected structure or values."""


class DatabaseError(BasketAppError):
    """A database operation failed or was given invalid input."""
