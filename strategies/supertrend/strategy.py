"""
SuperTrend strategy classes.

Architecture:
  SupertrendBase  — shared algorithm (supertrend calc, TP loop, trade logging)
  SupertrendV17   — SMA200 regime gate (longs only, triple TP 33/33/34)
  SupertrendV18   — SMA200 regime gate (longs only, quad TP 25/25/25/25)
  SupertrendV20   — SMA200 + SMA50 regime gate at entry (v18 base)
  SupertrendV22   — v20 base, ATR_PERIOD=96. (OOS Sharpe 0.725, 4/4 assets)
  SupertrendFlip  — PRODUCTION. ATR=77, mult=2.5, SMA200 gate, Exit: 50% at HALF_TP_ATR_MULT × ATR from entry; remaining 50% at bearish flip.  

SupertrendBase versions override _build_sma_arrays() and _entry_filter().
SupertrendFlip is standalone with a simple run() — no TP machinery.

Promoted from:
  V17 → research/versions/v17_triple_tp.py
  V18 → research/versions/v18_quad_tp.py
  V20 → research/versions/v20_sma50_gate.py
  V22 → research/versions/v22_atr96_class.py
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
from shared.indicators import supertrend as _calc_st, sma as _calc_sma, atr as _calc_atr


class SupertrendBase:
    """
    Shared SuperTrend Flip Lines algorithm.

    Subclasses must implement:
        _build_sma_arrays(close, n) -> dict[str, np.ndarray]
        _entry_filter(bar, close, sma_arrays) -> bool
    """

    ATR_PERIOD = 10
    MULTIPLIER = 2.5
    MAX_BARS   = 400
    LEGS       = (0.25, 0.25, 0.25, 0.25)  # quad TP 25/25/25/25

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def _calc_supertrend(self, high, low, close, period=10, mult=3.0):
        n = len(close)
        tr = np.empty(n); tr[0] = high[0] - low[0]
        for i in range(1, n):
            tr[i] = max(high[i]-low[i], abs(high[i]-close[i-1]), abs(low[i]-close[i-1]))
        atr = np.empty(n); atr[0] = tr[0]
        for i in range(1, n):
            atr[i] = (atr[i-1] * (period - 1) + tr[i]) / period
        hl2 = (high + low) / 2.0
        fu = np.empty(n); fl = np.empty(n)
        trend = np.empty(n); direction = np.empty(n, dtype=np.int8)
        fu[0] = hl2[0] + mult*atr[0]; fl[0] = hl2[0] - mult*atr[0]
        direction[0] = 1; trend[0] = fl[0]
        for i in range(1, n):
            bu = hl2[i] + mult*atr[i]; bl = hl2[i] - mult*atr[i]
            fu[i] = bu if (bu < fu[i-1] or close[i-1] > fu[i-1]) else fu[i-1]
            fl[i] = bl if (bl > fl[i-1] or close[i-1] < fl[i-1]) else fl[i-1]
            if direction[i-1] == 1:
                if close[i] < fl[i]: direction[i] = -1; trend[i] = fu[i]
                else:                direction[i] =  1; trend[i] = fl[i]
            else:
                if close[i] > fu[i]: direction[i] =  1; trend[i] = fl[i]
                else:                direction[i] = -1; trend[i] = fu[i]
        return trend, direction

    def _build_sma_arrays(self, close, n) -> dict:
        raise NotImplementedError

    def _entry_filter(self, bar: int, close: np.ndarray, sma_arrays: dict) -> bool:
        raise NotImplementedError

    # -----------------------------------------------------------------------
    # Main loop — shared across all versions
    # -----------------------------------------------------------------------

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Run strategy on OHLCV data.

        Args:
            df: DataFrame with columns [open, high, low, close, volume],
                DatetimeIndex UTC.

        Returns:
            DataFrame with columns [entry_date, exit_date, entry_price,
            exit_price, return_pct, side].
        """
        legs = self.LEGS  # N-leg tuple, any length >= 1
        n_legs = len(legs)

        # pos_levels[k] = position size remaining after k TPs hit
        # pos_levels[0] = 1.0 (full), pos_levels[n_legs] would be 0 (fully closed)
        pos_levels = [1.0]
        cum = 0.0
        for leg in legs[:-1]:
            cum += leg
            pos_levels.append(round(1.0 - cum, 10))

        def combined_pnl(entry, tp_prices, exit_p):
            total = 0.0
            remaining = 1.0
            for price, leg_frac in zip(tp_prices, legs[:-1]):
                if price is None:
                    break
                total += leg_frac * (price - entry) / entry
                remaining -= leg_frac
            total += remaining * (exit_p - entry) / entry
            return total

        close = df['close'].values.astype(np.float64)
        high  = df['high'].values.astype(np.float64)
        low   = df['low'].values.astype(np.float64)
        index = df.index
        n     = len(df)

        sma_arrays = self._build_sma_arrays(close, n)
        trend_arr, dir_arr = self._calc_supertrend(
            high, low, close, self.ATR_PERIOD, self.MULTIPLIER
        )

        f_bull = np.zeros(n, dtype=bool)
        f_bear = np.zeros(n, dtype=bool)
        for i in range(1, n):
            if dir_arr[i] == 1 and dir_arr[i-1] == -1:   f_bull[i] = True
            elif dir_arr[i] == -1 and dir_arr[i-1] == 1: f_bear[i] = True

        fl_y = []; fl_type = []; fl_start = []

        pos = 0.0; entry_price = 0.0; entry_bar = -1
        tp_prices = [None] * (n_legs - 1)
        trades = []

        for bar in range(n):
            if f_bull[bar]: fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
            if f_bear[bar]: fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)

            tp_price = None
            i = len(fl_y) - 1
            while i >= 0:
                y = fl_y[i]; typ = fl_type[i]; st = fl_start[i]
                hit  = (typ ==  1 and low[bar]  <= y) or (typ == -1 and high[bar] >= y)
                aged = (bar - st) >= self.MAX_BARS
                if hit and pos > 0 and typ == -1 and y > entry_price:
                    if tp_price is None or y < tp_price:
                        tp_price = y
                if hit or aged:
                    del fl_y[i]; del fl_type[i]; del fl_start[i]
                i -= 1

            if tp_price is not None:
                # Find which TP level we're at and advance
                matched = False
                for k, level in enumerate(pos_levels):
                    if abs(pos - level) < 1e-9:
                        if k < n_legs - 1:
                            # Intermediate TP: record price, advance position
                            tp_prices[k] = tp_price
                            pos = pos_levels[k + 1]
                        else:
                            # Last leg TP: close trade
                            trades.append(dict(
                                entry_bar=entry_bar, exit_bar=bar,
                                entry_price=entry_price, exit_price=tp_price,
                                pnl=combined_pnl(entry_price, tp_prices, tp_price),
                                reason=f'tp{n_legs}',
                            ))
                            pos = 0.0; tp_prices = [None] * (n_legs - 1)
                        matched = True
                        break

            if f_bull[bar] and pos == 0.0:
                if self._entry_filter(bar, close, sma_arrays):
                    pos = pos_levels[0]; entry_price = close[bar]; entry_bar = bar
            elif f_bear[bar] and pos > 0:
                exit_p = close[bar]
                # Determine reason based on how many TPs were already hit
                n_hit = sum(1 for p in tp_prices if p is not None)
                reason = 'flip' if n_hit == 0 else f'flip_p{n_hit}'
                trades.append(dict(
                    entry_bar=entry_bar, exit_bar=bar,
                    entry_price=entry_price, exit_price=exit_p,
                    pnl=combined_pnl(entry_price, tp_prices, exit_p),
                    reason=reason,
                ))
                pos = 0.0; tp_prices = [None] * (n_legs - 1)

        if pos > 0:
            exit_p = close[-1]
            trades.append(dict(
                entry_bar=entry_bar, exit_bar=n-1,
                entry_price=entry_price, exit_price=exit_p,
                pnl=combined_pnl(entry_price, tp_prices, exit_p),
                reason='end',
            ))

        if not trades:
            return pd.DataFrame(columns=[
                'entry_date', 'exit_date', 'entry_price', 'exit_price',
                'return_pct', 'side',
            ])

        rows = []
        for t in trades:
            rows.append({
                'entry_date':  index[t['entry_bar']],
                'exit_date':   index[t['exit_bar']],
                'entry_price': t['entry_price'],
                'exit_price':  t['exit_price'],
                'return_pct':  t['pnl'] * 100.0,
                'side':        'long',
            })
        return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Concrete strategy versions
