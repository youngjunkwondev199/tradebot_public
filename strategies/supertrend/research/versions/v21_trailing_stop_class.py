"""
SuperTrend v21 — class-based version, safe to import for validation.

Hypothesis: Once 3 TPs are hit, trail the remaining 25% at 1×ATR below the
highest high seen since TP3 fired. This captures more upside from the longest
trends while providing a tighter exit than waiting for a full bear flip.

Base: SupertrendV18 (SMA200 regime gate, quad TP 25/25/25/25, longs only)
New:  Trailing stop activated on the final leg after TP3 fires.

NO module-level execution — safe to import for validation.
Promoted to strategy.py only after OOS validation passes.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))  # project root

import numpy as np
import pandas as pd
from strategies.supertrend.strategy import SupertrendV18


class SupertrendV21(SupertrendV18):
    """
    v21 — v18 base + trailing stop on final 25% leg.

    After TP3 fires the remaining position trails at TRAIL_ATR_MULT×ATR
    below the highest high seen since TP3. Exit triggers when low crosses
    below the trail stop. The bear-flip exit still terminates the trade if
    it arrives before the trail stop is hit.
    """

    TRAIL_ATR_MULT = 1.0

    def _calc_atr(self, high: np.ndarray, low: np.ndarray,
                  close: np.ndarray, period: int) -> np.ndarray:
        """Wilder RMA ATR — same formula as the research script."""
        n = len(close)
        tr = np.empty(n)
        tr[0] = high[0] - low[0]
        for i in range(1, n):
            tr[i] = max(
                high[i] - low[i],
                abs(high[i] - close[i - 1]),
                abs(low[i]  - close[i - 1]),
            )
        atr = np.empty(n)
        atr[0] = tr[0]
        for i in range(1, n):
            atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period
        return atr

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        legs   = self.LEGS        # (0.25, 0.25, 0.25, 0.25)
        n_legs = len(legs)

        # Build cumulative position levels: [1.0, 0.75, 0.50, 0.25]
        pos_levels = [1.0]
        cum = 0.0
        for leg in legs[:-1]:
            cum += leg
            pos_levels.append(round(1.0 - cum, 10))

        def combined_pnl(entry, tp_prices, exit_p):
            total     = 0.0
            remaining = 1.0
            for price, leg_frac in zip(tp_prices, legs[:-1]):
                if price is None:
                    break
                total     += leg_frac * (price - entry) / entry
                remaining -= leg_frac
            total += remaining * (exit_p - entry) / entry
            return total

        close = df['close'].values.astype(np.float64)
        high  = df['high'].values.astype(np.float64)
        low   = df['low'].values.astype(np.float64)
        index = df.index
        n     = len(df)

        atr_arr    = self._calc_atr(high, low, close, self.ATR_PERIOD)
        sma_arrays = self._build_sma_arrays(close, n)
        trend_arr, dir_arr = self._calc_supertrend(
            high, low, close, self.ATR_PERIOD, self.MULTIPLIER
        )

        f_bull = np.zeros(n, dtype=bool)
        f_bear = np.zeros(n, dtype=bool)
        for i in range(1, n):
            if   dir_arr[i] == 1  and dir_arr[i - 1] == -1: f_bull[i] = True
            elif dir_arr[i] == -1 and dir_arr[i - 1] ==  1: f_bear[i] = True

        fl_y = []; fl_type = []; fl_start = []
        pos         = 0.0
        entry_price = 0.0
        entry_bar   = -1
        tp_prices   = [None] * (n_legs - 1)
        trail_high  = None
        trades      = []
        final_level = pos_levels[-1]   # 0.25 — final leg threshold

        for bar in range(n):
            if f_bull[bar]: fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
            if f_bear[bar]: fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)

            # ------------------------------------------------------------------
            # Trailing stop — active only on final leg after TP3
            # ------------------------------------------------------------------
            if pos > 0 and abs(pos - final_level) < 1e-9 and trail_high is not None:
                trail_high = max(trail_high, high[bar])
                trail_stop = trail_high - self.TRAIL_ATR_MULT * atr_arr[bar]
                if low[bar] <= trail_stop:
                    trades.append(dict(
                        entry_bar=entry_bar,   exit_bar=bar,
                        entry_price=entry_price, exit_price=trail_stop,
                        pnl=combined_pnl(entry_price, tp_prices, trail_stop),
                        reason='trail',
                    ))
                    pos = 0.0; tp_prices = [None] * (n_legs - 1); trail_high = None
                    continue   # no new entry on same bar as trail exit

            # ------------------------------------------------------------------
            # TP scan
            # ------------------------------------------------------------------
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
                for k, level in enumerate(pos_levels):
                    if abs(pos - level) < 1e-9:
                        if k < n_legs - 1:
                            tp_prices[k] = tp_price
                            pos = pos_levels[k + 1]
                            if k == n_legs - 2:        # TP3 just hit → activate trail
                                trail_high = high[bar]
                        else:
                            trades.append(dict(
                                entry_bar=entry_bar,   exit_bar=bar,
                                entry_price=entry_price, exit_price=tp_price,
                                pnl=combined_pnl(entry_price, tp_prices, tp_price),
                                reason=f'tp{n_legs}',
                            ))
                            pos = 0.0; tp_prices = [None] * (n_legs - 1); trail_high = None
                        break

            # ------------------------------------------------------------------
            # Entry / bear-flip exit
            # ------------------------------------------------------------------
            if f_bull[bar] and pos == 0.0:
                if self._entry_filter(bar, close, sma_arrays):
                    pos = pos_levels[0]; entry_price = close[bar]; entry_bar = bar
            elif f_bear[bar] and pos > 0:
                exit_p = close[bar]
                n_hit  = sum(1 for p in tp_prices if p is not None)
                reason = 'flip' if n_hit == 0 else f'flip_p{n_hit}'
                trades.append(dict(
                    entry_bar=entry_bar,   exit_bar=bar,
                    entry_price=entry_price, exit_price=exit_p,
                    pnl=combined_pnl(entry_price, tp_prices, exit_p),
                    reason=reason,
                ))
                pos = 0.0; tp_prices = [None] * (n_legs - 1); trail_high = None

        # Close any open position at last bar
        if pos > 0:
            trades.append(dict(
                entry_bar=entry_bar,   exit_bar=n - 1,
                entry_price=entry_price, exit_price=close[-1],
                pnl=combined_pnl(entry_price, tp_prices, close[-1]),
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
