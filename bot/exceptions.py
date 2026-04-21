from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class TradingBotError(Exception):
    """Base class for all application-level errors."""

    default_exit_code = 1

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    @property
    def exit_code(self) -> int:
        return self.default_exit_code


class ConfigurationError(TradingBotError):
    default_exit_code = 2


class ValidationError(TradingBotError):
    default_exit_code = 2


class UnsupportedOrderError(ValidationError):
    """Raised when an unsupported order combination is requested."""


class ConfirmationDeclined(TradingBotError):
    default_exit_code = 1


class NetworkError(TradingBotError):
    default_exit_code = 3


@dataclass(frozen=True, slots=True)
class APIErrorDetails:
    status_code: int | None
    error_code: int | None
    payload: Any | None = None


class APIRequestError(TradingBotError):
    default_exit_code = 5

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: int | None = None,
        payload: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.details = APIErrorDetails(
            status_code=status_code,
            error_code=error_code,
            payload=payload,
        )


class AuthenticationError(APIRequestError):
    default_exit_code = 4
