"""Data preprocessing for ML models."""

import pandas as pd
import numpy as np
from typing import Tuple, Optional
from sklearn.preprocessing import StandardScaler, MinMaxScaler
from loguru import logger

from ..config import get_config
from ..indicators import IndicatorCalculator


class DataPreprocessor:
    """Preprocess data for ML models."""

    def __init__(self):
        """Initialize preprocessor."""
        self.config = get_config()
        self.indicator_calculator = IndicatorCalculator()
        self.scaler: Optional[StandardScaler] = None
        self.feature_columns: Optional[list] = None

    def prepare_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Prepare features from raw OHLCV data.

        Args:
            df: DataFrame with OHLCV data

        Returns:
            DataFrame with calculated features
        """
        if df.empty:
            logger.warning("Empty DataFrame provided")
            return df

        # Calculate all technical indicators
        df_features = self.indicator_calculator.calculate_all(df)

        # Add lag features if configured
        if self.config.features.lag_periods_list:
            df_features = self._add_lag_features(df_features)

        # Add rolling statistics
        df_features = self._add_rolling_features(df_features)

        # Drop any remaining NaN
        df_features = df_features.dropna()

        logger.info(f"Prepared {len(df_features.columns)} features from {len(df_features)} rows")

        return df_features

    def _add_lag_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add lagged price features."""
        for lag in self.config.features.lag_periods_list:
            df[f"close_lag_{lag}"] = df["close"].shift(lag)
            df[f"volume_lag_{lag}"] = df["volume"].shift(lag)

        logger.debug(f"Added {len(self.config.features.lag_periods_list)} lag features")
        return df

    def _add_rolling_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add rolling statistics features."""
        # Rolling mean
        for window in [5, 10, 20]:
            df[f"close_rolling_mean_{window}"] = df["close"].rolling(window=window).mean()
            df[f"volume_rolling_mean_{window}"] = df["volume"].rolling(window=window).mean()

        # Rolling standard deviation
        for window in [5, 10, 20]:
            df[f"close_rolling_std_{window}"] = df["close"].rolling(window=window).std()

        # Rolling min/max
        for window in [10, 20]:
            df[f"close_rolling_min_{window}"] = df["close"].rolling(window=window).min()
            df[f"close_rolling_max_{window}"] = df["close"].rolling(window=window).max()

        logger.debug("Added rolling statistics features")
        return df

    def split_train_test(
        self, df: pd.DataFrame, target_col: str = "close"
    ) -> Tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
        """
        Split data into train and test sets.

        Args:
            df: DataFrame with features
            target_col: Name of target column

        Returns:
            Tuple of (X_train, X_test, y_train, y_test)
        """
        # Ensure target column exists
        if target_col not in df.columns:
            raise ValueError(f"Target column '{target_col}' not found in DataFrame")

        # Create target (next period's price)
        y = df[target_col].shift(-1)

        # Drop the last row (no target) and the target from features
        df = df[:-1]
        y = y[:-1]

        # Select feature columns (exclude OHLCV base columns)
        exclude_cols = ["open", "high", "low", "close", "volume"]
        feature_cols = [col for col in df.columns if col not in exclude_cols]

        X = df[feature_cols]

        # Store feature columns for later use
        self.feature_columns = feature_cols

        # Split based on time (not random shuffle for time series)
        split_idx = int(len(X) * self.config.training.train_test_split)

        X_train = X[:split_idx]
        X_test = X[split_idx:]
        y_train = y[:split_idx]
        y_test = y[split_idx:]

        logger.info(
            f"Split data: Train={len(X_train)} rows, Test={len(X_test)} rows"
        )

        return X_train, X_test, y_train, y_test

    def scale_features(
        self,
        X_train: pd.DataFrame,
        X_test: pd.DataFrame,
        method: str = "standard",
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Scale features using StandardScaler or MinMaxScaler.

        Args:
            X_train: Training features
            X_test: Test features
            method: Scaling method ("standard" or "minmax")

        Returns:
            Tuple of (X_train_scaled, X_test_scaled)
        """
        if method == "standard":
            self.scaler = StandardScaler()
        elif method == "minmax":
            self.scaler = MinMaxScaler()
        else:
            raise ValueError(f"Unknown scaling method: {method}")

        # Fit on training data only
        X_train_scaled = self.scaler.fit_transform(X_train)
        X_test_scaled = self.scaler.transform(X_test)

        logger.info(f"Scaled features using {method} scaling")

        return X_train_scaled, X_test_scaled

    def prepare_sequences_lstm(
        self, data: np.ndarray, sequence_length: int
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Prepare sequences for LSTM model.

        Args:
            data: Scaled feature array
            sequence_length: Number of time steps in each sequence

        Returns:
            Tuple of (X, y) where X has shape (samples, sequence_length, features)
        """
        X, y = [], []

        for i in range(sequence_length, len(data)):
            X.append(data[i - sequence_length : i])
            y.append(data[i, 0])  # Assuming first column is the target

        X = np.array(X)
        y = np.array(y)

        logger.info(f"Prepared {len(X)} LSTM sequences with length {sequence_length}")

        return X, y

    def inverse_scale(self, scaled_data: np.ndarray) -> np.ndarray:
        """
        Inverse scale predictions back to original scale.

        Args:
            scaled_data: Scaled data array

        Returns:
            Data in original scale
        """
        if self.scaler is None:
            logger.warning("Scaler not fitted. Returning data as-is.")
            return scaled_data

        return self.scaler.inverse_transform(scaled_data)

    def create_classification_target(
        self, df: pd.DataFrame, threshold: float = 0.01
    ) -> pd.Series:
        """
        Create classification target (UP/DOWN/NEUTRAL).

        Args:
            df: DataFrame with price data
            threshold: Percentage threshold for classification (default: 1%)

        Returns:
            Series with classification labels (0=DOWN, 1=NEUTRAL, 2=UP)
        """
        # Calculate returns
        returns = df["close"].pct_change().shift(-1)

        # Classify
        labels = pd.Series(index=df.index, dtype=int)
        labels[returns < -threshold] = 0  # DOWN
        labels[(returns >= -threshold) & (returns <= threshold)] = 1  # NEUTRAL
        labels[returns > threshold] = 2  # UP

        # Drop last row (no target)
        labels = labels[:-1]

        logger.info(
            f"Created classification target: "
            f"DOWN={sum(labels==0)}, NEUTRAL={sum(labels==1)}, UP={sum(labels==2)}"
        )

        return labels

    def handle_missing_values(
        self, df: pd.DataFrame, method: str = "drop"
    ) -> pd.DataFrame:
        """
        Handle missing values in DataFrame.

        Args:
            df: DataFrame with potential missing values
            method: Method to handle missing values ("drop", "ffill", "bfill", "interpolate")

        Returns:
            DataFrame with missing values handled
        """
        if method == "drop":
            df = df.dropna()
        elif method == "ffill":
            df = df.fillna(method="ffill")
        elif method == "bfill":
            df = df.fillna(method="bfill")
        elif method == "interpolate":
            df = df.interpolate(method="linear")
        else:
            raise ValueError(f"Unknown method: {method}")

        logger.info(f"Handled missing values using method: {method}")

        return df

    def get_feature_importance_names(self) -> list:
        """
        Get list of feature names for feature importance analysis.

        Returns:
            List of feature names
        """
        if self.feature_columns is None:
            logger.warning("Feature columns not set. Run split_train_test first.")
            return []

        return self.feature_columns
