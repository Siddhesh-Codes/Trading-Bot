from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlencode

import httpx

from .config import Settings
from .exceptions import APIRequestError, AuthenticationError, NetworkError, ValidationError
from .models import ExchangeSymbolRules, NormalizedOrderPayload
from .utils import sanitize_payload

AUTHENTICATION_ERROR_CODES = {-1022, -1021, -2014, -2015}
TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}


def sign_params(params: Mapping[str, Any], secret: str) -> str:
    serialized = urlencode(_stringify_params(params))
    return hmac.new(secret.encode("utf-8"), serialized.encode("utf-8"), hashlib.sha256).hexdigest()


class BinanceFuturesClient:
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        max_retries: int = 3,
    ) -> None:
        self.settings = settings
        self.logger = logging.getLogger("bot.client")
        self.sleep_fn = sleep_fn or time.sleep
        self.max_retries = max_retries
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(
            base_url=settings.base_url,
            timeout=settings.timeout_seconds,
        )

    def __enter__(self) -> "BinanceFuturesClient":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def get_server_time(self) -> int:
        payload = self._request("GET", "/fapi/v1/time")
        server_time = payload.get("serverTime")
        if not isinstance(server_time, int):
            raise APIRequestError(
                "Binance server time response did not include a valid serverTime value.",
                payload=payload,
            )
        return server_time

    def get_exchange_rules(self, symbol: str) -> ExchangeSymbolRules:
        payload = self._request("GET", "/fapi/v1/exchangeInfo")
        symbols = payload.get("symbols")
        if not isinstance(symbols, list):
            raise APIRequestError(
                "Binance exchange info response did not include symbols.",
                payload=payload,
            )

        for item in symbols:
            if isinstance(item, Mapping) and item.get("symbol") == symbol:
                return ExchangeSymbolRules.from_exchange_symbol(item)

        raise ValidationError(f"symbol {symbol} was not found on Binance Futures Testnet.")

    def place_order(self, payload: NormalizedOrderPayload) -> Mapping[str, Any]:
        timestamp = self.get_server_time()
        params = payload.to_api_params(
            recv_window=self.settings.recv_window,
            timestamp=timestamp,
        )
        signed_params = dict(params)
        if not self.settings.api_secret:
            raise AuthenticationError("BINANCE_API_SECRET is required for signed order requests.")
        signed_params["signature"] = sign_params(signed_params, self.settings.api_secret)
        return self._request("POST", "/fapi/v1/order", params=signed_params, signed=True)

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        signed: bool = False,
    ) -> Mapping[str, Any]:
        request_params = _stringify_params(params or {})
        sanitized_request = sanitize_payload(request_params)
        headers: dict[str, str] = {}
        if signed:
            if not self.settings.api_key:
                raise AuthenticationError("BINANCE_API_KEY is required for signed order requests.")
            headers["X-MBX-APIKEY"] = self.settings.api_key

        for attempt in range(1, self.max_retries + 1):
            self.logger.info(
                "request_started",
                extra={
                    "event_data": {
                        "method": method.upper(),
                        "path": path,
                        "attempt": attempt,
                        "request": sanitized_request,
                    }
                },
            )
            try:
                response = self._http.request(
                    method=method.upper(),
                    url=path,
                    params=request_params if method.upper() == "GET" else None,
                    data=request_params if method.upper() != "GET" else None,
                    headers=headers or None,
                )
            except httpx.TransportError as exc:
                self.logger.warning(
                    "request_transport_error",
                    extra={
                        "event_data": {
                            "method": method.upper(),
                            "path": path,
                            "attempt": attempt,
                            "request": sanitized_request,
                            "error": str(exc),
                        }
                    },
                    exc_info=exc,
                )
                if attempt < self.max_retries:
                    self.sleep_fn(_backoff_seconds(attempt))
                    continue
                raise NetworkError(f"Network error while calling Binance endpoint {path}: {exc}") from exc

            payload = _parse_payload(response)
            if 200 <= response.status_code < 300:
                self.logger.info(
                    "request_completed",
                    extra={
                        "event_data": {
                            "method": method.upper(),
                            "path": path,
                            "status_code": response.status_code,
                            "request": sanitized_request,
                            "response": sanitize_payload(payload),
                        }
                    },
                )
                return payload

            error = _build_api_error(response.status_code, payload)
            self.logger.warning(
                "request_failed",
                extra={
                    "event_data": {
                        "method": method.upper(),
                        "path": path,
                        "status_code": response.status_code,
                        "attempt": attempt,
                        "request": sanitized_request,
                        "response": sanitize_payload(payload),
                        "error": str(error),
                    }
                },
            )
            if response.status_code in TRANSIENT_STATUS_CODES and attempt < self.max_retries:
                self.sleep_fn(_backoff_seconds(attempt))
                continue
            raise error

        raise NetworkError(f"Unable to complete request to Binance endpoint {path}.")


def _build_api_error(status_code: int, payload: Mapping[str, Any]) -> APIRequestError:
    error_code = payload.get("code")
    normalized_error_code = error_code if isinstance(error_code, int) else None
    message = payload.get("msg")
    if not isinstance(message, str) or not message:
        message = f"Binance API request failed with status {status_code}."

    if status_code in {401, 403} or normalized_error_code in AUTHENTICATION_ERROR_CODES:
        return AuthenticationError(
            message,
            status_code=status_code,
            error_code=normalized_error_code,
            payload=payload,
        )

    return APIRequestError(
        message,
        status_code=status_code,
        error_code=normalized_error_code,
        payload=payload,
    )


def _parse_payload(response: httpx.Response) -> Mapping[str, Any]:
    try:
        decoded = response.json()
    except ValueError:
        return {"text": response.text}
    if isinstance(decoded, Mapping):
        return dict(decoded)
    return {"data": decoded}


def _stringify_params(params: Mapping[str, Any]) -> dict[str, str]:
    return {str(key): str(value) for key, value in params.items() if value is not None}


def _backoff_seconds(attempt: int) -> float:
    return min(0.5 * (2 ** (attempt - 1)), 4.0)
