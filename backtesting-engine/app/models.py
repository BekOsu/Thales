"""Pydantic models for backtesting API."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class BacktestRequest(BaseModel):
    """Backtest request model."""

    user_id: str
    strategy_name: str
    symbol: str
    start_date: str
    end_date: str
    initial_capital: float = 10000.0
    parameters: dict = Field(default_factory=dict)


class BacktestResult(BaseModel):
    """Backtest result model."""

    id: str
    user_id: str
    strategy_name: str
    symbol: str
    start_date: str
    end_date: str
    initial_capital: float
    final_value: float
    total_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    total_trades: int
    equity_curve: list[float]
    status: str
    error: Optional[str] = None
    created_at: str


class BacktestListItem(BaseModel):
    """Backtest list item model (minimal fields)."""

    id: str
    user_id: str
    strategy_name: str
    symbol: str
    start_date: str
    end_date: str
    initial_capital: float
    final_value: float
    total_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    total_trades: int
    status: str
    created_at: str
