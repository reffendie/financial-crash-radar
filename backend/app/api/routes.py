"""REST endpoints consumed by the React dashboard."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import PipelineRun, RiskScore
from app.engine.attribution import contributions
from app.fed.service import FedService
from app.indicators import INDICATORS
from app.outlook.service import OutlookService
from app.recession.service import RecessionService
from app.schemas import (
    FedDashboard,
    HistoryPoint,
    IndicatorChange,
    IndicatorReading,
    OutlookPage,
    PreviewIndicator,
    PreviewInput,
    RecessionPage,
    RiskChanges,
    RiskLatest,
    RiskPreview,
    RunStatus,
    Status,
)
from app.services.pipeline import PipelineBusyError, PipelineService
from app.services.preview import PreviewService

router = APIRouter(prefix="/api")
MONTH_TRADING_DAYS = 21  # "1 month" everywhere (frontend ChangesCard uses the same)


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_pipeline(request: Request) -> PipelineService:
    return request.app.state.pipeline


def get_fed(request: Request) -> FedService:
    return request.app.state.fed


def get_preview(request: Request) -> PreviewService:
    return request.app.state.preview


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
PipelineDep = Annotated[PipelineService, Depends(get_pipeline)]
PreviewDep = Annotated[PreviewService, Depends(get_preview)]
FedDep = Annotated[FedService, Depends(get_fed)]


def get_recession(request: Request) -> RecessionService:
    return request.app.state.recession


RecessionDep = Annotated[RecessionService, Depends(get_recession)]


def get_outlook(request: Request) -> OutlookService:
    return request.app.state.outlook


OutlookDep = Annotated[OutlookService, Depends(get_outlook)]


def _latest_run(session: Session) -> PipelineRun | None:
    return session.scalars(select(PipelineRun).order_by(PipelineRun.id.desc()).limit(1)).first()


def _last_success(session: Session) -> PipelineRun | None:
    stmt = (
        select(PipelineRun)
        .where(PipelineRun.status == "success")
        .order_by(PipelineRun.id.desc())
        .limit(1)
    )
    return session.scalars(stmt).first()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status", response_model=Status)
def get_status(
    request: Request, session: SessionDep, settings: SettingsDep, pipeline: PipelineDep
) -> Status:
    scheduler = getattr(request.app.state, "scheduler", None)
    job = scheduler.get_job("daily_pipeline") if scheduler else None
    run = _latest_run(session)
    return Status(
        running=pipeline.is_running,
        data_source=settings.data_source,
        scheduler_enabled=job is not None,
        next_scheduled_run=job.next_run_time if job else None,
        last_run=RunStatus.model_validate(run, from_attributes=True) if run else None,
    )


@router.get("/risk/latest", response_model=RiskLatest)
def risk_latest(session: SessionDep, settings: SettingsDep) -> RiskLatest:
    latest = session.scalars(
        select(RiskScore).where(RiskScore.score.is_not(None)).order_by(RiskScore.date.desc())
    ).first()
    if latest is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No risk data yet. Run the pipeline first.")
    # 21 scored trading days back: the same "1 month" as the What changed card.
    month_ago = session.scalars(
        select(RiskScore)
        .where(RiskScore.score.is_not(None))
        .order_by(RiskScore.date.desc())
        .offset(MONTH_TRADING_DAYS)
        .limit(1)
    ).first()
    run = _last_success(session)
    indicators = [
        IndicatorReading(
            key=i.key,
            name=i.name,
            group=i.group,
            weight=i.weight,
            unit=i.unit,
            description=i.description,
            score=latest.components.get(i.key, {}).get("score"),
            value=latest.components.get(i.key, {}).get("value"),
        )
        for i in INDICATORS
    ]
    return RiskLatest(
        date=latest.date,
        score=latest.score,
        band=latest.band,
        coverage=latest.coverage,
        trigger_score=latest.trigger_score,
        fragility_score=latest.fragility_score,
        spx=latest.spx,
        change_1m=None
        if month_ago is None or latest.score is None or month_ago.score is None
        else round(latest.score - month_ago.score, 1),
        alert_threshold=settings.alert_threshold,
        data_source=run.data_source if run else settings.data_source,
        indicators=indicators,
    )


@router.get("/risk/changes", response_model=RiskChanges)
def risk_changes(
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=252, description="Trading days back")] = 1,
) -> RiskChanges:
    """How much each indicator moved the composite since `days` trading days before the latest."""
    rows = session.scalars(
        select(RiskScore)
        .where(RiskScore.score.is_not(None))
        .order_by(RiskScore.date.desc())
        .limit(days + 1)
    ).all()
    if len(rows) < 2:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not enough scored days to compare.")
    now, then = rows[0], rows[-1]

    def sub(row: RiskScore, key: str, field: str) -> float | None:
        return row.components.get(key, {}).get(field)

    contrib = contributions(
        {i.key: sub(then, i.key, "score") for i in INDICATORS},
        {i.key: sub(now, i.key, "score") for i in INDICATORS},
        INDICATORS,
    )
    changes = [
        IndicatorChange(
            key=i.key,
            name=i.name,
            group=i.group,
            unit=i.unit,
            value_then=sub(then, i.key, "value"),
            value_now=sub(now, i.key, "value"),
            score_then=sub(then, i.key, "score"),
            score_now=sub(now, i.key, "score"),
            contribution=round(contrib[i.key], 2),
        )
        for i in INDICATORS
    ]
    changes.sort(key=lambda c: abs(c.contribution), reverse=True)
    return RiskChanges(
        date_then=then.date,
        date_now=now.date,
        score_then=then.score,
        score_now=now.score,
        change=round(now.score - then.score, 1),
        trigger_then=then.trigger_score,
        trigger_now=now.trigger_score,
        fragility_then=then.fragility_score,
        fragility_now=now.fragility_score,
        spx_then=then.spx,
        spx_now=now.spx,
        indicators=changes,
    )


@router.get("/risk/preview", response_model=RiskPreview)
def risk_preview(preview: PreviewDep) -> RiskPreview:
    """Score if the market closed at the current E-mini futures and VIX levels.

    Computed on request from the last run's cached data and live quotes; never stored.
    """
    p = preview.get()

    def r1(x: float | None) -> float | None:
        return None if x is None else round(x, 1)

    return RiskPreview(
        available=p.available,
        reason=p.reason,
        base_date=p.base_date.date() if p.base_date is not None else None,
        base_as_of=p.base_as_of,
        base_is_close=p.base_is_close,
        score=r1(p.score),
        band=p.band,
        trigger_score=r1(p.trigger_score),
        fragility_score=r1(p.fragility_score),
        base_score=r1(p.base_score),
        spx=None if p.spx is None else round(p.spx, 2),
        spx_change_pct=None if p.spx_change_pct is None else round(p.spx_change_pct, 2),
        es_price=p.es_price,
        es_as_of=p.es_as_of,
        inputs=[
            PreviewInput(key=k, value=v.get("value"), as_of=v.get("as_of"), live=v["live"])
            for k, v in p.vol.items()
        ],
        indicators=[
            PreviewIndicator(key=k, score=r1(v["score"]), base_score=r1(v["base_score"]))
            for k, v in p.indicators.items()
        ],
    )


@router.get("/risk/history", response_model=list[HistoryPoint])
def risk_history(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    max_points: Annotated[int, Query(ge=50, le=20000)] = 2000,
) -> list[HistoryPoint]:
    stmt = select(RiskScore.date, RiskScore.score, RiskScore.spx).order_by(RiskScore.date)
    if start:
        stmt = stmt.where(RiskScore.date >= start)
    if end:
        stmt = stmt.where(RiskScore.date <= end)
    rows = session.execute(stmt).all()
    # Running all-time high, so the chart can show "% below high" on any range. It is seeded
    # with the high before `start` and taken over full daily rows before downsampling, so it
    # is exact and only uses closes up to each date.
    high = None
    if start:
        high = session.scalar(select(func.max(RiskScore.spx)).where(RiskScore.date < start))
    points = []
    for r in rows:
        if r.spx is not None:
            high = r.spx if high is None else max(high, r.spx)
        points.append(HistoryPoint(date=r.date, score=r.score, spx=r.spx, spx_high=high))
    return downsample_min_max(points, max_points, key=lambda p: p.score)


def downsample_min_max(rows: list, max_points: int, key) -> list:
    """Keep each bucket's lowest- and highest-scoring rows (in date order) plus the last row.

    Unlike taking every Nth row, short spikes above the alert threshold survive on long
    charts. Returns at most `max_points + 1` rows.
    """
    if len(rows) <= max_points:
        return list(rows)
    buckets = max(1, max_points // 2)
    size = -(-len(rows) // buckets)  # ceil division
    out = []
    for start in range(0, len(rows), size):
        bucket = rows[start : start + size]
        scored = [i for i, r in enumerate(bucket) if key(r) is not None]
        if not scored:
            out.append(bucket[0])
            continue
        lo = min(scored, key=lambda i: key(bucket[i]))
        hi = max(scored, key=lambda i: key(bucket[i]))
        out.extend(bucket[i] for i in sorted({lo, hi}))
    if out[-1] is not rows[-1]:
        out.append(rows[-1])  # always include the latest point
    return out


@router.get("/recession", response_model=RecessionPage)
def recession_page(recession: RecessionDep) -> RecessionPage:
    """Recession odds 6/12 months ahead: our yield-curve model, the NY Fed model and prediction
    markets. Separate from the crash-risk score; nothing here is stored."""
    return RecessionPage.model_validate(recession.get())


@router.get("/outlook", response_model=OutlookPage)
def outlook_page(outlook: OutlookDep) -> OutlookPage:
    """Next-week S&P 500 range and big-move odds, scheduled events, sectors, and how lump-sum
    investing compared with spreading in. Historical frequencies, not a direction forecast;
    nothing here is stored."""
    return OutlookPage.model_validate(outlook.get())


@router.get("/fed", response_model=FedDashboard)
def fed_dashboard(fed: FedDep) -> FedDashboard:
    """Inflation measures, policy rate and the fed-funds-futures-implied FOMC path.

    Market-implied odds, not a forecast. Computed on request (memoised); never stored.
    """
    return FedDashboard.model_validate(fed.get())


@router.get("/backtest")
def backtest(session: SessionDep) -> dict:
    run = _last_success(session)
    if run is None or run.backtest is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No backtest yet. Run the pipeline first.")
    return run.backtest


@router.post("/refresh", status_code=status.HTTP_202_ACCEPTED)
def refresh(pipeline: PipelineDep) -> dict[str, str]:
    if pipeline.is_running:
        raise HTTPException(status.HTTP_409_CONFLICT, "A refresh is already running")

    def _target() -> None:
        with contextlib.suppress(PipelineBusyError):
            pipeline.run(trigger="manual")

    threading.Thread(target=_target, name="manual-refresh", daemon=True).start()
    return {"status": "started"}
