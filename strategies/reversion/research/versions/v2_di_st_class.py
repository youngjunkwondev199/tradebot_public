"""
Reversion v2 — DI + Supertrend mean reversion (validation-ready class).

Hypothesis:
  After a strong directional trend (|di_diff| > 20), price tends to exhaust
  and reverse. A supertrend flip signals the end of that trend; we enter on a
  limit order slightly inside the flip price to capture the mean reversion move.

Entry:
  Detect strong trend : |di_diff| > STRONG_THRESH (latch)
  Trigger             : supertrend flips while latch is set
  bearish→bullish flip: limit LONG  at flip_close - ATR * ATR_MULT
  bullish→bearish flip: limit SHORT at flip_close + ATR * ATR_MULT

Exit (in order of priority per bar):
  1. Emergency close  : |di_diff| > CLOSE_THRESH → close at bar close
  2. Reverse fill     : opposite limit fills → close existing pos first
  3. Max hold         : MAX_HOLD bars elapsed → close at bar close

Parameters:
  STRONG_THRESH   = 20    |di_diff| threshold to latch strong trend
  CLOSE_THRESH    = 25    |di_diff| threshold for emergency close
  ATR_PERIOD      = 50
  ATR_MULT        = 0.25  limit order offset from flip_close
  ST_ATR_PERIOD   = 50    supertrend ATR period
  ST_MULTIPLIER   = 2.5   supertrend band multiplier
  ADX_PERIOD      = 50    DI smoothing period
  ADX_SMOOTHING   = 14    ADX line smoothing (unused in logic; di_diff only)
  MAX_HOLD        = 200   max bars before forced close

Status: research candidate — class only, no module-level execution.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from shared.indicators import atr as calc_atr, supertrend as calc_supertrend, adx as calc_adx


# ---------------------------------------------------------------------------
# Strategy class
# ---------------------------------------------------------------------------

class ReversionV2:
    """
    DI + Supertrend mean reversion strategy.

    Usage:
        strategy = ReversionV2()
        trades = strategy.run(df)
    """

    STRONG_THRESH  = 20
    ATR_PERIOD     = 50
    ATR_MULT       = 0.2
    SL_MULT        = 3.0    # SL = entry ± SL_MULT * ATR
    ST_ATR_PERIOD  = 50
    ST_MULTIPLIER  = 2.5
    ADX_PERIOD     = 50
    ADX_SMOOTHING  = 14
    MAX_HOLD       = 111

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Run v2 DI+Supertrend reversion on OHLCV data.

        Args:
            df: DataFrame with columns [open, high, low, close, volume],
                DatetimeIndex UTC.

        Returns:
            DataFrame with columns:
                entry_date, exit_date, entry_price, exit_price,
                return_pct, side, reason
        """
        high  = df['high']
        low   = df['low']
        close = df['close']

        atr_s               = calc_atr(high, low, close, self.ATR_PERIOD)
        _st_line, direction = calc_supertrend(high, low, close,
                                              self.ST_ATR_PERIOD, self.ST_MULTIPLIER)
        _plus, _minus, _adx, di_diff = calc_adx(high, low, close,
                                                 self.ADX_PERIOD, self.ADX_SMOOTHING)

        c      = close.values
        h      = high.values
        l      = low.values
        atr_v  = atr_s.values
        dir_v  = direction.values
        dif_v  = di_diff.values
        idx    = df.index
        n      = len(df)

        trades = []

        # State
        pos               = 0       # 1=long, -1=short, 0=flat
        entry_bar         = -1
        entry_p           = 0.0
        sl_p              = 0.0
        strong_latch      = False

        # Pending limit orders: (price, bar_placed)
        pending_long      = None    # (price,) or None
        pending_short     = None    # (price,) or None

        warmup = max(self.ATR_PERIOD, self.ST_ATR_PERIOD, self.ADX_PERIOD) + self.ADX_SMOOTHING

        for bar in range(warmup, n):
            dd   = dif_v[bar]
            atr_ = atr_v[bar]

            if np.isnan(dd) or np.isnan(atr_):
                continue

            # ------------------------------------------------------------------
            # 1. ATR-BASED STOP LOSS
            # ------------------------------------------------------------------
            if pos != 0:
                sl_hit = (pos == 1 and l[bar] <= sl_p) or (pos == -1 and h[bar] >= sl_p)
                if sl_hit:
                    exit_p = sl_p
                    ret = self._ret(pos, entry_p, exit_p)
                    trades.append(self._trade(idx[entry_bar], idx[bar],
                                              entry_p, exit_p, ret, pos, 'sl'))
                    pos = 0

            # ------------------------------------------------------------------
            # 2. MAX HOLD
            # ------------------------------------------------------------------
            if pos != 0 and (bar - entry_bar) >= self.MAX_HOLD:
                exit_p = c[bar]
                ret = self._ret(pos, entry_p, exit_p)
                trades.append(self._trade(idx[entry_bar], idx[bar],
                                          entry_p, exit_p, ret, pos, 'expire'))
                pos = 0

            # ------------------------------------------------------------------
            # 3. DETECT STRONG TREND LATCH
            # ------------------------------------------------------------------
            if abs(dd) > self.STRONG_THRESH:
                strong_latch = True

            # ------------------------------------------------------------------
            # 4. SUPERTREND FLIP → place limit order (if latch set)
            # ------------------------------------------------------------------
            if strong_latch and bar > 0 and dir_v[bar] != dir_v[bar - 1]:
                flip_close = c[bar]
                strong_latch = False   # consume latch

                if dir_v[bar] == 1:   # bearish→bullish: look to go LONG
                    long_price = flip_close - atr_ * self.ATR_MULT
                    pending_long = (long_price,)

                else:                  # bullish→bearish: look to go SHORT
                    short_price = flip_close + atr_ * self.ATR_MULT
                    pending_short = (short_price,)

            # ------------------------------------------------------------------
            # 5. CHECK LIMIT FILLS (process fills on the NEXT bar after signal)
            # ------------------------------------------------------------------
            if pending_long is not None:
                long_price = pending_long[0]
                if l[bar] <= long_price:
                    # Long limit filled
                    fill_p = long_price

                    # Close existing short first
                    if pos == -1:
                        ret = self._ret(-1, entry_p, fill_p)
                        trades.append(self._trade(idx[entry_bar], idx[bar],
                                                  entry_p, fill_p, ret, -1, 'reverse'))
                        pos = 0

                    if pos == 0:
                        pos       = 1
                        entry_bar = bar
                        entry_p   = fill_p
                        sl_p      = fill_p - self.SL_MULT * atr_
                    pending_long = None

            if pending_short is not None:
                short_price = pending_short[0]
                if h[bar] >= short_price:
                    # Short limit filled
                    fill_p = short_price

                    # Close existing long first
                    if pos == 1:
                        ret = self._ret(1, entry_p, fill_p)
                        trades.append(self._trade(idx[entry_bar], idx[bar],
                                                  entry_p, fill_p, ret, 1, 'reverse'))
                        pos = 0

                    if pos == 0:
                        pos       = -1
                        entry_bar = bar
                        entry_p   = fill_p
                        sl_p      = fill_p + self.SL_MULT * atr_
                    pending_short = None

        if not trades:
            return pd.DataFrame(columns=[
                'entry_date', 'exit_date', 'entry_price', 'exit_price',
                'return_pct', 'side', 'reason',
            ])
        return pd.DataFrame(trades)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _ret(pos: int, entry_p: float, exit_p: float) -> float:
        if pos == 1:
            return (exit_p - entry_p) / entry_p * 100.0
        return (entry_p - exit_p) / entry_p * 100.0

    @staticmethod
    def _trade(entry_date, exit_date, entry_p, exit_p, ret, pos, reason) -> dict:
        return dict(
            entry_date=entry_date,
            exit_date=exit_date,
            entry_price=entry_p,
            exit_price=exit_p,
            return_pct=ret,
            side='long' if pos == 1 else 'short',
            reason=reason,
        )
