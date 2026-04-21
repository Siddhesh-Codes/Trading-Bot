from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

SENSITIVE_KEYS = {
    "signature",
    "api_key",
    "apikey",
    "api_secret",
    "secret",
    "x-mbx-apikey",
}


def decimal_to_string(value: Decimal) -> str:
    """Render a Decimal without scientific notation."""

    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def sanitize_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively remove secrets and signatures from loggable payloads."""

    sanitized: dict[str, Any] = {}
    for key, value in payload.items():
        if key.lower() in SENSITIVE_KEYS:
            continue
        if isinstance(value, Mapping):
            sanitized[key] = sanitize_payload(value)
        else:
            sanitized[key] = value
    return sanitized
