"""
SupertrendVol5 — pure baseline v23 (confirmed best ST configuration).

All ST volume rule variants (adaptive TP in V1, OBV exit in V2) hurt or
were neutral. The ST edge is purely the flip + SMA200 regime signal.
This is the definitive baseline ST for the V5 combined system.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

import numpy as np
import pandas as pd
from shared.indicators import supertrend as _calc_st, sma as _calc_sma, atr as _calc_atr


class SupertrendVol5:
    """v23 baseline — confirmed as optimal ST for volume research series."""

    ATR_PERIOD       = 77
    MULTIPLIER       = 2.5
    SMA_PERIOD       = 200
    HALF_TP_ATR_MULT = 2.9

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        close = df['close']
        high  = df['high']
        low   = df['low']

        sma200   = _calc_sma(close, self.SMA_PERIOD).values
        _, dir_s = _calc_st(high, low, close, self.ATR_PERIOD, self.MULTIPLIER)
        atr_s    = _calc_atr(high, low, close, self.ATR_PERIOD)

        dir_v  = dir_s.values
        atr_v  = atr_s.values
        h      = high.values
        c      = close.values
        idx    = df.index
        n      = len(df)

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

            if pos == 1 and not half_taken:
                tp_level = entry_price + self.HALF_TP_ATR_MULT * atr_at_entry
                if h[bar] >= tp_level:
                    half_taken    = True
                    half_tp_price = tp_level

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
