"""FastAPI HTTP server for Trend Engine — signal inference using trained models."""

import json
import os
import pickle
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import redis
import yfinance as yf
from fastapi import FastAPI, HTTPException
from loguru import logger

from .trainer import compute_technical_indicators

SYMBOL_MAP: dict[str, str] = {
    "BTCUSDT": "BTC-USD",
    "ETHUSDT": "ETH-USD",
    "SOLUSDT": "SOL-USD",
    "BTC-USDT": "BTC-USD",
    "ETH-USDT": "ETH-USD",
    "SOL-USDT": "SOL-USD",
    "BTC/USDT": "BTC-USD",
    "ETH/USDT": "ETH-USD",
    "SOL/USDT": "SOL-USD",
    "BTC-USD": "BTC-USD",
    "ETH-USD": "ETH-USD",
    "SOL-USD": "SOL-USD",
}

EXCLUDE_COLS = {"Open", "High", "Low", "Close", "Volume", "Dividends", "Stock Splits"}

MODEL_DIR = Path(os.getenv("MODEL_SAVE_DIR", "/app/models"))
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
CACHE_TTL = 300  # 5 minutes — safe for a 4h-horizon model

app = FastAPI(title="Trend Engine", version="1.0.0")

_models: dict = {}
_scalers: dict = {}
_redis_client: Optional[redis.Redis] = None


def _get_redis() -> Optional[redis.Redis]:
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = redis.from_url(
                REDIS_URL, decode_responses=True, socket_connect_timeout=2
            )
            _redis_client.ping()
        except Exception as e:
            logger.warning(f"Redis unavailable: {e}")
            _redis_client = None
    return _redis_client


def _load_models(yf_symbol: str) -> bool:
    if yf_symbol in _models:
        return True

    xgb_path = MODEL_DIR / f"xgboost_{yf_symbol}.pkl"
    scaler_path = MODEL_DIR / f"scaler_{yf_symbol}.pkl"

    if not xgb_path.exists() or not scaler_path.exists():
        logger.warning(f"Model files missing for {yf_symbol}: {xgb_path}")
        return False

    try:
        from .models import XGBoostModel

        model = XGBoostModel()
        model.load(str(xgb_path))
        with open(scaler_path, "rb") as f:
            scaler = pickle.load(f)
        _models[yf_symbol] = model
        _scalers[yf_symbol] = scaler
        logger.info(f"Loaded XGBoost + scaler for {yf_symbol}")
        return True
    except Exception as e:
        logger.error(f"Failed to load models for {yf_symbol}: {e}")
        return False


def _fetch_features(yf_symbol: str) -> Optional[tuple[np.ndarray, list[str]]]:
    """Download recent 1h data and apply the same feature pipeline as trainer.py."""
    try:
        df = yf.download(
            yf_symbol, period="90d", interval="1h", auto_adjust=True, progress=False
        )
        if df.empty or len(df) < 100:
            logger.warning(f"Insufficient yfinance data for {yf_symbol}: {len(df)} rows")
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df = compute_technical_indicators(df)

        feature_cols = [col for col in df.columns if col not in EXCLUDE_COLS]
        X = df[feature_cols].values
        return X, feature_cols

    except Exception as e:
        logger.error(f"Feature preparation failed for {yf_symbol}: {e}")
        return None


def _run_inference(yf_symbol: str) -> dict:
    """Run full inference pipeline and return signal dict."""
    cache_key = f"trend:signal:{yf_symbol}"
    r = _get_redis()
    if r:
        try:
            cached = r.get(cache_key)
            if cached:
                logger.debug(f"Cache hit: {cache_key}")
                return json.loads(cached)
        except Exception:
            pass

    if not _load_models(yf_symbol):
        raise ValueError(f"No trained model for {yf_symbol}")

    result = _fetch_features(yf_symbol)
    if result is None:
        raise ValueError(f"Failed to fetch features for {yf_symbol}")
    X, feature_cols = result

    scaler = _scalers[yf_symbol]
    model = _models[yf_symbol]

    X_scaled = scaler.transform(X)
    prob = float(model.predict_proba(X_scaled[-1:])[0][1])

    if prob > 0.6:
        signal = "BUY"
    elif prob < 0.4:
        signal = "SELL"
    else:
        signal = "HOLD"

    raw_last = X[-1]
    indicators = {col.lower(): float(raw_last[i]) for i, col in enumerate(feature_cols)}

    payload = {
        "id": f"sig_{int(time.time())}",
        "symbol": yf_symbol,
        "signal": signal,
        "confidence": round(prob, 4),
        "model": "xgboost_v1",
        "indicators": indicators,
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }

    if r:
        try:
            r.setex(cache_key, CACHE_TTL, json.dumps(payload))
        except Exception:
            pass

    logger.info(f"Signal for {yf_symbol}: {signal} (conf={prob:.4f})")
    return payload


@app.get("/health")
async def health():
    loaded = list(_models.keys())
    return {"status": "healthy", "service": "trend-engine", "models_loaded": loaded}


@app.get("/signal/{symbol}")
async def get_signal(symbol: str):
    yf_symbol = SYMBOL_MAP.get(symbol.upper(), symbol.upper())
    try:
        return _run_inference(yf_symbol)
    except Exception as e:
        logger.error(f"Signal error for {symbol}: {e}")
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/indicators/{symbol}")
async def get_indicators(symbol: str):
    yf_symbol = SYMBOL_MAP.get(symbol.upper(), symbol.upper())
    try:
        result = _fetch_features(yf_symbol)
        if result is None:
            raise HTTPException(status_code=503, detail="Failed to fetch market data")
        X, feature_cols = result
        raw_last = X[-1]
        indicators = {col.lower(): float(raw_last[i]) for i, col in enumerate(feature_cols)}
        return {
            "symbol": symbol,
            "indicators": indicators,
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Indicators error for {symbol}: {e}")
        raise HTTPException(status_code=503, detail=str(e))
