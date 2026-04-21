from __future__ import annotations

import json
import logging

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .client import BinanceFuturesClient
from .config import load_settings
from .exceptions import ConfigurationError, ConfirmationDeclined, TradingBotError, ValidationError
from .logging_config import configure_logging
from .models import ExecutionResult, OrderResponseSummary, OrderType, PreparedOrder
from .orders import OrderService
from .validators import parse_order_type, parse_positive_decimal, validate_symbol

console = Console()

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Place MARKET, LIMIT, and STOP-LIMIT orders on Binance Futures Testnet (USDT-M).",
)


@app.callback()
def main() -> None:
    """Binance Futures Testnet order placement commands."""


@app.command("place-order")
def place_order(
    symbol: str = typer.Option(..., "--symbol", help="Trading pair symbol, for example BTCUSDT."),
    side: str = typer.Option(..., "--side", help="Order side: BUY or SELL."),
    order_type: str = typer.Option(
        ...,
        "--order-type",
        help="Order type: MARKET, LIMIT, or STOP-LIMIT.",
    ),
    quantity: str = typer.Option(..., "--quantity", help="Order quantity as a positive decimal."),
    price: str | None = typer.Option(
        None,
        "--price",
        help="Limit price as a positive decimal. Required for LIMIT and STOP-LIMIT orders.",
    ),
    stop_price: str | None = typer.Option(
        None,
        "--stop-price",
        help="Stop trigger price as a positive decimal. Required for STOP-LIMIT orders.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Validate and print the request without sending an order.",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        help="Skip interactive confirmation for real orders.",
    ),
) -> None:
    _execute_order_workflow(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        price=price,
        stop_price=stop_price,
        dry_run=dry_run,
        skip_confirmation=yes,
    )


@app.command("guided-order")
def guided_order() -> None:
    console.print(
        Panel.fit(
            "[bold]Guided Testnet Order Builder[/bold]\n"
            "Walk through symbol, side, order type, and pricing with safe prompts.",
            border_style="yellow",
        )
    )
    symbol = _prompt_symbol()
    side = _prompt_menu(
        "Choose the side",
        {
            "1": "BUY",
            "2": "SELL",
        },
        default="1",
    )
    order_type = _prompt_menu(
        "Choose the order type",
        {
            "1": OrderType.MARKET.display_name,
            "2": OrderType.LIMIT.display_name,
            "3": OrderType.STOP_LIMIT.display_name,
        },
        default="1",
    )
    quantity = _prompt_decimal("Quantity", default="0.001")

    price: str | None = None
    stop_price: str | None = None
    if order_type in {OrderType.LIMIT.display_name, OrderType.STOP_LIMIT.display_name}:
        price = _prompt_decimal("Limit price")
    if order_type == OrderType.STOP_LIMIT.display_name:
        stop_price = _prompt_decimal("Stop trigger price")

    dry_run = typer.confirm("Run this as a dry-run first?", default=True)
    _execute_order_workflow(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        price=price,
        stop_price=stop_price,
        dry_run=dry_run,
        skip_confirmation=False,
    )


@app.command("serve-ui")
def serve_ui(
    host: str = typer.Option("127.0.0.1", "--host", help="Host interface for the local web UI."),
    port: int = typer.Option(8000, "--port", help="Port for the local web UI."),
) -> None:
    try:
        from .ui import create_app
    except ModuleNotFoundError as exc:
        if exc.name == "flask":
            raise ConfigurationError(
                "The web UI dependency is missing. Run `pip install -r requirements.txt` inside your active virtual environment."
            ) from exc
        raise

    try:
        load_settings(require_credentials=False)
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        console.print(
            Panel.fit(
                f"[bold]Launching local UI[/bold]\nOpen http://{host}:{port} in your browser.",
                border_style="cyan",
            )
        )
        create_app().run(host=host, port=port, debug=False)
    except TradingBotError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=exc.exit_code) from exc


