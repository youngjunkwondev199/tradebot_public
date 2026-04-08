# Backtest Engine Agent

## Responsibility
Shared backtest runner used by all strategies. Strategies pass their signal logic; engine handles execution simulation and metric computation.

## API
- `engine.py`: `run_backtest(ohlcv, signals, params) -> BacktestResult`
- `metrics.py`: `sharpe_ratio`, `max_drawdown`, `calmar_ratio`, `win_rate`

## Conventions
- Input: OHLCV DataFrame with DatetimeIndex
- Output: BacktestResult dataclass with equity_curve, trades, metrics dict
- All strategies must use this engine — no custom backtest loops in strategy files

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`