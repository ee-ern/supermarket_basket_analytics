"""Exceptions used across the app. Catching BasketAppError catches all of them."""


class BasketAppError(Exception):
    """Base class for all expected application errors."""


class ConfigError(BasketAppError):
    """The configuration file is missing or invalid."""


class DataValidationError(BasketAppError):
    """The input dataset does not have the expected structure or values."""


class DatabaseError(BasketAppError):
    """A database operation failed or was given invalid input."""
