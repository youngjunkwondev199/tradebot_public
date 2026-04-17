# SupertrendFlip Strategy

Trend-following strategy on 1h candles. Enters on Supertrend bullish flip when price is above SMA(200). Longs only.

**Production class**: `strategy.py → SupertrendFlip`

---

## Logic

1. **Regime gate**: `price > SMA(200)` on 1h — no entry in bear markets
2. **Entry signal**: Supertrend direction flips from bearish to bullish (ATR=77, mult=2.5)
3. **Exit — half TP**: close 50% of position at 2.9×ATR above entry
4. **Exit — remaining**: close on bearish Supertrend flip

**Insight**: Entry filters (RSI, volume, retest) consistently degraded performance — the edge is in the flip + regime gate alone. Do not add conditions that skip entries.

---

## Parameters

| Parameter | Value |
|---|---|
| ATR period | 77 |
| ATR multiplier | 2.5 |
| Regime filter | SMA(200) on 1h |
| Half-TP distance | 2.9 × ATR |
| Direction | Long only |

---

## OOS Results (combined regime system, 2024-01-01 → 2026-04-01)

SupertrendFlip runs inside the combined regime-routed system (bear-regime candles go to ReversionV9). Standalone walk-forward not yet run.

| Asset | Combined Sharpe |
|---|---|
| ETHUSDT | 1.006 |
| BTCUSDT | 1.258 |
| SOLUSDT | 1.975 |
| UNIUSDT | 0.788 |

---

## Validation Status

| Version | OOS Sharpe | Multi-Asset | Status |
|---|---|---|---|
| v20 | 0.560 | 3/4 | Superseded |
| v22 | 0.725 | 4/4 | Superseded |
| SupertrendFlip (v23) | 1.006–1.975 (combined) | — | **ACTIVE** |

---

## What Did NOT Work

| Modification | OOS result | Reason |
|---|---|---|
| TP filter at entry | −78% to −97% | Filters the best breakout trades |
| RSI < 70 filter | −46% | Best trades have elevated RSI |
| Retest limit at ST line | −99.7% | 93% of flips never pull back |
| Trailing stop (1×ATR) | Sharpe 0.383, 2/4 | Exits early on momentum runs |

---

## Files

```
supertrend/
├── strategy.py              # Production: SupertrendFlip + historical classes (V17–V22)
├── edge_condition.py        # Returns True when 1h price > SMA200 and ST is bullish
├── signal_generator.py      # Stateless: ENTRY / HALF_TP / EXIT signals per bar
├── research/
│   └── versions/            # Append-only version history (v1–v23_atr77)
└── validation/
    ├── walk_forward.py      # Single IS window, OOS holdout
    ├── multi_asset.py       # Generalizability test (4 assets, same params)
    └── results/             # JSON + markdown (timestamped, never deleted)
```
