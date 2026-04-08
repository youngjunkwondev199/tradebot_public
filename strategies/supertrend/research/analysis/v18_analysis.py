"""Analysis of v18_quad_tp in-sample results on ETHUSDT."""

import sys
from pathlib import Path

sys.path.insert(0, "../../../../")

from data.fetcher import fetch_ohlcv
from backtest.engine import run_backtest
from strategies.supertrend.research.versions.v18_quad_tp import SupertrendV18QuadTP

RESULTS_DIR = Path(__file__).parent.parent.parent / "results"


def run_v18_analysis(symbol: str = "ETHUSDT", start: str = "2016-01-01", end: str = "2023-12-31"):
    """Run v18 IS backtest and print key metrics."""
    ohlcv = fetch_ohlcv(symbol, "1d", start, end)
    strategy = SupertrendV18QuadTP()
    signals = strategy.generate_signals(ohlcv)
    result = run_backtest(ohlcv, signals, strategy.params)
    print("=== v18 IS Analysis ===")
    for k, v in result.metrics.items():
        print(f"  {k}: {v:.4f}" if isinstance(v, float) else f"  {k}: {v}")
    return result


if __name__ == "__main__":
    run_v18_analysis()