def _execute_order_workflow(
    *,
    symbol: str,
    side: str,
    order_type: str,
    quantity: str,
    price: str | None,
    stop_price: str | None,
    dry_run: bool,
    skip_confirmation: bool,
) -> None:
    logger = logging.getLogger("bot.cli")
    try:
        settings = load_settings(require_credentials=not dry_run)
        log_file = configure_logging(settings.log_dir, settings.log_level)
        logger.info(
            "cli_started",
            extra={
                "event_data": {
                    "dry_run": dry_run,
                    "order_type": order_type,
                }
            },
        )

        with BinanceFuturesClient(settings) as client:
            service = OrderService(client)
            prepared_order = service.prepare_order(
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                stop_price=stop_price,
                dry_run=dry_run,
            )

            _print_order_summary(prepared_order)
            _print_warnings(prepared_order)

            if dry_run:
                result = service.execute_prepared_order(prepared_order)
                _print_dry_run_result(prepared_order, settings.recv_window, log_file)
                raise typer.Exit(code=0 if result.dry_run else 1)

            if not skip_confirmation:
                confirmed = typer.confirm(
                    "\nSend this order to Binance Futures Testnet?",
                    default=False,
                )
                if not confirmed:
                    raise ConfirmationDeclined("Order submission cancelled by user.")

            result = service.execute_prepared_order(prepared_order)
            _print_execution_result(result, str(log_file))
    except TradingBotError as exc:
        logger.error(
            "cli_failed",
            extra={"event_data": {"error": str(exc), "error_type": exc.__class__.__name__}},
            exc_info=exc,
        )
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=exc.exit_code) from exc
    except typer.Exit:
        raise
    except Exception as exc:
        logger.exception("cli_unexpected_failure")
        console.print(f"[bold red]Unexpected error:[/bold red] {exc}")
        raise typer.Exit(code=99) from exc


def _print_order_summary(prepared_order: PreparedOrder) -> None:
    table = Table(title="Order request summary", show_header=False, box=None)
    table.add_column("Field", style="bold cyan")
    table.add_column("Value", style="white")
    for key, value in prepared_order.summary().items():
        table.add_row(key.replace("_", " ").title(), value)
    console.print(table)


def _print_warnings(prepared_order: PreparedOrder) -> None:
    if not prepared_order.warnings:
        return
    warning_text = "\n".join(f"- {warning}" for warning in prepared_order.warnings)
    console.print(Panel(warning_text, title="Warnings", border_style="yellow"))


def _print_dry_run_result(prepared_order: PreparedOrder, recv_window: int, log_file: object) -> None:
    console.print(
        Panel.fit(
            "[bold yellow]Dry-run successful[/bold yellow]\nNo order was sent.",
            border_style="yellow",
        )
    )
    payload = prepared_order.payload.to_api_params(
        recv_window=recv_window,
        timestamp=prepared_order.server_time,
    )
    console.print("Sanitized request payload")
    console.print(json.dumps(payload, indent=2, sort_keys=True))
    console.print(f"\nLog file: {log_file}")


def _print_execution_result(result: ExecutionResult, log_file: str) -> None:
    console.print(
        Panel.fit(
            "[bold green]Order placed successfully[/bold green]\n"
            "Binance Futures Testnet accepted the order.",
            border_style="green",
        )
    )
    if result.response is not None:
        _print_response_summary(result.response)
    console.print(f"\nLog file: {log_file}")


def _print_response_summary(response: OrderResponseSummary) -> None:
    values = {
        "order_id": str(response.order_id) if response.order_id is not None else None,
        "status": response.status,
        "executed_qty": response.executed_qty,
        "avg_price": response.avg_price,
        "stop_price": response.stop_price,
    }
    table = Table(title="Exchange response", show_header=False, box=None)
    table.add_column("Field", style="bold green")
    table.add_column("Value", style="white")
    for key, value in values.items():
        if value is None:
            continue
        table.add_row(key.replace("_", " ").title(), value)
    console.print(table)


def _prompt_symbol() -> str:
    while True:
        value = typer.prompt("Symbol", default="BTCUSDT")
        try:
            return validate_symbol(value)
        except ValidationError as exc:
            console.print(f"[yellow]{exc}[/yellow]")


def _prompt_decimal(label: str, *, default: str | None = None) -> str:
    while True:
        value = typer.prompt(label, default=default) if default is not None else typer.prompt(label)
        try:
            parse_positive_decimal(value, field_name=label.lower().replace(" ", "_"))
            return value.strip()
        except ValidationError as exc:
            console.print(f"[yellow]{exc}[/yellow]")


def _prompt_menu(title: str, options: dict[str, str], *, default: str) -> str:
    while True:
        console.print(f"\n[bold]{title}[/bold]")
        for key, label in options.items():
            console.print(f"  {key}. {label}")
        selection = typer.prompt("Choose an option", default=default).strip()
        if selection in options:
            return options[selection]
        normalized = selection.upper().replace("_", "-")
        for label in options.values():
            if normalized == label.upper():
                return label
        console.print("[yellow]Choose one of the listed options.[/yellow]")


if __name__ == "__main__":
    app()
