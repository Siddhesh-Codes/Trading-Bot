# Binance Futures Testnet Trading Bot

A production-minded Python trading bot for **Binance Futures Testnet (USDT-M)** with three execution surfaces:

- scripted CLI for direct command usage
- guided CLI for prompt-based order entry
- lightweight local web UI for manual validation and submission

The bot places **MARKET**, **LIMIT**, and **STOP-LIMIT** orders using direct Binance REST calls with request signing, strict validation, dry-run safety, structured logging, and exchange-rule checks.

## Why This Project Stands Out

This project goes beyond a basic assignment script. It demonstrates how to build a small but realistic trading system component with:

- modular architecture and clean separation of concerns
- secure environment-based configuration
- signed API integration against Binance Futures Testnet
- strong validation before order placement
- retry handling for transient API and network failures
- multiple user interfaces reusing the same business logic
- structured logs suitable for debugging order flow
- automated tests across validation, client behavior, CLI, and UI

## Key Features

- Supported order types:
  - `MARKET`
  - `LIMIT`
  - `STOP-LIMIT`
- Supported sides:
  - `BUY`
  - `SELL`
- Safe-by-default workflow:
  - `--dry-run` validation mode
  - confirmation before real CLI submission unless `--yes` is passed
  - testnet-only base URL enforcement
- Validation and exchange checks:
  - symbol format and USDT-M validation
  - positive numeric validation for quantity, price, and stop price
  - tick size, step size, and minimum quantity checks when exchange metadata is available
- Observability:
  - JSON-line log file with sanitized request and response data
  - non-zero exit codes on operational failure

## Architecture

- `bot/config.py`
  Loads environment settings and enforces testnet-only operation.
- `bot/client.py`
  Handles signed Binance REST requests, retries, and error mapping.
- `bot/validators.py`
  Performs CLI-independent validation and exchange precision checks.
- `bot/orders.py`
  Orchestrates validation, sanity checks, payload building, dry-run flow, and response shaping.
- `bot/cli.py`
  Exposes the scripted CLI, guided CLI, and local UI launcher.
- `bot/ui.py`
  Provides the lightweight Flask-based browser UI.
- `bot/logging_config.py`
  Configures structured logging to `logs/trading_bot.log`.

## Tech Stack

- Python 3.10+
- `httpx`
- `Typer`
- `Flask`
- `python-dotenv`
- `pytest`
- `rich`

## Supported Order Types

### MARKET

Required:

- `symbol`
- `side`
- `quantity`

### LIMIT

Required:

- `symbol`
- `side`
- `quantity`
- `price`

Behavior:

- submitted with `timeInForce=GTC`

### STOP-LIMIT

Required:

- `symbol`
- `side`
- `quantity`
- `price`
- `stopPrice`

Behavior:

- implemented using Binance Futures `STOP` order type
- submitted with `timeInForce=GTC`

## Setup

### 1. Create and activate a virtual environment

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy the example file:

```powershell
Copy-Item .env.example .env
```

Then fill in your Binance Futures Testnet credentials:

```env
BINANCE_API_KEY=your_testnet_api_key
BINANCE_API_SECRET=your_testnet_api_secret
BINANCE_TIMEOUT_SECONDS=10
BINANCE_RECV_WINDOW=5000
BOT_LOG_LEVEL=INFO
BOT_LOG_DIR=logs
```

## How To Run

### Scripted CLI

Show help:

```powershell
python -m bot.cli place-order --help
```

Dry-run MARKET order:

```powershell
python -m bot.cli place-order --symbol BTCUSDT --side BUY --order-type MARKET --quantity 0.001 --dry-run
```

Real MARKET order:

```powershell
python -m bot.cli place-order --symbol BTCUSDT --side BUY --order-type MARKET --quantity 0.001
```

Real LIMIT order:

```powershell
python -m bot.cli place-order --symbol BTCUSDT --side SELL --order-type LIMIT --quantity 0.001 --price 70000.1
```

Dry-run STOP-LIMIT order:

```powershell
python -m bot.cli place-order --symbol BTCUSDT --side SELL --order-type STOP-LIMIT --quantity 0.001 --price 69900.0 --stop-price 69950.0 --dry-run
```

Real STOP-LIMIT order:

```powershell
python -m bot.cli place-order --symbol BTCUSDT --side SELL --order-type STOP-LIMIT --quantity 0.001 --price 69900.0 --stop-price 69950.0
```

Skip confirmation:

