"""
Visualize strong_latch=True regions on ETH 4h chart.

Shows:
  - Candlestick-style close price
  - Supertrend direction (green=bullish, red=bearish background)
  - strong_latch=True bars (|di_diff| > 20) highlighted in orange
  - ST flip bars that trigger a signal (latch consumed) marked with arrows
  - Actual entry limit prices shown as horizontal dashes
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]   # /home/yj/trading_system
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from shared.indicators import atr as calc_atr, supertrend as calc_supertrend, adx as calc_adx

# ── Config ──────────────────────────────────────────────────────────────────
DATA_PATH     = ROOT / 'data/raw/4h/ETHUSDT_ohlcv.csv'

N_BARS        = 4000
STRONG_THRESH = 20
ATR_PERIOD    = 50
ATR_MULT      = 0.2
ST_ATR_PERIOD = 50
ST_MULTIPLIER = 2.5
ADX_PERIOD    = 50
ADX_SMOOTHING = 14
OUT_PATH      = Path(__file__).parent / 'highlight_latch_eth4h.png'

# ── Load data ────────────────────────────────────────────────────────────────
df = pd.read_csv(DATA_PATH, parse_dates=['timestamp'])
df = df.set_index('timestamp').sort_index()
df = df.iloc[-N_BARS:].copy()

high  = df['high']
low   = df['low']
close = df['close']

# ── Indicators ───────────────────────────────────────────────────────────────
atr_s               = calc_atr(high, low, close, ATR_PERIOD)
_st_line, direction = calc_supertrend(high, low, close, ST_ATR_PERIOD, ST_MULTIPLIER)
_plus, _minus, _adx, di_diff = calc_adx(high, low, close, ADX_PERIOD, ADX_SMOOTHING)

c      = close.values
atr_v  = atr_s.values
dir_v  = direction.values
dif_v  = di_diff.values
idx    = df.index
n      = len(df)

# ── Simulate latch logic ─────────────────────────────────────────────────────
warmup = max(ATR_PERIOD, ST_ATR_PERIOD, ADX_PERIOD) + ADX_SMOOTHING

latch_active  = np.zeros(n, dtype=bool)   # strong_latch=True at this bar
signal_bars   = []   # (bar, side, entry_price)  — where flip consumed latch
strong_latch  = False

for bar in range(warmup, n):
    dd   = dif_v[bar]
    atr_ = atr_v[bar]
    if np.isnan(dd) or np.isnan(atr_):
        continue

    # Update latch
    if abs(dd) > STRONG_THRESH:
        strong_latch = True

    latch_active[bar] = strong_latch

    # Flip while latch set → signal
    if strong_latch and bar > 0 and dir_v[bar] != dir_v[bar - 1]:
        flip_close = c[bar]
        if dir_v[bar] == 1:   # bearish→bullish → LONG
            entry_price = flip_close - atr_ * ATR_MULT
            signal_bars.append((bar, 'long', entry_price))
        else:                  # bullish→bearish → SHORT
            entry_price = flip_close + atr_ * ATR_MULT
            signal_bars.append((bar, 'short', entry_price))
        strong_latch = False
        latch_active[bar] = False   # latch consumed on this bar

# ── Plot ─────────────────────────────────────────────────────────────────────
x = np.arange(n)

fig, (ax1, ax2) = plt.subplots(
    2, 1, figsize=(22, 10),
    gridspec_kw={'height_ratios': [4, 1]},
    sharex=True
)
fig.patch.set_facecolor('#0e1117')
for ax in (ax1, ax2):
    ax.set_facecolor('#0e1117')
    ax.tick_params(colors='#aaaaaa')
    ax.spines[:].set_color('#333333')

# ── Supertrend background shading ────────────────────────────────────────────
seg_start = warmup
for bar in range(warmup + 1, n):
    if dir_v[bar] != dir_v[bar - 1] or bar == n - 1:
        color = '#0d2b1a' if dir_v[seg_start] == 1 else '#2b0d0d'
        ax1.axvspan(seg_start, bar, color=color, alpha=0.5)
        seg_start = bar

# ── strong_latch=True background ─────────────────────────────────────────────
in_latch = False
latch_start = 0
for bar in range(n):
    if latch_active[bar] and not in_latch:
        latch_start = bar
        in_latch = True
    elif not latch_active[bar] and in_latch:
        ax1.axvspan(latch_start, bar, color='#ff8c00', alpha=0.18)
        in_latch = False
if in_latch:
    ax1.axvspan(latch_start, n - 1, color='#ff8c00', alpha=0.18)

# ── Close price line ─────────────────────────────────────────────────────────
ax1.plot(x, c, color='#c8c8c8', lw=0.8, zorder=3)

# ── Signal markers ───────────────────────────────────────────────────────────
for bar, side, ep in signal_bars:
    if side == 'long':
        ax1.annotate('▲', (bar, c[bar]), textcoords='offset points',
                     xytext=(0, -14), color='#00e676', fontsize=10, ha='center', zorder=5)
        ax1.hlines(ep, bar, min(bar + 8, n - 1),
                   colors='#00e676', lw=1.2, linestyles='--', zorder=4)
    else:
        ax1.annotate('▼', (bar, c[bar]), textcoords='offset points',
                     xytext=(0, 8), color='#ff1744', fontsize=10, ha='center', zorder=5)
        ax1.hlines(ep, bar, min(bar + 8, n - 1),
                   colors='#ff1744', lw=1.2, linestyles='--', zorder=4)

# ── DI diff panel ────────────────────────────────────────────────────────────
ax2.plot(x, dif_v, color='#7ec8e3', lw=0.8)
ax2.axhline(STRONG_THRESH,  color='#ff8c00', lw=0.8, linestyle='--', alpha=0.7)
ax2.axhline(-STRONG_THRESH, color='#ff8c00', lw=0.8, linestyle='--', alpha=0.7)
ax2.axhline(0, color='#555555', lw=0.5)
ax2.fill_between(x, dif_v, 0, where=dif_v > STRONG_THRESH,
                 color='#ff8c00', alpha=0.3, label=f'|di_diff|>{STRONG_THRESH}')
ax2.fill_between(x, dif_v, 0, where=dif_v < -STRONG_THRESH,
                 color='#ff8c00', alpha=0.3)
ax2.set_ylabel('di_diff', color='#aaaaaa', fontsize=8)

# ── X-axis labels ─────────────────────────────────────────────────────────────
tick_step = max(1, n // 12)
tick_x = x[::tick_step]
tick_labels = [str(idx[i])[:10] for i in tick_x]
ax2.set_xticks(tick_x)
ax2.set_xticklabels(tick_labels, rotation=30, ha='right', fontsize=7, color='#aaaaaa')

# ── Legend & title ────────────────────────────────────────────────────────────
patches = [
    mpatches.Patch(color='#ff8c00', alpha=0.4, label='strong_latch=True (|di_diff|>20, unconsumed)'),
    mpatches.Patch(color='#0d2b1a', alpha=0.8, label='ST bullish'),
    mpatches.Patch(color='#2b0d0d', alpha=0.8, label='ST bearish'),
    mpatches.Patch(color='#00e676', alpha=0.9, label='LONG signal (▲) + limit (---)'),
    mpatches.Patch(color='#ff1744', alpha=0.9, label='SHORT signal (▼) + limit (---)'),
]
ax1.legend(handles=patches, loc='upper left', fontsize=8,
           facecolor='#1a1a2e', edgecolor='#444', labelcolor='white')
ax1.set_title(f'ETHUSDT 4h — last {N_BARS} bars | strong_latch highlight | v2_di_st',
              color='white', fontsize=11, pad=8)
ax1.set_ylabel('Price (USDT)', color='#aaaaaa', fontsize=9)

plt.tight_layout()
plt.savefig(OUT_PATH, dpi=150, bbox_inches='tight', facecolor='#0e1117')
print(f'Saved → {OUT_PATH}')
print(f'\nSignals ({len(signal_bars)} total):')
for bar, side, ep in signal_bars:
    print(f'  {idx[bar].date()}  {side:5s}  flip_close={c[bar]:.2f}  limit={ep:.2f}  di_diff={dif_v[bar]:.1f}')
