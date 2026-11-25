"""FRED/ALFRED client tests. All HTTP is mocked; nothing touches the network."""

from __future__ import annotations

from datetime import date

import httpx
import pandas as pd
import pytest

from app.data import sources
from app.data.sources import DataSourceError, FredClient, divide_by_quarter_end_spx

KEY = "secretkey1234567890abcdef1234567"


class FakeResponse:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return {"observations": self._rows}


def obs(d: str, v: str, rt: str = "") -> dict:
    return {"date": d, "value": v, "realtime_start": rt or d, "realtime_end": "9999-12-31"}


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)


def fake_fred(monkeypatch, initial: list[dict], earliest: list[dict], latest: list[dict]):
    calls: list[dict] = []

    def get(url, params, timeout):
        calls.append(params)
        if params.get("output_type") == sources.ALFRED_INITIAL_RELEASE_ONLY:
            return FakeResponse(initial)
        if "realtime_start" in params:
            return FakeResponse(earliest)
        return FakeResponse(latest)

    monkeypatch.setattr(sources.httpx, "get", get)
    return calls


def test_first_releases_dated_by_release_and_backfilled_before_archive(monkeypatch):
    initial = [
        obs("2020-04-01", "110", rt="2020-07-30"),
        obs("2020-07-01", "120", rt="2020-10-29"),
    ]
    # Earliest archived vintage (as of the first release): includes pre-archive history.
    earliest = [obs("2019-10-01", "95"), obs("2020-01-01", "100"), obs("2020-04-01", "111")]
    calls = fake_fred(monkeypatch, initial, earliest, latest=[])

    s = FredClient(KEY).first_releases("GDP", date(2019, 1, 1), publication_lag_days=120)

    # Pre-archive observations use observation date + lag; archived ones use release date.
    assert s.to_dict() == {
        pd.Timestamp("2020-01-29"): 95.0,
        pd.Timestamp("2020-04-30"): 100.0,
        pd.Timestamp("2020-07-30"): 110.0,  # first release, not the revised 111
        pd.Timestamp("2020-10-29"): 120.0,
    }
    assert calls[1]["realtime_start"] == calls[1]["realtime_end"] == "2020-07-30"


def test_backfill_never_lands_on_or_after_first_release(monkeypatch):
    initial = [obs("2020-04-01", "110", rt="2020-05-01")]
    earliest = [obs("2020-01-01", "100")]  # + 160-day lag = 2020-06-09, after 2020-05-01
    fake_fred(monkeypatch, initial, earliest, latest=[])

    s = FredClient(KEY).first_releases("X", date(2019, 1, 1), publication_lag_days=160)

    assert s.to_dict() == {pd.Timestamp("2020-05-01"): 110.0}


def test_same_day_releases_keep_latest_observation(monkeypatch):
    initial = [
        obs("2020-01-10", "-0.4", rt="2020-01-22"),
        obs("2020-01-17", "-0.3", rt="2020-01-22"),
        obs("2020-01-03", ".", rt="2020-01-08"),  # missing values are dropped
    ]
    fake_fred(monkeypatch, initial, earliest=[], latest=[])

    s = FredClient(KEY).first_releases("NFCI", date(2019, 1, 1), publication_lag_days=5)

    assert s.to_dict() == {pd.Timestamp("2020-01-22"): -0.3}


def test_falls_back_to_revised_data_when_alfred_is_empty(monkeypatch):
    fake_fred(monkeypatch, initial=[], earliest=[], latest=[obs("2020-01-01", "100")])

    s = FredClient(KEY).first_releases("X", date(2019, 1, 1), publication_lag_days=10)

    assert s.to_dict() == {pd.Timestamp("2020-01-11"): 100.0}


def test_alfred_timeout_falls_back_to_revised_data(monkeypatch, no_sleep):
    timeouts: list[float] = []

    def get(url, params, timeout):
        if "realtime_start" in params:  # every ALFRED query times out
            timeouts.append(timeout)
            raise httpx.ReadTimeout("The read operation timed out")
        return FakeResponse([obs("2020-01-01", "100")])

    monkeypatch.setattr(sources.httpx, "get", get)

    client = FredClient(KEY, timeout=30, alfred_timeout=120, alfred_retries=2)
    s = client.first_releases("NFCI", date(2019, 1, 1), publication_lag_days=5)

    assert s.to_dict() == {pd.Timestamp("2020-01-06"): 100.0}
    assert timeouts == [120, 120]  # ALFRED gets the longer timeout and its own retry count


def test_errors_never_contain_the_api_key(monkeypatch, caplog, no_sleep):
    def get(url, params, timeout):
        request = httpx.Request("GET", url, params=params)
        raise httpx.ConnectError(f"failed: {request.url}", request=request)

    monkeypatch.setattr(sources.httpx, "get", get)

    with pytest.raises(DataSourceError) as err:
        FredClient(KEY).first_releases("GDP", date(2019, 1, 1), publication_lag_days=120)

    assert KEY not in str(err.value)
    assert caplog.records and all(KEY not in r.getMessage() for r in caplog.records)


def test_first_release_frame_keeps_observation_dates_on_every_path(monkeypatch):
    initial = [obs("2020-04-01", "110", rt="2020-09-15")]
    earliest = [obs("2019-10-01", "95"), obs("2020-04-01", "111")]
    fake_fred(monkeypatch, initial, earliest, latest=[obs("2020-01-01", "100")])
    frame = FredClient(KEY).first_release_frame("NCBEILQ027S", date(2019, 1, 1), 160)
    assert frame["obs_date"].to_dict() == {
        pd.Timestamp("2020-03-09"): pd.Timestamp("2019-10-01"),  # backfill: obs + 160 days
        pd.Timestamp("2020-09-15"): pd.Timestamp("2020-04-01"),  # ALFRED release
    }

    fake_fred(monkeypatch, initial=[], earliest=[], latest=[obs("2020-01-01", "100")])
    fallback = FredClient(KEY).first_release_frame("NCBEILQ027S", date(2019, 1, 1), 160)
    assert fallback["obs_date"].tolist() == [pd.Timestamp("2020-01-01")]
    assert fallback.index.tolist() == [pd.Timestamp("2020-06-09")]


def test_divide_by_quarter_end_spx_uses_last_close_on_or_before_quarter_end():
    spx = pd.Series(
        [100.0, 200.0, 250.0],
        index=pd.to_datetime(["2020-06-26", "2020-06-29", "2020-07-01"]),
    )
    releases = pd.DataFrame(
        {"value": [1000.0], "obs_date": [pd.Timestamp("2020-04-01")]},  # Q2 -> 2020-06-30
        index=pd.to_datetime(["2020-09-15"]),
    )
    out = divide_by_quarter_end_spx(releases, spx)
    # 2020-06-30 has no close here, so the 2020-06-29 close (200) is used, never 2020-07-01
    assert out.to_dict() == {pd.Timestamp("2020-09-15"): 5.0}
