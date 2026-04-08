# Supertrend v21 (SupertrendV21) — Multi-Asset Generalizability Summary
**Run**: 2026-04-04T06:56:40.029248+00:00  
**Timeframe**: 1h  
**OOS Period**: 2024-01-01 → 2026-04-01  

## Results by Asset

| Asset | Trades | Return | Sharpe | MaxDD | PF | Pass |
|---|---|---|---|---|---|---|
| ETHUSDT | 154 | 25.64% | 0.383 | 24.3% | 1.2 | ✓ |
| BTCUSDT | 155 | 2.54% | 0.132 | 30.86% | 1.052 | ✓ |
| SOLUSDT | 151 | -13.3% | -0.052 | 28.62% | 0.982 | ✗ |
| UNIUSDT | 146 | -25.5% | -0.116 | 34.02% | 0.956 | ✗ |

**Assets Passing**: 2 / 4  (threshold: 3)

**Prior Version Comparison** (v20): 3 assets passing → now 2. ⚠️ REGRESSION

## Verdict: FAIL

**Action**: Multi-asset test failed. Do not promote to live.
Investigate per-asset failures.