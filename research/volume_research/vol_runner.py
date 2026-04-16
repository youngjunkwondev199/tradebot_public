"""
Reusable runner for combined ST + Rev multi-asset OOS backtest.

Callable as a function: run_combined(st_class, rev_class, assets=None, label="")
Returns: {symbol: {"sharpe": ..., "dd": ..., "n_trades": ..., "ret": ...}}
"""

import sys
import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "strategies" / "supertrend" / "validation"))

from walk_forward import get_ohlcv, compute_metrics

OOS_START = "2024-01-01"
OOS_END   = "2026-04-01"
DEFAULT_ASSETS = ["ETHUSDT", "BTCUSDT", "SOLUSDT", "UNIUSDT"]

ST_TF  = "1h"
REV_TF = "4h"
SMA_PERIOD = 200


def fetch_and_slice(symbol: str, timeframe: str) -> pd.DataFrame:
    df = get_ohlcv(symbol, OOS_START, OOS_END, timeframe)
    return df[
        (df.index >= pd.Timestamp(OOS_START, tz="UTC")) &
        (df.index <  pd.Timestamp(OOS_END,   tz="UTC"))
    ].copy()


def build_sma200(df_1h: pd.DataFrame) -> pd.Series:
    return df_1h['close'].rolling(SMA_PERIOD, min_periods=SMA_PERIOD).mean()


def regime_at(entry_dates: pd.DatetimeIndex, df_1h: pd.DataFrame, sma200: pd.Series) -> pd.Series:
    sma_at_entry   = sma200.reindex(sma200.index.union(entry_dates)).ffill().reindex(entry_dates)
    close_at_entry = df_1h['close'].reindex(df_1h.index.union(entry_dates)).ffill().reindex(entry_dates)
    return close_at_entry > sma_at_entry


def combine_trades(st_trades: pd.DataFrame, rev_trades: pd.DataFrame) -> pd.DataFrame:
    parts = []
    if not st_trades.empty:
        parts.append(st_trades[["entry_date", "exit_date", "return_pct"]].assign(strategy="ST"))
    if not rev_trades.empty:
        parts.append(rev_trades[["entry_date", "exit_date", "return_pct"]].assign(strategy="Rev"))
    if not parts:
        return pd.DataFrame(columns=["entry_date", "exit_date", "return_pct", "strategy"])
    return pd.concat(parts, ignore_index=True).sort_values("entry_date").reset_index(drop=True)


