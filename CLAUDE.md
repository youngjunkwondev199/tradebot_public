# Trading System — Root Context

## Purpose
Crypto futures trading system running two regime-routed strategies (SupertrendFlip + ReversionV9) on Binance USDM Futures. Supports backtesting, validation, paper trading, and live trading.

## Directory Map
```
orchestrator/         — live trading engine (entry: main.py / lambda_handler.py)
  config.py           — all env-var overridable params
  scheduler.py        — APScheduler: 1h cycle (:01), 4h cycle (00/04/08/12/16/20:01)
  market_scanner.py   — parallel REST polling via ccxt.binanceusdm (30 symbols × 2 tf)
  strategy_router.py  — regime gate → signal dispatch
  portfolio_state.py  — position/latch tracker (S3 JSON or local JSON)
  persistence/db.py   — state load/save: S3 JSON (USE_LOCAL_STATE=true for dev)
  execution/risk_manager.py  — fixed-fractional sizing, exposure/drawdown gates
  execution/order_manager.py — paper fills (next-bar-open + 0.05% slip) / live ccxt
lambda_handler.py     — AWS Lambda entry point (EventBridge cron trigger)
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
| USE_LOCAL_STATE | false   | true = local state.json, false = S3  |
| S3_BUCKET       | trading-bot-state-398895653641 | S3 state bucket   |

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`
- Key packages: `apscheduler`, `python-dotenv`, `ccxt`, `boto3`
- `.env` file: `BINANCE_API_KEY`, `BINANCE_SECRET`, `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`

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
1. Set `BINANCE_API_KEY` + `BINANCE_SECRET` in `.env` (Futures permission only)
2. Set `PAPER_MODE=false`, `USE_LOCAL_STATE=false`, `S3_BUCKET=<bucket>`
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
