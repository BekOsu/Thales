"""Model training orchestrator."""

import pandas as pd
import numpy as np
from typing import Dict, Any, Optional, Tuple
from pathlib import Path
from loguru import logger

from ..config import get_config
from ..data.preprocessor import DataPreprocessor
from ..models import LSTMModel, XGBoostModel, LightGBMModel, EnsembleModel


class ModelTrainer:
    """Orchestrates training of all ML models."""

    def __init__(self):
        """Initialize model trainer."""
        self.config = get_config()
        self.preprocessor = DataPreprocessor()
        
        # Initialize models
        self.models = {
            'lstm': LSTMModel(),
            'xgboost': XGBoostModel(),
            'lightgbm': LightGBMModel(),
        }
        
        self.ensemble = EnsembleModel(self.models)
        self.training_results: Dict[str, Any] = {}

    def prepare_data(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
        """
        Prepare data for training.

        Args:
            df: Raw OHLCV data

        Returns:
            Tuple of (X_train, X_test, y_train, y_test)
        """
        logger.info("Preparing data for training...")
        
        # Calculate features
        df_features = self.preprocessor.prepare_features(df)
        
        # Handle missing values
        df_features = self.preprocessor.handle_missing_values(df_features, method="drop")
        
        # Split into train/test
        X_train, X_test, y_train, y_test = self.preprocessor.split_train_test(
            df_features, target_col="close"
        )
        
        logger.info(f"Data prepared: {len(X_train)} train samples, {len(X_test)} test samples")
        
        return X_train, X_test, y_train, y_test

    def train_individual_models(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: Optional[pd.DataFrame] = None,
        y_val: Optional[pd.Series] = None,
    ) -> Dict[str, Any]:
        """
        Train individual models.

        Args:
            X_train: Training features
            y_train: Training targets
            X_val: Validation features
            y_val: Validation targets

        Returns:
            Training results for all models
        """
        results = {}
        
        # Train tree-based models
        for name in ['xgboost', 'lightgbm']:
            if not getattr(self.config, name).enabled:
                logger.info(f"{name} model disabled, skipping...")
                continue
                
            logger.info(f"Training {name} model...")
            try:
                model_results = self.models[name].train(X_train, y_train, X_val, y_val)
                results[name] = model_results
                logger.info(f"{name} training completed successfully")
            except Exception as e:
                logger.error(f"Error training {name}: {e}")
                results[name] = {'error': str(e)}

        # Train LSTM model
        if self.config.lstm.enabled:
            logger.info("Training LSTM model...")
            try:
                # Scale features for LSTM
                X_train_scaled, X_val_scaled = self.preprocessor.scale_features(
                    X_train, X_val if X_val is not None else X_train
                )
                
                # Create sequences
                sequence_length = self.config.lstm.sequence_length
                X_train_seq, y_train_seq = self.preprocessor.prepare_sequences_lstm(
                    X_train_scaled, sequence_length
                )
                
                if X_val is not None:
                    X_val_seq, y_val_seq = self.preprocessor.prepare_sequences_lstm(
                        X_val_scaled, sequence_length
                    )
                else:
                    X_val_seq, y_val_seq = None, None

                # Train LSTM
                lstm_results = self.models['lstm'].train(
                    X_train_seq, y_train_seq, X_val_seq, y_val_seq
                )
                results['lstm'] = lstm_results
                logger.info("LSTM training completed successfully")
                
            except Exception as e:
                logger.error(f"Error training LSTM: {e}")
                results['lstm'] = {'error': str(e)}
        else:
            logger.info("LSTM model disabled, skipping...")

        return results

    def train_ensemble(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: Optional[pd.DataFrame] = None,
        y_val: Optional[pd.Series] = None,
    ) -> Dict[str, Any]:
        """
        Train ensemble model.

        Args:
            X_train: Training features
            y_train: Training targets
            X_val: Validation features
            y_val: Validation targets

        Returns:
            Ensemble training results
        """
        if not self.config.ensemble.enabled:
            logger.info("Ensemble model disabled, skipping...")
            return {}

        logger.info("Training ensemble model...")
        
        try:
            sequence_length = self.config.lstm.sequence_length
            ensemble_results = self.ensemble.train(
                X_train, y_train, X_val, y_val, sequence_length
            )
            logger.info("Ensemble training completed successfully")
            return ensemble_results
            
        except Exception as e:
            logger.error(f"Error training ensemble: {e}")
            return {'error': str(e)}

    def train_all(self, df: pd.DataFrame) -> Dict[str, Any]:
        """
        Train all models on the provided data.

        Args:
            df: Raw OHLCV data

        Returns:
            Complete training results
        """
        logger.info("Starting complete model training pipeline...")
        
        # Prepare data
        X_train, X_test, y_train, y_test = self.prepare_data(df)
        
        # Create validation split from training data
        val_split = self.config.training.validation_split
        if val_split > 0:
            split_idx = int(len(X_train) * (1 - val_split))
            X_val = X_train[split_idx:]
            y_val = y_train[split_idx:]
            X_train = X_train[:split_idx]
            y_train = y_train[:split_idx]
        else:
            X_val, y_val = None, None

        # Train individual models
        individual_results = self.train_individual_models(X_train, y_train, X_val, y_val)
        
        # Train ensemble
        ensemble_results = self.train_ensemble(X_train, y_train, X_val, y_val)
        
        # Evaluate all models
        evaluation_results = self.evaluate_all(X_test, y_test)
        
        # Compile results
        self.training_results = {
            'individual_training': individual_results,
            'ensemble_training': ensemble_results,
            'evaluation': evaluation_results,
            'data_info': {
                'train_samples': len(X_train),
                'val_samples': len(X_val) if X_val is not None else 0,
                'test_samples': len(X_test),
                'features': len(X_train.columns),
            }
        }
        
        # Save models if configured
        if self.config.training.save_models:
            self.save_all_models()
        
        logger.info("Complete training pipeline finished")
        return self.training_results

    def evaluate_all(self, X_test: pd.DataFrame, y_test: pd.Series) -> Dict[str, Any]:
        """
        Evaluate all trained models.

        Args:
            X_test: Test features
            y_test: Test targets

        Returns:
            Evaluation results for all models
        """
        logger.info("Evaluating all models...")
        
        results = {'individual': {}, 'ensemble': {}}
        
        # Evaluate individual models
        for name, model in self.models.items():
            if not hasattr(model, 'model') or model.model is None:
                logger.warning(f"{name} model not trained, skipping evaluation")
                continue
                
            try:
                if name == 'lstm':
                    # Prepare sequences for LSTM evaluation
                    X_test_scaled, _ = self.preprocessor.scale_features(X_test, X_test)
                    sequence_length = self.config.lstm.sequence_length
                    X_test_seq, y_test_seq = self.preprocessor.prepare_sequences_lstm(
                        X_test_scaled, sequence_length
                    )
                    metrics = model.evaluate(X_test_seq, y_test_seq)
                else:
                    metrics = model.evaluate(X_test, y_test)
                
                results['individual'][name] = metrics
                
            except Exception as e:
                logger.error(f"Error evaluating {name}: {e}")
                results['individual'][name] = {'error': str(e)}

        # Evaluate ensemble
        if self.config.ensemble.enabled and self.ensemble.is_trained:
            try:
                sequence_length = self.config.lstm.sequence_length
                ensemble_metrics = self.ensemble.evaluate(X_test, y_test, sequence_length)
                results['ensemble'] = ensemble_metrics
                
            except Exception as e:
                logger.error(f"Error evaluating ensemble: {e}")
                results['ensemble'] = {'error': str(e)}

        return results

    def save_all_models(self):
        """Save all trained models."""
        save_dir = Path(self.config.training.model_save_dir)
        save_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"Saving models to {save_dir}")
        
        # Save individual models
        for name, model in self.models.items():
            if hasattr(model, 'model') and model.model is not None:
                try:
                    model_path = save_dir / f"{name}_model.joblib"
                    model.save(str(model_path))
                except Exception as e:
                    logger.error(f"Error saving {name} model: {e}")

        # Save ensemble
        if self.config.ensemble.enabled and self.ensemble.is_trained:
            try:
                ensemble_dir = save_dir / "ensemble"
                self.ensemble.save(str(ensemble_dir))
            except Exception as e:
                logger.error(f"Error saving ensemble model: {e}")

        # Save training results
        try:
            import joblib
            results_path = save_dir / "training_results.joblib"
            joblib.dump(self.training_results, results_path)
            logger.info("Training results saved")
        except Exception as e:
            logger.error(f"Error saving training results: {e}")

    def load_all_models(self):
        """Load all saved models."""
        save_dir = Path(self.config.training.model_save_dir)
        
        if not save_dir.exists():
            logger.warning(f"Model directory {save_dir} does not exist")
            return

        logger.info(f"Loading models from {save_dir}")
        
        # Load individual models
        for name, model in self.models.items():
            model_path = save_dir / f"{name}_model.joblib"
            if model_path.exists():
                try:
                    model.load(str(model_path))
                    logger.info(f"Loaded {name} model")
                except Exception as e:
                    logger.error(f"Error loading {name} model: {e}")

        # Load ensemble
        ensemble_dir = save_dir / "ensemble"
        if ensemble_dir.exists():
            try:
                self.ensemble.load(str(ensemble_dir))
                logger.info("Loaded ensemble model")
            except Exception as e:
                logger.error(f"Error loading ensemble model: {e}")

        # Load training results
        results_path = save_dir / "training_results.joblib"
        if results_path.exists():
            try:
                import joblib
                self.training_results = joblib.load(results_path)
                logger.info("Loaded training results")
            except Exception as e:
                logger.error(f"Error loading training results: {e}")

    def get_best_model(self) -> Tuple[str, Any]:
        """
        Get the best performing model based on validation metrics.

        Returns:
            Tuple of (model_name, model_instance)
        """
        if not self.training_results or 'evaluation' not in self.training_results:
            logger.warning("No evaluation results available")
            return 'ensemble', self.ensemble

        eval_results = self.training_results['evaluation']
        
        # Compare RMSE scores
        best_score = float('inf')
        best_model_name = 'ensemble'
        
        # Check individual models
        for name, metrics in eval_results.get('individual', {}).items():
            if 'rmse' in metrics:
                if metrics['rmse'] < best_score:
                    best_score = metrics['rmse']
                    best_model_name = name

        # Check ensemble
        ensemble_metrics = eval_results.get('ensemble', {})
        if 'rmse' in ensemble_metrics:
            if ensemble_metrics['rmse'] < best_score:
                best_score = ensemble_metrics['rmse']
                best_model_name = 'ensemble'

        if best_model_name == 'ensemble':
            return best_model_name, self.ensemble
        else:
            return best_model_name, self.models[best_model_name]

    def predict(self, X: pd.DataFrame, model_name: Optional[str] = None) -> np.ndarray:
        """
        Make predictions using specified model or best model.

        Args:
            X: Input features
            model_name: Name of model to use (None for best model)

        Returns:
            Predictions
        """
        if model_name is None:
            model_name, model = self.get_best_model()
        else:
            if model_name == 'ensemble':
                model = self.ensemble
            else:
                model = self.models.get(model_name)
                if model is None:
                    raise ValueError(f"Unknown model: {model_name}")

        logger.info(f"Making predictions with {model_name} model")
        
        if model_name == 'ensemble':
            sequence_length = self.config.lstm.sequence_length
            return model.predict(X, sequence_length)
        elif model_name == 'lstm':
            # Prepare sequences for LSTM
            X_scaled, _ = self.preprocessor.scale_features(X, X)
            sequence_length = self.config.lstm.sequence_length
            X_seq, _ = self.preprocessor.prepare_sequences_lstm(X_scaled, sequence_length)
            return model.predict(X_seq)
        else:
            return model.predict(X)
