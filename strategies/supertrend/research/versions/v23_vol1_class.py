"""
SupertrendVol1 — v23 base + adaptive half-TP based on relative volume.

Change from v23:
  At entry bar, HALF_TP_ATR_MULT is chosen dynamically:
    rel_vol >= 1.5  -> 3.4  (high volume -> let winners run further)
    rel_vol <  0.8  -> 2.4  (low volume dry-up -> take profit sooner)
    else            -> 2.9  (baseline)

Entry logic unchanged (no volume filter on entries).
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

import numpy as np
import pandas as pd
from shared.indicators import supertrend as _calc_st, sma as _calc_sma, atr as _calc_atr
from shared.indicators import relative_volume


class SupertrendVol1:
    """v23 + adaptive half-TP via relative volume."""

    ATR_PERIOD       = 77
    MULTIPLIER       = 2.5
    SMA_PERIOD       = 200
    HALF_TP_ATR_MULT = 2.9  # baseline fallback

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        close = df['close']
        high  = df['high']
        low   = df['low']

        sma200    = _calc_sma(close, self.SMA_PERIOD).values
        _, dir_s  = _calc_st(high, low, close, self.ATR_PERIOD, self.MULTIPLIER)
        atr_s     = _calc_atr(high, low, close, self.ATR_PERIOD)
        rel_vol_s = relative_volume(df['volume'], 20)

        dir_v     = dir_s.values
        atr_v     = atr_s.values
        rel_vol_v = rel_vol_s.values
        h         = high.values
        c         = close.values
        idx       = df.index
        n         = len(df)

        pos              = 0
        entry_bar        = -1
        entry_price      = 0.0
        atr_at_entry     = 0.0
        half_taken       = False
        half_tp_price    = 0.0
        half_tp_mult     = self.HALF_TP_ATR_MULT  # per-trade dynamic value
        trades           = []

        for bar in range(1, n):
            bull_flip = dir_v[bar] ==  1 and dir_v[bar - 1] == -1
            bear_flip = dir_v[bar] == -1 and dir_v[bar - 1] ==  1

            # --- half-TP check ---
            if pos == 1 and not half_taken:
                tp_level = entry_price + half_tp_mult * atr_at_entry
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
                    rv = rel_vol_v[bar]
                    if not np.isnan(rv):
                        if rv >= 1.5:
                            half_tp_mult = 3.4
                        elif rv < 0.8:
                            half_tp_mult = 2.4
                        else:
                            half_tp_mult = 2.9
                    else:
                        half_tp_mult = self.HALF_TP_ATR_MULT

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
