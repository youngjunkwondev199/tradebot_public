## Goal and steps

You are an expert Python backtesting agent using pandas + local OHLCV CSV data in `../backtest/data/raw/1h`

## Validation Status (as of 2026-04-07)
- validation_v17: REJECTED — OOS Sharpe 0.357, multi-asset 2/4. Triple-TP confirmed inferior to quad-TP OOS.
- validation_v18: REJECTED — OOS Sharpe 0.409, multi-asset 2/4.
- validation_v20: CONDITIONAL — OOS Sharpe 0.560, multi-asset 3/4 (ETH/BTC/UNI; SOL excluded). Superseded by v22. See `validation/results/validation_report_v20.md`.
- validation_v21: REJECTED — OOS Sharpe 0.383, multi-asset 2/4 (regression vs v20). Trailing stop on final leg cuts momentum runs short; does not generalize. See `validation/results/validation_report_v21.md`.
- validation_v22: CONDITIONAL — OOS Sharpe 0.725, multi-asset 4/4 (ETH/BTC/SOL/UNI all pass). Last formally validated version. See `validation/results/validation_report_v22.md`.
- v23 (ACTIVE, not independently validated): ATR=77, SMA200-only gate, half-TP at 2.9×ATR + flip exit. Deployed in combined regime system. OOS combined Sharpe: ETH 1.006, BTC 1.258, SOL 1.975, UNI 0.788.


**Core insight**: The strategy profits from momentum breakouts. Any change that *keeps* or *grows* exposure to those breakouts wins. Any change that *filters* them loses. ATR smoothing (longer period) reduces whipsaw entries without filtering breakouts — proven safe direction.

## What Didn't Work (do not re-test)

| Change | Version | Impact | Why it failed |
|--------|---------|--------|---------------|
| TP filter at entry | v2, v13 | −78% to −97% | Filters out breakout trades that have no prior resistance — the best trades |
| ATR mult=2.0 standalone | v6 | −191% | Too many whipsaws without a regime filter |
| max_bars shorter (100, 200) | v4, v8 | Worse | Fewer live lines = fewer TP hits |
| SMA100 with mult=2.5 | v11 | −29% vs v10 | Faster filter + tighter bands = too much noise; SMA200 needed |
| Short ATR period | v12 | −47% vs v10 | Shorter ATR period on Wilder RMA has minimal effect; period=96 near-optimal |
| RSI < 70 entry filter | v15 | −46% vs v14 | Best breakout trades happen with elevated RSI; filtering them removes the edge |
| Retest limit order @ ST line | v16 | −99.7% vs v14 | 93% of ETH bull flips never pull back to the ST line; the flip bar close IS the entry |
| Trailing stop on final leg (1×ATR) | v21 | OOS Sharpe 0.383, 2/4 assets | Trail too tight on 1h data; exits early in volatile regimes, cutting momentum runs that would have run to flip |

**Anti-pattern confirmed**: Every entry filter tested has destroyed profit. The signal is the ST flip + SMA200 regime. Do not add conditions that skip entries.

## Next Directions to Explore

**v23 + half-TP is current active version in combined regime system.**

- ATR-based position sizing: size down when ATR/price ratio is high (ranging regime) to reduce drawdown without changing entry/exit logic
- Formally validate v23 standalone (walk_forward + multi_asset) to close the OOS validation gap
- UNI ST Sharpe is near-zero (0.023); consider excluding UNI from ST regime

## Environment

- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`

## Data

Input: `../data/raw/1h/*_ohlcv.csv` (relative to this directory).
Expected columns: `timestamp`, `open`, `high`, `low`, `close`, `volume`.