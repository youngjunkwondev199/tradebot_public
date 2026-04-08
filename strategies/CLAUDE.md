# 동시에 리팩토링
shared/
└── indicators.py

# Validation Gate Rule
- `walk_forward.py` and `multi_asset.py` accept `--strategy-module` + `--strategy-class`
- New candidates are always validated via the research path (`--strategy-module strategies.supertrend.research.versions.*_class`)
- Default `--strategy-module` points to `strategy.py` for regression testing only
- **strategy.py is the output of validation, not the input** — never promote before OOS criteria pass

# IS/OOS Discipline
- **Form strategy logic and select parameters on IS data only** (2017-01-01 → 2023-12-31)
- **Test on OOS as a true holdout** (2024-01-01 → 2026-04-01) — never use OOS results to guide parameter choices
- Parameter sweeps must run on IS data; pick the best IS candidate; then run walk_forward.py once on OOS
- Observing OOS metrics before finalising a parameter contaminates the holdout, even if IS would have led to the same choice

                              