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
        self.current_quote_volumes: dict[str, float] = {}  # populated by refresh_universe_from_volume
        self._exchange = exchange

    def refresh_universe(self) -> list[str]:
        """Reload the universe from CoinGecko (or cache)."""
        from data.universe import refresh_universe
        self.universe = refresh_universe(n=self.universe_size)
        logger.info("Universe refreshed: %d symbols", len(self.universe))
        return self.universe

    def refresh_universe_from_volume(self) -> list[str]:
        """Reload universe from Binance 24h volume ranking and store quoteVolumes."""
        exchange = self._exchange
        if exchange is None:
            import ccxt
            exchange = ccxt.binanceusdm({"enableRateLimit": True})
        from data.universe import get_top_volume_n_with_volumes
        self.universe, self.current_quote_volumes = get_top_volume_n_with_volumes(
            exchange, n=self.universe_size
        )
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

    def scan(self, interval: str, n_bars: int = FETCH_N_BARS,
             symbols: list[str] | None = None) -> dict[str, pd.DataFrame]:
        """
        Fetch OHLCV for symbols in parallel.

        Args:
            symbols: If provided, scan exactly these symbols instead of self.universe.
                     Used by the scheduler to include held coins that may have dropped
                     out of the entry universe.
        """
        targets = symbols if symbols is not None else self.universe
        if not targets:
            self.load_universe()
            targets = self.universe

        results: dict[str, pd.DataFrame] = {}
        failed: list[str] = []

        with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
            futures = {
                pool.submit(self.get_ohlcv, sym, interval, n_bars): sym
                for sym in targets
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
        logger.info("Scanned %d/%d symbols (%s)", len(results), len(targets), interval)
        return results
