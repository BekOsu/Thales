"""
Market Data Service
===================
Fetches OHLCV, orderbook, and calculates technical indicators via CCXT.
Single source of truth for all market data in the agent system.
"""

import asyncio
from datetime import datetime, timezone
from typing import Optional

import ccxt.async_support as ccxt
import pandas as pd
import numpy as np
from loguru import logger

from app.config import settings


class MarketDataService:
    """Async market data fetcher with indicator calculation."""

    def __init__(self):
        self._exchange: Optional[ccxt.Exchange] = None
        self._price_cache: dict[str, dict] = {}

    async def _get_exchange(self) -> ccxt.Exchange:
        if self._exchange is None:
            exchange_class = getattr(ccxt, settings.EXCHANGE_ID)
            config = {"enableRateLimit": True}
            if settings.EXCHANGE_API_KEY:
                config["apiKey"] = settings.EXCHANGE_API_KEY
                config["secret"] = settings.EXCHANGE_SECRET
            self._exchange = exchange_class(config)
            if settings.EXCHANGE_SANDBOX:
                self._exchange.set_sandbox_mode(True)
        return self._exchange

    async def close(self):
        if self._exchange:
            await self._exchange.close()
            self._exchange = None

    async def fetch_ohlcv(
        self, symbol: str, timeframe: str = "1h", limit: int = 100
    ) -> pd.DataFrame:
        """Fetch OHLCV candles and return as DataFrame."""
        exchange = await self._get_exchange()
        raw = await exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
        df = pd.DataFrame(raw, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df.set_index("timestamp", inplace=True)
        return df

    async def fetch_ticker(self, symbol: str) -> dict:
        """Fetch current price, bid, ask, volume."""
        exchange = await self._get_exchange()
        ticker = await exchange.fetch_ticker(symbol)
        self._price_cache[symbol] = {
            "price": ticker["last"],
            "bid": ticker["bid"],
            "ask": ticker["ask"],
            "volume_24h": ticker["quoteVolume"],
            "change_24h": ticker.get("percentage", 0),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        return self._price_cache[symbol]

    async def fetch_orderbook(self, symbol: str, limit: int = 20) -> dict:
        """Fetch order book for spread and liquidity analysis."""
        exchange = await self._get_exchange()
        ob = await exchange.fetch_order_book(symbol, limit=limit)
        bid_price = ob["bids"][0][0] if ob["bids"] else 0
        ask_price = ob["asks"][0][0] if ob["asks"] else 0
        spread = (ask_price - bid_price) / bid_price * 100 if bid_price else 0
        bid_depth = sum(b[1] * b[0] for b in ob["bids"][:10])
        ask_depth = sum(a[1] * a[0] for a in ob["asks"][:10])
        return {
            "bid": bid_price,
            "ask": ask_price,
            "spread_pct": round(spread, 4),
            "bid_depth_usd": round(bid_depth, 2),
            "ask_depth_usd": round(ask_depth, 2),
            "imbalance": round((bid_depth - ask_depth) / (bid_depth + ask_depth), 4)
            if (bid_depth + ask_depth) > 0 else 0,
        }

    def calculate_indicators(self, df: pd.DataFrame) -> dict:
        """Calculate key technical indicators from OHLCV DataFrame."""
        close = df["close"]
        high = df["high"]
        low = df["low"]
        volume = df["volume"]

        # EMAs
        ema_9 = close.ewm(span=9).mean()
        ema_21 = close.ewm(span=21).mean()
        ema_50 = close.ewm(span=50).mean()

        # RSI (14-period)
        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))

        # MACD
        ema_12 = close.ewm(span=12).mean()
        ema_26 = close.ewm(span=26).mean()
        macd_line = ema_12 - ema_26
        signal_line = macd_line.ewm(span=9).mean()
        macd_histogram = macd_line - signal_line

        # Bollinger Bands
        sma_20 = close.rolling(20).mean()
        std_20 = close.rolling(20).std()
        bb_upper = sma_20 + 2 * std_20
        bb_lower = sma_20 - 2 * std_20

        # ATR (for stop-loss calculation)
        tr = pd.concat([
            high - low,
            (high - close.shift()).abs(),
            (low - close.shift()).abs(),
        ], axis=1).max(axis=1)
        atr_14 = tr.rolling(14).mean()

        # Volume analysis
        vol_sma = volume.rolling(20).mean()
        vol_ratio = volume / vol_sma.replace(0, np.nan)

        latest = len(close) - 1
        return {
            "price": round(float(close.iloc[latest]), 2),
            "ema_9": round(float(ema_9.iloc[latest]), 2),
            "ema_21": round(float(ema_21.iloc[latest]), 2),
            "ema_50": round(float(ema_50.iloc[latest]), 2),
            "rsi": round(float(rsi.iloc[latest]), 2),
            "macd": round(float(macd_line.iloc[latest]), 4),
            "macd_signal": round(float(signal_line.iloc[latest]), 4),
            "macd_histogram": round(float(macd_histogram.iloc[latest]), 4),
            "bb_upper": round(float(bb_upper.iloc[latest]), 2),
            "bb_lower": round(float(bb_lower.iloc[latest]), 2),
            "bb_middle": round(float(sma_20.iloc[latest]), 2),
            "atr": round(float(atr_14.iloc[latest]), 4),
            "volume_ratio": round(float(vol_ratio.iloc[latest]), 2),
            # Trend signals
            "ema_trend": "BULLISH" if ema_9.iloc[latest] > ema_21.iloc[latest] > ema_50.iloc[latest]
                         else "BEARISH" if ema_9.iloc[latest] < ema_21.iloc[latest] < ema_50.iloc[latest]
                         else "NEUTRAL",
            "rsi_signal": "OVERSOLD" if rsi.iloc[latest] < 30
                          else "OVERBOUGHT" if rsi.iloc[latest] > 70
                          else "NEUTRAL",
            "macd_signal_cross": "BULLISH" if macd_histogram.iloc[latest] > 0 and macd_histogram.iloc[latest - 1] <= 0
                                 else "BEARISH" if macd_histogram.iloc[latest] < 0 and macd_histogram.iloc[latest - 1] >= 0
                                 else "NEUTRAL",
            "bb_position": "BELOW" if close.iloc[latest] < bb_lower.iloc[latest]
                           else "ABOVE" if close.iloc[latest] > bb_upper.iloc[latest]
                           else "INSIDE",
        }

    async def get_full_analysis(self, symbol: str) -> dict:
        """Fetch data and calculate all indicators for a symbol."""
        ohlcv_1h, ohlcv_15m, ticker, orderbook = await asyncio.gather(
            self.fetch_ohlcv(symbol, settings.TIMEFRAME, limit=100),
            self.fetch_ohlcv(symbol, settings.FAST_TIMEFRAME, limit=50),
            self.fetch_ticker(symbol),
            self.fetch_orderbook(symbol),
        )
        indicators_1h = self.calculate_indicators(ohlcv_1h)
        indicators_15m = self.calculate_indicators(ohlcv_15m)

        return {
            "symbol": symbol,
            "ticker": ticker,
            "orderbook": orderbook,
            "indicators_1h": indicators_1h,
            "indicators_15m": indicators_15m,
        }


# Singleton
market_data = MarketDataService()