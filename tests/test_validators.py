from __future__ import annotations

from decimal import Decimal

import pytest

from bot.exceptions import ValidationError
from bot.models import ExchangeSymbolRules
from bot.validators import validate_exchange_rules, validate_order_input


def test_invalid_symbol_is_rejected() -> None:
    with pytest.raises(ValidationError, match="uppercase alphanumeric"):
        validate_order_input(
            symbol="BTC/USDT",
            side="BUY",
            order_type="MARKET",
            quantity="0.001",
            price=None,
            stop_price=None,
            dry_run=False,
        )


def test_market_order_rejects_price() -> None:
    with pytest.raises(ValidationError, match="not accepted for MARKET"):
        validate_order_input(
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity="0.001",
            price="70000",
            stop_price=None,
            dry_run=False,
        )


def test_market_order_rejects_stop_price() -> None:
    with pytest.raises(ValidationError, match="not accepted for MARKET"):
        validate_order_input(
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity="0.001",
            price=None,
            stop_price="69990",
            dry_run=False,
        )


def test_limit_order_requires_price() -> None:
    with pytest.raises(ValidationError, match="price is required"):
        validate_order_input(
            symbol="BTCUSDT",
            side="BUY",
            order_type="LIMIT",
            quantity="0.001",
            price=None,
            stop_price=None,
            dry_run=False,
        )


def test_stop_limit_requires_stop_price() -> None:
    with pytest.raises(ValidationError, match="stop_price is required"):
        validate_order_input(
            symbol="BTCUSDT",
            side="BUY",
            order_type="STOP-LIMIT",
            quantity="0.001",
            price="70000.1",
            stop_price=None,
            dry_run=False,
        )


def test_positive_numeric_inputs_are_normalized() -> None:
    order = validate_order_input(
        symbol="BTCUSDT",
        side="BUY",
        order_type="STOP-LIMIT",
        quantity="0.0020",
        price="70000.10",
        stop_price="69990.10",
        dry_run=True,
    )

    assert order.quantity == Decimal("0.0020")
    assert order.price == Decimal("70000.10")
    assert order.stop_price == Decimal("69990.10")


def test_exchange_rules_enforce_step_size() -> None:
    order = validate_order_input(
        symbol="BTCUSDT",
        side="BUY",
        order_type="LIMIT",
        quantity="0.0015",
        price="70000.1",
        stop_price=None,
        dry_run=False,
    )
    rules = ExchangeSymbolRules(
        symbol="BTCUSDT",
        price_tick_size=Decimal("0.1"),
        quantity_step_size=Decimal("0.001"),
        min_quantity=Decimal("0.001"),
    )

    with pytest.raises(ValidationError, match="step size"):
        validate_exchange_rules(order, rules)


def test_exchange_rules_enforce_tick_size_and_min_quantity() -> None:
    small_order = validate_order_input(
        symbol="BTCUSDT",
        side="BUY",
        order_type="LIMIT",
        quantity="0.0005",
        price="70000.05",
        stop_price=None,
        dry_run=False,
    )
    rules = ExchangeSymbolRules(
        symbol="BTCUSDT",
        price_tick_size=Decimal("0.1"),
        quantity_step_size=Decimal("0.001"),
        min_quantity=Decimal("0.001"),
    )

    with pytest.raises(ValidationError, match="exchange minimum"):
        validate_exchange_rules(small_order, rules)

    valid_order = validate_order_input(
        symbol="BTCUSDT",
        side="BUY",
        order_type="LIMIT",
        quantity="0.002",
        price="70000.1",
        stop_price=None,
        dry_run=False,
    )
    validate_exchange_rules(valid_order, rules)


def test_exchange_rules_enforce_stop_price_tick_size() -> None:
    order = validate_order_input(
        symbol="BTCUSDT",
        side="SELL",
        order_type="STOP-LIMIT",
        quantity="0.002",
        price="70000.1",
        stop_price="70000.15",
        dry_run=False,
    )
    rules = ExchangeSymbolRules(
        symbol="BTCUSDT",
        price_tick_size=Decimal("0.1"),
        quantity_step_size=Decimal("0.001"),
        min_quantity=Decimal("0.001"),
    )

    with pytest.raises(ValidationError, match="stop_price must align"):
        validate_exchange_rules(order, rules)
