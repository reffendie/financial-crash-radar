"""Pipeline: fetch -> align -> score -> backtest -> persist. Safe to call from any thread."""

from __future__ import annotations

import logging
import math
import threading
from datetime import UTC, datetime

import pandas as pd
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.data.demo import DemoDataSource
from app.data.sources import DataSource, LiveDataSource
from app.db import PipelineRun, RiskScore
from app.engine.backtest import run_backtest
from app.engine.frame import build_frame
from app.engine.scoring import band_for, compute_scores
from app.services.preview import raw_cache_path, save_raw_cache

logger = logging.getLogger(__name__)


class PipelineBusyError(RuntimeError):
    pass


def make_data_source(settings: Settings) -> DataSource:
    if settings.data_source == "demo":
        return DemoDataSource()
    return LiveDataSource(
        settings.fred_api_key,
        timeout=settings.http_timeout_seconds,
        alfred_timeout=settings.alfred_timeout_seconds,
    )


def _clean(x: float | None, ndigits: int = 2) -> float | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return round(float(x), ndigits)


class PipelineService:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        source_factory=make_data_source,
    ) -> None:
        self._settings = settings
        self._sessions = session_factory
        self._source_factory = source_factory
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._lock.locked()

    def run(self, trigger: str = "manual") -> PipelineRun:
        if not self._lock.acquire(blocking=False):
            raise PipelineBusyError("A pipeline run is already in progress")
        try:
            return self._run(trigger)
        finally:
            self._lock.release()

    def _run(self, trigger: str) -> PipelineRun:
        s = self._settings
        with self._sessions() as session:
            run = PipelineRun(
                started_at=datetime.now(UTC).replace(tzinfo=None),
                status="running",
                trigger=trigger,
                data_source=s.data_source,
            )
            session.add(run)
            session.commit()
            try:
                source = self._source_factory(s)
                logger.info("Pipeline run %d: fetching from %s", run.id, source.name)
                fetched_at = datetime.now(UTC)
                raw = source.fetch(s.history_start)
                self._cache_raw(raw, source, fetched_at)
                frame = build_frame(raw, release_dated=source.release_dated_keys)
                result = compute_scores(frame, min_coverage=s.min_coverage)
                backtest = run_backtest(result.composite, frame["spx"], s.alert_threshold)
                rows = self._persist(session, frame, result)
                run.status, run.rows_written, run.backtest = "success", rows, backtest
                logger.info("Pipeline run %d succeeded: %d rows", run.id, rows)
            except Exception as exc:
                logger.exception("Pipeline run %d failed", run.id)
                session.rollback()
                run.status, run.error = "failed", str(exc)[:2000]
            run.finished_at = datetime.now(UTC).replace(tzinfo=None)
            session.add(run)
            session.commit()
            return run

    def _cache_raw(
        self, raw: dict[str, pd.Series], source: DataSource, fetched_at: datetime
    ) -> None:
        # Raw series for the futures preview (services/preview.py), so it never refetches FRED.
        path = raw_cache_path(self._settings.database_url)
        if path is None:
            return
        try:
            save_raw_cache(path, raw, source.release_dated_keys, source.name, fetched_at)
        except OSError:
            logger.warning("Could not write the raw-data cache to %s", path, exc_info=True)

    @staticmethod
    def _persist(session: Session, frame: pd.DataFrame, result) -> int:
        keys = list(result.scores.columns)
        score_rows = result.scores.to_dict("index")
        value_rows = result.values.to_dict("index")
        objects = []
        for ts in frame.index:
            comp = result.composite.get(ts)
            objects.append(
                RiskScore(
                    date=ts.date(),
                    score=_clean(comp, 1),
                    band=band_for(comp),
                    coverage=_clean(result.coverage.get(ts), 3) or 0.0,
                    trigger_score=_clean(result.trigger.get(ts), 1),
                    fragility_score=_clean(result.fragility.get(ts), 1),
                    spx=_clean(frame.at[ts, "spx"], 2),
                    components={
                        k: {
                            "score": _clean(score_rows[ts][k], 1),
                            "value": _clean(value_rows[ts][k], 3),
                        }
                        for k in keys
                    },
                )
            )
        # Full recompute each run keeps history consistent with any data revisions
        # (ALFRED-sourced series keep their first-release values; see data/catalog.py).
        session.execute(delete(RiskScore))
        session.add_all(objects)
        session.flush()
        return len(objects)
