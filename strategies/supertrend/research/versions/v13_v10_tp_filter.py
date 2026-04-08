#!/usr/bin/env python3
"""
SuperTrend Flip Lines — v13: v10 + TP target filter at entry
Hypothesis: v10 (SMA200+longs+mult2.5) hit +1380%. Can we further improve by
also requiring that a bear-flip line exists above the entry price when we enter?
In v10, 321/571 trades exit via flip (avg -0.81%). Those are the ones without a
reachable TP. Filtering them out should push win rate and total profit higher.
Key insight from v2: the filter broke v2 because it left positions open too long.
In v13 (longs only), we simply don't enter — we wait for the NEXT bull flip signal.
So there's no open position "stuck" accumulating losses.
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
    fu   = np.empty(n)
    fl   = np.empty(n)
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

# ── Backtest ─────────────────────────────────────────────────────────────────
fl_y     = []
fl_type  = []
fl_start = []

pos         = 0
entry_price = 0.0
entry_bar   = -1
trades      = []
skipped     = 0

for bar in range(n):

    if f_bull[bar]:
        fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
    if f_bear[bar]:
        fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)

    tp_price = None
    i = len(fl_y) - 1
    while i >= 0:
        y   = fl_y[i]
        typ = fl_type[i]
        st  = fl_start[i]

        hit  = (typ ==  1 and low[bar]  <= y) or \
               (typ == -1 and high[bar] >= y)
        aged = (bar - st) >= MAX_BARS

        if hit and pos == 1:
            if typ == -1 and y > entry_price:
                if tp_price is None or y < tp_price:
                    tp_price = y

        if hit or aged:
            del fl_y[i]; del fl_type[i]; del fl_start[i]

        i -= 1

    if tp_price is not None:
        pnl = (tp_price - entry_price) / entry_price
        trades.append(dict(
            entry_bar=entry_bar, exit_bar=bar,
            direction=1, entry=entry_price, exit=tp_price,
            reason='tp', pnl=pnl
        ))
        pos = 0

    sma_val = sma200[bar]

    if f_bull[bar] and pos == 0:
        if np.isnan(sma_val) or close[bar] > sma_val:
            # v13 additional filter: require a bear-flip line already exists above close
            has_tp_target = any(
                fl_type[j] == -1 and fl_y[j] > close[bar]
                for j in range(len(fl_y))
            )
            if has_tp_target:
                pos = 1; entry_price = close[bar]; entry_bar = bar
            else:
                skipped += 1

    elif f_bear[bar] and pos == 1:
        pnl = (close[bar] - entry_price) / entry_price
        trades.append(dict(
            entry_bar=entry_bar, exit_bar=bar,
            direction=1, entry=entry_price, exit=close[bar],
            reason='flip', pnl=pnl
        ))
        pos = 0

if pos != 0:
    pnl = (close[-1] - entry_price) / entry_price * pos
    trades.append(dict(
        entry_bar=entry_bar, exit_bar=n-1,
        direction=pos, entry=entry_price, exit=close[-1],
        reason='end', pnl=pnl
    ))

# ── Metrics ──────────────────────────────────────────────────────────────────
res  = pd.DataFrame(trades)
pnls = res['pnl'].values

equity       = np.empty(len(pnls) + 1)
equity[0]    = INITIAL_EQ
for i, p in enumerate(pnls):
    equity[i+1] = equity[i] * (1.0 + p)

roll_max     = np.maximum.accumulate(equity)
drawdown     = (equity - roll_max) / roll_max
max_dd       = drawdown.min()

total_profit = equity[-1] - INITIAL_EQ
total_ret    = (equity[-1] / INITIAL_EQ - 1) * 100

wins         = int((pnls > 0).sum())
losses       = int((pnls <= 0).sum())
win_rate     = wins / len(pnls) * 100
avg_win      = pnls[pnls > 0].mean() * 100 if wins else 0
avg_loss     = pnls[pnls <= 0].mean() * 100 if losses else 0

years           = n / 8760
trades_per_year = len(pnls) / years
mean_r, std_r   = pnls.mean(), pnls.std(ddof=1)
sharpe          = (mean_r / std_r * np.sqrt(trades_per_year)) if std_r > 0 else 0.0

by_reason = res.groupby('reason')['pnl'].agg(count='count', avg=np.mean, total=np.sum)

# ── Report ───────────────────────────────────────────────────────────────────
print("=" * 64)
print("  SUPERTREND FLIP LINES  —  v13 v10+TP FILTER")
print("=" * 64)
print(f"  Bars          : {n:,}  ({years:.1f} yrs, 1h)")
print(f"  ST params     : ATR={ATR_PERIOD}, mult={MULTIPLIER}, max_bars={MAX_BARS}")
print(f"  SMA period    : {SMA_PERIOD}")
print(f"  Skipped (no TP target above): {skipped}")
print("-" * 64)
print(f"  Total trades  : {len(pnls)}")
print(f"  Win rate      : {win_rate:.1f}%  ({wins}W / {losses}L)")
print(f"  Avg win       : {avg_win:+.2f}%")
print(f"  Avg loss      : {avg_loss:+.2f}%")
print(f"  Total profit  : ${total_profit:,.0f}  ({total_ret:+.1f}%)")
print(f"  Max drawdown  : {max_dd*100:.1f}%")
print(f"  Sharpe        : {sharpe:.2f}")
print("-" * 64)
print("  By exit reason:")
print(by_reason.to_string())
print("=" * 64)