```powershell
python -m bot.cli place-order --symbol BTCUSDT --side SELL --order-type LIMIT --quantity 0.001 --price 70000.1 --yes
```

### Guided CLI

Run the prompt-based order builder:

```powershell
python -m bot.cli guided-order
```

What it adds:

- step-by-step prompts
- menu-style side and order-type selection
- immediate validation feedback
- dry-run-first friendly workflow

### Local Web UI

Launch the browser UI:

```powershell
python -m bot.cli serve-ui
```

Open:

```text
http://127.0.0.1:8000
```

Custom host or port:

```powershell
python -m bot.cli serve-ui --host 127.0.0.1 --port 8080
```

The UI supports:

- MARKET, LIMIT, and STOP-LIMIT order entry
- dynamic fields based on order type
- in-place validate-first and submit actions without full page refresh
- inline errors, warnings, request preview, and response details

## Deployment

### Recommended option: Render

This repository now includes deployment-ready files for Render:

- `wsgi.py`
- `render.yaml`
- `.python-version`

Why Render is the right fit here:

- the app has a real Python backend
- Binance API signing stays server-side
- secrets remain in Render environment variables
- the Flask UI can run as a proper hosted web service

### Deploy on Render

1. Open the Render dashboard.
2. Click `New` -> `Blueprint`.
3. Connect this GitHub repository:

```text
https://github.com/Siddhesh-Codes/Trading-Bot
```

4. Render will detect `render.yaml`.
5. When prompted, set:
   - `BINANCE_API_KEY`
   - `BINANCE_API_SECRET`
6. Confirm the service creation.
7. Wait for the first build and deploy to complete.
8. Open the generated `onrender.com` URL.

The service is configured with:

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn wsgi:app`
- Health check path: `/health`

### Render Environment Variables

Configure these values in Render:

```text
BINANCE_API_KEY=your_testnet_api_key
BINANCE_API_SECRET=your_testnet_api_secret
BINANCE_TIMEOUT_SECONDS=10
BINANCE_RECV_WINDOW=5000
BOT_LOG_LEVEL=INFO
BOT_LOG_DIR=logs
```

### Security Note For Deployment

- API keys are not exposed to the frontend.
- The browser talks only to your Flask app.
- Your Flask app talks to Binance server-side.
- Do not move Binance signing logic into frontend JavaScript.
- GitHub Pages can host static docs, but not this working Flask backend.

## Logging

Log file:

```text
logs/trading_bot.log
```

Each log entry captures:

- timestamp
- operation performed
- sanitized request details
- API response status and details
- full error context when failures occur

Secrets, API keys, and signatures are never written to logs.

When deployed on Render, dashboard logs are the most reliable place to inspect live runtime behavior because hosted filesystems can be ephemeral between deploys.

## Testing

Run the full automated test suite:

```powershell
pytest
```

Coverage includes:

- validation rules for all supported order types
- client signing and request formatting
- retry behavior for transient failures
- auth failure handling
- dry-run behavior
- guided CLI and scripted CLI flows
- UI rendering and submission flows
- sanitized logging checks

## Assumptions And Constraints

- testnet only, not production Binance
- USDT-M symbols only
- no trading loop, strategy engine, or auto-execution scheduler
- dry-run performs validation but never places an exchange order

## Troubleshooting

- `BINANCE_API_KEY and BINANCE_API_SECRET are required`
  Add valid testnet credentials to `.env`.
- `Only Binance Futures Testnet is supported`
  Remove any non-testnet base URL override.
- `ModuleNotFoundError: No module named 'flask'`
  Run `pip install -r requirements.txt` inside the active virtual environment.
- Render deploy fails to start
  Confirm the service is using the Python runtime and the start command is `gunicorn wsgi:app`.
- `symbol ... was not found`
  Verify the symbol exists on Binance Futures Testnet and is quoted in `USDT`.
- precision-related validation errors
  Adjust quantity, price, or stop price to match Binance exchange increments.

## What This Project Demonstrates

If you are presenting this project to recruiters, hiring managers, or interviewers, the strongest points are:

- API integration:
  built a signed REST client for Binance Futures Testnet instead of relying on a heavy SDK
- backend design:
  separated config, client, validation, order orchestration, CLI, and UI into maintainable layers
- reliability:
  added retries, structured error handling, non-zero exits, and dry-run safety
- product thinking:
  delivered three user experiences on top of the same core order service
- security and operational hygiene:
  used env-based secrets, sanitized logs, and testnet-only safeguards
- testing discipline:
  added automated tests across core logic, integration shaping, CLI, and UI