def run_combined(st_class, rev_class, assets=None, label=""):
    if assets is None:
        assets = DEFAULT_ASSETS

    lbl = f"  {label}" if label else ""
    print("=" * 72)
    print(f"  Combined Test: {st_class.__name__} + {rev_class.__name__}  [regime-routed]{lbl}")
    print(f"  Period : {OOS_START}  ->  {OOS_END}")
    print(f"  Assets : {', '.join(assets)}")
    print("=" * 72)

    rows = []
    results = {}

    for symbol in assets:
        print(f"\n[{symbol}]")

        df_1h = fetch_and_slice(symbol, ST_TF)
        df_4h = fetch_and_slice(symbol, REV_TF)

        bnh = round((df_1h['close'].iloc[-1] / df_1h['close'].iloc[0] - 1) * 100, 2)

        sma200 = build_sma200(df_1h)

        st_trades_all = st_class().run(df_1h)

        rev_trades_all = rev_class().run(df_4h)

        if not rev_trades_all.empty:
            entry_dates   = pd.DatetimeIndex(rev_trades_all['entry_date'])
            bull_at_entry = regime_at(entry_dates, df_1h, sma200)
            rev_trades    = rev_trades_all[~bull_at_entry.values].copy()
        else:
            rev_trades = rev_trades_all.copy()

        st_trades = st_trades_all

        combined = combine_trades(st_trades, rev_trades)
        metrics  = compute_metrics(combined)
        st_m     = compute_metrics(st_trades)
        rev_m    = compute_metrics(rev_trades)

        n_rev_filtered = len(rev_trades_all) - len(rev_trades)

        print(
            f"  ST  : {st_m['n_trades']:>3} trades  |  "
            f"Return: {st_m['total_return_pct']:>7.2f}%  |  "
            f"Sharpe: {str(st_m['sharpe'] or 'N/A'):>6}  |  "
            f"DD: {st_m['max_drawdown_pct']}%"
        )
        print(
            f"  Rev : {rev_m['n_trades']:>3} trades  |  "
            f"Return: {rev_m['total_return_pct']:>7.2f}%  |  "
            f"Sharpe: {str(rev_m['sharpe'] or 'N/A'):>6}  |  "
            f"DD: {rev_m['max_drawdown_pct']}%  "
            f"(filtered {n_rev_filtered} bull-regime trades)"
        )
        print(
            f"  Comb: {metrics['n_trades']:>3} trades  |  "
            f"Return: {metrics['total_return_pct']:>7.2f}%  |  "
            f"Sharpe: {str(metrics['sharpe'] or 'N/A'):>6}  |  "
            f"DD: {metrics['max_drawdown_pct']}%  |  "
            f"B&H: {bnh}%"
        )

        rows.append({
            "Asset":        symbol,
            "ST Trades":    st_m["n_trades"],
            "ST Ret%":      st_m["total_return_pct"],
            "Rev Trades":   rev_m["n_trades"],
            "Rev Ret%":     rev_m["total_return_pct"],
            "Comb Trades":  metrics["n_trades"],
            "Comb Ret%":    metrics["total_return_pct"],
            "Sharpe":       metrics["sharpe"],
            "DD%":          metrics["max_drawdown_pct"],
            "B&H%":         bnh,
        })

        results[symbol] = {
            "sharpe":   metrics["sharpe"],
            "dd":       metrics["max_drawdown_pct"],
            "n_trades": metrics["n_trades"],
            "ret":      metrics["total_return_pct"],
            "st_trades": st_m["n_trades"],
            "rev_trades": rev_m["n_trades"],
        }

    # Summary table
    print()
    print("=" * 72)
    print(f"  SUMMARY  --  {OOS_START} to {OOS_END}  [regime-routed]{lbl}")
    print("=" * 72)
    hdr = (f"{'Asset':<10} {'ST%':>6} {'Rev%':>6} {'CombN':>6} "
           f"{'Comb%':>8} {'Sharpe':>7} {'DD%':>6} {'B&H%':>7} {'vs B&H':>8}")
    print(hdr)
    print("-" * 72)
    for r in rows:
        vs_bnh = round(r['Comb Ret%'] - r['B&H%'], 2)
        sign   = "+" if vs_bnh >= 0 else ""
        print(
            f"{r['Asset']:<10} "
            f"{r['ST Ret%']:>6.1f} "
            f"{r['Rev Ret%']:>6.1f} "
            f"{r['Comb Trades']:>6} "
            f"{r['Comb Ret%']:>8.2f} "
            f"{str(r['Sharpe']):>7} "
            f"{r['DD%']:>6} "
            f"{r['B&H%']:>7} "
            f"{sign}{vs_bnh:>7.2f}"
        )
    print("=" * 72)

    total_comb = sum(r['Comb Ret%'] for r in rows)
    total_bnh  = sum(r['B&H%']     for r in rows)
    sharpe_vals = [r['Sharpe'] for r in rows if r['Sharpe'] is not None]
    avg_sharpe  = round(sum(sharpe_vals) / len(sharpe_vals), 3) if sharpe_vals else None
    dd_vals     = [r['DD%'] for r in rows if r['DD%'] is not None]
    avg_dd      = round(sum(dd_vals) / len(dd_vals), 2) if dd_vals else None

    print(
        f"{'TOTAL':<10} {'':>6} {'':>6} {'':>6} "
        f"{total_comb:>8.2f} {'':>7} {'':>6} "
        f"{total_bnh:>7.2f} "
        f"{'+' if total_comb - total_bnh >= 0 else ''}{total_comb - total_bnh:>7.2f}"
    )
    print(f"  Avg Sharpe: {avg_sharpe}  |  Avg DD: {avg_dd}%")
    print("=" * 72)

    return results
