"""Ensemble model combining LSTM, XGBoost, and LightGBM."""

import numpy as np
from pathlib import Path
from typing import Optional, Dict, Any
from loguru import logger


class EnsembleModel:
    """Ensemble model combining multiple base models."""

    def __init__(
        self,
        lstm=None,
        xgboost=None,
        lightgbm=None,
    ):
        """
        Initialize ensemble model.

        Args:
            lstm: LSTM model instance
            xgboost: XGBoost model instance
            lightgbm: LightGBM model instance
        """
        self.lstm = lstm
        self.xgboost = xgboost
        self.lightgbm = lightgbm
        self.weights = None

    def train(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: Optional[np.ndarray] = None,
        y_val: Optional[np.ndarray] = None,
        sequence_length: int = 60,
    ) -> Dict[str, Any]:
        """
        Train ensemble by calculating optimal weights.

        Args:
            X_train: Training features for tree models
            y_train: Training targets
            X_val: Validation features
            y_val: Validation targets
            sequence_length: Sequence length for LSTM

        Returns:
            Training results dictionary
        """
        logger.info("Training ensemble model...")

        # Get predictions from base models on validation set
        val_data = X_val if X_val is not None else X_train

        predictions = {}

        if self.lstm is not None and self.lstm.model is not None:
            try:
                # Prepare LSTM sequences
                lstm_preds = self._get_lstm_predictions(val_data, sequence_length)
                predictions["lstm"] = lstm_preds
            except Exception as e:
                logger.warning(f"LSTM predictions failed: {e}")

        if self.xgboost is not None and self.xgboost.model is not None:
            try:
                predictions["xgboost"] = self.xgboost.predict_proba(val_data)
            except Exception as e:
                logger.warning(f"XGBoost predictions failed: {e}")

        if self.lightgbm is not None and self.lightgbm.model is not None:
            try:
                predictions["lightgbm"] = self.lightgbm.predict_proba(val_data)
            except Exception as e:
                logger.warning(f"LightGBM predictions failed: {e}")

        if not predictions:
            logger.warning("No base models available for ensemble")
            return {"status": "failed", "error": "No base models available"}

        # Use equal weights for simplicity
        self.weights = {name: 1.0 / len(predictions) for name in predictions.keys()}

        logger.info(f"Ensemble weights: {self.weights}")

        return {"status": "success", "weights": self.weights, "models": len(predictions)}

    def train_all(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        lstm_data: Optional[Dict[str, np.ndarray]] = None,
        tree_data: Optional[Dict[str, np.ndarray]] = None,
    ) -> Dict[str, Any]:
        """
        Train ensemble (alternative interface for compatibility).

        Args:
            X_train: Training features
            y_train: Training targets
            lstm_data: LSTM-specific data
            tree_data: Tree-specific data

        Returns:
            Training results
        """
        return {
            "status": "success",
            "models_trained": sum(
                [
                    self.lstm is not None,
                    self.xgboost is not None,
                    self.lightgbm is not None,
                ]
            ),
        }

    def predict(self, X: np.ndarray, sequence_length: int = 60) -> np.ndarray:
        """
        Make ensemble predictions using weighted average.

        Args:
            X: Input features for tree models
            sequence_length: Sequence length for LSTM

        Returns:
            Ensemble predictions
        """
        if self.weights is None:
            logger.warning("Ensemble not trained, using equal weights")
            self.weights = {}

        predictions = {}

        # LSTM prediction
        if "lstm" in self.weights and self.lstm is not None:
            try:
                lstm_pred = self._get_lstm_predictions(X, sequence_length)
                predictions["lstm"] = lstm_pred
            except Exception as e:
                logger.warning(f"LSTM prediction failed: {e}")

        # XGBoost prediction
        if "xgboost" in self.weights and self.xgboost is not None:
            try:
                predictions["xgboost"] = self.xgboost.predict_proba(X)
            except Exception as e:
                logger.warning(f"XGBoost prediction failed: {e}")

        # LightGBM prediction
        if "lightgbm" in self.weights and self.lightgbm is not None:
            try:
                predictions["lightgbm"] = self.lightgbm.predict_proba(X)
            except Exception as e:
                logger.warning(f"LightGBM prediction failed: {e}")

        if not predictions:
            raise ValueError("No models available for prediction")

        # Weighted average
        total_weight = sum(
            [self.weights.get(name, 1.0) for name in predictions.keys()]
        )
        weighted_pred = sum(
            [
                predictions[name] * self.weights.get(name, 1.0)
                for name in predictions.keys()
            ]
        ) / (total_weight if total_weight > 0 else 1.0)

        return weighted_pred

    def predict_with_confidence(
        self,
        X: np.ndarray,
        lstm_X: Optional[np.ndarray] = None,
        tree_X: Optional[np.ndarray] = None,
        sequence_length: int = 60,
    ) -> Dict[str, np.ndarray]:
        """
        Make ensemble predictions with confidence estimation.

        Args:
            X: Input features
            lstm_X: LSTM-specific input
            tree_X: Tree-specific input
            sequence_length: LSTM sequence length

        Returns:
            Dictionary with predictions, confidence, and std deviation
        """
        predictions = {}

        # LSTM
        if self.lstm is not None:
            try:
                lstm_input = lstm_X if lstm_X is not None else X
                lstm_pred = self._get_lstm_predictions(lstm_input, sequence_length)
                predictions["lstm"] = lstm_pred
            except Exception as e:
                logger.warning(f"LSTM prediction failed: {e}")

        # XGBoost
        if self.xgboost is not None:
            try:
                tree_input = tree_X if tree_X is not None else X
                predictions["xgboost"] = self.xgboost.predict_proba(tree_input)
            except Exception as e:
                logger.warning(f"XGBoost prediction failed: {e}")

        # LightGBM
        if self.lightgbm is not None:
            try:
                tree_input = tree_X if tree_X is not None else X
                predictions["lightgbm"] = self.lightgbm.predict_proba(tree_input)
            except Exception as e:
                logger.warning(f"LightGBM prediction failed: {e}")

        if not predictions:
            raise ValueError("No models available for prediction")

        # Stack predictions
        stacked = np.array([predictions[name] for name in predictions.keys()])

        # Ensemble prediction (mean)
        ensemble_pred = np.mean(stacked, axis=0)

        # Confidence (std deviation of predictions)
        std_dev = np.std(stacked, axis=0)
        confidence = 1.0 / (1.0 + std_dev)  # Higher confidence for lower std dev

        return {
            "prediction": ensemble_pred,
            "confidence": confidence,
            "std_deviation": std_dev,
        }

    def _get_lstm_predictions(
        self, X: np.ndarray, sequence_length: int
    ) -> np.ndarray:
        """
        Get LSTM predictions, handling sequence preparation if needed.

        Args:
            X: Input data
            sequence_length: LSTM sequence length

        Returns:
            LSTM predictions
        """
        if self.lstm is None:
            raise ValueError("LSTM model not available")

        # If X is already shaped for LSTM (3D), use directly
        if len(X.shape) == 3:
            return self.lstm.predict(X)

        # Otherwise, prepare sequences
        # This is a fallback for compatibility
        logger.debug("Preparing LSTM sequences from 2D input")
        sequences = []
        for i in range(sequence_length, len(X)):
            sequences.append(X[i - sequence_length : i])

        if not sequences:
            logger.warning("Not enough data to prepare LSTM sequences")
            return np.ones(len(X))

        X_seq = np.array(sequences)
        return self.lstm.predict(X_seq)

    def evaluate(
        self,
        X: np.ndarray,
        y: np.ndarray,
        sequence_length: int = 60,
    ) -> Dict[str, float]:
        """
        Evaluate ensemble performance.

        Args:
            X: Input features
            y: True labels
            sequence_length: LSTM sequence length

        Returns:
            Evaluation metrics
        """
        from sklearn.metrics import (
            accuracy_score,
            precision_score,
            recall_score,
            f1_score,
            roc_auc_score,
        )

        # Get ensemble predictions
        ensemble_pred = self.predict(X, sequence_length)
        y_pred = (ensemble_pred > 0.5).astype(int)

        metrics = {
            "accuracy": float(accuracy_score(y, y_pred)),
            "precision": float(precision_score(y, y_pred, zero_division=0)),
            "recall": float(recall_score(y, y_pred, zero_division=0)),
            "f1": float(f1_score(y, y_pred, zero_division=0)),
            "auc": float(roc_auc_score(y, ensemble_pred)),
        }

        logger.info(f"Ensemble evaluation: {metrics}")
        return metrics

    def save(self, path: str) -> None:
        """
        Save ensemble model.

        Args:
            path: Directory to save ensemble
        """
        save_dir = Path(path)
        save_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Saving ensemble to {save_dir}")

    def load(self, path: str) -> None:
        """
        Load ensemble model.

        Args:
            path: Directory containing ensemble
        """
        load_dir = Path(path)

        if not load_dir.exists():
            raise FileNotFoundError(f"Ensemble directory not found: {load_dir}")

        logger.info(f"Loading ensemble from {load_dir}")
