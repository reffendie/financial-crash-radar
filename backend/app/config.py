"""Application settings, loaded from environment variables or a .env file."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Data
    data_source: Literal["live", "demo"] = Field(
        default="live",
        description="'live' = FRED + Yahoo Finance; 'demo' = synthetic data, no keys needed.",
    )
    fred_api_key: str | None = Field(default=None, description="Free key from fred.stlouisfed.org")
    history_start: date = date(1990, 1, 1)
    http_timeout_seconds: float = 30.0
    # ALFRED full-archive queries are slow server-side (up to ~1 minute for NFCI)
    alfred_timeout_seconds: float = 120.0

    # Storage
    database_url: str = "sqlite:///./data/crash_radar.db"

    # Risk engine
    alert_threshold: float = Field(default=50.0, ge=0, le=100)
    min_coverage: float = Field(default=0.5, ge=0, le=1)

    # Scheduler (daily run after the US close, once FRED has updated)
    scheduler_enabled: bool = True
    schedule_hour: int = Field(default=18, ge=0, le=23)
    schedule_minute: int = Field(default=30, ge=0, le=59)
    schedule_timezone: str = "America/New_York"
    run_on_startup_if_empty: bool = True
    # Prefetch the Inflation & Fed page's FRED/futures data at startup (live mode only)
    warm_fed_on_startup: bool = True

    # API
    cors_origins: list[str] = ["http://localhost:5173"]
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
