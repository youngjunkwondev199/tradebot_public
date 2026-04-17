"""Market scanner: fetches OHLCV for the coin universe via REST polling."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

from data.universe import get_universe
from data.fetcher import fetch_ohlcv_recent
from orchestrator.config import FETCH_N_BARS, UNIVERSE_SIZE

logger = logging.getLogger(__name__)

_MAX_WORKERS = 5   # safe for Binance rate limits (30 coins × 2 weight = 60/1200 per cycle)


class MarketScanner:
    """Maintains the tradeable coin universe and provides OHLCV snapshots."""

    def __init__(self, universe_size: int = UNIVERSE_SIZE, exchange=None):
        self.universe_size = universe_size
        self.universe: list[str] = []
        self._exchange = exchange

    def refresh_universe(self) -> list[str]:
        """Reload the universe from CoinGecko (or cache)."""
        from data.universe import refresh_universe
        self.universe = refresh_universe(n=self.universe_size)
        logger.info("Universe refreshed: %d symbols", len(self.universe))
        return self.universe

    def refresh_universe_from_volume(self) -> list[str]:
        """Reload universe from Binance 24h volume ranking (live mode)."""
        if self._exchange is None:
            logger.warning("No exchange object — falling back to CoinGecko universe")
            return self.refresh_universe()
        from data.universe import get_top_volume_n
        self.universe = get_top_volume_n(self._exchange, n=self.universe_size)
        logger.info("Volume universe refreshed: %d symbols", len(self.universe))
        return self.universe

    def load_universe(self) -> list[str]:
        """Load cached universe (refresh if stale)."""
        self.universe = get_universe(n=self.universe_size)
        logger.info("Universe loaded: %d symbols", len(self.universe))
        return self.universe

    def get_ohlcv(self, symbol: str, interval: str, n_bars: int = FETCH_N_BARS) -> pd.DataFrame | None:
        """Fetch recent OHLCV for a single symbol. Returns None on error."""
        try:
            return fetch_ohlcv_recent(symbol, interval, n_bars)
        except Exception as exc:
            logger.warning("Failed to fetch %s %s: %s", symbol, interval, exc)
            return None

    def scan(self, interval: str, n_bars: int = FETCH_N_BARS) -> dict[str, pd.DataFrame]:
        """
        Fetch OHLCV for all universe symbols in parallel.

        Returns:
            {symbol: ohlcv_df} — only includes symbols that fetched successfully.
        """
        if not self.universe:
            self.load_universe()

        results: dict[str, pd.DataFrame] = {}
        failed: list[str] = []

        with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
            futures = {
                pool.submit(self.get_ohlcv, sym, interval, n_bars): sym
                for sym in self.universe
            }
            for future in as_completed(futures):
                sym = futures[future]
                df  = future.result()
                if df is not None and len(df) >= 10:
                    results[sym] = df
                else:
                    failed.append(sym)

        if failed:
            logger.warning("Scan incomplete — failed symbols: %s", failed)
        logger.info("Scanned %d/%d symbols (%s)", len(results), len(self.universe), interval)
        return results
