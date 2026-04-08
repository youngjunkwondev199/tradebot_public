# Supertrend v21 Validation Report

**Version**: v21
**Strategy Class**: SupertrendV21
**Source File**: research/versions/v21_trailing_stop_class.py
**IS Period**: 2017-01-01 → 2023-12-31
**OOS Period**: 2024-01-01 → 2026-04-01
**Primary Asset**: ETHUSDT
**Generalization Assets**: BTCUSDT, SOLUSDT, UNIUSDT
**Strategy Params**: ATR=10, mult=2.5, SMA200 filter, longs only, quad TP 25/25/25/25, trail_atr_mult=1.0

---

## Walk-Forward Result: FAIL

| Metric | IS | OOS | Threshold | Pass |
|--------|-----|-----|-----------|------|
| Trades | 419 | 154 | ≥10 | ✓ |
| Total Return | 2587.93% | 25.64% | — | — |
| Sharpe | 1.222 | 0.383 | >0.8 | ✗ |
| Max Drawdown | 28.96% | 24.30% | <25% | ✓ |
| WFE Ratio | — | 0.313 | — | — |

**Failing criterion**: OOS Sharpe 0.383 < 0.80

---

## Multi-Asset Result: FAIL

| Asset | Trades | Return | Sharpe | MaxDD | PF | Pass |
|-------|--------|--------|--------|-------|----|------|
| ETHUSDT | 154 | +25.64% | — | 24.3% | 1.200 | ✓ |
| BTCUSDT | 155 | +2.54% | — | 30.86% | 1.052 | ✓ |
| SOLUSDT | 151 | -13.3% | — | 28.62% | 0.982 | ✗ |
| UNIUSDT | 146 | -25.5% | — | 34.02% | 0.956 | ✗ |

Assets passing: 2 / 4 (need 3)

**Regression**: v20 passed 3/4 assets; v21 passes only 2/4.

---

## Overall Verdict: REJECTED

### Why it failed

The trailing stop on the final leg **hurts more than it helps** in OOS conditions:

1. **OOS Sharpe collapses** (1.222 IS → 0.383 OOS, WFE 0.31). v20 achieved 0.560. The trailing stop is adding noise, not capturing extra trend.

2. **Multi-asset regression**: v20 passed ETH/BTC/UNI; v21 drops UNI (PF 0.956) and SOL remains negative. The trailing stop doesn't generalize.

3. **Root cause hypothesis**: The 1×ATR trail is too tight on 1h ETH data. In volatile regimes, the trail triggers prematurely on the final leg, converting what would have been a larger winner (held to flip) into an early exit below the flip price. The "last leg" trades that previously ran to flip exit are now exiting earlier at worse prices in bear-trending conditions.

### What this tells us about the edge

Consistent with the documented pattern: the edge is in **momentum breakouts running to the next flip line**. The trailing stop cuts the final leg short, capturing less of those runs. The SMA200 regime filter already handles bear markets; the trailing stop adds a second, noisier exit that competes with the core mechanism.

### Action

- Do **not** promote to `strategy.py`
- Do **not** re-test with different `TRAIL_ATR_MULT` values (2.0, 3.0) — the direction is wrong; tightening or loosening the trail doesn't fix the fundamental issue
- v20 (CONDITIONAL, ETH/BTC/UNI) remains the best validated version
- Return to research phase; see `../CLAUDE.md` for remaining Next Directions
