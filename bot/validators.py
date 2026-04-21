from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from .exceptions import UnsupportedOrderError, ValidationError
from .models import ExchangeSymbolRules, OrderInput, OrderSide, OrderType
from .utils import decimal_to_string

SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{5,20}$")


def validate_order_input(
    *,
    symbol: str,
    side: str,
    order_type: str,
    quantity: str,
    price: str | None,
    stop_price: str | None,
    dry_run: bool,
) -> OrderInput:
    normalized_symbol = validate_symbol(symbol)
    normalized_side = parse_side(side)
    normalized_order_type = parse_order_type(order_type)
    normalized_quantity = parse_positive_decimal(quantity, field_name="quantity")

    normalized_price: Decimal | None = None
    normalized_stop_price: Decimal | None = None
    if normalized_order_type is OrderType.LIMIT:
        normalized_price = parse_positive_decimal(price, field_name="price")
        if stop_price not in (None, ""):
            raise UnsupportedOrderError("stop_price is only supported for STOP-LIMIT orders.")
    elif normalized_order_type is OrderType.STOP_LIMIT:
        normalized_price = parse_positive_decimal(price, field_name="price")
        normalized_stop_price = parse_positive_decimal(stop_price, field_name="stop_price")
    elif price not in (None, ""):
        raise UnsupportedOrderError("price is not accepted for MARKET orders.")
    elif stop_price not in (None, ""):
        raise UnsupportedOrderError("stop_price is not accepted for MARKET orders.")

    return OrderInput(
        symbol=normalized_symbol,
        side=normalized_side,
        order_type=normalized_order_type,
        quantity=normalized_quantity,
        price=normalized_price,
        stop_price=normalized_stop_price,
        dry_run=dry_run,
    )


def validate_symbol(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if not SYMBOL_PATTERN.fullmatch(normalized):
        raise ValidationError(
            "symbol must be uppercase alphanumeric and look like a Binance symbol, for example BTCUSDT."
        )
    if not normalized.endswith("USDT"):
        raise ValidationError("Only USDT-M symbols are supported, for example BTCUSDT.")
    return normalized


def parse_side(value: str) -> OrderSide:
    normalized = value.strip().upper()
    try:
        return OrderSide(normalized)
    except ValueError as exc:
        raise ValidationError("side must be either BUY or SELL.") from exc


def parse_order_type(value: str) -> OrderType:
    normalized = value.strip().upper().replace("-", "_").replace(" ", "_")
    try:
        return OrderType(normalized)
    except ValueError as exc:
        raise ValidationError("order_type must be MARKET, LIMIT, or STOP-LIMIT.") from exc


def parse_positive_decimal(value: str | None, *, field_name: str) -> Decimal:
    if value in (None, ""):
        raise ValidationError(f"{field_name} is required.")
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(f"{field_name} must be a valid numeric value.") from exc
    if not parsed.is_finite():
        raise ValidationError(f"{field_name} must be a finite numeric value.")
    if parsed <= 0:
        raise ValidationError(f"{field_name} must be greater than zero.")
    return parsed


def validate_exchange_rules(order: OrderInput, rules: ExchangeSymbolRules) -> None:
    if rules.min_quantity is not None and order.quantity < rules.min_quantity:
        raise ValidationError(
            "quantity is below the exchange minimum of "
            f"{decimal_to_string(rules.min_quantity)} for {rules.symbol}."
        )
    if rules.quantity_step_size is not None and not _is_multiple(
        order.quantity,
        rules.quantity_step_size,
    ):
        raise ValidationError(
            "quantity must align with the exchange step size of "
            f"{decimal_to_string(rules.quantity_step_size)}."
        )
    if (
        order.price is not None
        and rules.price_tick_size is not None
        and not _is_multiple(order.price, rules.price_tick_size)
    ):
        raise ValidationError(
            "price must align with the exchange tick size of "
            f"{decimal_to_string(rules.price_tick_size)}."
        )
    if (
        order.stop_price is not None
        and rules.price_tick_size is not None
        and not _is_multiple(order.stop_price, rules.price_tick_size)
    ):
        raise ValidationError(
            "stop_price must align with the exchange tick size of "
            f"{decimal_to_string(rules.price_tick_size)}."
        )


def _is_multiple(value: Decimal, increment: Decimal) -> bool:
    return value % increment == 0
