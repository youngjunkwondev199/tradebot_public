"""Live trading configuration."""

import os
from pathlib import Path

# ── Mode ──────────────────────────────────────────────────────────────────────
PAPER_MODE = os.getenv("PAPER_MODE", "true").lower() != "false"

# ── Capital & risk ────────────────────────────────────────────────────────────
CAPITAL_USDT    = float(os.getenv("CAPITAL_USDT",    "10000"))
RISK_PER_TRADE  = float(os.getenv("RISK_PER_TRADE",  "0.2"))   # 20% of equity per trade
MAX_EXPOSURE    = float(os.getenv("MAX_EXPOSURE",    "0.75"))   # max 75% capital deployed
MAX_DRAWDOWN    = float(os.getenv("MAX_DRAWDOWN",    "0.2"))   # halt entries at 20% DD
MAX_POSITIONS   = int(os.getenv("MAX_POSITIONS",     "6"))

# ── Universe ──────────────────────────────────────────────────────────────────
UNIVERSE_SIZE   = int(os.getenv("UNIVERSE_SIZE",     "30"))

# ── Data ──────────────────────────────────────────────────────────────────────
FETCH_N_BARS    = 300   # bars to fetch per cycle; sufficient for SMA200 warmup

# ── Exchange (live only) ──────────────────────────────────────────────────────
LEVERAGE        = int(os.getenv("LEVERAGE", "2"))
BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "")
BINANCE_SECRET  = os.getenv("BINANCE_SECRET", "")

# ── Monitoring ────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN  = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ── State persistence ─────────────────────────────────────────────────────────
# USE_LOCAL_STATE=true  → local state.json (no AWS needed, for dev/paper)
# USE_LOCAL_STATE=false → S3 JSON (for Lambda / production)
S3_BUCKET       = os.getenv("S3_BUCKET", "trading-bot-state-398895653641")
USE_LOCAL_STATE = os.getenv("USE_LOCAL_STATE", "false")

# ── Paths ─────────────────────────────────────────────────────────────────────
ROOT_DIR  = Path(__file__).resolve().parents[1]
LOG_DIR   = ROOT_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
