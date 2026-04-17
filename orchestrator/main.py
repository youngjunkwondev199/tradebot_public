"""
Live trading engine entry point.

Usage:
    python orchestrator/main.py --mode paper --capital 10000
    python orchestrator/main.py --mode live  --capital 10000
    python orchestrator/main.py --mode paper --capital 10000 --run-once 1h
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Load .env before importing config
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from orchestrator.config import (
    CAPITAL_USDT, PAPER_MODE, TELEGRAM_TOKEN, TELEGRAM_CHAT_ID,
    BINANCE_API_KEY, BINANCE_SECRET, LOG_DIR, UNIVERSE_SIZE,
)
from orchestrator.persistence.db import init_db
from orchestrator.portfolio_state import PortfolioState
from orchestrator.market_scanner import MarketScanner
from orchestrator.strategy_router import StrategyRouter
from orchestrator.execution.risk_manager import RiskManager
from orchestrator.execution.order_manager import OrderManager
from orchestrator.scheduler import TradingScheduler


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s — %(message)s")

    # Rotating daily log
    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_dir / "trading.log", when="midnight", utc=True, backupCount=60,
    )
    file_handler.setFormatter(fmt)
    file_handler.setLevel(logging.DEBUG)

    # Error log
    err_handler = logging.FileHandler(log_dir / "errors.log")
    err_handler.setFormatter(fmt)
    err_handler.setLevel(logging.ERROR)

    # Console
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    console.setLevel(logging.INFO)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(file_handler)
    root.addHandler(err_handler)
    root.addHandler(console)


def build_engine(
    paper_mode: bool,
    capital: float,
    universe_size: int,
) -> TradingScheduler:
    ps      = PortfolioState(paper_mode=paper_mode, initial_equity=capital)
    rm      = RiskManager(ps, capital=capital)
    om      = OrderManager(
        ps, rm, paper_mode=paper_mode,
        api_key=BINANCE_API_KEY, secret=BINANCE_SECRET,
    )
    scanner = MarketScanner(universe_size=universe_size, exchange=om._exchange)
    router  = StrategyRouter(ps)
    sched   = TradingScheduler(
        ps, rm, om, scanner, router,
        telegram_token=TELEGRAM_TOKEN,
        telegram_chat_id=TELEGRAM_CHAT_ID,
    )
    return sched


def main() -> None:
    parser = argparse.ArgumentParser(description="Combined strategy live trading engine")
    parser.add_argument("--mode",     choices=["paper", "live"], default="paper")
    parser.add_argument("--capital",  type=float, default=CAPITAL_USDT)
    parser.add_argument("--universe", type=int,   default=UNIVERSE_SIZE)
    parser.add_argument(
        "--run-once",
        choices=["1h", "4h"],
        help="Run one cycle immediately (for testing) then exit",
    )
    args = parser.parse_args()

    paper_mode = (args.mode == "paper")
    os.environ["PAPER_MODE"] = "false" if args.mode == "live" else "true"

    setup_logging(LOG_DIR)
    logger = logging.getLogger(__name__)

    mode_label = "PAPER" if paper_mode else "LIVE"
    logger.info("Starting combined strategy — %s mode | capital=%.0f USDT | universe=%d",
                mode_label, args.capital, args.universe)

    if not paper_mode and (not BINANCE_API_KEY or not BINANCE_SECRET):
        logger.error("Live mode requires BINANCE_API_KEY and BINANCE_SECRET in environment/.env")
        sys.exit(1)

    # Load state
    init_db()

    # Build engine
    engine = build_engine(paper_mode, args.capital, args.universe)

    # Load or refresh universe
    if paper_mode:
        engine.scanner.load_universe()
    else:
        engine.scanner.refresh_universe_from_volume()

    # Live mode: sync open orders on startup
    if not paper_mode:
        engine.om.sync_open_orders()

    if args.run_once:
        logger.info("--run-once %s: executing one cycle then exiting", args.run_once)
        if args.run_once == "1h":
            engine.run_1h_cycle()
        else:
            engine.run_4h_cycle()
        return

    # Start the blocking scheduler
    engine.start()


if __name__ == "__main__":
    main()
