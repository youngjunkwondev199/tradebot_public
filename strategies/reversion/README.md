# ReversionV9 Strategy

Mean-reversion strategy on 4h candles. Fires when a strong directional trend exhausts and reverses. Gated to bear regime (price < 1h SMA200) by the combined system.

**Production class**: `strategy.py → ReversionV9` (v9vol5 body)

---

## Logic

1. **DI latch**: monitors ADX Directional Index for a strong one-sided move (`+DI − −DI` exceeds threshold=10); sets a latch indicating trend exhaustion
2. **Entry trigger**: Supertrend flips against the prior trend direction while the latch is active → place a limit order at current bar close (pullback entry)
3. **Take profit**: VWAP(50)-guided — if price is below VWAP on a long, TP multiplier increases (2.0 → 2.3×ATR); vice versa for shorts
4. **Stop loss**: fixed ATR-based SL
5. **Breakeven**: SL moved to entry after partial move in favor
6. **Expiry**: pending limit orders expire after N bars if not filled

**Regime gate**: only takes new entries when 1h price < SMA(200) (bear/ranging market). Managed by the orchestrator via `combined_multi_asset.py`.

---

## Parameters

| Parameter | Value |
|---|---|
| DI latch threshold | 10 |
| Timeframe | 4h |
| Entry type | Limit (pullback) |
| TP multiplier | 2.0–2.3 × ATR (VWAP-guided) |
| Regime gate | price < 1h SMA(200) |

---

## OOS Results — ReversionV9vol5 (2024-01-01 → 2026-04-01)

### Multi-Asset Validation (bear regime only)

| Asset | Trades | Return | Sharpe | Max DD | Profit Factor | Pass |
|---|---|---|---|---|---|---|
| ETHUSDT | 44 | +244.6% | **6.02** | 7.0% | 7.38 | ✓ |
| BTCUSDT | 53 | +296.5% | **10.07** | 3.7% | 33.17 | ✓ |
| SOLUSDT | 48 | +419.1% | **7.04** | 7.0% | 24.95 | ✓ |
| UNIUSDT | 53 | +377.4% | **4.14** | 12.5% | 5.51 | ✓ |

**Result**: 4 / 4 assets passed (threshold ≥ 3). Walk-forward OOS Sharpe: 6.015.

### Extended Asset Test (v9, 10 assets)

| Asset | Trades | Return | Sharpe |
|---|---|---|---|
| ETHUSDT | 21 | +108.2% | 5.39 |
| BTCUSDT | 27 | +100.1% | 4.89 |
| SOLUSDT | 25 | +140.4% | 3.86 |
| BNBUSDT | 31 | +131.3% | 3.66 |
| UNIUSDT | 24 | +167.4% | 2.95 |
| ADAUSDT | 24 | +121.0% | 3.08 |
| LINKUSDT | 18 | +83.9% | 3.05 |
| AVAXUSDT | 25 | +103.9% | 2.53 |
| DOTUSDT | 23 | +88.8% | 2.10 |
| XRPUSDT | 25 | +68.4% | 1.41 |

Total: 243 trades over 27 months (≈ 9/month).

---

## Validation History

| Version | WF OOS Sharpe | Multi-Asset | Status |
|---|---|---|---|
| v8 | 3.877 | 4/4 | Superseded |
| v9 | 6.471 | 4/4 | Superseded 2026-04-16 |
| **v9vol5** | **6.015** | **4/4** | **ACTIVE** |

v9vol5 change from v9: VWAP(50)-guided TP extension (long below VWAP → TP_MULT 2.0→2.3). Walk-forward efficiency 1.154.

---

## Files

```
reversion/
├── strategy.py                    # Production: ReversionV9 (v9vol5 body)
├── edge_condition.py              # Returns True when 4h DI latch condition is met
├── signal_generator.py            # Stateless: ENTRY / TP / SL / EXPIRE per bar
├── research/
│   └── versions/
│       ├── v9_class.py            # Prior production (reference)
│       └── v9_vol5_class.py       # Current production source
└── validation/
    ├── walk_forward.py            # Single IS window, OOS holdout (no refit)
    ├── multi_asset.py             # Generalizability across 4 assets
    └── results/                   # JSON + markdown (timestamped, never deleted)
```
