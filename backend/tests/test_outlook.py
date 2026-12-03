from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.data import sources
from app.data.sources import DataSourceError, FredClient
from app.main import create_app
from app.outlook import analytics as A
from app.outlook.events import third_friday, upcoming_events
from app.outlook.service import TICKERS, OutlookService, completed_sessions

KEY = "abcdef0123456789abcdef0123456789"


def bdays(n: int, start: str = "2000-01-03") -> pd.DatetimeIndex:
    return pd.bdate_range(start, periods=n)


def random_walk(n: int, daily_vol: float, seed: int = 0, start: str = "2000-01-03") -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0, daily_vol, n))), index=bdays(n, start))


# --- range ------------------------------------------------------------------------------------


def test_weekly_range_is_calibrated_to_past_moves_and_scaled_by_todays_vix():
    n = 3000
    spx = random_walk(n, 0.01)
    vix = pd.Series(20.0, index=spx.index)
    vix.iloc[-1] = 40.0  # today's VIX doubles: the range should roughly double
    out = A.weekly_range(spx, vix)
    narrow = A.weekly_range(spx.iloc[:-1], vix.iloc[:-1])

    r68, r90 = out["ranges"]
    assert r68["low_pct"] < 0 < r68["high_pct"]
    assert r90["low_pct"] < r68["low_pct"] and r90["high_pct"] > r68["high_pct"]
    assert r68["low_level"] == pytest.approx(out["spx"] * (1 + r68["low_pct"] / 100), abs=1)
    width = r90["high_pct"] - r90["low_pct"]
    narrow_width = narrow["ranges"][1]["high_pct"] - narrow["ranges"][1]["low_pct"]
    assert width == pytest.approx(2 * narrow_width, rel=0.05)
    # daily vol 1% ~ 15.9% annualised, below the VIX of 20: more than 68% inside textbook ±1 sd
    assert out["textbook_coverage"] > 0.68
    assert out["vol_gap"] is None


def test_vol_gap_flags_when_recent_swings_far_exceed_the_vix():
    spx = random_walk(1500, 0.03)  # ~48% annualised
    vix = pd.Series(15.0, index=spx.index)
    gap = A.weekly_range(spx, vix)["vol_gap"]
    assert gap is not None and gap["realized"] > gap["vix"] + A.RV_GAP
    assert gap["n_days"] > 0 and gap["expected_below_low"] == 0.05


# --- odds -------------------------------------------------------------------------------------


