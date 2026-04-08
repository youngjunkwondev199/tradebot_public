#!/usr/bin/env python3
"""ETH 4H chart with ADX and DI Diff — last 1000 bars."""
import sys
sys.path.insert(0, '/home/yj/trading_system')

import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.patches import Patch
import numpy as np

from shared.indicators import adx as calc_adx

DATA_PATH = '/home/yj/backtest/data/raw/4h/ETHUSDT_ohlcv.csv'
N_BARS    = 1000
OUT       = '/home/yj/trading_system/strategies/eth_4h_adx.png'

# ── Load data ────────────────────────────────────────────────────────────────
df = pd.read_csv(DATA_PATH)
df.columns = df.columns.str.lower()
df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
df.sort_values('timestamp', inplace=True)
df.reset_index(drop=True, inplace=True)
df = df.tail(N_BARS).reset_index(drop=True)

print(f"Data range: {df['timestamp'].iloc[0]} → {df['timestamp'].iloc[-1]}")
print(f"Bars: {len(df)}")

# ── Indicators ───────────────────────────────────────────────────────────────
plus_di, minus_di, adx_line, di_diff = calc_adx(df['high'], df['low'], df['close'], period=30, smoothing=14)

# ── Plot ─────────────────────────────────────────────────────────────────────
BG   = '#0d0d0d'
GRID = '#1e1e1e'
T    = df['timestamp']

fig = plt.figure(figsize=(18, 12), facecolor=BG)
gs  = gridspec.GridSpec(3, 1, height_ratios=[3, 1, 1], hspace=0.06)

ax_price = fig.add_subplot(gs[0])
ax_adx   = fig.add_subplot(gs[1], sharex=ax_price)
ax_diff  = fig.add_subplot(gs[2], sharex=ax_price)

for ax in [ax_price, ax_adx, ax_diff]:
    ax.set_facecolor(BG)
    ax.tick_params(colors='#aaaaaa', labelsize=9)
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position('right')
    for spine in ax.spines.values():
        spine.set_edgecolor('#2a2a2a')
    ax.grid(color=GRID, linewidth=0.5, linestyle='-')

# ── Price: candlesticks ───────────────────────────────────────────────────────
opens  = df['open'].values
highs  = df['high'].values
lows   = df['low'].values
closes = df['close'].values
xs     = np.arange(len(df))

bull = closes >= opens
bear = ~bull

W_BODY = 0.5
W_WICK = 0.08

# bodies
ax_price.bar(xs[bull], closes[bull] - opens[bull], W_BODY, bottom=opens[bull],
             color='#26a69a', linewidth=0)
ax_price.bar(xs[bear], opens[bear] - closes[bear], W_BODY, bottom=closes[bear],
             color='#ef5350', linewidth=0)
# wicks
ax_price.bar(xs[bull], highs[bull] - closes[bull], W_WICK, bottom=closes[bull],
             color='#26a69a', linewidth=0)
ax_price.bar(xs[bull], opens[bull] - lows[bull], W_WICK, bottom=lows[bull],
             color='#26a69a', linewidth=0)
ax_price.bar(xs[bear], highs[bear] - opens[bear], W_WICK, bottom=opens[bear],
             color='#ef5350', linewidth=0)
ax_price.bar(xs[bear], closes[bear] - lows[bear], W_WICK, bottom=lows[bear],
             color='#ef5350', linewidth=0)

ax_price.set_ylabel('Price (USDT)', color='#cccccc', fontsize=10, labelpad=8)
ax_price.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f'{x:,.0f}'))
ax_price.set_title('ETHUSDT 4H — ADX / DI Diff  (last 1 000 bars)',
                   color='#eeeeee', fontsize=13, pad=10, loc='left')

# ── ADX panel ────────────────────────────────────────────────────────────────
ax_adx.plot(xs, adx_line.values,  color='#f9a825', linewidth=1.4, label='ADX(14)')
ax_adx.plot(xs, plus_di.values,   color='#26a69a', linewidth=1.0, label='+DI(14)')
ax_adx.plot(xs, minus_di.values,  color='#ef5350', linewidth=1.0, label='−DI(14)')
ax_adx.axhline(25, color='#555555', linewidth=0.8, linestyle='--')
ax_adx.set_ylabel('ADX', color='#cccccc', fontsize=9, labelpad=8)
ax_adx.legend(loc='upper left', framealpha=0.15, labelcolor='white',
              facecolor='#1a1a1a', edgecolor='#444', fontsize=8)

# ── DI Diff panel ────────────────────────────────────────────────────────────
diff_vals = di_diff.values
pos_mask  = diff_vals >= 0
neg_mask  = ~pos_mask

ax_diff.bar(xs[pos_mask], diff_vals[pos_mask], color='#26a69a', alpha=0.75, linewidth=0)
ax_diff.bar(xs[neg_mask], diff_vals[neg_mask], color='#ef5350', alpha=0.75, linewidth=0)
ax_diff.axhline(0, color='#555555', linewidth=0.8)
ax_diff.set_ylabel('DI Diff', color='#cccccc', fontsize=9, labelpad=8)

# ── X-axis labels (date ticks) ────────────────────────────────────────────────
# Show ~12 ticks
tick_step = max(1, len(df) // 12)
tick_xs   = xs[::tick_step]
tick_lbls = [df['timestamp'].iloc[i].strftime('%Y-%m-%d') for i in tick_xs]
ax_diff.set_xticks(tick_xs)
ax_diff.set_xticklabels(tick_lbls, rotation=30, ha='right', fontsize=8, color='#aaaaaa')
plt.setp(ax_price.get_xticklabels(), visible=False)
plt.setp(ax_adx.get_xticklabels(), visible=False)

ax_price.set_xlim(-1, len(df))

plt.tight_layout(rect=[0, 0, 1, 1])
plt.savefig(OUT, dpi=150, bbox_inches='tight', facecolor=BG)
print(f'Saved → {OUT}')
