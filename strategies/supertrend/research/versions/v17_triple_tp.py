#!/usr/bin/env python3
"""
SuperTrend Flip Lines — v17: v14 base + Triple TP (33/33/34 scale-out)
Hypothesis: v14 takes 50% at the first TP and lets 50% run to a second TP
or flip. Many of those second-half trades likely have a third bear-flip line
higher up. Taking another 33% off at the second TP while letting the final
34% run should increase avg win further on strong breakout moves without
changing entry logic at all.

Implementation:
- pos states: 1.0=full, 0.67=after 1st partial, 0.34=after 2nd partial
- On 1st TP hit: close 33%, pos→0.67, record partial_tp1
- On 2nd TP hit: close 33%, pos→0.34, record partial_tp2
- On 3rd TP hit: close remaining 34%, record trade
- On bear flip with partial pos: close remainder at flip close
- PnL always = weighted avg of each leg's return from entry
"""

import numpy as np
import pandas as pd

# ── Config ──────────────────────────────────────────────────────────────────
ATR_PERIOD  = 10
MULTIPLIER  = 2.5
MAX_BARS    = 400
INITIAL_EQ  = 10_000
SMA_PERIOD  = 200

DATA_PATH   = '../backtest/data/raw/1h/ETHUSDT_ohlcv.csv'

# Fraction taken at each TP (last leg gets remainder to avoid float drift)
LEG1 = 1/3
LEG2 = 1/3
LEG3 = 1 - LEG1 - LEG2   # ~0.3333...

# ── Data ────────────────────────────────────────────────────────────────────
df = pd.read_csv(DATA_PATH)
df.columns = df.columns.str.lower()
df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
df.sort_values('timestamp', inplace=True)
df.reset_index(drop=True, inplace=True)

close = df['close'].values.astype(np.float64)
high  = df['high'].values.astype(np.float64)
low   = df['low'].values.astype(np.float64)
n     = len(df)

# 200-bar SMA
sma200 = np.full(n, np.nan)
for i in range(SMA_PERIOD - 1, n):
    sma200[i] = close[i - SMA_PERIOD + 1: i + 1].mean()

