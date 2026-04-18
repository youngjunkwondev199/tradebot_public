"""
Combined Multi-Asset Test: SupertrendV23 + ReversionV9, regime-routed.

Regime routing (SMA200 on 1h):
  price > SMA200  →  SupertrendV23 (trend-following)
  price < SMA200  →  ReversionV9   (mean reversion)

SupertrendV23 already gates entries on price > SMA200 internally.
ReversionV9 trades are filtered to only those entered while price < SMA200.

Usage:
    python combined_multi_asset.py
    python combined_multi_asset.py --start 2024-01-01 --end 2026-04-01
    python combined_multi_asset.py --no-plot
"""

import sys
import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

sys.path.insert(0, str(ROOT / "strategies" / "supertrend" / "validation"))
from walk_forward import get_ohlcv, compute_metrics

from strategies.supertrend.research.versions.v23_atr77_class import SupertrendV23
from strategies.reversion.strategy import ReversionV9

# ---------------------------------------------------------------------------
# Config (overridable via CLI)
# ---------------------------------------------------------------------------
OOS_START = "2024-01-01"
OOS_END   = "2026-04-01"
DEFAULT_ASSETS = ["ETHUSDT", "BTCUSDT", "SOLUSDT", "UNIUSDT"]

ST_TF  = "1h"
REV_TF = "4h"
SMA_PERIOD = 200


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def fetch_and_slice(symbol: str, timeframe: str) -> pd.DataFrame:
    df = get_ohlcv(symbol, OOS_START, OOS_END, timeframe)
    return df[
        (df.index >= pd.Timestamp(OOS_START, tz="UTC")) &
        (df.index <  pd.Timestamp(OOS_END,   tz="UTC"))
    ].copy()


def build_sma200(df_1h: pd.DataFrame) -> pd.Series:
    """Compute SMA200 on 1h close; index = df_1h.index."""
    return df_1h['close'].rolling(SMA_PERIOD, min_periods=SMA_PERIOD).mean()


def regime_at(entry_dates: pd.DatetimeIndex, df_1h: pd.DataFrame, sma200: pd.Series) -> pd.Series:
    """
    For each entry_date, look up the 1h close and SMA200 at the most recent
    completed bar.  Returns a boolean Series (True = price > SMA200 = bull regime).
    """
    # reindex sma200 and close to entry_dates via asof (last known value)
    sma_at_entry   = sma200.reindex(sma200.index.union(entry_dates)).ffill().reindex(entry_dates)
    close_at_entry = df_1h['close'].reindex(df_1h.index.union(entry_dates)).ffill().reindex(entry_dates)
    return close_at_entry > sma_at_entry


