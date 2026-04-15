"""
Reset bot's local state.json after manual intervention on Binance.

Clears: positions, pending_orders, strategy_state (latches)
Preserves: equity, equity_snapshots, closed_trades

Use this after manually closing positions on the exchange so the bot
resumes from a clean slate without phantom positions.

Run on Oracle VM:  python3 reset_state.py
"""
import json
from pathlib import Path

STATE_FILE = Path("state.json")

if not STATE_FILE.exists():
    print("state.json not found — nothing to reset")
    raise SystemExit(0)

raw = STATE_FILE.read_text()
state = json.loads(raw)

n_pos     = len(state.get("positions", {}))
n_pending = len(state.get("pending_orders", {}))
n_latch   = len(state.get("strategy_state", {}))

backup = STATE_FILE.with_suffix(".json.bak")
backup.write_text(raw)

state["positions"]      = {}
state["pending_orders"] = {}
state["strategy_state"] = {}
STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2))

print(f"Reset complete. Cleared: {n_pos} positions, {n_pending} pending, {n_latch} latches.")
print(f"Preserved: equity={state.get('equity')}, {len(state.get('closed_trades', []))} closed trades.")
print(f"Backup written to {backup}")
