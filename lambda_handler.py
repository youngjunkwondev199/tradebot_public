"""AWS Lambda entry point for the trading bot.

EventBridge cron triggers this handler every hour.
State is persisted to S3 between invocations.

Environment variables (set in Lambda console or .env):
    S3_BUCKET          — S3 bucket for state.json (default: my-trading-state)
    PAPER_MODE         — true/false (default: true)
    CAPITAL_USDT       — starting equity (default: 10000)
    UNIVERSE_SIZE      — top-N coins to scan (default: 30)
    BINANCE_API_KEY    — required for live mode
    BINANCE_SECRET     — required for live mode
    TELEGRAM_TOKEN     — optional trade alerts
    TELEGRAM_CHAT_ID   — optional trade alerts
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

# Ensure project root is on the path when running in Lambda
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# Load .env if present (local testing)
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from orchestrator.config import (
    CAPITAL_USDT, PAPER_MODE, UNIVERSE_SIZE,
    BINANCE_API_KEY, BINANCE_SECRET,
    TELEGRAM_TOKEN, TELEGRAM_CHAT_ID,
)
from orchestrator.persistence.db import init_db
from orchestrator.main import build_engine

# In Lambda Docker containers, basicConfig is often a no-op because the
# runtime pre-initialises the root logger. Force-add a stdout handler.
_root_logger = logging.getLogger()
_root_logger.setLevel(logging.INFO)
if not any(isinstance(h, logging.StreamHandler) for h in _root_logger.handlers):
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-8s %(name)s — %(message)s")
    )
    _root_logger.addHandler(_handler)

logger = logging.getLogger(__name__)


def handler(event: dict, context) -> dict:
    """Lambda handler — runs one 1h cycle then returns."""
    cycle = event.get("cycle", "1h")  # EventBridge can pass {"cycle": "4h"} for 4h cycle
    paper_mode = PAPER_MODE

    logger.info(
        "Lambda invoked: cycle=%s mode=%s capital=%.0f universe=%d",
        cycle, "PAPER" if paper_mode else "LIVE", CAPITAL_USDT, UNIVERSE_SIZE,
    )

    if not paper_mode and (not BINANCE_API_KEY or not BINANCE_SECRET):
        raise RuntimeError("Live mode requires BINANCE_API_KEY and BINANCE_SECRET")

    init_db()
    engine = build_engine(paper_mode=paper_mode, capital=CAPITAL_USDT, universe_size=UNIVERSE_SIZE)
    engine.scanner.load_universe()

    if not paper_mode:
        engine.om.sync_open_orders()

    if cycle == "4h":
        engine.run_4h_cycle()
    else:
        engine.run_1h_cycle()

    logger.info("Cycle complete")
    return {"status": "ok", "cycle": cycle}
