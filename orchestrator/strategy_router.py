"""
Regime-routing orchestrator.

For each symbol:
  - 1h SMA200 gate: bull regime → SupertrendFlip; bear/ranging → ReversionV9
  - Existing open positions continue to be managed by their own exit rules
    even after a regime flip — only new entries are gated.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from strategies.supertrend.edge_condition import edge_condition as st_edge
from strategies.supertrend import signal_generator as st_sig
from strategies.reversion import signal_generator as rev_sig
from orchestrator.portfolio_state import PortfolioState

logger = logging.getLogger(__name__)


class StrategyRouter:
    """Routes each symbol to the appropriate strategy based on regime."""

    def __init__(self, portfolio_state: PortfolioState):
        self.ps = portfolio_state

    def route(
        self,
        symbol: str,
        ohlcv_1h: pd.DataFrame,
        ohlcv_4h: pd.DataFrame | None = None,
    ) -> list[dict]:
        """
        Evaluate all open positions and potential new entries for one symbol.

        Returns a list of signal dicts (may be empty if action=="none" for all).
        The caller (scheduler) processes the returned signals.
        """
        signals: list[dict] = []

        in_bull_regime = st_edge(ohlcv_1h)

        # ── Manage existing supertrend position (regardless of current regime) ──
        st_position = self.ps.get_state(symbol, "supertrend")
        if st_position:
            sig = st_sig.get_signal(ohlcv_1h, st_position, symbol=symbol)
            if sig["action"] != "none":
                signals.append(sig)

        # ── Manage existing reversion position / pending order ─────────────────
        rev_position = self.ps.get_state(symbol, "reversion")
        rev_pending  = self.ps.get_pending_order(symbol, "reversion")
        if rev_position or rev_pending:
            sig = rev_sig.get_signal(
                ohlcv_1h=ohlcv_1h,
                position=rev_position,
                ohlcv_4h=ohlcv_4h,
                symbol=symbol,
                pending_order=rev_pending,
            )
            if sig["action"] != "none":
                signals.append(sig)

        # ── New entry: only if no position/pending already open for that strategy ──
        if in_bull_regime:
            # Bull regime → supertrend may enter
            if st_position is None:
                sig = st_sig.get_signal(ohlcv_1h, None, symbol=symbol)
                if sig["action"] != "none":
                    signals.append(sig)
        else:
            # Bear/ranging → reversion may enter
            if rev_position is None and rev_pending is None and ohlcv_4h is not None:
                latch = self.ps.get_latch(symbol, "reversion")
                dummy_pos = {"strong_latch": latch}
                sig = rev_sig.get_signal(
                    ohlcv_1h=ohlcv_1h,
                    position=dummy_pos,
                    ohlcv_4h=ohlcv_4h,
                    symbol=symbol,
                    pending_order=None,
                )
                # Update persisted latch from signal response
                if "strong_latch_update" in sig:
                    self.ps.set_latch(symbol, "reversion", sig["strong_latch_update"])
                if sig.get("strong_latch_reset"):
                    self.ps.set_latch(symbol, "reversion", False)
                if sig["action"] != "none":
                    signals.append(sig)

        return [s for s in signals if s.get("action", "none") != "none"]
