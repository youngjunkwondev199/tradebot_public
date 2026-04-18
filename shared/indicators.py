"""Shared technical indicators library: Supertrend, ATR, SMA, ADX."""

import pandas as pd
import numpy as np


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Average True Range."""
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


def sma(series: pd.Series, period: int) -> pd.Series:
    """Simple Moving Average."""
    return series.rolling(period).mean()


def supertrend(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    atr_period: int = 50,
    multiplier: float = 2.5,
) -> tuple[pd.Series, pd.Series]:
    """
    Supertrend indicator.

    Returns:
        (supertrend_line, direction)
        direction: 1 = uptrend (bullish), -1 = downtrend (bearish)
    """
    h = high.values.astype(np.float64)
    l = low.values.astype(np.float64)
    c = close.values.astype(np.float64)
    n = len(c)

    tr = np.empty(n); tr[0] = h[0] - l[0]
    for i in range(1, n):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i-1]), abs(l[i] - c[i-1]))

    atr_arr = np.empty(n); atr_arr[0] = tr[0]
    for i in range(1, n):
        atr_arr[i] = (atr_arr[i-1] * (atr_period - 1) + tr[i]) / atr_period

    hl2 = (h + l) / 2.0
    fu = np.empty(n); fl = np.empty(n)
    trend = np.empty(n); direction = np.empty(n, dtype=np.int8)

    fu[0] = hl2[0] + multiplier * atr_arr[0]
    fl[0] = hl2[0] - multiplier * atr_arr[0]
    direction[0] = 1; trend[0] = fl[0]

    for i in range(1, n):
        bu = hl2[i] + multiplier * atr_arr[i]
        bl = hl2[i] - multiplier * atr_arr[i]
        fu[i] = bu if (bu < fu[i-1] or c[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = bl if (bl > fl[i-1] or c[i-1] < fl[i-1]) else fl[i-1]
        if direction[i-1] == 1:
            if c[i] < fl[i]: direction[i] = -1; trend[i] = fu[i]
            else:             direction[i] =  1; trend[i] = fl[i]
        else:
            if c[i] > fu[i]: direction[i] =  1; trend[i] = fl[i]
            else:             direction[i] = -1; trend[i] = fu[i]

    idx = high.index
    return pd.Series(trend, index=idx), pd.Series(direction.astype(int), index=idx)


def adx(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 30,
    smoothing: int = 14,
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """
    ADX / Directional Movement indicator (Wilder RMA smoothing throughout).

    For each bar i >= 1:
        up       = high[i] - high[i-1]
        down     = low[i-1] - low[i]
        plusDM   = up   if (up > down and up > 0)   else 0
        minusDM  = down if (down > up and down > 0) else 0
        tr       = max(high[i]-low[i], |high[i]-close[i-1]|, |low[i]-close[i-1]|)
        trur     = rma(tr,      period)
        plus_raw = rma(plusDM,  period)
        minus_raw= rma(minusDM, period)
        plus     = 100 * plus_raw  / trur
        minus    = 100 * minus_raw / trur
        adx      = 100 * rma(|plus - minus| / (plus + minus or 1), smoothing)
        di_diff  = plus - minus

    All smoothing uses Wilder RMA: rma[i] = (rma[i-1] * (period-1) + x[i]) / period.

    Returns:
        (plus_di, minus_di, adx_line, di_diff)  — all pd.Series, same index as inputs.
    """
    h = high.values.astype(np.float64)
    l = low.values.astype(np.float64)
    c = close.values.astype(np.float64)
    n = len(c)

    plus_dm  = np.zeros(n)
    minus_dm = np.zeros(n)
    tr       = np.zeros(n)

    for i in range(1, n):
        up   = h[i] - h[i-1]
        down = l[i-1] - l[i]
        plus_dm[i]  = up   if (up > down and up > 0)   else 0.0
        minus_dm[i] = down if (down > up and down > 0) else 0.0
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i-1]), abs(l[i] - c[i-1]))

    # Wilder RMA: seed with first value, then recurse
    def _rma(arr, p):
        out = np.zeros(n)
        out[0] = arr[0]
        alpha = 1.0 / p
        for i in range(1, n):
            out[i] = out[i-1] * (1.0 - alpha) + arr[i] * alpha
        return out

    trur      = _rma(tr,       period)
    plus_raw  = _rma(plus_dm,  period)
    minus_raw = _rma(minus_dm, period)

    plus  = 100.0 * np.divide(plus_raw,  trur,      out=np.zeros(n), where=trur != 0)
    minus = 100.0 * np.divide(minus_raw, trur,      out=np.zeros(n), where=trur != 0)

    di_sum = plus + minus
    dx     = np.divide(np.abs(plus - minus), di_sum, out=np.zeros(n), where=di_sum != 0)
    adx_arr = _rma(dx, smoothing) * 100.0

    idx = high.index
    return (
        pd.Series(plus,    index=idx, name='plus_di'),
        pd.Series(minus,   index=idx, name='minus_di'),
        pd.Series(adx_arr, index=idx, name='adx'),
        pd.Series(plus - minus, index=idx, name='di_diff'),
    )


def vol_sma(volume: pd.Series, period: int = 20) -> pd.Series:
    """Simple moving average of volume."""
    return volume.rolling(period).mean()


def relative_volume(volume: pd.Series, period: int = 20) -> pd.Series:
    """Current volume / vol_sma. Values > 1.0 = above-average volume."""
    avg = vol_sma(volume, period)
    return volume / avg.replace(0, np.nan)


def relative_volume_24h(
    current_quote_vol: float,
    hourly_ohlcv: pd.DataFrame,
    lookback_start: int = 24,
    lookback_end: int = 200,
) -> float:
    """
    RVOL = current 24h quoteVolume / mean hourly quoteVolume over [t-lookback_end : t-lookback_start] hours.

    Baseline excludes the most recent lookback_start hours to avoid contamination
    from a recent volume surge. Uses volume * close as quoteVolume proxy.
    Returns 0.0 if insufficient data.
    """
    hourly_qvol = hourly_ohlcv["volume"] * hourly_ohlcv["close"]
    baseline = hourly_qvol.iloc[-lookback_end:-lookback_start]
    if len(baseline) < 10:
        return 0.0
    avg = float(baseline.mean())
    if avg <= 0 or np.isnan(avg):
        return 0.0
    return current_quote_vol / avg


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """On-Balance Volume: cumulative volume, +on up bars, -on down bars."""
    sign = np.sign(close.diff().fillna(0))
    return (sign * volume).cumsum()


def vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, period: int = 20) -> pd.Series:
    """Rolling VWAP over `period` bars using typical price (H+L+C)/3."""
    typical = (high + low + close) / 3.0
    return (typical * volume).rolling(period).sum() / volume.rolling(period).sum()
