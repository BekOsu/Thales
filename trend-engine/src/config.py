"""Configuration module for Trend Engine."""

from typing import List, Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LSTMConfig(BaseSettings):
    """LSTM model configuration."""

    enabled: bool = Field(default=True, alias="LSTM_ENABLED")
    sequence_length: int = Field(default=60, alias="LSTM_SEQUENCE_LENGTH")
    batch_size: int = Field(default=32, alias="LSTM_BATCH_SIZE")
    epochs: int = Field(default=50, alias="LSTM_EPOCHS")
    learning_rate: float = Field(default=0.001, alias="LSTM_LEARNING_RATE")
    hidden_units: str = Field(default="128,64,32", alias="LSTM_HIDDEN_UNITS")
    dropout: float = Field(default=0.2, alias="LSTM_DROPOUT")

    @property
    def hidden_units_list(self) -> List[int]:
        """Convert hidden_units string to list of integers."""
        return [int(x.strip()) for x in self.hidden_units.split(",")]


class XGBoostConfig(BaseSettings):
    """XGBoost model configuration."""

    enabled: bool = Field(default=True, alias="XGBOOST_ENABLED")
    max_depth: int = Field(default=6, alias="XGBOOST_MAX_DEPTH")
    learning_rate: float = Field(default=0.1, alias="XGBOOST_LEARNING_RATE")
    n_estimators: int = Field(default=100, alias="XGBOOST_N_ESTIMATORS")
    min_child_weight: int = Field(default=1, alias="XGBOOST_MIN_CHILD_WEIGHT")
    subsample: float = Field(default=0.8, alias="XGBOOST_SUBSAMPLE")
    colsample_bytree: float = Field(default=0.8, alias="XGBOOST_COLSAMPLE_BYTREE")


class LightGBMConfig(BaseSettings):
    """LightGBM model configuration."""

    enabled: bool = Field(default=True, alias="LIGHTGBM_ENABLED")
    num_leaves: int = Field(default=31, alias="LIGHTGBM_NUM_LEAVES")
    learning_rate: float = Field(default=0.05, alias="LIGHTGBM_LEARNING_RATE")
    n_estimators: int = Field(default=100, alias="LIGHTGBM_N_ESTIMATORS")
    min_child_samples: int = Field(default=20, alias="LIGHTGBM_MIN_CHILD_SAMPLES")


class IndicatorsConfig(BaseSettings):
    """Technical indicators configuration."""

    ma_periods: str = Field(default="9,20,50,100,200", alias="MA_PERIODS")
    ema_periods: str = Field(default="12,26", alias="EMA_PERIODS")
    rsi_period: int = Field(default=14, alias="RSI_PERIOD")
    rsi_overbought: int = Field(default=70, alias="RSI_OVERBOUGHT")
    rsi_oversold: int = Field(default=30, alias="RSI_OVERSOLD")
    macd_fast: int = Field(default=12, alias="MACD_FAST")
    macd_slow: int = Field(default=26, alias="MACD_SLOW")
    macd_signal: int = Field(default=9, alias="MACD_SIGNAL")
    bb_period: int = Field(default=20, alias="BB_PERIOD")
    bb_std_dev: float = Field(default=2.0, alias="BB_STD_DEV")
    atr_period: int = Field(default=14, alias="ATR_PERIOD")

    @property
    def ma_periods_list(self) -> List[int]:
        """Convert MA periods string to list of integers."""
        return [int(x.strip()) for x in self.ma_periods.split(",")]

    @property
    def ema_periods_list(self) -> List[int]:
        """Convert EMA periods string to list of integers."""
        return [int(x.strip()) for x in self.ema_periods.split(",")]


class DataConfig(BaseSettings):
    """Data configuration."""

    history_days: int = Field(default=90, alias="HISTORY_DAYS")
    min_data_points: int = Field(default=100, alias="MIN_DATA_POINTS")
    symbols: str = Field(
        default="BTC/USDT,ETH/USDT,BNB/USDT", alias="SYMBOLS"
    )
    exchanges: str = Field(default="binance,coinbase", alias="EXCHANGES")
    timeframes: str = Field(default="1m,5m,15m,1h,4h,1d", alias="TIMEFRAMES")
    default_timeframe: str = Field(default="1h", alias="DEFAULT_TIMEFRAME")

    @property
    def symbols_list(self) -> List[str]:
        """Convert symbols string to list."""
        return [x.strip() for x in self.symbols.split(",")]

    @property
    def exchanges_list(self) -> List[str]:
        """Convert exchanges string to list."""
        return [x.strip() for x in self.exchanges.split(",")]

    @property
    def timeframes_list(self) -> List[str]:
        """Convert timeframes string to list."""
        return [x.strip() for x in self.timeframes.split(",")]


