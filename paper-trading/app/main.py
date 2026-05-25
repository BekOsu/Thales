"""Main FastAPI application for Paper Trading Graduation Service."""

import asyncio
import sys
from contextlib import asynccontextmanager
from datetime import datetime

import uvicorn
from fastapi import FastAPI, HTTPException
from loguru import logger

from .config import get_settings
from .db.connection import db
from .models.types import (
    GraduationStatus,
    HealthResponse,
    LeaderboardEntry,
    EvaluationRequest,
)
from .services.graduation_checker import GraduationChecker
from .services.badge_service import BadgeService
from .services.portfolio_manager import PortfolioManager


def setup_logging():
    """Configure logging."""
    settings = get_settings()

    logger.remove()

    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=settings.log_level.upper(),
        colorize=True,
    )

    logger.info("Logging configured")


background_task = None


async def evaluate_all_users_background(interval_hours: int = 6):
    """Background task to evaluate all users periodically."""
    while True:
        try:
            await asyncio.sleep(interval_hours * 3600)

            logger.info("Starting background evaluation of all users")
            user_ids = await PortfolioManager.get_all_user_ids()

            if user_ids:
                for user_id in user_ids:
                    try:
                        await GraduationChecker.evaluate_user(user_id)
                    except Exception as e:
                        logger.error(f"Failed to evaluate user {user_id}: {e}")
            else:
                logger.info("No users found to evaluate")

            logger.info("Background evaluation completed")

        except asyncio.CancelledError:
            logger.info("Background task cancelled")
            break
        except Exception as e:
            logger.error(f"Error in background evaluation: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan context."""
    global background_task
    settings = get_settings()

    logger.info(f"Starting {settings.service_name}")
    logger.info(f"Port: {settings.port}")

    await db.connect()
    logger.info("Database connected")

    background_task = asyncio.create_task(
        evaluate_all_users_background(settings.evaluation_interval_hours)
    )
    logger.info(
        f"Started background evaluation task (interval: {settings.evaluation_interval_hours}h)"
    )

    yield

    logger.info("Shutting down...")
    if background_task:
        background_task.cancel()
        try:
            await background_task
        except asyncio.CancelledError:
            pass

    await db.disconnect()
    logger.info("Shutdown complete")


def create_app() -> FastAPI:
    """Create FastAPI application."""
    setup_logging()
    settings = get_settings()

    app = FastAPI(
        title="Paper Trading Graduation Service",
        description="Evaluate trader graduation status and award badges",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.get("/health", response_model=HealthResponse)
    async def health():
        """Health check endpoint."""
        return HealthResponse(status="healthy")

    @app.get("/api/v1/graduation/leaderboard", response_model=list[LeaderboardEntry])
    async def get_leaderboard(limit: int = 20):
        """Get leaderboard of graduated traders."""
        try:
            query = """
                SELECT
                    user_id,
                    sharpe_ratio,
                    total_return,
                    total_trades,
                    graduated_at,
                    win_rate
                FROM graduation_status
                WHERE is_graduated = TRUE
                ORDER BY sharpe_ratio DESC
                LIMIT $1
            """

            rows = await db.fetch(query, limit)

            return [
                LeaderboardEntry(
                    user_id=row["user_id"],
                    sharpe_ratio=float(row["sharpe_ratio"]) if row["sharpe_ratio"] else None,
                    total_return=float(row["total_return"]) if row["total_return"] else None,
                    total_trades=row["total_trades"],
                    graduated_at=row["graduated_at"],
                    win_rate=float(row["win_rate"]) if row["win_rate"] else None,
                )
                for row in rows
            ]

        except Exception as e:
            logger.error(f"Failed to fetch leaderboard: {e}")
            raise HTTPException(status_code=500, detail="Failed to fetch leaderboard")

    @app.get("/api/v1/graduation/{user_id}", response_model=GraduationStatus)
    async def get_graduation_status(user_id: str):
        """Get graduation status for a user."""
        try:
            query = """
                SELECT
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
                FROM graduation_status
                WHERE user_id = $1
            """

            row = await db.fetchrow(query, user_id)

            if not row:
                logger.info(f"No graduation status found for {user_id}, evaluating now")
                status = await GraduationChecker.evaluate_user(user_id)
                badges = await BadgeService.get_badges(user_id)

                return GraduationStatus(
                    user_id=user_id,
                    is_graduated=status.get("is_graduated", False),
                    graduated_at=status.get("graduated_at"),
                    sharpe_ratio=status.get("sharpe_ratio"),
                    sortino_ratio=status.get("sortino_ratio"),
                    max_drawdown=status.get("max_drawdown"),
                    total_trades=status.get("total_trades"),
                    win_rate=status.get("win_rate"),
                    total_return=status.get("total_return"),
                    trading_days=status.get("trading_days"),
                    badges=badges,
                    last_evaluated_at=status.get("last_evaluated_at"),
                )

            badges = await BadgeService.get_badges(user_id)

            return GraduationStatus(
                user_id=row["user_id"],
                is_graduated=row["is_graduated"],
                graduated_at=row["graduated_at"],
                sharpe_ratio=float(row["sharpe_ratio"]) if row["sharpe_ratio"] else None,
                sortino_ratio=float(row["sortino_ratio"]) if row["sortino_ratio"] else None,
                max_drawdown=float(row["max_drawdown"]) if row["max_drawdown"] else None,
                total_trades=row["total_trades"],
                win_rate=float(row["win_rate"]) if row["win_rate"] else None,
                total_return=float(row["total_return"]) if row["total_return"] else None,
                trading_days=row["trading_days"],
                badges=badges,
                last_evaluated_at=row["last_evaluated_at"],
            )

        except Exception as e:
            logger.error(f"Failed to get graduation status for {user_id}: {e}")
            raise HTTPException(status_code=500, detail="Failed to fetch graduation status")

    @app.post("/api/v1/graduation/{user_id}/evaluate", response_model=GraduationStatus)
    async def evaluate_user_now(user_id: str):
        """Force evaluation of a user's graduation status."""
        try:
            logger.info(f"Force evaluating {user_id}")
            status = await GraduationChecker.evaluate_user(user_id)
            badges = await BadgeService.get_badges(user_id)

            return GraduationStatus(
                user_id=user_id,
                is_graduated=status.get("is_graduated", False),
                graduated_at=status.get("graduated_at"),
                sharpe_ratio=status.get("sharpe_ratio"),
                sortino_ratio=status.get("sortino_ratio"),
                max_drawdown=status.get("max_drawdown"),
                total_trades=status.get("total_trades"),
                win_rate=status.get("win_rate"),
                total_return=status.get("total_return"),
                trading_days=status.get("trading_days"),
                badges=badges,
                last_evaluated_at=status.get("last_evaluated_at"),
            )

        except Exception as e:
            logger.error(f"Evaluation failed for {user_id}: {e}")
            raise HTTPException(status_code=500, detail="Evaluation failed")

    @app.get("/api/v1/graduation/{user_id}/badges")
    async def get_badges(user_id: str):
        """Get badges for a user."""
        try:
            badges = await BadgeService.get_badges(user_id)
            return {"user_id": user_id, "badges": badges}

        except Exception as e:
            logger.error(f"Failed to get badges for {user_id}: {e}")
            raise HTTPException(status_code=500, detail="Failed to fetch badges")

    return app


app = create_app()


if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_config=None,
    )
