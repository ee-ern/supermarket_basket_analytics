"""App exceptions. All inherit from BasketAppError."""


class BasketAppError(Exception):
    pass


class ConfigError(BasketAppError):
    """The configuration file is missing or invalid."""


class DataValidationError(BasketAppError):
    """The input dataset does not have the expected structure or values."""


class DatabaseError(BasketAppError):
    """A database operation failed or was given invalid input."""
