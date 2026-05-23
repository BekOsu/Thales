"""Main FastAPI application for backtesting engine."""

import asyncio
import sys
from datetime import datetime
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, HTTPException
from loguru import logger

from .config import get_settings
from .models import BacktestRequest, BacktestResult, BacktestListItem
from .engine import run_backtest
from .db import save_backtest_result, get_backtest_result, list_backtest_results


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


def create_app() -> FastAPI:
    """Create FastAPI application."""
    setup_logging()
    settings = get_settings()

    app = FastAPI(
        title="Backtesting Engine",
        description="VectorBT-based strategy backtesting service",
        version="1.0.0"
    )

    logger.info(f"Starting {settings.service_name}")
    logger.info(f"Port: {settings.port}")
    logger.info(f"Database URL: {settings.database_url[:50]}...")

    @app.get("/health")
    async def health():
        """Health check endpoint."""
        return {
            "status": "healthy",
            "service": "backtesting-engine"
        }

    @app.post("/backtest", response_model=BacktestResult)
    async def run_backtest_endpoint(request: BacktestRequest):
        """
        Run a backtest for a strategy.

        Strategies: ma_crossover, rsi, bollinger
        """
        backtest_id = str(uuid4())
        created_at = datetime.utcnow().isoformat()

        try:
            logger.info(f"Starting backtest {backtest_id}: {request.strategy_name} {request.symbol}")

            loop = asyncio.get_event_loop()
            metrics = await loop.run_in_executor(None, run_backtest, request)

            result = BacktestResult(
                id=backtest_id,
                user_id=request.user_id,
                strategy_name=request.strategy_name,
                symbol=request.symbol,
                start_date=request.start_date,
                end_date=request.end_date,
                initial_capital=request.initial_capital,
                final_value=metrics["final_value"],
                total_return=metrics["total_return"],
                sharpe_ratio=metrics["sharpe_ratio"],
                max_drawdown=metrics["max_drawdown"],
                win_rate=metrics["win_rate"],
                total_trades=metrics["total_trades"],
                equity_curve=metrics["equity_curve"],
                status="completed",
                created_at=created_at,
            )

            save_backtest_result(result)
            logger.info(f"Backtest {backtest_id} completed")

            return result

        except ValueError as e:
            logger.error(f"Validation error in backtest {backtest_id}: {e}")
            result = BacktestResult(
                id=backtest_id,
                user_id=request.user_id,
                strategy_name=request.strategy_name,
                symbol=request.symbol,
                start_date=request.start_date,
                end_date=request.end_date,
                initial_capital=request.initial_capital,
                final_value=0.0,
                total_return=0.0,
                sharpe_ratio=0.0,
                max_drawdown=0.0,
                win_rate=0.0,
                total_trades=0,
                equity_curve=[],
                status="failed",
                error=str(e),
                created_at=created_at,
            )
            save_backtest_result(result)
            raise HTTPException(status_code=422, detail=str(e))

        except Exception as e:
            logger.error(f"Backtest {backtest_id} failed: {e}")
            result = BacktestResult(
                id=backtest_id,
                user_id=request.user_id,
                strategy_name=request.strategy_name,
                symbol=request.symbol,
                start_date=request.start_date,
                end_date=request.end_date,
                initial_capital=request.initial_capital,
                final_value=0.0,
                total_return=0.0,
                sharpe_ratio=0.0,
                max_drawdown=0.0,
                win_rate=0.0,
                total_trades=0,
                equity_curve=[],
                status="failed",
                error=str(e),
                created_at=created_at,
            )
            save_backtest_result(result)
            raise HTTPException(status_code=500, detail="Backtest execution failed")

    @app.get("/backtest/{backtest_id}", response_model=BacktestResult)
    async def get_backtest(backtest_id: str, user_id: str):
        """Get a backtest result by ID."""
        result = get_backtest_result(backtest_id, user_id)
        if not result:
            raise HTTPException(status_code=404, detail="Backtest not found")

        return BacktestResult(
            id=result["id"],
            user_id=result["user_id"],
            strategy_name=result["strategy_name"],
            symbol=result["symbol"],
            start_date=str(result["start_date"]),
            end_date=str(result["end_date"]),
            initial_capital=float(result["initial_capital"]),
            final_value=float(result["final_value"]),
            total_return=float(result["total_return"]),
            sharpe_ratio=float(result["sharpe_ratio"]),
            max_drawdown=float(result["max_drawdown"]),
            win_rate=float(result["win_rate"]),
            total_trades=int(result["total_trades"]),
            equity_curve=result.get("equity_curve", []),
            status=result["status"],
            error=result.get("error"),
            created_at=str(result["created_at"]),
        )

    @app.get("/backtests", response_model=list[BacktestListItem])
    async def list_backtests(user_id: str, limit: int = 20):
        """List backtest results for a user."""
        results = list_backtest_results(user_id, limit)
        return [
            BacktestListItem(
                id=r["id"],
                user_id=r["user_id"],
                strategy_name=r["strategy_name"],
                symbol=r["symbol"],
                start_date=str(r["start_date"]),
                end_date=str(r["end_date"]),
                initial_capital=float(r["initial_capital"]),
                final_value=float(r["final_value"]),
                total_return=float(r["total_return"]),
                sharpe_ratio=float(r["sharpe_ratio"]),
                max_drawdown=float(r["max_drawdown"]),
                win_rate=float(r["win_rate"]),
                total_trades=int(r["total_trades"]),
                status=r["status"],
                created_at=str(r["created_at"]),
            )
            for r in results
        ]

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
