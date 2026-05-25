"""Standalone training script for ML models on real market data."""

import os
import sys
import time
import pickle
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Any, Tuple, Optional
from loguru import logger

import yfinance as yf
from sklearn.preprocessing import MinMaxScaler

from .config import get_config
from .models import LSTMModel, XGBoostModel, LightGBMModel


def setup_logging() -> None:
    """Configure logging for trainer."""
    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
        level="INFO",
        colorize=True,
    )
    logger.add(
        "logs/training_{time}.log",
        rotation="500 MB",
        retention="10 days",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
    )


def fetch_data(symbol: str, period: str = "2y", interval: str = "1h") -> Optional[pd.DataFrame]:
    """
    Fetch historical OHLCV data from yfinance.

    Args:
        symbol: Ticker symbol (e.g., "BTC-USD", "AAPL")
        period: Data period ("2y", "5y", etc.)
        interval: Timeframe ("1h", "1d", etc.)

    Returns:
        DataFrame with OHLCV data or None if fetch fails
    """
    logger.info(f"Fetching {period} of {interval} data for {symbol}...")

    try:
        df = yf.download(symbol, period=period, interval=interval, auto_adjust=True, progress=False)

        if df.empty or len(df) < 100:
            logger.warning(f"Insufficient data for {symbol}: {len(df)} rows")
            return None

        # yfinance returns MultiIndex columns like ('Close', 'BTC-USD') — flatten to plain names
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        logger.info(f"Fetched {len(df)} rows for {symbol}")
        return df

    except Exception as e:
        logger.error(f"Failed to fetch data for {symbol}: {e}")
        return None


def compute_technical_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute technical indicators using pandas_ta.

    Args:
        df: OHLCV DataFrame

    Returns:
        DataFrame with additional indicator columns
    """
    import pandas_ta as ta

    logger.info("Computing technical indicators...")

    # RSI
    df["RSI_14"] = ta.rsi(df["Close"], length=14)

    # MACD
    macd_result = ta.macd(df["Close"], fast=12, slow=26, signal=9)
    df["MACD"] = macd_result.iloc[:, 0]
    df["MACD_SIGNAL"] = macd_result.iloc[:, 1]

    # Bollinger Bands
    bb = ta.bbands(df["Close"], length=20)
    df["BB_UPPER"] = bb.iloc[:, 0]
    df["BB_LOWER"] = bb.iloc[:, 2]
    df["BB_WIDTH"] = bb.iloc[:, 1]  # Bandwidth

    # ATR
    df["ATR"] = ta.atr(df["High"], df["Low"], df["Close"], length=14)

    # EMA
    df["EMA_9"] = ta.ema(df["Close"], length=9)
    df["EMA_21"] = ta.ema(df["Close"], length=21)
    df["EMA_50"] = ta.ema(df["Close"], length=50)

    # Volume ratio (current volume / 20-period MA)
    df["VOLUME_MA_20"] = df["Volume"].rolling(window=20).mean()
    df["VOLUME_RATIO"] = df["Volume"] / df["VOLUME_MA_20"]

    # Price momentum
    df["RETURNS_1H"] = df["Close"].pct_change()
    df["RETURNS_4H"] = df["Close"].pct_change(4)
    df["RETURNS_24H"] = df["Close"].pct_change(24)

    # Drop rows with NaN
    df = df.dropna()

    logger.info(f"Prepared {len(df)} rows with {len(df.columns)} columns after indicators")

    return df


def create_target(df: pd.DataFrame, lookahead_hours: int = 4, threshold: float = 0.005) -> pd.Series:
    """
    Create binary classification target.

    Target = 1 if price 4 hours ahead is >0.5% higher, 0 otherwise.

    Args:
        df: DataFrame with Close prices
        lookahead_hours: Hours ahead to predict
        threshold: Percentage threshold

    Returns:
        Series with binary targets
    """
    logger.info(f"Creating target: 1 if price +{threshold*100:.2f}% in {lookahead_hours}h")

    # Calculate future returns
    future_return = df["Close"].shift(-lookahead_hours) / df["Close"] - 1

    # Create binary target
    target = (future_return > threshold).astype(int)

    # Drop last 'lookahead_hours' rows (no future label)
    target = target[:-lookahead_hours]
    df = df[:-lookahead_hours]

    logger.info(f"Target distribution: {target.value_counts().to_dict()}")

    return target, df


def prepare_features(
    df: pd.DataFrame, target: pd.Series
) -> Tuple[np.ndarray, np.ndarray, MinMaxScaler]:
    """
    Prepare and normalize features.

    Args:
        df: DataFrame with indicators
        target: Target series

    Returns:
        Tuple of (X_scaled, y, scaler)
    """
    logger.info("Preparing features...")

    # Select feature columns (exclude OHLCV base columns)
    exclude_cols = ["Open", "High", "Low", "Close", "Volume", "Dividends", "Stock Splits"]
    feature_cols = [col for col in df.columns if col not in exclude_cols]

    X = df[feature_cols].values
    y = target.values

    # Normalize features with MinMaxScaler
    scaler = MinMaxScaler(feature_range=(0, 1))
    X_scaled = scaler.fit_transform(X)

    logger.info(f"Prepared {X_scaled.shape[0]} samples with {X_scaled.shape[1]} features")

    return X_scaled, y, scaler


def prepare_lstm_sequences(
    X: np.ndarray, y: np.ndarray, lookback: int = 24
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Prepare sequences for LSTM.

    Args:
        X: Scaled features
        y: Targets
        lookback: Lookback period (hours)

    Returns:
        Tuple of (X_sequences, y_sequences)
    """
    logger.info(f"Preparing LSTM sequences with lookback={lookback}...")

    X_seq = []
    y_seq = []

    for i in range(lookback, len(X)):
        X_seq.append(X[i - lookback : i])
        y_seq.append(y[i])

    X_seq = np.array(X_seq)
    y_seq = np.array(y_seq)

    logger.info(f"Prepared {len(X_seq)} LSTM sequences")

    return X_seq, y_seq


