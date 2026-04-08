#!/usr/bin/env python3
"""PnL comparison: BnH vs key strategy versions."""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

INITIAL_EQ = 10_000
DATA_PATH  = '../backtest/data/raw/1h/ETHUSDT_ohlcv.csv'

df = pd.read_csv(DATA_PATH)
df.columns = df.columns.str.lower()
df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
df.sort_values('timestamp', inplace=True)
df.reset_index(drop=True, inplace=True)
close = df['close'].values.astype(np.float64)
high  = df['high'].values.astype(np.float64)
low   = df['low'].values.astype(np.float64)
n     = len(df)
timestamps = df['timestamp'].values

# ── Shared helpers ───────────────────────────────────────────────────────────
def calc_supertrend(high, low, close, period=10, mult=3.0):
    n = len(close)
    tr = np.empty(n); tr[0] = high[0]-low[0]
    for i in range(1,n):
        tr[i] = max(high[i]-low[i], abs(high[i]-close[i-1]), abs(low[i]-close[i-1]))
    atr = np.empty(n); atr[0]=tr[0]
    for i in range(1,n): atr[i]=(atr[i-1]*(period-1)+tr[i])/period
    hl2=(high+low)/2.0
    fu=np.empty(n); fl=np.empty(n); trend=np.empty(n); direction=np.empty(n,dtype=np.int8)
    fu[0]=hl2[0]+mult*atr[0]; fl[0]=hl2[0]-mult*atr[0]; direction[0]=1; trend[0]=fl[0]
    for i in range(1,n):
        bu=hl2[i]+mult*atr[i]; bl=hl2[i]-mult*atr[i]
        fu[i]=bu if (bu<fu[i-1] or close[i-1]>fu[i-1]) else fu[i-1]
        fl[i]=bl if (bl>fl[i-1] or close[i-1]<fl[i-1]) else fl[i-1]
        if direction[i-1]==1:
            if close[i]<fl[i]: direction[i]=-1; trend[i]=fu[i]
            else:               direction[i]=1;  trend[i]=fl[i]
        else:
            if close[i]>fu[i]: direction[i]=1;  trend[i]=fl[i]
            else:               direction[i]=-1; trend[i]=fu[i]
    return trend, direction

def flips(direction):
    n=len(direction)
    fb=np.zeros(n,dtype=bool); fb2=np.zeros(n,dtype=bool)
    for i in range(1,n):
        if direction[i]==1  and direction[i-1]==-1: fb[i]=True
        elif direction[i]==-1 and direction[i-1]==1:  fb2[i]=True
    return fb, fb2

def to_equity(trades_df):
    pnls = trades_df['pnl'].values
    eq = np.empty(len(pnls)+1); eq[0]=INITIAL_EQ
    for i,p in enumerate(pnls): eq[i+1]=eq[i]*(1+p)
    bars = np.array([0]+list(trades_df['bar'].values))
    return timestamps[bars], eq

