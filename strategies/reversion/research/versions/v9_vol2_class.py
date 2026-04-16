"""
ReversionVol2 — v9 base + quiet-flip order filter.

Changes from v9 baseline:
  - Latch trigger reverts to baseline (no volume gate on latch)
  - At the ST-flip / limit-order placement step, only place the order
    if relative volume on the flip bar is BELOW average (rel_vol < 1.0).
    Rationale: a low-volume ST flip after a strong trend signals exhaustion
    of the trend — better reversion setup. A high-volume flip may be a
    genuine reversal with momentum, not suited for a mean-reversion pullback entry.

Everything else unchanged from v9.
"""

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from shared.indicators import atr as calc_atr, supertrend as calc_supertrend, adx as calc_adx
from shared.indicators import relative_volume


class ReversionVol2:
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

    # Volume filter: only place limit order when flip-bar rel_vol < this
    FLIP_VOL_THRESH = 1.0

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

        c        = close.values
        h        = high.values
        l        = low.values
        atr_v    = atr_s.values
        dir_v    = direction.values
        dif_v    = di_diff.values
        rv_v     = rel_vol_s.values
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

            # 5. LATCH — baseline (no volume filter)
            if abs(dd) > self.STRONG_THRESH:
                strong_latch = True

            # 6. SUPERTREND FLIP -> place limit order (only if flip-bar volume is quiet)
            if strong_latch and bar > 0 and dir_v[bar] != dir_v[bar - 1]:
                flip_close = c[bar]
                rv = rv_v[bar]
                # Only place order if flip happened on quiet volume (exhaustion signal)
                if not np.isnan(rv) and rv < self.FLIP_VOL_THRESH:
                    strong_latch = False
                    if dir_v[bar] == 1:
                        pending_long  = (flip_close - atr_ * self.ATR_MULT, bar)
                        pending_short = None
                    else:
                        pending_short = (flip_close + atr_ * self.ATR_MULT, bar)
                        pending_long  = None
                else:
                    # High-volume flip: skip order, but reset latch so next setup is fresh
                    strong_latch = False

            # 7. EXPIRE STALE ORDERS
            if pending_long is not None and (bar - pending_long[1]) > self.ORDER_EXPIRY:
                pending_long = None; strong_latch = True
            if pending_short is not None and (bar - pending_short[1]) > self.ORDER_EXPIRY:
                pending_short = None; strong_latch = True

            # 8. LIMIT FILLS
            if pending_long is not None:
                long_price, _ = pending_long
                if l[bar] <= long_price:
                    if pos == -1:
                        ret = self._ret(-1, entry_p, long_price)
                        trades.append(self._trade(idx[entry_bar], idx[bar],
                                                  entry_p, long_price, ret, -1, 'reverse'))
                        pos = 0; be_active = False
                    if pos == 0:
                        pos = 1; entry_bar = bar; entry_p = long_price
                        entry_atr = atr_
                        sl_p = long_price - self.SL_MULT * atr_
                        tp_p = long_price + self.TP_MULT * atr_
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
                        pos = -1; entry_bar = bar; entry_p = short_price
                        entry_atr = atr_
                        sl_p = short_price + self.SL_MULT * atr_
                        tp_p = short_price - self.TP_MULT * atr_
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
