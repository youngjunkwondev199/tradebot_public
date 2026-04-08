"""
Reversion v1 — Bollinger Band mean reversion with basic TP.

Hypothesis:
  When price closes beyond the outer Bollinger Band (overextended), it tends
  to revert toward the middle band (SMA). Enter on the bar that closes outside
  the band; TP at the middle band; SL at a fixed ATR multiple beyond entry.

Entry:
  Long  : close < lower BB  (price below SMA - k*std)
  Short : close > upper BB  (price above SMA + k*std)

Exit:
  TP    : price reaches middle band (SMA)
  SL    : ATR-based fixed stop beyond entry
  Max hold: MAX_BARS candles

Parameters:
  BB_PERIOD   = 20     SMA and std window
  BB_K        = 2.0    band width in std devs
  ATR_PERIOD  = 14
  ATR_SL_MULT = 2.0    SL = entry ± ATR_SL_MULT * ATR

Status: exploratory — runs as __main__ only.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from shared.indicators import atr as calc_atr

# ---------------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------------
BB_PERIOD   = 20
BB_K        = 2.0
ATR_PERIOD  = 14
ATR_SL_MULT = 2.0
MAX_BARS    = 100


def run(df: pd.DataFrame) -> pd.DataFrame:
    """
    Run v1 Bollinger Band reversion on OHLCV data.

    Returns DataFrame with columns:
        entry_date, exit_date, entry_price, exit_price, return_pct, side, reason
    """
    close  = df['close']
    high   = df['high']
    low    = df['low']

    mid   = close.rolling(BB_PERIOD).mean()
    std   = close.rolling(BB_PERIOD).std(ddof=0)
    upper = mid + BB_K * std
    lower = mid - BB_K * std
    atr   = calc_atr(high, low, close, ATR_PERIOD)

    c   = close.values
    h   = high.values
    l   = low.values
    mid_v   = mid.values
    upper_v = upper.values
    lower_v = lower.values
    atr_v   = atr.values
    idx     = df.index
    n       = len(df)

    trades = []
    pos        = 0        # 1=long, -1=short, 0=flat
    entry_bar  = -1
    entry_p    = 0.0
    sl_p       = 0.0
    tp_p       = 0.0

    for bar in range(BB_PERIOD, n):
        if np.isnan(mid_v[bar]) or np.isnan(atr_v[bar]):
            continue

        if pos != 0:
            # Check TP / SL / max-hold
            if pos == 1:
                hit_tp = l[bar] <= tp_p  # TP = mid (below current, revert up)
                hit_sl = l[bar] <= sl_p
                # actually for long entry tp is mid which is ABOVE entry
                hit_tp = h[bar] >= tp_p
                hit_sl = l[bar] <= sl_p
                expired = (bar - entry_bar) >= MAX_BARS

                exit_p = None
                reason = None
                if hit_sl and (not hit_tp):
                    exit_p = sl_p; reason = 'sl'
                elif hit_tp:
                    exit_p = tp_p; reason = 'tp'
                elif expired:
                    exit_p = c[bar]; reason = 'expire'

                if exit_p is not None:
                    ret = (exit_p - entry_p) / entry_p * 100.0
                    trades.append(dict(
                        entry_date=idx[entry_bar], exit_date=idx[bar],
                        entry_price=entry_p, exit_price=exit_p,
                        return_pct=ret, side='long', reason=reason,
                    ))
                    pos = 0

            elif pos == -1:
                hit_tp = l[bar] <= tp_p
                hit_sl = h[bar] >= sl_p
                expired = (bar - entry_bar) >= MAX_BARS

                exit_p = None
                reason = None
                if hit_sl and (not hit_tp):
                    exit_p = sl_p; reason = 'sl'
                elif hit_tp:
                    exit_p = tp_p; reason = 'tp'
                elif expired:
                    exit_p = c[bar]; reason = 'expire'

                if exit_p is not None:
                    ret = (entry_p - exit_p) / entry_p * 100.0
                    trades.append(dict(
                        entry_date=idx[entry_bar], exit_date=idx[bar],
                        entry_price=entry_p, exit_price=exit_p,
                        return_pct=ret, side='short', reason=reason,
                    ))
                    pos = 0

        if pos == 0:
            if c[bar] < lower_v[bar]:
                # Long: expect reversion to mid
                pos       = 1
                entry_bar = bar
                entry_p   = c[bar]
                tp_p      = mid_v[bar]
                sl_p      = entry_p - ATR_SL_MULT * atr_v[bar]
            elif c[bar] > upper_v[bar]:
                # Short: expect reversion to mid
                pos       = -1
                entry_bar = bar
                entry_p   = c[bar]
                tp_p      = mid_v[bar]
                sl_p      = entry_p + ATR_SL_MULT * atr_v[bar]

    if not trades:
        return pd.DataFrame(columns=[
            'entry_date', 'exit_date', 'entry_price', 'exit_price',
            'return_pct', 'side', 'reason',
        ])
    return pd.DataFrame(trades)


# ---------------------------------------------------------------------------

def _print_metrics(trades: pd.DataFrame, label: str):
    if trades.empty:
        print(f"{label}: 0 trades"); return
    r = trades['return_pct'].values / 100.0
    equity = np.cumprod(1 + r)
    peak   = np.maximum.accumulate(equity)
    dd     = ((equity - peak) / peak).min()
    wins   = r[r > 0]; losses = r[r < 0]
    pf     = wins.sum() / abs(losses.sum()) if len(losses) > 0 else float('inf')
    sharpe = (r.mean() / r.std(ddof=1)) * np.sqrt(252 / 5) if r.std(ddof=1) > 0 else 0
    print(
        f"{label}: {len(trades)} trades | "
        f"return={equity[-1]-1:.1%} | sharpe={sharpe:.2f} | "
        f"dd={abs(dd):.1%} | pf={pf:.2f} | wr={len(wins)/len(r):.1%}"
    )
    print(f"  reasons: {trades['reason'].value_counts().to_dict()}")
    print(f"  sides:   {trades['side'].value_counts().to_dict()}")


if __name__ == '__main__':
    DATA_DIR = ROOT / 'data' / 'raw' / '1h'

    IS_START  = '2017-01-01'
    IS_END    = '2023-12-31'
    OOS_START = '2024-01-01'
    OOS_END   = '2026-04-01'

    for symbol in ['ETHUSDT', 'BTCUSDT']:
        csv = DATA_DIR / f'{symbol}_ohlcv.csv'
        if not csv.exists():
            print(f"[skip] {csv} not found"); continue

        df = pd.read_csv(csv, parse_dates=['timestamp'], index_col='timestamp')
        df.index = pd.to_datetime(df.index, utc=True)

        is_df  = df[(df.index >= IS_START)  & (df.index < OOS_START)].copy()
        oos_df = df[(df.index >= OOS_START) & (df.index < OOS_END)].copy()

        print(f"\n=== {symbol} ===")
        _print_metrics(run(is_df),  f'IS  ({IS_START}→{IS_END})')
        _print_metrics(run(oos_df), f'OOS ({OOS_START}→{OOS_END})')
