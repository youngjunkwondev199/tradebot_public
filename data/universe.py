"""Top-N market cap coin universe management (CoinGecko + Binance Futures)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

CACHE_DIR  = Path(__file__).parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)
CACHE_FILE = CACHE_DIR / "universe.json"

# Stablecoins / non-tradeable to exclude
_STABLE_IDS = {
    "tether", "usd-coin", "binance-usd", "dai", "true-usd", "frax",
    "usdd", "pax-dollar", "gemini-dollar", "neutrino", "terrausd",
    "first-digital-usd", "ethena-usde", "usual-usd", "paypal-usd",
}


def _coingecko_top(n: int = 100) -> list[str]:
    """Return top-N CoinGecko coin symbols (uppercase), excluding stablecoins."""
    url = (
        "https://api.coingecko.com/api/v3/coins/markets"
        "?vs_currency=usd&order=market_cap_desc"
        f"&per_page={min(n * 2, 250)}&page=1&sparkline=false"
    )
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    coins = resp.json()
    symbols: list[str] = []
    for coin in coins:
        if coin.get("id") in _STABLE_IDS:
            continue
        sym = coin.get("symbol", "").upper()
        if sym:
            symbols.append(sym)
        if len(symbols) >= n:
            break
    return symbols


def _binance_futures_symbols() -> set[str]:
    """Return all USDT-margined perpetual symbols available on Binance Futures."""
    import ccxt
    exchange = ccxt.binanceusdm({"enableRateLimit": True})
    markets  = exchange.load_markets()
    return {
        sym for sym, info in markets.items()
        if info.get("quote") == "USDT"
        and info.get("type") == "swap"
        and info.get("active", False)
    }


def get_top_n(n: int = 30, quote: str = "USDT") -> list[str]:
    """
    Return up to N trading pair symbols that are:
      - in CoinGecko's top-N by market cap
      - available on Binance USDT-margined futures
    """
    cg_symbols   = _coingecko_top(n * 2)          # fetch extra to cover gaps
    futures_syms = _binance_futures_symbols()

    result: list[str] = []
    for sym in cg_symbols:
        pair = f"{sym}/{quote}:{quote}"            # ccxt format e.g. BTC/USDT:USDT
        pair_plain = f"{sym}USDT"
        if pair in futures_syms or pair_plain in futures_syms:
            # normalise to plain USDT format used by fetcher
            result.append(f"{sym}{quote}")
        if len(result) >= n:
            break

    return result


_STABLE_BASES = {
    "USDT", "USDC", "BUSD", "TUSD", "FDUSD", "DAI",
    "USDP", "USDD", "USDE", "PYUSD", "GUSD", "SUSD",
}


def get_top_volume_n(exchange, n: int = 50) -> list[str]:
    """Return top-N Binance Futures symbols by 24h quote volume."""
    symbols, _ = get_top_volume_n_with_volumes(exchange, n)
    return symbols


def get_top_volume_n_with_volumes(
    exchange, n: int = 50
) -> tuple[list[str], dict[str, float]]:
    """
    Return top-N Binance Futures symbols by 24h quote volume, plus their volumes.

    Returns:
        (symbols, quote_volumes) where quote_volumes is {symbol: 24h_quoteVolume_USDT}.
    """
    tickers = exchange.fetch_tickers()
    candidates: list[tuple[str, float]] = []
    for ccxt_sym, ticker in tickers.items():
        if not ccxt_sym.endswith(":USDT"):
            continue
        base = ccxt_sym.split("/")[0]
        if base in _STABLE_BASES:
            continue
        vol = float(ticker.get("quoteVolume") or 0.0)
        if vol > 0:
            candidates.append((base + "USDT", vol))
    candidates.sort(key=lambda x: x[1], reverse=True)
    top = candidates[:n]
    return [s for s, _ in top], {s: v for s, v in top}


# back-compat alias
def get_top100(quote: str = "USDT", exchange: str = "binance") -> list[str]:
    return get_top_n(100, quote)


def refresh_universe(
    n: int = 30,
    cache_path: str | Path | None = None,
) -> list[str]:
    """Fetch the top-N universe and persist it to cache. Returns the symbol list."""
    symbols = get_top_n(n)
    out = {
        "symbols":   symbols,
        "refreshed": datetime.now(timezone.utc).isoformat(),
        "n":         n,
    }
    path = Path(cache_path) if cache_path else CACHE_FILE
    path.write_text(json.dumps(out, indent=2))
    return symbols


def load_universe(max_age_days: int = 7) -> list[str] | None:
    """
    Load cached universe if it exists and is not older than max_age_days.
    Returns None if cache is missing or stale.
    """
    if not CACHE_FILE.exists():
        return None
    data = json.loads(CACHE_FILE.read_text())
    refreshed = datetime.fromisoformat(data["refreshed"])
    age_days  = (datetime.now(timezone.utc) - refreshed).days
    if age_days > max_age_days:
        return None
    return data["symbols"]


def get_universe(n: int = 30) -> list[str]:
    """Return cached universe if fresh, otherwise refresh from CoinGecko."""
    cached = load_universe()
    if cached is not None:
        return cached[:n]
    return refresh_universe(n)
