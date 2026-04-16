"""
ReversionVol4 — v9 base + one-sided quiet-TP + VWAP-guided TP.

Changes from v9 baseline:
  V3 finding: the two-sided TP (quiet→2.5, noisy→1.5) hurt BTC/ETH because
  tighter TP cut winners on high-volume entries. This version removes the
  tightening and adds VWAP guidance.

  Two additive changes:
  1. Quiet-entry extended TP (one-sided from V3):
       rel_vol at fill < 0.8  →  TP_MULT += 0.5  (quiet fill → more room to run)
       Otherwise              →  baseline 2.0 (no tightening)

  2. VWAP-guided TP extension:
       Long entries below VWAP  →  TP_MULT += 0.3  (extra room toward VWAP mean)
       Short entries above VWAP →  TP_MULT += 0.3  (extra room toward VWAP mean)
       Entries on wrong side of VWAP → TP_MULT unchanged (reverting against VWAP, riskier)

  Both adjustments stack: a quiet long entry below VWAP → TP_MULT = 2.0 + 0.5 + 0.3 = 2.8
  A noisy long entry above VWAP → TP_MULT = 2.0 (no adjustment)
"""

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from shared.indicators import atr as calc_atr, supertrend as calc_supertrend, adx as calc_adx
from shared.indicators import relative_volume, vwap as calc_vwap


class ReversionVol4:
    STRONG_THRESH  = 10
    ATR_MULT       = 1.5
    SL_MULT        = 3.0
    TP_MULT        = 2.0
    BREAKEVEN_MULT = 1.0
    ORDER_EXPIRY   = 5
    ATR_PERIOD     = 50
    ST_ATR_PERIOD  = 50
    ST_MULTIPLIER  = 2.5
    ADX_PERIOD     = 50
    ADX_SMOOTHING  = 14
    MAX_HOLD       = 111

    QUIET_VOL_THRESH   = 0.8   # rel_vol below this → add 0.5 to TP
    VWAP_TP_BONUS      = 0.3   # add this when entry is on correct side of VWAP
    QUIET_TP_BONUS     = 0.5   # add this on quiet fills

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        high  = df['high']
        low   = df['low']
        close = df['close']

        atr_s               = calc_atr(high, low, close, self.ATR_PERIOD)
        _st_line, direction = calc_supertrend(high, low, close,
                                              self.ST_ATR_PERIOD, self.ST_MULTIPLIER)
        _plus, _minus, _adx, di_diff = calc_adx(high, low, close,
                                                 self.ADX_PERIOD, self.ADX_SMOOTHING)
        rel_vol_s = relative_volume(df['volume'], 20)
        vwap_s    = calc_vwap(high, low, close, df['volume'], 20)

        c        = close.values
        h        = high.values
        l        = low.values
        atr_v    = atr_s.values
        dir_v    = direction.values
        dif_v    = di_diff.values
        rv_v     = rel_vol_s.values
        vwap_v   = vwap_s.values
        idx      = df.index
        n        = len(df)

        trades = []

        pos           = 0
        entry_bar     = -1
        entry_p       = 0.0
        entry_atr     = 0.0
        sl_p          = 0.0
        tp_p          = 0.0
        be_active     = False
        strong_latch  = False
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

            # 2. STOP LOSS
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

            # 4. BREAKEVEN ACTIVATION
            if pos != 0 and not be_active:
                be_thresh = self.BREAKEVEN_MULT * entry_atr
                if (pos == 1 and h[bar] >= entry_p + be_thresh) or \
                   (pos == -1 and l[bar] <= entry_p - be_thresh):
                    sl_p = entry_p
                    be_active = True

            # 5. LATCH — baseline
            if abs(dd) > self.STRONG_THRESH:
                strong_latch = True

            # 6. SUPERTREND FLIP -> place limit order (baseline, no volume filter)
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

            # 8. LIMIT FILLS — with stacked volume + VWAP TP adjustment
            if pending_long is not None:
                long_price, _ = pending_long
                if l[bar] <= long_price:
                    if pos == -1:
                        ret = self._ret(-1, entry_p, long_price)
                        trades.append(self._trade(idx[entry_bar], idx[bar],
                                                  entry_p, long_price, ret, -1, 'reverse'))
                        pos = 0; be_active = False
                    if pos == 0:
                        tp_mult = self._calc_tp(rv_v[bar], vwap_v[bar], long_price, side=1)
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
                        tp_mult = self._calc_tp(rv_v[bar], vwap_v[bar], short_price, side=-1)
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

    def _calc_tp(self, rv: float, vwap_val: float, fill_price: float, side: int) -> float:
        """
        Compute adaptive TP multiplier.
        side: 1 = long, -1 = short
        """
        tp = self.TP_MULT

        # Quiet entry bonus: add 0.5 on low-volume fills
        if not np.isnan(rv) and rv < self.QUIET_VOL_THRESH:
            tp += self.QUIET_TP_BONUS

        # VWAP bonus: add 0.3 when entry is on the "correct" side of VWAP
        # (long below VWAP = discount zone; short above VWAP = premium zone)
        if not np.isnan(vwap_val):
            if side == 1 and fill_price < vwap_val:
                tp += self.VWAP_TP_BONUS
            elif side == -1 and fill_price > vwap_val:
                tp += self.VWAP_TP_BONUS

        return tp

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
