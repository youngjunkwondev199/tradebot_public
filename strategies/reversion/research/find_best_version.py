"""
Find Best Reversion Version with 1h 200MA Gate

Tests v3–v9 on 10 coins across IS + OOS with bear-regime filter:
  gate = close_1h < SMA200_1h at trade entry

1h data source: local data/raw/1h/ if present, else ccxt (cached in results/cache/).
"""

import sys
import importlib
import json
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]   # trading_system/
sys.path.insert(0, str(ROOT))

CACHE_DIR = Path(__file__).resolve().parents[2] / "validation" / "results" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

DATA_DIR_1H = ROOT / "data" / "raw" / "1h"
DATA_DIR_4H = ROOT / "data" / "raw" / "4h"

IS_START  = "2017-01-01"
IS_END    = "2023-12-31"
OOS_START = "2024-01-01"
OOS_END   = "2026-04-01"

ASSETS = [
    "ETHUSDT", "BTCUSDT", "SOLUSDT", "UNIUSDT",
    "BNBUSDT", "XRPUSDT", "ADAUSDT", "AVAXUSDT", "DOTUSDT", "LINKUSDT",
]

VERSIONS = [
    ("v3", "strategies.reversion.research.versions.v3_class",  "ReversionV3"),
    ("v4", "strategies.reversion.research.versions.v4_class",  "ReversionV4"),
    ("v5", "strategies.reversion.research.versions.v5_class",  "ReversionV5"),
    ("v6", "strategies.reversion.research.versions.v6_class",  "ReversionV6"),
    ("v7", "strategies.reversion.research.versions.v7_class",  "ReversionV7"),
    ("v8", "strategies.reversion.research.versions.v8_class",  "ReversionV8"),
    ("v9", "strategies.reversion.research.versions.v9_class",  "ReversionV9"),
]

SMA_PERIOD = 200


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def _load_local(symbol: str, tf: str) -> pd.DataFrame | None:
    d = DATA_DIR_1H if tf == "1h" else DATA_DIR_4H
    f = d / f"{symbol}_ohlcv.csv"
    if not f.exists():
        return None
    df = pd.read_csv(f, index_col=0, parse_dates=True)
    df.index = pd.to_datetime(df.index, utc=True)
    return df


def _fetch_ccxt(symbol: str, tf: str, start: str, end: str) -> pd.DataFrame:
    import ccxt
    cache_f = CACHE_DIR / f"{symbol}_{tf}_{start}_{end}.csv"
    if cache_f.exists():
        df = pd.read_csv(cache_f, index_col=0, parse_dates=True)
        df.index = pd.to_datetime(df.index, utc=True)
        return df
    print(f"  [fetch] {symbol} {tf} via ccxt …")
    exchange = ccxt.binance({"enableRateLimit": True})
    since    = exchange.parse8601(f"{start}T00:00:00Z")
    end_ts   = exchange.parse8601(f"{end}T00:00:00Z")
    step     = {"1h": 3_600_000, "4h": 14_400_000}[tf]
    rows = []
    cur  = since
    while cur < end_ts:
        batch = exchange.fetch_ohlcv(symbol, tf, since=cur, limit=1000)
        if not batch:
            break
        rows.extend(batch)
        cur = batch[-1][0] + step
    df = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.set_index("timestamp").sort_index()
    df = df[df.index < pd.Timestamp(end, tz="UTC")]
    df.to_csv(cache_f)
    return df


def get_ohlcv(symbol: str, tf: str, start: str, end: str) -> pd.DataFrame:
    df = _load_local(symbol, tf)
    if df is None:
        df = _fetch_ccxt(symbol, tf, start, end)
    ts_start = pd.Timestamp(start, tz="UTC")
    ts_end   = pd.Timestamp(end,   tz="UTC")
    return df[(df.index >= ts_start) & (df.index < ts_end)].copy()


# ---------------------------------------------------------------------------
# Gate helpers
# ---------------------------------------------------------------------------

def build_bear_gate(df_1h: pd.DataFrame) -> pd.Series:
    """Boolean Series on 1h index: True = bear regime (close < SMA200)."""
    sma = df_1h["close"].rolling(SMA_PERIOD, min_periods=SMA_PERIOD).mean()
    return df_1h["close"] < sma


