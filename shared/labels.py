"""Label generation: Triple Barrier, Regime labels."""

import pandas as pd
import numpy as np


def triple_barrier(
    close: pd.Series,
    tp: float,
    sl: float,
    max_holding: int,
) -> pd.Series:
    """
    Triple Barrier labeling method.

    Args:
        close: Close price series
        tp: Take-profit threshold (as fraction, e.g. 0.02 = 2%)
        sl: Stop-loss threshold (as fraction, e.g. 0.01 = 1%)
        max_holding: Maximum holding period in bars

    Returns:
        Label series: 1 (TP hit), -1 (SL hit), 0 (timeout)
    """
    raise NotImplementedError


def regime_label(
    close: pd.Series,
    sma_period: int = 100,
) -> pd.Series:
    """
    Market regime label based on price vs SMA.

    Returns:
        1 = trending (close > SMA), 0 = ranging
    """
    raise NotImplementedError