# ── SuperTrend ───────────────────────────────────────────────────────────────
def calc_supertrend(high, low, close, period=10, mult=3.0):
    n = len(close)
    tr = np.empty(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i] - low[i],
                    abs(high[i] - close[i-1]),
                    abs(low[i]  - close[i-1]))
    atr = np.empty(n)
    atr[0] = tr[0]
    for i in range(1, n):
        atr[i] = (atr[i-1] * (period - 1) + tr[i]) / period

    hl2 = (high + low) / 2.0
    fu        = np.empty(n)
    fl        = np.empty(n)
    trend     = np.empty(n)
    direction = np.empty(n, dtype=np.int8)

    fu[0] = hl2[0] + mult * atr[0]
    fl[0] = hl2[0] - mult * atr[0]
    direction[0] = 1
    trend[0]     = fl[0]

    for i in range(1, n):
        bu = hl2[i] + mult * atr[i]
        bl = hl2[i] - mult * atr[i]
        fu[i] = bu if (bu < fu[i-1] or close[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = bl if (bl > fl[i-1] or close[i-1] < fl[i-1]) else fl[i-1]

        if direction[i-1] == 1:
            if close[i] < fl[i]:
                direction[i] = -1
                trend[i]     = fu[i]
            else:
                direction[i] = 1
                trend[i]     = fl[i]
        else:
            if close[i] > fu[i]:
                direction[i] = 1
                trend[i]     = fl[i]
            else:
                direction[i] = -1
                trend[i]     = fu[i]

    return trend, direction

trend_arr, dir_arr = calc_supertrend(high, low, close, ATR_PERIOD, MULTIPLIER)

f_bull = np.zeros(n, dtype=bool)
f_bear = np.zeros(n, dtype=bool)
for i in range(1, n):
    if dir_arr[i] == 1 and dir_arr[i-1] == -1:
        f_bull[i] = True
    elif dir_arr[i] == -1 and dir_arr[i-1] == 1:
        f_bear[i] = True

flip_count = f_bull.sum() + f_bear.sum()

# ── Backtest ─────────────────────────────────────────────────────────────────
fl_y     = []
fl_type  = []
fl_start = []

# pos: 0=flat, 1.0=full, 0.67≈after leg1, 0.34≈after leg2
pos         = 0.0
entry_price = 0.0
entry_bar   = -1
partial_tp1 = None   # price of 1st partial exit
partial_tp2 = None   # price of 2nd partial exit
trades      = []

def make_trade(entry_bar, exit_bar, entry, tp1, tp2, tp3, reason):
    """Compute combined PnL based on how many legs were filled."""
    if tp1 is None:
        # No partial TP — full flip exit
        pnl = (tp3 - entry) / entry
    elif tp2 is None:
        # One partial TP, then flip
        pnl = LEG1 * (tp1 - entry) / entry + (1 - LEG1) * (tp3 - entry) / entry
    elif tp3 is None:
        raise ValueError("tp3 cannot be None when tp2 is set")
    else:
        # All three legs filled
        pnl = (LEG1 * (tp1 - entry) / entry +
               LEG2 * (tp2 - entry) / entry +
               LEG3 * (tp3 - entry) / entry)
    return dict(
        entry_bar=entry_bar, exit_bar=exit_bar,
        direction=1, entry=entry,
        exit_tp1=tp1, exit_tp2=tp2, exit_tp3=tp3,
        reason=reason, pnl=pnl
    )

for bar in range(n):

    if f_bull[bar]:
        fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
    if f_bear[bar]:
        fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)

    # Scan flip lines for TP hits (find lowest bear-flip above entry)
    tp_price = None
    i = len(fl_y) - 1
    while i >= 0:
        y   = fl_y[i]
        typ = fl_type[i]
        st  = fl_start[i]

        hit  = (typ ==  1 and low[bar]  <= y) or \
               (typ == -1 and high[bar] >= y)
        aged = (bar - st) >= MAX_BARS

        if hit and pos > 0:
            if typ == -1 and y > entry_price:
                if tp_price is None or y < tp_price:
                    tp_price = y

        if hit or aged:
            del fl_y[i]; del fl_type[i]; del fl_start[i]

        i -= 1

    # Process TP hit for current leg
    if tp_price is not None:
        if pos == 1.0:
            # Leg 1: take 33%, let 67% run
            partial_tp1 = tp_price
            pos = 1.0 - LEG1   # ~0.6667
        elif abs(pos - (1.0 - LEG1)) < 1e-9:
            # Leg 2: take another 33%, let 34% run
            partial_tp2 = tp_price
            pos = pos - LEG2   # ~0.3333
        elif abs(pos - LEG3) < 1e-9:
            # Leg 3: close remaining 34%
            trades.append(make_trade(
                entry_bar, bar, entry_price,
                partial_tp1, partial_tp2, tp_price, 'tp3'
            ))
            pos = 0.0
            partial_tp1 = partial_tp2 = None

    sma_val = sma200[bar]

    if f_bull[bar] and pos == 0.0:
        if np.isnan(sma_val) or close[bar] > sma_val:
            pos = 1.0; entry_price = close[bar]; entry_bar = bar

    elif f_bear[bar] and pos > 0:
        exit_p = close[bar]
        if abs(pos - 1.0) < 1e-9:
            # No partial TP taken — full flip
            trades.append(make_trade(
                entry_bar, bar, entry_price,
                None, None, exit_p, 'flip'
            ))
        elif abs(pos - (1.0 - LEG1)) < 1e-9:
            # After leg 1, flip exits remaining 67%
            trades.append(make_trade(
                entry_bar, bar, entry_price,
                partial_tp1, None, exit_p, 'flip_partial1'
            ))
        else:
            # After leg 2, flip exits remaining 34%
            trades.append(make_trade(
                entry_bar, bar, entry_price,
                partial_tp1, partial_tp2, exit_p, 'flip_partial2'
            ))
        pos = 0.0
        partial_tp1 = partial_tp2 = None

# Close any open trade at end of data
if pos > 0:
    exit_p = close[-1]
    if abs(pos - 1.0) < 1e-9:
        trades.append(make_trade(entry_bar, n-1, entry_price, None, None, exit_p, 'end'))
    elif abs(pos - (1.0 - LEG1)) < 1e-9:
        trades.append(make_trade(entry_bar, n-1, entry_price, partial_tp1, None, exit_p, 'end'))
    else:
        trades.append(make_trade(entry_bar, n-1, entry_price, partial_tp1, partial_tp2, exit_p, 'end'))

# ── Metrics ──────────────────────────────────────────────────────────────────
res  = pd.DataFrame(trades)
pnls = res['pnl'].values

equity       = np.empty(len(pnls) + 1)
equity[0]    = INITIAL_EQ
for i, p in enumerate(pnls):
    equity[i+1] = equity[i] * (1.0 + p)

roll_max  = np.maximum.accumulate(equity)
drawdown  = (equity - roll_max) / roll_max
max_dd    = drawdown.min()

total_profit = equity[-1] - INITIAL_EQ
total_ret    = (equity[-1] / INITIAL_EQ - 1) * 100

wins     = int((pnls > 0).sum())
losses   = int((pnls <= 0).sum())
win_rate = wins / len(pnls) * 100
avg_win  = pnls[pnls > 0].mean() * 100 if wins else 0
avg_loss = pnls[pnls <= 0].mean() * 100 if losses else 0

years           = n / 8760
trades_per_year = len(pnls) / years
mean_r, std_r   = pnls.mean(), pnls.std(ddof=1)
sharpe          = (mean_r / std_r * np.sqrt(trades_per_year)) if std_r > 0 else 0.0

by_reason = res.groupby('reason')['pnl'].agg(count='count', avg=np.mean, total=np.sum)

tp3_mask       = res['reason'] == 'tp3'
flip_mask      = res['reason'] == 'flip'
fp1_mask       = res['reason'] == 'flip_partial1'
fp2_mask       = res['reason'] == 'flip_partial2'

# ── Report ───────────────────────────────────────────────────────────────────
print("=" * 70)
print("  SUPERTREND FLIP LINES  —  v17: v14 + Triple TP (33/33/34 scale-out)")
print("=" * 70)
print(f"  Bars          : {n:,}  ({years:.1f} yrs, 1h)")
print(f"  ST params     : ATR={ATR_PERIOD}, mult={MULTIPLIER}, max_bars={MAX_BARS}")
print(f"  SMA period    : {SMA_PERIOD}  |  flip signals: {flip_count}")
print(f"  TP legs       : {LEG1*100:.1f}% / {LEG2*100:.1f}% / {LEG3*100:.1f}%")
print("-" * 70)
print(f"  Total trades  : {len(pnls)}")
print(f"  Win rate      : {win_rate:.1f}%  ({wins}W / {losses}L)")
print(f"  Avg win       : {avg_win:+.2f}%")
print(f"  Avg loss      : {avg_loss:+.2f}%")
print(f"  Total profit  : ${total_profit:,.0f}  ({total_ret:+.1f}%)")
print(f"  Max drawdown  : {max_dd*100:.1f}%")
print(f"  Sharpe        : {sharpe:.2f}")
print("-" * 70)
print("  By exit reason:")
print(by_reason.to_string())
print("-" * 70)
print(f"  Full flips (no partial TP)     : {flip_mask.sum()}")
print(f"  After 1st partial → flip       : {fp1_mask.sum()}")
print(f"  After 2nd partial → flip       : {fp2_mask.sum()}")
print(f"  All 3 TPs hit (tp3)            : {tp3_mask.sum()}")
print("=" * 70)
print()
print("  ── Comparison ──────────────────────────────────────────────────")
print(f"  v10: 571 trades | 54.3% WR | +$138,060 (+1,381%) | MaxDD -32.5% | Sharpe 1.04")
print(f"  v14: 571 trades | 47.1% WR | +$235,382 (+2,354%) | MaxDD -30.2% | Sharpe 1.15")
print(f"  v17: {len(pnls)} trades | {win_rate:.1f}% WR | ${total_profit:+,.0f} ({total_ret:+.1f}%) | MaxDD {max_dd*100:.1f}% | Sharpe {sharpe:.2f}")
print("=" * 70)
