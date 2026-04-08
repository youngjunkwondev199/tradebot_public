# Trading System — Root Context

## Architecture
- 2 independent strategies, each with an edge_condition.py
- Orchestrator scans top-100 mcap, calls edge_condition.py per coin per strategy
- Strategies return signals via signal_generator.py interface
- strategies share common capital pool

## Active Strategy
- supertrend: SupertrendV23 — ATR=77, mult=2.5, SMA200 gate, half-TP at 2.9×ATR + flip exit (1h)
- reversion:  ReversionV8  — DI latch (thresh=15) + ST flip limit, TP/SL (4h)

## Default Combined Strategy
`combined_multi_asset.py` — regime-routed, SMA200 on 1h as single gate:
- price > SMA200 → SupertrendV23 (trend-following, 1h)
- price < SMA200 → ReversionV8   (mean reversion, 4h, 1h SMA200 applied post-run)

Run: `python combined_multi_asset.py`

## Shared Modules
- backtest/engine.py: standard backtest runner
- shared/indicators.py: ATR, supertrend, SMA implementations — import from here, do not reimplement

## Live Trading Engine
Run: `python orchestrator/main.py --mode paper --capital 10000`
Run once for testing: `python orchestrator/main.py --mode paper --capital 10000 --run-once 1h`

### Architecture
```
orchestrator/main.py          — entry point (--mode paper|live, --capital, --run-once)
orchestrator/config.py        — all parameters; env-var overridable; PAPER_MODE=true default
orchestrator/scheduler.py     — APScheduler cron: 1h cycle (:01), 4h cycle (00/04/08/12/16/20:01)
orchestrator/market_scanner.py — parallel REST polling via ccxt.binanceusdm (30 symbols × 2 tf)
orchestrator/strategy_router.py — regime gate (supertrend edge_condition on 1h) → signal dispatch
orchestrator/portfolio_state.py — SQLite-backed position/latch tracker
orchestrator/persistence/db.py  — schema: positions, pending_orders, closed_trades, equity_snapshots
orchestrator/execution/risk_manager.py — fixed-fractional sizing, exposure/drawdown gates
orchestrator/execution/order_manager.py — paper fills (next-bar-open + 0.05% slip) / live ccxt stubs
```

### Signal generators (stateless, wrap last-bar logic from strategy.py)
- `strategies/supertrend/signal_generator.py` — bull-flip entry, half-TP, bear-flip exit
- `strategies/reversion/signal_generator.py`  — latch + ST flip limit entry, TP/SL/breakeven/expire

### Config knobs (orchestrator/config.py, all env-var overridable)
| Key             | Default | Description                        |
|-----------------|---------|------------------------------------|
| PAPER_MODE      | true    | false = live (requires API keys)   |
| CAPITAL_USDT    | 10000   | starting equity                    |
| RISK_PER_TRADE  | 0.01    | fraction of equity risked per trade|
| MAX_EXPOSURE    | 0.30    | max deployed capital fraction      |
| MAX_DRAWDOWN    | 0.15    | halt new entries at 15% DD from peak|
| MAX_POSITIONS   | 6       | concurrent open position cap       |
| UNIVERSE_SIZE   | 30      | top-N from CoinGecko × Binance perps|

### Live promotion checklist
1. Set `BINANCE_API_KEY` + `BINANCE_SECRET` in `.env` (Futures trading permission only — no spot/withdrawal)
2. Set `PAPER_MODE=false`
3. Set leverage on Binance Futures (recommended: 2×)
4. Start with small capital ($200-300) and `RISK_PER_TRADE=0.005`
5. Verify STOP_MARKET order appears on Binance after first live entry
6. Scale up after first 3-5 live trades confirmed correct

### 24/7 Deployment (VPS)
Run on a cloud VPS (~$4-6/month) so the PC can be off. Recommended: Hetzner CX11 or DigitalOcean $4 droplet (1 vCPU, 1-2GB RAM is sufficient).

**systemd service** (`/etc/systemd/system/trading-bot.service`):
```ini
[Unit]
Description=Trading Bot
After=network.target

[Service]
User=<your-username>
WorkingDirectory=/home/<your-username>/trading_system
EnvironmentFile=/home/<your-username>/trading_system/.env
ExecStart=/home/<your-username>/backtest/venv/bin/python orchestrator/main.py --mode live --capital 300
Restart=on-failure
RestartSec=30

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable trading-bot && sudo systemctl start trading-bot
sudo journalctl -u trading-bot -f   # live log stream
```

Set `TELEGRAM_TOKEN` + `TELEGRAM_CHAT_ID` in `.env` for trade alerts on phone.

### Logs
- `logs/trading.log` — rotating daily
- `logs/errors.log` — ERROR+ only
- Watch: `tail -f logs/trading.log | grep -v DEBUG`

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`
- Extra packages installed: `apscheduler`, `python-dotenv`

## Conventions
- All results saved as JSON + summary .md
- strategy.py = production-ready only; research stays in research/versions/
- edge_condition.py must return bool given OHLCV + market context

## Research Versions File Types
- `research/versions/*_class.py` — importable class, validation-ready (no module-level execution)
- `research/versions/*.py` (non-class scripts) — exploratory, runs as `__main__`, never imported by validation