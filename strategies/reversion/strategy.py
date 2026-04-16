"""
Reversion strategy — production strategy.

Status: v9vol5 VALIDATED and PROMOTED (2026-04-16)
  Walk-Forward OOS PASS: ETH Sharpe=6.015, MaxDD=7.02%, n=44, WFE=1.154
  Multi-Asset PASS: 4/4 assets (ETH, BTC, SOL, UNI)
  Combined system improvement vs v9: +2.9% avg Sharpe (BTC +9.0%, ETH +1.7%, UNI +3.0%)

  Change from v9: VWAP(50)-guided TP extension at fill time
    Long entry below VWAP(50)  → TP_MULT = 2.3  (discount zone, extra room to VWAP mean)
    Short entry above VWAP(50) → TP_MULT = 2.3  (premium zone, extra room to VWAP mean)
    Otherwise                  → TP_MULT = 2.0  (baseline unchanged)
  No entry filters, no latch changes — all other parameters identical to v9.

Source: research/versions/v9_vol5_class.py — ReversionVol5
Prior: research/versions/v9_class.py — ReversionV9
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from shared.indicators import atr as calc_atr, supertrend as calc_supertrend, adx as calc_adx
from shared.indicators import vwap as calc_vwap


class ReversionV9:
    """
    DI + Supertrend mean reversion strategy (v9vol5) — PRODUCTION.

    Signal:
      1. Latch when |di_diff| > STRONG_THRESH (strong directional trend)
      2. On supertrend flip while latch is set, place limit order ATR_MULT×ATR
         inside the flip price (pullback entry)
      3. Order expires after ORDER_EXPIRY bars; latch re-arms on expiry

    Exit:
      - TP at TP_MULT×ATR from entry (2.3× when entry aligns with VWAP, else 2.0×)
      - SL at SL_MULT×ATR from entry (moves to entry after BREAKEVEN_MULT×ATR gain)
      - MAX_HOLD bars expiry

    VWAP rule (v9vol5 addition):
      - Long fill below VWAP(50)  → TP_MULT = 2.3
      - Short fill above VWAP(50) → TP_MULT = 2.3
      - Otherwise                 → TP_MULT = 2.0
    """

    STRONG_THRESH  = 10
    ATR_MULT       = 1.5
    SL_MULT        = 3.0
    TP_MULT        = 2.0    # baseline; overridden by VWAP rule at fill
    TP_VWAP_BONUS  = 0.3    # added when fill is on correct side of VWAP(50)
    BREAKEVEN_MULT = 1.0
    ORDER_EXPIRY   = 5
    ATR_PERIOD     = 50
    ST_ATR_PERIOD  = 50
    ST_MULTIPLIER  = 2.5
    ADX_PERIOD     = 50
    ADX_SMOOTHING  = 14
    MAX_HOLD       = 111
    VWAP_PERIOD    = 50     # 50 × 4h ≈ 8.3 days rolling mean

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        high  = df['high']
        low   = df['low']
        close = df['close']

        atr_s               = calc_atr(high, low, close, self.ATR_PERIOD)
        _st_line, direction = calc_supertrend(high, low, close,
                                              self.ST_ATR_PERIOD, self.ST_MULTIPLIER)
        _plus, _minus, _adx, di_diff = calc_adx(high, low, close,
                                                 self.ADX_PERIOD, self.ADX_SMOOTHING)
        vwap_s = calc_vwap(high, low, close, df['volume'], self.VWAP_PERIOD)

        c      = close.values
        h      = high.values
        l      = low.values
        atr_v  = atr_s.values
        dir_v  = direction.values
        dif_v  = di_diff.values
        vwap_v = vwap_s.values
        idx    = df.index
        n      = len(df)

        trades = []

        pos          = 0
        entry_bar    = -1
        entry_p      = 0.0
        entry_atr    = 0.0
        sl_p         = 0.0
        tp_p         = 0.0
        be_active    = False
        strong_latch = False
        pending_long  = None
        pending_short = None

        warmup = max(self.ATR_PERIOD, self.ST_ATR_PERIOD, self.ADX_PERIOD) + self.ADX_SMOOTHING

        for bar in range(warmup, n):
            dd   = dif_v[bar]
            atr_ = atr_v[bar]

            if np.isnan(dd) or np.isnan(atr_):
                continue

            # 1. TAKE-PROFIT
            if pos != 0:
                tp_hit = (pos == 1 and h[bar] >= tp_p) or (pos == -1 and l[bar] <= tp_p)
                if tp_hit:
                    ret = self._ret(pos, entry_p, tp_p)
                    trades.append(self._trade(idx[entry_bar], idx[bar],
                                              entry_p, tp_p, ret, pos, 'tp'))
                    pos = 0; be_active = False
                    continue

            # 2. STOP LOSS (or breakeven SL)
            if pos != 0:
                sl_hit = (pos == 1 and l[bar] <= sl_p) or (pos == -1 and h[bar] >= sl_p)
                if sl_hit:
                    ret = self._ret(pos, entry_p, sl_p)
                    reason = 'be' if be_active else 'sl'
                    trades.append(self._trade(idx[entry_bar], idx[bar],
                                              entry_p, sl_p, ret, pos, reason))
                    pos = 0; be_active = False

            # 3. MAX HOLD
            if pos != 0 and (bar - entry_bar) >= self.MAX_HOLD:
                ret = self._ret(pos, entry_p, c[bar])
                trades.append(self._trade(idx[entry_bar], idx[bar],
                                          entry_p, c[bar], ret, pos, 'expire'))
                pos = 0; be_active = False

            # 4. BREAKEVEN ACTIVATION (end-of-bar; applies next bar)
            if pos != 0 and not be_active:
                be_thresh = self.BREAKEVEN_MULT * entry_atr
                if (pos == 1 and h[bar] >= entry_p + be_thresh) or \
                   (pos == -1 and l[bar] <= entry_p - be_thresh):
                    sl_p = entry_p
                    be_active = True

            # 5. LATCH
            if abs(dd) > self.STRONG_THRESH:
                strong_latch = True

            # 6. SUPERTREND FLIP → place limit order
            if strong_latch and bar > 0 and dir_v[bar] != dir_v[bar - 1]:
                flip_close = c[bar]
                strong_latch = False
                if dir_v[bar] == 1:
                    pending_long  = (flip_close - atr_ * self.ATR_MULT, bar)
                    pending_short = None
                else:
                    pending_short = (flip_close + atr_ * self.ATR_MULT, bar)
                    pending_long  = None

            # 7. EXPIRE STALE ORDERS
            if pending_long is not None and (bar - pending_long[1]) > self.ORDER_EXPIRY:
                pending_long = None; strong_latch = True
            if pending_short is not None and (bar - pending_short[1]) > self.ORDER_EXPIRY:
                pending_short = None; strong_latch = True

            # 8. LIMIT FILLS — VWAP-guided TP at fill bar
            if pending_long is not None:
                long_price, _ = pending_long
                if l[bar] <= long_price:
                    if pos == -1:
                        ret = self._ret(-1, entry_p, long_price)
                        trades.append(self._trade(idx[entry_bar], idx[bar],
                                                  entry_p, long_price, ret, -1, 'reverse'))
                        pos = 0; be_active = False
                    if pos == 0:
                        vwap_val = vwap_v[bar]
                        tp_mult = self.TP_MULT
                        if not np.isnan(vwap_val) and long_price < vwap_val:
                            tp_mult += self.TP_VWAP_BONUS
                        pos = 1; entry_bar = bar; entry_p = long_price
                        entry_atr = atr_
                        sl_p = long_price - self.SL_MULT * atr_
                        tp_p = long_price + tp_mult * atr_
                        be_active = False
                    pending_long = None

            if pending_short is not None:
                short_price, _ = pending_short
                if h[bar] >= short_price:
                    if pos == 1:
                        ret = self._ret(1, entry_p, short_price)
                        trades.append(self._trade(idx[entry_bar], idx[bar],
                                                  entry_p, short_price, ret, 1, 'reverse'))
                        pos = 0; be_active = False
                    if pos == 0:
                        vwap_val = vwap_v[bar]
                        tp_mult = self.TP_MULT
                        if not np.isnan(vwap_val) and short_price > vwap_val:
                            tp_mult += self.TP_VWAP_BONUS
                        pos = -1; entry_bar = bar; entry_p = short_price
                        entry_atr = atr_
                        sl_p = short_price + self.SL_MULT * atr_
                        tp_p = short_price - tp_mult * atr_
                        be_active = False
                    pending_short = None

        if not trades:
            return pd.DataFrame(columns=[
                'entry_date', 'exit_date', 'entry_price', 'exit_price',
                'return_pct', 'side', 'reason',
            ])
        return pd.DataFrame(trades)

    @staticmethod
    def _ret(pos, entry_p, exit_p):
        if pos == 1:
            return (exit_p - entry_p) / entry_p * 100.0
        return (entry_p - exit_p) / entry_p * 100.0

    @staticmethod
    def _trade(entry_date, exit_date, entry_p, exit_p, ret, pos, reason):
        return dict(
            entry_date=entry_date,
            exit_date=exit_date,
            entry_price=entry_p,
            exit_price=exit_p,
            return_pct=ret,
            side='long' if pos == 1 else 'short',
            reason=reason,
        )
