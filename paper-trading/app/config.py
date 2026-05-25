"""Configuration module for Paper Trading Graduation Service."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings."""

    service_name: str = "paper-trading"
    port: int = Field(default=8083, alias="PORT")
    host: str = Field(default="0.0.0.0", alias="HOST")
    database_url: str = Field(
        default="postgresql://thales:thales@timescaledb:5432/thales?sslmode=disable",
        alias="DATABASE_URL"
    )
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    evaluation_interval_hours: int = Field(default=6, alias="EVALUATION_INTERVAL_HOURS")

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore"
    )


def get_settings() -> Settings:
    """Get application settings."""
    return Settings()
