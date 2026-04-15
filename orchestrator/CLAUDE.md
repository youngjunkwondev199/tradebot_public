# Orchestrator — Live Trading Engine

## What This Module Does
Runs the live (paper or live) trading loop: scans the top-N crypto universe every hour,
routes each symbol through a regime gate, generates signals via strategy signal_generators,
manages risk and order fills, and persists state to local state.json on Oracle Cloud VM.

## Key Files
| File | Role |
|------|------|
| `main.py` | Entry point. Parses args, wires components, starts scheduler or runs one cycle. |
| `config.py` | All parameters as module-level constants; all env-var overridable. |
| `scheduler.py` | APScheduler: 1h cycle at :01, 4h cycle at 00/04/08/12/16/20:01 |
| `market_scanner.py` | Parallel REST polling via `ccxt.binanceusdm`. Fetches 300 bars × 2 timeframes for each symbol. |
| `strategy_router.py` | Applies SMA200 regime gate; dispatches to SupertrendFlip (bull) or ReversionV9 (bear). |
| `portfolio_state.py` | In-memory position/latch state; rehydrates from persisted state on startup. |
| `persistence/db.py` | Load/save state dict to local `state.json` (USE_LOCAL_STATE=true). NOT SQLite, not S3. |
| `execution/risk_manager.py` | Fixed-fractional sizing; blocks entries if MAX_EXPOSURE or MAX_DRAWDOWN breached. |
| `execution/order_manager.py` | Paper: fills at next-bar-open + 0.05% slippage. Live: ccxt STOP_MARKET orders. Atomic entries (emergency flatten if SL fails), exchange-first close with correct qty, stale-state tolerant. |

## State Schema (local state.json on Oracle VM)
```json
{
  "equity": {"0": float, "1": float},
  "positions": {"symbol__strategy__pm": {...}},
  "pending_orders": {"symbol__strategy__pm": {...}},
  "strategy_state": {"symbol__strategy__key__pm": "str"},
  "equity_snapshots": [...],
  "closed_trades": [...]
}
```
Keys are namespaced `{symbol}__{strategy}__{paper_mode_int}`. `pm=1` = paper, `pm=0` = live.

## Cycle Flow
```
1h cycle (every :01):
  scanner.refresh() → symbols + 1h OHLCV
  strategy_router.route_1h(symbol, ohlcv_1h)
    → SupertrendFlip signal_generator (if price > SMA200)
    → manage open ST positions (half-TP, flip exit)

4h cycle (every 00/04/08/12/16/20:01):
  scanner.refresh() → symbols + 4h OHLCV
  strategy_router.route_4h(symbol, ohlcv_4h, ohlcv_1h)
    → ReversionV9 signal_generator (if price < 1h SMA200)
    → manage open Rev positions (TP/SL/breakeven/expiry)
```

## Interfaces to Other Modules
- Imports from `strategies/supertrend/signal_generator.py` and `strategies/reversion/signal_generator.py`
- Imports from `data/universe.py` for symbol list
- Imports from `shared/indicators.py` for SMA200 regime gate computation

## Config Keys (all in config.py)
See root CLAUDE.md for full table. Production values on Oracle VM:
- `USE_LOCAL_STATE=true` — local `state.json`, no S3
- `PAPER_MODE=false` — live trading
- `CAPITAL_USDT=150`, `RISK_PER_TRADE=0.005`
- `FETCH_N_BARS=300` — enough for SMA200 warmup (not env-overridable)

## Live Execution Contract (order_manager.py)
- **Atomic entries**: market fill → SL placement → open state. If SL fails, position is immediately flattened via `_emergency_flatten`; nothing is written to state.
- **Close ordering**: read position snapshot → exchange market close → update state. Errors `-2019`/`-2022`/`ReduceOnly` are treated as "already flat" and state is cleaned up anyway.
- **Close qty**: `full_size_usdt × remaining_fraction × close_fraction / entry_price` (NOT `RiskManager.capital`).
- **STOP_MARKET params**: use `closePosition: True` only — do NOT add `reduceOnly: True` (conflict → -1106/-4130).
- **Startup sync** (`sync_open_orders`): drops phantom positions (bot state open but exchange flat), warns on orphans (exchange open but not in state), clears stale pending orders and re-arms latches.

## Implementation Status
**COMPLETE** — paper and live modes fully operational.

## What Is NOT in Scope Here
- Strategy logic or parameter tuning → see `strategies/`
- Backtesting → see `backtest/`
- Data fetching for research → see `data/`
- Do not add new strategy logic here; route through signal_generators only
