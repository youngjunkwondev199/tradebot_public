"""
Walk-Forward Out-of-Sample Validation
Parameterized by --version, --strategy-class, and --strategy-module.

Usage:
    # Production (default — runs against strategy.py)
    python walk_forward.py --version v18 --strategy-class SupertrendV18

    # Research candidate (before promotion to strategy.py)
    python walk_forward.py --version v21 \\
        --strategy-module strategies.supertrend.research.versions.v21_trailing_stop_class \\
        --strategy-class SupertrendV21

Output:
    results/wf_{VERSION}.json
    results/wf_{VERSION}_summary.md
    (timestamp-suffixed if file already exists)
"""

import sys
import json
import argparse
import importlib
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import numpy as np

# ---------------------------------------------------------------------------
# Path setup
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[3]   # trading_system/
sys.path.insert(0, str(ROOT))

try:
    from data.fetcher import fetch_ohlcv
except ImportError:
    fetch_ohlcv = None

RESULTS_DIR = Path(__file__).parent / "results"
CACHE_DIR = RESULTS_DIR / "cache"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Fixed config (per validation spec — no refitting allowed)
# ---------------------------------------------------------------------------
SYMBOL    = "ETHUSDT"
TIMEFRAME = "1h"
IS_START  = "2017-01-01"
IS_END    = "2023-12-31"
OOS_START = "2024-01-01"
OOS_END   = "2026-04-01"

ACCEPTANCE = {
    "min_sharpe":   0.8,
    "max_drawdown": 0.25,   # 25%
    "min_trades":   10,
}

# ---------------------------------------------------------------------------
# Data fetching
# ---------------------------------------------------------------------------

def get_ohlcv(symbol: str, start: str, end: str, timeframe: str = "1h") -> pd.DataFrame:
    cache_file = CACHE_DIR / f"{symbol}_{timeframe}_{start}_{end}.csv"

    if cache_file.exists():
        print(f"[cache] Loading {cache_file.name}")
        df = pd.read_csv(cache_file, index_col=0, parse_dates=True)
        df.index = pd.to_datetime(df.index, utc=True)
        return df

    print(f"[fetch] Downloading {symbol} {timeframe} {start}→{end}")

    if fetch_ohlcv is not None:
        try:
            df = fetch_ohlcv(symbol=symbol, start=start, end=end, timeframe=timeframe)
        except (NotImplementedError, TypeError):
            df = _fetch_via_ccxt(symbol, start, end, timeframe)
    else:
        df = _fetch_via_ccxt(symbol, start, end, timeframe)

    df.to_csv(cache_file)
    return df


