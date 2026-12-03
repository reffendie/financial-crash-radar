"""FastAPI application factory and lifespan (DB setup, scheduler, startup run)."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pandas as pd
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.api.routes import router
from app.config import Settings, get_settings
from app.data.sources import FredClient
from app.db import PipelineRun, RiskScore, make_engine, make_session_factory
from app.fed.service import FedService, FuturesSource, YahooFedFunds
from app.outlook.service import OutlookService, YahooCloses
from app.recession.markets import Kalshi, MarketSource, Polymarket
from app.recession.service import RecessionService
from app.services.pipeline import PipelineService, make_data_source
from app.services.preview import PreviewService, QuoteSource, YahooQuoteSource, raw_cache_path
from app.services.scheduler import build_scheduler


def create_app(
    settings: Settings | None = None,
    source_factory=make_data_source,
    quote_source: QuoteSource | None = None,
    fed_service: FedService | None = None,
    recession_service: RecessionService | None = None,
    outlook_service: OutlookService | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # httpx logs full request URLs at INFO, and FRED URLs carry the API key as a query param.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    log = logging.getLogger("crash_radar")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        session_factory = make_session_factory(engine)
        pipeline = PipelineService(settings, session_factory, source_factory)
        app.state.settings = settings
        app.state.session_factory = session_factory
        app.state.pipeline = pipeline
        app.state.preview = PreviewService(
            raw_cache_path(settings.database_url),
            quote_source or YahooQuoteSource(),
            settings.min_coverage,
        )
        app.state.fed = fed_service or _make_fed_service(settings)
        app.state.recession = recession_service or _make_recession_service(settings)
        app.state.outlook = outlook_service or OutlookService(
            _live_fred(settings), YahooCloses(), lambda: _bands(session_factory)
        )
        app.state.scheduler = None

        # A run left "running" by a killed process (OOM, pod replaced) can never finish.
        with session_factory() as s:
            stale = s.scalars(select(PipelineRun).where(PipelineRun.status == "running")).all()
            for run in stale:
                run.status, run.error = "failed", "Interrupted by server restart"
                run.finished_at = datetime.now(UTC).replace(tzinfo=None)
            s.commit()
            if stale:
                log.warning("Marked %d interrupted pipeline run(s) as failed", len(stale))

        if settings.scheduler_enabled:
            scheduler = build_scheduler(settings, pipeline)
            scheduler.start()
            app.state.scheduler = scheduler
            log.info(
                "Daily pipeline scheduled at %02d:%02d %s (Mon-Fri)",
                settings.schedule_hour,
                settings.schedule_minute,
                settings.schedule_timezone,
            )

        if fed_service is None and settings.data_source == "live" and settings.warm_fed_on_startup:
            threading.Thread(target=app.state.fed.warm, daemon=True).start()

        if settings.run_on_startup_if_empty:
            with session_factory() as s:
                empty = s.scalar(select(func.count()).select_from(RiskScore)) == 0
            if empty:
                log.info("No data yet: running the pipeline in the background")
                threading.Thread(
                    target=pipeline.run, kwargs={"trigger": "startup"}, daemon=True
                ).start()
        try:
            yield
        finally:
            if app.state.scheduler:
                app.state.scheduler.shutdown(wait=False)
            engine.dispose()

    app = FastAPI(
        title="US Financial Crash Radar API",
        version="0.1.0",
        description="Market-stress early-warning score. Not investment advice.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


def _bands(session_factory) -> pd.Series:
    """Crash-radar band by date, as scored at the time (for the Outlook page)."""
    with session_factory() as s:
        rows = s.execute(
            select(RiskScore.date, RiskScore.band).where(RiskScore.band.is_not(None))
        ).all()
    return pd.Series({pd.Timestamp(d): b for d, b in rows}, dtype=object)


def _live_fred(settings: Settings) -> FredClient | None:
    if settings.data_source == "live" and settings.fred_api_key:
        return FredClient(
            settings.fred_api_key,
            timeout=settings.http_timeout_seconds,
            alfred_timeout=settings.alfred_timeout_seconds,
        )
    return None


def _make_recession_service(
    settings: Settings, markets: list[MarketSource] | None = None
) -> RecessionService:
    """Live FRED + prediction markets; unavailable in demo mode (or without a key)."""
    return RecessionService(_live_fred(settings), markets or [Kalshi(), Polymarket()])


def _make_fed_service(settings: Settings, futures: FuturesSource | None = None) -> FedService:
    """Live FRED + Yahoo futures; in demo mode (or without a key) the page is unavailable."""
    return FedService(_live_fred(settings), futures or YahooFedFunds())


app = create_app()
