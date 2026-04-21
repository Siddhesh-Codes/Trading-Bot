from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any

from .utils import decimal_to_string

TESTNET_BASE_URL = "https://testnet.binancefuture.com"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_LIMIT = "STOP_LIMIT"

    @property
    def api_value(self) -> str:
        if self is OrderType.STOP_LIMIT:
            return "STOP"
        return self.value

    @property
    def display_name(self) -> str:
        return self.value.replace("_", "-")


@dataclass(frozen=True, slots=True)
class OrderInput:
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    price: Decimal | None = None
    stop_price: Decimal | None = None
    dry_run: bool = False


@dataclass(frozen=True, slots=True)
class ExchangeSymbolRules:
    symbol: str
    price_tick_size: Decimal | None = None
    quantity_step_size: Decimal | None = None
    min_quantity: Decimal | None = None

    @classmethod
    def from_exchange_symbol(cls, symbol_data: Mapping[str, Any]) -> "ExchangeSymbolRules":
        filters = {
            str(item["filterType"]): item
            for item in symbol_data.get("filters", [])
            if isinstance(item, Mapping) and "filterType" in item
        }
        price_filter = filters.get("PRICE_FILTER", {})
        lot_size_filter = filters.get("LOT_SIZE") or filters.get("MARKET_LOT_SIZE") or {}
        return cls(
            symbol=str(symbol_data["symbol"]),
            price_tick_size=_decimal_or_none(price_filter.get("tickSize")),
            quantity_step_size=_decimal_or_none(lot_size_filter.get("stepSize")),
            min_quantity=_decimal_or_none(lot_size_filter.get("minQty")),
        )


@dataclass(frozen=True, slots=True)
class NormalizedOrderPayload:
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: str
    price: str | None = None
    stop_price: str | None = None
    time_in_force: str | None = None

    def to_api_params(self, *, recv_window: int, timestamp: int | None = None) -> dict[str, str]:
        params: dict[str, str] = {
            "symbol": self.symbol,
            "side": self.side.value,
            "type": self.order_type.api_value,
            "quantity": self.quantity,
            "newOrderRespType": "RESULT",
            "recvWindow": str(recv_window),
        }
        if self.time_in_force is not None:
            params["timeInForce"] = self.time_in_force
        if self.price is not None:
            params["price"] = self.price
        if self.stop_price is not None:
            params["stopPrice"] = self.stop_price
        if timestamp is not None:
            params["timestamp"] = str(timestamp)
        return params


@dataclass(frozen=True, slots=True)
class OrderResponseSummary:
    order_id: int | None
    status: str | None
    executed_qty: str | None
    avg_price: str | None
    stop_price: str | None
    raw_response: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class PreparedOrder:
    order: OrderInput
    payload: NormalizedOrderPayload
    server_time: int | None
    exchange_rules: ExchangeSymbolRules | None
    warnings: tuple[str, ...] = ()

    def summary(self) -> dict[str, str]:
        summary: dict[str, str] = {
            "symbol": self.order.symbol,
            "side": self.order.side.value,
            "order_type": self.order.order_type.display_name,
            "quantity": decimal_to_string(self.order.quantity),
        }
        if self.order.price is not None:
            summary["price"] = decimal_to_string(self.order.price)
        if self.order.stop_price is not None:
            summary["stop_price"] = decimal_to_string(self.order.stop_price)
        if self.payload.time_in_force is not None:
            summary["time_in_force"] = self.payload.time_in_force
        if self.server_time is not None:
            summary["server_time"] = str(self.server_time)
        return summary


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    prepared_order: PreparedOrder
    response: OrderResponseSummary | None
    dry_run: bool


def _decimal_or_none(value: Any) -> Decimal | None:
    if value in (None, "", "0", "0.0", "0.00000000"):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
