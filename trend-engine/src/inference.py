"""Inference pipeline for real-time predictions."""

import numpy as np
import pandas as pd
from pathlib import Path
from typing import Dict, Any, Optional, List
from loguru import logger
import redis
import json
from datetime import datetime, timedelta

from .config import get_config
from .data.loader import DataLoader
from .data.preprocessor import DataPreprocessor
from .models import LSTMModel, XGBoostModel, LightGBMModel, EnsembleModel


class TrendEngineInference:
    """Inference pipeline for trend prediction."""

    def __init__(self, model_dir: Optional[str] = None):
        """
        Initialize inference engine.

        Args:
            model_dir: Directory containing trained models
        """
        self.config = get_config()
        self.model_dir = Path(model_dir or self.config.training.model_save_dir)
        self.data_loader = DataLoader()
        self.preprocessor = DataPreprocessor()
        
        # Initialize Redis for caching
        try:
            redis_url = self.config.redis_url
            self.redis_client = redis.from_url(redis_url, decode_responses=True)
            logger.info("Connected to Redis for caching")
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}")
            self.redis_client = None

        # Loaded models
        self.models = {}
        self.preprocessors = {}  # Store scalers per symbol
        
    def load_models(self, symbol: str) -> Dict[str, bool]:
        """
        Load trained models for a symbol.

        Args:
            symbol: Trading pair (e.g., "BTC/USDT")

        Returns:
            Dictionary with loading status for each model
        """
        status = {}
        
        # Load LSTM model
        lstm_path = self.model_dir / f"lstm_{symbol}.h5"
        if lstm_path.exists() and self.config.lstm.enabled:
            try:
                lstm_model = LSTMModel()
                lstm_model.load(str(lstm_path))
                self.models[f"{symbol}_lstm"] = lstm_model
                status["lstm"] = True
                logger.info(f"Loaded LSTM model for {symbol}")
            except Exception as e:
                logger.error(f"Failed to load LSTM for {symbol}: {e}")
                status["lstm"] = False
        else:
            status["lstm"] = False

        # Load XGBoost model
        xgb_path = self.model_dir / f"xgboost_{symbol}.pkl"
        if xgb_path.exists() and self.config.xgboost.enabled:
            try:
                xgb_model = XGBoostModel()
                xgb_model.load(str(xgb_path))
                self.models[f"{symbol}_xgboost"] = xgb_model
                status["xgboost"] = True
                logger.info(f"Loaded XGBoost model for {symbol}")
            except Exception as e:
                logger.error(f"Failed to load XGBoost for {symbol}: {e}")
                status["xgboost"] = False
        else:
            status["xgboost"] = False

        # Load LightGBM model
        lgbm_path = self.model_dir / f"lightgbm_{symbol}.pkl"
        if lgbm_path.exists() and self.config.lightgbm.enabled:
            try:
                lgbm_model = LightGBMModel()
                lgbm_model.load(str(lgbm_path))
                self.models[f"{symbol}_lightgbm"] = lgbm_model
                status["lightgbm"] = True
                logger.info(f"Loaded LightGBM model for {symbol}")
            except Exception as e:
                logger.error(f"Failed to load LightGBM for {symbol}: {e}")
                status["lightgbm"] = False
        else:
            status["lightgbm"] = False

        # Create ensemble if models loaded
        if any(status.values()):
            ensemble = EnsembleModel(
                lstm=self.models.get(f"{symbol}_lstm"),
                xgboost=self.models.get(f"{symbol}_xgboost"),
                lightgbm=self.models.get(f"{symbol}_lightgbm"),
            )
            self.models[f"{symbol}_ensemble"] = ensemble
            status["ensemble"] = True
            logger.info(f"Created ensemble for {symbol}")
        else:
            status["ensemble"] = False
            logger.warning(f"No models loaded for {symbol}")

        return status

    def predict(
        self,
        symbol: str,
        exchange: str = "binance",
        timeframe: str = "1h",
        lookback_periods: int = 100,
    ) -> Dict[str, Any]:
        """
        Make real-time prediction for a symbol.

        Args:
            symbol: Trading pair
            exchange: Exchange name
            timeframe: Data timeframe
            lookback_periods: Number of periods to look back

        Returns:
            Dictionary with predictions and metadata
        """
        # Check cache first
        cache_key = f"prediction:{symbol}:{timeframe}"
        if self.config.cache_predictions and self.redis_client:
            try:
                cached = self.redis_client.get(cache_key)
                if cached:
                    logger.debug(f"Cache hit for {symbol}")
                    return json.loads(cached)
            except Exception as e:
                logger.warning(f"Cache read failed: {e}")

        # Load recent data
        logger.info(f"Loading recent data for {symbol}")
        df = self.data_loader.load_ohlcv(
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            limit=lookback_periods,
        )

        if df.empty or len(df) < 60:  # Need minimum data
            raise ValueError(f"Insufficient data for {symbol}")

        # Prepare features
        df_features = self.preprocessor.prepare_features(df)
        
        if df_features.empty:
            raise ValueError(f"Feature preparation failed for {symbol}")

        # Get latest features for prediction
        latest_features = df_features.tail(1)

        # Prepare data for different models
        X_scaled = self.preprocessor.scale_features(
            latest_features, latest_features
        )[0]  # Get scaled features

        # Prepare LSTM sequence
        sequence_length = self.config.lstm.sequence_length
        recent_data = df_features.tail(sequence_length + 1)
        recent_scaled = self.preprocessor.scale_features(
            recent_data, recent_data
        )[0]
        
        X_lstm = np.array([recent_scaled[-sequence_length:]])
        X_tree = X_scaled

        # Make predictions with each model
        predictions = {}
        
        # LSTM prediction
        if f"{symbol}_lstm" in self.models:
            try:
                lstm_pred = self.models[f"{symbol}_lstm"].predict(X_lstm)[0]
                predictions["lstm"] = float(lstm_pred)
            except Exception as e:
                logger.error(f"LSTM prediction failed: {e}")

        # XGBoost prediction
        if f"{symbol}_xgboost" in self.models:
            try:
                xgb_pred = self.models[f"{symbol}_xgboost"].predict(X_tree)[0]
                predictions["xgboost"] = float(xgb_pred)
            except Exception as e:
                logger.error(f"XGBoost prediction failed: {e}")

        # LightGBM prediction
        if f"{symbol}_lightgbm" in self.models:
            try:
                lgbm_pred = self.models[f"{symbol}_lightgbm"].predict(X_tree)[0]
                predictions["lightgbm"] = float(lgbm_pred)
            except Exception as e:
                logger.error(f"LightGBM prediction failed: {e}")

        # Ensemble prediction with confidence
        if f"{symbol}_ensemble" in self.models:
            try:
                ensemble_result = self.models[f"{symbol}_ensemble"].predict_with_confidence(
                    X=X_tree,
                    lstm_X=X_lstm,
                    tree_X=X_tree,
                )
                predictions["ensemble"] = float(ensemble_result["prediction"][0])
                predictions["confidence"] = float(ensemble_result["confidence"][0])
                predictions["std_dev"] = float(ensemble_result["std_deviation"][0])
            except Exception as e:
                logger.error(f"Ensemble prediction failed: {e}")

        if not predictions:
            raise ValueError(f"No predictions generated for {symbol}")

        # Current price for reference
        current_price = float(df_features["close"].iloc[-1])

        # Calculate signal strength
        if "ensemble" in predictions:
            predicted_price = predictions["ensemble"]
            price_change = (predicted_price - current_price) / current_price
            confidence = predictions.get("confidence", 0.5)
            
            # Generate trading signal
            if price_change > self.config.prediction.min_expected_return:
                signal = "BUY"
            elif price_change < -self.config.prediction.min_expected_return:
                signal = "SELL"
            else:
                signal = "HOLD"
        else:
            signal = "HOLD"
            price_change = 0.0
            confidence = 0.0

        # Prepare result
        result = {
            "symbol": symbol,
            "exchange": exchange,
            "timeframe": timeframe,
            "timestamp": datetime.now().isoformat(),
            "current_price": current_price,
            "predicted_price": predictions.get("ensemble", current_price),
            "price_change_percent": price_change * 100,
            "signal": signal,
            "confidence": confidence,
            "predictions": predictions,
            "model_count": len([k for k in predictions.keys() if k not in ["confidence", "std_dev"]]),
        }

        # Cache result
        if self.config.cache_predictions and self.redis_client:
            try:
                self.redis_client.setex(
                    cache_key,
                    self.config.cache_ttl_seconds,
                    json.dumps(result, default=str)
                )
            except Exception as e:
                logger.warning(f"Cache write failed: {e}")

        logger.info(
            f"Prediction for {symbol}: {signal} "
            f"({price_change*100:.2f}%, confidence={confidence:.2f})"
        )

        return result

    def get_indicator_values(
        self,
        symbol: str,
        exchange: str = "binance",
        timeframe: str = "1h",
    ) -> Dict[str, float]:
        """
        Get current technical indicator values.

        Args:
            symbol: Trading pair
            exchange: Exchange name
            timeframe: Data timeframe

        Returns:
            Dictionary with indicator values
        """
        df = self.data_loader.load_ohlcv(
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            limit=100,
        )

        if df.empty:
            return {}

        df_features = self.preprocessor.prepare_features(df)
        
        if df_features.empty:
            return {}

        latest = df_features.tail(1)

        indicators = {}
        indicator_cols = [col for col in df_features.columns if any([
            col.startswith("RSI"),
            col.startswith("MACD"),
            col.startswith("SMA"),
            col.startswith("EMA"),
            col.startswith("BB"),
        ])]

        for col in indicator_cols:
            if col in latest.columns:
                indicators[col.lower()] = float(latest[col].iloc[0])

        return indicators

    def batch_predict(
        self,
        symbols: List[str],
        exchange: str = "binance",
        timeframe: str = "1h",
    ) -> Dict[str, Dict[str, Any]]:
        """
        Make predictions for multiple symbols.

        Args:
            symbols: List of trading pairs
            exchange: Exchange name
            timeframe: Data timeframe

        Returns:
            Dictionary with predictions for each symbol
        """
        results = {}

        for symbol in symbols:
            try:
                result = self.predict(symbol, exchange, timeframe)
                results[symbol] = result
            except Exception as e:
                logger.error(f"Prediction failed for {symbol}: {e}")
                results[symbol] = {
                    "symbol": symbol,
                    "error": str(e),
                    "timestamp": datetime.now().isoformat(),
                }

        return results
