# v2 DI+Supertrend — Research Notes

**Strategy file:** `versions/v2_di_st_class.py` — class `ReversionV2`  
**Data:** 4h OHLCV, IS `<2024-01-01`, OOS `>=2024-01-01`  
**Assets tested:** ETHUSDT, BTCUSDT

---

## Signal logic

1. Latch when `|di_diff| > 20` (strong trend detected)
2. On supertrend flip while latched → place limit order at `flip_close ± ATR * ATR_MULT`
3. Exits: ATR-based SL, MAX_HOLD (time decay), reverse fill

Emergency close (`|di_diff| > 25`) was removed — SL + time decay are the only exits.

---

## Parameter sweeps

### ATR_MULT sweep (no SL, MAX_HOLD=111)

| ATR_MULT | ETH IS | ETH OOS (Sharpe) | BTC IS | BTC OOS (Sharpe) |
|----------|--------|------------------|--------|------------------|
| 3.0 | -81.7% | +50.9% / **5.23** | -80.8% | +1.2% / 1.10 |
| 2.0 | -71.9% | +25.0% / **3.73** | -52.6% | +101.9% / **16.20** |
| 1.0 | -52.0% | -19.9% / -2.59 | -53.6% | +55.9% / 10.95 |

### With SL added (MAX_HOLD=111)

| ATR_MULT | SL_MULT | ETH OOS | BTC OOS | dominant exit |
|----------|---------|---------|---------|---------------|
| 0.3 | 5.0 | -50.4% / -12.33 | +14.2% / 3.70 | expire |
| 0.2 | 3.0 | -54.0% / -18.75 | +11.4% / 3.28 | sl |

---

## Key insights

**ATR_MULT is the dominant lever.**
High values (2–3) require a deep pullback before the limit fills — fewer entries but
higher quality. Low values (0.2–0.3) fill on shallow dips that continue running,
leading to SL/expire domination and poor OOS.

**`reverse` exits are the only net-positive exit type.**
When a counter-signal fires quickly and the position is flipped, returns are positive.
`sl` and `expire` trades are net losers across all tested configs.

**IS is consistently negative; OOS varies.**
The 2017–2023 IS period contains bear markets and choppy regimes where the strategy
suffers. The 2024+ OOS period appears more favorable — possible regime dependency.
This IS/OOS inversion should be investigated before drawing conclusions.

**Adding SL hurt OOS vs. the no-SL sweep.**
ATR_MULT=2–3 without SL produced the best OOS results. Adding SL at low ATR_MULT
values likely cuts winners early. Worth testing SL at ATR_MULT=2–3.

**Signal frequency is very low.**
~5 signals/year on ETH IS. Only 7.5% of supertrend flips have a preceding strong
trend latch. Strategy is highly selective.

---

## Next steps

- Test ATR_MULT=2–3 with SL_MULT tuned (e.g. 3–5×) to see if SL improves or hurts
- Investigate IS/OOS regime difference (bull vs bear, volatility regime)
- Consider adding TP (e.g. supertrend line or prior swing) alongside SL
