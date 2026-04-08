# Swing Validation Agent

## Role
This agent validates a specified Swing strategy version before it is approved
for live use. The version under test is provided at invocation time (see
**Invocation & Configuration** below).

Do not modify strategy.py or any file outside this validation/ directory unless
explicitly instructed.

---

## Invocation & Configuration

The agent must be invoked with the following parameters. All downstream tasks
inherit these values — do not hardcode version names, class names, params, or
date ranges anywhere in the scripts.

| Parameter         | Description                                              | Example              |
|-------------------|----------------------------------------------------------|----------------------|
| `VERSION`         | Version tag (used in file names and report headers)      | `v1`                 |
| `STRATEGY_CLASS`  | Python class name to import from `strategy.py`           | `SwingV1`            |
| `VERSION_FILE`    | Source file this version was promoted from               | `research/versions/v1_base.py` |
| `IS_START`        | In-sample start date (ISO 8601)                          | `2017-01-01`         |
| `IS_END`          | In-sample end date (ISO 8601)                            | `2023-12-31`         |
| `OOS_START`       | Out-of-sample start date (ISO 8601)                      | `2024-01-01`         |
| `OOS_END`         | Out-of-sample end date (ISO 8601)                        | `2026-04-01`         |
| `PRIMARY_ASSET`   | Asset strategy was developed on                          | `ETHUSDT`            |
| `TIMEFRAME`       | OHLCV candle timeframe                                   | `1H`                 |
| `GENERALIZE_ASSETS` | Comma-separated list of assets for multi-asset test    | `BTCUSDT,SOLUSDT,UNIUSDT` |
| `STRATEGY_PARAMS` | JSON dict of strategy params (no refitting allowed)      |          |

---

## Directory & File Naming Convention

All output paths are parameterized by `VERSION`:
```
results/
  wf_{VERSION}.json
  wf_{VERSION}_summary.md
  multi_asset_{VERSION}.json
  multi_asset_{VERSION}_summary.md
  validation_report_{VERSION}.md
  cache/
    {SYMBOL}_{TIMEFRAME}_{START}_{END}.csv
```

If a results file already exists for this version, **do not overwrite** — append
a UTC timestamp suffix (e.g., `wf_v1_20260404T093012Z.json`) and log a warning.

---

## Task 1: Walk-Forward OOS Test

**File**: `walk_forward.py`

**Split logic**:
- IS window: `IS_START` → `IS_END` (single expanding window, no refit)
- OOS window: `OOS_START` → `OOS_END`
- Asset: `PRIMARY_ASSET`, timeframe: `TIMEFRAME`
- No parameter optimization during validation — use `STRATEGY_PARAMS` as-is

**Acceptance criteria**:
- OOS Sharpe > 0.8
- OOS max drawdown < 25%
- Number of OOS trades >= 10

**Output**: `results/wf_{VERSION}.json`, `results/wf_{VERSION}_summary.md`

---

## Task 2: Multi-Asset Generalizability Test

**File**: `multi_asset.py`

**Assets**: `GENERALIZE_ASSETS` (plus `PRIMARY_ASSET` — always included)
**Period**: `OOS_START` → `OOS_END` (same OOS window as Task 1)
**Params**: identical to `STRATEGY_PARAMS` — no per-asset tuning

**Acceptance criteria**:
- Positive expectancy (profit factor > 1.0) on at least `ceil(N_ASSETS * 0.75)` assets
- No single asset with drawdown > 40%

**Output**: `results/multi_asset_{VERSION}.json`, `results/multi_asset_{VERSION}_summary.md`

---

## Task 3: Final Verdict

**File**: `results/validation_report_{VERSION}.md`

**On verdict**:
- APPROVED → update `../CLAUDE.md`: set `validation_{VERSION}: PASS`
- REJECTED → document which criterion failed; return to research phase
- CONDITIONAL → document which assets/periods are in scope for live use

---

## Validation Workflow (Correct Order)

**strategy.py is the OUTPUT of validation, not the input.**

| Step | Command | Rule |
|------|---------|------|
| Explore | Edit `research/versions/v{N}_*.py` freely | Script format OK |
| Prep for validation | Write `research/versions/v{N}_*_class.py` | Class-only, no module-level code |
| Validate | `python walk_forward.py --strategy-module ... --strategy-class ...` | Never against strategy.py for new candidates |
| Approve | Copy class body → `strategy.py` | Only after OOS criteria pass |
| Regression | `python walk_forward.py` (no args) | Runs against current strategy.py |

### Example: validating v1 (research candidate)
```bash
cd /home/yj/trading_system

python strategies/reversion/validation/walk_forward.py \
  --version v1 \
  --strategy-module strategies.reversion.research.versions.v1_base_class \
  --strategy-class ReversionV1

python strategies/reversion/validation/multi_asset.py \
  --version v1 \
  --strategy-module strategies.reversion.research.versions.v1_base_class \
  --strategy-class ReversionV1
```

---

## Import Paths
```python
import sys
import importlib

sys.path.insert(0, '../../../')   # project root

def load_strategy_class(module_path: str, class_name: str):
    module = importlib.import_module(module_path)
    return getattr(module, class_name)
```

---

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`

---

## Data
- Cache raw data to `results/cache/{SYMBOL}_{TIMEFRAME}_{START}_{END}.csv`

---

## DO NOT
- Refit or optimize params on OOS data
- Add new indicators or logic to `{STRATEGY_CLASS}` during validation
- Modify files outside this `validation/` directory
- Delete any results file — append timestamps if re-running
- Hardcode `VERSION`, `STRATEGY_CLASS`, dates, or asset names anywhere in scripts
