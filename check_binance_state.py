"""
Read-only Binance Futures diagnostic: positions + open orders.
Keys are loaded from .env and never printed.
Run on Oracle VM:  python3 check_binance_state.py
"""
import os
from dotenv import load_dotenv
import ccxt

load_dotenv()

ex = ccxt.binanceusdm({
    "apiKey": os.environ["BINANCE_API_KEY"],
    "secret": os.environ["BINANCE_SECRET"],
    "options": {
        "defaultType": "future",
        "warnOnFetchOpenOrdersWithoutSymbol": False,
    },
    "enableRateLimit": True,
})

print("=" * 70)
print("ACCOUNT BALANCE")
print("=" * 70)
bal = ex.fetch_balance()
usdt = bal["info"].get("totalWalletBalance", "?")
avail = bal["info"].get("availableBalance", "?")
unrealized = bal["info"].get("totalUnrealizedProfit", "?")
print(f"Wallet: {usdt} USDT | Available: {avail} USDT | Unrealized PnL: {unrealized}")

print()
print("=" * 70)
print("OPEN POSITIONS")
print("=" * 70)
positions = ex.fetch_positions()
open_positions = [p for p in positions if float(p["contracts"] or 0) != 0]
if not open_positions:
    print("  (none)")
else:
    print(f"{'Symbol':<14} {'Side':<6} {'Size':>12} {'Entry':>12} {'Mark':>12} {'PnL':>10}")
    print("-" * 70)
    for p in open_positions:
        sym = p["symbol"]
        side = p["side"] or "?"
        size = float(p["contracts"] or 0)
        entry = float(p["entryPrice"] or 0)
        mark = float(p["markPrice"] or 0)
        pnl = float(p["unrealizedPnl"] or 0)
        print(f"{sym:<14} {side:<6} {size:>12.4f} {entry:>12.4f} {mark:>12.4f} {pnl:>+10.4f}")

print()
print("=" * 70)
print("OPEN ORDERS (stops, TPs, limit entries)")
print("=" * 70)
orders = ex.fetch_open_orders()
if not orders:
    print("  (none)")
else:
    print(f"{'Symbol':<14} {'Type':<22} {'Side':<6} {'Qty':>10} {'Stop/Price':>12} {'ID':<22}")
    print("-" * 95)
    for o in orders:
        sym = o["symbol"]
        otype = o["type"] or o["info"].get("type", "?")
        side = o["side"]
        qty = float(o["amount"] or 0)
        stop = float(o["info"].get("stopPrice") or o["price"] or 0)
        oid = str(o["id"])
        print(f"{sym:<14} {otype:<22} {side:<6} {qty:>10.4f} {stop:>12.4f} {oid:<22}")

print()
print("=" * 70)
print("LOCAL STATE (state.json) — bot's view")
print("=" * 70)
import json
from pathlib import Path
state_path = Path("state.json")
if not state_path.exists():
    print("  state.json not found")
else:
    state = json.loads(state_path.read_text())
    pos_state = state.get("positions", {})
    live_positions = {k: v for k, v in pos_state.items() if k.endswith("__0")}
    if not live_positions:
        print("  (bot thinks no live positions open)")
    else:
        print(f"{'Key':<38} {'Side':<6} {'Entry':>10} {'Size USDT':>10} {'SL':>10}")
        print("-" * 80)
        for key, p in live_positions.items():
            side = p.get("side", "?")
            entry = p.get("entry_price", 0)
            size = p.get("full_size_usdt", 0)
            sl = p.get("sl_price", 0)
            print(f"{key:<38} {side:<6} {entry:>10.4f} {size:>10.2f} {sl:>10.4f}")

    eq = state.get("equity", {}).get("0")
    if eq is not None:
        print(f"\nBot equity (live): {eq:.2f} USDT")
