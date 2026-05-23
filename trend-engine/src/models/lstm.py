"""LSTM model for time series prediction."""

import numpy as np
from pathlib import Path
from typing import Optional, Dict, Any, Tuple
from loguru import logger

try:
    from tensorflow.keras.models import Sequential, load_model
    from tensorflow.keras.layers import LSTM, Dropout, Dense
    from tensorflow.keras.callbacks import EarlyStopping
    from tensorflow.keras.optimizers import Adam
except ImportError:
    logger.error("TensorFlow not installed. Install with: pip install tensorflow keras")
    Sequential = None


class LSTMModel:
    """LSTM neural network for time series prediction."""

    def __init__(self):
        """Initialize LSTM model."""
        self.model = None
        self.history = None

    def build_model(
        self,
        input_shape: Tuple[int, int],
        units: list = None,
        dropout: float = 0.2,
    ) -> None:
        """
        Build LSTM model architecture.

        Args:
            input_shape: Tuple of (sequence_length, n_features)
            units: List of LSTM units per layer
            dropout: Dropout rate
        """
        if Sequential is None:
            raise RuntimeError("TensorFlow is not installed")

        if units is None:
            units = [64, 32]

        logger.info(f"Building LSTM model with input shape {input_shape}")

        self.model = Sequential()

        # First LSTM layer with return sequences
        self.model.add(LSTM(units[0], return_sequences=True, input_shape=input_shape))
        self.model.add(Dropout(dropout))

        # Second LSTM layer
        if len(units) > 1:
            self.model.add(LSTM(units[1], return_sequences=False))
            self.model.add(Dropout(dropout))

        # Dense layers
        self.model.add(Dense(16, activation="relu"))
        self.model.add(Dropout(dropout))

        # Output layer (binary classification)
        self.model.add(Dense(1, activation="sigmoid"))

        # Compile model
        optimizer = Adam(learning_rate=0.001)
        self.model.compile(
            optimizer=optimizer,
            loss="binary_crossentropy",
            metrics=["accuracy", "AUC"],
        )

        logger.info("LSTM model built successfully")

    def train(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: Optional[np.ndarray] = None,
        y_val: Optional[np.ndarray] = None,
        epochs: int = 30,
        batch_size: int = 32,
        verbose: int = 1,
    ) -> Dict[str, Any]:
        """
        Train LSTM model.

        Args:
            X_train: Training sequences of shape (samples, lookback, features)
            y_train: Training targets
            X_val: Validation sequences
            y_val: Validation targets
            epochs: Number of training epochs
            batch_size: Batch size
            verbose: Verbosity level

        Returns:
            Training history dictionary
        """
        if self.model is None:
            raise ValueError("Model not built. Call build_model first.")

        logger.info(f"Training LSTM model for {epochs} epochs")

        # Early stopping callback
        early_stop = EarlyStopping(
            monitor="val_loss" if X_val is not None else "loss",
            patience=5,
            restore_best_weights=True,
        )

        # Train model
        self.history = self.model.fit(
            X_train,
            y_train,
            validation_data=(X_val, y_val) if X_val is not None else None,
            epochs=epochs,
            batch_size=batch_size,
            callbacks=[early_stop],
            verbose=verbose,
        )

        logger.info("LSTM training completed")
        return self.history.history

    def predict(self, X: np.ndarray) -> np.ndarray:
        """
        Make predictions.

        Args:
            X: Input sequences of shape (samples, lookback, features)

        Returns:
            Predictions (shape: (samples,))
        """
        if self.model is None:
            raise ValueError("Model not trained. Train the model first.")

        predictions = self.model.predict(X, verbose=0)
        return predictions.flatten()

    def evaluate(self, X: np.ndarray, y: np.ndarray) -> Dict[str, float]:
        """
        Evaluate model performance.

        Args:
            X: Input sequences
            y: True labels

        Returns:
            Dictionary with evaluation metrics
        """
        if self.model is None:
            raise ValueError("Model not trained")

        loss, accuracy, auc = self.model.evaluate(X, y, verbose=0)

        # Calculate predictions for additional metrics
        predictions = self.predict(X)
        from sklearn.metrics import precision_score, recall_score, f1_score

        y_pred = (predictions > 0.5).astype(int)

        metrics = {
            "loss": float(loss),
            "accuracy": float(accuracy),
            "auc": float(auc),
            "precision": float(precision_score(y, y_pred, zero_division=0)),
            "recall": float(recall_score(y, y_pred, zero_division=0)),
            "f1": float(f1_score(y, y_pred, zero_division=0)),
        }

        logger.info(f"LSTM evaluation: {metrics}")
        return metrics

    def save(self, path: str) -> None:
        """
        Save trained model.

        Args:
            path: Path to save model (e.g., 'models/lstm_BTC-USD.h5')
        """
        if self.model is None:
            raise ValueError("No model to save")

        save_path = Path(path)
        save_path.parent.mkdir(parents=True, exist_ok=True)

        # Use .keras format if path ends with .h5, TensorFlow will handle it
        self.model.save(str(save_path))
        logger.info(f"LSTM model saved to {save_path}")

    def load(self, path: str) -> None:
        """
        Load pre-trained model.

        Args:
            path: Path to model file
        """
        load_path = Path(path)

        if not load_path.exists():
            raise FileNotFoundError(f"Model file not found: {load_path}")

        self.model = load_model(str(load_path))
        logger.info(f"LSTM model loaded from {load_path}")
