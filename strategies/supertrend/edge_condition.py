"""
Edge condition for the Supertrend strategy.

Hypothesis: Supertrend outperforms in confirmed uptrends.
Condition: close > SMA(200) AND close > SMA(50) on 1h data.

Regime partition:
  Supertrend active  →  close > SMA200 AND close > SMA50  (bull regime)
  Reversion active   →  NOT that (bear / ranging regime)

This matches SupertrendV22's own _entry_filter exactly, so the orchestrator
gate and the strategy's internal gate are consistent end-to-end.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
from shared.indicators import sma


def edge_condition(ohlcv: pd.DataFrame) -> bool:
    """
    Return True if the current 1h market regime favors the Supertrend strategy.

    Args:
        ohlcv: DataFrame with columns [open, high, low, close, volume], DatetimeIndex.
               Must have at least 200 rows for SMA200.

    Returns:
        bool: True = confirmed uptrend, strategy may generate signals.
    """
    if len(ohlcv) < 200:
        return False
    close      = ohlcv["close"]
    last_close = close.iloc[-1]
    sma200_val = sma(close, 200).iloc[-1]
    sma50_val  = sma(close, 50).iloc[-1]
    return bool(last_close > sma200_val and last_close > sma50_val)
