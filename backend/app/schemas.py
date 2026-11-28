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


class PreviewInput(BaseModel):
    key: str
    value: float | None
    as_of: datetime | None
    live: bool  # False = held at the last close (no quote newer than the close)


class PreviewIndicator(BaseModel):
    key: str
    score: float | None
    base_score: float | None


class RiskPreview(BaseModel):
    """Score if the market closed at current futures levels. Not a forecast."""

    available: bool
    reason: str | None
    base_date: date | None  # the last close the preview starts from
    base_as_of: datetime | None  # when that S&P 500 value was observed
    base_is_close: bool  # False = an intraday price from a mid-session refresh
    score: float | None
    band: str | None
    trigger_score: float | None
    fragility_score: float | None
    base_score: float | None
    spx: float | None
    spx_change_pct: float | None  # E-mini move since the last cash close
    es_price: float | None
    es_as_of: datetime | None
    inputs: list[PreviewInput]
    indicators: list[PreviewIndicator]


class IndicatorChange(BaseModel):
    key: str
    name: str
    group: str
    unit: str
    value_then: float | None
    value_now: float | None
    score_then: float | None
    score_now: float | None
    contribution: float  # points this indicator added to (+) or removed from (-) the score


class RiskChanges(BaseModel):
    """What moved the composite score between two stored trading days."""

    date_then: date
    date_now: date
    score_then: float | None
    score_now: float | None
    change: float | None
    trigger_then: float | None
    trigger_now: float | None
    fragility_then: float | None
    fragility_now: float | None
    spx_then: float | None
    spx_now: float | None
    indicators: list[IndicatorChange]  # sorted by size of contribution, largest first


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


# --- Inflation & Fed dashboard -----------------------------------------------------------


class InflationMeasure(BaseModel):
    key: str
    label: str
    period: date  # month the latest reading refers to
    yoy: float | None  # % change over 12 months
    yoy_prev: float | None  # the same, one month earlier
    annualised_3m: float | None  # last 3 months, annualised (None if not computable)


class ExpectationReading(BaseModel):
    key: str
    label: str
    value: float | None
    date: date


class PolicyRate(BaseModel):
    target_low: float | None
    target_high: float | None
    effr: float | None
    effr_date: date


class TaylorRule(BaseModel):
    """Benchmark for where policy "should" be, not a prediction."""

    low: float | None  # with r* = r_star_low
    high: float | None
    core_pce_yoy: float
    unemployment: float | None
    natural_unemployment: float | None
    r_star_low: float
    r_star_high: float


class MeetingPath(BaseModel):
    date: date  # decision day
    has_projections: bool  # Summary of Economic Projections ("dot plot") meeting
    implied_rate: float  # market-implied EFFR after the meeting, %
    change_bp: float  # expected change at this meeting
    cumulative_bp: float  # expected change from today's rate


class MeetingOutcome(BaseModel):
    change_bp: float
    probability: float  # 0..1
    target_low: float
    target_high: float


class NextMeeting(MeetingPath):
    outcomes: list[MeetingOutcome]


class FedHistoryPoint(BaseModel):
    date: date
    core_pce: float | None = None
    pce: float | None = None
    core_cpi: float | None = None
    cpi: float | None = None
    fed_funds_upper: float | None = None


class FedDashboard(BaseModel):
    """Inflation measures and the market-implied FOMC path. Market pricing, not a forecast."""

    available: bool
    reason: str | None = None
    as_of: datetime | None = None
    policy: PolicyRate | None = None
    inflation: list[InflationMeasure] = []
    expectations: list[ExpectationReading] = []
    taylor: TaylorRule | None = None
    futures_start_rate: float | None = None
    futures_as_of: datetime | None = None
    futures_error: str | None = None
    next_meeting: NextMeeting | None = None
    meetings: list[MeetingPath] = []
    history: list[FedHistoryPoint] = []
