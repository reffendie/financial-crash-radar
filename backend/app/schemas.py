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


class RecessionWarning(BaseModel):
    start: date  # first month of the NBER recession
    months_ahead: int | None  # first month at/above the alarm line within 24 months before


class RecessionFalseAlarm(BaseModel):
    start: date
    end: date
    peak: float


class RecessionModel(BaseModel):
    """Our model: P(an NBER recession starts within h months), yield curve only."""

    probability_12m: float
    base_rate_12m: float
    probability_6m: float
    base_rate_6m: float
    labels_known_through: date
    alarm_threshold: float
    alarm_months: int
    alarm_hit_rate: float | None  # share of alarm months followed by a recession start
    warnings: list[RecessionWarning]
    false_alarms: list[RecessionFalseAlarm]
    pending_alarms: list[RecessionFalseAlarm]  # too recent to judge


class NyFedRecession(BaseModel):
    """NY Fed model: P(in recession 12 months later)."""

    probability_12m: float
    month: date
    target_month: date


class RecessionMarket(BaseModel):
    venue: str
    question: str
    resolves: str
    closes: datetime | None
    probability: float
    bid: float | None
    ask: float | None
    volume_24h: float | None
    url: str


class RecessionHistoryPoint(BaseModel):
    date: date
    model_12m: float | None  # what our model said at the time (real-time refits)
    nyfed_12m: float | None
    recession: bool


class RecessionDriver(BaseModel):
    """One economic force that has caused past recessions. Monitoring only: not a model input."""

    key: str
    group: str
    label: str
    description: str
    unit: str
    watch: float
    stressed: float
    direction: str  # "up": higher is worse; "down": lower is worse
    digits: int
    signed: bool  # a change (shown with +/-) rather than a level
    value: float | None
    date: date | None
    year_ago: float | None
    pre_recession_median: float | None  # typical reading 6 months before past recessions
    pre_recession_n: int
    status: str  # calm | watch | stressed | no data


class RecessionPage(BaseModel):
    available: bool
    reason: str | None = None
    as_of: date | None = None
    spread: float | None = None  # 10y - 3m, bill on a discount basis
    spread_bey: float | None = None  # bill on a bond-equivalent basis (NY Fed)
    model: RecessionModel | None = None
    nyfed: NyFedRecession | None = None
    markets: list[RecessionMarket] = []
    market_errors: list[str] = []
    markets_fetched_at: datetime | None = None
    history: list[RecessionHistoryPoint] = []
    drivers: list[RecessionDriver] = []
    drivers_missing: list[str] = []


class HistoryPoint(BaseModel):
    date: date
    score: float | None
    spx: float | None
    spx_high: float | None = None  # S&P all-time high as of this date (closes so far)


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


class TariffPoint(BaseModel):
    date: date  # quarter start
    rate: float  # effective tariff rate, %


class TariffEstimate(BaseModel):
    """A published estimate of tariffs' effect on inflation, quoted as-is."""

    source: str
    published: date
    period: str  # what the estimate refers to
    low: float
    high: float
    measure: str
    url: str


class CorePceExTariffs(BaseModel):
    low: float
    high: float
    core_pce_yoy: float
    estimate_source: str
    estimate_period: str


class TariffImpact(BaseModel):
    effective_rate: float  # customs duties / goods imports, latest quarter, %
    quarter: date
    previous_rate: float
    baseline_rate: float  # average over baseline_year
    baseline_year: int
    peak_rate: float
    peak_quarter: date
    history: list[TariffPoint]
    estimates: list[TariffEstimate]
    core_pce_ex_tariffs: CorePceExTariffs | None = None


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
    tariffs: TariffImpact | None = None


# --- Outlook page -----------------------------------------------------------------------------


class OutlookRange(BaseModel):
    label: str  # e.g. "2 weeks in 3"
    coverage: float  # share of past weeks inside the range
    low_pct: float | None
    high_pct: float | None
    low_level: float | None
    high_level: float | None


class OutlookVolGap(BaseModel):
    """Recent realized volatility far above the VIX: the VIX may be lagging."""

    realized: float
    vix: float
    n_days: int  # past days with a similar gap
    below_low: float | None  # share of those weeks that fell below the 9-in-10 range
    expected_below_low: float  # the usual share (5%)


class OutlookRangeBlock(BaseModel):
    """Calibrated next-week range for the S&P 500. A size, not a direction."""

    as_of: date
    spx: float
    vix: float
    implied_move_pct: float  # textbook 1-sigma 5-day move from the VIX
    textbook_coverage: float  # share of past weeks that stayed inside the textbook ±1 sigma
    realized_vol_20d: float | None
    ranges: list[OutlookRange]
    since: date
    n_days: int
    vol_gap: OutlookVolGap | None = None


class OutlookOddsRow(BaseModel):
    label: str
    vix_low: float | None
    vix_high: float | None
    n_days: int
    p_down3: float | None
    p_down5: float | None
    p_up3: float | None
    current: bool


class OutlookCalibrationRow(BaseModel):
    label: str
    n: int
    predicted: float | None
    actual: float | None


class OutlookOdds(BaseModel):
    rows: list[OutlookOddsRow]
    base: OutlookOddsRow
    skill_down3: float | None  # Brier skill vs the all-weeks average, out of sample
    skill_down5: float | None
    skill_up3: float | None
    calibration: list[OutlookCalibrationRow]
    oos_since: date | None
    oos_weeks: int


class OutlookEvent(BaseModel):
    date: date
    time_et: str | None
    kind: str  # fomc | cpi | jobs | pce | gdp | expiry
    label: str
    note: str


class OutlookSector(BaseModel):
    ticker: str
    name: str
    group: str  # benchmark | cyclical | sensitive | defensive
    since: date
    r_1w: float | None
    r_1m: float | None
    r_3m: float | None
    r_12m: float | None
    rel_12m: float | None  # 12-month return minus the S&P 500's
    vs_200d: float | None  # price vs its 200-day average
    drawdown: float | None  # from its 52-week high
    vol_3m: float | None  # annualised
    beta: float | None  # 2 years of weekly returns vs SPY
    bad_week_capture: float | None  # avg move in S&P -3% weeks / the S&P's avg move
    bad_weeks: int


class OutlookCashRow(BaseModel):
    band: str | None  # None = all start months
    n: int
    lump_win_rate: float | None
    median_edge: float | None  # lump sum minus 12 installments, after 12 months
    lump_median: float | None
    spread_median: float | None
    lump_worst: float | None
    spread_worst: float | None


class OutlookCash(BaseModel):
    rows: list[OutlookCashRow]
    since: date | None
    until: date | None
    current_band: str | None


class OutlookPage(BaseModel):
    available: bool
    reason: str | None = None
    as_of: date | None = None
    range: OutlookRangeBlock | None = None
    odds: OutlookOdds | None = None
    events: list[OutlookEvent] = []
    events_error: str | None = None
    sectors: list[OutlookSector] = []
    cash: OutlookCash | None = None
    fetched_at: datetime | None = None
