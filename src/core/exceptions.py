# App exceptions. All inherit from BasketAppError.


class BasketAppError(Exception):
    pass


class ConfigError(BasketAppError):
    # The configuration file is missing or invalid.
    pass


class DataValidationError(BasketAppError):
    # The input dataset does not have the expected structure or values.
    pass


class DatabaseError(BasketAppError):
    # A database operation failed or was given invalid input.
    pass
