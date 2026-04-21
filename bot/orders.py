from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from .client import BinanceFuturesClient
from .exceptions import APIRequestError, NetworkError
from .models import (
    ExecutionResult,
    NormalizedOrderPayload,
    OrderInput,
    OrderResponseSummary,
    OrderType,
    PreparedOrder,
)
from .utils import decimal_to_string
from .validators import validate_exchange_rules, validate_order_input


class OrderService:
    def __init__(self, client: BinanceFuturesClient) -> None:
        self.client = client
        self.logger = logging.getLogger("bot.orders")

    def prepare_order(
        self,
        *,
        symbol: str,
        side: str,
        order_type: str,
        quantity: str,
        price: str | None,
        stop_price: str | None,
        dry_run: bool,
    ) -> PreparedOrder:
        order = validate_order_input(
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price,
            stop_price=stop_price,
            dry_run=dry_run,
        )
        warnings: list[str] = []
        server_time: int | None = None
        exchange_rules = None

        try:
            server_time = self.client.get_server_time()
        except (NetworkError, APIRequestError) as exc:
            if dry_run:
                warning = "Unable to confirm Binance server time during dry-run. Proceeding with local validation only."
                warnings.append(warning)
                self.logger.warning(
                    "dry_run_server_time_warning",
                    extra={"event_data": {"warning": warning, "error": str(exc)}},
                )
            else:
                raise

        try:
            exchange_rules = self.client.get_exchange_rules(order.symbol)
        except (NetworkError, APIRequestError) as exc:
            if dry_run:
                warning = (
                    "Unable to fetch exchange metadata during dry-run. "
                    "Precision checks were skipped."
                )
                warnings.append(warning)
                self.logger.warning(
                    "dry_run_exchange_info_warning",
                    extra={"event_data": {"warning": warning, "error": str(exc)}},
                )
            else:
                raise

        if exchange_rules is not None:
            validate_exchange_rules(order, exchange_rules)

        payload = build_order_payload(order)
        prepared_order = PreparedOrder(
            order=order,
            payload=payload,
            server_time=server_time,
            exchange_rules=exchange_rules,
            warnings=tuple(warnings),
        )
        self.logger.info(
            "order_prepared",
            extra={
                "event_data": {
                    "summary": prepared_order.summary(),
                    "warnings": list(prepared_order.warnings),
                }
            },
        )
        return prepared_order

    def execute_prepared_order(self, prepared_order: PreparedOrder) -> ExecutionResult:
        if prepared_order.order.dry_run:
            self.logger.info(
                "dry_run_completed",
                extra={
                    "event_data": {
                        "summary": prepared_order.summary(),
                        "payload": prepared_order.payload.to_api_params(recv_window=self.client.settings.recv_window),
                    }
                },
            )
            return ExecutionResult(
                prepared_order=prepared_order,
                response=None,
                dry_run=True,
            )

        raw_response = self.client.place_order(prepared_order.payload)
        response_summary = summarize_response(raw_response)
        self.logger.info(
            "order_submission_succeeded",
            extra={
                "event_data": {
                    "order_id": response_summary.order_id,
                    "status": response_summary.status,
                    "executed_qty": response_summary.executed_qty,
                    "avg_price": response_summary.avg_price,
                }
            },
        )
        return ExecutionResult(
            prepared_order=prepared_order,
            response=response_summary,
            dry_run=False,
        )


def build_order_payload(order: OrderInput) -> NormalizedOrderPayload:
    return NormalizedOrderPayload(
        symbol=order.symbol,
        side=order.side,
        order_type=order.order_type,
        quantity=decimal_to_string(order.quantity),
        price=decimal_to_string(order.price) if order.price is not None else None,
        stop_price=decimal_to_string(order.stop_price) if order.stop_price is not None else None,
        time_in_force="GTC" if order.order_type in {OrderType.LIMIT, OrderType.STOP_LIMIT} else None,
    )


def summarize_response(raw_response: Mapping[str, Any]) -> OrderResponseSummary:
    raw_order_id = raw_response.get("orderId")
    order_id = raw_order_id if isinstance(raw_order_id, int) else None
    status = raw_response.get("status")
    executed_qty = raw_response.get("executedQty")
    avg_price = raw_response.get("avgPrice")
    stop_price = raw_response.get("stopPrice")
    return OrderResponseSummary(
        order_id=order_id,
        status=status if isinstance(status, str) else None,
        executed_qty=executed_qty if isinstance(executed_qty, str) else None,
        avg_price=avg_price if isinstance(avg_price, str) else None,
        stop_price=stop_price if isinstance(stop_price, str) else None,
        raw_response=raw_response,
    )
