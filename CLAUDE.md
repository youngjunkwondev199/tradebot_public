# Trading System — Root Context

## Purpose
Crypto futures trading system running two regime-routed strategies (SupertrendFlip + ReversionV9) on Binance USDM Futures. Supports backtesting, validation, paper trading, and live trading.

## Directory Map
```
orchestrator/         — live trading engine (entry: main.py)
  config.py           — all env-var overridable params
  scheduler.py        — APScheduler: 1h cycle (:01), 4h cycle (00/04/08/12/16/20:01)
  market_scanner.py   — parallel REST polling via ccxt.binanceusdm (30 symbols × 2 tf)
  strategy_router.py  — regime gate → signal dispatch
  portfolio_state.py  — position/latch tracker (local state.json)
  persistence/db.py   — state load/save: local state.json (USE_LOCAL_STATE=true)
  execution/risk_manager.py  — fixed-fractional sizing, exposure/drawdown gates
  execution/order_manager.py — paper fills (next-bar-open + 0.05% slip) / live ccxt
strategies/
  supertrend/         — SupertrendFlip (ATR=77, mult=2.5, SMA200, half-TP + flip exit, 1h)
  reversion/          — ReversionV9 (DI latch thresh=10, ST flip limit, TP/SL, 4h)
backtest/
  engine.py           — run_backtest(ohlcv, signals, params) → BacktestResult
  metrics.py          — sharpe_ratio, max_drawdown, calmar_ratio, win_rate
shared/
  indicators.py       — ATR, supertrend, SMA, ADX — import from here, do not reimplement
  utils.py            — misc helpers
data/
  fetcher.py          — fetch_ohlcv(symbol, interval, start, end) → DataFrame
  universe.py         — get_top100() → list of symbols by market cap
combined_multi_asset.py — offline combined backtest script (not live engine)
reset_state.py        — clear positions/pending/latches from state.json after manual exchange intervention
```

## Active Strategies
| Strategy      | Class           | Timeframe | Gate                | Status    |
|---------------|-----------------|-----------|---------------------|-----------|
| SupertrendFlip | SupertrendFlip  | 1h        | price > SMA200      | LIVE      |
| Reversion     | ReversionV9     | 4h        | price < 1h SMA200   | LIVE      |

**Regime routing**: 1h SMA200 is the single gate. price > SMA200 → SupertrendFlip; price < SMA200 → ReversionV9.

## Run Commands
```bash
# Paper trading (full scheduler)
python orchestrator/main.py --mode paper --capital 10000

# Single cycle test
python orchestrator/main.py --mode paper --capital 10000 --run-once 1h

# Combined backtest
python combined_multi_asset.py
```

## Deployment — Oracle Cloud VM
- Host: `ubuntu@158.179.165.62` (Always Free, ap-chuncheon-1)
- SSH: `ssh -i ~/ssh-key-2026-04-09.key ubuntu@158.179.165.62`
- Git remote: `https://github.com/youngjunkwondev199/bot.git`
- Process: `nohup ./venv/bin/python3 orchestrator/main.py --mode live --capital 150 >> logs/nohup.log 2>&1 &`
  - **Must use venv python** — system `python3` lacks pandas/ccxt/etc.
- Logs: `tail -f ~/trading_system/logs/nohup.log`
- Restart:
  ```bash
  pkill -f "orchestrator/main.py" || true
  cd ~/trading_system
  nohup ./venv/bin/python3 orchestrator/main.py --mode live --capital 150 >> logs/nohup.log 2>&1 &
  ```
- Deploy update:
  ```bash
  ssh -i ~/ssh-key-2026-04-09.key ubuntu@158.179.165.62 \
    'cd ~/trading_system && git pull --ff-only && pkill -f "orchestrator/main.py" || true; sleep 1 && \
     nohup ./venv/bin/python3 orchestrator/main.py --mode live --capital 150 >> logs/nohup.log 2>&1 &'
  ```
- After manual exchange intervention (closing positions on Binance):
  ```bash
  # 1. Stop bot
  pkill -f "orchestrator/main.py" || true
  # 2. Clear phantom state (preserves equity and closed_trades)
  python3 reset_state.py
  # 3. Sync equity to real Binance wallet balance if needed
  # Edit state.json: set equity["0"] to actual wallet balance
  # 4. Restart
  nohup ./venv/bin/python3 orchestrator/main.py --mode live --capital 150 >> logs/nohup.log 2>&1 &
  ```

## Config Knobs (orchestrator/config.py, all env-var overridable)
| Key             | Default | Description                          |
|-----------------|---------|--------------------------------------|
| PAPER_MODE      | true    | false = live (requires API keys)     |
| CAPITAL_USDT    | 10000   | starting equity                      |
| RISK_PER_TRADE  | 0.20    | fraction of equity risked per trade  |
| MAX_EXPOSURE    | 0.75    | max deployed capital fraction        |
| MAX_DRAWDOWN    | 0.20    | halt new entries at 20% DD from peak |
| MAX_POSITIONS   | 6       | concurrent open position cap         |
| UNIVERSE_SIZE   | 30      | top-N symbols scanned                |
| USE_LOCAL_STATE | true    | local state.json on Oracle VM        |

## Environment (Oracle VM)
- Python: `python3` (system), venv at `~/trading_system/venv`
- Activate: `source ~/trading_system/venv/bin/activate`
- Key packages: `apscheduler`, `python-dotenv`, `ccxt`
- `.env` file: `BINANCE_API_KEY`, `BINANCE_SECRET`, `USE_LOCAL_STATE=true`, `PAPER_MODE=false`, `CAPITAL_USDT=150`, `RISK_PER_TRADE=0.005`

## Shared Conventions
- All backtest results saved as JSON + summary `.md`
- `strategy.py` = production-only; research stays in `research/versions/`
- `edge_condition.py` must return bool given OHLCV + market context
- `*_class.py` in `research/versions/` = importable class (no module-level execution)
- IS: 2017-01-01 → 2023-12-31 | OOS: 2024-01-01 → 2026-04-01

## IS/OOS Discipline
- **All parameter selection on IS only** — OOS is a true holdout
- Never use OOS results to guide parameter choices; contamination voids the test
- Run `walk_forward.py` on OOS exactly once, after IS selection is final

## Live Promotion Checklist
1. Set `BINANCE_API_KEY` + `BINANCE_SECRET` in `.env` on Oracle VM (Futures permission + IP whitelist 158.179.165.62)
2. Set `PAPER_MODE=false`, `USE_LOCAL_STATE=true` in `.env`
3. Set leverage on Binance Futures (recommended: 2×)
4. Start with small capital and `RISK_PER_TRADE=0.005`
5. Verify orders appear on Binance after first live entry

## Logs
- `logs/trading.log` — rotating daily
- `logs/errors.log` — ERROR+ only
- Watch: `tail -f logs/trading.log | grep -v DEBUG`

## Agent Boundaries
- Agents in `strategies/supertrend/` or `strategies/reversion/` must not modify `shared/`, `backtest/`, or `orchestrator/`
- Validation agents in `*/validation/` must not modify `strategy.py` or research files
- Orchestrator agents must not touch strategy logic — only wiring/config
