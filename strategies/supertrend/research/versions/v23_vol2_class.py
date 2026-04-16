"""
SupertrendVol2 — v23 base + OBV-divergence exit on second leg.

Changes from v23 baseline:
  - Half-TP remains at 2.9 (revert adaptive TP from V1 — it hurt)
  - After half-TP taken (second leg), if 5-bar OBV slope turns negative
    (OBV[bar] < OBV[bar-5]) → exit remaining position immediately at close.
    Rationale: declining volume in second leg = buyer exhaustion; exit
    before ST flip to lock in gains.

Entry logic unchanged (no volume filter on entries).
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

import numpy as np
import pandas as pd
from shared.indicators import supertrend as _calc_st, sma as _calc_sma, atr as _calc_atr
from shared.indicators import obv as _calc_obv


class SupertrendVol2:
    """v23 + OBV-slope early exit on second leg."""

    ATR_PERIOD       = 77
    MULTIPLIER       = 2.5
    SMA_PERIOD       = 200
    HALF_TP_ATR_MULT = 2.9   # baseline (no adaptive TP)
    OBV_LOOKBACK     = 5     # bars for OBV slope

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        close = df['close']
        high  = df['high']
        low   = df['low']

        sma200   = _calc_sma(close, self.SMA_PERIOD).values
        _, dir_s = _calc_st(high, low, close, self.ATR_PERIOD, self.MULTIPLIER)
        atr_s    = _calc_atr(high, low, close, self.ATR_PERIOD)
        obv_s    = _calc_obv(close, df['volume'])

        dir_v  = dir_s.values
        atr_v  = atr_s.values
        obv_v  = obv_s.values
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

            # --- half-TP check ---
            if pos == 1 and not half_taken:
                tp_level = entry_price + self.HALF_TP_ATR_MULT * atr_at_entry
                if h[bar] >= tp_level:
                    half_taken    = True
                    half_tp_price = tp_level

            # --- OBV divergence exit on second leg ---
            if pos == 1 and half_taken and bar >= self.OBV_LOOKBACK:
                obv_slope = obv_v[bar] - obv_v[bar - self.OBV_LOOKBACK]
                if obv_slope < 0:
                    exit_price = c[bar]
                    pnl = (0.5 * (half_tp_price - entry_price) +
                           0.5 * (exit_price    - entry_price)) / entry_price * 100.0
                    trades.append(dict(
                        entry_date=idx[entry_bar], exit_date=idx[bar],
                        entry_price=entry_price,   exit_price=exit_price,
                        return_pct=pnl, side='long', reason='obv_exit',
                    ))
                    pos = 0; half_taken = False
                    continue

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
