"""
Reversion edge research — explore market conditions that favor mean reversion.

Questions:
  1. Does ADX < threshold (low-trend regime) improve reversion win rate?
  2. Does high realized volatility (HV) improve or hurt reversion?
  3. Does ATR/price ratio (ranging vs trending) predict reversion success?
  4. Does v1_base perform better on certain hours-of-day or days-of-week?

Outputs:
  Prints summary tables per condition slice.
  Use results to define edge_condition.py for the reversion strategy.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from shared.indicators import atr as calc_atr
from strategies.reversion.research.v1_base import run as run_v1


# ---------------------------------------------------------------------------
# Indicators
# ---------------------------------------------------------------------------

def adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Average Directional Index."""
    atr_s = calc_atr(high, low, close, period)

    up   = high.diff()
    down = -low.diff()
    plus_dm  = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)

    alpha = 1 / period
    plus_di  = pd.Series(plus_dm,  index=close.index).ewm(alpha=alpha, adjust=False).mean() / atr_s * 100
    minus_di = pd.Series(minus_dm, index=close.index).ewm(alpha=alpha, adjust=False).mean() / atr_s * 100

    dx = (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan) * 100
    return dx.ewm(alpha=alpha, adjust=False).mean()


def hv(close: pd.Series, period: int = 20) -> pd.Series:
    """Historical volatility (annualised std of log returns)."""
    lr = np.log(close / close.shift(1))
    return lr.rolling(period).std() * np.sqrt(24 * 365)   # hourly → annual


# ---------------------------------------------------------------------------
# Slice trades by condition at entry bar
# ---------------------------------------------------------------------------

def _slice_metrics(trades: pd.DataFrame, df: pd.DataFrame, condition: pd.Series, label: str):
    """Print metrics for trades where condition was True at entry_date."""
    if trades.empty:
        print(f"  {label}: 0 trades"); return

    cond_at_entry = trades['entry_date'].map(
        lambda d: condition.get(d, False) if d in condition.index else False
    )
    sub = trades[cond_at_entry]
    rest = trades[~cond_at_entry]

    def _stats(t, tag):
        if t.empty:
            print(f"    {tag}: 0 trades"); return
        r = t['return_pct'].values / 100.0
        wr = (r > 0).mean()
        pf_val = r[r > 0].sum() / abs(r[r < 0].sum()) if (r < 0).any() else float('inf')
        print(f"    {tag}: n={len(t)} | wr={wr:.1%} | pf={pf_val:.2f} | mean={r.mean()*100:.2f}%")

    print(f"  [{label}]")
    _stats(sub,  "condition=True ")
    _stats(rest, "condition=False")


# ---------------------------------------------------------------------------

def analyze(symbol: str, df: pd.DataFrame):
    print(f"\n{'='*60}")
    print(f"Edge Research: {symbol}  ({len(df)} candles)")
    print(f"{'='*60}")

    trades = run_v1(df)
    print(f"Total trades: {len(trades)}")
    if trades.empty:
        return

    adx_s   = adx(df['high'], df['low'], df['close'], 14)
    hv_s    = hv(df['close'], 20)
    atr_s   = calc_atr(df['high'], df['low'], df['close'], 14)
    atr_pct = atr_s / df['close']

    # Condition 1: Low ADX (ranging market)
    for thresh in [20, 25, 30]:
        _slice_metrics(trades, df, adx_s < thresh, f"ADX < {thresh}")

    # Condition 2: Low HV (calm market)
    hv_med = hv_s.median()
    _slice_metrics(trades, df, hv_s < hv_med, f"HV < median ({hv_med:.2f})")

    # Condition 3: Low ATR/price ratio (tight range)
    atr_med = atr_pct.median()
    _slice_metrics(trades, df, atr_pct < atr_med, f"ATR/price < median ({atr_med:.4f})")

    # Condition 4: Hour of day
    print("  [Hour-of-day win rate]")
    if not trades.empty:
        trades2 = trades.copy()
        trades2['hour'] = pd.to_datetime(trades2['entry_date']).dt.hour
        trades2['win']  = trades2['return_pct'] > 0
        by_hour = trades2.groupby('hour')['win'].agg(['mean', 'count'])
        by_hour.columns = ['wr', 'n']
        best = by_hour[by_hour['n'] >= 3].sort_values('wr', ascending=False).head(5)
        print(best.to_string())

    # Condition 5: Combined — low ADX + low ATR/price
    combined = (adx_s < 25) & (atr_pct < atr_med)
    _slice_metrics(trades, df, combined, "ADX<25 AND ATR/price<median")


# ---------------------------------------------------------------------------

if __name__ == '__main__':
    DATA_DIR = ROOT / 'data' / 'raw' / '1h'

    IS_START  = '2017-01-01'
    OOS_START = '2024-01-01'

    for symbol in ['ETHUSDT', 'BTCUSDT', 'SOLUSDT']:
        csv = DATA_DIR / f'{symbol}_ohlcv.csv'
        if not csv.exists():
            print(f"[skip] {symbol} — {csv} not found"); continue

        df = pd.read_csv(csv, parse_dates=['timestamp'], index_col='timestamp')
        df.index = pd.to_datetime(df.index, utc=True)
        is_df = df[(df.index >= IS_START) & (df.index < OOS_START)].copy()

        analyze(symbol, is_df)

    print("\n[done] Use above to decide edge_condition thresholds.")
