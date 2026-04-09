# Supertrend Validation Agent

## Role
Validates a Supertrend strategy version before promotion to `strategy.py`.
Do not modify `strategy.py` or any file outside this `validation/` directory.

## Invocation Parameters
| Parameter          | Description                                           | Example                               |
|--------------------|-------------------------------------------------------|---------------------------------------|
| `VERSION`          | Version tag                                           | `v23`                                 |
| `STRATEGY_CLASS`   | Python class name                                     | `SupertrendFlip`                      |
| `VERSION_FILE`     | Source file path                                      | `research/versions/v23_atr77_class.py`|
| `IS_START/IS_END`  | In-sample window                                      | `2017-01-01` / `2023-12-31`           |
| `OOS_START/OOS_END`| Out-of-sample window                                  | `2024-01-01` / `2026-04-01`           |
| `PRIMARY_ASSET`    | Development asset                                     | `ETHUSDT`                             |
| `TIMEFRAME`        | Candle timeframe                                      | `1H`                                  |
| `GENERALIZE_ASSETS`| Comma-separated generalization assets                 | `BTCUSDT,SOLUSDT,UNIUSDT`             |

## File Naming
```
results/
  wf_{VERSION}.json / wf_{VERSION}_summary.md
  multi_asset_{VERSION}.json / multi_asset_{VERSION}_summary.md
  validation_report_{VERSION}.md
```
Never overwrite existing results — append UTC timestamp suffix on re-run.

## Task 1: Walk-Forward OOS Test (`walk_forward.py`)
- Single IS window, no refit. OOS is pure holdout.
- **Acceptance**: OOS Sharpe > 0.8, MaxDD < 25%, n_trades ≥ 10

## Task 2: Multi-Asset Generalizability (`multi_asset.py`)
- Same OOS window, same params (no per-asset tuning)
- **Acceptance**: profit_factor > 1.0 on ≥ 75% of assets; no single asset MaxDD > 40%

## Task 3: Final Verdict (`results/validation_report_{VERSION}.md`)
- APPROVED → promote: copy class body to `../strategy.py`; update `../CLAUDE.md`
- REJECTED → document failing criterion; return to research
- CONDITIONAL → document scope constraints; update `../CLAUDE.md`

## Validation Workflow
| Step | Action |
|------|--------|
| Explore | Edit `research/versions/v{N}_*.py` freely |
| Prep | Write `research/versions/v{N}_class.py` (class only, no module-level code) |
| Validate | `python walk_forward.py --strategy-module ... --strategy-class ...` |
| Approve | Copy class body → `strategy.py` only after OOS pass |
| Regression | `python walk_forward.py` (no args) — tests current `strategy.py` |

## Example: Validate SupertrendFlip (v23) Standalone
```bash
cd /home/yj/trading_system

python strategies/supertrend/validation/walk_forward.py \
  --version v23 \
  --strategy-module strategies.supertrend.research.versions.v23_atr77_class \
  --strategy-class SupertrendFlip

python strategies/supertrend/validation/multi_asset.py \
  --version v23 \
  --strategy-module strategies.supertrend.research.versions.v23_atr77_class \
  --strategy-class SupertrendFlip
```

## Import Pattern
```python
import sys, importlib
sys.path.insert(0, '../../../')  # project root

def load_strategy_class(module_path: str, class_name: str):
    module = importlib.import_module(module_path)
    return getattr(module, class_name)
```

## Data
- Source: `data/fetcher.py` → `fetch_ohlcv(symbol, start, end, timeframe)`
- Cache to `results/cache/{SYMBOL}_{TIMEFRAME}_{START}_{END}.parquet`

## Environment
- Python: `/home/yj/backtest/venv/bin/python`

## DO NOT
- Refit or optimize params on OOS data
- Modify `strategy.py` or research files from here
- Delete any results file (timestamp-suffix instead)
- Hardcode version names, class names, or dates in scripts
