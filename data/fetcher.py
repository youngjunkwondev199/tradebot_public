"""OHLCV data fetcher with local cache support."""

from __future__ import annotations

from pathlib import Path
import pandas as pd

CACHE_DIR = Path(__file__).parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)

# Timeframe → milliseconds
_TF_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000,
           "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


def _make_exchange():
    import ccxt
    return ccxt.binanceusdm({"enableRateLimit": True})


def _ccxt_to_df(rows: list) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.set_index("timestamp").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return df


def fetch_ohlcv(
    symbol: str,
    interval: str | None = None,
    start: str | None = None,
    end: str | None = None,
    use_cache: bool = True,
    *,
    timeframe: str | None = None,   # alias used by walk_forward.py
) -> pd.DataFrame:
    """
    Fetch OHLCV data for a symbol over a date range.

    Args:
        symbol:    e.g. "ETHUSDT"
        interval:  e.g. "1h", "4h" (or pass timeframe= as kwarg)
        start:     ISO date string e.g. "2016-01-01"
        end:       ISO date string e.g. "2026-04-01"
        use_cache: load from / save to parquet cache

    Returns:
        DataFrame with DatetimeIndex (UTC) and columns [open, high, low, close, volume]
    """
    tf = interval or timeframe
    if tf is None:
        raise ValueError("interval or timeframe must be provided")
    if start is None or end is None:
        raise ValueError("start and end must be provided for fetch_ohlcv")

    cache_file = CACHE_DIR / f"{symbol}_{tf}_{start}_{end}.parquet"
    if use_cache and cache_file.exists():
        return pd.read_parquet(cache_file)

    exchange = _make_exchange()
    since    = exchange.parse8601(f"{start}T00:00:00Z")
    end_ts   = exchange.parse8601(f"{end}T00:00:00Z")
    step     = _TF_MS[tf]

    all_rows: list = []
    current = since
    while current < end_ts:
        batch = exchange.fetch_ohlcv(symbol, tf, since=current, limit=1000)
        if not batch:
            break
        all_rows.extend(batch)
        current = batch[-1][0] + step

    df = _ccxt_to_df(all_rows)
    df = df[df.index < pd.Timestamp(end, tz="UTC")]

    if use_cache:
        df.to_parquet(cache_file)

    return df


def fetch_ohlcv_recent(
    symbol: str,
    interval: str,
    n_bars: int = 300,
) -> pd.DataFrame:
    """
    Fetch the latest N completed candles for a symbol.

    Always hits the exchange (no cache). Returns a DataFrame with a UTC
    DatetimeIndex and columns [open, high, low, close, volume].
    """
    exchange = _make_exchange()
    # Fetch n_bars + 1 to ensure the most-recent bar is complete;
    # Binance includes the current open bar at index -1, so we drop it.
    raw = exchange.fetch_ohlcv(symbol, interval, limit=n_bars + 1)
    df  = _ccxt_to_df(raw)
    # Drop the last bar if it's the currently-open (incomplete) candle.
    # Binance marks bars by their open time; the last bar's open time equals
    # "now" rounded down to the interval boundary, so it may be in progress.
    df = df.iloc[:-1]   # always drop the last bar to be safe
    return df.tail(n_bars)
