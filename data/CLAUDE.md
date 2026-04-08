# Data Agent

## Responsibility
Fetch and manage OHLCV data and the top-100 market cap coin universe.

## Modules
- `fetcher.py`: fetch_ohlcv(symbol, interval, start, end) → DataFrame
- `universe.py`: get_top100() → list of symbols by market cap

## Data Sources
- OHLCV: exchange API (ccxt)
- Market cap universe: CoinGecko API

## Caching
- Raw data cached in data/cache/ as Parquet files
- Cache keyed by symbol + interval + date range

## Environment
- Python: `/home/yj/backtest/venv/bin/python`
- Activate: `source /home/yj/backtest/venv/bin/activate`