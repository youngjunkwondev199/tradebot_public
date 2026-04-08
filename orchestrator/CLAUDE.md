# Orchestrator Agent

## Responsibility
Scan the top-100 market cap coin universe, detect which strategy's edge condition is active for each coin, and dispatch signals to the appropriate strategy.

## Modules
- `market_scanner.py`: MarketScanner — manages coin universe and refreshes prices
- `strategy_router.py`: StrategyRouter — calls each strategy's edge_condition.py and routes
- `portfolio_state.py`: PortfolioState — tracks open positions across all strategies
- `execution/order_manager.py`: OrderManager — places and tracks orders
- `execution/risk_manager.py`: RiskManager — enforces position sizing and drawdown limits

## Routing Logic
1. Refresh top-100 universe (data/universe.py)
2. For each coin, call strategy.edge_condition(ohlcv) for each active strategy
3. If edge condition true → call strategy.signal_generator.get_signal(ohlcv)
4. Pass signals to OrderManager

## Status
Placeholder — to be built after ≥1 strategy passes validation.

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`