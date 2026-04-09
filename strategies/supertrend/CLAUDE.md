# Supertrend Strategy

## What This Module Does
Trend-following strategy on 1h candles. Enters on Supertrend bullish flip when price > SMA200.
Exits 50% at half-TP (2.9×ATR above entry), remaining 50% at bearish ST flip.
Longs only.

## Production Class
**`strategy.py` → `SupertrendFlip`** (ATR=77, mult=2.5, SMA200 gate, half-TP + flip exit)

Also contains historical validated classes (V17, V18, V20, V22) for regression reference.

## Key Files
| File | Role |
|------|------|
| `strategy.py` | Production class `SupertrendFlip`; historical validated classes V17–V22 |
| `edge_condition.py` | Returns True when 1h price > SMA200 and ST is bullish |
| `signal_generator.py` | Stateless: returns ENTRY / HALF_TP / EXIT signals per bar |
| `research/versions/v23_atr77_class.py` | Research source for SupertrendFlip (ATR=77) |
| `validation/` | walk_forward.py + multi_asset.py + results/ |

## Validation Status
| Version | OOS Sharpe | Multi-Asset | Status |
|---------|-----------|-------------|--------|
| v20     | 0.560     | 3/4         | CONDITIONAL (superseded) |
| v22     | 0.725     | 4/4         | CONDITIONAL (last formal standalone) |
| v23 / SupertrendFlip | combined 1.006–1.975 | — | ACTIVE, not standalone-validated |

v23 deployed in combined regime system. Standalone walk-forward not yet run.
OOS combined Sharpe: ETH 1.006, BTC 1.258, SOL 1.975, UNI 0.788.

## What Did NOT Work (do not re-test)
| Change | Result | Why |
|--------|--------|-----|
| TP filter at entry | −78% to −97% | Filters best breakout trades |
| RSI < 70 entry filter | −46% | Best trades have elevated RSI |
| Retest limit @ ST line | −99.7% | 93% of flips never pull back |
| Trailing stop (1×ATR) final leg | OOS Sharpe 0.383, 2/4 | Exits early on momentum runs |
| ATR mult=2.0 standalone | −191% | Too many whipsaws |

**Core insight**: The signal is ST flip + SMA200 regime. Entry filters destroy the edge. Do not add conditions that skip entries.

## Next Directions
- Formally validate SupertrendFlip standalone (walk_forward + multi_asset) to close OOS gap
- ATR-based position sizing (scale down when ATR/price ratio is high)
- Consider excluding UNI from ST regime (combined Sharpe ~0.788)

## Data
Input: `../data/raw/1h/*_ohlcv.csv`
Columns: `timestamp`, `open`, `high`, `low`, `close`, `volume`

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`
