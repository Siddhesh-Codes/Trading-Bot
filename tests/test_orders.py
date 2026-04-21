from __future__ import annotations

from decimal import Decimal

import pytest

from bot.exceptions import NetworkError
from bot.models import ExchangeSymbolRules, OrderType
from bot.orders import OrderService


class FakeClient:
    def __init__(
        self,
        *,
        raise_exchange_error: bool = False,
        server_time: int = 1700000000000,
    ) -> None:
        self.raise_exchange_error = raise_exchange_error
        self.server_time = server_time
        self.place_order_calls = 0
        self.settings = type("SettingsStub", (), {"recv_window": 5000})()

    def get_server_time(self) -> int:
        return self.server_time

    def get_exchange_rules(self, symbol: str) -> ExchangeSymbolRules:
        if self.raise_exchange_error:
            raise NetworkError("exchange info unavailable")
        return ExchangeSymbolRules(
            symbol=symbol,
            price_tick_size=Decimal("0.1"),
            quantity_step_size=Decimal("0.001"),
            min_quantity=Decimal("0.001"),
        )

    def place_order(self, payload: object) -> dict[str, object]:
        self.place_order_calls += 1
        return {
            "orderId": 42,
            "status": "FILLED",
            "executedQty": "0.001",
            "avgPrice": "70000.0",
            "stopPrice": "69950.0",
        }


def test_dry_run_skips_submission_when_exchange_info_is_unavailable() -> None:
    client = FakeClient(raise_exchange_error=True)
    service = OrderService(client)  # type: ignore[arg-type]

    prepared_order = service.prepare_order(
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        quantity="0.001",
        price=None,
        stop_price=None,
        dry_run=True,
    )
    result = service.execute_prepared_order(prepared_order)

    assert result.dry_run is True
    assert client.place_order_calls == 0
    assert prepared_order.warnings
    assert "exchange metadata" in prepared_order.warnings[0].lower()


def test_real_order_requires_exchange_rules() -> None:
    client = FakeClient(raise_exchange_error=True)
    service = OrderService(client)  # type: ignore[arg-type]

    with pytest.raises(NetworkError):
        service.prepare_order(
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity="0.001",
            price=None,
            stop_price=None,
            dry_run=False,
        )


def test_real_order_returns_response_summary() -> None:
    client = FakeClient()
    service = OrderService(client)  # type: ignore[arg-type]

    prepared_order = service.prepare_order(
        symbol="BTCUSDT",
        side="SELL",
        order_type="LIMIT",
        quantity="0.001",
        price="70000.1",
        stop_price=None,
        dry_run=False,
    )
    result = service.execute_prepared_order(prepared_order)

    assert client.place_order_calls == 1
    assert result.response is not None
    assert result.response.order_id == 42
    assert result.response.status == "FILLED"


def test_stop_limit_payload_uses_gtc_and_stop_price() -> None:
    client = FakeClient()
    service = OrderService(client)  # type: ignore[arg-type]

    prepared_order = service.prepare_order(
        symbol="BTCUSDT",
        side="SELL",
        order_type="STOP-LIMIT",
        quantity="0.001",
        price="69900.0",
        stop_price="69950.0",
        dry_run=False,
    )

    assert prepared_order.payload.order_type is OrderType.STOP_LIMIT
    assert prepared_order.payload.time_in_force == "GTC"
    assert prepared_order.payload.stop_price == "69950"