# ---------------------------------------------------------------------------

class SupertrendV17(SupertrendBase):
    """v17 — SMA200 regime gate, longs only, triple TP (33/33/34). REJECTED."""

    LEGS = (1/3, 1/3, 1/3)

    def _build_sma_arrays(self, close: np.ndarray, n: int) -> dict:
        sma200 = np.full(n, np.nan)
        for i in range(199, n):
            sma200[i] = close[i - 199: i + 1].mean()
        return {"sma200": sma200}

    def _entry_filter(self, bar: int, close: np.ndarray, sma_arrays: dict) -> bool:
        v = sma_arrays["sma200"][bar]
        return np.isnan(v) or close[bar] > v


class SupertrendV18(SupertrendBase):
    """v18 — SMA200 regime gate, longs only, quad TP (25/25/25/25). REJECTED."""

    def _build_sma_arrays(self, close: np.ndarray, n: int) -> dict:
        sma200 = np.full(n, np.nan)
        for i in range(199, n):
            sma200[i] = close[i - 199: i + 1].mean()
        return {"sma200": sma200}

    def _entry_filter(self, bar: int, close: np.ndarray, sma_arrays: dict) -> bool:
        v = sma_arrays["sma200"][bar]
        return np.isnan(v) or close[bar] > v


class SupertrendV20(SupertrendBase):
    """v20 — SMA200 + SMA50 regime gate, longs only, quad TP. CONDITIONAL (superseded by v22)."""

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
        v200 = sma_arrays["sma200"][bar]
        v50  = sma_arrays["sma50"][bar]
        return (np.isnan(v200) or close[bar] > v200) and (np.isnan(v50) or close[bar] > v50)


