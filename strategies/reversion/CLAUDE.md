# Mean Reversion Strategy

## What This Module Does
Mean reversion on 4h candles. Fires when a strong directional trend (DI latch) reverses
(Supertrend flip), placing a pullback limit order. Gated by 1h SMA200 in the combined
system — only runs in bear regime (price < 1h SMA200).

## Production Class
**`strategy.py` → `ReversionV9`** (DI latch thresh=10, ST flip limit entry, TP/SL/breakeven/expiry)

## Key Files
| File | Role |
|------|------|
| `strategy.py` | Production class `ReversionV9` |
| `edge_condition.py` | Returns True when 4h DI latch condition is met |
| `signal_generator.py` | Stateless: returns ENTRY / TP / SL / EXPIRE signals per bar |
| `research/versions/v9_class.py` | Source for ReversionV9 |
| `validation/` | walk_forward.py + multi_asset.py + results/ |

## Validation Status
| Version | WF OOS Sharpe | Multi-Asset | Status |
|---------|--------------|-------------|--------|
| v8      | 3.877        | 4/4         | PASS (superseded) |
| v9      | 6.471        | 4/4         | PASS — ACTIVE (2026-04-07) |

v9 change from v8: STRONG_THRESH lowered 15 → 10 → ~1.8× more trades.

## OOS Combined Results (v9, bear-regime, 10-asset, 2024-01-01→2026-04-01)
| Asset    | Trades | Return | Sharpe |
|----------|--------|--------|--------|
| ETHUSDT  | 21     | 108.2% | 5.39   |
| BTCUSDT  | 27     | 100.1% | 4.89   |
| SOLUSDT  | 25     | 140.4% | 3.86   |
| UNIUSDT  | 24     | 167.4% | 2.95   |
| BNBUSDT  | 31     | 131.3% | 3.66   |
| XRPUSDT  | 25     | 68.4%  | 1.41   |
| ADAUSDT  | 24     | 121.0% | 3.08   |
| AVAXUSDT | 25     | 103.9% | 2.53   |
| DOTUSDT  | 23     | 88.8%  | 2.10   |
| LINKUSDT | 18     | 83.9%  | 3.05   |
Total: 243 trades / 27 months = 9.0/month

## Deployment Note
ReversionV9 is **always run via the combined system** — not standalone.
`combined_multi_asset.py` applies the 1h SMA200 filter post-run (bear regime only).
Do NOT expect standalone metrics to match combined metrics.

## Research File Convention
- `research/versions/*_class.py` — importable class, no module-level code, safe for validation
- `research/versions/*.py` (non-class) — exploratory scripts, run as `__main__`, never imported

## Data
Input: `../../data/raw/4h/*_ohlcv.csv`
Columns: `timestamp`, `open`, `high`, `low`, `close`, `volume`

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`