def test_big_week_odds_split_by_vix_and_flag_current_bucket():
    n = 4000
    calm = random_walk(n, 0.005, seed=1)
    wild = random_walk(n, 0.03, seed=2)
    # alternate 500-day calm/wild regimes, with the VIX telling them apart
    regime = (np.arange(n) // 500) % 2 == 1
    rets = np.where(regime, wild.pct_change().fillna(0), calm.pct_change().fillna(0))
    spx = pd.Series(100 * np.cumprod(1 + rets), index=bdays(n))
    vix = pd.Series(np.where(regime, 45.0, 12.0), index=spx.index)
    out = A.big_week_odds(spx, vix)

    rows = {r["label"]: r for r in out["rows"]}
    assert rows["VIX under 15"]["p_down3"] < 0.01
    assert rows["VIX 40+"]["p_down3"] > 0.15 and rows["VIX 40+"]["p_up3"] > 0.15
    assert rows["VIX 40+"]["current"] is True and rows["VIX under 15"]["current"] is False
    assert rows["VIX 20 to 25"]["n_days"] == 0 and rows["VIX 20 to 25"]["p_down3"] is None
    assert out["skill_down3"] > 0.1  # a VIX that separates regimes clearly adds information
    assert sum(r["n"] for r in out["calibration"]) == out["oos_weeks"]


def test_realtime_odds_never_use_outcomes_not_yet_known():
    n = 1200
    idx = bdays(n)
    bucket = pd.Series(np.arange(n) % 2, index=idx)
    hit = pd.Series((np.arange(n) % 3 == 0).astype(float), index=idx)
    pred, clim = A.realtime_odds(bucket, hit)

    t = 900
    changed = hit.copy()
    changed.iloc[t - A.HORIZON + 1 :] = 1 - changed.iloc[t - A.HORIZON + 1 :]  # flip unknowns
    pred2, clim2 = A.realtime_odds(bucket, changed)
    pd.testing.assert_series_equal(pred.iloc[: t + 1], pred2.iloc[: t + 1])
    pd.testing.assert_series_equal(clim.iloc[: t + 1], clim2.iloc[: t + 1])
    assert np.isnan(clim.iloc[0])  # nothing known on day one


# --- sectors ----------------------------------------------------------------------------------


def test_sector_row_beta_and_bad_week_capture():
    spy = random_walk(2000, 0.015, seed=3)
    rets = spy.pct_change().fillna(0)
    half = pd.Series(100 * np.cumprod(1 + 0.5 * rets), index=spy.index)
    row = A.sector_row(half, spy, "XLP", "Consumer Staples", "defensive")
    assert row["beta"] == pytest.approx(0.5, abs=0.05)
    assert row["bad_week_capture"] == pytest.approx(0.5, abs=0.05)
    assert row["bad_weeks"] >= 10
    assert row["drawdown"] <= 0


def test_sector_table_skips_missing_tickers_and_leads_with_benchmark():
    spy = random_walk(600, 0.01)
    closes = pd.DataFrame({"SPY": spy, "XLK": spy * 1.1})
    rows = A.sector_table(closes)
    assert [r["ticker"] for r in rows] == ["SPY", "XLK"]
    assert rows[1]["rel_12m"] == pytest.approx(0.0, abs=1e-9)


# --- lump sum vs spreading in ------------------------------------------------------------------


def test_lump_sum_wins_in_a_rising_market_and_loses_to_cash_in_a_flat_one():
    idx = bdays(800)
    rising = pd.Series(100 * 1.0005 ** np.arange(800), index=idx)
    flat = pd.Series(100.0, index=idx)
    zero, five = pd.Series(0.0, index=idx), pd.Series(5.0, index=idx)

    up = A.lump_vs_spread(rising, zero)["rows"][0]
    assert up["band"] is None and up["lump_win_rate"] == 1.0 and up["median_edge"] > 0
    still = A.lump_vs_spread(flat, five)["rows"][0]
    assert still["lump_win_rate"] == 0.0  # waiting cash earned interest; the market didn't


def test_lump_vs_spread_splits_by_band_at_the_start_date():
    idx = bdays(800)
    px = pd.Series(100 * 1.0005 ** np.arange(800), index=idx)
    bands = pd.Series("low", index=idx)
    bands.iloc[400:] = "high"
    out = A.lump_vs_spread(px, pd.Series(0.0, index=idx), bands)
    by = {r["band"]: r for r in out["rows"]}
    assert set(by) == {None, "low", "high"}
    assert by["low"]["n"] + by["high"]["n"] == by[None]["n"]


# --- events -----------------------------------------------------------------------------------


def test_upcoming_events_window_order_and_labels():
    today = date(2026, 12, 3)
    releases = {10: [date(2026, 11, 10), date(2026, 12, 10)], 50: [date(2026, 12, 4)]}
    ev = upcoming_events(today, releases)
    assert [(e["date"], e["kind"]) for e in ev] == [
        (date(2026, 12, 4), "jobs"),
        (date(2026, 12, 9), "fomc"),
        (date(2026, 12, 10), "cpi"),
    ]
    assert "dot plot" in ev[1]["label"]  # December meeting has projections
    assert third_friday(2026, 12) == date(2026, 12, 18)
    later = upcoming_events(date(2026, 12, 14), {})
    assert [e["kind"] for e in later] == ["expiry"]


# --- service ----------------------------------------------------------------------------------


class FakePrices:
    def __init__(self, fail: bool = False):
        self.fail, self.calls = fail, 0

    def closes(self, tickers, start):
        self.calls += 1
        if self.fail:
            raise ValueError("down")
        n = 2600
        base = random_walk(n, 0.01, seed=5, start="2015-01-02")
        cols = {t: base * (1 + i / 100) for i, t in enumerate(tickers)}
        cols["^VIX"] = pd.Series(18.0, index=base.index)
        return pd.DataFrame(cols)


class FakeFred:
    def __init__(self, fail_releases: bool = False):
        self.fail_releases = fail_releases

    def observations(self, series_id, start):
        return pd.Series(4.0, index=pd.bdate_range("2015-01-01", "2026-12-31"))

    def release_dates(self, release_id, start, end):
        if self.fail_releases:
            raise DataSourceError("FRED release failed: ***")
        return [start + timedelta(days=1)]


NOW = datetime(2026, 12, 3, 22, 0, tzinfo=UTC)


def test_service_builds_page_and_caches():
    prices = FakePrices()
    bands = pd.Series("elevated", index=pd.bdate_range("2015-01-02", periods=2600))
    svc = OutlookService(FakeFred(), prices, lambda: bands)
    page = svc.get(NOW)
    assert page["available"] and page["range"]["spx"] > 0
    assert page["cash"]["current_band"] == "elevated"
    assert {r["band"] for r in page["cash"]["rows"]} == {None, "elevated"}
    assert len(page["events"]) == 5 and page["events_error"] is None  # 4 releases + FOMC
    assert page["sectors"][0]["ticker"] == "SPY"
    svc.get(NOW + timedelta(minutes=30))
    assert prices.calls == 1


def test_service_degrades_gracefully():
    assert OutlookService(None, FakePrices(), lambda: pd.Series()).get(NOW)["available"] is False

    page = OutlookService(FakeFred(fail_releases=True), FakePrices(), lambda: 1 / 0).get(NOW)
    assert page["available"]
    assert [e["kind"] for e in page["events"]] == ["fomc"]  # the Fed calendar needs no FRED
    assert "Could not load release dates" in page["events_error"]
    assert page["cash"]["current_band"] is None  # bands unreadable: no split, page still works

    prices = FakePrices(fail=True)
    svc = OutlookService(FakeFred(), prices, lambda: pd.Series())
    assert svc.get(NOW)["available"] is False
    svc.get(NOW + timedelta(minutes=1))
    assert prices.calls == 1  # backs off instead of retrying on every page load
    svc.get(NOW + timedelta(minutes=6))
    assert prices.calls == 2


def test_completed_sessions_drops_todays_bar_until_the_close_settles():
    idx = pd.to_datetime(["2026-12-02", "2026-12-03"])
    frame = pd.DataFrame({"x": [1.0, 2.0]}, index=idx)
    open_ = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)  # 10:00 New York
    closed = datetime(2026, 12, 3, 22, 0, tzinfo=UTC)  # 17:00 New York
    assert len(completed_sessions(frame, open_)) == 1
    assert len(completed_sessions(frame, closed)) == 2
    assert "^GSPC" in TICKERS and "XLK" in TICKERS


