#!/usr/bin/env python3
"""
SuperTrend Flip Lines — v21: v18 base + trailing stop on final 25% leg
Hypothesis: Once 3 TPs are hit, trail the remaining 25% at 1×ATR below the
highest high seen since TP3 fired. This captures more upside from the longest
trends while providing a tighter exit than waiting for a full bear flip.
The trailing stop is only active on the final leg (pos == P3).
"""

import numpy as np
import pandas as pd

ATR_PERIOD  = 10
MULTIPLIER  = 2.5
MAX_BARS    = 400
INITIAL_EQ  = 10_000
SMA_PERIOD  = 200
TRAIL_ATR_MULT = 1.0   # trail at N×ATR below recent high
DATA_PATH   = '../backtest/data/raw/1h/ETHUSDT_ohlcv.csv'

LEG1 = 0.25
LEG2 = 0.25
LEG3 = 0.25
LEG4 = 1 - LEG1 - LEG2 - LEG3  # 0.25

df = pd.read_csv(DATA_PATH)
df.columns = df.columns.str.lower()
df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
df.sort_values('timestamp', inplace=True)
df.reset_index(drop=True, inplace=True)

close = df['close'].values.astype(np.float64)
high  = df['high'].values.astype(np.float64)
low   = df['low'].values.astype(np.float64)
n     = len(df)

sma200 = np.full(n, np.nan)
for i in range(SMA_PERIOD - 1, n):
    sma200[i] = close[i - SMA_PERIOD + 1: i + 1].mean()

