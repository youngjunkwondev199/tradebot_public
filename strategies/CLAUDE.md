# Strategies — Shared Context

## Overview
Two independent strategies share a common capital pool and are regime-routed by the orchestrator.
Each strategy directory has the same structure:
```
strategy.py          — production class (promoted after OOS validation passes)
edge_condition.py    — bool gate called by orchestrator per symbol
signal_generator.py  — stateless signal interface called by orchestrator
research/
  versions/
    v{N}_class.py    — importable class, safe to import in validation (no module-level code)
    v{N}_*.py        — exploratory scripts, run as __main__, never imported
validation/
  walk_forward.py    — OOS walk-forward test (single IS window, no refit)
  multi_asset.py     — generalizability test across 4+ assets
  results/           — JSON + markdown results, never deleted (timestamp-suffix on re-run)
```

## Active Production Strategies
| Dir         | Class           | Timeframe | Key Parameters                          |
|-------------|-----------------|-----------|------------------------------------------|
| supertrend/ | SupertrendFlip  | 1h        | ATR=77, mult=2.5, SMA200, half-TP + flip |
| reversion/  | ReversionV9     | 4h        | DI thresh=10, ST flip limit, TP/SL       |

## IS/OOS Split
- IS: 2017-01-01 → 2023-12-31 (parameter selection only)
- OOS: 2024-01-01 → 2026-04-01 (true holdout, run once, never guide changes)

## Validation Gate Rule
- **strategy.py is the OUTPUT of validation, not the input**
- Validate new candidates from `research/versions/*_class.py` (never from strategy.py)
- Promote to strategy.py only after OOS criteria pass (Sharpe > 0.8, MaxDD < 25%, n ≥ 10)

## Shared Indicators
All indicators live in `shared/indicators.py` (project root). Import from there:
```python
from shared.indicators import atr, supertrend, sma, adx
```
Do not reimplement ATR, SMA, Supertrend, or ADX anywhere in strategy code.

## What Is NOT in Scope for Strategy Agents
- Orchestrator wiring → see `orchestrator/`
- Backtest engine implementation → see `backtest/`
- Do not modify `shared/indicators.py` without explicit approval
