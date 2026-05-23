"""Database functions for backtesting engine."""

import json
from datetime import datetime
from typing import Optional
import psycopg2
from psycopg2.extras import RealDictCursor
from loguru import logger

from .models import BacktestResult
from .config import get_settings


def get_connection():
    """Get a database connection."""
    settings = get_settings()
    if not settings.database_url:
        return None

    try:
        conn = psycopg2.connect(settings.database_url)
        return conn
    except psycopg2.Error as e:
        logger.error(f"Failed to connect to database: {e}")
        return None


def save_backtest_result(result: BacktestResult) -> None:
    """Save backtest result to database."""
    conn = get_connection()
    if not conn:
        logger.warning("Database connection unavailable, skipping save")
        return

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO backtest_results (
                    id, user_id, strategy_name, symbol, start_date, end_date,
                    initial_capital, final_value, total_return, sharpe_ratio,
                    max_drawdown, win_rate, total_trades, equity_curve, status, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                """,
                (
                    result.id,
                    result.user_id,
                    result.strategy_name,
                    result.symbol,
                    result.start_date,
                    result.end_date,
                    result.initial_capital,
                    result.final_value,
                    result.total_return,
                    result.sharpe_ratio,
                    result.max_drawdown,
                    result.win_rate,
                    result.total_trades,
                    json.dumps(result.equity_curve),
                    result.status,
                    result.created_at,
                )
            )
        conn.commit()
        logger.info(f"Saved backtest result {result.id}")
    except psycopg2.Error as e:
        logger.error(f"Failed to save backtest result: {e}")
        conn.rollback()
    finally:
        conn.close()


def get_backtest_result(backtest_id: str, user_id: str) -> Optional[dict]:
    """Get a backtest result by ID and user_id."""
    conn = get_connection()
    if not conn:
        logger.warning("Database connection unavailable, cannot fetch result")
        return None

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT * FROM backtest_results
                WHERE id = %s AND user_id = %s
                """,
                (backtest_id, user_id)
            )
            result = cur.fetchone()
            if result:
                result_dict = dict(result)
                if result_dict.get("equity_curve"):
                    result_dict["equity_curve"] = json.loads(result_dict["equity_curve"])
                return result_dict
            return None
    except psycopg2.Error as e:
        logger.error(f"Failed to get backtest result: {e}")
        return None
    finally:
        conn.close()


def list_backtest_results(user_id: str, limit: int = 20) -> list[dict]:
    """List backtest results for a user."""
    conn = get_connection()
    if not conn:
        logger.warning("Database connection unavailable, cannot list results")
        return []

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, user_id, strategy_name, symbol, start_date, end_date,
                       initial_capital, final_value, total_return, sharpe_ratio,
                       max_drawdown, win_rate, total_trades, status, created_at
                FROM backtest_results
                WHERE user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (user_id, limit)
            )
            results = [dict(row) for row in cur.fetchall()]
            return results
    except psycopg2.Error as e:
        logger.error(f"Failed to list backtest results: {e}")
        return []
    finally:
        conn.close()
