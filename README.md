# Crypto Futures Dual-Strategy Trading System

A regime-routed algorithmic trading system running live on Binance USDM Futures, validated out-of-sample across 4 assets over 2+ years (2024-01 → 2026-04). Pairs a trend-follower with a mean-reverter, switching between them based on market regime.

**Status**: Live on Binance Futures (Oracle Cloud VM, 24/7)

![Python](https://img.shields.io/badge/python-3.11-blue)
![Status](https://img.shields.io/badge/status-live--production-green)
![Broker](https://img.shields.io/badge/broker-Binance%20Futures-yellow)

---

## Architecture

**Universe selection**: Each cycle, the scanner ranks Binance USDM Futures symbols by 24h quote volume and selects the top 20. Per-symbol 24h RVOL is computed against a 25–200 hour baseline — the most recent 24 hours are excluded to prevent a current volume surge from contaminating its own baseline.

```
┌─────────────────────────────────────────────────────────────┐
│                    Market Scanner                           │
│  Top-20 by 24h quote volume · RVOL per symbol · 1h + 4h   │
└──────────────────────────┬──────────────────────────────────┘
                           │
                  1h SMA(200) Regime Gate
                           │
           ┌───────────────┴───────────────┐
           │ price > SMA200                │ price < SMA200
           ▼                               ▼
  ┌─────────────────┐             ┌──────────────────┐
  │  SupertrendFlip │             │   ReversionV9    │
  │  (1h, trend)    │             │  (4h, reversion) │
  └────────┬────────┘             └────────┬─────────┘
           │                               │
           └───────────────┬───────────────┘
                           │
               ┌───────────▼───────────┐
               │     Risk Manager      │
               │  Fixed-fractional     │
               │  Exposure / DD gates  │
               └───────────┬───────────┘
                           │
               ┌───────────▼───────────┐
               │     Order Manager     │
               │  Paper: next-bar-open │
               │  Live: ccxt BINANCE   │
               └───────────────────────┘
```

---

## Strategies

| Strategy | Timeframe | Active Regime | Logic |
|---|---|---|---|
| **SupertrendFlip** | 1h | Bull (price > SMA200) | Enter on Supertrend bullish flip; exit 50% at 2.9×ATR TP, remaining 50% at bearish flip |
| **ReversionV9** | 4h | Bear (price < SMA200) | DI-latch identifies exhausted directional move; enter on Supertrend reversal via limit order; VWAP-guided TP |

**Regime gate**: 1h SMA(200) is the single source of truth. Only one strategy is eligible for new entries per symbol per cycle. Open positions continue to be managed by their own exit rules regardless of regime changes.

---

## Regime Routing

```python
class StrategyRouter:
    """Routes each symbol to the appropriate strategy based on regime."""

    def route(self, symbol: str, ohlcv_1h: pd.DataFrame,
              ohlcv_4h: pd.DataFrame | None = None) -> list[dict]:

        in_bull_regime = st_edge(ohlcv_1h)  # price > SMA200

        # Manage open positions regardless of current regime
        if self.ps.get_state(symbol, "supertrend"):
            signals.append(st_sig.get_signal(ohlcv_1h, st_position))

        if self.ps.get_state(symbol, "reversion") or rev_pending:
            signals.append(rev_sig.get_signal(ohlcv_1h, rev_position, ohlcv_4h))

        # New entries: gated by regime
        if in_bull_regime:
            if st_position is None:
                signals.append(st_sig.get_signal(ohlcv_1h, None))  # may enter
        else:
            if rev_position is None and rev_pending is None:
                signals.append(rev_sig.get_signal(ohlcv_1h, None, ohlcv_4h))  # may enter
```

---

## Validation Methodology

Strict IS/OOS separation — **parameters were never touched after OOS was opened**.

| Phase | Period | Purpose |
|---|---|---|
| In-Sample (IS) | 2017-01-01 → 2023-12-31 | Parameter selection only |
| Out-of-Sample (OOS) | 2024-01-01 → 2026-04-01 | True holdout, run once |

**Promotion gate** (per strategy):
- Walk-forward OOS Sharpe > 0.8
- Max drawdown < 25%
- ≥ 10 trades
- Multi-asset: Profit Factor > 1.0 on ≥ 3 of 4 assets

**Version history discipline**: Each candidate lives in `research/versions/vN_class.py`. Only validated versions are promoted to `strategy.py`. Research files are append-only.

---

## OOS Results (2024-01-01 → 2026-04-01)

### ReversionV9 — Standalone (bear regime only)

| Asset | Trades | Return | Sharpe | Max DD | Profit Factor |
|---|---|---|---|---|---|
| ETHUSDT | 44 | +244.6% | **6.02** | 7.0% | 7.38 |
| BTCUSDT | 53 | +296.5% | **10.07** | 3.7% | 33.17 |
| SOLUSDT | 48 | +419.1% | **7.04** | 7.0% | 24.95 |
| UNIUSDT | 53 | +377.4% | **4.14** | 12.5% | 5.51 |

All 4 assets passed validation threshold. ✓

### Note on Sharpe values

The standalone Sharpe ratios above are unusually high and warrant explanation.

1. **Calculation basis**: Sharpe is computed on daily equity curve returns, annualized by √365 — not per-trade.
2. **Regime-gated idle periods**: ReversionV9 only enters when price < 1h SMA(200). On days with no open position, equity is flat (return = 0). This suppresses the daily return standard deviation while preserving the mean, mechanically inflating Sharpe relative to a always-invested strategy.
3. **No fee deduction**: The backtest engine does not subtract exchange fees (Binance taker ≈ 0.04%). Fees would reduce returns but not dramatically alter the Sharpe structure.

The **combined system Sharpe (1.0–2.0)** below is the more conservative and representative figure — it reflects idle capital periods where neither strategy qualifies for entry.

### Combined System (regime-routed, 4 assets)

| Asset | Combined Sharpe | vs Buy & Hold |
|---|---|---|
| ETHUSDT | 1.006 | outperforms |
| BTCUSDT | 1.258 | outperforms |
| SOLUSDT | 1.975 | outperforms |
| UNIUSDT | 0.788 | mixed |

*UNIUSDT underperforms on the combined metric due to lower baseline liquidity and fewer qualifying regime hours; kept in the validation set as a stress-test asset.*

### Equity Curves

![OOS Equity Curves](images/oos_equity_curves.png)

---

## Supertrend Indicator (NumPy implementation)

```python
def supertrend(high, low, close, atr_period=50, multiplier=2.5):
    """Returns (supertrend_line, direction): direction 1=bull, -1=bear."""
    # ATR via Wilder smoothing
    atr_arr[0] = tr[0]
    for i in range(1, n):
        atr_arr[i] = (atr_arr[i-1] * (atr_period - 1) + tr[i]) / atr_period

    # Band clamping: upper/lower bands only tighten, never widen
    for i in range(1, n):
        fu[i] = bu if (bu < fu[i-1] or c[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = bl if (bl > fl[i-1] or c[i-1] < fl[i-1]) else fl[i-1]

        # Flip detection
        if direction[i-1] == 1:
            direction[i] = -1 if c[i] < fl[i] else 1
        else:
            direction[i] =  1 if c[i] > fu[i] else -1
```

No TA-Lib dependency — all indicators (ATR, SMA, Supertrend, ADX, VWAP) are implemented from scratch in `shared/indicators.py`.

---

## Project Structure

```
trading_system/
├── orchestrator/           # Live trading engine
│   ├── main.py             # Entry point (paper / live modes)
│   ├── scheduler.py        # APScheduler: 1h + 4h cycles
│   ├── market_scanner.py   # Parallel REST polling (ccxt)
│   ├── strategy_router.py  # Regime gate + signal dispatch
│   ├── portfolio_state.py  # Position / latch state
│   ├── execution/
│   │   ├── risk_manager.py # Fixed-fractional sizing, exposure/DD gates
│   │   └── order_manager.py# Paper fills + live ccxt orders
│   └── persistence/
│       └── db.py           # State load/save (local JSON)
├── strategies/
│   ├── supertrend/         # SupertrendFlip (1h, trend-following)
│   │   ├── strategy.py     # Production class
│   │   ├── signal_generator.py
│   │   ├── research/versions/  # Version history (append-only)
│   │   └── validation/     # walk_forward.py + multi_asset.py
│   └── reversion/          # ReversionV9 (4h, mean reversion)
│       ├── strategy.py     # Production class
│       ├── signal_generator.py
│       ├── research/versions/
│       └── validation/     # results/ (JSON + markdown, timestamped)
├── backtest/
│   ├── engine.py           # run_backtest() → BacktestResult
│   └── metrics.py          # Sharpe, max drawdown, Calmar, win rate
├── shared/
│   └── indicators.py       # ATR, Supertrend, SMA, ADX, VWAP
├── data/
│   ├── fetcher.py          # fetch_ohlcv(symbol, interval, start, end)
│   └── universe.py         # get_top100() by market cap
└── combined_multi_asset.py # Combined OOS backtest script
```

---

## Tech Stack

| Component | Library |
|---|---|
| Exchange connectivity | `ccxt` (Binance USDM Futures) |
| Scheduling | `APScheduler` |
| Data / indicators | `pandas`, `numpy` (no TA-Lib) |
| Config | `python-dotenv` |
| Deployment | Oracle Cloud VM (Always Free tier) |

---

## Running Locally

```bash
# Install dependencies
pip install -r requirements.txt

# Paper trading (full scheduler, 1h + 4h cycles)
python orchestrator/main.py --mode paper --capital 10000

# Single cycle test (quick smoke test)
python orchestrator/main.py --mode paper --capital 10000 --run-once 1h

# Combined OOS backtest (generates images/oos_equity_curves.png)
python combined_multi_asset.py --start 2024-01-01 --end 2026-04-01
```

---

## Reproducing OOS Results

1. **Data**: 1h and 4h OHLCV for BTCUSDT, ETHUSDT, SOLUSDT, UNIUSDT perpetuals (2017-01-01 → 2026-04-01) from Binance. `data/fetcher.py` handles download automatically on first run.
2. **Run**:
   ```bash
   python combined_multi_asset.py --start 2024-01-01 --end 2026-04-01
   ```
3. **Output**: summary table printed to stdout; equity curve chart saved to `images/oos_equity_curves.png`; per-strategy results saved to `strategies/{supertrend,reversion}/validation/results/`.
4. **Runtime**: ~5 minutes on a modern CPU. No GPU required.

---

## Risk Management

- **Fixed-fractional sizing**: position size = `risk_per_trade × equity / stop_distance`
- **Exposure gate**: blocks new entries if total deployed capital exceeds `MAX_EXPOSURE` (default 75%)
- **Drawdown gate**: halts all new entries if equity falls > `MAX_DRAWDOWN` (default 20%) from peak
- **Atomic live entries**: market fill → SL placement → state write. If SL placement fails, position is immediately flattened via emergency close before state is updated.