def calc_supertrend(high, low, close, period=10, mult=3.0):
    n = len(close)
    tr = np.empty(n); tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i]-low[i], abs(high[i]-close[i-1]), abs(low[i]-close[i-1]))
    atr = np.empty(n); atr[0] = tr[0]
    for i in range(1, n):
        atr[i] = (atr[i-1] * (period - 1) + tr[i]) / period
    hl2 = (high + low) / 2.0
    fu = np.empty(n); fl = np.empty(n)
    trend = np.empty(n); direction = np.empty(n, dtype=np.int8)
    fu[0] = hl2[0] + mult*atr[0]; fl[0] = hl2[0] - mult*atr[0]
    direction[0] = 1; trend[0] = fl[0]
    for i in range(1, n):
        bu = hl2[i] + mult*atr[i]; bl = hl2[i] - mult*atr[i]
        fu[i] = bu if (bu < fu[i-1] or close[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = bl if (bl > fl[i-1] or close[i-1] < fl[i-1]) else fl[i-1]
        if direction[i-1] == 1:
            if close[i] < fl[i]: direction[i] = -1; trend[i] = fu[i]
            else:                direction[i] =  1; trend[i] = fl[i]
        else:
            if close[i] > fu[i]: direction[i] =  1; trend[i] = fl[i]
            else:                direction[i] = -1; trend[i] = fu[i]
    return trend, direction, atr

trend_arr, dir_arr, atr_arr = calc_supertrend(high, low, close, ATR_PERIOD, MULTIPLIER)

f_bull = np.zeros(n, dtype=bool)
f_bear = np.zeros(n, dtype=bool)
for i in range(1, n):
    if dir_arr[i] == 1 and dir_arr[i-1] == -1: f_bull[i] = True
    elif dir_arr[i] == -1 and dir_arr[i-1] == 1: f_bear[i] = True

flip_count = f_bull.sum() + f_bear.sum()

fl_y = []; fl_type = []; fl_start = []

P0 = 1.0
P1 = 1.0 - LEG1          # 0.75
P2 = 1.0 - LEG1 - LEG2   # 0.50
P3 = LEG4                  # 0.25

pos = 0.0; entry_price = 0.0; entry_bar = -1
tp1 = tp2 = tp3 = None
trail_high = None   # highest high since TP3 fired (only active in P3)
trades = []

def combined_pnl(e, t1, t2, t3, t4):
    if t1 is None:
        return (t4 - e) / e
    elif t2 is None:
        return LEG1*(t1-e)/e + (1-LEG1)*(t4-e)/e
    elif t3 is None:
        return LEG1*(t1-e)/e + LEG2*(t2-e)/e + (1-LEG1-LEG2)*(t4-e)/e
    else:
        return LEG1*(t1-e)/e + LEG2*(t2-e)/e + LEG3*(t3-e)/e + LEG4*(t4-e)/e

for bar in range(n):
    if f_bull[bar]: fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
    if f_bear[bar]: fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)

    # Update trailing high on final leg
    if pos > 0 and abs(pos - P3) < 1e-9 and trail_high is not None:
        trail_high = max(trail_high, high[bar])

    # Check trailing stop on final leg
    if pos > 0 and abs(pos - P3) < 1e-9 and trail_high is not None:
        trail_stop = trail_high - TRAIL_ATR_MULT * atr_arr[bar]
        if low[bar] <= trail_stop:
            exit_p = trail_stop  # exit at the trail level
            trades.append(dict(entry_bar=entry_bar, exit_bar=bar,
                pnl=combined_pnl(entry_price, tp1, tp2, tp3, exit_p), reason='trail'))
            pos = 0.0; tp1 = tp2 = tp3 = None; trail_high = None
            # Skip rest of bar processing for this position
            # (still process new entry if bull flip occurs)

    tp_price = None
    i = len(fl_y) - 1
    while i >= 0:
        y = fl_y[i]; typ = fl_type[i]; st = fl_start[i]
        hit  = (typ ==  1 and low[bar]  <= y) or (typ == -1 and high[bar] >= y)
        aged = (bar - st) >= MAX_BARS
        if hit and pos > 0 and typ == -1 and y > entry_price:
            if tp_price is None or y < tp_price:
                tp_price = y
        if hit or aged:
            del fl_y[i]; del fl_type[i]; del fl_start[i]
        i -= 1

    if tp_price is not None:
        if abs(pos - P0) < 1e-9:
            tp1 = tp_price; pos = P1
        elif abs(pos - P1) < 1e-9:
            tp2 = tp_price; pos = P2
        elif abs(pos - P2) < 1e-9:
            tp3 = tp_price; pos = P3
            trail_high = high[bar]  # start trailing from TP3 bar
        elif abs(pos - P3) < 1e-9:
            trades.append(dict(entry_bar=entry_bar, exit_bar=bar,
                pnl=combined_pnl(entry_price, tp1, tp2, tp3, tp_price), reason='tp4'))
            pos = 0.0; tp1 = tp2 = tp3 = None; trail_high = None

    sma_val = sma200[bar]
    if f_bull[bar] and pos == 0.0:
        if np.isnan(sma_val) or close[bar] > sma_val:
            pos = P0; entry_price = close[bar]; entry_bar = bar
    elif f_bear[bar] and pos > 0:
        exit_p = close[bar]
        if abs(pos - P0) < 1e-9:   reason = 'flip'
        elif abs(pos - P1) < 1e-9: reason = 'flip_p1'
        elif abs(pos - P2) < 1e-9: reason = 'flip_p2'
        else:                       reason = 'flip_p3'
        trades.append(dict(entry_bar=entry_bar, exit_bar=bar,
            pnl=combined_pnl(entry_price, tp1, tp2, tp3, exit_p), reason=reason))
        pos = 0.0; tp1 = tp2 = tp3 = None; trail_high = None

if pos > 0:
    exit_p = close[-1]
    trades.append(dict(entry_bar=entry_bar, exit_bar=n-1,
        pnl=combined_pnl(entry_price, tp1, tp2, tp3, exit_p), reason='end'))

res = pd.DataFrame(trades); pnls = res['pnl'].values
equity = np.empty(len(pnls)+1); equity[0] = INITIAL_EQ
for i, p in enumerate(pnls): equity[i+1] = equity[i]*(1+p)
roll_max = np.maximum.accumulate(equity)
max_dd = ((equity - roll_max)/roll_max).min()
total_profit = equity[-1] - INITIAL_EQ; total_ret = (equity[-1]/INITIAL_EQ - 1)*100
wins = int((pnls>0).sum()); losses = int((pnls<=0).sum())
win_rate = wins/len(pnls)*100
avg_win  = pnls[pnls>0].mean()*100 if wins else 0
avg_loss = pnls[pnls<=0].mean()*100 if losses else 0
years = n/8760; tpy = len(pnls)/years
mean_r, std_r = pnls.mean(), pnls.std(ddof=1)
sharpe = (mean_r/std_r*np.sqrt(tpy)) if std_r > 0 else 0.0
by_reason = res.groupby('reason')['pnl'].agg(count='count', avg=np.mean, total=np.sum)

print("=" * 68)
print(f"  SUPERTREND FLIP LINES  —  v21: v18 + trailing stop ({TRAIL_ATR_MULT}×ATR) on P3")
print("=" * 68)
print(f"  Bars      : {n:,}  ({years:.1f} yrs, 1h)  |  ST: ATR={ATR_PERIOD}, mult={MULTIPLIER}, max_bars={MAX_BARS}")
print(f"  Filters   : SMA{SMA_PERIOD}  |  flip signals: {flip_count}  |  TP legs: 25/25/25/25")
print(f"  Trail     : {TRAIL_ATR_MULT}×ATR below recent high after TP3")
print("-" * 68)
print(f"  Trades    : {len(pnls)}  |  WR: {win_rate:.1f}% ({wins}W/{losses}L)")
print(f"  Avg win   : {avg_win:+.2f}%  |  Avg loss: {avg_loss:+.2f}%")
print(f"  Profit    : ${total_profit:,.0f}  ({total_ret:+.1f}%)")
print(f"  MaxDD     : {max_dd*100:.1f}%  |  Sharpe: {sharpe:.2f}")
print("-" * 68)
print(by_reason.to_string())
print("=" * 68)
print(f"  v18 (25x4, no trail):      571 trades | 41.7% WR | +$351,104 | MaxDD -29.0% | Sharpe 1.20")
print(f"  v21 (25x4, trail {TRAIL_ATR_MULT}×ATR): {len(pnls)} trades | {win_rate:.1f}% WR | ${total_profit:+,.0f} | MaxDD {max_dd*100:.1f}% | Sharpe {sharpe:.2f}")
print("=" * 68)
