"""
Signal generator for the ReversionV9 strategy.

Called by the orchestrator each 4h candle close. Stateless — all position
state (including strong_latch) is passed in via `position` and returned
via the signal dict.

Strategy parameters (mirror ReversionV9 in strategy.py):
  STRONG_THRESH=10, ATR_MULT=1.5, SL_MULT=3.0, TP_MULT=2.0,
  BREAKEVEN_MULT=1.0, ORDER_EXPIRY=5, ATR_PERIOD=50,
  ST_ATR_PERIOD=50, ST_MULTIPLIER=2.5, ADX_PERIOD=50,
  ADX_SMOOTHING=14, MAX_HOLD=111
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from shared.indicators import atr as calc_atr, supertrend as calc_st, adx as calc_adx

# Mirror ReversionV9 constants
STRONG_THRESH  = 10
ATR_MULT       = 1.5
SL_MULT        = 3.0
TP_MULT        = 2.0
BREAKEVEN_MULT = 1.0
ORDER_EXPIRY   = 5
ATR_PERIOD     = 50
ST_ATR_PERIOD  = 50
ST_MULTIPLIER  = 2.5
ADX_PERIOD     = 50
ADX_SMOOTHING  = 14
MAX_HOLD       = 111

WARMUP = max(ATR_PERIOD, ST_ATR_PERIOD, ADX_PERIOD) + ADX_SMOOTHING

_NONE = {"action": "none", "strategy": "reversion"}


def get_signal(
    ohlcv_1h: pd.DataFrame,
    position: dict | None,
    ohlcv_4h: pd.DataFrame | None = None,
    symbol: str = "",
    pending_order: dict | None = None,
    **_kwargs,
) -> dict:
    """
    Generate a live signal for one 4h bar close.

    Args:
        ohlcv_1h:      1h OHLCV (used only for SMA200 regime gate — checked
                       externally; passed here for reference, not used internally)
        position:      Current open position dict or None. Expected keys:
                         entry_price, atr_at_entry, sl_price, tp_price,
                         be_active, side, entry_bar_count, remaining_fraction
        ohlcv_4h:      4h OHLCV DataFrame with ≥ WARMUP rows.
        symbol:        Symbol string.
        pending_order: Active pending limit order dict or None. Expected keys:
                         limit_price, side, placed_bar_count, expiry_bar_time,
                         strong_latch_active

    Returns:
        Signal dict. See module docstring for the full schema.
    """
    df = ohlcv_4h
    if df is None or len(df) < WARMUP + 2:
        return {**_NONE, "symbol": symbol}

    high  = df["high"]
    low   = df["low"]
    close = df["close"]

    atr_s              = calc_atr(high, low, close, ATR_PERIOD)
    _, dir_arr         = calc_st(high, low, close, ST_ATR_PERIOD, ST_MULTIPLIER)
    _plus, _minus, _adx, di_diff = calc_adx(high, low, close, ADX_PERIOD, ADX_SMOOTHING)

    c      = close.values
    h      = high.values
    l      = low.values
    atr_v  = atr_s.values
    dir_v  = dir_arr.values if hasattr(dir_arr, "values") else dir_arr
    dif_v  = di_diff.values if hasattr(di_diff, "values") else di_diff

    atr_now  = float(atr_v[-1])
    c_now    = float(c[-1])
    h_now    = float(h[-1])
    l_now    = float(l[-1])
    dd_now   = float(dif_v[-1])
    ts       = df.index[-1]

    if np.isnan(atr_now) or np.isnan(dd_now):
        return {**_NONE, "symbol": symbol}

    flip_now = bool(dir_v[-1] != dir_v[-2])
    bull_flip = flip_now and dir_v[-1] == 1
    bear_flip = flip_now and dir_v[-1] == -1

    base = {"strategy": "reversion", "symbol": symbol, "timestamp": ts,
            "timeframe": "4h"}

    # ── Open position: manage exits ───────────────────────────────────────────
    if position is not None and "entry_price" in position:
        entry_price  = float(position["entry_price"])
        atr_at_entry = float(position["atr_at_entry"])
        sl_price     = float(position["sl_price"])
        tp_price     = float(position["tp_price"])
        be_active    = bool(position.get("be_active", False))
        side         = position.get("side", "long")
        bars_held    = int(position.get("bars_held", 0))
        remaining    = float(position.get("remaining_fraction", 1.0))

        # 1. Take-profit
        if side == "long" and h_now >= tp_price:
            return {**base, "action": "close", "close_fraction": remaining,
                    "close_reason": "tp", "close_price": tp_price}
        if side == "short" and l_now <= tp_price:
            return {**base, "action": "close", "close_fraction": remaining,
                    "close_reason": "tp", "close_price": tp_price}

        # 2. Stop loss
        if side == "long" and l_now <= sl_price:
            return {**base, "action": "close", "close_fraction": remaining,
                    "close_reason": "be" if be_active else "sl",
                    "close_price": sl_price}
        if side == "short" and h_now >= sl_price:
            return {**base, "action": "close", "close_fraction": remaining,
                    "close_reason": "be" if be_active else "sl",
                    "close_price": sl_price}

        # 3. Max-hold expiry
        if bars_held >= MAX_HOLD:
            return {**base, "action": "close", "close_fraction": remaining,
                    "close_reason": "expire", "close_price": c_now}

        # 4. Breakeven activation
        if not be_active:
            be_thresh = BREAKEVEN_MULT * atr_at_entry
            triggered = (side == "long"  and h_now >= entry_price + be_thresh) or \
                        (side == "short" and l_now <= entry_price - be_thresh)
            if triggered:
                return {**base, "action": "update_sl",
                        "new_sl_price": entry_price, "update_reason": "breakeven"}

        return {**base, "action": "none"}

    # ── Pending order: check expiry ────────────────────────────────────────────
    if pending_order is not None:
        bars_since = int(pending_order.get("bars_since_placed", 0))
        if bars_since >= ORDER_EXPIRY:
            return {**base, "action": "cancel_pending"}
        return {**base, "action": "none"}

    # ── No position, no pending: look for entry ───────────────────────────────
    # strong_latch is persisted in DB and passed in via position dict's outer
    # context; here it's passed as a separate key from portfolio_state.
    strong_latch = bool(position.get("strong_latch", False) if position else False)

    # Update latch from current bar
    if abs(dd_now) > STRONG_THRESH:
        strong_latch = True

    if strong_latch and flip_now:
        flip_close = c_now
        if bull_flip:
            limit_price = flip_close - ATR_MULT * atr_now
            order_side  = "long"
            sl_price    = limit_price - SL_MULT * atr_now
            tp_price    = limit_price + TP_MULT * atr_now
        else:
            limit_price = flip_close + ATR_MULT * atr_now
            order_side  = "short"
            sl_price    = limit_price + SL_MULT * atr_now
            tp_price    = limit_price - TP_MULT * atr_now

        return {
            **base,
            "action":            "enter_" + order_side,
            "entry_type":        "limit",
            "entry_price":       limit_price,
            "atr_at_signal":     atr_now,
            "sl_price":          sl_price,
            "tp_levels":         [{"price": tp_price, "fraction": 1.0}],
            "order_expiry_bars": ORDER_EXPIRY,
            "strong_latch_reset": True,   # orchestrator must clear latch after placing order
        }

    return {**base, "action": "none", "strong_latch_update": strong_latch}
