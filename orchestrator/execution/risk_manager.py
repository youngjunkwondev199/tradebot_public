"""Risk manager: position sizing and portfolio-level risk gates."""

from __future__ import annotations

import logging

from orchestrator.config import (
    RISK_PER_TRADE, MAX_EXPOSURE, MAX_DRAWDOWN, MAX_POSITIONS,
)
from orchestrator.portfolio_state import PortfolioState

logger = logging.getLogger(__name__)

_MIN_SL_DIST = 0.005   # minimum 0.5% SL distance (prevents absurdly large sizes)
_MAX_SINGLE  = 0.3    # cap any single position at 30% of equity


class RiskManager:
    """Enforces position sizing and portfolio-level risk limits."""

    def __init__(
        self,
        portfolio_state: PortfolioState,
        capital: float,
        risk_per_trade: float  = RISK_PER_TRADE,
        max_exposure:   float  = MAX_EXPOSURE,
        max_drawdown:   float  = MAX_DRAWDOWN,
        max_positions:  int    = MAX_POSITIONS,
    ):
        self.ps             = portfolio_state
        self.capital        = capital
        self.risk_per_trade = risk_per_trade
        self.max_exposure   = max_exposure
        self.max_drawdown   = max_drawdown
        self.max_positions  = max_positions

    def size_position(
        self,
        entry_price: float,
        sl_price: float,
    ) -> float:
        """
        Calculate position size in USDT using fixed fractional risk.

          size = (current_equity × risk_per_trade) / sl_distance_fraction

        Capped at max_single (30% of current equity).
        """
        equity = self.ps.get_equity() or self.capital
        sl_dist = abs(entry_price - sl_price) / entry_price
        sl_dist = max(sl_dist, _MIN_SL_DIST)
        size = (equity * self.risk_per_trade) / sl_dist
        return min(size, equity * _MAX_SINGLE)

    def is_trade_allowed(self, symbol: str, strategy: str) -> tuple[bool, str]:
        """
        Return (allowed, reason_if_rejected).

        Checks:
          1. Total exposure < max_exposure
          2. No existing open position or pending order for (symbol, strategy)
          3. Open position count < max_positions
          4. Equity drawdown < max_drawdown (from peak)
        """
        # 1. Duplicate check
        if self.ps.get_state(symbol, strategy) is not None:
            return False, f"position already open for {symbol}/{strategy}"
        if self.ps.get_pending_order(symbol, strategy) is not None:
            return False, f"pending order already exists for {symbol}/{strategy}"

        # 2. Position count
        if self.ps.get_open_count() >= self.max_positions:
            return False, f"max positions ({self.max_positions}) reached"

        # 3. Exposure
        if self.ps.get_exposure() >= self.max_exposure:
            return False, f"max exposure ({self.max_exposure:.0%}) reached"

        # 4. Drawdown gate
        equity = self.ps.get_equity()
        peak   = self.ps.get_peak_equity()
        if peak > 0 and (peak - equity) / peak >= self.max_drawdown:
            return False, f"drawdown gate triggered ({(peak - equity)/peak:.1%} >= {self.max_drawdown:.0%})"

        return True, ""
