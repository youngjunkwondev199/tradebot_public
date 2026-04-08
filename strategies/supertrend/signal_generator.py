"""
Signal generator for the SupertrendFlip strategy (SupertrendV23).

Called by the orchestrator each 1h candle close. Stateless — all position
state is passed in via `position` and returned via the signal dict.

Strategy parameters (mirror SupertrendFlip in strategy.py):
  ATR_PERIOD=77, MULTIPLIER=2.5, SMA_PERIOD=200, HALF_TP_ATR_MULT=2.9
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from shared.indicators import atr as calc_atr, supertrend as calc_st, sma as calc_sma

# Mirror SupertrendFlip constants
ATR_PERIOD       = 77
MULTIPLIER       = 2.5
SMA_PERIOD       = 200
HALF_TP_ATR_MULT = 2.9

_NONE = {"action": "none", "strategy": "supertrend"}


def get_signal(
    ohlcv_1h: pd.DataFrame,
    position: dict | None,
    symbol: str = "",
    **_kwargs,
) -> dict:
    """
    Generate a live signal for one bar close.

    Args:
        ohlcv_1h: DataFrame with columns [open, high, low, close, volume],
                  DatetimeIndex UTC. Needs ≥ 200 rows for SMA200 warmup.
        position: Current open position dict (from PortfolioState.get_state),
                  or None if no position is open. Expected keys:
                    entry_price, atr_at_entry, half_tp_hit,
                    sl_price (optional), remaining_fraction
        symbol:   Symbol string, included in the returned dict.

    Returns:
        Signal dict. See module docstring for the full schema.
    """
    if len(ohlcv_1h) < SMA_PERIOD + 10:
        return {**_NONE, "symbol": symbol}

    high  = ohlcv_1h["high"]
    low   = ohlcv_1h["low"]
    close = ohlcv_1h["close"]

    sma200 = calc_sma(close, SMA_PERIOD).values
    _, dir_arr = calc_st(high, low, close, ATR_PERIOD, MULTIPLIER)
    atr_arr    = calc_atr(high, low, close, ATR_PERIOD).values
    dir_v      = dir_arr.values if hasattr(dir_arr, "values") else dir_arr
    c          = close.values
    h          = ohlcv_1h["high"].values
    ts         = ohlcv_1h.index[-1]

    bull_flip = bool(dir_v[-1] == 1  and dir_v[-2] == -1)
    bear_flip = bool(dir_v[-1] == -1 and dir_v[-2] ==  1)
    atr_now   = float(atr_arr[-1])
    close_now = float(c[-1])
    high_now  = float(h[-1])
    sma_now   = float(sma200[-1])

    base = {"strategy": "supertrend", "symbol": symbol, "timestamp": ts,
            "timeframe": "1h"}

    # ── No open position: look for entry ─────────────────────────────────────
    if position is None:
        if bull_flip and not np.isnan(sma_now) and close_now > sma_now:
            sl_price = close_now - 2.5 * atr_now   # ST band approximate SL
            return {
                **base,
                "action":           "enter_long",
                "entry_type":       "market",
                "entry_price":      close_now,
                "atr_at_signal":    atr_now,
                "sl_price":         sl_price,
                "tp_levels":        [
                    {"price": close_now + HALF_TP_ATR_MULT * atr_now, "fraction": 0.5},
                ],
                "order_expiry_bars": 0,
            }
        return {**base, "action": "none"}

    # ── Position open: manage exits ───────────────────────────────────────────
    entry_price  = float(position["entry_price"])
    atr_at_entry = float(position["atr_at_entry"])
    half_tp_hit  = bool(position.get("half_tp_hit", False))
    remaining    = float(position.get("remaining_fraction", 1.0))

    half_tp_price = entry_price + HALF_TP_ATR_MULT * atr_at_entry

    # Half-TP check (must run before bear-flip check — mirrors strategy.py order)
    if not half_tp_hit and high_now >= half_tp_price:
        return {
            **base,
            "action":         "close",
            "close_fraction": 0.5,
            "close_reason":   "half_tp",
            "close_price":    half_tp_price,
        }

    # Bear-flip exit
    if bear_flip:
        return {
            **base,
            "action":         "close",
            "close_fraction": remaining,
            "close_reason":   "flip_exit",
            "close_price":    close_now,
        }

    return {**base, "action": "none"}
