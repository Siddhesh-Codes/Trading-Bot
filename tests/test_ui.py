from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import bot.ui as ui
from bot.models import ExchangeSymbolRules


def build_fake_client_class(calls: list[object]):
    class FakeClient:
        def __init__(self, settings: object) -> None:
            self.settings = settings

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
            return None

        def get_server_time(self) -> int:
            return 1700000000000

        def get_exchange_rules(self, symbol: str) -> ExchangeSymbolRules:
            return ExchangeSymbolRules(
                symbol=symbol,
                price_tick_size=Decimal("0.1"),
                quantity_step_size=Decimal("0.001"),
                min_quantity=Decimal("0.001"),
            )

        def place_order(self, payload: object) -> dict[str, object]:
            calls.append(payload)
            return {
                "orderId": 77,
                "status": "NEW",
                "executedQty": "0",
                "avgPrice": "0.0",
                "stopPrice": "69950.0",
            }

    return FakeClient


def set_required_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BINANCE_API_KEY", "test-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "top-secret")
    monkeypatch.chdir(tmp_path)


def test_ui_get_loads_workspace(monkeypatch, tmp_path: Path) -> None:
    set_required_env(monkeypatch, tmp_path)
    app = ui.create_app()
    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Manual order control without the full-page reloads." in body
    assert "Validate dry run" in body


def test_ui_health_endpoint_returns_ok(monkeypatch, tmp_path: Path) -> None:
    set_required_env(monkeypatch, tmp_path)
    app = ui.create_app()
    client = app.test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_ui_validate_renders_payload_without_submission(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    set_required_env(monkeypatch, tmp_path)
    monkeypatch.setattr(ui, "BinanceFuturesClient", build_fake_client_class(calls))
    app = ui.create_app()
    client = app.test_client()

    response = client.post(
        "/",
        data={
            "symbol": "BTCUSDT",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": "0.001",
            "price": "",
            "stop_price": "",
            "action": "validate",
        },
    )

    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert not calls
    assert "Sanitized request payload" in body
    assert "Dry run" in body


def test_ui_api_validate_returns_json_without_submission(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    set_required_env(monkeypatch, tmp_path)
    monkeypatch.setattr(ui, "BinanceFuturesClient", build_fake_client_class(calls))
    app = ui.create_app()
    client = app.test_client()

    response = client.post(
        "/api/order",
        data={
            "symbol": "BTCUSDT",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": "0.001",
            "price": "",
            "stop_price": "",
            "action": "validate",
        },
    )

    payload = response.get_json()
    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["result"]["mode"] == "Dry run"
    assert not calls


def test_ui_submit_supports_stop_limit(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    set_required_env(monkeypatch, tmp_path)
    monkeypatch.setattr(ui, "BinanceFuturesClient", build_fake_client_class(calls))
    app = ui.create_app()
    client = app.test_client()

    response = client.post(
        "/api/order",
        data={
            "symbol": "BTCUSDT",
            "side": "SELL",
            "order_type": "STOP_LIMIT",
            "quantity": "0.001",
            "price": "69900.0",
            "stop_price": "69950.0",
            "action": "submit",
        },
    )

    payload = response.get_json()
    assert response.status_code == 200
    assert len(calls) == 1
    assert payload["result"]["mode"] == "Live testnet order"
    assert payload["result"]["response"]["stop_price"] == "69950.0"


def test_ui_validation_error_is_returned_in_json(monkeypatch, tmp_path: Path) -> None:
    set_required_env(monkeypatch, tmp_path)
    app = ui.create_app()
    client = app.test_client()

    response = client.post(
        "/api/order",
        data={
            "symbol": "BTCUSDT",
            "side": "BUY",
            "order_type": "STOP_LIMIT",
            "quantity": "0.001",
            "price": "69900.0",
            "stop_price": "",
            "action": "validate",
        },
    )

    payload = response.get_json()
    assert response.status_code == 400
    assert payload["ok"] is False
    assert "stop_price is required" in payload["error"]["message"]
