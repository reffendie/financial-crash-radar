"""API response models."""

from __future__ import annotations

from datetime import UTC, date, datetime

from pydantic import BaseModel, field_validator


class IndicatorReading(BaseModel):
    key: str
    name: str
    group: str
    weight: float
    unit: str
    description: str
    score: float | None
    value: float | None


class RiskLatest(BaseModel):
    date: date
    score: float | None
    band: str | None
    coverage: float
    trigger_score: float | None
    fragility_score: float | None
    spx: float | None
    change_1m: float | None
    alert_threshold: float
    data_source: str
    indicators: list[IndicatorReading]


class HistoryPoint(BaseModel):
    date: date
    score: float | None
    spx: float | None


class RunStatus(BaseModel):
    id: int
    status: str
    trigger: str
    data_source: str
    started_at: datetime
    finished_at: datetime | None
    rows_written: int
    error: str | None

    @field_validator("started_at", "finished_at")
    @classmethod
    def _assume_utc(cls, v: datetime | None) -> datetime | None:
        # Timestamps are stored as naive UTC (SQLite has no tz support).
        return v.replace(tzinfo=UTC) if v is not None and v.tzinfo is None else v


class Status(BaseModel):
    running: bool
    data_source: str
    scheduler_enabled: bool
    next_scheduled_run: datetime | None
    last_run: RunStatus | None