def train_lstm(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
) -> Tuple[LSTMModel, Dict[str, float]]:
    """
    Train LSTM model.

    Args:
        X_train: Training sequences (samples, lookback, features)
        y_train: Training targets
        X_test: Test sequences
        y_test: Test targets

    Returns:
        Tuple of (trained_model, metrics)
    """
    logger.info("Training LSTM model...")

    model = LSTMModel()
    model.build_model(input_shape=(X_train.shape[1], X_train.shape[2]))

    history = model.train(
        X_train, y_train, X_val=X_test, y_val=y_test, epochs=30, batch_size=32
    )

    # Evaluate
    test_metrics = model.evaluate(X_test, y_test)

    logger.info(f"LSTM Test Accuracy: {test_metrics['accuracy']:.4f}")

    return model, test_metrics


def train_xgboost(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
) -> Tuple[XGBoostModel, Dict[str, float]]:
    """
    Train XGBoost model.

    Args:
        X_train: Training features
        y_train: Training targets
        X_test: Test features
        y_test: Test targets

    Returns:
        Tuple of (trained_model, metrics)
    """
    logger.info("Training XGBoost model...")

    model = XGBoostModel()
    model.build_model(n_estimators=200, max_depth=6, learning_rate=0.05)

    model.train(X_train, y_train, X_val=X_test, y_val=y_test, verbose=False)

    # Evaluate
    test_metrics = model.evaluate(X_test, y_test)

    logger.info(f"XGBoost Test Accuracy: {test_metrics['accuracy']:.4f}")

    # Feature importances
    importances = model.get_feature_importance(top_n=5)
    logger.info(f"Top features: {importances}")

    return model, test_metrics


def train_lightgbm(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
) -> Tuple[LightGBMModel, Dict[str, float]]:
    """
    Train LightGBM model.

    Args:
        X_train: Training features
        y_train: Training targets
        X_test: Test features
        y_test: Test targets

    Returns:
        Tuple of (trained_model, metrics)
    """
    logger.info("Training LightGBM model...")

    model = LightGBMModel()
    model.build_model(n_estimators=200, num_leaves=31, learning_rate=0.05)

    model.train(X_train, y_train, X_val=X_test, y_val=y_test, verbose=False)

    # Evaluate
    test_metrics = model.evaluate(X_test, y_test)

    logger.info(f"LightGBM Test Accuracy: {test_metrics['accuracy']:.4f}")

    # Feature importances
    importances = model.get_feature_importance(top_n=5)
    logger.info(f"Top features: {importances}")

    return model, test_metrics


def save_scaler(scaler: MinMaxScaler, symbol: str, model_dir: Path) -> None:
    """
    Save scaler for a symbol.

    Args:
        scaler: Fitted MinMaxScaler
        symbol: Symbol name
        model_dir: Directory to save models
    """
    scaler_path = model_dir / f"scaler_{symbol}.pkl"
    with open(scaler_path, "wb") as f:
        pickle.dump(scaler, f)
    logger.info(f"Scaler saved to {scaler_path}")


