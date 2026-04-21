from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from .exceptions import ConfigurationError
from .models import TESTNET_BASE_URL


@dataclass(frozen=True, slots=True)
class Settings:
    base_url: str
    api_key: str | None
    api_secret: str | None
    timeout_seconds: float
    recv_window: int
    log_level: str
    log_dir: Path


def load_settings(*, require_credentials: bool) -> Settings:
    load_dotenv()

    base_url = os.getenv("BINANCE_BASE_URL", TESTNET_BASE_URL).strip()
    if base_url != TESTNET_BASE_URL:
        raise ConfigurationError(
            "Only Binance Futures Testnet is supported. "
            f"Use {TESTNET_BASE_URL} as the base URL."
        )

    timeout_seconds = _parse_positive_float(
        os.getenv("BINANCE_TIMEOUT_SECONDS", "10"),
        "BINANCE_TIMEOUT_SECONDS",
    )
    recv_window = _parse_positive_int(
        os.getenv("BINANCE_RECV_WINDOW", "5000"),
        "BINANCE_RECV_WINDOW",
    )
    log_level = os.getenv("BOT_LOG_LEVEL", "INFO").strip().upper()
    if log_level not in logging.getLevelNamesMapping():
        raise ConfigurationError(
            f"BOT_LOG_LEVEL must be a valid logging level. Received: {log_level}"
        )

    log_dir = Path(os.getenv("BOT_LOG_DIR", "logs")).expanduser()
    api_key = _read_secret("BINANCE_API_KEY")
    api_secret = _read_secret("BINANCE_API_SECRET")

    if require_credentials and (not api_key or not api_secret):
        raise ConfigurationError(
            "BINANCE_API_KEY and BINANCE_API_SECRET are required for real order placement."
        )

    return Settings(
        base_url=base_url,
        api_key=api_key,
        api_secret=api_secret,
        timeout_seconds=timeout_seconds,
        recv_window=recv_window,
        log_level=log_level,
        log_dir=log_dir,
    )


def _read_secret(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _parse_positive_float(raw_value: str, variable_name: str) -> float:
    try:
        parsed = float(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{variable_name} must be a positive number.") from exc
    if parsed <= 0:
        raise ConfigurationError(f"{variable_name} must be greater than zero.")
    return parsed


def _parse_positive_int(raw_value: str, variable_name: str) -> int:
    try:
        parsed = int(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{variable_name} must be a positive integer.") from exc
    if parsed <= 0:
        raise ConfigurationError(f"{variable_name} must be greater than zero.")
    return parsed
