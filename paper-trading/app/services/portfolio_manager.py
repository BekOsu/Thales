"""Portfolio data retrieval and management."""

from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from loguru import logger

from ..db.connection import db


class PortfolioManager:
    """Manage portfolio data and queries."""

    @staticmethod
    async def get_portfolio_snapshots(
        user_id: str,
        days_back: int = 90
    ) -> List[Dict[str, Any]]:
        """Get portfolio snapshots for a user."""
        try:
            query = """
                SELECT
                    user_id,
                    snapshot_date,
                    total_value,
                    cash_balance,
                    positions_value,
                    daily_return,
                    cumulative_return,
                    created_at
                FROM portfolio_snapshots
                WHERE user_id = $1
                  AND snapshot_date >= NOW()::DATE - INTERVAL '%s days'
                ORDER BY snapshot_date ASC
            """ % days_back

            rows = await db.fetch(query, user_id)
            return rows if rows else []

        except Exception as e:
            logger.error(f"Failed to get portfolio snapshots for {user_id}: {e}")
            return []

    @staticmethod
    async def get_trades(
        user_id: str,
        days_back: int = 90
    ) -> List[Dict[str, Any]]:
        """Get trade history for a user."""
        try:
            query = """
                SELECT
                    id,
                    user_id,
                    symbol,
                    side,
                    quantity,
                    price,
                    total_cost,
                    commission,
                    executed_at
                FROM trades
                WHERE user_id = $1
                  AND executed_at >= NOW() - INTERVAL '%s days'
                ORDER BY executed_at ASC
            """ % days_back

            rows = await db.fetch(query, user_id)
            return rows if rows else []

        except Exception as e:
            logger.error(f"Failed to get trades for {user_id}: {e}")
            return []

    @staticmethod
    async def get_first_trade_date(user_id: str) -> Optional[datetime]:
        """Get the date of the first trade for a user."""
        try:
            query = """
                SELECT MIN(executed_at) as first_trade
                FROM trades
                WHERE user_id = $1
            """

            result = await db.fetchrow(query, user_id)
            return result["first_trade"] if result and result["first_trade"] else None

        except Exception as e:
            logger.error(f"Failed to get first trade date for {user_id}: {e}")
            return None

    @staticmethod
    async def get_portfolio_current_value(user_id: str) -> Optional[float]:
        """Get current total portfolio value."""
        try:
            query = """
                SELECT total_value
                FROM portfolios
                WHERE user_id = $1
            """

            result = await db.fetchrow(query, user_id)
            return float(result["total_value"]) if result and result["total_value"] else None

        except Exception as e:
            logger.error(f"Failed to get portfolio value for {user_id}: {e}")
            return None

    @staticmethod
    async def calculate_win_rate(user_id: str) -> float:
        """
        Calculate win rate based on round-trip trades.
        A round trip is matched BUY and SELL for the same symbol.
        """
        try:
            query = """
                WITH round_trips AS (
                    SELECT
                        symbol,
                        (ARRAY_AGG(CASE WHEN side = 'BUY' THEN price END))[1] as buy_price,
                        (ARRAY_AGG(CASE WHEN side = 'SELL' THEN price END))[1] as sell_price,
                        COUNT(*) as trade_count
                    FROM trades
                    WHERE user_id = $1
                    GROUP BY symbol, (ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY executed_at))
                    HAVING COUNT(*) = 2
                        AND COUNT(CASE WHEN side = 'BUY' THEN 1 END) = 1
                        AND COUNT(CASE WHEN side = 'SELL' THEN 1 END) = 1
                )
                SELECT
                    COUNT(*) as total_round_trips,
                    COUNT(CASE WHEN sell_price > buy_price THEN 1 END) as winning_trades
                FROM round_trips
            """

            result = await db.fetchrow(query, user_id)
            if not result or result["total_round_trips"] == 0:
                return 0.0

            total = result["total_round_trips"]
            winning = result["winning_trades"] or 0
            return (winning / total) * 100.0 if total > 0 else 0.0

        except Exception as e:
            logger.warning(f"Failed to calculate win rate for {user_id}: {e}")
            return 0.0

    @staticmethod
    async def get_all_user_ids() -> List[str]:
        """Get all user IDs with at least one trade."""
        try:
            query = """
                SELECT DISTINCT user_id
                FROM trades
                ORDER BY user_id
            """

            rows = await db.fetch(query)
            return [row["user_id"] for row in rows] if rows else []

        except Exception as e:
            logger.error(f"Failed to get all user IDs: {e}")
            return []
