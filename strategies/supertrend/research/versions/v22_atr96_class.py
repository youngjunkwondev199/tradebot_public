"""
SuperTrend v22 — class-based version, safe to import for validation.

Hypothesis: Increasing ATR_PERIOD from 10 → 96 (4-day window on 1h data)
smooths the SuperTrend band, reducing false flips from intraday noise.
Fewer whipsaw entries should improve OOS Sharpe without filtering breakouts.

Base: v20 (SMA200 + SMA50 regime gate at entry, quad TP 25/25/25/25, longs only)
Change: ATR_PERIOD = 96 (was 10)

NO module-level execution — safe to import for validation.
Promoted to strategy.py only after OOS validation passes.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))  # project root

import numpy as np
import pandas as pd
from strategies.supertrend.strategy import SupertrendBase


class SupertrendV22(SupertrendBase):
    """
    v22 — v20 base with ATR_PERIOD raised to 96.

    A 96-bar Wilder RMA on 1h data = ~4-day smoothing window.
    The wider ATR produces wider SuperTrend bands that flip less
    frequently on intraday volatility spikes, while still catching
    genuine trend reversals.

    Entry filters (inherited from v20):
    - Long only
    - close > SMA200 at entry (macro regime)
    - close > SMA50  at entry (intermediate regime)
    """

    ATR_PERIOD   = 96
    MULTIPLIER   = 2.5
    MAX_BARS     = 400
    LEGS         = (0.25, 0.25, 0.25, 0.25)
    SMA_PERIOD   = 200
    SMA50_PERIOD = 50

    def _build_sma_arrays(self, close: np.ndarray, n: int) -> dict:
        sma200 = np.full(n, np.nan)
        for i in range(self.SMA_PERIOD - 1, n):
            sma200[i] = close[i - self.SMA_PERIOD + 1: i + 1].mean()

        sma50 = np.full(n, np.nan)
        for i in range(self.SMA50_PERIOD - 1, n):
            sma50[i] = close[i - self.SMA50_PERIOD + 1: i + 1].mean()

        return {"sma200": sma200, "sma50": sma50}

    def _entry_filter(self, bar: int, close: np.ndarray, sma_arrays: dict) -> bool:
        sma200_val = sma_arrays["sma200"][bar]
        sma50_val  = sma_arrays["sma50"][bar]
        sma200_ok  = np.isnan(sma200_val) or close[bar] > sma200_val
        sma50_ok   = np.isnan(sma50_val)  or close[bar] > sma50_val
        return sma200_ok and sma50_ok
