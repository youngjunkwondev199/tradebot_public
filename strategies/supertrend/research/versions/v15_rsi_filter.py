#!/usr/bin/env python3
"""
SuperTrend Flip Lines — v15: v14 base + RSI(14) < 70 entry filter
Hypothesis: Bull flips that occur when RSI is already overbought (>= 70) are
more likely to whipsaw — the move is extended and reversal probability is high.
Filtering them out should reduce flip losses without cutting genuine breakouts
(which often flip at moderate RSI as trend momentum builds from lower levels).

All other logic identical to v14 (SMA200, longs only, 50% partial TP).
"""

import numpy as np
import pandas as pd

# ── Config ──────────────────────────────────────────────────────────────────
ATR_PERIOD  = 10
MULTIPLIER  = 2.5
MAX_BARS    = 400
INITIAL_EQ  = 10_000
SMA_PERIOD  = 200
RSI_PERIOD  = 14
RSI_MAX     = 70.0    # skip entry if RSI >= this at bull flip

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

# ── 200-bar SMA ──────────────────────────────────────────────────────────────
sma200 = np.full(n, np.nan)
for i in range(SMA_PERIOD - 1, n):
    sma200[i] = close[i - SMA_PERIOD + 1: i + 1].mean()

# ── RSI(14) — Wilder RMA ─────────────────────────────────────────────────────
rsi = np.full(n, np.nan)
delta = np.empty(n)
delta[0] = 0.0
for i in range(1, n):
    delta[i] = close[i] - close[i-1]

gain = np.where(delta > 0, delta, 0.0)
loss = np.where(delta < 0, -delta, 0.0)

# Seed with simple average for first period
avg_gain = gain[1: RSI_PERIOD + 1].mean()
avg_loss = loss[1: RSI_PERIOD + 1].mean()
if avg_loss == 0:
    rsi[RSI_PERIOD] = 100.0
else:
    rsi[RSI_PERIOD] = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)

# Wilder smoothing for subsequent bars
for i in range(RSI_PERIOD + 1, n):
    avg_gain = (avg_gain * (RSI_PERIOD - 1) + gain[i]) / RSI_PERIOD
    avg_loss = (avg_loss * (RSI_PERIOD - 1) + loss[i]) / RSI_PERIOD
    if avg_loss == 0:
        rsi[i] = 100.0
    else:
        rsi[i] = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)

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

flip_count = f_bull.sum() + f_bear.sum()

# ── Backtest ─────────────────────────────────────────────────────────────────
fl_y     = []
fl_type  = []
fl_start = []

pos             = 0
entry_price     = 0.0
entry_bar       = -1
partial_tp1     = None
trades          = []
skipped_rsi     = 0

for bar in range(n):

    if f_bull[bar]:
        fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
    if f_bear[bar]:
        fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)

    # Scan flip lines for TP hits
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

    if tp_price is not None:
        if pos == 1:
            partial_tp1 = tp_price
            pos = 0.5
        elif pos == 0.5:
            pnl_first  = (partial_tp1 - entry_price) / entry_price
            pnl_second = (tp_price    - entry_price) / entry_price
            combined_pnl = 0.5 * pnl_first + 0.5 * pnl_second
            trades.append(dict(
                entry_bar=entry_bar, exit_bar=bar,
                entry=entry_price, exit_tp1=partial_tp1, exit_tp2=tp_price,
                reason='tp2', pnl=combined_pnl
            ))
            pos = 0
            partial_tp1 = None

    sma_val = sma200[bar]
    rsi_val = rsi[bar]

    if f_bull[bar] and pos == 0:
        sma_ok = np.isnan(sma_val) or close[bar] > sma_val
        rsi_ok = np.isnan(rsi_val) or rsi_val < RSI_MAX
        if sma_ok and rsi_ok:
            pos = 1; entry_price = close[bar]; entry_bar = bar
        elif sma_ok and not rsi_ok:
            skipped_rsi += 1

    elif f_bear[bar] and pos > 0:
        exit_p = close[bar]
        if pos == 1:
            pnl = (exit_p - entry_price) / entry_price
            trades.append(dict(
                entry_bar=entry_bar, exit_bar=bar,
                entry=entry_price, exit_tp1=None, exit_tp2=exit_p,
                reason='flip', pnl=pnl
            ))
        else:
            pnl_first  = (partial_tp1 - entry_price) / entry_price
            pnl_second = (exit_p      - entry_price) / entry_price
            combined_pnl = 0.5 * pnl_first + 0.5 * pnl_second
            trades.append(dict(
                entry_bar=entry_bar, exit_bar=bar,
                entry=entry_price, exit_tp1=partial_tp1, exit_tp2=exit_p,
                reason='flip_partial', pnl=combined_pnl
            ))
        pos = 0
        partial_tp1 = None

if pos != 0:
    exit_p = close[-1]
    if pos == 1:
        pnl = (exit_p - entry_price) / entry_price
        trades.append(dict(
            entry_bar=entry_bar, exit_bar=n-1,
            entry=entry_price, exit_tp1=None, exit_tp2=exit_p,
            reason='end', pnl=pnl
        ))
    else:
        pnl_first  = (partial_tp1 - entry_price) / entry_price
        pnl_second = (exit_p      - entry_price) / entry_price
        trades.append(dict(
            entry_bar=entry_bar, exit_bar=n-1,
            entry=entry_price, exit_tp1=partial_tp1, exit_tp2=exit_p,
            reason='end', pnl=0.5 * pnl_first + 0.5 * pnl_second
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

# RSI distribution of skipped entries
skipped_total = skipped_rsi  # entries that passed SMA but failed RSI

# ── Report ───────────────────────────────────────────────────────────────────
print("=" * 65)
print(f"  SUPERTREND FLIP LINES  —  v15: v14 + RSI(14) < {RSI_MAX} filter")
print("=" * 65)
print(f"  Bars          : {n:,}  ({years:.1f} yrs, 1h)")
print(f"  ST params     : ATR={ATR_PERIOD}, mult={MULTIPLIER}, max_bars={MAX_BARS}")
print(f"  SMA period    : {SMA_PERIOD}  |  RSI max: {RSI_MAX}  |  flip signals: {flip_count}")
print(f"  Skipped (SMA ok, RSI >= {RSI_MAX}): {skipped_rsi} entries")
print("-" * 65)
print(f"  Total trades  : {len(pnls)}")
print(f"  Win rate      : {win_rate:.1f}%  ({wins}W / {losses}L)")
print(f"  Avg win       : {avg_win:+.2f}%")
print(f"  Avg loss      : {avg_loss:+.2f}%")
print(f"  Total profit  : ${total_profit:,.0f}  ({total_ret:+.1f}%)")
print(f"  Max drawdown  : {max_dd*100:.1f}%")
print(f"  Sharpe        : {sharpe:.2f}")
print("-" * 65)
print("  By exit reason:")
print(by_reason.to_string())
print("=" * 65)
print()
print("  ── Comparison ─────────────────────────────────────────────")
print(f"  v14 (base):  571 trades | 47.1% WR | +$235,382 (+2354%) | MaxDD -30.2% | Sharpe 1.15")
print(f"  v15 (RSI<{RSI_MAX:.0f}): {len(pnls)} trades | {win_rate:.1f}% WR | ${total_profit:+,.0f} ({total_ret:+.1f}%) | MaxDD {max_dd*100:.1f}% | Sharpe {sharpe:.2f}")
print("=" * 65)
