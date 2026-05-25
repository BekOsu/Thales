"""Graduation criteria evaluation."""

from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Tuple

from loguru import logger

from ..db.connection import db
from .portfolio_manager import PortfolioManager
from .performance_tracker import PerformanceTracker
from .badge_service import BadgeService


# Graduation criteria constants
MIN_TRADING_DAYS = 30
MIN_SHARPE_RATIO = 1.5
MIN_SORTINO_RATIO = 1.0
MIN_TOTAL_TRADES = 50
MIN_WIN_RATE = 45.0
MAX_DRAWDOWN = 20.0
MIN_TOTAL_RETURN = 5.0

# Badge criteria
BADGE_CONSISTENT_TRADER_DAYS = 30
BADGE_RISK_MANAGER_DRAWDOWN = 10.0
BADGE_HIGH_PERFORMER_SHARPE = 2.0
BADGE_VOLUME_TRADER_TRADES = 100


class GraduationChecker:
    """Check graduation criteria and award badges."""

    @staticmethod
    async def evaluate_user(user_id: str) -> Dict[str, Any]:
        """
        Evaluate a user's graduation status and award appropriate badges.
        Returns the graduation status dict.
        """
        logger.info(f"Evaluating user {user_id}")

        try:
            first_trade_date = await PortfolioManager.get_first_trade_date(user_id)
            if not first_trade_date:
                logger.warning(f"No trades found for {user_id}")
                return GraduationChecker._create_empty_status(user_id)

            trades = await PortfolioManager.get_trades(user_id)
            total_trades = len(trades)

            trading_days = await PerformanceTracker.count_trading_days(user_id)

            metrics = await PerformanceTracker.compute_metrics_for_user(user_id)
            sharpe_ratio = metrics["sharpe_ratio"]
            sortino_ratio = metrics["sortino_ratio"]
            max_drawdown = metrics["max_drawdown"]
            total_return = metrics["total_return"]

            win_rate = await PortfolioManager.calculate_win_rate(user_id)

            current_date = datetime.utcnow()
            days_since_first_trade = (current_date - first_trade_date).days

            status = {
                "user_id": user_id,
                "sharpe_ratio": round(sharpe_ratio, 4),
                "sortino_ratio": round(sortino_ratio, 4),
                "max_drawdown": round(max_drawdown, 4),
                "total_trades": total_trades,
                "win_rate": round(win_rate, 4),
                "total_return": round(total_return, 4),
                "trading_days": trading_days,
                "is_graduated": False,
                "graduated_at": None,
                "last_evaluated_at": current_date.isoformat(),
            }

            is_graduated = GraduationChecker._check_graduation_criteria(
                days_since_first_trade,
                sharpe_ratio,
                sortino_ratio,
                total_trades,
                win_rate,
                max_drawdown,
                total_return,
            )

            status["is_graduated"] = is_graduated

            await GraduationChecker._award_badges(user_id, status)
            badges = await BadgeService.get_badges(user_id)
            status["badges"] = badges

            await GraduationChecker._save_status(user_id, status, is_graduated)

            if is_graduated:
                logger.info(f"User {user_id} GRADUATED!")
                status["graduated_at"] = current_date.isoformat()
            else:
                logger.info(f"User {user_id} not yet graduated")

            return status

        except Exception as e:
            logger.error(f"Evaluation failed for {user_id}: {e}")
            return GraduationChecker._create_empty_status(user_id)

    @staticmethod
    def _check_graduation_criteria(
        days_since_first_trade: int,
        sharpe_ratio: float,
        sortino_ratio: float,
        total_trades: int,
        win_rate: float,
        max_drawdown: float,
        total_return: float,
    ) -> bool:
        """
        Check if all graduation criteria are met.
        All criteria must pass.
        """
        checks = {
            "trading_period": days_since_first_trade >= MIN_TRADING_DAYS,
            "sharpe_ratio": sharpe_ratio >= MIN_SHARPE_RATIO,
            "sortino_ratio": sortino_ratio >= MIN_SORTINO_RATIO,
            "total_trades": total_trades >= MIN_TOTAL_TRADES,
            "win_rate": win_rate >= MIN_WIN_RATE,
            "max_drawdown": max_drawdown < MAX_DRAWDOWN,
            "total_return": total_return >= MIN_TOTAL_RETURN,
        }

        passed = all(checks.values())
        failed = {k: v for k, v in checks.items() if not v}

        if failed:
            logger.info(f"Graduation checks failed: {failed}")
        else:
            logger.info("All graduation criteria passed!")

        return passed

    @staticmethod
    async def _award_badges(user_id: str, status: Dict[str, Any]) -> None:
        """Award badges based on criteria."""
        sharpe = status.get("sharpe_ratio", 0)
        drawdown = status.get("max_drawdown", 100)
        trades = status.get("total_trades", 0)
        trading_days = status.get("trading_days", 0)
        is_graduated = status.get("is_graduated", False)

        if trading_days >= BADGE_CONSISTENT_TRADER_DAYS:
            await BadgeService.award_badge(user_id, "consistent_trader")

        if drawdown < BADGE_RISK_MANAGER_DRAWDOWN:
            await BadgeService.award_badge(user_id, "risk_manager")

        if sharpe >= BADGE_HIGH_PERFORMER_SHARPE:
            await BadgeService.award_badge(user_id, "high_performer")

        if trades >= BADGE_VOLUME_TRADER_TRADES:
            await BadgeService.award_badge(user_id, "volume_trader")

        if is_graduated:
            await BadgeService.award_badge(user_id, "graduate")

    @staticmethod
    async def _save_status(
        user_id: str,
        status: Dict[str, Any],
        is_graduated: bool
    ) -> None:
        """Save graduation status to database."""
        try:
            query = """
                INSERT INTO graduation_status (
                    user_id,
                    is_graduated,
                    graduated_at,
                    sharpe_ratio,
                    sortino_ratio,
                    max_drawdown,
                    total_trades,
                    win_rate,
                    total_return,
                    trading_days,
                    last_evaluated_at
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                    is_graduated = $2,
                    graduated_at = CASE WHEN $2 THEN NOW() ELSE graduated_at END,
                    sharpe_ratio = $4,
                    sortino_ratio = $5,
                    max_drawdown = $6,
                    total_trades = $7,
                    win_rate = $8,
                    total_return = $9,
                    trading_days = $10,
                    last_evaluated_at = NOW()
            """

            graduated_at = status.get("graduated_at")
            await db.execute(
                query,
                user_id,
                is_graduated,
                graduated_at,
                status.get("sharpe_ratio"),
                status.get("sortino_ratio"),
                status.get("max_drawdown"),
                status.get("total_trades"),
                status.get("win_rate"),
                status.get("total_return"),
                status.get("trading_days"),
            )

        except Exception as e:
            logger.error(f"Failed to save status for {user_id}: {e}")

    @staticmethod
    def _create_empty_status(user_id: str) -> Dict[str, Any]:
        """Create an empty status for a user with no trades."""
        return {
            "user_id": user_id,
            "is_graduated": False,
            "graduated_at": None,
            "sharpe_ratio": None,
            "sortino_ratio": None,
            "max_drawdown": None,
            "total_trades": None,
            "win_rate": None,
            "total_return": None,
            "trading_days": None,
            "badges": [],
            "last_evaluated_at": datetime.utcnow().isoformat(),
        }
