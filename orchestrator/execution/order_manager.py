"""
Order manager: paper simulation and live exchange order placement.

Paper mode: fills are simulated at next-bar prices without exchange calls.
Live mode: uses ccxt.binanceusdm() to place/cancel orders on Binance Futures.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

import pandas as pd

from orchestrator.config import PAPER_MODE
from orchestrator.portfolio_state import PortfolioState
from orchestrator.execution.risk_manager import RiskManager

logger = logging.getLogger(__name__)

_SLIPPAGE = 0.0005   # 0.05% simulated slippage for paper market orders


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class OrderManager:
    """Places and tracks orders — paper or live."""

    def __init__(
        self,
        portfolio_state: PortfolioState,
        risk_manager: RiskManager,
        paper_mode: bool = PAPER_MODE,
        api_key: str = "",
        secret: str = "",
    ):
        self.ps          = portfolio_state
        self.rm          = risk_manager
        self.paper_mode  = paper_mode
        self._exchange   = None

        if not paper_mode:
            self._exchange = self._init_exchange(api_key, secret)

    # ── Exchange init (live only) ─────────────────────────────────────────────

    @staticmethod
    def _init_exchange(api_key: str, secret: str):
        import ccxt
        return ccxt.binanceusdm({
            "apiKey": api_key,
            "secret": secret,
            "enableRateLimit": True,
            "options": {"defaultType": "future"},
        })

    # ── Signal dispatcher ─────────────────────────────────────────────────────

    def process_signal(
        self,
        signal: dict,
        next_bar: dict | None = None,
    ) -> None:
        """
        Process a signal dict returned by a signal_generator.

        Args:
            signal:   Signal dict from signal_generator.get_signal()
            next_bar: {open, high, low, close, timestamp} of the bar AFTER the
                      signal bar. Used by paper simulator for market fill price.
                      May be None for close/update signals or when live.
        """
        action   = signal.get("action", "none")
        symbol   = signal["symbol"]
        strategy = signal["strategy"]

        if action in ("enter_long", "enter_short"):
            self._handle_entry(signal, next_bar)

        elif action == "close":
            self._handle_close(signal)

        elif action == "update_sl":
            self._handle_update_sl(signal)

        elif action == "cancel_pending":
            self._handle_cancel_pending(symbol, strategy)

    # ── Entry ─────────────────────────────────────────────────────────────────

    def _handle_entry(self, signal: dict, next_bar: dict | None) -> None:
        symbol      = signal["symbol"]
        strategy    = signal["strategy"]
        entry_type  = signal["entry_type"]     # "market" | "limit"
        entry_price = signal["entry_price"]
        atr         = signal["atr_at_signal"]
        sl_price    = signal["sl_price"]
        tp_levels   = signal.get("tp_levels", [])
        side        = "long" if signal["action"] == "enter_long" else "short"

        allowed, reason = self.rm.is_trade_allowed(symbol, strategy)
        if not allowed:
            logger.info("SKIP %s %s: %s", strategy.upper(), symbol, reason)
            return

        try:
            self._ensure_isolated_margin(symbol)
        except Exception:
            logger.error("SKIP %s %s: failed to set isolated margin", strategy.upper(), symbol)
            return

        size_usdt = self.rm.size_position(entry_price, sl_price)
        if size_usdt < 1.0:
            logger.info("SKIP %s %s: position size too small (%.2f)", strategy, symbol, size_usdt)
            return

        tp_price       = tp_levels[0]["price"] if tp_levels else None
        half_tp_price  = tp_price if strategy == "supertrend" else None

        if entry_type == "market":
            fill_price = self._fill_market(symbol, strategy, side, size_usdt, next_bar)
            if fill_price is None:
                return

            sl_order_id = None
            if not self.paper_mode:
                sl_order_id = self._place_stop_market(symbol, strategy, side, sl_price)
                if sl_order_id is None:
                    # Protective stop failed — unwind the market fill immediately.
                    logger.error(
                        "SL placement failed %s %s — closing just-opened position to avoid unprotected exposure",
                        strategy.upper(), symbol,
                    )
                    self._emergency_flatten(symbol, side, size_usdt, fill_price)
                    return

            self.ps.open_position(
                symbol=symbol, strategy=strategy, side=side,
                entry_price=fill_price, full_size_usdt=size_usdt,
                atr_at_entry=atr, sl_price=sl_price,
                tp_price=tp_price, half_tp_price=half_tp_price,
                sl_order_id=sl_order_id,
            )

        elif entry_type == "limit":
            expiry_bar_time = _expiry_time(signal.get("order_expiry_bars", 5), "4h")
            order_id = self._place_limit(symbol, side, size_usdt, entry_price)
            self.ps.place_pending_order(
                symbol=symbol, strategy=strategy,
                order_type=f"limit_{side}", limit_price=entry_price,
                expiry_bar_time=expiry_bar_time, size_usdt=size_usdt,
                atr_at_placement=atr, exchange_order_id=order_id,
            )

    def _fill_market(
        self, symbol: str, strategy: str, side: str, size_usdt: float, next_bar: dict | None
    ) -> float | None:
        """Simulate or execute a market fill. Returns fill price or None on failure."""
        if self.paper_mode:
            if next_bar is None:
                logger.warning("Paper market fill: next_bar is None for %s %s", strategy.upper(), symbol)
                return None
            slippage = _SLIPPAGE if side == "long" else -_SLIPPAGE
            return float(next_bar["open"]) * (1 + slippage)
        else:
            try:
                qty = size_usdt / self._get_last_price(symbol)
                order = self._exchange.create_market_order(
                    symbol, "buy" if side == "long" else "sell", qty
                )
                return float(order["average"] or order["price"])
            except Exception as exc:
                logger.error("Market order failed %s %s: %s", strategy.upper(), symbol, exc)
                return None

    def _place_stop_market(self, symbol: str, strategy: str, side: str, sl_price: float) -> str | None:
        """Place a STOP_MARKET protective order on Binance (live only). Returns order ID."""
        try:
            order = self._exchange.create_order(
                symbol,
                "STOP_MARKET",
                "sell" if side == "long" else "buy",
                0,
                params={"stopPrice": sl_price, "closePosition": True},
            )
            logger.info("STOP_MARKET placed %s %s stop=%.4f id=%s", strategy.upper(), symbol, sl_price, order["id"])
            return order["id"]
        except Exception as exc:
            logger.error("STOP_MARKET placement failed %s %s: %s", strategy.upper(), symbol, exc)
            return None

    def _place_take_profit_market(self, symbol: str, strategy: str, side: str, tp_price: float) -> str | None:
        """Place a TAKE_PROFIT_MARKET order on Binance (live only). Returns order ID."""
        try:
            order = self._exchange.create_order(
                symbol,
                "TAKE_PROFIT_MARKET",
                "sell" if side == "long" else "buy",
                0,
                params={"stopPrice": tp_price, "closePosition": True},
            )
            logger.info("TAKE_PROFIT_MARKET placed %s %s tp=%.4f id=%s", strategy.upper(), symbol, tp_price, order["id"])
            return order["id"]
        except Exception as exc:
            logger.error("TAKE_PROFIT_MARKET placement failed %s %s: %s", strategy.upper(), symbol, exc)
            return None

    def _place_limit(
        self, symbol: str, side: str, size_usdt: float, price: float
    ) -> str | None:
        if self.paper_mode:
            return None   # paper: tracked purely in DB
        try:
            qty = size_usdt / price
            order = self._exchange.create_limit_order(
                symbol, "buy" if side == "long" else "sell", qty, price
            )
            return order["id"]
        except Exception as exc:
            logger.error("Limit order failed %s: %s", symbol, exc)
            return None

    # ── Margin & leverage setup ───────────────────────────────────────────────

    def _ensure_isolated_margin(self, symbol: str) -> None:
        """Set isolated margin mode and configured leverage before entry (live only)."""
        if self.paper_mode or self._exchange is None:
            return
        from orchestrator.config import LEVERAGE
        ccxt_symbol = self._exchange.market(symbol)["symbol"]
        try:
            self._exchange.set_margin_mode("isolated", ccxt_symbol)
        except Exception as exc:
            msg = str(exc)
            if "-4046" in msg or "No need to change margin type" in msg:
                pass  # already isolated — fine
            else:
                logger.error("set_margin_mode failed %s: %s", symbol, exc)
                raise
        try:
            self._exchange.set_leverage(LEVERAGE, ccxt_symbol)
        except Exception as exc:
            logger.warning("set_leverage failed %s: %s", symbol, exc)  # non-fatal

    # ── Paper: check pending limit fills ─────────────────────────────────────

    def check_pending_fills(self, symbol: str, strategy: str, bar: dict) -> None:
        """
        Call each 4h bar close to check if a pending limit order filled.

        Paper mode: simulate fill based on bar high/low.
        Live mode:  query exchange for actual fill status, then place SL+TP.

        Args:
            symbol:   Symbol.
            strategy: "reversion" (only strategy with limit entries).
            bar:      Current bar dict {open, high, low, close, timestamp}.
        """
        pending = self.ps.get_pending_order(symbol, strategy)
        if pending is None:
            return

        side        = pending["order_type"].replace("limit_", "")
        limit_price = float(pending["limit_price"])
        atr         = float(pending["atr_at_placement"])
        size_usdt   = float(pending["size_usdt"])
        sl_price    = (limit_price - 3.0 * atr) if side == "long" else (limit_price + 3.0 * atr)
        tp_price    = (limit_price + 2.0 * atr) if side == "long" else (limit_price - 2.0 * atr)

        if self.paper_mode:
            filled = (side == "long"  and float(bar["low"])  <= limit_price) or \
                     (side == "short" and float(bar["high"]) >= limit_price)
            if filled:
                logger.info("PAPER FILL %s %s limit=%.4f", strategy.upper(), symbol, limit_price)
                self.ps.cancel_pending_order(symbol, strategy)
                self.ps.open_position(
                    symbol=symbol, strategy=strategy, side=side,
                    entry_price=limit_price, full_size_usdt=size_usdt,
                    atr_at_entry=atr, sl_price=sl_price, tp_price=tp_price,
                )
        else:
            order_id = pending.get("exchange_order_id")
            if not order_id:
                return
            try:
                order = self._exchange.fetch_order(order_id, symbol)
                if order["status"] not in ("closed", "filled"):
                    return
                fill_price = float(order["average"] or order["price"] or limit_price)
                logger.info("LIVE FILL %s %s @ %.4f → SL=%.4f TP=%.4f",
                            strategy.upper(), symbol, fill_price, sl_price, tp_price)
                self.ps.cancel_pending_order(symbol, strategy)
                sl_order_id = self._place_stop_market(symbol, strategy, side, sl_price)
                if sl_order_id is None:
                    logger.error(
                        "SL placement failed after limit fill %s %s — flattening to avoid unprotected position",
                        strategy.upper(), symbol,
                    )
                    self._emergency_flatten(symbol, side, size_usdt, fill_price)
                    return
                self._place_take_profit_market(symbol, strategy, side, tp_price)
                self.ps.open_position(
                    symbol=symbol, strategy=strategy, side=side,
                    entry_price=fill_price, full_size_usdt=size_usdt,
                    atr_at_entry=atr, sl_price=sl_price, tp_price=tp_price,
                    sl_order_id=sl_order_id,
                )
            except Exception as exc:
                logger.error("check_pending_fills live failed %s %s: %s", strategy, symbol, exc)

    # ── Close ─────────────────────────────────────────────────────────────────

    def _handle_close(self, signal: dict) -> None:
        symbol    = signal["symbol"]
        strategy  = signal["strategy"]
        fraction  = signal["close_fraction"]
        reason    = signal["close_reason"]
        price     = signal["close_price"]

        close_frac = 0.5 if reason == "half_tp" else fraction

        # Exchange side first (live only): we need accurate qty derived from
        # the position snapshot BEFORE state is mutated.
        if not self.paper_mode:
            pos = self.ps.get_state(symbol, strategy)
            if pos is not None:
                try:
                    full_size     = float(pos.get("full_size_usdt") or 0.0)
                    remaining     = float(pos.get("remaining_fraction") or 0.0)
                    entry_price   = float(pos.get("entry_price") or 0.0)
                    pos_side      = pos.get("side")
                    if full_size > 0 and remaining > 0 and entry_price > 0:
                        qty = full_size * remaining * close_frac / entry_price
                        self._exchange.create_market_order(
                            symbol,
                            "sell" if pos_side == "long" else "buy",
                            qty,
                            {"reduceOnly": True},
                        )
                except Exception as exc:
                    msg = str(exc)
                    # -2019 margin insufficient / -2022 reduceOnly rejected →
                    # position already closed on exchange (manual intervention
                    # or prior stop fill). Proceed with state cleanup.
                    if "-2019" in msg or "-2022" in msg or "ReduceOnly" in msg:
                        logger.warning(
                            "Close order reports position already flat %s %s: %s — cleaning state",
                            strategy.upper(), symbol, msg,
                        )
                    else:
                        logger.error("Close order failed %s %s: %s", strategy.upper(), symbol, exc)

        # Cancel any resting protective orders (SL) since the position is
        # (fully or partially) closed. Only meaningful on full close.
        if close_frac >= 1.0 - 1e-9 and not self.paper_mode:
            self._cancel_protective_orders(symbol, strategy)

        if reason == "half_tp":
            self.ps.close_position(symbol, strategy, price, 0.5, reason)
            self.ps.mark_half_tp(symbol, strategy)
        else:
            self.ps.close_position(symbol, strategy, price, fraction, reason)

    # ── SL update ─────────────────────────────────────────────────────────────

    def _handle_update_sl(self, signal: dict) -> None:
        symbol    = signal["symbol"]
        strategy  = signal["strategy"]
        new_sl    = signal["new_sl_price"]
        self.ps.update_sl(symbol, strategy, new_sl)

        if not self.paper_mode and self._exchange:
            pos = self.ps.get_state(symbol, strategy)
            if pos and pos.get("sl_order_id"):
                try:
                    self._exchange.cancel_order(pos["sl_order_id"], symbol)
                except Exception:
                    pass
            try:
                new_order = self._exchange.create_order(
                    symbol,
                    "STOP_MARKET",
                    "sell" if pos and pos.get("side") == "long" else "buy",
                    0,
                    params={"stopPrice": new_sl, "closePosition": True},
                )
                self.ps.set_sl_order_id(symbol, strategy, new_order["id"])
                logger.info("SL replaced %s %s stop=%.4f new_id=%s",
                            strategy.upper(), symbol, new_sl, new_order["id"])
            except Exception as exc:
                logger.error("Replace SL order failed %s %s: %s", strategy.upper(), symbol, exc)

    # ── Cancel pending ────────────────────────────────────────────────────────

    def _handle_cancel_pending(self, symbol: str, strategy: str) -> None:
        pending = self.ps.get_pending_order(symbol, strategy)
        if pending is None:
            return
        if not self.paper_mode and pending.get("exchange_order_id"):
            try:
                self._exchange.cancel_order(pending["exchange_order_id"], symbol)
            except Exception as exc:
                logger.warning("Cancel order failed %s: %s", symbol, exc)
        self.ps.cancel_pending_order(symbol, strategy)
        # Re-arm latch after order expiry
        self.ps.set_latch(symbol, strategy, True)
        logger.info("EXPIRED pending order %s %s — latch re-armed", strategy.upper(), symbol)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _get_last_price(self, symbol: str) -> float:
        ticker = self._exchange.fetch_ticker(symbol)
        return float(ticker["last"])

    def _emergency_flatten(self, symbol: str, side: str, size_usdt: float, fill_price: float) -> None:
        """Close a just-opened market position because its SL could not be placed."""
        if self.paper_mode or self._exchange is None or fill_price <= 0:
            return
        try:
            qty = size_usdt / fill_price
            self._exchange.create_market_order(
                symbol,
                "sell" if side == "long" else "buy",
                qty,
                {"reduceOnly": True},
            )
            logger.warning("Emergency flatten executed %s side=%s qty=%.6f", symbol, side, qty)
        except Exception as exc:
            logger.error("Emergency flatten failed %s: %s — MANUAL INTERVENTION REQUIRED", symbol, exc)

    def _cancel_protective_orders(self, symbol: str, strategy: str) -> None:
        """Cancel any resting SL/TP orders tracked for this position."""
        if self.paper_mode or self._exchange is None:
            return
        pos = self.ps.get_state(symbol, strategy)
        if not pos:
            return
        for oid_key in ("sl_order_id", "tp_order_id"):
            oid = pos.get(oid_key)
            if not oid:
                continue
            try:
                self._exchange.cancel_order(oid, symbol)
            except Exception as exc:
                msg = str(exc)
                if "-2011" in msg or "Unknown order" in msg:
                    pass  # already cancelled/filled
                else:
                    logger.warning("Cancel %s failed %s: %s", oid_key, symbol, exc)

    def sync_open_orders(self) -> None:
        """On startup: reconcile local state.json with the exchange's view.

        Rules:
          • Bot state says open but exchange is flat    → drop phantom from state.
          • Exchange has a position bot didn't open     → log a loud orphan warning
            (do NOT auto-close: could be user's manual trade).
          • Pending limit orders tracked locally but    → drop pending (order gone,
            no longer live on exchange                    re-arm latch).
        """
        if self.paper_mode or self._exchange is None:
            return
        logger.info("Syncing local state with exchange...")
        try:
            self._exchange.options["warnOnFetchOpenOrdersWithoutSymbol"] = False
            ex_positions = self._exchange.fetch_positions()
            ex_open = {
                p["symbol"]: p
                for p in ex_positions
                if float(p.get("contracts") or 0) != 0
            }
            ex_orders = self._exchange.fetch_open_orders()
            ex_order_ids = {str(o["id"]) for o in ex_orders}
            logger.info("Exchange reports %d open positions, %d open orders",
                        len(ex_open), len(ex_orders))
        except Exception as exc:
            logger.error("sync_open_orders fetch failed: %s", exc)
            return

        local_positions = self.ps.get_open_positions()
        local_symbols = {p["symbol"] for p in local_positions}

        # 1. Drop phantom positions from state (bot thinks open, exchange flat)
        for pos in local_positions:
            sym = pos["symbol"]
            if sym not in ex_open:
                logger.warning(
                    "PHANTOM %s/%s in state but flat on exchange — removing from state",
                    pos.get("strategy", "?").upper(), sym,
                )
                # Use close_position with zero pnl marker: exit_price=entry_price, full fraction
                self.ps.close_position(
                    symbol=sym,
                    strategy=pos["strategy"],
                    exit_price=float(pos.get("entry_price") or 0.0),
                    fraction=float(pos.get("remaining_fraction") or 1.0),
                    reason="phantom_cleanup",
                )

        # 2. Flag orphan positions on exchange not tracked by bot
        for sym, p in ex_open.items():
            if sym not in local_symbols:
                size = float(p.get("contracts") or 0)
                entry = float(p.get("entryPrice") or 0)
                logger.warning(
                    "ORPHAN position on exchange not in bot state: %s size=%.4f entry=%.4f — will NOT auto-manage",
                    sym, size, entry,
                )

        # 3. Clear pending orders whose exchange_order_id is no longer live
        from orchestrator.persistence.db import get_state as _gs
        state = _gs()
        suffix = "__0"  # live pm
        to_drop = []
        for key, pending in state["pending_orders"].items():
            if not key.endswith(suffix):
                continue
            oid = pending.get("exchange_order_id")
            if oid and str(oid) not in ex_order_ids:
                to_drop.append((key, pending.get("symbol"), pending.get("strategy")))
        for key, sym, strat in to_drop:
            logger.warning("Stale pending order %s — removing from state", key)
            state["pending_orders"].pop(key, None)
            if sym and strat:
                self.ps.set_latch(sym, strat, True)

        from orchestrator.persistence.db import save_state
        save_state()
        logger.info("Sync complete.")

    def sync_positions_from_exchange(self) -> None:
        """
        Per-cycle reconciliation: compare exchange positions with local state.

        - State open, exchange flat  → SL/TP was hit; close at fill price from order history.
        - State open, exchange open  → no-op (normal).
        - State empty, exchange open → log orphan warning.
        Also syncs equity from exchange balance (totalMarginBalance) as source of truth.
        """
        if self.paper_mode or self._exchange is None:
            return

        # Sync equity from exchange (wallet + unrealized PnL = true mark-to-market equity)
        try:
            bal = self._exchange.fetch_balance()
            margin_balance = float(bal["info"]["totalMarginBalance"])
            if margin_balance > 0:
                self.ps._equity = margin_balance
                logger.info("Equity synced from exchange: %.2f USDT", margin_balance)
        except Exception as exc:
            logger.warning("fetch_balance failed — keeping last known equity: %s", exc)

        try:
            ex_positions = self._exchange.fetch_positions()
            # Convert ccxt "BTC/USDT:USDT" → plain "BTCUSDT" for matching local state
            ex_open = {
                p["symbol"].split("/")[0] + "USDT": p
                for p in ex_positions
                if float(p.get("contracts") or 0) != 0
            }
        except Exception as exc:
            logger.error("sync_positions_from_exchange fetch failed: %s", exc)
            return

        local_positions = self.ps.get_open_positions()
        local_symbols = {p["symbol"] for p in local_positions}

        # State open but exchange flat → SL/TP filled while bot was running
        for pos in local_positions:
            sym = pos["symbol"]
            if sym not in ex_open:
                exit_price = float(pos.get("sl_price") or pos.get("entry_price") or 0.0)
                sl_order_id = pos.get("sl_order_id")
                if sl_order_id:
                    try:
                        order = self._exchange.fetch_order(sl_order_id, sym)
                        exit_price = float(order.get("average") or order.get("price") or exit_price)
                    except Exception as exc:
                        logger.warning("Could not fetch SL order %s for %s: %s — using sl_price",
                                       sl_order_id, sym, exc)
                logger.info(
                    "SYNC: %s/%s closed on exchange (SL/TP hit) @ %.4f — removing from state",
                    pos.get("strategy", "?").upper(), sym, exit_price,
                )
                self.ps.close_position(
                    symbol=sym,
                    strategy=pos["strategy"],
                    exit_price=exit_price,
                    fraction=float(pos.get("remaining_fraction") or 1.0),
                    reason="sl_hit_sync",
                )

        # Exchange open but not in state → orphan
        for sym in ex_open:
            if sym not in local_symbols:
                p = ex_open[sym]
                logger.warning(
                    "SYNC ORPHAN: %s size=%.4f entry=%.4f — not in bot state, will NOT auto-manage",
                    sym, float(p.get("contracts") or 0), float(p.get("entryPrice") or 0),
                )

        from orchestrator.persistence.db import save_state
        save_state()


def _expiry_time(bars: int, interval: str) -> str:
    """Calculate expiry timestamp string for a pending order."""
    interval_seconds = {"1h": 3600, "4h": 14400, "1d": 86400}
    delta = timedelta(seconds=interval_seconds.get(interval, 14400) * bars)
    return (datetime.now(timezone.utc) + delta).isoformat()
