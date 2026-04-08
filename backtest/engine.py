"""Shared backtest engine used by all strategies."""

from dataclasses import dataclass, field
import pandas as pd
import numpy as np
from backtest.metrics import sharpe_ratio, max_drawdown, calmar_ratio, win_rate, expectancy


@dataclass
class BacktestResult:
    equity_curve: pd.Series
    trades: pd.DataFrame
    metrics: dict = field(default_factory=dict)


def _compute_pnl(
    entry_p: float,
    side: int,
    legs: list,
    tp_prices_hit: list,
    n_partial: int,
    final_price: float,
) -> float:
    """Weighted pnl for a trade with optional partial TP legs.

    n_partial: number of partial TP legs already closed (excluding final exit).
    final_price: price at which remaining position exits (SL, flip, end, or last TP).
    Returns decimal fraction (0.05 = +5%).
    """
    total = 0.0
    remaining = 1.0
    for k in range(n_partial):
        total += legs[k] * side * (tp_prices_hit[k] - entry_p) / entry_p
        remaining -= legs[k]
    total += remaining * side * (final_price - entry_p) / entry_p
    return total


def _compute_metrics(
    trades_df: pd.DataFrame,
    equity_curve: pd.Series,
    initial_equity: float,
) -> dict:
    if trades_df.empty:
        return {
            "n_trades": 0,
            "total_return_pct": 0.0,
            "sharpe": 0.0,
            "max_drawdown_pct": 0.0,
            "calmar": 0.0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "expectancy_pct": 0.0,
        }

    returns = equity_curve.pct_change().dropna()
    final_equity = equity_curve.iloc[-1]
    total_return_pct = (final_equity / initial_equity - 1.0) * 100.0

    wins = trades_df.loc[trades_df["pnl"] > 0, "pnl"]
    losses = trades_df.loc[trades_df["pnl"] < 0, "pnl"]
    if losses.empty:
        profit_factor = float("inf")
    else:
        profit_factor = wins.sum() / abs(losses.sum())

    return {
        "n_trades": len(trades_df),
        "total_return_pct": round(total_return_pct, 4),
        "sharpe": round(sharpe_ratio(returns), 4),
        "max_drawdown_pct": round(max_drawdown(equity_curve) * 100.0, 4),
        "calmar": round(calmar_ratio(returns, equity_curve), 4),
        "win_rate": round(win_rate(trades_df), 4),
        "profit_factor": round(profit_factor, 4),
        "expectancy_pct": round(expectancy(trades_df) * 100.0, 4),
    }


