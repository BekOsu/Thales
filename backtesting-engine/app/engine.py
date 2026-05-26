"""VectorBT backtesting engine."""

import numpy as np
import pandas as pd
import vectorbt as vbt
import yfinance as yf
from loguru import logger

from .models import BacktestRequest


def run_backtest(request: BacktestRequest) -> dict:
    """
    Run a backtest for the given strategy and parameters.

    Returns dict with keys:
    - total_return: percentage
    - sharpe_ratio: float
    - max_drawdown: negative percentage
    - win_rate: 0.0-1.0
    - total_trades: int
    - equity_curve: list of floats
    - final_value: float
    """
    symbol = request.symbol
    start_date = request.start_date
    end_date = request.end_date
    initial_capital = request.initial_capital
    strategy_name = request.strategy_name
    parameters = request.parameters or {}

    logger.info(f"Running {strategy_name} backtest for {symbol} ({start_date} to {end_date})")

    data = yf.download(symbol, start=start_date, end=end_date, auto_adjust=True, progress=False)
    if data.empty:
        raise ValueError(f"No data found for {symbol} between {start_date} and {end_date}")

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    # Ensure numeric dtype — yfinance can return object columns after MultiIndex flatten
    for col in ["Open", "High", "Low", "Close", "Volume"]:
        if col in data.columns:
            data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["Close"])

    close = data["Close"].astype(float)
    ohlc = data[["Open", "High", "Low", "Close"]].astype(float)

    if strategy_name == "ma_crossover":
        result = _run_ma_crossover(close, initial_capital, parameters)
    elif strategy_name == "rsi":
        result = _run_rsi(close, initial_capital, parameters)
    elif strategy_name == "bollinger":
        result = _run_bollinger(close, ohlc, initial_capital, parameters)
    else:
        raise ValueError(f"Unknown strategy: {strategy_name}")

    return result


def _run_ma_crossover(close: pd.Series, initial_capital: float, parameters: dict) -> dict:
    """Run MA crossover strategy."""
    fast_period = parameters.get("fast_period", 10)
    slow_period = parameters.get("slow_period", 30)

    ma_fast = vbt.MA.run(close, fast_period).ma
    ma_slow = vbt.MA.run(close, slow_period).ma

    entries = ma_fast > ma_slow
    exits = ma_fast <= ma_slow

    portfolio = vbt.Portfolio.from_signals(
        close,
        entries,
        exits,
        init_cash=initial_capital,
        fees=0.001
    )

    return _extract_metrics(portfolio, initial_capital)


def _run_rsi(close: pd.Series, initial_capital: float, parameters: dict) -> dict:
    """Run RSI strategy."""
    period = parameters.get("period", 14)
    oversold = parameters.get("oversold", 30)
    overbought = parameters.get("overbought", 70)

    rsi = vbt.RSI.run(close, period).rsi

    entries = rsi < oversold
    exits = rsi > overbought

    portfolio = vbt.Portfolio.from_signals(
        close,
        entries,
        exits,
        init_cash=initial_capital,
        fees=0.001
    )

    return _extract_metrics(portfolio, initial_capital)


def _run_bollinger(close: pd.Series, ohlc: pd.DataFrame, initial_capital: float, parameters: dict) -> dict:
    """Run Bollinger Bands strategy."""
    period = parameters.get("period", 20)
    std_dev = parameters.get("std_dev", 2.0)

    bbands = vbt.BBANDS.run(close, period, std_dev)

    entries = close < bbands.lb
    exits = close > bbands.ub

    portfolio = vbt.Portfolio.from_signals(
        close,
        entries,
        exits,
        init_cash=initial_capital,
        fees=0.001
    )

    return _extract_metrics(portfolio, initial_capital)


def _extract_metrics(portfolio: vbt.Portfolio, initial_capital: float) -> dict:
    """Extract metrics from portfolio."""
    total_return = portfolio.total_return()
    sharpe_ratio = portfolio.sharpe_ratio()
    max_drawdown = portfolio.max_drawdown()
    win_rate = portfolio.trades.win_rate() if portfolio.trades.count() > 0 else 0.0
    total_trades = int(portfolio.trades.count())
    equity_curve = portfolio.value().tolist()
    final_value = initial_capital * (1 + total_return)

    return {
        "total_return": _safe_float(total_return * 100),
        "sharpe_ratio": _safe_float(sharpe_ratio),
        "max_drawdown": _safe_float(max_drawdown * 100),
        "win_rate": _safe_float(win_rate),
        "total_trades": total_trades,
        "equity_curve": [_safe_float(x) for x in equity_curve],
        "final_value": _safe_float(final_value),
    }


def _safe_float(value: float) -> float:
    """Replace NaN or inf with 0.0."""
    if pd.isna(value) or np.isinf(value):
        return 0.0
    return float(value)
