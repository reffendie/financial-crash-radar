from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from app.data.demo import DemoDataSource
from app.engine.frame import build_frame
from app.engine.scoring import compute_scores
from app.services.preview import (
    MarketQuotes,
    PreviewService,
    Quote,
    compute_preview,
    preview_cutoff,
    raw_cache_path,
    regular_close,
    save_raw_cache,
    session_reference,
)
from tests.conftest import wait_for_pipeline

LAST = pd.Timestamp("2026-06-30")  # a Tuesday; the demo's last trading day
CLOSE = regular_close(LAST)  # 2026-06-30 20:00 UTC
EVENING = CLOSE + timedelta(hours=3)  # the 18:30-ish scheduled run
LATER = CLOSE + timedelta(hours=6)


@pytest.fixture(scope="module")
def raw() -> dict[str, pd.Series]:
    return DemoDataSource(end=date(2026, 6, 30)).fetch(date(2012, 1, 1))


def quotes(ratio=1.0, vix=None, vix_at=LATER, ref=CLOSE, es_ref_at=None):
    vol = {} if vix is None else {"vix": Quote(vix, vix_at)}
    return MarketQuotes(
        ref_time=ref,
        es_now=Quote(5000.0 * ratio, LATER),
        es_at_ref=Quote(5000.0, es_ref_at or ref),
        vol=vol,
    )


def test_regular_close_is_4pm_new_york():
    assert regular_close(LAST) == datetime(2026, 6, 30, 20, 0, tzinfo=UTC)  # EDT = UTC-4


def test_cutoff_is_the_earlier_of_close_and_refresh_time():
    assert preview_cutoff(LAST, EVENING) == CLOSE
    noon = CLOSE - timedelta(hours=4)
    assert preview_cutoff(LAST, noon) == noon


def test_session_reference_finds_half_day_close():
    one_pm = CLOSE - timedelta(hours=3)
    bars = pd.Series(
        [1.0, 2.0, 3.0],
        index=pd.DatetimeIndex([one_pm - timedelta(minutes=10), one_pm, CLOSE + timedelta(days=1)]),
    )
    assert session_reference(bars, CLOSE) == one_pm
    assert session_reference(pd.Series(dtype=float), CLOSE) == CLOSE


def test_flat_futures_reproduce_the_last_close(raw):
    p = compute_preview(raw, frozenset(), quotes(1.0), EVENING)
    stored = compute_scores(build_frame(raw)).composite.iloc[-1]
    assert p.available and p.base_is_close
    assert p.base_date == LAST
    assert p.base_score == pytest.approx(stored)
    assert p.spx == pytest.approx(raw["spx"].iloc[-1])
    assert p.spx_change_pct == pytest.approx(0.0)


def test_sell_off_and_vix_spike_raise_the_score(raw):
    calm = compute_preview(raw, frozenset(), quotes(1.0), EVENING)
    stressed = compute_preview(raw, frozenset(), quotes(0.92, vix=45.0), EVENING)
    assert stressed.score > calm.score
    assert stressed.spx == pytest.approx(raw["spx"].iloc[-1] * 0.92)
    assert stressed.spx_change_pct == pytest.approx(-8.0)
    assert stressed.vol["vix"] == {"live": True, "as_of": LATER, "value": 45.0}
    assert stressed.indicators["vix"]["score"] == 100.0


def test_vix_settlement_print_after_the_close_is_held(raw):
    p = compute_preview(
        raw, frozenset(), quotes(vix=45.0, vix_at=CLOSE + timedelta(minutes=5)), EVENING
    )
    assert p.vol["vix"]["live"] is False
    assert p.vol["vix"]["value"] == pytest.approx(raw["vix"].iloc[-1])


def test_half_day_close_uses_the_1pm_futures_price(raw):
    one_pm = CLOSE - timedelta(hours=3)
    p = compute_preview(raw, frozenset(), quotes(1.01, ref=one_pm), EVENING)
    assert p.available and p.base_is_close
    assert p.base_as_of == one_pm
    assert p.spx_change_pct == pytest.approx(1.0)


def test_intraday_refresh_is_anchored_to_the_refresh_time(raw):
    noon = CLOSE - timedelta(hours=4)
    p = compute_preview(raw, frozenset(), quotes(1.02, ref=noon), fetched_at=noon)
    assert p.available and not p.base_is_close
    assert p.base_as_of == noon
    assert p.spx == pytest.approx(raw["spx"].iloc[-1] * 1.02)


def test_raw_input_is_not_mutated(raw):
    before = {k: len(v) for k, v in raw.items()}
    compute_preview(raw, frozenset(), quotes(0.9, vix=40.0), EVENING)
    assert {k: len(v) for k, v in raw.items()} == before


def test_unavailable_without_a_futures_price_near_the_reference(raw):
    stale = quotes(es_ref_at=CLOSE - timedelta(hours=3))
    assert not compute_preview(raw, frozenset(), stale, EVENING).available
    missing = MarketQuotes(ref_time=CLOSE, es_now=None, es_at_ref=None)
    assert not compute_preview(raw, frozenset(), missing, EVENING).available


class FakeQuotes:
    def __init__(self, result=None, error: Exception | None = None):
        self.result, self.error, self.cutoffs = result, error, []

    def fetch(self, cutoff):
        self.cutoffs.append(cutoff)
        if self.error:
            raise self.error
        return self.result


def test_service_states(tmp_path, raw):
    path = tmp_path / "x.raw.pkl"
    fake = FakeQuotes(quotes(1.01))
    svc = PreviewService(path, fake, min_coverage=0.5)
    assert "refresh" in svc.get(LATER).reason

    save_raw_cache(path, raw, frozenset(), "demo", EVENING)
    assert "live" in svc.get(LATER).reason

    save_raw_cache(path, raw, frozenset(), "live", EVENING)
    assert svc.get(LATER).available
    svc.get(LATER + timedelta(seconds=10))
    assert fake.cutoffs == [CLOSE]  # memoised for the TTL

    noon = CLOSE - timedelta(hours=4)
    save_raw_cache(path, raw, frozenset(), "live", noon)
    svc.get(LATER + timedelta(seconds=20))  # new cache file -> recomputed
    assert fake.cutoffs[-1] == noon

    failing = PreviewService(path, FakeQuotes(error=RuntimeError("down")), min_coverage=0.5)
    assert not failing.get(LATER).available
    assert PreviewService(None, fake, 0.5).get(LATER).available is False


def test_raw_cache_path():
    assert str(raw_cache_path("sqlite:///./data/demo.db")).endswith("data/demo.raw.pkl")
    assert raw_cache_path("sqlite:///:memory:") is None
    assert raw_cache_path("postgresql://h/db") is None


def test_pipeline_writes_cache_and_endpoint_reports_demo(client, settings):
    assert client.get("/api/risk/preview").json()["available"] is False
    client.post("/api/refresh")
    assert wait_for_pipeline(client)["last_run"]["status"] == "success"
    assert raw_cache_path(settings.database_url).exists()
    body = client.get("/api/risk/preview").json()
    assert body["available"] is False and "live" in body["reason"]
