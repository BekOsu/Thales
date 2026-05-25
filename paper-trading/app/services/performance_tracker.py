"""Performance calculations for traders."""

from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
import math

from loguru import logger
import numpy as np
from scipy import stats

from .portfolio_manager import PortfolioManager


class PerformanceTracker:
    """Calculate performance metrics (Sharpe, Sortino, drawdown, etc.)."""

    @staticmethod
    def calculate_sharpe_ratio(daily_returns: List[float], risk_free_rate: float = 0.0) -> float:
        """
        Calculate annualized Sharpe ratio.
        Args:
            daily_returns: List of daily returns as decimals (e.g., 0.01 = 1%)
            risk_free_rate: Annual risk-free rate (default 0%)
        Returns:
            Annualized Sharpe ratio
        """
        if not daily_returns or len(daily_returns) < 2:
            return 0.0

        arr = np.array(daily_returns)
        mean_return = float(np.mean(arr))
        std_dev = float(np.std(arr))

        if std_dev == 0:
            return 0.0

        excess_return = mean_return - (risk_free_rate / 252)
        sharpe = (excess_return / std_dev) * math.sqrt(252)
        return float(sharpe)

    @staticmethod
    def calculate_sortino_ratio(daily_returns: List[float], risk_free_rate: float = 0.0) -> float:
        """
        Calculate annualized Sortino ratio (downside risk only).
        Args:
            daily_returns: List of daily returns as decimals
            risk_free_rate: Annual risk-free rate
        Returns:
            Annualized Sortino ratio
        """
        if not daily_returns or len(daily_returns) < 2:
            return 0.0

        arr = np.array(daily_returns)
        mean_return = float(np.mean(arr))
        downside_returns = arr[arr < 0]

        if len(downside_returns) == 0:
            downside_std = 0.0
        else:
            downside_std = float(np.std(downside_returns))

        if downside_std == 0:
            return 0.0

        excess_return = mean_return - (risk_free_rate / 252)
        sortino = (excess_return / downside_std) * math.sqrt(252)
        return float(sortino)

    @staticmethod
    def calculate_max_drawdown(equity_curve: List[float]) -> float:
        """
        Calculate maximum drawdown.
        Args:
            equity_curve: List of portfolio values over time
        Returns:
            Maximum drawdown as a decimal (e.g., 0.25 = 25%)
        """
        if not equity_curve or len(equity_curve) < 2:
            return 0.0

        arr = np.array(equity_curve)
        cummax = np.maximum.accumulate(arr)
        drawdown = (arr - cummax) / cummax
        max_dd = float(np.min(drawdown))
        return abs(max_dd) if max_dd < 0 else 0.0

    @staticmethod
    def calculate_total_return(initial_value: float, final_value: float) -> float:
        """
        Calculate total return percentage.
        Args:
            initial_value: Starting portfolio value
            final_value: Ending portfolio value
        Returns:
            Total return as a percentage (e.g., 5.0 = 5%)
        """
        if initial_value <= 0:
            return 0.0

        return ((final_value - initial_value) / initial_value) * 100.0

    @staticmethod
    async def compute_metrics_for_user(user_id: str) -> Dict[str, Any]:
        """
        Compute all performance metrics for a user.
        Returns a dict with: sharpe_ratio, sortino_ratio, max_drawdown, total_return, daily_returns
        """
        try:
            snapshots = await PortfolioManager.get_portfolio_snapshots(user_id, days_back=90)

            if not snapshots:
                logger.warning(f"No snapshots found for user {user_id}")
                return {
                    "sharpe_ratio": 0.0,
                    "sortino_ratio": 0.0,
                    "max_drawdown": 0.0,
                    "total_return": 0.0,
                    "daily_returns": [],
                    "equity_curve": [],
                }

            equity_curve = [float(row["total_value"]) for row in snapshots]
            daily_returns = []

            for i in range(1, len(snapshots)):
                prev_val = float(snapshots[i - 1]["total_value"])
                curr_val = float(snapshots[i]["total_value"])
                if prev_val > 0:
                    daily_ret = (curr_val - prev_val) / prev_val
                    daily_returns.append(daily_ret)

            initial_value = equity_curve[0] if equity_curve else 0.0
            final_value = equity_curve[-1] if equity_curve else initial_value

            return {
                "sharpe_ratio": PerformanceTracker.calculate_sharpe_ratio(daily_returns),
                "sortino_ratio": PerformanceTracker.calculate_sortino_ratio(daily_returns),
                "max_drawdown": PerformanceTracker.calculate_max_drawdown(equity_curve),
                "total_return": PerformanceTracker.calculate_total_return(initial_value, final_value),
                "daily_returns": daily_returns,
                "equity_curve": equity_curve,
            }

        except Exception as e:
            logger.error(f"Failed to compute metrics for {user_id}: {e}")
            return {
                "sharpe_ratio": 0.0,
                "sortino_ratio": 0.0,
                "max_drawdown": 0.0,
                "total_return": 0.0,
                "daily_returns": [],
                "equity_curve": [],
            }

    @staticmethod
    async def count_trading_days(user_id: str, days_back: int = 90) -> int:
        """Count days with at least one trade."""
        snapshots = await PortfolioManager.get_portfolio_snapshots(user_id, days_back)
        return len(snapshots) if snapshots else 0
