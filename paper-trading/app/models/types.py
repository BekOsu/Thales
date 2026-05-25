"""Pydantic models for Paper Trading service."""

from datetime import datetime
from typing import Optional, List

from pydantic import BaseModel, Field


class BadgeInfo(BaseModel):
    """Badge information."""
    badge: str
    awarded_at: datetime


class GraduationStatus(BaseModel):
    """Graduation status for a trader."""
    user_id: str
    is_graduated: bool
    graduated_at: Optional[datetime] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None
    max_drawdown: Optional[float] = None
    total_trades: Optional[int] = None
    win_rate: Optional[float] = None
    total_return: Optional[float] = None
    trading_days: Optional[int] = None
    badges: List[str] = Field(default_factory=list)
    last_evaluated_at: Optional[datetime] = None


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    service: str = "paper-trading"


class LeaderboardEntry(BaseModel):
    """Leaderboard entry for graduated traders."""
    user_id: str
    sharpe_ratio: Optional[float]
    total_return: Optional[float]
    total_trades: Optional[int]
    graduated_at: Optional[datetime]
    win_rate: Optional[float]


class EvaluationRequest(BaseModel):
    """Request to evaluate a user's graduation status."""
    user_id: str
