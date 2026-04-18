"""Portfolio state tracker backed by S3 JSON (or local JSON)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import pandas as pd

from orchestrator.config import PAPER_MODE
from orchestrator.persistence.db import get_state as _global_state, save_state

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pos_key(symbol: str, strategy: str, pm: int) -> str:
    return f"{symbol}__{strategy}__{pm}"


def _ss_key(symbol: str, strategy: str, key: str, pm: int) -> str:
    return f"{symbol}__{strategy}__{key}__{pm}"


class PortfolioState:
    """Tracks all open positions and pending orders across strategies."""

    def __init__(self, paper_mode: bool = PAPER_MODE, initial_equity: float = 0.0):
        self._pm = 1 if paper_mode else 0
        self._equity = initial_equity
        # Rehydrate from last equity snapshot to survive process restarts
        state = _global_state()
        saved = state["equity"].get(str(self._pm))
        if saved is not None:
            self._equity = float(saved)
            logger.info("Rehydrated equity from state: %.2f USDT", self._equity)

    # ── Position queries ──────────────────────────────────────────────────────

    def get_state(self, symbol: str, strategy: str) -> dict | None:
        """Return the open position dict for (symbol, strategy), or None."""
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        row = state["positions"].get(key)

        ss_key = _ss_key(symbol, strategy, "strong_latch", self._pm)
        latch_val = state["strategy_state"].get(ss_key)

        if row is None and latch_val is None:
            return None

        result = dict(row) if row else {}
        result["strong_latch"] = bool(int(latch_val)) if latch_val else False
        return result

    def get_pending_order(self, symbol: str, strategy: str) -> dict | None:
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        row = state["pending_orders"].get(key)
        return dict(row) if row else None

    def get_open_positions(self) -> list[dict]:
        state = _global_state()
        suffix = f"__{self._pm}"
        return [dict(v) for k, v in state["positions"].items() if k.endswith(suffix)]

    def get_exposure(self) -> float:
        """Total deployed capital as fraction of current equity."""
        positions = self.get_open_positions()
        if not positions or self._equity <= 0:
            return 0.0
        deployed = sum(p["full_size_usdt"] * p["remaining_fraction"] for p in positions)
        return deployed / self._equity

    def get_held_symbols(self) -> set[str]:
        """Return symbols with an open position or a pending order."""
        state = _global_state()
        suffix = f"__{self._pm}"
        symbols: set[str] = set()
        for key, pos in state["positions"].items():
            if key.endswith(suffix):
                symbols.add(pos["symbol"])
        for key, pending in state["pending_orders"].items():
            if key.endswith(suffix):
                sym = pending.get("symbol")
                if sym:
                    symbols.add(sym)
        return symbols

    def get_open_count(self) -> int:
        return len(self.get_open_positions())

    def get_equity(self) -> float:
        return self._equity

    def get_peak_equity(self) -> float:
        state = _global_state()
        values = [
            s["equity_usdt"]
            for s in state["equity_snapshots"]
            if s.get("paper_mode", self._pm) == self._pm
        ]
        return max(values) if values else self._equity

    # ── Mutations ─────────────────────────────────────────────────────────────

    def open_position(
        self,
        symbol: str,
        strategy: str,
        side: str,
        entry_price: float,
        full_size_usdt: float,
        atr_at_entry: float,
        sl_price: float,
        tp_price: float | None = None,
        half_tp_price: float | None = None,
        entry_order_id: str | None = None,
        sl_order_id: str | None = None,
    ) -> None:
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        state["positions"][key] = {
            "symbol": symbol, "strategy": strategy, "side": side,
            "entry_price": entry_price, "entry_time": _now_iso(),
            "full_size_usdt": full_size_usdt, "remaining_fraction": 1.0,
            "atr_at_entry": atr_at_entry, "half_tp_price": half_tp_price,
            "half_tp_hit": 0, "sl_price": sl_price, "tp_price": tp_price,
            "be_active": 0, "paper_mode": self._pm,
            "entry_order_id": entry_order_id, "sl_order_id": sl_order_id,
            "tp_order_id": None,
        }
        logger.info("OPEN %s %s %s @ %.4f size=%.2f", strategy.upper(), side.upper(),
                    symbol, entry_price, full_size_usdt)

    def close_position(
        self,
        symbol: str,
        strategy: str,
        exit_price: float,
        fraction: float,
        reason: str,
    ) -> float:
        """Close `fraction` of the position. Returns realised P&L in USDT."""
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        pos = state["positions"].get(key)
        if pos is None:
            return 0.0

        side = pos["side"]
        entry_price = pos["entry_price"]
        full_size = pos["full_size_usdt"]
        remaining = pos["remaining_fraction"]
        closed_frac = min(fraction, remaining)
        new_remaining = round(remaining - closed_frac, 10)

        if side == "long":
            pnl = closed_frac * full_size * (exit_price - entry_price) / entry_price
        else:
            pnl = closed_frac * full_size * (entry_price - exit_price) / entry_price

        state["closed_trades"].append({
            "symbol": symbol, "strategy": strategy, "side": side,
            "entry_price": entry_price, "exit_price": exit_price,
            "entry_time": pos["entry_time"], "exit_time": _now_iso(),
            "full_size_usdt": full_size, "closed_fraction": closed_frac,
            "pnl_usdt": pnl, "reason": reason, "paper_mode": self._pm,
        })

        if new_remaining < 1e-9:
            del state["positions"][key]
        else:
            state["positions"][key]["remaining_fraction"] = new_remaining

        self._equity += pnl
        logger.info("CLOSE %s %s %s @ %.4f frac=%.1f pnl=%.2f USDT (%s)",
                    strategy.upper(), side.upper(), symbol, exit_price,
                    closed_frac, pnl, reason)
        return pnl

    def mark_half_tp(self, symbol: str, strategy: str) -> None:
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        if key in state["positions"]:
            state["positions"][key]["half_tp_hit"] = 1

    def update_sl(self, symbol: str, strategy: str, new_sl_price: float) -> None:
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        if key in state["positions"]:
            state["positions"][key]["sl_price"] = new_sl_price
            state["positions"][key]["be_active"] = 1
        logger.info("SL MOVED %s %s → %.4f (breakeven)", strategy.upper(), symbol, new_sl_price)

    def set_sl_order_id(self, symbol: str, strategy: str, sl_order_id: str) -> None:
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        if key in state["positions"]:
            state["positions"][key]["sl_order_id"] = sl_order_id

    # ── Pending orders ────────────────────────────────────────────────────────

    def place_pending_order(
        self,
        symbol: str,
        strategy: str,
        order_type: str,
        limit_price: float,
        expiry_bar_time: str,
        size_usdt: float,
        atr_at_placement: float,
        exchange_order_id: str | None = None,
    ) -> None:
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        state["pending_orders"][key] = {
            "symbol": symbol, "strategy": strategy, "order_type": order_type,
            "limit_price": limit_price, "placed_at": _now_iso(),
            "expiry_bar_time": expiry_bar_time, "size_usdt": size_usdt,
            "atr_at_placement": atr_at_placement, "strong_latch_active": 0,
            "paper_mode": self._pm, "exchange_order_id": exchange_order_id,
        }
        logger.info("PENDING %s %s %s limit=%.4f", strategy.upper(), order_type,
                    symbol, limit_price)

    def cancel_pending_order(self, symbol: str, strategy: str) -> None:
        state = _global_state()
        key = _pos_key(symbol, strategy, self._pm)
        state["pending_orders"].pop(key, None)

    # ── Latch state ───────────────────────────────────────────────────────────

    def set_latch(self, symbol: str, strategy: str, value: bool) -> None:
        state = _global_state()
        key = _ss_key(symbol, strategy, "strong_latch", self._pm)
        state["strategy_state"][key] = "1" if value else "0"

    def get_latch(self, symbol: str, strategy: str) -> bool:
        state = _global_state()
        key = _ss_key(symbol, strategy, "strong_latch", self._pm)
        val = state["strategy_state"].get(key)
        return bool(int(val)) if val else False

    # ── Equity snapshots ──────────────────────────────────────────────────────

    def snapshot_equity(self) -> None:
        state = _global_state()
        state["equity"][str(self._pm)] = self._equity
        state["equity_snapshots"].append({
            "timestamp": _now_iso(),
            "equity_usdt": self._equity,
            "open_positions_count": self.get_open_count(),
            "paper_mode": self._pm,
        })
        # Trim to last 1000 snapshots to avoid unbounded growth
        state["equity_snapshots"] = state["equity_snapshots"][-1000:]
        save_state()

    # ── Summary ───────────────────────────────────────────────────────────────

    def summary(self) -> pd.DataFrame:
        positions = self.get_open_positions()
        if not positions:
            return pd.DataFrame(columns=["symbol", "strategy", "side", "entry_price",
                                          "remaining_fraction", "pnl_est"])
        return pd.DataFrame(positions)