def backtest(mult=3.0, sma_period=None, longs_only=False, max_bars=400):
    trend_arr, dir_arr = calc_supertrend(high, low, close, 10, mult)
    f_bull, f_bear = flips(dir_arr)
    sma = None
    if sma_period:
        sma = np.full(n, np.nan)
        for i in range(sma_period-1, n):
            sma[i] = close[i-sma_period+1:i+1].mean()

    fl_y=[]; fl_type=[]; fl_start=[]
    pos=0; entry_price=0.0; entry_bar=-1; trades=[]

    for bar in range(n):
        if f_bull[bar]: fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
        if f_bear[bar]: fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)

        tp_price=None
        i=len(fl_y)-1
        while i>=0:
            y=fl_y[i]; typ=fl_type[i]; st=fl_start[i]
            hit=(typ==1 and low[bar]<=y) or (typ==-1 and high[bar]>=y)
            aged=(bar-st)>=max_bars
            if hit and pos!=0:
                if pos==1  and typ==-1 and y>entry_price:
                    if tp_price is None or y<tp_price: tp_price=y
                elif pos==-1 and not longs_only and typ==1 and y<entry_price:
                    if tp_price is None or y>tp_price: tp_price=y
            if hit or aged: del fl_y[i]; del fl_type[i]; del fl_start[i]
            i-=1

        if tp_price is not None:
            pnl=(tp_price-entry_price)/entry_price*pos
            trades.append(dict(bar=bar, pnl=pnl)); pos=0

        sma_ok = sma is None or np.isnan(sma[bar]) or close[bar]>sma[bar]

        if f_bull[bar] and pos!=1:
            if pos==-1:
                trades.append(dict(bar=bar, pnl=(entry_price-close[bar])/entry_price))
                pos=0
            if pos==0 and sma_ok:
                pos=1; entry_price=close[bar]; entry_bar=bar
        elif f_bear[bar] and pos!=-1:
            if pos==1:
                trades.append(dict(bar=bar, pnl=(close[bar]-entry_price)/entry_price)); pos=0
            if pos==0 and not longs_only:
                sma_short = sma is None or np.isnan(sma[bar]) or close[bar]<sma[bar]
                if sma_short:
                    pos=-1; entry_price=close[bar]; entry_bar=bar

    if pos!=0:
        trades.append(dict(bar=n-1, pnl=(close[-1]-entry_price)/entry_price*pos))
    return pd.DataFrame(trades)

# ── Run all versions ─────────────────────────────────────────────────────────
versions = [
    dict(label='v1  Base',              mult=3.0, sma_period=None, longs_only=False, color='#ef9a9a', lw=1.0, ls='--'),
    dict(label='v5  Longs Only',        mult=3.0, sma_period=None, longs_only=True,  color='#fff176', lw=1.0, ls='--'),
    dict(label='v7  SMA200 + Longs',    mult=3.0, sma_period=200,  longs_only=True,  color='#80cbc4', lw=1.2, ls='-'),
    dict(label='v10 SMA200+Longs+2.5x ★', mult=2.5, sma_period=200, longs_only=True, color='#f9a825', lw=2.0, ls='-'),
]

bnh = INITIAL_EQ * close / close[0]

# ── Plot ─────────────────────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(15, 7))
fig.patch.set_facecolor('#0d0d0d')
ax.set_facecolor('#0d0d0d')

ax.plot(timestamps, bnh, color='#4fc3f7', linewidth=1.4,
        label='Buy & Hold', alpha=0.7, zorder=2)

for v in versions:
    res = backtest(mult=v['mult'], sma_period=v['sma_period'], longs_only=v['longs_only'])
    ts, eq = to_equity(res)
    ax.step(ts, eq, color=v['color'], linewidth=v['lw'],
            linestyle=v['ls'], where='post', label=v['label'], alpha=0.9, zorder=3)

ax.axhline(INITIAL_EQ, color='#444', linewidth=0.7, linestyle=':')

ax.set_ylabel('Portfolio Value (USD)', color='#cccccc', fontsize=11)
ax.set_xlabel('Date', color='#cccccc', fontsize=11)
ax.set_title('SuperTrend Flip Lines — Strategy Evolution vs Buy & Hold  |  ETHUSDT 1H',
             color='#eeeeee', fontsize=13, pad=12)
ax.tick_params(colors='#aaaaaa')
for sp in ax.spines.values(): sp.set_edgecolor('#333')
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x,_: f'${x:,.0f}'))
ax.legend(framealpha=0.2, labelcolor='white', facecolor='#1a1a1a',
          edgecolor='#555', fontsize=10, loc='upper left')

plt.tight_layout()
out = 'comparison_pnl.png'
plt.savefig(out, dpi=150, bbox_inches='tight', facecolor=fig.get_facecolor())
print(f'Saved → {out}')
