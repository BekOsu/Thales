"""Main entry point for Trend Engine — gRPC server on 50051 + HTTP server on 8001."""

import os
import sys
import threading
import uvicorn
from loguru import logger

from .api import app
from .grpc_server.server import TrendEngineServer


def setup_logging() -> None:
    """Configure loguru for both servers."""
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


def run_grpc_server():
    """Run gRPC server in background thread."""
    try:
        server = TrendEngineServer()
        server.start()
        server.wait_for_termination()
    except Exception as e:
        logger.error(f"gRPC server error: {e}")


def main() -> None:
    """Start both gRPC and HTTP servers."""
    setup_logging()

    http_port = int(os.getenv("SERVICE_PORT", "8001"))
    logger.info(f"Starting Trend Engine dual-server setup")
    logger.info(f"  gRPC:  port 50051")
    logger.info(f"  HTTP:  port {http_port}")

    grpc_thread = threading.Thread(target=run_grpc_server, daemon=True)
    grpc_thread.start()
    logger.info("gRPC server thread started")

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=http_port,
        log_config=None,
    )


if __name__ == "__main__":
    main()
