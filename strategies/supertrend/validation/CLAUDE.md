# Supertrend Validation Agent

## Role
This agent validates a specified Supertrend strategy version before it is approved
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
| `VERSION`         | Version tag (used in file names and report headers)      | `v18`                |
| `STRATEGY_CLASS`  | Python class name to import from `strategy.py`           | `SupertrendV18`      |
| `VERSION_FILE`    | Source file this version was promoted from               | `research/versions/v18_quad_tp.py` |
| `IS_START`        | In-sample start date (ISO 8601)                          | `2017-01-01`         |
| `IS_END`          | In-sample end date (ISO 8601)                            | `2023-12-31`         |
| `OOS_START`       | Out-of-sample start date (ISO 8601)                      | `2024-01-01`         |
| `OOS_END`         | Out-of-sample end date (ISO 8601)                        | `2026-04-01`         |
| `PRIMARY_ASSET`   | Asset strategy was developed on                          | `ETHUSDT`            |
| `TIMEFRAME`       | OHLCV candle timeframe                                   | `1H`                 |
| `GENERALIZE_ASSETS` | Comma-separated list of assets for multi-asset test    | `BTCUSDT,SOLUSDT,UNIUSDT` |
| `STRATEGY_PARAMS` | JSON dict of strategy params (no refitting allowed)      | see below            |

**Example `STRATEGY_PARAMS`**:
```json
{
  "atr_period": 20,
  "atr_multiplier": 2.5,
  "sma_filter_period": 100,
  "tp_levels": [
    {"rr": 1, "pct": 0.33},
    {"rr": 2, "pct": 0.33},
    {"rr": 3, "pct": 0.34},
  ]
}
```

These values are passed through to the strategy at runtime and must not be
altered during validation. If params are not explicitly provided at invocation,
read them from `../research/versions/{VERSION_FILE}` and log the extracted
values at the top of each results file.

---

## Directory & File Naming Convention

All output paths are parameterized by `VERSION`:
results/
wf_{VERSION}.json
wf_{VERSION}summary.md
multi_asset{VERSION}.json
multi_asset_{VERSION}summary.md
validation_report{VERSION}.md
cache/
{SYMBOL}{TIMEFRAME}{START}_{END}.parquet

If a results file already exists for this version, **do not overwrite** — append
a UTC timestamp suffix (e.g., `wf_v18_20260404T093012Z.json`) and log a warning.

---

## Task 1: Walk-Forward OOS Test

**File**: `walk_forward.py`

**Split logic**:
- IS window: `IS_START` → `IS_END` (single expanding window, no refit)
- OOS window: `OOS_START` → `OOS_END`
- Asset: `PRIMARY_ASSET`, timeframe: `TIMEFRAME`
- No parameter optimization during validation — use `STRATEGY_PARAMS` as-is

**Why no refit**: params were selected on IS data. Refitting on OOS folds
would contaminate the OOS test. This is a pure hold-out evaluation.

**Metrics to compute**:
- Total return (%)
- Annualized Sharpe ratio (risk-free = 0)
- Max drawdown (%)
- Win rate (%)
- Profit factor
- Number of trades

**Acceptance criteria**:
- OOS Sharpe > 0.8
- OOS max drawdown < 25%
- Number of OOS trades >= 10 (statistical significance floor)

**Output**: `results/wf_{VERSION}.json`, `results/wf_{VERSION}_summary.md`

---

## Task 2: Multi-Asset Generalizability Test

**File**: `multi_asset.py`

**Assets**: `GENERALIZE_ASSETS` (plus `PRIMARY_ASSET` — always included)
**Period**: `OOS_START` → `OOS_END` (same OOS window as Task 1)
**Params**: identical to `STRATEGY_PARAMS` — no per-asset tuning

**Baseline comparison note**: If a prior version's results exist under
`results/multi_asset_{PRIOR_VERSION}.json`, load and compare them. If the
current version fails generalizability but the prior version passed, flag this
explicitly in the summary — it indicates the new additions may have overfit to
`PRIMARY_ASSET`.

**Metrics**: same as Task 1, per asset

