"""Configuration module for Backtesting Engine."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings."""

    service_name: str = "backtesting-engine"
    port: int = Field(default=8082, alias="PORT")
    host: str = Field(default="0.0.0.0", alias="HOST")
    database_url: str = Field(
        default="postgresql://thales:thales@timescaledb:5432/thales",
        alias="DATABASE_URL"
    )
    redis_url: str = Field(
        default="redis://redis:6379/0",
        alias="REDIS_URL"
    )
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore"
    )


def get_settings() -> Settings:
    """Get application settings."""
    return Settings()
