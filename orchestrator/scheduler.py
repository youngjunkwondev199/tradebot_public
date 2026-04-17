"""
Candle-close scheduler for the live trading engine.

Jobs:
  run_1h_cycle()     — every hour at :01 UTC → supertrend signals
  run_4h_cycle()     — at 00:01, 04:01, 08:01, 12:01, 16:01, 20:01 UTC → reversion signals
  refresh_universe() — every Sunday at 00:30 UTC
  daily_report()     — every day at 00:05 UTC
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import pandas as pd
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from orchestrator.config import FETCH_N_BARS
from orchestrator.market_scanner import MarketScanner
from orchestrator.strategy_router import StrategyRouter
from orchestrator.portfolio_state import PortfolioState
from orchestrator.execution.order_manager import OrderManager
from orchestrator.execution.risk_manager import RiskManager

logger = logging.getLogger(__name__)


class TradingScheduler:
    """Wires together all components and runs the main event loop."""

    def __init__(
        self,
        portfolio_state: PortfolioState,
        risk_manager: RiskManager,
        order_manager: OrderManager,
        market_scanner: MarketScanner,
        strategy_router: StrategyRouter,
        telegram_token: str = "",
        telegram_chat_id: str = "",
    ):
        self.ps       = portfolio_state
        self.rm       = risk_manager
        self.om       = order_manager
        self.scanner  = market_scanner
        self.router   = strategy_router
        self._tg_token   = telegram_token
        self._tg_chat_id = telegram_chat_id

        # Cache for 4h data (shared between 1h and 4h cycles)
        self._cache_4h: dict[str, pd.DataFrame] = {}

        self._scheduler = BlockingScheduler(timezone="UTC")
        self._register_jobs()

    def _register_jobs(self) -> None:
        self._scheduler.add_job(
            self.run_1h_cycle,
            CronTrigger(minute=1),
            id="1h_cycle", name="1h candle close — supertrend",
            max_instances=1, coalesce=True,
        )
        self._scheduler.add_job(
            self.run_4h_cycle,
            CronTrigger(hour="0,4,8,12,16,20", minute=1),
            id="4h_cycle", name="4h candle close — reversion",
            max_instances=1, coalesce=True,
        )
        self._scheduler.add_job(
            self.refresh_universe_job,
            CronTrigger(day_of_week="sun", hour=0, minute=30),
            id="universe_refresh", name="Weekly universe refresh",
        )
        self._scheduler.add_job(
            self.daily_report,
            CronTrigger(hour=0, minute=5),
            id="daily_report", name="Daily P&L report",
        )

    # ── Main cycles ───────────────────────────────────────────────────────────

    def run_1h_cycle(self) -> None:
        t0 = time.monotonic()
        logger.info("=== 1h cycle start ===")
        try:
            # Reconcile exchange positions before processing signals
            self.om.sync_positions_from_exchange()

            data_1h = self.scanner.scan("1h")
            if not data_1h:
                logger.warning("1h scan returned no data")
                return

            entry_candidates: list[tuple[dict, float, pd.DataFrame]] = []

            # Phase 1: management signals — process immediately for all symbols
            for symbol, ohlcv_1h in data_1h.items():
                ohlcv_4h = self._cache_4h.get(symbol)
                next_bar = {
                    "open":      float(ohlcv_1h["open"].iloc[-1]),
                    "high":      float(ohlcv_1h["high"].iloc[-1]),
                    "low":       float(ohlcv_1h["low"].iloc[-1]),
                    "close":     float(ohlcv_1h["close"].iloc[-1]),
                    "timestamp": ohlcv_1h.index[-1],
                }
                for sig in self.router.route_management(symbol, ohlcv_1h, ohlcv_4h):
                    try:
                        self.om.process_signal(sig, next_bar=next_bar)
                        self._alert_on_trade(sig)
                    except Exception as exc:
                        logger.error("process_signal (mgmt) failed %s: %s", symbol, exc)
                        self._alert(f"ERROR {symbol}: {exc}")

                # Phase 1b: collect entry candidates
                result = self.router.evaluate_entry(symbol, ohlcv_1h, ohlcv_4h)
                if result is not None:
                    sig, rvol = result
                    entry_candidates.append((sig, rvol, ohlcv_1h))

            # Phase 2: pick highest-RVOL entry candidate
            valid = [(s, r, df) for s, r, df in entry_candidates if r > 0.0]
            valid.sort(key=lambda x: x[1], reverse=True)
            if valid:
                best_sig, best_rvol, best_df = valid[0]
                logger.info("RVOL pick: %s rvol=%.2f (%d candidates)",
                            best_sig["symbol"], best_rvol, len(valid))
                next_bar = {
                    "open":      float(best_df["open"].iloc[-1]),
                    "high":      float(best_df["high"].iloc[-1]),
                    "low":       float(best_df["low"].iloc[-1]),
                    "close":     float(best_df["close"].iloc[-1]),
                    "timestamp": best_df.index[-1],
                }
                try:
                    self.om.process_signal(best_sig, next_bar=next_bar)
                    self._alert_on_trade(best_sig)
                except Exception as exc:
                    logger.error("process_signal (entry) failed %s: %s",
                                 best_sig["symbol"], exc)
                    self._alert(f"ENTRY ERROR {best_sig['symbol']}: {exc}")

            self.ps.snapshot_equity()

        except Exception as exc:
            logger.error("1h cycle failed: %s", exc, exc_info=True)
            self._alert(f"1h cycle ERROR: {exc}")
        finally:
            elapsed = time.monotonic() - t0
            logger.info("=== 1h cycle done in %.1fs ===", elapsed)
            if elapsed > 30:
                self._alert(f"1h cycle slow: {elapsed:.0f}s")

    def run_4h_cycle(self) -> None:
        t0 = time.monotonic()
        logger.info("=== 4h cycle start ===")
        try:
            # Reconcile exchange positions before processing signals
            self.om.sync_positions_from_exchange()

            data_4h = self.scanner.scan("4h")
            data_1h = self.scanner.scan("1h")
            if not data_4h:
                logger.warning("4h scan returned no data")
                return

            # Refresh cache
            self._cache_4h = data_4h

            entry_candidates: list[tuple[dict, float, pd.DataFrame]] = []

            # Phase 1: pending fills + management signals
            for symbol, ohlcv_4h in data_4h.items():
                ohlcv_1h = data_1h.get(symbol)
                if ohlcv_1h is None:
                    continue

                bar_4h = {
                    "open":  float(ohlcv_4h["open"].iloc[-1]),
                    "high":  float(ohlcv_4h["high"].iloc[-1]),
                    "low":   float(ohlcv_4h["low"].iloc[-1]),
                    "close": float(ohlcv_4h["close"].iloc[-1]),
                }
                next_bar = {**bar_4h, "timestamp": ohlcv_4h.index[-1]}

                self.om.check_pending_fills(symbol, "reversion", bar_4h)

                for sig in self.router.route_management(symbol, ohlcv_1h, ohlcv_4h):
                    try:
                        self.om.process_signal(sig, next_bar=next_bar)
                        self._alert_on_trade(sig)
                    except Exception as exc:
                        logger.error("process_signal (mgmt) failed %s: %s", symbol, exc)
                        self._alert(f"ERROR {symbol}: {exc}")

                result = self.router.evaluate_entry(symbol, ohlcv_1h, ohlcv_4h)
                if result is not None:
                    sig, rvol = result
                    entry_candidates.append((sig, rvol, ohlcv_4h))

            # Phase 2: pick highest-RVOL entry candidate
            valid = [(s, r, df) for s, r, df in entry_candidates if r > 0.0]
            valid.sort(key=lambda x: x[1], reverse=True)
            if valid:
                best_sig, best_rvol, best_df = valid[0]
                logger.info("RVOL pick: %s rvol=%.2f (%d candidates)",
                            best_sig["symbol"], best_rvol, len(valid))
                next_bar = {
                    "open":      float(best_df["open"].iloc[-1]),
                    "high":      float(best_df["high"].iloc[-1]),
                    "low":       float(best_df["low"].iloc[-1]),
                    "close":     float(best_df["close"].iloc[-1]),
                    "timestamp": best_df.index[-1],
                }
                try:
                    self.om.process_signal(best_sig, next_bar=next_bar)
                    self._alert_on_trade(best_sig)
                except Exception as exc:
                    logger.error("process_signal (entry) failed %s: %s",
                                 best_sig["symbol"], exc)
                    self._alert(f"ENTRY ERROR {best_sig['symbol']}: {exc}")

            self.ps.snapshot_equity()

        except Exception as exc:
            logger.error("4h cycle failed: %s", exc, exc_info=True)
            self._alert(f"4h cycle ERROR: {exc}")
        finally:
            elapsed = time.monotonic() - t0
            logger.info("=== 4h cycle done in %.1fs ===", elapsed)

    def refresh_universe_job(self) -> None:
        try:
            self.scanner.refresh_universe_from_volume()
        except Exception as exc:
            logger.error("Universe refresh failed: %s", exc)

    def daily_report(self) -> None:
        try:
            self.ps.snapshot_equity()
            positions = self.ps.get_open_positions()
            equity    = self.ps.get_equity()
            peak      = self.ps.get_peak_equity()
            dd        = (peak - equity) / peak if peak > 0 else 0.0
            msg = (
                f"Daily report {datetime.now(timezone.utc).date()}\n"
                f"Equity: {equity:.2f} USDT | Peak: {peak:.2f} | DD: {dd:.1%}\n"
                f"Open positions: {len(positions)}"
            )
            logger.info(msg)
            self._alert(msg)
        except Exception as exc:
            logger.error("Daily report failed: %s", exc)

    # ── Telegram alerts ───────────────────────────────────────────────────────

    def _alert(self, message: str) -> None:
        if not self._tg_token or not self._tg_chat_id:
            return
        try:
            import requests
            requests.post(
                f"https://api.telegram.org/bot{self._tg_token}/sendMessage",
                json={"chat_id": self._tg_chat_id, "text": message},
                timeout=5,
            )
        except Exception:
            pass   # never let alerting break the main loop

    def _alert_on_trade(self, signal: dict) -> None:
        action = signal.get("action", "none")
        if action in ("enter_long", "enter_short"):
            msg = (
                f"ENTRY {signal['strategy'].upper()} {action.upper()} "
                f"{signal['symbol']} @ {signal['entry_price']:.4f}\n"
                f"SL={signal['sl_price']:.4f}"
            )
            self._alert(msg)
        elif action == "close":
            msg = (
                f"EXIT {signal['strategy'].upper()} {signal['symbol']} "
                f"@ {signal['close_price']:.4f} ({signal['close_reason']})"
            )
            self._alert(msg)

    # ── Start / stop ──────────────────────────────────────────────────────────

    def start(self) -> None:
        logger.info("Scheduler starting. Jobs registered: %s",
                    [j.id for j in self._scheduler.get_jobs()])
        try:
            self._scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            logger.info("Scheduler stopped.")

    def stop(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown()
