from __future__ import annotations

import hashlib
import hmac
import logging
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from bot.client import BinanceFuturesClient, sign_params
from bot.config import Settings
from bot.exceptions import AuthenticationError
from bot.logging_config import configure_logging
from bot.models import NormalizedOrderPayload, OrderSide, OrderType, TESTNET_BASE_URL


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        base_url=TESTNET_BASE_URL,
        api_key="test-key",
        api_secret="top-secret",
        timeout_seconds=5.0,
        recv_window=5000,
        log_level="INFO",
        log_dir=tmp_path / "logs",
    )


def test_sign_params_matches_hmac_signature() -> None:
    params = {
        "symbol": "BTCUSDT",
        "timestamp": "1700000000000",
        "recvWindow": "5000",
    }

    expected = hmac.new(
        b"top-secret",
        b"symbol=BTCUSDT&timestamp=1700000000000&recvWindow=5000",
        hashlib.sha256,
    ).hexdigest()

    assert sign_params(params, "top-secret") == expected


def test_place_order_sends_signed_form_data(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["api_key"] = request.headers.get("X-MBX-APIKEY")
        captured["body"] = request.content.decode()
        return httpx.Response(
            200,
            json={
                "orderId": 7,
                "status": "FILLED",
                "executedQty": "0.001",
                "avgPrice": "70000.0",
            },
        )

    settings = make_settings(tmp_path)
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport, base_url=settings.base_url)
    client = BinanceFuturesClient(settings, http_client=http_client, sleep_fn=lambda _: None)
    client.get_server_time = lambda: 1700000000000  # type: ignore[method-assign]

    response = client.place_order(
        NormalizedOrderPayload(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity="0.001",
            price="70000.1",
            time_in_force="GTC",
        )
    )

    body = parse_qs(str(captured["body"]))
    assert captured["method"] == "POST"
    assert captured["path"] == "/fapi/v1/order"
    assert captured["api_key"] == "test-key"
    assert body["symbol"] == ["BTCUSDT"]
    assert body["side"] == ["BUY"]
    assert body["type"] == ["LIMIT"]
    assert body["price"] == ["70000.1"]
    assert body["timeInForce"] == ["GTC"]
    assert body["newOrderRespType"] == ["RESULT"]
    assert body["timestamp"] == ["1700000000000"]
    assert "signature" in body
    assert response["orderId"] == 7


def test_stop_limit_order_uses_stop_api_type_and_stop_price(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = request.content.decode()
        return httpx.Response(
            200,
            json={
                "orderId": 8,
                "status": "NEW",
                "executedQty": "0",
                "avgPrice": "0.0",
                "stopPrice": "69950.0",
            },
        )

    settings = make_settings(tmp_path)
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport, base_url=settings.base_url)
    client = BinanceFuturesClient(settings, http_client=http_client, sleep_fn=lambda _: None)
    client.get_server_time = lambda: 1700000000000  # type: ignore[method-assign]

    client.place_order(
        NormalizedOrderPayload(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.STOP_LIMIT,
            quantity="0.001",
            price="69900.0",
            stop_price="69950.0",
            time_in_force="GTC",
        )
    )

    body = parse_qs(str(captured["body"]))
    assert body["type"] == ["STOP"]
    assert body["price"] == ["69900.0"]
    assert body["stopPrice"] == ["69950.0"]


def test_transient_failures_are_retried(tmp_path: Path) -> None:
    attempts = {"count": 0}
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, json={"code": -1003, "msg": "Too many requests"})
        return httpx.Response(200, json={"serverTime": 1700000000000})

    settings = make_settings(tmp_path)
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport, base_url=settings.base_url)
    client = BinanceFuturesClient(settings, http_client=http_client, sleep_fn=sleeps.append)

    assert client.get_server_time() == 1700000000000
    assert attempts["count"] == 2
    assert sleeps == [0.5]


def test_authentication_failures_do_not_retry(tmp_path: Path) -> None:
    attempts = {"count": 0}
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(401, json={"code": -2015, "msg": "Invalid API-key, IP, or permissions."})

    settings = make_settings(tmp_path)
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport, base_url=settings.base_url)
    client = BinanceFuturesClient(settings, http_client=http_client, sleep_fn=sleeps.append)
    client.get_server_time = lambda: 1700000000000  # type: ignore[method-assign]

    with pytest.raises(AuthenticationError):
        client.place_order(
            NormalizedOrderPayload(
                symbol="BTCUSDT",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity="0.001",
            )
        )

    assert attempts["count"] == 1
    assert sleeps == []


def test_logs_are_sanitized(tmp_path: Path) -> None:
    log_file = configure_logging(tmp_path / "logs", "INFO")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "orderId": 9,
                "status": "FILLED",
                "executedQty": "0.001",
                "avgPrice": "70000.0",
            },
        )

    settings = make_settings(tmp_path)
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport, base_url=settings.base_url)
    client = BinanceFuturesClient(settings, http_client=http_client, sleep_fn=lambda _: None)
    client.get_server_time = lambda: 1700000000000  # type: ignore[method-assign]

    client.place_order(
        NormalizedOrderPayload(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity="0.001",
        )
    )

    for handler_instance in logging.getLogger("bot").handlers:
        handler_instance.flush()

    contents = log_file.read_text(encoding="utf-8")
    assert "top-secret" not in contents
    assert "test-key" not in contents
    assert "signature" not in contents
    assert "request_completed" in contents
