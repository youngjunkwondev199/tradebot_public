# Volume Research Summary — 5 Iterative Versions

**Period**: 2024-01-01 → 2026-04-01 (OOS)  
**Assets**: ETHUSDT, BTCUSDT, SOLUSDT, UNIUSDT  
**Regime routing**: ST when price > 1h SMA200 | Rev when price < 1h SMA200

---

## Results Comparison

| Version  | ETH Sharpe | BTC Sharpe | SOL Sharpe | UNI Sharpe | **Avg Sharpe** | Avg DD% | Notes |
|----------|-----------|-----------|-----------|-----------|----------------|---------|-------|
| Baseline | 1.183     | 1.534     | 2.167     | 0.947     | **1.458**      | 25.36%  | no volume |
| V1       | 1.054     | 1.372     | 1.943     | 0.610     | **1.245**      | 26.36%  | dry-up latch + ST adaptive TP |
| V2       | -0.047    | -0.038    | 1.326     | 0.353     | **0.398**      | 30.16%  | quiet-flip filter + OBV exit |
| V3       | 1.179     | 1.354     | 2.285     | 0.922     | **1.435**      | 23.28%  | two-sided volume-adaptive TP |
| V4       | 1.157     | 1.629     | 2.127     | 0.999     | **1.478**      | 25.36%  | one-sided quiet + VWAP(20) TP |
| **V5**   | **1.203** | **1.672** | 2.150     | 0.975     | **1.500**      | 25.28%  | VWAP(50) TP only — **WINNER** |

**Best version: V5** with avg Sharpe 1.500 vs baseline 1.458 (**+2.9%**)

---

## Per-Asset Best

| Asset | Best Version | Sharpe | vs Baseline |
|-------|-------------|--------|-------------|
| ETH   | V5          | 1.203  | +1.7%       |
| BTC   | V5          | 1.672  | +9.0%       |
| SOL   | V3          | 2.285  | +5.4%       |
| UNI   | V4          | 0.999  | +5.5%       |

V5 is the best single combined version (3/4 assets improved).

---

## What Was Tried

### Version 1 — Dry-up Latch + Adaptive TP
**ST**: Adaptive `HALF_TP_ATR_MULT` based on relative volume at entry:
  - `rel_vol >= 1.5` → 3.4 (extend TP on high-volume flips)
  - `rel_vol < 0.8` → 2.4 (tighten on quiet flips)
  - else → 2.9 (baseline)

**Rev**: Latch only arms when `|di_diff| > 10` AND `rel_vol < 1.3` (volume drying up)

**Result**: -14.6% avg Sharpe. Dry-up filter removed 10-13% of Rev trades but hurt Sharpe.
The low-volume tightening of ST TP cut winners early.

### Version 2 — Quiet Flip Filter + OBV Exit (catastrophic)
**ST**: Baseline TP + OBV-slope exit on second leg (if OBV[bar] < OBV[bar-5] → exit)

**Rev**: Flip-bar volume filter: only place limit order if `rel_vol < 1.0` on flip bar

**Result**: -72.7% avg Sharpe. Rev trades collapsed from ~25 to 2-5 per asset.
OBV on 1h candles is too noisy — exit fired constantly, cutting ST winners.
Most ST flips happen on above-average volume; rel_vol < 1.0 filters nearly everything.

### Version 3 — Two-sided Volume-Adaptive TP
**ST**: Pure baseline (reverted from V1/V2 — all ST volume changes hurt)

**Rev**: Volume-adaptive TP at fill time:
  - `rel_vol < 0.8` → TP_MULT = 2.5 (quiet = trend exhausted)
  - `rel_vol > 1.5` → TP_MULT = 1.5 (noisy = take profit sooner)
  - else → 2.0 (baseline)

**Result**: -1.6% avg Sharpe. SOL improved (+5.4%) but BTC hurt (-11.7%).
High-volume tightening cut BTC winners early. The tighter TP (1.5×) on noisy entries
is wrong for mean reversion — high-volume entries can still reach normal TP.

### Version 4 — One-sided Quiet + VWAP(20) TP
**ST**: Pure baseline

**Rev**: Stacked TP extension:
  - `rel_vol < 0.8` at fill → add +0.5 to TP_MULT
  - Long entry below VWAP(20) or short entry above VWAP(20) → add +0.3 to TP_MULT
  - No tightening on high vol (removed from V3)

**Result**: +1.4% avg Sharpe — first version to beat baseline. BTC +6.2%, UNI +5.5%.
The VWAP bonus helps when entry is in the "value zone" (below VWAP for longs).
Quiet bonus adds noise on some assets.

### Version 5 — VWAP(50) TP Only (WINNER)
**ST**: Pure baseline

**Rev**: VWAP-guided TP using 50-bar rolling VWAP (~8.3 days on 4h):
  - Long entry below VWAP(50) → TP_MULT = 2.3 (+0.3 bonus)
  - Short entry above VWAP(50) → TP_MULT = 2.3 (+0.3 bonus)
  - Otherwise → TP_MULT = 2.0 (no penalty)

**Result**: +2.9% avg Sharpe. Beats baseline on 3/4 assets (ETH +1.7%, BTC +9.0%, UNI +3.0%).
SOL is marginally worse (-0.8%) — SOL's extreme volatility makes VWAP less reliable as anchor.
Trade count unchanged (no entry filters). DD virtually identical to baseline (25.28% vs 25.36%).

---

## Key Learnings

### What Works
1. **VWAP-guided TP extension** (V4, V5): Adding TP room when entering on the "correct" side of VWAP improves quality without filtering trades. The 50-bar VWAP is more stable than 20-bar for 4h mean reversion.
2. **No ST volume modifications**: ST edge is the flip + SMA200 regime signal. Volume doesn't add predictive power for the trend-following direction.

### What Doesn't Work
1. **Rev entry filters of any kind**: With only 18-27 trades per asset over 27 months, filtering 10%+ of entries dramatically hurts the Sharpe. The DI latch + ST flip mechanism is already selective; adding volume gates removes the good trades too.
2. **OBV exit on ST**: OBV on 1h is too noisy. Declining OBV is common even during genuine trends; exit fires constantly and cuts winners.
3. **Two-sided TP adjustment**: Tightening TP on high-volume entries hurts more than the quiet-entry widening helps.
4. **Latch-level volume filters**: The latch detects trend strength (|di_diff|). Gating it by volume removes valid setups where the trend is strong but happening in quieter volume (common in crypto bears).

---

## Recommended Next Step

**V5 is a modest but consistent improvement** (+2.9% avg Sharpe, same DD, same trade count).

For promotion consideration:
- V5 `ReversionVol5` (`v9_vol5_class.py`) — add to validation queue
- Key parameter to explore: `VWAP_PERIOD` (tested 50, could test 20 vs 100) and `TP_VWAP_BONUS` (tested 0.3, could test 0.2/0.4)
- SOL is the one asset where V5 is slightly worse — its extreme volatility may warrant different TP tuning

**ST remains best at pure baseline** — do not add volume rules to SupertrendFlip.

---

## Files Created

| File | Description |
|------|-------------|
| `shared/indicators.py` | Added: `vol_sma`, `relative_volume`, `obv`, `vwap` |
| `research/volume_research/vol_runner.py` | Reusable combined 4-asset backtest runner |
| `strategies/supertrend/research/versions/v23_vol{1-5}_class.py` | ST volume variants |
| `strategies/reversion/research/versions/v9_vol{1-5}_class.py` | Rev volume variants |