class PredictionConfig(BaseSettings):
    """Prediction configuration."""

    short_term: int = Field(default=1, alias="PREDICT_SHORT_TERM")
    medium_term: int = Field(default=6, alias="PREDICT_MEDIUM_TERM")
    long_term: int = Field(default=24, alias="PREDICT_LONG_TERM")
    confidence_threshold: float = Field(default=0.65, alias="CONFIDENCE_THRESHOLD")
    min_expected_return: float = Field(default=0.005, alias="MIN_EXPECTED_RETURN")


class TrainingConfig(BaseSettings):
    """Model training configuration."""

    auto_retrain: bool = Field(default=True, alias="AUTO_RETRAIN")
    retrain_interval_hours: int = Field(default=24, alias="RETRAIN_INTERVAL_HOURS")
    retrain_min_new_data: int = Field(default=1000, alias="RETRAIN_MIN_NEW_DATA")
    train_test_split: float = Field(default=0.8, alias="TRAIN_TEST_SPLIT")
    validation_split: float = Field(default=0.1, alias="VALIDATION_SPLIT")
    model_save_dir: str = Field(default="/app/models", alias="MODEL_SAVE_DIR")


class FeatureConfig(BaseSettings):
    """Feature engineering configuration."""

    include_returns: bool = Field(default=True, alias="INCLUDE_RETURNS")
    include_log_returns: bool = Field(default=True, alias="INCLUDE_LOG_RETURNS")
    include_volatility: bool = Field(default=True, alias="INCLUDE_VOLATILITY")
    volatility_window: int = Field(default=20, alias="VOLATILITY_WINDOW")
    lag_periods: str = Field(default="1,2,3,5,10,20", alias="LAG_PERIODS")

    @property
    def lag_periods_list(self) -> List[int]:
        """Convert lag periods string to list of integers."""
        return [int(x.strip()) for x in self.lag_periods.split(",")]


class Config(BaseSettings):
    """Main configuration class."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Service configuration
    service_name: str = Field(default="trend-engine", alias="SERVICE_NAME")
    service_port: int = Field(default=50051, alias="SERVICE_PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Database configuration
    database_url: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/unifyai",
        alias="DATABASE_URL",
    )

    # Redis configuration
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")

    # gRPC configuration
    grpc_server_port: int = Field(default=50051, alias="GRPC_SERVER_PORT")
    grpc_max_workers: int = Field(default=10, alias="GRPC_MAX_WORKERS")

    # Performance
    cache_predictions: bool = Field(default=True, alias="CACHE_PREDICTIONS")
    cache_ttl_seconds: int = Field(default=300, alias="CACHE_TTL_SECONDS")
    max_parallel_predictions: int = Field(default=4, alias="MAX_PARALLEL_PREDICTIONS")
    use_gpu: bool = Field(default=False, alias="USE_GPU")

    # Monitoring
    prometheus_enabled: bool = Field(default=True, alias="PROMETHEUS_ENABLED")
    prometheus_port: int = Field(default=8085, alias="PROMETHEUS_PORT")
    track_prediction_accuracy: bool = Field(
        default=True, alias="TRACK_PREDICTION_ACCURACY"
    )

    # Testing
    test_mode: bool = Field(default=False, alias="TEST_MODE")
    mock_predictions: bool = Field(default=False, alias="MOCK_PREDICTIONS")
    debug_mode: bool = Field(default=False, alias="DEBUG_MODE")

    # Sub-configurations
    lstm: LSTMConfig = Field(default_factory=LSTMConfig)
    xgboost: XGBoostConfig = Field(default_factory=XGBoostConfig)
    lightgbm: LightGBMConfig = Field(default_factory=LightGBMConfig)
    indicators: IndicatorsConfig = Field(default_factory=IndicatorsConfig)
    data: DataConfig = Field(default_factory=DataConfig)
    prediction: PredictionConfig = Field(default_factory=PredictionConfig)
    training: TrainingConfig = Field(default_factory=TrainingConfig)
    features: FeatureConfig = Field(default_factory=FeatureConfig)


# Singleton instance
_config: Optional[Config] = None


def get_config() -> Config:
    """Get configuration singleton instance."""
    global _config
    if _config is None:
        _config = Config()
    return _config


def reload_config() -> Config:
    """Reload configuration from environment."""
    global _config
    _config = Config()
    return _config