def run_backtest(
    ohlcv: pd.DataFrame,
    signals: pd.Series,
    params: dict,
) -> BacktestResult:
    """
    Run a backtest given OHLCV data and entry signals.

    Args:
        ohlcv: DataFrame with columns [open, high, low, close, volume], DatetimeIndex
        signals: Series of 1 (long entry), -1 (short entry), 0 (no signal)
        params: dict with keys:
            sl_pct        (float|None)   Stop loss as fraction below/above entry. Default None.
            tp_pcts       (list[float])  TP levels as fractions from entry. Default [].
            legs          (list[float])  Fraction to close at each TP, must sum to 1.0.
            initial_equity (float)       Starting equity. Default 10_000.

    Returns:
        BacktestResult with equity_curve, trades, and metrics dict.
    """
    sl_pct = params.get("sl_pct", None)
    tp_pcts = list(params.get("tp_pcts", []))
    legs = list(params.get("legs", []))
    initial_equity = float(params.get("initial_equity", 10_000.0))

    if tp_pcts:
        if not legs:
            raise ValueError("tp_pcts provided but legs is empty")
        if len(tp_pcts) != len(legs):
            raise ValueError(
                f"tp_pcts length ({len(tp_pcts)}) must equal legs length ({len(legs)})"
            )
        if abs(sum(legs) - 1.0) > 1e-9:
            raise ValueError(f"legs must sum to 1.0, got {sum(legs):.10f}")

    signals = signals.reindex(ohlcv.index, fill_value=0)

    close_arr = ohlcv["close"].values.astype(np.float64)
    high_arr = ohlcv["high"].values.astype(np.float64)
    low_arr = ohlcv["low"].values.astype(np.float64)
    sig_arr = signals.values.astype(np.int8)
    index = ohlcv.index
    n = len(close_arr)

    # Simulation state
    in_trade = False
    side = 0                  # +1 long, -1 short
    entry_price = 0.0
    entry_bar = -1
    sl_price = None
    tp_prices_abs = []        # absolute TP prices computed at entry
    tps_hit = 0               # legs fired so far
    tp_prices_hit = []        # actual prices where each leg fired

    equity_values = np.full(n, initial_equity, dtype=np.float64)
    current_equity = initial_equity
    trades = []

    def _open_position(bar: int, new_side: int):
        nonlocal in_trade, side, entry_price, entry_bar
        nonlocal sl_price, tp_prices_abs, tps_hit, tp_prices_hit
        in_trade = True
        side = new_side
        entry_price = close_arr[bar]
        entry_bar = bar
        tps_hit = 0
        tp_prices_hit = []
        if sl_pct is not None:
            sl_price = (
                entry_price * (1.0 - sl_pct)
                if side == 1
                else entry_price * (1.0 + sl_pct)
            )
        else:
            sl_price = None
        tp_prices_abs.clear()
        for tp in tp_pcts:
            if side == 1:
                tp_prices_abs.append(entry_price * (1.0 + tp))
            else:
                tp_prices_abs.append(entry_price * (1.0 - tp))

    def _close_position(bar: int, exit_price: float, reason: str):
        nonlocal in_trade, side, entry_price, entry_bar
        nonlocal sl_price, tp_prices_abs, tps_hit, tp_prices_hit
        nonlocal current_equity

        if reason == "tp_full":
            # Last TP fired: tps_hit already incremented, final price is last tp_prices_hit entry
            n_partial = tps_hit - 1
            final_p = tp_prices_hit[-1]
        else:
            n_partial = len(tp_prices_hit)
            final_p = exit_price

        pnl = _compute_pnl(entry_price, side, legs, tp_prices_hit, n_partial, final_p)
        current_equity *= 1.0 + pnl

        trades.append({
            "entry_date": index[entry_bar],
            "exit_date": index[bar],
            "entry_price": entry_price,
            "exit_price": exit_price,
            "pnl": pnl,
            "return_pct": pnl * 100.0,
            "side": "long" if side == 1 else "short",
            "reason": reason,
        })

        in_trade = False
        side = 0
        entry_price = 0.0
        sl_price = None
        tp_prices_abs.clear()
        tps_hit = 0
        tp_prices_hit = []

    for bar in range(n):
        sig = int(sig_arr[bar])

        if not in_trade:
            if sig == 1 or sig == -1:
                _open_position(bar, sig)
        else:
            bar_high = high_arr[bar]
            bar_low = low_arr[bar]
            reason = None
            exit_price = None

            # Priority 1: TP
            if tps_hit < len(tp_prices_abs):
                next_tp = tp_prices_abs[tps_hit]
                tp_hit = (side == 1 and bar_high >= next_tp) or (
                    side == -1 and bar_low <= next_tp
                )
                if tp_hit:
                    tp_prices_hit.append(next_tp)
                    tps_hit += 1
                    if tps_hit == len(legs):
                        # All legs closed
                        _close_position(bar, next_tp, "tp_full")
                        # Check for flip re-entry
                        if sig == -1 or sig == 1:
                            _open_position(bar, sig)
                    # else: partial TP, keep position open, skip SL/flip this bar
                    equity_values[bar] = current_equity
                    continue

            # Priority 2: SL
            if sl_price is not None:
                sl_hit = (side == 1 and bar_low <= sl_price) or (
                    side == -1 and bar_high >= sl_price
                )
                if sl_hit:
                    exit_price = sl_price
                    reason = "sl"

            # Priority 3: Flip (reverse signal)
            if reason is None:
                flip = (side == 1 and sig == -1) or (side == -1 and sig == 1)
                if flip:
                    exit_price = close_arr[bar]
                    reason = "flip"

            # Priority 4: End of data
            if reason is None and bar == n - 1:
                exit_price = close_arr[bar]
                reason = "end"

            if reason is not None:
                _close_position(bar, exit_price, reason)
                # On flip, re-enter opposite side same bar
                if reason == "flip":
                    _open_position(bar, sig)

        equity_values[bar] = current_equity

    equity_curve = pd.Series(equity_values, index=index, name="equity")

    if trades:
        trades_df = pd.DataFrame(
            trades,
            columns=[
                "entry_date", "exit_date", "entry_price", "exit_price",
                "pnl", "return_pct", "side", "reason",
            ],
        )
    else:
        trades_df = pd.DataFrame(
            columns=[
                "entry_date", "exit_date", "entry_price", "exit_price",
                "pnl", "return_pct", "side", "reason",
            ]
        )

    metrics = _compute_metrics(trades_df, equity_curve, initial_equity)

    return BacktestResult(
        equity_curve=equity_curve,
        trades=trades_df,
        metrics=metrics,
    )
