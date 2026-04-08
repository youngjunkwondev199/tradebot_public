# Supertrend v17 Validation Report

**Version**: v17
**Strategy Class**: SupertrendV17
**IS Period**: 2017-01-01 → 2023-12-31
**OOS Period**: 2024-01-01 → 2026-04-01
**Primary Asset**: ETHUSDT
**Generalization Assets**: BTCUSDT, SOLUSDT, UNIUSDT
**Strategy Params**: ATR_PERIOD=10, MULTIPLIER=2.5, MAX_BARS=400, SMA_PERIOD=200, LEGS=(1/3, 1/3, 1/3)

---

## Walk-Forward Result: FAIL

| Metric | IS | OOS | Threshold | Pass |
|---|---|---|---|---|
| Trades | 419 | 154 | ≥ 10 | ✓ |
| Total Return | 2357.79% | 22.41% | — | — |
| Sharpe | 1.224 | 0.357 | > 0.8 | ✗ |
| Max Drawdown | 28.96% | 24.79% | < 25% | ✓ |
| Win Rate | — | — | — | — |
| Profit Factor | — | — | — | — |

**WFE Ratio** (OOS Sharpe / IS Sharpe): 0.292

**Failed criterion**: OOS Sharpe 0.357 < 0.8 threshold. Substantial IS→OOS degradation (WFE 0.29).

---

## Multi-Asset Result: FAIL

| Asset | Trades | Return | Sharpe | MaxDD | PF | Pass |
|---|---|---|---|---|---|---|
| ETHUSDT | 154 | 22.41% | 0.357 | 24.79% | 1.188 | ✓ |
| BTCUSDT | 155 | -3.89% | — | 32.15% | 1.002 | ✓ |
| SOLUSDT | 151 | -14.84% | — | 31.14% | 0.970 | ✗ |
| UNIUSDT | 146 | -23.98% | — | 33.63% | 0.959 | ✗ |

**Assets Passing**: 2 / 4 (threshold: 3)

BTC barely passes on profit factor alone (PF 1.002, return -3.89%). SOL and UNI both fail. The pattern is consistent with v18 multi-asset — this is not a v17-specific issue but a structural limitation of the strategy on higher-beta altcoins in the 2024-2026 OOS window.

---

## Overall Verdict: REJECTED

Both walk-forward and multi-asset tests failed.

**Failed criteria**:
- OOS Sharpe: 0.357 (need > 0.8)
- Multi-asset: 2/4 passing (need ≥ 3)

**Comparison to v18**: v17 is marginally worse on walk-forward OOS (Sharpe 0.357 vs v18's 0.409). This is expected — v17 has fewer legs (3 vs 4), so it captures less of each breakout move. The triple-TP structure is confirmed inferior to quad-TP on OOS data.

**Action**: Return to research phase. v18 (quad TP) remains the better base. Do not re-test v17 variants — the triple-TP regression vs quad-TP is confirmed.