def apply_gate(trades: pd.DataFrame, df_1h: pd.DataFrame) -> pd.DataFrame:
    """Keep only trades whose entry_date was in bear regime."""
    if trades.empty:
        return trades
    gate = build_bear_gate(df_1h)
    entry_dates = pd.DatetimeIndex(trades["entry_date"])
    # asof lookup: last known gate value at or before each entry_date
    gate_aligned = gate.reindex(gate.index.union(entry_dates)).ffill().reindex(entry_dates)
    return trades[gate_aligned.values].copy()


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def compute_metrics(trades: pd.DataFrame) -> dict:
    if trades is None or trades.empty:
        return {"n_trades": 0, "total_return_pct": 0.0,
                "sharpe": None, "max_drawdown_pct": None,
                "win_rate": None, "profit_factor": None}
    r = trades["return_pct"].values / 100.0
    equity   = np.cumprod(1 + r)
    total_r  = equity[-1] - 1
    mean_r   = np.mean(r)
    std_r    = np.std(r, ddof=1) if len(r) > 1 else 1e-9
    sharpe   = (mean_r / std_r) * np.sqrt(252 / 5)
    peak     = np.maximum.accumulate(equity)
    max_dd   = float(((equity - peak) / peak).min())
    wins     = r[r > 0]; losses = r[r < 0]
    win_rate = len(wins) / len(r)
    gp       = wins.sum()   if len(wins)   > 0 else 0.0
    gl       = abs(losses.sum()) if len(losses) > 0 else 1e-9
    return {
        "n_trades":         len(trades),
        "total_return_pct": round(total_r * 100, 2),
        "sharpe":           round(sharpe, 3),
        "max_drawdown_pct": round(abs(max_dd) * 100, 2),
        "win_rate":         round(win_rate * 100, 2),
        "profit_factor":    round(gp / gl, 3),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run_version(tag: str, module_path: str, class_name: str,
                df_4h: pd.DataFrame, df_1h: pd.DataFrame) -> dict:
    mod = importlib.import_module(module_path)
    cls = getattr(mod, class_name)
    trades_all = cls().run(df_4h)
    trades_gated = apply_gate(trades_all, df_1h)
    return {
        "all":   compute_metrics(trades_all),
        "gated": compute_metrics(trades_gated),
    }


def fmt(v, w=7, d=2):
    if v is None:
        return f"{'N/A':>{w}}"
    return f"{v:>{w}.{d}f}"


def print_table(results: dict, period_label: str):
    versions = list(next(iter(results.values())).keys())
    print(f"\n{'='*100}")
    print(f"  {period_label}  |  1h SMA200 gate applied  |  10 assets")
    print(f"{'='*100}")
    # Header
    hdr = f"{'Asset':<10}"
    for v in versions:
        hdr += f"  {v:>25}"
    print(hdr)
    sub = f"{'':10}"
    for _ in versions:
        sub += f"  {'Trades':>6} {'Ret%':>7} {'Sharpe':>7} {'DD%':>5}"
    print(sub)
    print("-" * 100)

    sharpe_totals = {v: [] for v in versions}
    ret_totals    = {v: 0.0 for v in versions}
    trade_totals  = {v: 0 for v in versions}

    for asset in ASSETS:
        row = f"{asset:<10}"
        for v in versions:
            m = results[asset][v]["gated"]
            row += (f"  {m['n_trades']:>6} "
                    f"{fmt(m['total_return_pct'])}"
                    f"{fmt(m['sharpe'])}"
                    f"{fmt(m['max_drawdown_pct'], w=5, d=1)}")
            if m["sharpe"] is not None:
                sharpe_totals[v].append(m["sharpe"])
            ret_totals[v]   += m["total_return_pct"]
            trade_totals[v] += m["n_trades"]
        print(row)

    print("-" * 100)
    row = f"{'TOTAL/AVG':<10}"
    for v in versions:
        avg_sharpe = np.mean(sharpe_totals[v]) if sharpe_totals[v] else 0
        row += (f"  {trade_totals[v]:>6} "
                f"{fmt(ret_totals[v])}"
                f"{fmt(avg_sharpe)}"
                f"{'':>5}")
    print(row)
    print(f"{'='*100}")


def main():
    print("=" * 100)
    print(f"  Reversion: Find Best Version — 1h 200MA Gate")
    print(f"  Versions : {', '.join(v for v,_,_ in VERSIONS)}")
    print(f"  Assets   : {', '.join(ASSETS)}")
    print(f"  IS       : {IS_START} → {IS_END}")
    print(f"  OOS      : {OOS_START} → {OOS_END}")
    print("=" * 100)

    # Pre-load data for all assets
    print("\n[1/3] Loading data …")
    data = {}
    for sym in ASSETS:
        print(f"  {sym} …", end=" ", flush=True)
        df_4h_full = get_ohlcv(sym, "4h", IS_START, OOS_END)
        df_1h_full = get_ohlcv(sym, "1h", IS_START, OOS_END)
        data[sym] = {"4h": df_4h_full, "1h": df_1h_full}
        print(f"4h:{len(df_4h_full)} bars  1h:{len(df_1h_full)} bars")

    # Run all versions on each asset × period
    print("\n[2/3] Running strategies …")

    def slice_period(sym, start, end):
        ts_s, ts_e = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
        return (data[sym]["4h"][(data[sym]["4h"].index >= ts_s) & (data[sym]["4h"].index < ts_e)].copy(),
                data[sym]["1h"][(data[sym]["1h"].index >= ts_s) & (data[sym]["1h"].index < ts_e)].copy())

    is_results  = {sym: {} for sym in ASSETS}
    oos_results = {sym: {} for sym in ASSETS}
    full_results = {sym: {} for sym in ASSETS}

    for tag, mod_path, cls_name in VERSIONS:
        print(f"\n  {tag} ({cls_name})")
        for sym in ASSETS:
            # IS
            df4, df1 = slice_period(sym, IS_START, IS_END)
            is_results[sym][tag]  = run_version(tag, mod_path, cls_name, df4, df1)
            # OOS
            df4, df1 = slice_period(sym, OOS_START, OOS_END)
            oos_results[sym][tag] = run_version(tag, mod_path, cls_name, df4, df1)
            # Full
            df4, df1 = slice_period(sym, IS_START, OOS_END)
            full_results[sym][tag] = run_version(tag, mod_path, cls_name, df4, df1)
            n_is  = is_results[sym][tag]["gated"]["n_trades"]
            n_oos = oos_results[sym][tag]["gated"]["n_trades"]
            print(f"    {sym}: IS={n_is:>3} trades  OOS={n_oos:>3} trades")

    print("\n[3/3] Results")

    print_table(is_results,   f"IS  ({IS_START} → {IS_END})")
    print_table(oos_results,  f"OOS ({OOS_START} → {OOS_END})")
    print_table(full_results, f"FULL ({IS_START} → {OOS_END})")

    # Ranking for both OOS and FULL period — median Sharpe, min 3 trades/asset
    MIN_TRADES_FOR_SHARPE = 3

    def print_ranking(label, result_dict):
        print(f"\n  === {label} Ranking (gated, min 3 trades/asset) ===")
        ranking = []
        for tag, _, _ in VERSIONS:
            sharpes = [result_dict[s][tag]["gated"]["sharpe"]
                       for s in ASSETS
                       if (result_dict[s][tag]["gated"]["sharpe"] is not None
                           and result_dict[s][tag]["gated"]["n_trades"] >= MIN_TRADES_FOR_SHARPE)]
            med_sh  = float(np.median(sharpes)) if sharpes else 0.0
            avg_sh  = float(np.mean(sharpes))   if sharpes else 0.0
            tot_ret = sum(result_dict[s][tag]["gated"]["total_return_pct"] for s in ASSETS)
            tot_tr  = sum(result_dict[s][tag]["gated"]["n_trades"] for s in ASSETS)
            n_q     = len(sharpes)
            ranking.append((tag, med_sh, avg_sh, tot_ret, tot_tr, n_q))
        ranking.sort(key=lambda x: (x[5], x[1]), reverse=True)
        print(f"  {'Version':<8} {'Med Sharpe':>12} {'Avg Sharpe':>12} {'Total Ret%':>12} {'Trades':>8} {'Assets≥3tr':>11}")
        print("  " + "-" * 65)
        for i, (tag, med_sh, avg_sh, ret, tr, n_q) in enumerate(ranking):
            mark = " ← BEST" if i == 0 else ""
            print(f"  {tag:<8} {med_sh:>12.3f} {avg_sh:>12.3f} {ret:>12.2f} {tr:>8} {n_q:>11}{mark}")

    print_ranking(f"OOS  ({OOS_START} → {OOS_END})",  oos_results)
    print_ranking(f"FULL ({IS_START} → {OOS_END})", full_results)

    # Save JSON
    out = Path(__file__).parent / "find_best_version_results.json"
    with open(out, "w") as f:
        json.dump({
            "run_timestamp": datetime.now(timezone.utc).isoformat(),
            "is":  {sym: {tag: v for tag, v in is_results[sym].items()}  for sym in ASSETS},
            "oos": {sym: {tag: v for tag, v in oos_results[sym].items()} for sym in ASSETS},
        }, f, indent=2, default=lambda x: None if x != x else x)
    print(f"\n[saved] {out}")


if __name__ == "__main__":
    main()
