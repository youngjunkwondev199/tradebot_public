"""Performance metric calculations for backtests."""

import pandas as pd
import numpy as np


def sharpe_ratio(returns: pd.Series, periods_per_year: int = 365) -> float:
    """Annualized Sharpe ratio."""
    if returns.std() == 0:
        return 0.0
    return (returns.mean() / returns.std()) * np.sqrt(periods_per_year)


def max_drawdown(equity_curve: pd.Series) -> float:
    """Maximum drawdown as a positive fraction (e.g. 0.25 = 25%)."""
    rolling_max = equity_curve.cummax()
    drawdown = (equity_curve - rolling_max) / rolling_max
    return abs(drawdown.min())


def calmar_ratio(returns: pd.Series, equity_curve: pd.Series, periods_per_year: int = 365) -> float:
    """Calmar ratio: annualized return / max drawdown."""
    ann_return = returns.mean() * periods_per_year
    mdd = max_drawdown(equity_curve)
    if mdd == 0:
        return 0.0
    return ann_return / mdd


def win_rate(trades: pd.DataFrame) -> float:
    """Fraction of profitable trades."""
    if len(trades) == 0:
        return 0.0
    return (trades["pnl"] > 0).mean()


def expectancy(trades: pd.DataFrame) -> float:
    """Average PnL per trade."""
    if len(trades) == 0:
        return 0.0
    return trades["pnl"].mean()
