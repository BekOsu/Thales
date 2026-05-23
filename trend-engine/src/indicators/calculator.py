"""Technical indicators calculator using pandas-ta and ta libraries."""

import pandas as pd
import numpy as np
from typing import Optional
from loguru import logger
import pandas_ta as ta_lib

from ..config import get_config


class IndicatorCalculator:
    """Calculate technical indicators for price data."""

    def __init__(self):
        """Initialize indicator calculator with configuration."""
        self.config = get_config().indicators

    def calculate_all(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate all configured technical indicators.

        Args:
            df: DataFrame with OHLCV data (open, high, low, close, volume)

        Returns:
            DataFrame with all indicators added as columns
        """
        if df.empty or len(df) < self.config.rsi_period:
            logger.warning("Insufficient data for indicator calculation")
            return df

        # Make a copy to avoid modifying original
        result = df.copy()

        try:
            # Moving Averages
            result = self._calculate_moving_averages(result)

            # Momentum Indicators
            result = self._calculate_rsi(result)
            result = self._calculate_stochastic(result)

            # Trend Indicators
            result = self._calculate_macd(result)
            result = self._calculate_adx(result)

            # Volatility Indicators
            result = self._calculate_bollinger_bands(result)
            result = self._calculate_atr(result)

            # Volume Indicators
            result = self._calculate_obv(result)
            result = self._calculate_vwap(result)

            # Additional Features
            result = self._calculate_price_features(result)

            # Drop NaN rows from indicator calculation
            result = result.dropna()

            logger.debug(f"Calculated {len(result.columns)} total features")

        except Exception as e:
            logger.error(f"Error calculating indicators: {e}")
            raise

        return result

    def _calculate_moving_averages(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate Simple and Exponential Moving Averages."""
        # Simple Moving Averages
        for period in self.config.ma_periods_list:
            df[f"sma_{period}"] = ta_lib.sma(df["close"], length=period)

        # Exponential Moving Averages
        for period in self.config.ema_periods_list:
            df[f"ema_{period}"] = ta_lib.ema(df["close"], length=period)

        # Additional useful MAs
        df["wma_20"] = ta_lib.wma(df["close"], length=20)  # Weighted MA
        df["dema_20"] = ta_lib.dema(df["close"], length=20)  # Double Exponential MA

        logger.debug("Calculated moving averages")
        return df

    def _calculate_rsi(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate Relative Strength Index."""
        df["rsi"] = ta_lib.rsi(df["close"], length=self.config.rsi_period)

        # RSI signals
        df["rsi_overbought"] = (df["rsi"] > self.config.rsi_overbought).astype(int)
        df["rsi_oversold"] = (df["rsi"] < self.config.rsi_oversold).astype(int)

        logger.debug("Calculated RSI")
        return df

    def _calculate_stochastic(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate Stochastic Oscillator."""
        stoch = ta_lib.stoch(
            high=df["high"],
            low=df["low"],
            close=df["close"],
            k=14,
            d=3,
            smooth_k=3,
        )

        if stoch is not None and not stoch.empty:
            df["stoch_k"] = stoch[f"STOCHk_14_3_3"]
            df["stoch_d"] = stoch[f"STOCHd_14_3_3"]

        logger.debug("Calculated Stochastic Oscillator")
        return df

    def _calculate_macd(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate MACD (Moving Average Convergence Divergence)."""
        macd = ta_lib.macd(
            df["close"],
            fast=self.config.macd_fast,
            slow=self.config.macd_slow,
            signal=self.config.macd_signal,
        )

        if macd is not None and not macd.empty:
            df["macd"] = macd[f"MACD_{self.config.macd_fast}_{self.config.macd_slow}_{self.config.macd_signal}"]
            df["macd_signal"] = macd[f"MACDs_{self.config.macd_fast}_{self.config.macd_slow}_{self.config.macd_signal}"]
            df["macd_hist"] = macd[f"MACDh_{self.config.macd_fast}_{self.config.macd_slow}_{self.config.macd_signal}"]

            # MACD crossover signals
            df["macd_cross_above"] = (
                (df["macd"] > df["macd_signal"])
                & (df["macd"].shift(1) <= df["macd_signal"].shift(1))
            ).astype(int)

            df["macd_cross_below"] = (
                (df["macd"] < df["macd_signal"])
                & (df["macd"].shift(1) >= df["macd_signal"].shift(1))
            ).astype(int)

        logger.debug("Calculated MACD")
        return df

    def _calculate_adx(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate Average Directional Index (trend strength)."""
        adx = ta_lib.adx(
            high=df["high"],
            low=df["low"],
            close=df["close"],
            length=14,
        )

        if adx is not None and not adx.empty:
            df["adx"] = adx["ADX_14"]
            df["di_plus"] = adx["DMP_14"]
            df["di_minus"] = adx["DMN_14"]

        logger.debug("Calculated ADX")
        return df

    def _calculate_bollinger_bands(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate Bollinger Bands."""
        bb = ta_lib.bbands(
            df["close"],
            length=self.config.bb_period,
            std=self.config.bb_std_dev,
        )

        if bb is not None and not bb.empty:
            df["bb_upper"] = bb[f"BBU_{self.config.bb_period}_{self.config.bb_std_dev}"]
            df["bb_middle"] = bb[f"BBM_{self.config.bb_period}_{self.config.bb_std_dev}"]
            df["bb_lower"] = bb[f"BBL_{self.config.bb_period}_{self.config.bb_std_dev}"]

            # Bollinger Band Width (volatility indicator)
            df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_middle"]

            # Price position within bands (0 = lower band, 1 = upper band)
            df["bb_position"] = (df["close"] - df["bb_lower"]) / (
                df["bb_upper"] - df["bb_lower"]
            )

        logger.debug("Calculated Bollinger Bands")
        return df

    def _calculate_atr(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate Average True Range (volatility)."""
        df["atr"] = ta_lib.atr(
            high=df["high"],
            low=df["low"],
            close=df["close"],
            length=self.config.atr_period,
        )

        # ATR as percentage of price
        df["atr_pct"] = (df["atr"] / df["close"]) * 100

        logger.debug("Calculated ATR")
        return df

    def _calculate_obv(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate On-Balance Volume."""
        df["obv"] = ta_lib.obv(close=df["close"], volume=df["volume"])

        # OBV trend
        df["obv_sma_20"] = ta_lib.sma(df["obv"], length=20)
        df["obv_trend"] = (df["obv"] > df["obv_sma_20"]).astype(int)

        logger.debug("Calculated OBV")
        return df

    def _calculate_vwap(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate Volume Weighted Average Price."""
        df["vwap"] = ta_lib.vwap(
            high=df["high"],
            low=df["low"],
            close=df["close"],
            volume=df["volume"],
        )

        # Price position relative to VWAP
        df["price_vs_vwap"] = ((df["close"] - df["vwap"]) / df["vwap"]) * 100

        logger.debug("Calculated VWAP")
        return df

    def _calculate_price_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate price-based features."""
        # Returns
        df["returns"] = df["close"].pct_change()
        df["log_returns"] = np.log(df["close"] / df["close"].shift(1))

        # High-Low spread
        df["hl_pct"] = ((df["high"] - df["low"]) / df["close"]) * 100

        # Close position within day's range
        df["close_position"] = (df["close"] - df["low"]) / (df["high"] - df["low"])

        # Volume change
        df["volume_change"] = df["volume"].pct_change()

        # Price momentum (rate of change)
        for period in [5, 10, 20]:
            df[f"roc_{period}"] = ((df["close"] - df["close"].shift(period)) / df["close"].shift(period)) * 100

        # Rolling volatility
        df["volatility_20"] = df["returns"].rolling(window=20).std()

        # Rolling volume average
        df["volume_sma_20"] = ta_lib.sma(df["volume"], length=20)
        df["volume_ratio"] = df["volume"] / df["volume_sma_20"]

        logger.debug("Calculated price features")
        return df

    def calculate_single_indicator(
        self, df: pd.DataFrame, indicator: str, **kwargs
    ) -> pd.DataFrame:
        """
        Calculate a single indicator.

        Args:
            df: DataFrame with OHLCV data
            indicator: Indicator name (e.g., 'rsi', 'macd', 'sma')
            **kwargs: Additional parameters for the indicator

        Returns:
            DataFrame with the specified indicator added
        """
        result = df.copy()

        try:
            if indicator == "rsi":
                result = self._calculate_rsi(result)
            elif indicator == "macd":
                result = self._calculate_macd(result)
            elif indicator == "bollinger":
                result = self._calculate_bollinger_bands(result)
            elif indicator == "atr":
                result = self._calculate_atr(result)
            elif indicator == "obv":
                result = self._calculate_obv(result)
            elif indicator == "vwap":
                result = self._calculate_vwap(result)
            elif indicator.startswith("sma"):
                period = kwargs.get("period", 20)
                result[f"sma_{period}"] = ta_lib.sma(result["close"], length=period)
            elif indicator.startswith("ema"):
                period = kwargs.get("period", 20)
                result[f"ema_{period}"] = ta_lib.ema(result["close"], length=period)
            else:
                logger.warning(f"Unknown indicator: {indicator}")

        except Exception as e:
            logger.error(f"Error calculating {indicator}: {e}")
            raise

        return result

    def get_feature_names(self) -> list[str]:
        """
        Get list of all feature names that will be calculated.

        Returns:
            List of feature column names
        """
        features = []

        # Moving averages
        for period in self.config.ma_periods_list:
            features.append(f"sma_{period}")
        for period in self.config.ema_periods_list:
            features.append(f"ema_{period}")
        features.extend(["wma_20", "dema_20"])

        # Momentum
        features.extend(["rsi", "rsi_overbought", "rsi_oversold"])
        features.extend(["stoch_k", "stoch_d"])

        # Trend
        features.extend(["macd", "macd_signal", "macd_hist", "macd_cross_above", "macd_cross_below"])
        features.extend(["adx", "di_plus", "di_minus"])

        # Volatility
        features.extend(["bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_position"])
        features.extend(["atr", "atr_pct"])

        # Volume
        features.extend(["obv", "obv_sma_20", "obv_trend"])
        features.extend(["vwap", "price_vs_vwap"])

        # Price features
        features.extend(["returns", "log_returns", "hl_pct", "close_position"])
        features.extend(["volume_change", "volatility_20", "volume_sma_20", "volume_ratio"])
        features.extend([f"roc_{p}" for p in [5, 10, 20]])

        return features
