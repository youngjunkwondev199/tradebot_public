"""
5-minute RSI Mean-Reversion Live Test
======================================
Paper trades by default (PAPER_MODE=true).
Set PAPER_MODE=false + BINANCE_API_KEY + BINANCE_SECRET for real fills.

Strategy:
  - RSI(14) on 5m Binance Futures data
  - Long entry:  RSI crosses below 30 (oversold)
  - Short entry: RSI crosses above 70 (overbought)
  - TP: 1.5 × ATR(14) from entry
  - SL: 1.0 × ATR(14) from entry   →  R:R = 1.5
  - One position per symbol; skip if already in trade

Run:
    python rsi_5m_live_test.py                            # paper, default symbols
    python rsi_5m_live_test.py --symbols BTCUSDT ETHUSDT  # specific pairs
    python rsi_5m_live_test.py --capital 300 --risk 0.01  # $300, 1% risk/trade
    PAPER_MODE=false python rsi_5m_live_test.py           # LIVE (needs API keys)
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(Path(__file__).parent / "logs" / "rsi_1m.log"),
    ],
)
log = logging.getLogger("rsi1m")

# ── Load .env if present ──────────────────────────────────────────────────────

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

# ── Parameters ────────────────────────────────────────────────────────────────

PAPER_MODE   = os.getenv("PAPER_MODE", "true").lower() != "false"
API_KEY      = os.getenv("BINANCE_API_KEY", "")
API_SECRET   = os.getenv("BINANCE_SECRET", "")

RSI_PERIOD   = 14
ATR_PERIOD   = 14
OVERBOUGHT   = 60.0
OVERSOLD     = 40.0
TP_ATR_MULT  = 1.5
SL_ATR_MULT  = 1.0
FETCH_BARS   = 100   # enough for RSI(14) warmup
SLIPPAGE     = 0.0005  # 0.05%
TIMEFRAME    = "1m"

DEFAULT_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]


# ── Indicators ────────────────────────────────────────────────────────────────

def calc_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain  = delta.clip(lower=0)
    loss  = (-delta).clip(lower=0)
    avg_g = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_l = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs    = avg_g / avg_l.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def calc_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low  - close.shift()).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


# ── Exchange wrapper ──────────────────────────────────────────────────────────

def _init_exchange(api_key: str = "", secret: str = ""):
    import ccxt
    params: dict = {
        "enableRateLimit": True,
        "options": {"defaultType": "future"},
    }
    if api_key and secret:
        params["apiKey"] = api_key
        params["secret"] = secret
    return ccxt.binanceusdm(params)


def fetch_ohlcv(exchange, symbol: str, tf: str = "5m", limit: int = 100) -> pd.DataFrame:
    raw = exchange.fetch_ohlcv(symbol, tf, limit=limit)
    df  = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    df.set_index("ts", inplace=True)
    return df.astype(float)


# ── Paper trade state ─────────────────────────────────────────────────────────

class PaperBook:
    """Tracks open paper positions and P&L across symbols."""

    def __init__(self, capital: float):
        self.capital   = capital
        self.peak      = capital
        self.positions: dict[str, dict] = {}   # symbol → position dict
        self.closed:    list[dict]      = []

    def open(self, symbol: str, side: str, entry: float, sl: float, tp: float,
             size_usdt: float) -> None:
        qty = size_usdt / entry
        self.positions[symbol] = {
            "symbol": symbol, "side": side,
            "entry": entry, "sl": sl, "tp": tp,
            "size_usdt": size_usdt, "qty": qty,
            "opened_at": _now(),
        }
        log.info("ENTER %-8s %-5s entry=%.4f  sl=%.4f  tp=%.4f  size=%.2f USDT",
                 symbol, side.upper(), entry, sl, tp, size_usdt)

    def close(self, symbol: str, exit_price: float, reason: str) -> float:
        pos  = self.positions.pop(symbol, None)
        if pos is None:
            return 0.0
        pnl  = (exit_price - pos["entry"]) * pos["qty"]
        if pos["side"] == "short":
            pnl = -pnl
        self.capital += pnl
        self.peak     = max(self.peak, self.capital)
        self.closed.append({**pos, "exit": exit_price, "reason": reason, "pnl": pnl})
        log.info("EXIT  %-8s %-5s exit=%.4f  reason=%-6s  pnl=%+.2f  equity=%.2f",
                 symbol, pos["side"].upper(), exit_price, reason, pnl, self.capital)
        return pnl

    def check_exits(self, symbol: str, bar: dict) -> None:
        pos = self.positions.get(symbol)
        if pos is None:
            return
        if pos["side"] == "long":
            if bar["low"]  <= pos["sl"]:
                self.close(symbol, pos["sl"], "sl")
            elif bar["high"] >= pos["tp"]:
                self.close(symbol, pos["tp"], "tp")
        else:
            if bar["high"] >= pos["sl"]:
                self.close(symbol, pos["sl"], "sl")
            elif bar["low"] <= pos["tp"]:
                self.close(symbol, pos["tp"], "tp")

    def summary(self) -> str:
        wins  = sum(1 for t in self.closed if t["pnl"] > 0)
        total = len(self.closed)
        pnl   = sum(t["pnl"] for t in self.closed)
        dd    = (self.peak - self.capital) / self.peak if self.peak > 0 else 0.0
        return (
            f"Equity={self.capital:.2f}  Trades={total}  "
            f"Wins={wins}/{total}  TotalPnL={pnl:+.2f}  DD={dd:.1%}"
        )


# ── Signal logic ──────────────────────────────────────────────────────────────

def get_signal(df: pd.DataFrame, has_position: bool) -> dict | None:
    """Return entry dict or None. Never signals if already in a position."""
    if len(df) < RSI_PERIOD + 5:
        return None

    rsi = calc_rsi(df["close"], RSI_PERIOD)
    atr = calc_atr(df["high"], df["low"], df["close"], ATR_PERIOD)

    rsi_prev = float(rsi.iloc[-2])
    rsi_now  = float(rsi.iloc[-1])
    atr_now  = float(atr.iloc[-1])
    close    = float(df["close"].iloc[-1])

    if has_position:
        return None

    # Long: RSI crosses below oversold threshold (downward cross)
    if rsi_prev >= OVERSOLD and rsi_now < OVERSOLD:
        entry = close * (1 + SLIPPAGE)
        return {
            "side":  "long",
            "entry": entry,
            "sl":    entry - SL_ATR_MULT * atr_now,
            "tp":    entry + TP_ATR_MULT * atr_now,
            "atr":   atr_now,
        }

    # Short: RSI crosses above overbought threshold (upward cross)
    if rsi_prev <= OVERBOUGHT and rsi_now > OVERBOUGHT:
        entry = close * (1 - SLIPPAGE)
        return {
            "side":  "short",
            "entry": entry,
            "sl":    entry + SL_ATR_MULT * atr_now,
            "tp":    entry - TP_ATR_MULT * atr_now,
            "atr":   atr_now,
        }

    return None


# ── Live exchange execution (stubs for now — expand when going live) ──────────

def live_market_order(exchange, symbol: str, side: str, size_usdt: float,
                       price: float) -> float | None:
    """Place a market order on Binance Futures. Returns fill price."""
    try:
        qty   = size_usdt / price
        order = exchange.create_market_order(
            symbol, "buy" if side == "long" else "sell", qty
        )
        fill  = float(order.get("average") or order.get("price") or price)
        log.info("LIVE FILL %s %s qty=%.4f fill=%.4f", symbol, side.upper(), qty, fill)
        return fill
    except Exception as exc:
        log.error("Market order failed %s: %s", symbol, exc)
        return None


def live_close_position(exchange, symbol: str, side: str, qty: float) -> None:
    """Close a position with a reduceOnly market order."""
    try:
        exchange.create_market_order(
            symbol,
            "sell" if side == "long" else "buy",
            qty,
            params={"reduceOnly": True},
        )
    except Exception as exc:
        log.error("Close order failed %s: %s", symbol, exc)


# ── Main loop ─────────────────────────────────────────────────────────────────

def seconds_to_next_bar(tf_seconds: int = 300) -> float:
    now = time.time()
    return tf_seconds - (now % tf_seconds) + 2  # +2s buffer past bar close


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def run(symbols: list[str], capital: float, risk: float) -> None:
    exchange = _init_exchange(API_KEY, API_SECRET)
    book     = PaperBook(capital)
    mode_str = "PAPER" if PAPER_MODE else "LIVE"
    log.info("=== RSI-5m %s test | capital=%.0f | risk=%.1f%% | symbols=%s ===",
             mode_str, capital, risk * 100, symbols)

    tf_seconds = 60   # 1 minute

    while True:
        cycle_start = _now()
        log.info("── Cycle %s ──────────────────────────────────", cycle_start)

        for symbol in symbols:
            try:
                df = fetch_ohlcv(exchange, symbol, TIMEFRAME, FETCH_BARS)
            except Exception as exc:
                log.warning("Fetch failed %s: %s", symbol, exc)
                continue

            # Exit check on completed bar
            last_bar = {
                "high": float(df["high"].iloc[-1]),
                "low":  float(df["low"].iloc[-1]),
            }

            if PAPER_MODE:
                book.check_exits(symbol, last_bar)
            # TODO: live exit check handled by SL/TP orders on exchange

            # Entry check
            has_pos = symbol in book.positions
            sig     = get_signal(df, has_pos)

            if sig:
                size_usdt = capital * risk

                if PAPER_MODE:
                    book.open(
                        symbol   = symbol,
                        side     = sig["side"],
                        entry    = sig["entry"],
                        sl       = sig["sl"],
                        tp       = sig["tp"],
                        size_usdt = size_usdt,
                    )
                else:
                    fill = live_market_order(exchange, symbol, sig["side"],
                                             size_usdt, sig["entry"])
                    if fill:
                        # Place SL/TP orders on exchange
                        qty = size_usdt / fill
                        close_side = "sell" if sig["side"] == "long" else "buy"
                        try:
                            exchange.create_order(
                                symbol, "STOP_MARKET", close_side, 0,
                                params={"stopPrice": sig["sl"],
                                        "reduceOnly": True, "closePosition": True},
                            )
                            exchange.create_order(
                                symbol, "TAKE_PROFIT_MARKET", close_side, 0,
                                params={"stopPrice": sig["tp"],
                                        "reduceOnly": True, "closePosition": True},
                            )
                        except Exception as exc:
                            log.error("SL/TP order failed %s: %s", symbol, exc)

        # Print running summary
        log.info("Summary: %s | Open=%d", book.summary(), len(book.positions))

        # Sleep until next 5m bar close
        wait = seconds_to_next_bar(tf_seconds)
        log.info("Next bar in %.0fs …", wait)
        time.sleep(wait)


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="5m RSI MR live test")
    parser.add_argument("--symbols",  nargs="+", default=DEFAULT_SYMBOLS,
                        help="Binance Futures symbols to trade")
    parser.add_argument("--capital",  type=float, default=300.0,
                        help="Starting capital in USDT")
    parser.add_argument("--risk",     type=float, default=0.01,
                        help="Fraction of capital risked per trade (default 0.01 = 1%%)")
    args = parser.parse_args()

    if not PAPER_MODE and (not API_KEY or not API_SECRET):
        log.error("Live mode requires BINANCE_API_KEY and BINANCE_SECRET in .env")
        sys.exit(1)

    if not PAPER_MODE:
        log.warning("!!! LIVE MODE — real money will be used !!!")

    # Ensure log dir exists
    (Path(__file__).parent / "logs").mkdir(exist_ok=True)

    try:
        run(args.symbols, args.capital, args.risk)
    except KeyboardInterrupt:
        log.info("Stopped by user.")


if __name__ == "__main__":
    main()
