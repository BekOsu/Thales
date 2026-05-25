"""Badge management and tracking."""

from typing import List, Optional
from datetime import datetime

from loguru import logger

from ..db.connection import db


class BadgeService:
    """Manage trader badges."""

    # Badge definitions
    BADGES = {
        "consistent_trader": {
            "criteria": "30+ days active, 1+ trade/day average",
            "icon": "🏆"
        },
        "risk_manager": {
            "criteria": "Max drawdown < 10%",
            "icon": "🛡️"
        },
        "high_performer": {
            "criteria": "Sharpe ratio >= 2.0",
            "icon": "⭐"
        },
        "volume_trader": {
            "criteria": "50+ trades total",
            "icon": "📊"
        },
        "graduate": {
            "criteria": "All graduation criteria met",
            "icon": "🎓"
        },
    }

    @staticmethod
    async def award_badge(user_id: str, badge: str) -> bool:
        """
        Award a badge to a user.
        Returns True if badge was awarded, False if already had it.
        """
        try:
            query = """
                INSERT INTO trader_badges (user_id, badge, awarded_at)
                VALUES ($1, $2, NOW())
                ON CONFLICT (user_id, badge) DO NOTHING
                RETURNING id
            """

            result = await db.fetchval(query, user_id, badge)
            if result:
                logger.info(f"Awarded badge '{badge}' to {user_id}")
                return True
            return False

        except Exception as e:
            logger.error(f"Failed to award badge {badge} to {user_id}: {e}")
            return False

    @staticmethod
    async def get_badges(user_id: str) -> List[str]:
        """Get all badges earned by a user."""
        try:
            query = """
                SELECT badge
                FROM trader_badges
                WHERE user_id = $1
                ORDER BY awarded_at ASC
            """

            rows = await db.fetch(query, user_id)
            return [row["badge"] for row in rows] if rows else []

        except Exception as e:
            logger.error(f"Failed to get badges for {user_id}: {e}")
            return []

    @staticmethod
    async def has_badge(user_id: str, badge: str) -> bool:
        """Check if user has a specific badge."""
        try:
            query = """
                SELECT 1
                FROM trader_badges
                WHERE user_id = $1 AND badge = $2
            """

            result = await db.fetchval(query, user_id, badge)
            return result is not None

        except Exception as e:
            logger.error(f"Failed to check badge for {user_id}: {e}")
            return False

    @staticmethod
    def get_badge_info(badge: str) -> Optional[dict]:
        """Get badge metadata."""
        return BadgeService.BADGES.get(badge)
