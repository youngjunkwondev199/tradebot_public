#!/usr/bin/env python3
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ATR_PERIOD  = 10
MULTIPLIER  = 3.0
MAX_BARS    = 400
INITIAL_EQ  = 10_000
DATA_PATH   = '../backtest/data/raw/1h/ETHUSDT_ohlcv.csv'

df = pd.read_csv(DATA_PATH)
df.columns = df.columns.str.lower()
df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
df.sort_values('timestamp', inplace=True)
df.reset_index(drop=True, inplace=True)

close = df['close'].values.astype(np.float64)
high  = df['high'].values.astype(np.float64)
low   = df['low'].values.astype(np.float64)
n     = len(df)

def calc_supertrend(high, low, close, period=10, mult=3.0):
    n = len(close)
    tr = np.empty(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i]-low[i], abs(high[i]-close[i-1]), abs(low[i]-close[i-1]))
    atr = np.empty(n)
    atr[0] = tr[0]
    for i in range(1, n):
        atr[i] = (atr[i-1]*(period-1) + tr[i]) / period
    hl2 = (high+low)/2.0
    fu = np.empty(n); fl = np.empty(n)
    trend = np.empty(n); direction = np.empty(n, dtype=np.int8)
    fu[0] = hl2[0]+mult*atr[0]; fl[0] = hl2[0]-mult*atr[0]
    direction[0] = 1; trend[0] = fl[0]
    for i in range(1, n):
        bu = hl2[i]+mult*atr[i]; bl = hl2[i]-mult*atr[i]
        fu[i] = bu if (bu<fu[i-1] or close[i-1]>fu[i-1]) else fu[i-1]
        fl[i] = bl if (bl>fl[i-1] or close[i-1]<fl[i-1]) else fl[i-1]
        if direction[i-1]==1:
            if close[i]<fl[i]: direction[i]=-1; trend[i]=fu[i]
            else:               direction[i]=1;  trend[i]=fl[i]
        else:
            if close[i]>fu[i]: direction[i]=1;  trend[i]=fl[i]
            else:               direction[i]=-1; trend[i]=fu[i]
    return trend, direction

trend_arr, dir_arr = calc_supertrend(high, low, close, ATR_PERIOD, MULTIPLIER)
f_bull = np.zeros(n, dtype=bool); f_bear = np.zeros(n, dtype=bool)
for i in range(1, n):
    if dir_arr[i]==1  and dir_arr[i-1]==-1: f_bull[i]=True
    elif dir_arr[i]==-1 and dir_arr[i-1]==1: f_bear[i]=True

fl_y=[]; fl_type=[]; fl_start=[]
pos=0; entry_price=0.0; entry_bar=-1; trades=[]

for bar in range(n):
    if f_bull[bar]: fl_y.append(trend_arr[bar]); fl_type.append(1);  fl_start.append(bar)
    if f_bear[bar]: fl_y.append(trend_arr[bar]); fl_type.append(-1); fl_start.append(bar)
    tp_price = None
    i = len(fl_y)-1
    while i >= 0:
        y=fl_y[i]; typ=fl_type[i]; st=fl_start[i]
        hit = (typ==1 and low[bar]<=y) or (typ==-1 and high[bar]>=y)
        aged = (bar-st) >= MAX_BARS
        if hit and pos!=0:
            if pos==1  and typ==-1 and y>entry_price:
                if tp_price is None or y<tp_price: tp_price=y
            elif pos==-1 and typ==1  and y<entry_price:
                if tp_price is None or y>tp_price: tp_price=y
        if hit or aged: del fl_y[i]; del fl_type[i]; del fl_start[i]
        i -= 1
    if tp_price is not None:
        pnl=(tp_price-entry_price)/entry_price*pos
        trades.append(dict(bar=bar, pnl=pnl)); pos=0
    if f_bull[bar] and pos!=1:
        if pos==-1:
            pnl=(entry_price-close[bar])/entry_price
            trades.append(dict(bar=bar, pnl=pnl))
        pos=1; entry_price=close[bar]; entry_bar=bar
    elif f_bear[bar] and pos!=-1:
        if pos==1:
            pnl=(close[bar]-entry_price)/entry_price
            trades.append(dict(bar=bar, pnl=pnl))
        pos=-1; entry_price=close[bar]; entry_bar=bar
if pos!=0:
    pnl=(close[-1]-entry_price)/entry_price*pos
    trades.append(dict(bar=n-1, pnl=pnl))

# Strategy equity curve (trade-resolution, mapped to bar timestamps)
res = pd.DataFrame(trades)
pnls = res['pnl'].values
eq = np.empty(len(pnls)+1); eq[0]=INITIAL_EQ
for i,p in enumerate(pnls): eq[i+1]=eq[i]*(1+p)

trade_bars = np.array([0]+list(res['bar'].values))
trade_timestamps = df['timestamp'].iloc[trade_bars].values

# Buy-and-hold equity curve (bar-resolution)
bnh_eq = INITIAL_EQ * close / close[0]

# ── Plot ──────────────────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(14, 6))
fig.patch.set_facecolor('#0d0d0d')
ax.set_facecolor('#0d0d0d')

timestamps = df['timestamp'].values

ax.plot(timestamps, bnh_eq,
        color='#4fc3f7', linewidth=1.2, label='Buy & Hold', alpha=0.85)
ax.step(trade_timestamps, eq,
        color='#f9a825', linewidth=1.5, where='post', label='SuperTrend Flip Lines')

ax.axhline(INITIAL_EQ, color='#555', linewidth=0.8, linestyle='--')

ax.set_ylabel('Portfolio Value (USD)', color='#cccccc', fontsize=11)
ax.set_xlabel('Date', color='#cccccc', fontsize=11)
ax.set_title('SuperTrend Flip Lines  vs  Buy & Hold  —  ETHUSDT 1H',
             color='#eeeeee', fontsize=13, pad=12)

ax.tick_params(colors='#aaaaaa')
for spine in ax.spines.values(): spine.set_edgecolor('#333')
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x,_: f'${x:,.0f}'))

legend = ax.legend(framealpha=0.15, labelcolor='white',
                   facecolor='#1a1a1a', edgecolor='#444', fontsize=11)

plt.tight_layout()
out = 'v1_pnl_vs_bnh.png'
plt.savefig(out, dpi=150, bbox_inches='tight', facecolor=fig.get_facecolor())
print(f'Saved → {out}')
