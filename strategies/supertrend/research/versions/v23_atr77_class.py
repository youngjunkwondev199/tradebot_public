"""
SuperTrend v23 — ATR=77, mult=2.5, SMA200 gate, half-TP + flip exit.

Base: SupertrendFlip (SMA200 gate, enter on bull flip)
Changes vs base:
  ATR_PERIOD = 77 (was 66) — longer smoothing reduces whipsaws
  Inherits HALF_TP_ATR_MULT=2.0 — closes 50% at entry + 2×ATR,
  remaining 50% exits on bearish flip.

NO module-level execution — safe to import for validation.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from strategies.supertrend.strategy import SupertrendFlip


class SupertrendV23(SupertrendFlip):
    """v23 — ATR=77, mult=2.5, SMA200 gate, exit on bearish flip only. No TPs."""
    ATR_PERIOD = 77
