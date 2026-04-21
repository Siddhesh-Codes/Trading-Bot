from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request

from .client import BinanceFuturesClient
from .config import load_settings
from .exceptions import TradingBotError
from .logging_config import configure_logging
from .models import OrderType, PreparedOrder
from .orders import OrderService

DEFAULT_FORM_DATA = {
    "symbol": "BTCUSDT",
    "side": "BUY",
    "order_type": OrderType.MARKET.value,
    "quantity": "0.001",
    "price": "",
    "stop_price": "",
}

VALID_ACTIONS = {"validate", "submit"}

ORDER_TYPE_OPTIONS = [
    {
        "value": OrderType.MARKET.value,
        "label": OrderType.MARKET.display_name,
        "description": "Submit immediately using current market liquidity.",
    },
    {
        "value": OrderType.LIMIT.value,
        "label": OrderType.LIMIT.display_name,
        "description": "Rest a GTC order at a defined price.",
    },
    {
        "value": OrderType.STOP_LIMIT.value,
        "label": OrderType.STOP_LIMIT.display_name,
        "description": "Trigger a GTC limit order once the stop price is reached.",
    },
]


def create_app() -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    logger = logging.getLogger("bot.ui")

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"}), 200

    @app.route("/", methods=["GET", "POST"])
    def index() -> str:
        form_data = {**DEFAULT_FORM_DATA, **_read_form_data(request)}
        context = _build_page_context(form_data=form_data, result=None, error=None)

        if request.method == "POST":
            payload, _status_code = _process_ui_action(
                form_data=form_data,
                action=request.form.get("action", "validate"),
                logger=logger,
            )
            context = _build_page_context(
                form_data=payload["form_data"],
                result=payload["result"],
                error=payload["error"],
            )

        return render_template("index.html", **context)

    @app.post("/api/order")
    def api_order():
        form_data = {**DEFAULT_FORM_DATA, **_read_form_data(request)}
        payload, status_code = _process_ui_action(
            form_data=form_data,
            action=request.form.get("action", "validate"),
            logger=logger,
        )
        return jsonify(payload), status_code

    return app


def _build_page_context(
    *,
    form_data: dict[str, str],
    result: dict[str, Any] | None,
    error: dict[str, str] | None,
) -> dict[str, Any]:
    return {
        "form_data": form_data,
        "order_type_options": ORDER_TYPE_OPTIONS,
        "result": result,
        "error": error,
    }


def _process_ui_action(
    *,
    form_data: dict[str, str],
    action: str,
    logger: logging.Logger,
) -> tuple[dict[str, Any], int]:
    normalized_action = action if action in VALID_ACTIONS else "validate"
    dry_run = normalized_action != "submit"
    log_file: Path | None = None

    try:
        settings = load_settings(require_credentials=not dry_run)
        log_file = configure_logging(settings.log_dir, settings.log_level)

        with BinanceFuturesClient(settings) as client:
            service = OrderService(client)
            prepared_order = service.prepare_order(
                symbol=form_data["symbol"],
                side=form_data["side"],
                order_type=form_data["order_type"],
                quantity=form_data["quantity"],
                price=form_data["price"] or None,
                stop_price=form_data["stop_price"] or None,
                dry_run=dry_run,
            )
            execution = service.execute_prepared_order(prepared_order)

        return (
            {
                "ok": True,
                "action": normalized_action,
                "dry_run": dry_run,
                "form_data": form_data,
                "result": _build_result_payload(
                    prepared_order,
                    execution.response,
                    settings.recv_window,
                    Path(log_file),
                    dry_run,
                ),
                "error": None,
            },
            200,
        )
    except TradingBotError as exc:
        logger.warning(
            "ui_action_failed",
            extra={
                "event_data": {
                    "action": normalized_action,
                    "dry_run": dry_run,
                    "error": str(exc),
                    "error_type": exc.__class__.__name__,
                }
            },
        )
        return (
            {
                "ok": False,
                "action": normalized_action,
                "dry_run": dry_run,
                "form_data": form_data,
                "result": None,
                "error": {
                    "message": str(exc),
                    "kind": exc.__class__.__name__,
                    "log_file": str(log_file) if log_file is not None else None,
                },
            },
            exc.exit_code if 400 <= exc.exit_code < 600 else 400,
        )
    except Exception as exc:
        logger.exception("ui_unexpected_failure")
        return (
            {
                "ok": False,
                "action": normalized_action,
                "dry_run": dry_run,
                "form_data": form_data,
                "result": None,
                "error": {
                    "message": "Unexpected server error. Check the log file and try again.",
                    "kind": exc.__class__.__name__,
                    "log_file": str(log_file) if log_file is not None else None,
                },
            },
            500,
        )


def _read_form_data(request_obj: Any) -> dict[str, str]:
    if request_obj.method != "POST":
        return {}
    return {
        "symbol": request_obj.form.get("symbol", DEFAULT_FORM_DATA["symbol"]).strip(),
        "side": request_obj.form.get("side", DEFAULT_FORM_DATA["side"]).strip().upper(),
        "order_type": request_obj.form.get("order_type", DEFAULT_FORM_DATA["order_type"]).strip().upper(),
        "quantity": request_obj.form.get("quantity", DEFAULT_FORM_DATA["quantity"]).strip(),
        "price": request_obj.form.get("price", "").strip(),
        "stop_price": request_obj.form.get("stop_price", "").strip(),
    }


def _build_result_payload(
    prepared_order: PreparedOrder,
    response: Any,
    recv_window: int,
    log_file: Path,
    dry_run: bool,
) -> dict[str, Any]:
    payload = {
        "mode": "Dry run" if dry_run else "Live testnet order",
        "summary": prepared_order.summary(),
        "warnings": list(prepared_order.warnings),
        "log_file": str(log_file),
    }
    if dry_run:
        payload["request_payload"] = json.dumps(
            prepared_order.payload.to_api_params(
                recv_window=recv_window,
                timestamp=prepared_order.server_time,
            ),
            indent=2,
            sort_keys=True,
        )
    elif response is not None:
        payload["response"] = {
            "order_id": str(response.order_id) if response.order_id is not None else None,
            "status": response.status,
            "executed_qty": response.executed_qty,
            "avg_price": response.avg_price,
            "stop_price": response.stop_price,
        }
    return payload
