"""XGBoost model for classification."""

import pickle
import numpy as np
from pathlib import Path
from typing import Optional, Dict, Any
from loguru import logger

try:
    import xgboost as xgb
    from xgboost import XGBClassifier
except ImportError:
    logger.error("XGBoost not installed. Install with: pip install xgboost")
    XGBClassifier = None


class XGBoostModel:
    """XGBoost classifier for trend prediction."""

    def __init__(self):
        """Initialize XGBoost model."""
        self.model = None
        self.feature_importances = None

    def build_model(self, **kwargs) -> None:
        """
        Build XGBoost model.

        Args:
            **kwargs: Parameters for XGBClassifier
        """
        if XGBClassifier is None:
            raise RuntimeError("XGBoost is not installed")

        # Default parameters
        params = {
            "n_estimators": 200,
            "max_depth": 6,
            "learning_rate": 0.05,
            "subsample": 0.8,
            "colsample_bytree": 0.8,
            "eval_metric": "logloss",
            "random_state": 42,
            "verbosity": 0,
        }

        # Update with provided kwargs
        params.update(kwargs)

        logger.info(f"Building XGBoost model with params: {params}")
        self.model = XGBClassifier(**params)

    def train(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: Optional[np.ndarray] = None,
        y_val: Optional[np.ndarray] = None,
        verbose: bool = True,
    ) -> Dict[str, Any]:
        """
        Train XGBoost model.

        Args:
            X_train: Training features (2D array)
            y_train: Training targets
            X_val: Validation features
            y_val: Validation targets
            verbose: Print progress

        Returns:
            Training results dictionary
        """
        if self.model is None:
            self.build_model()

        logger.info(f"Training XGBoost with {len(X_train)} samples")

        # Prepare eval_set if validation data provided
        eval_set = None
        if X_val is not None and y_val is not None:
            eval_set = [(X_train, y_train), (X_val, y_val)]

        # Train model
        self.model.fit(
            X_train,
            y_train,
            eval_set=eval_set,
            verbose=verbose,
        )

        self.feature_importances = self.model.feature_importances_

        logger.info("XGBoost training completed")

        return {
            "status": "success",
            "n_estimators": self.model.n_estimators,
            "best_iteration": getattr(self.model, "best_iteration", None),
        }

    def predict(self, X: np.ndarray) -> np.ndarray:
        """
        Make predictions.

        Args:
            X: Input features (2D array)

        Returns:
            Predictions (binary class predictions)
        """
        if self.model is None:
            raise ValueError("Model not trained")

        return self.model.predict(X)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """
        Get prediction probabilities.

        Args:
            X: Input features

        Returns:
            Probability of positive class
        """
        if self.model is None:
            raise ValueError("Model not trained")

        return self.model.predict_proba(X)[:, 1]

    def evaluate(self, X: np.ndarray, y: np.ndarray) -> Dict[str, float]:
        """
        Evaluate model performance.

        Args:
            X: Input features
            y: True labels

        Returns:
            Dictionary with evaluation metrics
        """
        if self.model is None:
            raise ValueError("Model not trained")

        from sklearn.metrics import (
            accuracy_score,
            precision_score,
            recall_score,
            f1_score,
            roc_auc_score,
        )

        y_pred = self.predict(X)
        y_pred_proba = self.predict_proba(X)

        metrics = {
            "accuracy": float(accuracy_score(y, y_pred)),
            "precision": float(precision_score(y, y_pred, zero_division=0)),
            "recall": float(recall_score(y, y_pred, zero_division=0)),
            "f1": float(f1_score(y, y_pred, zero_division=0)),
            "auc": float(roc_auc_score(y, y_pred_proba)),
        }

        logger.info(f"XGBoost evaluation: {metrics}")
        return metrics

    def get_feature_importance(self, top_n: int = 10) -> Dict[int, float]:
        """
        Get top feature importances.

        Args:
            top_n: Number of top features to return

        Returns:
            Dictionary mapping feature index to importance
        """
        if self.feature_importances is None:
            logger.warning("Feature importances not available")
            return {}

        importances = self.feature_importances
        top_indices = np.argsort(importances)[-top_n:][::-1]

        return {int(idx): float(importances[idx]) for idx in top_indices}

    def save(self, path: str) -> None:
        """
        Save trained model.

        Args:
            path: Path to save model (e.g., 'models/xgboost_BTC-USD.pkl')
        """
        if self.model is None:
            raise ValueError("No model to save")

        save_path = Path(path)
        save_path.parent.mkdir(parents=True, exist_ok=True)

        with open(save_path, "wb") as f:
            pickle.dump(self.model, f)

        logger.info(f"XGBoost model saved to {save_path}")

    def load(self, path: str) -> None:
        """
        Load pre-trained model.

        Args:
            path: Path to model file
        """
        load_path = Path(path)

        if not load_path.exists():
            raise FileNotFoundError(f"Model file not found: {load_path}")

        with open(load_path, "rb") as f:
            self.model = pickle.load(f)

        logger.info(f"XGBoost model loaded from {load_path}")