**Acceptance criteria**:
- Positive expectancy (profit factor > 1.0) on at least `ceil(N_ASSETS * 0.75)`
  assets, where `N_ASSETS` = len(`GENERALIZE_ASSETS`) + 1 (including primary)
- No single asset with drawdown > 40% (catastrophic failure check)

**Output**: `results/multi_asset_{VERSION}.json`,
`results/multi_asset_{VERSION}_summary.md`

---

## Task 3: Final Verdict

**File**: `results/validation_report_{VERSION}.md`

**Structure**:
Supertrend {VERSION} Validation Report
Version: {VERSION}
Strategy Class: {STRATEGY_CLASS}
IS Period: {IS_START} → {IS_END}
OOS Period: {OOS_START} → {OOS_END}
Primary Asset: {PRIMARY_ASSET}
Generalization Assets: {GENERALIZE_ASSETS}
Strategy Params: {STRATEGY_PARAMS}

Walk-Forward Result: PASS / FAIL
Multi-Asset Result: PASS / FAIL
Overall Verdict: APPROVED / REJECTED / CONDITIONAL

**On verdict**:
- APPROVED → update `../CLAUDE.md`: set `validation_{VERSION}: PASS`
- REJECTED → document which criterion failed; return to research phase
- CONDITIONAL → document which assets/periods are in scope for live use;
  update `../CLAUDE.md` with scope constraints

---

## Validation Workflow (Correct Order)

**strategy.py is the OUTPUT of validation, not the input.**
The circular dependency only appears when that direction gets reversed.

| Step | Command | Rule |
|------|---------|------|
| Explore | Edit `research/versions/v{N}_*.py` freely | Script format OK |
| Prep for validation | Write `research/versions/v{N}_*_class.py` | Class-only, no module-level code |
| Validate | `python walk_forward.py --strategy-module ... --strategy-class ...` | Never against strategy.py for new candidates |
| Approve | Copy class body → `strategy.py` | Only after OOS criteria pass |
| Regression | `python walk_forward.py` (no args) | Runs against current strategy.py |

### Script vs Class File Rule
- `*_class.py` files in `research/versions/`: pure class definition, safe to import
- `*.py` (non-class): may contain module-level execution, do not import in validation

### Example: validating v21 (research candidate)
```bash
cd /home/yj/trading_system

python strategies/supertrend/validation/walk_forward.py \
  --version v21 \
  --strategy-module strategies.supertrend.research.versions.v21_trailing_stop_class \
  --strategy-class SupertrendV21

python strategies/supertrend/validation/multi_asset.py \
  --version v21 \
  --strategy-module strategies.supertrend.research.versions.v21_trailing_stop_class \
  --strategy-class SupertrendV21
```

### Example: regression test (production)
```bash
python strategies/supertrend/validation/walk_forward.py \
  --version v18 --strategy-class SupertrendV18
# (default --strategy-module points to strategy.py)
```

---

## Import Paths
```python
import sys
import importlib

sys.path.insert(0, '../../../')   # project root

# Dynamic class import — use --strategy-module arg, never hardcode strategy.py for new candidates
def load_strategy_class(module_path: str, class_name: str):
    module = importlib.import_module(module_path)
    return getattr(module, class_name)
```

If `backtest/engine.py` does not yet expose a standard `run_backtest()`
interface, implement it locally in `walk_forward.py` and flag for later
consolidation.

---

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`

---

## Data
- Source: `data/fetcher.py` → `fetch_ohlcv(symbol, start, end, timeframe)`
- Fallback: `ccxt` with Binance if fetcher not yet implemented
- Cache raw data to `results/cache/{SYMBOL}_{TIMEFRAME}_{START}_{END}.parquet`
  to avoid re-fetching between runs

---

## DO NOT
- Refit or optimize params on OOS data
- Add new indicators or logic to `{STRATEGY_CLASS}` during validation
- Modify files outside this `validation/` directory
- Delete any results file — append timestamps if re-running
- Hardcode `VERSION`, `STRATEGY_CLASS`, dates, or asset names anywhere in scripts