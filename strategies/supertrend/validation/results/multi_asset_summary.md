# SupertrendV18 — Multi-Asset Generalizability Summary
**Run**: 2026-04-04T02:32:11.556263  
**Timeframe**: 1h  
**OOS Period**: 2024-01-01 → 2026-04-01  

## Results by Asset

| Asset | Trades | Return | Sharpe | MaxDD | PF | Pass |
|---|---|---|---|---|---|---|
| ETHUSDT | 154 | 28.76% | 0.409 | 24.71% | 1.215 | ✓ |
| BTCUSDT | 155 | 2.71% | 0.135 | 30.75% | 1.054 | ✓ |
| SOLUSDT | 151 | -12.87% | -0.046 | 29.03% | 0.984 | ✗ |
| UNIUSDT | 146 | -21.52% | -0.053 | 34.02% | 0.979 | ✗ |

**Assets Passing**: 2 / 4  (threshold: 3)

## Verdict: FAIL

**Action**: Multi-asset test failed. Do not promote to live.
Investigate per-asset failures. Consider whether v18 quad-TP is ETH-specific.
Options: (a) restrict live use to ETH only with caveat, (b) revert to v14 and retest, (c) redesign TP logic.