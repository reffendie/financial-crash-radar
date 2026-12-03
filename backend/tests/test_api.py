from __future__ import annotations

from datetime import date, datetime

from fastapi.testclient import TestClient

from app.api.routes import downsample_min_max
from app.config import Settings
from app.data.demo import DemoDataSource
from app.data.sources import DataSourceError
from app.db import PipelineRun, make_engine, make_session_factory
from app.main import create_app
from tests.conftest import wait_for_pipeline


def test_empty_state_returns_404(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/risk/latest").status_code == 404
    assert client.get("/api/backtest").status_code == 404


def test_refresh_then_read_everything(client):
    assert client.post("/api/refresh").status_code == 202
    st = wait_for_pipeline(client)
    assert st["last_run"]["status"] == "success", st["last_run"]["error"]
    assert st["last_run"]["rows_written"] > 1000

    latest = client.get("/api/risk/latest").json()
    assert latest["date"] == "2026-06-30"
    assert 0 <= latest["score"] <= 100
    assert latest["data_source"] == "demo"
    assert len(latest["indicators"]) == 9
    assert {i["group"] for i in latest["indicators"]} == {"trigger", "fragility"}

    hist = client.get("/api/risk/history", params={"max_points": 100}).json()
    assert 100 <= len(hist) <= 102
    assert hist[-1]["date"] == "2026-06-30"
    recent = client.get("/api/risk/history", params={"start": "2026-01-01"}).json()
    assert all(p["date"] >= "2026-01-01" for p in recent)
    # The high is the running max of closes so far, including closes before `start`.
    full = client.get("/api/risk/history", params={"max_points": 20000}).json()
    running = None
    for p in full:
        if p["spx"] is not None:
            running = p["spx"] if running is None else max(running, p["spx"])
        assert p["spx_high"] == running
    by_date = {p["date"]: p["spx_high"] for p in full}
    assert recent[0]["spx_high"] == by_date[recent[0]["date"]]

    bt = client.get("/api/backtest").json()
    assert bt["alert_threshold"] == 50
    assert "episodes" in bt and "thresholds" in bt


def test_failed_run_is_recorded(tmp_path):
    class Broken:
        name = "broken"
        release_dated_keys: frozenset[str] = frozenset()

        def fetch(self, start):
            raise DataSourceError("FRED_API_KEY is not set")

    settings = Settings(
        data_source="live",
        database_url=f"sqlite:///{tmp_path}/f.db",
        scheduler_enabled=False,
        run_on_startup_if_empty=False,
        warm_fed_on_startup=False,
        history_start=date(2020, 1, 1),
    )
    with TestClient(create_app(settings, source_factory=lambda s: Broken())) as c:
        c.post("/api/refresh")
        st = wait_for_pipeline(c)
        assert st["last_run"]["status"] == "failed"
        assert "FRED_API_KEY" in st["last_run"]["error"]


def test_downsampling_keeps_short_spikes():
    from types import SimpleNamespace

    rows = [SimpleNamespace(score=10.0) for _ in range(10_000)]
    rows[4321] = SimpleNamespace(score=95.0)  # a one-day spike
    rows[0] = SimpleNamespace(score=None)  # unscored early history
    out = downsample_min_max(rows, 1000, key=lambda r: r.score)
    assert len(out) <= 1001
    assert rows[4321] in out
    assert out[-1] is rows[-1]


def test_restart_marks_an_interrupted_run_as_failed(settings):
    sessions = make_session_factory(make_engine(settings.database_url))
    with sessions() as s:
        s.add(
            PipelineRun(
                started_at=datetime(2026, 11, 27, 23),
                status="running",
                trigger="manual",
                data_source="demo",
            )
        )
        s.commit()
    app = create_app(settings, source_factory=lambda s: DemoDataSource(end=date(2026, 6, 30)))
    with TestClient(app) as c:
        st = c.get("/api/status").json()
    assert not st["running"]
    assert st["last_run"]["status"] == "failed"
    assert st["last_run"]["error"] == "Interrupted by server restart"
