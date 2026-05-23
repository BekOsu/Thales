"""Main entry point for Trend Engine service."""

import sys
import signal
import time
from loguru import logger

from .config import get_config
from .grpc_server import TrendEngineServer


def setup_logging():
    """Configure logging."""
    config = get_config()
    
    # Remove default handler
    logger.remove()
    
    # Add console handler
    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=config.log_level.upper(),
        colorize=True,
    )
    
    # Add file handler
    logger.add(
        "logs/trend-engine_{time}.log",
        rotation="500 MB",
        retention="10 days",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
    )
    
    logger.info("Logging configured")


def setup_prometheus():
    """Setup Prometheus metrics server."""
    config = get_config()
    
    if not config.prometheus_enabled:
        logger.info("Prometheus metrics disabled")
        return
    
    try:
        from prometheus_client import start_http_server, Counter, Histogram, Gauge
        
        # Start Prometheus HTTP server
        start_http_server(config.prometheus_port)
        logger.info(f"Prometheus metrics server started on port {config.prometheus_port}")
        
        # Define metrics
        predictions_total = Counter(
            'predictions_total',
            'Total number of predictions',
            ['symbol', 'model']
        )
        
        prediction_latency = Histogram(
            'prediction_latency_seconds',
            'Prediction latency in seconds',
            ['model']
        )
        
        signals_generated = Counter(
            'signals_generated_total',
            'Total signals generated',
            ['signal_type']
        )
        
        model_accuracy = Gauge(
            'model_accuracy',
            'Model accuracy metric',
            ['symbol', 'model']
        )
        
        logger.info("Prometheus metrics configured")
        
    except ImportError:
        logger.warning("prometheus_client not installed. Metrics disabled.")
    except Exception as e:
        logger.error(f"Failed to setup Prometheus: {e}")


def check_dependencies():
    """Check if all required dependencies are available."""
    logger.info("Checking dependencies...")
    
    try:
        import tensorflow as tf
        logger.info(f"TensorFlow version: {tf.__version__}")
    except ImportError:
        logger.warning("TensorFlow not installed. LSTM models will not work.")
    
    try:
        import xgboost as xgb
        logger.info(f"XGBoost version: {xgb.__version__}")
    except ImportError:
        logger.error("XGBoost not installed!")
        return False
    
    try:
        import lightgbm as lgb
        logger.info(f"LightGBM version: {lgb.__version__}")
    except ImportError:
        logger.error("LightGBM not installed!")
        return False
    
    try:
        import pandas_ta
        logger.info("pandas-ta available")
    except ImportError:
        logger.error("pandas-ta not installed!")
        return False
    
    return True


def check_database_connection():
    """Check database connection."""
    from .data.loader import DataLoader
    
    try:
        loader = DataLoader()
        if loader.check_connection():
            logger.info("Database connection successful")
            return True
        else:
            logger.error("Database connection failed")
            return False
    except Exception as e:
        logger.error(f"Database connection error: {e}")
        return False


def main():
    """Main function."""
    logger.info("=" * 60)
    logger.info("Starting Trend Engine Service")
    logger.info("=" * 60)
    
    # Setup
    setup_logging()
    
    # Load config
    config = get_config()
    logger.info(f"Service: {config.service_name}")
    logger.info(f"gRPC Port: {config.grpc_server_port}")
    logger.info(f"LSTM Enabled: {config.lstm.enabled}")
    logger.info(f"XGBoost Enabled: {config.xgboost.enabled}")
    logger.info(f"LightGBM Enabled: {config.lightgbm.enabled}")
    
    # Check dependencies
    if not check_dependencies():
        logger.error("Missing required dependencies")
        sys.exit(1)
    
    # Check database
    if not check_database_connection():
        logger.warning("Database connection failed. Some features may not work.")
    
    # Setup Prometheus
    setup_prometheus()
    
    # Create and start gRPC server
    server = TrendEngineServer()
    
    # Setup signal handlers for graceful shutdown
    def signal_handler(sig, frame):
        logger.info(f"Received signal {sig}. Shutting down gracefully...")
        server.stop()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Start server
    try:
        server.start()
        
        logger.info("=" * 60)
        logger.info("Trend Engine Service is ready!")
        logger.info("=" * 60)
        
        # Wait for termination
        server.wait_for_termination()
        
    except Exception as e:
        logger.error(f"Server error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
