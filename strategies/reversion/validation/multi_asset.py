"""
Multi-Asset Generalizability Test
Parameterized by --version, --strategy-class, and --strategy-module.

Usage:
    # Production (default — runs against strategy.py)
    python multi_asset.py --version v1 --strategy-class ReversionV1

    # Research candidate (before promotion to strategy.py)
    python multi_asset.py --version v1 \\
        --strategy-module strategies.reversion.research.versions.v1_base_class \\
        --strategy-class ReversionV1

Output:
    results/multi_asset_{VERSION}.json
    results/multi_asset_{VERSION}_summary.md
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


class _NumpyEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (np.integer,)):   return int(obj)
        if isinstance(obj, (np.floating,)):  return float(obj)
        if isinstance(obj, (np.bool_,)):     return bool(obj)
        return super().default(obj)


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

# Reuse data + metrics helpers from walk_forward (pure utilities, no strategy coupling)
sys.path.insert(0, str(Path(__file__).parent))
from walk_forward import get_ohlcv, compute_metrics, _safe_path, load_strategy_class

RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Fixed config
# ---------------------------------------------------------------------------
TIMEFRAME = "4h"    # default; overridden by --timeframe arg
OOS_START = "2024-01-01"
OOS_END   = "2026-04-01"

ASSETS = ["ETHUSDT", "BTCUSDT", "SOLUSDT", "UNIUSDT"]

ACCEPTANCE = {
    "min_profit_factor": 1.0,
    "max_drawdown_pct":  40.0,
    "min_assets_passing": 3,
}

# ---------------------------------------------------------------------------

def run_strategy(df: pd.DataFrame, StrategyClass) -> pd.DataFrame:
    return StrategyClass().run(df)


def run_multi_asset(VERSION: str, STRATEGY_CLASS: str,
                    STRATEGY_MODULE: str = "strategies.reversion.strategy",
                    timeframe: str = None):
    tf = timeframe or TIMEFRAME
    StrategyClass = load_strategy_class(STRATEGY_MODULE, STRATEGY_CLASS)

    print("=" * 60)
    print(f"Reversion {VERSION} ({STRATEGY_CLASS}) — Multi-Asset Generalizability Test")
    print(f"Module : {STRATEGY_MODULE}")
    print(f"Assets : {', '.join(ASSETS)}")
    print(f"Period : {OOS_START} → {OOS_END}  (OOS only, no refit)")
    print(f"TF     : {tf}")
    print("=" * 60)

    asset_results = {}

    for symbol in ASSETS:
        print(f"\n[{symbol}] Fetching data...")
        df = get_ohlcv(symbol, OOS_START, OOS_END, tf)
        df = df[
            (df.index >= pd.Timestamp(OOS_START, tz="UTC")) &
            (df.index <  pd.Timestamp(OOS_END,   tz="UTC"))
        ].copy()

        bnh_return = round((df['close'].iloc[-1] / df['close'].iloc[0] - 1) * 100, 2)

        print(f"[{symbol}] {len(df)} candles  →  running strategy...")
        trades  = run_strategy(df, StrategyClass)
        metrics = compute_metrics(trades)

        pf_pass = (
            metrics["profit_factor"] is not None
            and metrics["profit_factor"] >= ACCEPTANCE["min_profit_factor"]
        )
        dd_pass = (
            metrics["max_drawdown_pct"] is not None
            and metrics["max_drawdown_pct"] <= ACCEPTANCE["max_drawdown_pct"]
        )
        asset_pass = pf_pass and dd_pass

        asset_results[symbol] = {
            "metrics":    metrics,
            "acceptance": {
                "profit_factor_pass": pf_pass,
                "drawdown_pass":      dd_pass,
                "asset_pass":         asset_pass,
            },
        }

        mark = "✓ PASS" if asset_pass else "✗ FAIL"
        print(
            f"[{symbol}] {mark}  |  "
            f"Trades: {metrics['n_trades']}  |  "
            f"Return: {metrics['total_return_pct']}%  |  "
            f"PF: {metrics['profit_factor']}  |  "
            f"DD: {metrics['max_drawdown_pct']}%  |  "
            f"B&H: {bnh_return}%"
        )

    # -----------------------------------------------------------------------
    # Aggregate verdict
    # -----------------------------------------------------------------------
    n_passing    = sum(1 for r in asset_results.values() if r["acceptance"]["asset_pass"])
    overall_pass = n_passing >= ACCEPTANCE["min_assets_passing"]
    verdict      = "PASS" if overall_pass else "FAIL"

    eth_pass     = asset_results["ETHUSDT"]["acceptance"]["asset_pass"]
    other_passes = [asset_results[s]["acceptance"]["asset_pass"] for s in ASSETS if s != "ETHUSDT"]
    eth_overfit_flag = eth_pass and sum(other_passes) == 0

    print(f"\n{'='*60}")
    print(f"Assets passing : {n_passing} / {len(ASSETS)}  (need {ACCEPTANCE['min_assets_passing']})")
    if eth_overfit_flag:
        print(f"[WARNING] ETH passes but all others fail → likely ETH overfit in {VERSION}.")
    print(f"VERDICT        : {verdict}")
    print(f"{'='*60}")

    # -----------------------------------------------------------------------
    # Compare against prior version if available
    # -----------------------------------------------------------------------
    prior_comparison = None
    for candidate in sorted(RESULTS_DIR.glob("multi_asset_v*.json"), reverse=True):
        if candidate.name != f"multi_asset_{VERSION}.json":
            try:
                with open(candidate) as f:
                    prior = json.load(f)
                prior_n   = prior.get("n_passing", 0)
                prior_ver = prior.get("version", candidate.stem)
                prior_comparison = {
                    "prior_version":   prior_ver,
                    "prior_file":      candidate.name,
                    "prior_n_passing": prior_n,
                    "regression":      n_passing < prior_n,
                }
                if prior_comparison["regression"]:
                    print(f"[WARNING] {VERSION} passes {n_passing} assets vs {prior_ver} passed {prior_n}. Regression detected.")
                break
            except Exception:
                pass

    # -----------------------------------------------------------------------
    # Save
    # -----------------------------------------------------------------------
    result = {
        "run_timestamp":      datetime.now(timezone.utc).isoformat(),
        "version":            VERSION,
        "strategy_class":     STRATEGY_CLASS,
        "strategy_module":    STRATEGY_MODULE,
        "timeframe":          tf,
        "oos_period":         {"start": OOS_START, "end": OOS_END},
        "assets":             ASSETS,
        "asset_results":      asset_results,
        "n_passing":          n_passing,
        "eth_overfit_flag":   eth_overfit_flag,
        "acceptance_criteria": ACCEPTANCE,
        "verdict":            verdict,
        "prior_comparison":   prior_comparison,
    }

    out_json = _safe_path(RESULTS_DIR / f"multi_asset_{VERSION}.json")
    with open(out_json, "w") as f:
        json.dump(result, f, indent=2, cls=_NumpyEncoder)
    print(f"\n[saved] {out_json}")

    _write_summary_md(result, VERSION)
    return result


def _write_summary_md(result: dict, VERSION: str):
    verdict  = result["verdict"]
    n_pass   = result["n_passing"]
    n_total  = len(result["assets"])
    overfit  = result["eth_overfit_flag"]
    sc       = result["strategy_class"]
    prior    = result.get("prior_comparison")

    lines = [
        f"# Reversion {VERSION} ({sc}) — Multi-Asset Generalizability Summary",
        f"**Run**: {result['run_timestamp']}  ",
        f"**Timeframe**: {result['timeframe']}  ",
        f"**OOS Period**: {result['oos_period']['start']} → {result['oos_period']['end']}  ",
        "",
        "## Results by Asset",
        "",
        "| Asset | Trades | Return | Sharpe | MaxDD | PF | Pass |",
        "|---|---|---|---|---|---|---|",
    ]

    for symbol in result["assets"]:
        m    = result["asset_results"][symbol]["metrics"]
        a    = result["asset_results"][symbol]["acceptance"]
        mark = "✓" if a["asset_pass"] else "✗"
        lines.append(
            f"| {symbol} | {m['n_trades']} | {m['total_return_pct']}% | "
            f"{m['sharpe']} | {m['max_drawdown_pct']}% | {m['profit_factor']} | {mark} |"
        )

    lines += [
        "",
        f"**Assets Passing**: {n_pass} / {n_total}  "
        f"(threshold: {result['acceptance_criteria']['min_assets_passing']})",
        "",
    ]

    if prior:
        reg_mark = "⚠️ REGRESSION" if prior["regression"] else "✓ No regression"
        lines += [
            f"**Prior Version Comparison** ({prior['prior_version']}): "
            f"{prior['prior_n_passing']} assets passing → now {n_pass}. {reg_mark}",
            "",
        ]

    if overfit:
        lines += [
            f"⚠️ **ETH Overfit Warning**: ETHUSDT passes but all other assets fail.",
            f"{VERSION} additions may have been tuned to ETH price dynamics.",
            "",
        ]

    lines += [f"## Verdict: {verdict}", ""]

    if verdict == "PASS":
        lines += [
            "**Action**: Both walk-forward and multi-asset tests passed.",
            "Proceed to generate validation report and update strategy status.",
        ]
    else:
        lines += [
            "**Action**: Multi-asset test failed. Do not promote to live.",
            "Investigate per-asset failures.",
        ]

    out_md = _safe_path(RESULTS_DIR / f"multi_asset_{VERSION}_summary.md")
    with open(out_md, "w") as f:
        f.write("\n".join(lines))
    print(f"[saved] {out_md}")


# ---------------------------------------------------------------------------

def _parse_args():
    p = argparse.ArgumentParser(description="Multi-Asset Generalizability Test")
    p.add_argument("--version",         default="v1", help="Version tag e.g. v1")
    p.add_argument("--strategy-class",  default="ReversionV1",
                   dest="strategy_class",
                   help="Class name within the strategy module")
    p.add_argument("--strategy-module", default="strategies.reversion.strategy",
                   dest="strategy_module",
                   help="Dotted module path (default: production strategy.py)")
    p.add_argument("--timeframe",       default=None,
                   help="OHLCV timeframe (default: module-level TIMEFRAME constant)")
    return p.parse_args()


if __name__ == "__main__":
    args = _parse_args()

    wf_result = RESULTS_DIR / f"wf_{args.version}.json"
    if not wf_result.exists():
        print(f"[WARNING] wf_{args.version}.json not found. Run walk_forward.py first.")
        print("          Proceeding anyway.")
    else:
        with open(wf_result) as f:
            wf = json.load(f)
        if wf.get("verdict") != "PASS":
            print(f"[WARNING] walk_forward verdict was '{wf.get('verdict')}', not PASS.")
            print("          Multi-asset test running but walk-forward has not cleared.")

    run_multi_asset(args.version, args.strategy_class, args.strategy_module,
                    timeframe=args.timeframe)
