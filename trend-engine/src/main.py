"""Main entry point for Trend Engine — FastAPI HTTP server on port 8001."""

import os
import sys
import uvicorn
from loguru import logger

from .api import app


def setup_logging() -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        colorize=True,
    )
    logger.add(
        "logs/trend-engine_{time}.log",
        rotation="500 MB",
        retention="10 days",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
    )


def main() -> None:
    setup_logging()
    port = int(os.getenv("SERVICE_PORT", "8001"))
    logger.info(f"Starting Trend Engine HTTP server on port {port}")

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
        log_config=None,
    )


if __name__ == "__main__":
    main()
