"""
Edge condition for the Reversion strategy.

Hypothesis: Mean-reversion outperforms when the trend is not confirmed bullish —
i.e., in bear or ranging regimes where directional extremes revert.
Condition: close < SMA(200) OR close < SMA(50) on 4h data.

Regime partition:
  Supertrend active  →  close > SMA200 AND close > SMA50  (bull regime, 1h)
  Reversion active   →  close < SMA200 OR  close < SMA50  (bear/range regime, 4h)

The two conditions are strict complements — when both strategies have enough
data, exactly one can be active on a given asset at a time.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pandas as pd
from shared.indicators import sma


def edge_condition(ohlcv: pd.DataFrame) -> bool:
    """
    Return True if the current 4h market regime favors the Reversion strategy.

    Args:
        ohlcv: DataFrame with columns [open, high, low, close, volume], DatetimeIndex.
               Must have at least 200 rows for SMA200.

    Returns:
        bool: True = bear or ranging regime, strategy may generate signals.
    """
    if len(ohlcv) < 200:
        return False
    close      = ohlcv["close"]
    last_close = close.iloc[-1]
    sma200_val = sma(close, 200).iloc[-1]
    sma50_val  = sma(close, 50).iloc[-1]
    return bool(last_close < sma200_val or last_close < sma50_val)
