"""FastAPI application factory and lifespan (DB setup, scheduler, startup run)."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.api.routes import router
from app.config import Settings, get_settings
from app.db import RiskScore, make_engine, make_session_factory
from app.services.pipeline import PipelineService, make_data_source
from app.services.preview import PreviewService, QuoteSource, YahooQuoteSource, raw_cache_path
from app.services.scheduler import build_scheduler


def create_app(
    settings: Settings | None = None,
    source_factory=make_data_source,
    quote_source: QuoteSource | None = None,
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
        app.state.scheduler = None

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


app = create_app()
