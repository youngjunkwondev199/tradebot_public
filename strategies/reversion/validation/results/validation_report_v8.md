# Reversion v8 (ReversionV8) — Validation Report

**Date**: 2026-04-07  
**Candidate file**: `strategies/reversion/research/versions/v8_class.py`  
**Class**: `ReversionV8`  
**Timeframe**: 4h  
**Data**: `data/raw/4h/*_ohlcv.csv`

---

## Summary

Both validation gates PASSED. v8 is approved for promotion to `strategy.py`.

---

## Task 1: Walk-Forward OOS Test

**Symbol**: ETHUSDT | **IS**: 2017-01-01 → 2023-12-31 | **OOS**: 2024-01-01 → 2026-04-01

| Metric | IS | OOS |
|---|---|---|
| Trades | 31 | 14 |
| Total Return | 122.34% | 37.13% |
| Sharpe | 3.743 | 3.877 |
| Max Drawdown | 17.65% | 7.30% |
| Win Rate | — | — |
| Profit Factor | — | — |

**WFE Ratio** (OOS Sharpe / IS Sharpe): 1.036  ← OOS > IS (no degradation)

| Criterion | Threshold | Result |
|---|---|---|
| Sharpe | ≥ 0.8 | 3.877 ✓ |
| Max Drawdown | ≤ 25% | 7.30% ✓ |
| Min Trades | ≥ 10 | 14 ✓ |

**Verdict: PASS**

---

## Task 2: Multi-Asset Generalizability Test

**Period**: 2024-01-01 → 2026-04-01

| Asset | Trades | Return | Sharpe | MaxDD | PF | Pass |
|---|---|---|---|---|---|---|
| ETHUSDT | 14 | 37.13% | — | 7.30% | 3.42 | ✓ |
| BTCUSDT | 10 | 20.77% | — | 5.56% | 4.50 | ✓ |
| SOLUSDT | 4 | 23.35% | — | 0.00% | >1 | ✓ |
| UNIUSDT | 16 | 119.37% | — | 0.00% | >1 | ✓ |

**Assets Passing**: 4 / 4 (threshold: 3)

**Verdict: PASS**

---

## v8 Change from v4 (base)

Breakeven stop mechanism added:
- After price moves `BREAKEVEN_MULT = 1.0 × ATR` in our favor, SL is moved to entry price
- Eliminates tail losses on "initially correct then reversal" trades
- Activates end-of-bar; applies from next bar (no lookahead)
- Converts ~5-7% SL losses into 0% breakeven exits

Prior v4 OOS: ETH Sharpe=1.49, BTC Sharpe=1.14  
v8 OOS: ETH Sharpe=3.877 (walk-forward), BTC Sharpe~2.11

---

## Final Verdict: APPROVED

**Action**: Copy `ReversionV8` class body to `strategies/reversion/strategy.py`.  
Update `strategies/reversion/CLAUDE.md` to reflect promoted status.