class SupertrendV22(SupertrendBase):
    """v22 — v20 base with ATR_PERIOD=96. VALIDATED: OOS Sharpe 0.725, 4/4 assets. PRODUCTION."""

    ATR_PERIOD   = 96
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
        v200 = sma_arrays["sma200"][bar]
        v50  = sma_arrays["sma50"][bar]
        return (np.isnan(v200) or close[bar] > v200) and (np.isnan(v50) or close[bar] > v50)


class SupertrendFlip:
    """
    Supertrend: enter long on bull flip when close > SMA200.
    Exit: 50% at HALF_TP_ATR_MULT × ATR from entry; remaining 50% at bearish flip.

    Parameters: ATR_PERIOD=77, MULTIPLIER=2.5, HALF_TP_ATR_MULT=2.9.
    """

    ATR_PERIOD       = 77
    MULTIPLIER       = 2.5
    SMA_PERIOD       = 200
    HALF_TP_ATR_MULT = 2.9  # close 50% when price reaches entry + N × ATR(at entry)

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        close = df['close']
        high  = df['high']
        low   = df['low']

        sma200    = _calc_sma(close, self.SMA_PERIOD).values
        _, dir_s  = _calc_st(high, low, close, self.ATR_PERIOD, self.MULTIPLIER)
        atr_s     = _calc_atr(high, low, close, self.ATR_PERIOD)
        dir_v     = dir_s.values
        atr_v     = atr_s.values
        h         = high.values
        c         = close.values
        idx       = df.index
        n         = len(df)

        pos           = 0
        entry_bar     = -1
        entry_price   = 0.0
        atr_at_entry  = 0.0
        half_taken    = False
        half_tp_price = 0.0
        trades        = []

        for bar in range(1, n):
            bull_flip = dir_v[bar] ==  1 and dir_v[bar - 1] == -1
            bear_flip = dir_v[bar] == -1 and dir_v[bar - 1] ==  1

            # --- half-TP check (runs before exit so both can't fire same bar) ---
            if pos == 1 and not half_taken:
                tp_level = entry_price + self.HALF_TP_ATR_MULT * atr_at_entry
                if h[bar] >= tp_level:
                    half_taken    = True
                    half_tp_price = tp_level

            # --- exit on bearish flip ---
            if pos == 1 and bear_flip:
                flip_price = c[bar]
                if half_taken:
                    pnl    = (0.5 * (half_tp_price - entry_price) +
                              0.5 * (flip_price    - entry_price)) / entry_price * 100.0
                    reason = 'flip_half'
                else:
                    pnl    = (flip_price - entry_price) / entry_price * 100.0
                    reason = 'flip'
                trades.append(dict(
                    entry_date=idx[entry_bar], exit_date=idx[bar],
                    entry_price=entry_price,   exit_price=flip_price,
                    return_pct=pnl, side='long', reason=reason,
                ))
                pos = 0; half_taken = False

            # --- entry on bull flip above SMA200 ---
            if pos == 0 and bull_flip:
                if not np.isnan(sma200[bar]) and c[bar] > sma200[bar]:
                    pos          = 1
                    entry_bar    = bar
                    entry_price  = c[bar]
                    atr_at_entry = atr_v[bar]
                    half_taken   = False

        if pos == 1:
            flip_price = c[-1]
            if half_taken:
                pnl    = (0.5 * (half_tp_price - entry_price) +
                          0.5 * (flip_price    - entry_price)) / entry_price * 100.0
                reason = 'end_half'
            else:
                pnl    = (flip_price - entry_price) / entry_price * 100.0
                reason = 'end'
            trades.append(dict(
                entry_date=idx[entry_bar], exit_date=idx[-1],
                entry_price=entry_price,   exit_price=flip_price,
                return_pct=pnl, side='long', reason=reason,
            ))

        if not trades:
            return pd.DataFrame(columns=[
                'entry_date', 'exit_date', 'entry_price', 'exit_price',
                'return_pct', 'side', 'reason',
            ])
        return pd.DataFrame(trades)


# ---------------------------------------------------------------------------
# Smoke test
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    np.random.seed(42)
    idx = pd.date_range('2020-01-01', periods=500, freq='1h', tz='UTC')
    close = np.cumprod(1 + np.random.randn(500) * 0.005) * 1000.0
    high  = close * (1 + np.abs(np.random.randn(500) * 0.003))
    low   = close * (1 - np.abs(np.random.randn(500) * 0.003))
    volume = np.random.uniform(1e6, 1e7, size=500)
    df = pd.DataFrame(
        {'open': close, 'high': high, 'low': low, 'close': close, 'volume': volume},
        index=idx,
    )

    for cls in (SupertrendV17, SupertrendV18, SupertrendV20, SupertrendV22, SupertrendFlip):
        result = cls().run(df)
        print(f"{cls.__name__}: {result.shape[0]} trades  columns={list(result.columns)}")
    print("Smoke test passed.")
