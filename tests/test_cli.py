from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from typer.testing import CliRunner

import bot.cli as cli
from bot.models import ExchangeSymbolRules

runner = CliRunner()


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
                "orderId": 11,
                "status": "FILLED",
                "executedQty": "0.001",
                "avgPrice": "70000.0",
                "stopPrice": "69950.0",
            }

    return FakeClient


def set_required_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BINANCE_API_KEY", "test-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "top-secret")
    monkeypatch.chdir(tmp_path)


def test_place_order_help_shows_arguments() -> None:
    result = runner.invoke(cli.app, ["place-order", "--help"])

    assert result.exit_code == 0
    assert "--symbol" in result.output
    assert "--order-type" in result.output
    assert "--stop-price" in result.output
    assert "--dry-run" in result.output


def test_cli_dry_run_does_not_submit_order(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    set_required_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "BinanceFuturesClient", build_fake_client_class(calls))

    result = runner.invoke(
        cli.app,
        [
            "place-order",
            "--symbol",
            "BTCUSDT",
            "--side",
            "BUY",
            "--order-type",
            "MARKET",
            "--quantity",
            "0.001",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    assert not calls
    assert "Dry-run successful" in result.output
    assert "Sanitized request payload" in result.output


def test_cli_yes_bypasses_confirmation_prompt(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    set_required_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "BinanceFuturesClient", build_fake_client_class(calls))

    result = runner.invoke(
        cli.app,
        [
            "place-order",
            "--symbol",
            "BTCUSDT",
            "--side",
            "SELL",
            "--order-type",
            "LIMIT",
            "--quantity",
            "0.001",
            "--price",
            "70000.1",
            "--yes",
        ],
    )

    assert result.exit_code == 0
    assert len(calls) == 1
    assert "Send this order" not in result.output
    assert "Order placed successfully" in result.output


def test_cli_supports_stop_limit_order(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    set_required_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "BinanceFuturesClient", build_fake_client_class(calls))

    result = runner.invoke(
        cli.app,
        [
            "place-order",
            "--symbol",
            "BTCUSDT",
            "--side",
            "SELL",
            "--order-type",
            "STOP-LIMIT",
            "--quantity",
            "0.001",
            "--price",
            "69900.0",
            "--stop-price",
            "69950.0",
            "--yes",
        ],
    )

    assert result.exit_code == 0
    assert len(calls) == 1
    assert "Stop Price" in result.output


def test_guided_order_walks_through_prompts(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    set_required_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "BinanceFuturesClient", build_fake_client_class(calls))

    result = runner.invoke(
        cli.app,
        ["guided-order"],
        input="BTCUSDT\n1\n3\n0.001\n69900.0\n69950.0\ny\n",
    )

    assert result.exit_code == 0
    assert not calls
    assert "Guided Testnet Order Builder" in result.output
    assert "STOP-LIMIT" in result.output
    assert "Dry-run successful" in result.output


def test_cli_validation_failures_exit_nonzero(monkeypatch, tmp_path: Path) -> None:
    set_required_env(monkeypatch, tmp_path)

    result = runner.invoke(
        cli.app,
        [
            "place-order",
            "--symbol",
            "BTCUSDT",
            "--side",
            "BUY",
            "--order-type",
            "MARKET",
            "--quantity",
            "0.001",
            "--price",
            "70000",
            "--yes",
        ],
    )

    assert result.exit_code == 2
    assert "not accepted for MARKET" in result.output
