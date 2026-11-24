"""Database engine, session factory and ORM models (SQLAlchemy 2.0 style)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import JSON, Date, DateTime, Float, Integer, String, Text, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class RiskScore(Base):
    """One row per trading day: composite score plus every indicator's sub-score and raw value."""

    __tablename__ = "risk_scores"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    score: Mapped[float | None] = mapped_column(Float)
    band: Mapped[str | None] = mapped_column(String(16))
    coverage: Mapped[float] = mapped_column(Float)
    trigger_score: Mapped[float | None] = mapped_column(Float)
    fragility_score: Mapped[float | None] = mapped_column(Float)
    spx: Mapped[float | None] = mapped_column(Float)
    components: Mapped[dict] = mapped_column(JSON)


class PipelineRun(Base):
    """Audit trail of every pipeline execution; also stores the latest backtest result."""

    __tablename__ = "pipeline_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16))  # running | success | failed
    trigger: Mapped[str] = mapped_column(String(16))  # startup | schedule | manual
    data_source: Mapped[str] = mapped_column(String(16))
    rows_written: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    backtest: Mapped[dict | None] = mapped_column(JSON)


def make_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite:///"):
        db_path = database_url.removeprefix("sqlite:///")
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(database_url, connect_args={"check_same_thread": False})
    return create_engine(database_url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """FastAPI dependency-style generator yielding a session that is always closed."""
    session = factory()
    try:
        yield session
    finally:
        session.close()
