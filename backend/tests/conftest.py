from __future__ import annotations

import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.data.demo import DemoDataSource
from app.main import create_app


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        data_source="demo",
        database_url=f"sqlite:///{tmp_path}/test.db",
        scheduler_enabled=False,
        run_on_startup_if_empty=False,
        warm_fed_on_startup=False,
        history_start=date(2000, 1, 1),
    )


@pytest.fixture
def client(settings) -> TestClient:
    app = create_app(settings, source_factory=lambda s: DemoDataSource(end=date(2026, 6, 30)))
    with TestClient(app) as c:
        yield c


def wait_for_pipeline(client: TestClient, timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = client.get("/api/status").json()
        if not st["running"] and st["last_run"] and st["last_run"]["status"] != "running":
            return st
        time.sleep(0.2)
    raise TimeoutError("pipeline did not finish")
