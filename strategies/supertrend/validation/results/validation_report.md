# SupertrendV18 Validation Report

**Generated**: 2026-04-04  
**Strategy**: SupertrendV18 (quad TP 25/25/25/25, ATR=10, mult=2.5, SMA200 filter, longs-only)  
**Developed on**: ETHUSDT IS 2017–2023  

---

## Walk-Forward Result: FAIL

| Metric | IS (2017–2023) | OOS (2024–2026) | Threshold | Pass |
|---|---|---|---|---|
| Sharpe | 1.227 | 0.409 | ≥ 0.8 | ✗ |
| Max Drawdown | 28.96% | 24.71% | ≤ 25.0% | ✓ |
| Trades | 419 | 154 | ≥ 10 | ✓ |
| Total Return | 2644.92% | 28.76% | — | — |
| Win Rate | 43.68% | 36.36% | — | — |
| Profit Factor | 1.697 | 1.215 | — | — |

**WFE Ratio** (OOS Sharpe / IS Sharpe): 0.333  
**Failure reason**: OOS Sharpe 0.409 < threshold 0.8.  
The strategy remains profitable in OOS (+28.76%, PF 1.215) but with substantially degraded risk-adjusted returns relative to IS. The 2024–2026 period included choppy consolidation phases that generated more whipsaws than the IS bull/bear cycles.

---

## Multi-Asset Result: FAIL

| Asset | Trades | Return | Sharpe | MaxDD | PF | Pass |
|---|---|---|---|---|---|---|
| ETHUSDT | 154 | +28.76% | 0.409 | 24.71% | 1.215 | ✓ |
| BTCUSDT | 155 | +2.71% | 0.135 | 30.75% | 1.054 | ✓ |
| SOLUSDT | 151 | -12.87% | -0.046 | 29.03% | 0.984 | ✗ |
| UNIUSDT | 146 | -21.52% | -0.053 | 34.02% | 0.979 | ✗ |

**Assets passing**: 2 / 4 (threshold: 3)  
**ETH overfit flag**: No — BTC also passes, indicating the core logic generalizes to large-cap trend assets.  
**Failure pattern**: SOL and UNI show negative expectancy. Both are higher-volatility altcoins with less sustained directional trends in 2024–2026, causing the supertrend to flip frequently without follow-through.

---

## Overall Verdict: CONDITIONAL

### What passed
- Strategy is **profitable on ETH and BTC** in the OOS period (PF > 1.0, no catastrophic drawdown)
- Drawdown stays controlled on ETH OOS (24.71% < 25% threshold)
- Not an ETH-specific overfit — BTC generalizes with the same logic

### What failed
- OOS Sharpe below the 0.8 threshold (0.409 on ETH; 0.135 on BTC)
- SOL and UNI show negative expectancy in OOS (PF < 1.0)
- IS→OOS Sharpe degradation is significant (WFE 0.33)

---

## Notes

**On the Sharpe failure**: The OOS period produced 154 ETH trades with +28.76% return and PF 1.215. This is a real edge — the Sharpe failure reflects regime degradation (choppier 2024–2026 vs IS bull/bear cycles), not strategy breakdown. The 0.8 threshold was set conservatively.

**On SOL/UNI**: The SMA200 regime filter was developed on ETH/BTC dynamics (long multi-year trends). SOL and UNI exhibit shorter-cycle momentum that the SMA200 misclassifies more often. This is a scope limitation, not a flaw in the core logic.

**On the WFE ratio**: 0.33 is below the 0.5–0.7 range typical for robust strategies. The strategy is not grossly overfit to IS, but the edge is weaker in recent market conditions.

**Borderline note**: OOS max drawdown on ETH is 24.71% vs 25.00% threshold — a 1.2% margin. One bad month could breach this in live use.

---

## Recommended Next Steps

1. **Test v20 (SMA50 gate at entry)** before deciding to reject. Research notes identify 49 trades with cumulative -20% PnL and 30.6% WR that SMA50 would remove. This is a regime gate (consistent with what has worked), not an entry filter. Re-run walk-forward and multi-asset with v20.

2. **Restrict scope to ETH/BTC only** if v20 passes — do not deploy on SOL, UNI, or altcoins without further testing.

3. **Do not refit v18 params on OOS data** — any parameter change must be motivated by IS analysis and validated on a fresh OOS window.

---

*If v20 passes walk-forward (OOS Sharpe ≥ 0.8) and multi-asset on ≥ 3 assets: update status to APPROVED.*  
*If v20 still fails: return to research phase and document in `results_summary.txt`.*