def test_outlook_endpoint(settings):
    svc = OutlookService(FakeFred(), FakePrices(), lambda: pd.Series())
    svc.get = lambda now=None: OutlookService.get(svc, NOW)  # type: ignore[method-assign]
    app = create_app(settings, outlook_service=svc)
    with TestClient(app) as c:
        body = c.get("/api/outlook").json()
    assert body["available"] is True
    assert body["range"]["ranges"][0]["label"] == "2 weeks in 3"
    assert body["odds"]["base"]["label"] == "All weeks"

    no_fred = OutlookService(None, FakePrices(), pd.Series)
    with TestClient(create_app(settings, outlook_service=no_fred)) as c:
        body = c.get("/api/outlook").json()
    assert body["available"] is False and "live data" in body["reason"]


# --- FRED release calendar ----------------------------------------------------------------------


def test_release_dates_parses_and_never_leaks_the_key(monkeypatch, caplog):
    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"release_dates": [{"date": "2026-12-10"}, {"date": "2026-11-10"}]}

    seen = {}

    def get(url, params, timeout):
        seen.update(url=url, params=params)
        return Resp()

    monkeypatch.setattr(sources.httpx, "get", get)
    out = FredClient(KEY).release_dates(10, date(2026, 11, 1), date(2026, 12, 31))
    assert out == [date(2026, 11, 10), date(2026, 12, 10)]
    assert seen["url"].endswith("/release/dates") and seen["params"]["release_id"] == 10

    def fail(url, params, timeout):
        request = sources.httpx.Request("GET", url, params=params)
        raise sources.httpx.ConnectError(f"failed: {request.url}", request=request)

    monkeypatch.setattr(sources.httpx, "get", fail)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    with pytest.raises(DataSourceError) as err:
        FredClient(KEY).release_dates(10, date(2026, 11, 1), date(2026, 12, 31))
    assert KEY not in str(err.value)
    assert all(KEY not in r.getMessage() for r in caplog.records)