def train_symbol(symbol: str) -> Dict[str, Any]:
    """
    Train all models for a single symbol.

    Args:
        symbol: Symbol to train (e.g., "BTC-USD", "AAPL")

    Returns:
        Dictionary with training results
    """
    logger.info(f"\n{'='*60}")
    logger.info(f"Training models for {symbol}")
    logger.info(f"{'='*60}")

    start_time = time.time()
    config = get_config()
    model_dir = Path(config.training.model_save_dir)
    model_dir.mkdir(parents=True, exist_ok=True)

    results = {"symbol": symbol, "timestamp": datetime.now().isoformat()}

    try:
        # Step 1: Fetch data
        df = fetch_data(symbol, period="2y", interval="1h")
        if df is None:
            logger.error(f"Skipping {symbol}: no data")
            results["status"] = "failed"
            results["error"] = "No data fetched"
            return results

        # Step 2: Compute indicators
        df = compute_technical_indicators(df)

        # Step 3: Create target
        target, df = create_target(df)

        # Step 4: Prepare features
        X_scaled, y, scaler = prepare_features(df, target)

        # Step 5: Train/test split (80/20)
        split_idx = int(len(X_scaled) * 0.8)
        X_train_flat = X_scaled[:split_idx]
        y_train = y[:split_idx]
        X_test_flat = X_scaled[split_idx:]
        y_test = y[split_idx:]

        logger.info(f"Train samples: {len(X_train_flat)}, Test samples: {len(X_test_flat)}")

        # Step 6: Prepare LSTM sequences
        X_train_lstm, y_train_lstm = prepare_lstm_sequences(X_train_flat, y_train, lookback=24)
        X_test_lstm, y_test_lstm = prepare_lstm_sequences(X_test_flat, y_test, lookback=24)

        # Step 7: Train LSTM
        lstm_model, lstm_metrics = train_lstm(X_train_lstm, y_train_lstm, X_test_lstm, y_test_lstm)
        results["lstm"] = lstm_metrics

        # Step 8: Train XGBoost
        xgb_model, xgb_metrics = train_xgboost(X_train_flat, y_train, X_test_flat, y_test)
        results["xgboost"] = xgb_metrics

        # Step 9: Train LightGBM
        lgb_model, lgb_metrics = train_lightgbm(X_train_flat, y_train, X_test_flat, y_test)
        results["lightgbm"] = lgb_metrics

        # Step 10: Save models
        logger.info("Saving models...")
        lstm_model.save(str(model_dir / f"lstm_{symbol}.h5"))
        xgb_model.save(str(model_dir / f"xgboost_{symbol}.pkl"))
        lgb_model.save(str(model_dir / f"lightgbm_{symbol}.pkl"))
        save_scaler(scaler, symbol, model_dir)

        # Summary
        elapsed = time.time() - start_time
        logger.info(f"\nTraining Summary for {symbol}:")
        logger.info(f"  Total time: {elapsed:.1f}s")
        logger.info(f"  LSTM Accuracy: {lstm_metrics['accuracy']:.4f}")
        logger.info(f"  XGBoost Accuracy: {xgb_metrics['accuracy']:.4f}")
        logger.info(f"  LightGBM Accuracy: {lgb_metrics['accuracy']:.4f}")

        results["status"] = "success"
        results["elapsed_seconds"] = elapsed
        results["models_saved"] = ["lstm", "xgboost", "lightgbm", "scaler"]

        return results

    except Exception as e:
        logger.error(f"Training failed for {symbol}: {e}", exc_info=True)
        results["status"] = "failed"
        results["error"] = str(e)
        return results


if __name__ == "__main__":
    setup_logging()

    # Get symbols from environment or use defaults
    symbols_env = os.getenv("TRAIN_SYMBOLS", "BTC-USD,ETH-USD,SOL-USD")
    symbols = [s.strip() for s in symbols_env.split(",")]

    logger.info(f"Starting training for symbols: {symbols}")

    all_results = {}

    for symbol in symbols:
        try:
            result = train_symbol(symbol)
            all_results[symbol] = result
        except Exception as e:
            logger.error(f"Exception training {symbol}: {e}", exc_info=True)
            all_results[symbol] = {"status": "failed", "error": str(e)}

    # Final summary
    logger.info(f"\n{'='*60}")
    logger.info("TRAINING COMPLETE")
    logger.info(f"{'='*60}")

    successful = sum(1 for r in all_results.values() if r.get("status") == "success")
    logger.info(f"Successful: {successful}/{len(symbols)}")

    for symbol, result in all_results.items():
        status = result.get("status", "unknown")
        logger.info(f"  {symbol}: {status}")

    sys.exit(0 if successful == len(symbols) else 1)
