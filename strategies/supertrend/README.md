# Supertrend Strategy

## Edge Condition (hypothesis)
Outperforms in trending markets. Candidate filter: `close > 100SMA` or `ADX > 25`.
`edge_condition.py` is a placeholder — to be finalized after walk-forward + multi-asset validation confirms generalizability.

## Current Production Version: v18_quad_tp

### Parameters
| Parameter | Value |
|---|---|
| ATR period | 10 |
| ATR multiplier | 2.5 |
| Trend filter | SMA(100) |
| Signal | Long-only, Supertrend direction flip |
| TP levels | 25%@1R, 25%@2R, 25%@3R, 25%@4R |

### Source
- Research: `research/versions/v18_quad_tp.py`
- Production: `strategy.py` (promoted from v18)

## Version History
| Version | Key Change | Result |
|---|---|---|
| v1 | Base supertrend long/short | Baseline |
| v14 | Partial TP baseline | Improved |
| v18 | 4-level quad TP, SMA100 filter | Best IS on ETHUSDT |
| v19–v21 | Trailing stop variants | Did not improve on v18 |

## Validation Status
- [x] In-sample: ETHUSDT 2016–2023
- [ ] Walk-forward OOS: 2024–2026
- [ ] Multi-asset: BTCUSDT, SOLUSDT, UNIUSDT

## Files
```
supertrend/
├── strategy.py          # Production (v18 canonical)
├── edge_condition.py    # Environment filter (placeholder)
├── signal_generator.py  # Orchestrator interface
├── research/            # Append-only version history
└── validation/          # Walk-forward + multi-asset tests
```
