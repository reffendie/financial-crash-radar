"""Daily scheduled pipeline run (weekdays, after the US market close)."""

from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import Settings
from app.services.pipeline import PipelineBusyError, PipelineService

logger = logging.getLogger(__name__)


def _scheduled_run(service: PipelineService) -> None:
    try:
        service.run(trigger="schedule")
    except PipelineBusyError:
        logger.info("Skipping scheduled run: another run is in progress")


def build_scheduler(settings: Settings, service: PipelineService) -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone=settings.schedule_timezone)
    scheduler.add_job(
        _scheduled_run,
        CronTrigger(
            day_of_week="mon-fri",
            hour=settings.schedule_hour,
            minute=settings.schedule_minute,
            timezone=settings.schedule_timezone,
        ),
        args=[service],
        id="daily_pipeline",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    return scheduler