def _fetch_via_ccxt(symbol: str, start: str, end: str, timeframe: str) -> pd.DataFrame:
    try:
        import ccxt
    except ImportError:
        raise ImportError("ccxt not installed. Run: pip install ccxt")

    exchange = ccxt.binance({"enableRateLimit": True})
    since    = exchange.parse8601(f"{start}T00:00:00Z")
    end_ts   = exchange.parse8601(f"{end}T00:00:00Z")

    tf_ms = {"1d": 86_400_000, "4h": 14_400_000, "1h": 3_600_000}
    step  = tf_ms[timeframe]

    all_ohlcv = []
    current   = since
    while current < end_ts:
        batch = exchange.fetch_ohlcv(symbol, timeframe, since=current, limit=1000)
        if not batch:
            break
        all_ohlcv.extend(batch)
        current = batch[-1][0] + step

    df = pd.DataFrame(all_ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.set_index("timestamp").sort_index()
    df = df[df.index < pd.Timestamp(end, tz="UTC")]
    return df


# ---------------------------------------------------------------------------
# Strategy runner
# ---------------------------------------------------------------------------

def run_strategy(df: pd.DataFrame, StrategyClass) -> pd.DataFrame:
    strategy = StrategyClass()
    return strategy.run(df)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def compute_metrics(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {
            "n_trades": 0,
            "total_return_pct": 0.0,
            "sharpe": None,
            "max_drawdown_pct": None,
            "win_rate": None,
            "profit_factor": None,
        }

    returns = trades["return_pct"].values / 100.0

    equity       = np.cumprod(1 + returns)
    total_return = equity[-1] - 1

    mean_r = np.mean(returns)
    std_r  = np.std(returns, ddof=1) if len(returns) > 1 else 1e-9

    # Annualize by actual trade frequency, not a hardcoded constant.
    # Minimum floor of 4 weeks to avoid division by near-zero on tiny samples.
    t0 = pd.to_datetime(trades["entry_date"].min())
    t1 = pd.to_datetime(trades["exit_date"].max())
    years = max((t1 - t0).total_seconds() / (365.25 * 86400), 1 / 13)
    trades_per_year = len(trades) / years
    sharpe = (mean_r / std_r) * np.sqrt(trades_per_year)

    peak     = np.maximum.accumulate(equity)
    drawdown = (equity - peak) / peak
    max_dd   = float(drawdown.min())

    wins   = returns[returns > 0]
    losses = returns[returns < 0]
    win_rate = len(wins) / len(returns)

    gross_profit = wins.sum()   if len(wins)   > 0 else 0
    gross_loss   = abs(losses.sum()) if len(losses) > 0 else 1e-9
    profit_factor = gross_profit / gross_loss

    return {
        "n_trades":        len(trades),
        "total_return_pct": round(total_return * 100, 2),
        "sharpe":          round(sharpe, 3),
        "max_drawdown_pct": round(abs(max_dd) * 100, 2),
        "win_rate":        round(win_rate * 100, 2),
        "profit_factor":   round(profit_factor, 3),
    }


def check_acceptance(metrics: dict, criteria: dict) -> dict:
    results = {}
    results["sharpe_pass"] = bool(
        metrics["sharpe"] is not None and metrics["sharpe"] >= criteria["min_sharpe"]
    )
    results["drawdown_pass"] = bool(
        metrics["max_drawdown_pct"] is not None
        and metrics["max_drawdown_pct"] <= criteria["max_drawdown"] * 100
    )
    results["min_trades_pass"] = bool(metrics["n_trades"] >= criteria["min_trades"])
    results["overall_pass"]    = bool(all(results.values()))
    return results


# ---------------------------------------------------------------------------
# Walk-forward runner
# ---------------------------------------------------------------------------

def load_strategy_class(module_path: str, class_name: str):
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def run_walk_forward(VERSION: str, STRATEGY_CLASS: str,
                     STRATEGY_MODULE: str = "strategies.supertrend.strategy"):
    StrategyClass = load_strategy_class(STRATEGY_MODULE, STRATEGY_CLASS)

    print("=" * 60)
    print(f"Supertrend {VERSION} ({STRATEGY_CLASS}) — Walk-Forward OOS Validation")
    print(f"Module : {STRATEGY_MODULE}")
    print(f"Symbol : {SYMBOL}  |  Timeframe: {TIMEFRAME}")
    print(f"IS     : {IS_START} → {IS_END}")
    print(f"OOS    : {OOS_START} → {OOS_END}")
    print("=" * 60)

    full_df = get_ohlcv(SYMBOL, IS_START, OOS_END, TIMEFRAME)
    print(f"[data] Loaded {len(full_df)} candles  ({IS_START} → {OOS_END})")

    is_df  = full_df[full_df.index < pd.Timestamp(OOS_START, tz="UTC")].copy()
    oos_df = full_df[
        (full_df.index >= pd.Timestamp(OOS_START, tz="UTC")) &
        (full_df.index <  pd.Timestamp(OOS_END,   tz="UTC"))
    ].copy()

    print(f"[split] IS candles : {len(is_df)}  |  OOS candles: {len(oos_df)}")

    print(f"\n[IS] Running {STRATEGY_CLASS} on in-sample data...")
    is_trades  = run_strategy(is_df, StrategyClass)
    is_metrics = compute_metrics(is_trades)
    print(f"[IS] Trades: {is_metrics['n_trades']}  |  "
          f"Return: {is_metrics['total_return_pct']}%  |  "
          f"Sharpe: {is_metrics['sharpe']}  |  "
          f"MaxDD: {is_metrics['max_drawdown_pct']}%")

    print(f"\n[OOS] Running {STRATEGY_CLASS} on out-of-sample data...")
    oos_trades  = run_strategy(oos_df, StrategyClass)
    oos_metrics = compute_metrics(oos_trades)
    print(f"[OOS] Trades: {oos_metrics['n_trades']}  |  "
          f"Return: {oos_metrics['total_return_pct']}%  |  "
          f"Sharpe: {oos_metrics['sharpe']}  |  "
          f"MaxDD: {oos_metrics['max_drawdown_pct']}%")

    wfe = None
    if is_metrics["sharpe"] and oos_metrics["sharpe"]:
        wfe = round(oos_metrics["sharpe"] / is_metrics["sharpe"], 3)
        print(f"\n[WFE] OOS Sharpe / IS Sharpe = {wfe:.3f}")

    acceptance = check_acceptance(oos_metrics, ACCEPTANCE)
    verdict    = "PASS" if acceptance["overall_pass"] else "FAIL"
    print(f"\n[VERDICT] Walk-Forward OOS: {verdict}")
    for k, v in acceptance.items():
        print(f"  {'✓' if v else '✗'} {k}: {v}")

    result = {
        "run_timestamp":      datetime.now(timezone.utc).isoformat(),
        "version":            VERSION,
        "strategy_class":     STRATEGY_CLASS,
        "strategy_module":    STRATEGY_MODULE,
        "symbol":             SYMBOL,
        "timeframe":          TIMEFRAME,
        "is_period":          {"start": IS_START, "end": IS_END},
        "oos_period":         {"start": OOS_START, "end": OOS_END},
        "is_metrics":         is_metrics,
        "oos_metrics":        oos_metrics,
        "wfe_ratio":          wfe,
        "acceptance_criteria": ACCEPTANCE,
        "acceptance_results": acceptance,
        "verdict":            verdict,
    }

    out_json = _safe_path(RESULTS_DIR / f"wf_{VERSION}.json")
    with open(out_json, "w") as f:
        json.dump(result, f, indent=2)
    print(f"\n[saved] {out_json}")

    _write_summary_md(result, VERSION)
    return result


def _safe_path(path: Path) -> Path:
    """Return path, appending UTC timestamp suffix if file already exists."""
    if path.exists():
        ts  = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        new = path.with_name(path.stem + f"_{ts}" + path.suffix)
        print(f"[warn] {path.name} already exists → writing to {new.name}")
        return new
    return path


def _write_summary_md(result: dict, VERSION: str):
    verdict = result["verdict"]
    im      = result["is_metrics"]
    om      = result["oos_metrics"]
    wfe     = result["wfe_ratio"]
    acc     = result["acceptance_results"]
    sc      = result["strategy_class"]

    lines = [
        f"# Supertrend {VERSION} ({sc}) — Walk-Forward OOS Summary",
        f"**Run**: {result['run_timestamp']}  ",
        f"**Symbol**: {result['symbol']} | **Timeframe**: {result['timeframe']}  ",
        "",
        "## Periods",
        f"- IS : {result['is_period']['start']} → {result['is_period']['end']}",
        f"- OOS: {result['oos_period']['start']} → {result['oos_period']['end']}",
        "",
        "## Results",
        "",
        "| Metric | IS | OOS |",
        "|---|---|---|",
        f"| Trades | {im['n_trades']} | {om['n_trades']} |",
        f"| Total Return | {im['total_return_pct']}% | {om['total_return_pct']}% |",
        f"| Sharpe | {im['sharpe']} | {om['sharpe']} |",
        f"| Max Drawdown | {im['max_drawdown_pct']}% | {om['max_drawdown_pct']}% |",
        f"| Win Rate | {im['win_rate']}% | {om['win_rate']}% |",
        f"| Profit Factor | {im['profit_factor']} | {om['profit_factor']} |",
        "",
        f"**WFE Ratio** (OOS Sharpe / IS Sharpe): {wfe}",
        "",
        "## Acceptance",
        "",
        "| Criterion | Threshold | Pass |",
        "|---|---|---|",
        f"| Sharpe | ≥ {result['acceptance_criteria']['min_sharpe']} | {'✓' if acc['sharpe_pass'] else '✗'} |",
        f"| Max Drawdown | ≤ {result['acceptance_criteria']['max_drawdown']*100}% | {'✓' if acc['drawdown_pass'] else '✗'} |",
        f"| Min Trades | ≥ {result['acceptance_criteria']['min_trades']} | {'✓' if acc['min_trades_pass'] else '✗'} |",
        "",
        f"## Verdict: {verdict}",
        "",
    ]

    if verdict == "FAIL":
        lines += [
            "**Action**: Return to research phase. Do not promote to live.",
            "Review which criterion failed and investigate root cause.",
        ]
    else:
        lines += [
            "**Action**: Proceed to multi-asset generalizability test (multi_asset.py).",
        ]

    out_md = _safe_path(RESULTS_DIR / f"wf_{VERSION}_summary.md")
    with open(out_md, "w") as f:
        f.write("\n".join(lines))
    print(f"[saved] {out_md}")


# ---------------------------------------------------------------------------

def _parse_args():
    p = argparse.ArgumentParser(description="Walk-Forward OOS Validation")
    p.add_argument("--version",         default="v18", help="Version tag e.g. v21")
    p.add_argument("--strategy-class",  default="SupertrendV18",
                   dest="strategy_class",
                   help="Class name within the strategy module")
    p.add_argument("--strategy-module", default="strategies.supertrend.strategy",
                   dest="strategy_module",
                   help="Dotted module path (default: production strategy.py)")
    return p.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    run_walk_forward(args.version, args.strategy_class, args.strategy_module)
