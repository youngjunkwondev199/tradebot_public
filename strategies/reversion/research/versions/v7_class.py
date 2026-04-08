"""
Reversion v7 — DI + Supertrend mean reversion (validation-ready class).

Builds on v4 with one addition:
  SMA200 trend alignment filter: only place a limit order when the flip
  direction aligns with the 200-bar SMA trend.
    bearish→bullish (LONG signal): require close > SMA200
    bullish→bearish (SHORT signal): require close < SMA200
  Rationale: mean reversion moves are more reliable when trading "with" the
  macro trend. Counter-trend shorts in uptrends (e.g., BTC Nov 2024) and
  counter-trend longs in downtrends are the primary source of SL hits.

Entry:
  Detect strong trend : |di_diff| > STRONG_THRESH (latch)
  Trigger             : supertrend flips while latch is set
                        AND flip direction aligns with SMA200 trend
  bearish→bullish flip: limit LONG  at flip_close - ATR * ATR_MULT  (close > SMA200)
  bullish→bearish flip: limit SHORT at flip_close + ATR * ATR_MULT  (close < SMA200)
  Order expires if not filled within ORDER_EXPIRY bars.

Exit (in order of priority per bar):
  1. Take-profit : price reaches entry ± TP_MULT * ATR → close at TP price
  2. Stop-loss   : price reaches entry ∓ SL_MULT * ATR → close at SL price
  3. Reverse fill: opposite limit fills → close existing pos first
  4. Max hold    : MAX_HOLD bars elapsed → close at bar close

Parameters:
  STRONG_THRESH   = 20    |di_diff| threshold to latch strong trend
  ATR_MULT        = 1.5   limit order offset from flip_close (in ATR)
  SL_MULT         = 3.0   stop-loss distance from entry (in ATR)
  TP_MULT         = 2.0   take-profit distance from entry (in ATR)
  ORDER_EXPIRY    = 5     bars before pending limit is cancelled
  ATR_PERIOD      = 50
  ST_ATR_PERIOD   = 50    supertrend ATR period
  ST_MULTIPLIER   = 2.5   supertrend band multiplier
  ADX_PERIOD      = 50    DI smoothing period
  ADX_SMOOTHING   = 14    ADX line smoothing (unused in logic; di_diff only)
  SMA_PERIOD      = 200   SMA period for trend alignment filter
  MAX_HOLD        = 111   max bars before forced close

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

class ReversionV7:
    """
    DI + Supertrend mean reversion strategy (v7).

    Usage:
        strategy = ReversionV7()
        trades = strategy.run(df)
    """

    STRONG_THRESH  = 20
    ATR_MULT       = 1.5
    SL_MULT        = 3.0
    TP_MULT        = 2.0
    ORDER_EXPIRY   = 5     # bars; cancel pending limit if not filled
    ATR_PERIOD     = 50
    ST_ATR_PERIOD  = 50
    ST_MULTIPLIER  = 2.5
    ADX_PERIOD     = 50
    ADX_SMOOTHING  = 14
    SMA_PERIOD     = 200
    MAX_HOLD       = 111

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Run v3 DI+Supertrend reversion on OHLCV data.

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
        sma200 = close.rolling(self.SMA_PERIOD).mean()

        c      = close.values
        h      = high.values
        l      = low.values
        atr_v  = atr_s.values
        dir_v  = direction.values
        dif_v  = di_diff.values
        sma_v  = sma200.values
        idx    = df.index
        n      = len(df)

        trades = []

        # Position state
        pos          = 0       # 1=long, -1=short, 0=flat
        entry_bar    = -1
        entry_p      = 0.0
        sl_p         = 0.0
        tp_p         = 0.0
        strong_latch = False

        # Pending limit orders: (price, bar_placed) or None
        pending_long  = None
        pending_short = None

        warmup = max(self.ATR_PERIOD, self.ST_ATR_PERIOD, self.ADX_PERIOD) + self.ADX_SMOOTHING

        for bar in range(warmup, n):
            dd   = dif_v[bar]
            atr_ = atr_v[bar]

            if np.isnan(dd) or np.isnan(atr_):
                continue

            # ------------------------------------------------------------------
            # 1. TAKE-PROFIT
            # ------------------------------------------------------------------
            if pos != 0:
                tp_hit = (pos == 1 and h[bar] >= tp_p) or (pos == -1 and l[bar] <= tp_p)
                if tp_hit:
                    exit_p = tp_p
                    ret = self._ret(pos, entry_p, exit_p)
                    trades.append(self._trade(idx[entry_bar], idx[bar],
                                              entry_p, exit_p, ret, pos, 'tp'))
                    pos = 0
                    continue

            # ------------------------------------------------------------------
            # 2. ATR-BASED STOP LOSS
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
            # 3. MAX HOLD
            # ------------------------------------------------------------------
            if pos != 0 and (bar - entry_bar) >= self.MAX_HOLD:
                exit_p = c[bar]
                ret = self._ret(pos, entry_p, exit_p)
                trades.append(self._trade(idx[entry_bar], idx[bar],
                                          entry_p, exit_p, ret, pos, 'expire'))
                pos = 0

            # ------------------------------------------------------------------
            # 4. DETECT STRONG TREND LATCH
            # ------------------------------------------------------------------
            if abs(dd) > self.STRONG_THRESH:
                strong_latch = True

            # ------------------------------------------------------------------
            # 5. SUPERTREND FLIP → place limit order (if latch set AND
            #    flip direction aligns with SMA200 macro trend)
            # ------------------------------------------------------------------
            if strong_latch and bar > 0 and dir_v[bar] != dir_v[bar - 1]:
                flip_close = c[bar]
                sma_ = sma_v[bar]
                strong_latch = False   # consume latch

                if dir_v[bar] == 1:   # bearish→bullish: LONG if above SMA200
                    if not np.isnan(sma_) and flip_close > sma_:
                        long_price = flip_close - atr_ * self.ATR_MULT
                        pending_long = (long_price, bar)
                        pending_short = None   # cancel conflicting order

                else:                  # bullish→bearish: SHORT if below SMA200
                    if not np.isnan(sma_) and flip_close < sma_:
                        short_price = flip_close + atr_ * self.ATR_MULT
                        pending_short = (short_price, bar)
                        pending_long = None    # cancel conflicting order

            # ------------------------------------------------------------------
            # 6. EXPIRE STALE PENDING ORDERS
            # ------------------------------------------------------------------
            if pending_long is not None:
                _, placed_bar = pending_long
                if (bar - placed_bar) > self.ORDER_EXPIRY:
                    pending_long = None
                    strong_latch = True   # re-arm: trend may still be valid

            if pending_short is not None:
                _, placed_bar = pending_short
                if (bar - placed_bar) > self.ORDER_EXPIRY:
                    pending_short = None
                    strong_latch = True   # re-arm: trend may still be valid

            # ------------------------------------------------------------------
            # 7. CHECK LIMIT FILLS
            # ------------------------------------------------------------------
            if pending_long is not None:
                long_price, _ = pending_long
                if l[bar] <= long_price:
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
                        tp_p      = fill_p + self.TP_MULT * atr_
                    pending_long = None

            if pending_short is not None:
                short_price, _ = pending_short
                if h[bar] >= short_price:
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
                        tp_p      = fill_p - self.TP_MULT * atr_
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