def build_equity_curve(trades: pd.DataFrame, df_price: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """
    Returns (strategy_equity, bnh_equity) both starting at 1.0.

    strategy_equity: step-function at each trade exit date
    bnh_equity: close / close[0], daily resampled
    """
    start_ts = df_price.index[0]

    if trades.empty:
        flat = pd.Series([1.0, 1.0], index=[start_ts, df_price.index[-1]])
        bnh  = df_price["close"].resample("D").last().ffill()
        bnh  = bnh / bnh.iloc[0]
        return flat, bnh

    returns      = trades["return_pct"].values / 100.0
    equity_vals  = np.cumprod(1 + returns)
    exit_dates   = pd.to_datetime(trades["exit_date"])

    strategy_eq = pd.Series(equity_vals, index=exit_dates)
    strategy_eq = pd.concat([pd.Series([1.0], index=[start_ts]), strategy_eq])
    strategy_eq = strategy_eq[~strategy_eq.index.duplicated(keep="last")].sort_index()

    bnh = df_price["close"].resample("D").last().ffill()
    bnh = bnh / bnh.iloc[0]

    return strategy_eq, bnh


def save_equity_curves(asset_results: list[dict], out_path: Path) -> None:
    """Plot 2×2 OOS equity curves (strategy vs buy-and-hold) and save as PNG."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
    except ImportError:
        print("  [skip] matplotlib not installed — equity curve plot skipped")
        return

    fig, axes = plt.subplots(2, 2, figsize=(14, 8))
    fig.suptitle(
        f"OOS Equity Curves ({asset_results[0]['start']} → {asset_results[0]['end']})"
        "  —  Combined Strategy vs Buy & Hold",
        fontsize=13, fontweight="bold",
    )

    colors = {"strategy": "#2563EB", "bnh": "#9CA3AF"}

    for ax, res in zip(axes.flat, asset_results):
        strategy_eq: pd.Series = res["strategy_eq"]
        bnh_eq:      pd.Series = res["bnh_eq"]
        symbol    = res["symbol"]
        sharpe    = res["sharpe"]
        total_ret = res["total_return_pct"]

        # Reindex strategy to daily for smooth stepped line
        daily_idx       = bnh_eq.index
        strategy_daily  = strategy_eq.reindex(daily_idx.union(strategy_eq.index))
        strategy_daily  = strategy_daily.ffill().reindex(daily_idx)

        ax.plot(daily_idx, strategy_daily.values,
                label=f"Strategy  {total_ret:+.1f}%",
                color=colors["strategy"], linewidth=1.5)
        ax.plot(daily_idx, bnh_eq.values,
                label="Buy & Hold",
                color=colors["bnh"], linewidth=1.2, linestyle="--", alpha=0.8)

        sharpe_str = f"{sharpe:.2f}" if sharpe is not None else "N/A"
        ax.set_title(f"{symbol}  |  Sharpe {sharpe_str}", fontsize=10, fontweight="bold")
        ax.axhline(1.0, color="black", linewidth=0.5, alpha=0.4)
        ax.legend(fontsize=8, loc="upper left")
        ax.set_ylabel("Equity (start = 1.0)", fontsize=8)
        ax.grid(True, alpha=0.25)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        ax.tick_params(axis="x", labelsize=7, rotation=30)
        ax.tick_params(axis="y", labelsize=8)

    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"\n  Equity curve saved → {out_path}")


def combine_trades(st_trades: pd.DataFrame, rev_trades: pd.DataFrame) -> pd.DataFrame:
    parts = []
    if not st_trades.empty:
        parts.append(st_trades[["entry_date", "exit_date", "return_pct"]].assign(strategy="ST"))
    if not rev_trades.empty:
        parts.append(rev_trades[["entry_date", "exit_date", "return_pct"]].assign(strategy="Rev"))
    if not parts:
        return pd.DataFrame(columns=["entry_date", "exit_date", "return_pct", "strategy"])
    return pd.concat(parts, ignore_index=True).sort_values("entry_date").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run_combined(assets=None, start=None, end=None, plot=True):
    global OOS_START, OOS_END
    if start:
        OOS_START = start
    if end:
        OOS_END = end
    if assets is None:
        assets = DEFAULT_ASSETS

    print("=" * 72)
    print("  Combined Test: SupertrendV23 + ReversionV9  [regime-routed]")
    print(f"  Period : {OOS_START}  →  {OOS_END}")
    print(f"  Assets : {', '.join(assets)}")
    print(f"  Routing: ST when price > SMA{SMA_PERIOD}  |  Rev when price < SMA{SMA_PERIOD}")
    print(f"  ST     : 1h  |  ATR=77, mult=2.5, SMA200 gate, flip exit")
    print(f"  Rev    : 4h  |  DI-latch + ST flip, TP/SL")
    print("=" * 72)

    rows = []
    asset_results = []  # for equity curve plot

    for symbol in assets:
        print(f"\n[{symbol}]")

        df_1h = fetch_and_slice(symbol, ST_TF)
        df_4h = fetch_and_slice(symbol, REV_TF)

        bnh = round((df_1h['close'].iloc[-1] / df_1h['close'].iloc[0] - 1) * 100, 2)

        # Regime gate: SMA200 on 1h data is the single source of truth for both
        # strategies. ST gate is enforced internally by SupertrendFlip.run().
        # Rev gate is enforced here: only keep entries where 1h close < 1h SMA200.
        sma200 = build_sma200(df_1h)   # 1h SMA200

        # --- SupertrendV23: internal SMA200 gate already uses 1h data ---
        st_trades_all = SupertrendV23().run(df_1h)

        # --- ReversionV9 runs on 4h data; apply 1h SMA200 bear-regime filter ---
        rev_trades_all = ReversionV9().run(df_4h)

        if not rev_trades_all.empty:
            entry_dates   = pd.DatetimeIndex(rev_trades_all['entry_date'])
            bull_at_entry = regime_at(entry_dates, df_1h, sma200)  # 1h SMA200 lookup
            rev_trades    = rev_trades_all[~bull_at_entry.values].copy()
        else:
            rev_trades = rev_trades_all.copy()

        # Keep ST trades as-is (internal gate already handles regime)
        st_trades = st_trades_all

        # Combine regime-routed trades
        combined = combine_trades(st_trades, rev_trades)
        metrics  = compute_metrics(combined)
        st_m     = compute_metrics(st_trades)
        rev_m    = compute_metrics(rev_trades)
        rev_m_all = compute_metrics(rev_trades_all)

        n_rev_filtered = len(rev_trades_all) - len(rev_trades)

        print(
            f"  ST  : {st_m['n_trades']:>3} trades  |  "
            f"Return: {st_m['total_return_pct']:>7.2f}%  |  "
            f"Sharpe: {st_m['sharpe'] or 'N/A':>6}  |  "
            f"DD: {st_m['max_drawdown_pct']}%"
        )
        print(
            f"  Rev : {rev_m['n_trades']:>3} trades  |  "
            f"Return: {rev_m['total_return_pct']:>7.2f}%  |  "
            f"Sharpe: {rev_m['sharpe'] or 'N/A':>6}  |  "
            f"DD: {rev_m['max_drawdown_pct']}%  "
            f"(filtered {n_rev_filtered} bull-regime trades)"
        )
        print(
            f"  Comb: {metrics['n_trades']:>3} trades  |  "
            f"Return: {metrics['total_return_pct']:>7.2f}%  |  "
            f"Sharpe: {metrics['sharpe'] or 'N/A':>6}  |  "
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

        strategy_eq, bnh_eq = build_equity_curve(combined, df_1h)
        asset_results.append({
            "symbol":           symbol,
            "strategy_eq":      strategy_eq,
            "bnh_eq":           bnh_eq,
            "sharpe":           metrics["sharpe"],
            "total_return_pct": metrics["total_return_pct"],
            "start":            OOS_START,
            "end":              OOS_END,
        })

    # Summary table
    print()
    print("=" * 72)
    print(f"  SUMMARY  —  {OOS_START} to {OOS_END}  [regime-routed]")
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
    print(
        f"{'TOTAL':<10} {'':>6} {'':>6} {'':>6} "
        f"{total_comb:>8.2f} {'':>7} {'':>6} "
        f"{total_bnh:>7.2f} "
        f"{'+' if total_comb - total_bnh >= 0 else ''}{total_comb - total_bnh:>7.2f}"
    )
    print("=" * 72)

    if plot and asset_results:
        out = ROOT / "images" / "oos_equity_curves.png"
        save_equity_curves(asset_results, out)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Combined multi-asset OOS backtest")
    p.add_argument("--assets", nargs="+", default=DEFAULT_ASSETS,
                   help="Symbols to test, e.g. BTCUSDT ETHUSDT")
    p.add_argument("--start", default=None, help="OOS start date, e.g. 2024-01-01")
    p.add_argument("--end",   default=None, help="OOS end date,   e.g. 2026-04-01")
    p.add_argument("--no-plot", action="store_true", help="Skip equity curve chart")
    args = p.parse_args()
    run_combined(args.assets, start=args.start, end=args.end, plot=not args.no_plot)
