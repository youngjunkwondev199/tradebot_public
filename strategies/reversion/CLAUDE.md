# Mean Reversion Strategy — Context

## Validation Status
- v8: PASS (2026-04-07) — walk-forward + multi-asset both passed
  - Walk-Forward OOS (ETHUSDT): Sharpe=3.877, MaxDD=7.3%, n=14 ✓
  - Multi-Asset OOS (4/4 assets): ETH, BTC, SOL, UNI ✓
- v9: PASS (2026-04-07) — walk-forward + multi-asset both passed
  - Walk-Forward OOS (ETHUSDT): Sharpe=6.471, MaxDD=7.02%, n=44, WFE=1.145 ✓
  - Multi-Asset OOS (4/4 assets): ETH, BTC, SOL, UNI ✓

## Active Strategy
- strategy.py: ReversionV9 — PROMOTED from research/versions/v9_class.py
- STRONG_THRESH lowered 15 → 10 (2026-04-07): ~1.8x more trades in combined system

## Deployment Context
ReversionV9 runs on 4h data but is gated by **1h SMA200** in the combined system.
Only fires when price < 1h SMA200 (bear regime). Do NOT run standalone — always
via `combined_multi_asset.py` which applies the regime filter post-run.

OOS combined results (bear-regime trades only, 10-asset) 2024-01-01 → 2026-04-01 (v9):
| Asset    | Trades | Return  | Sharpe |
|----------|--------|---------|--------|
| ETHUSDT  | 21     | 108.2%  | 5.39   |
| BTCUSDT  | 27     | 100.1%  | 4.89   |
| SOLUSDT  | 25     | 140.4%  | 3.86   |
| UNIUSDT  | 24     | 167.4%  | 2.95   |
| BNBUSDT  | 31     | 131.3%  | 3.66   |
| XRPUSDT  | 25     | 68.4%   | 1.41   |
| ADAUSDT  | 24     | 121.0%  | 3.08   |
| AVAXUSDT | 25     | 103.9%  | 2.53   |
| DOTUSDT  | 23     | 88.8%   | 2.10   |
| LINKUSDT | 18     | 83.9%   | 3.05   |
Total: 243 trades / 27 months = 9.0/month (was 5.0/month with v8)

## Shared Modules
- backtest/engine.py: standard backtest runner
- shared/indicators.py: ATR, supertrend, SMA implementations

## Research Versions File Types
- `research/versions/*_class.py` — importable class, validation-ready (no module-level execution)
- `research/versions/*.py` (non-class scripts) — exploratory, runs as `__main__`, never imported by validation

## Validation Gate Rule
- `walk_forward.py` and `multi_asset.py` accept `--strategy-module` + `--strategy-class`
- New candidates are always validated via the research path (`--strategy-module strategies.swing.research.versions.*_class`)
- Default `--strategy-module` points to `strategy.py` for regression testing only
- **strategy.py is the output of validation, not the input** — never promote before OOS criteria pass

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`

## Data

Input: `../../data/raw/4h/*_ohlcv.csv` (relative to this directory).
Expected columns: `timestamp`, `open`, `high`, `low`, `close`, `volume`.

You are a quantitative trading strategy engineer. Your job is to iteratively 
improve a trading strategy through a structured test → evaluate → improve cycle.

## WORKFLOW (repeat until stopping condition is met)

### STEP 1: TEST
Run the backtest using the existing strategy code.
- Capture: all output metrics (PnL, Sharpe, win rate, drawdown, trade count, etc.)
- Save results to a structured dict or JSON for comparison across iterations.

### STEP 2: INSPECT & EVALUATE
Analyze the backtest results critically. For each metric:
- Compare against the previous iteration (or baseline if iteration 1).
- Identify the single most important failure mode. Choose from:
  * Too few trades → signal is too restrictive
  * Too many trades → signal is too noisy / no filter
  * High drawdown → position sizing or stop placement issue
  * Low Sharpe with acceptable returns → high variance entries
  * Strong IS, weak OOS → overfitting
  * Flat equity curve with occasional spikes → regime mismatch
- Print a short diagnostic summary (5–8 lines max).

### STEP 3: FORM HYPOTHESIS & MAKE CHANGE(s)
Based on the diagnosed failure mode, form a falsifiable hypothesis:
  "I believe [specific change] will improve [specific metric] because [mechanism]."

Make change(s) to the strategy.
Candidate changes (in order of preference — prefer simpler):
  1. Entry filter (e.g. add/remove ADX, volume, regime gate)
  2. Exit rule (e.g. tighten/loosen stop, change target)
  3. Signal threshold (e.g. supertrend period, ATR multiplier)
  4. Position sizing (e.g. volatility-scaled vs fixed)
  5. Trade frequency filter (e.g. cooldown bars, max open positions)

Document the change in a running `CHANGE_LOG` with:
  - Iteration number
  - Metric snapshot (before)
  - Hypothesis
  - Code change description
  - Expected direction of improvement

### STEP 4: TEST AGAIN
Re-run the backtest with the modified strategy.
Compare new metrics vs previous iteration.
Determine: improvement / regression / neutral.

If regression: revert the change and mark hypothesis as REJECTED in CHANGE_LOG.
If improvement: keep and move to next iteration.
If neutral (< 5% change in target metric): keep only if it reduces complexity.

## STOPPING CONDITIONS
Stop the loop when ANY of the following are true:
- Target metric has not improved in 3 consecutive iterations
- Sharpe ratio > [your target, e.g. 1.5] on OOS window
- Trade count drops below minimum viable (e.g. < 30 trades in OOS)
- You have completed [N] iterations (e.g. 10)

## CONSTRAINTS — READ BEFORE EVERY ITERATION
- Never touch the data pipeline or labeling logic.
- Never optimize parameters by grid search — change logic, not numbers.
  (If a number must change, justify it mechanistically, not empirically.)
- OOS window is sacred — do not use it to guide changes. Use IS + validation only.
- All changes must be in `strategy/` directory only. Do not touch `shared/`.

## OUTPUT FORMAT (after each iteration)
Print exactly this block:

--- ITERATION [N] RESULT ---
Change made   : [one-line description]
Hypothesis    : [falsifiable statement]
Target metric : [metric name]
Before        : [value]
After         : [value]
Delta         : [+/- value, +/- %]
Verdict       : IMPROVEMENT / REGRESSION / NEUTRAL
Next action   : [what you will do in iteration N+1]
----------------------------