from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from app.recession import model as M
from app.recession.drivers import DRIVERS, build_drivers, status
from app.recession.markets import Kalshi, MarketQuote, Polymarket
from app.recession.service import RecessionService

P = lambda s: pd.Period(s, "M")  # noqa: E731


def monthly(values, start="2000-01") -> pd.Series:
    return pd.Series(values, index=pd.period_range(start, periods=len(values), freq="M"))


# --- model math -----------------------------------------------------------------------------


def test_nyfed_formula_matches_published_values():
    # Bond-equivalent spreads: Oct 2026 0.981 -> 12.4%, May 2023 -1.71 -> 70.9% (NY Fed).
    probs = M.nyfed_probability(pd.Series([0.981, -1.71]))
    assert probs.tolist() == pytest.approx([0.124, 0.709], abs=0.002)
    assert M.bond_equivalent(5.0) > 5.0  # bond-equivalent yield is above the discount yield


def test_start_targets_drop_recession_months_and_unknown_tail():
    usrec = monthly([0] * 10 + [1, 1, 1] + [0] * 11)  # recession starts at index 10 (2000-11)
    y = M.start_targets(usrec, h=6, last_known=P("2001-12"))
    assert y[P("2000-05")] == 1 and y[P("2000-10")] == 1  # start within 6 months
    assert y[P("2000-04")] == 0  # start is 7 months away
    assert y[P("2000-11") : P("2001-01")].isna().all()  # already in recession
    assert y[P("2001-07") :].isna().all()  # outcome not yet known
    assert y[P("2001-02")] == 0


def test_realtime_path_only_uses_labels_known_at_the_time(monkeypatch):
    idx = pd.period_range("1968-01", "1990-12", freq="M")
    spread = pd.Series(np.sin(np.arange(len(idx)) / 9), index=idx)
    y = pd.Series((spread < -0.5).astype(float), index=idx)
    seen = []
    real_fit = M.fit_logit

    def spy(X, yy, ridge=M.RIDGE):
        seen.append(len(yy))
        return real_fit(X, yy, ridge)

    monkeypatch.setattr(M, "fit_logit", spy)
    path = M.realtime_path(spread, y, h=12)
    first = path.index[0]
    # labels for t are usable at T only once t + 12 + 12 <= T
    assert seen[0] == len(y[: first - 24])
    assert ((path >= 0) & (path <= 1)).all()


def test_scorecard_warnings_and_false_alarms():
    idx = pd.period_range("1985-01", "1995-12", freq="M")
    usrec = pd.Series(0, index=idx)
    usrec[P("1990-08") : P("1991-03")] = 1
    path = pd.Series(0.1, index=idx)
    path[P("1989-06") : P("1990-07")] = 0.7  # warning 14 months ahead
    path[P("1986-01") : P("1986-03")] = 0.6  # nothing follows: false alarm
    y = M.start_targets(usrec, 12, P("1995-12"))
    path[P("1995-06") : P("1995-08")] = 0.8  # too recent to judge
    card = M.scorecard(path, y, usrec, 12, last_known=P("1995-12"))
    assert card["warnings"] == [{"start": P("1990-08"), "months_ahead": 14}]
    assert [f["start"] for f in card["false_alarms"]] == [P("1986-01")]
    assert [f["start"] for f in card["pending_alarms"]] == [P("1995-06")]
    assert 0 < card["alarm_hit_rate"] < 1


# --- markets ----------------------------------------------------------------------------------


class Resp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def test_kalshi_uses_the_bid_ask_midpoint(monkeypatch):
    data = {
        "markets": [
            {
                "title": "Will there be a recession in 2027?",
                "yes_bid_dollars": "0.2200",
                "yes_ask_dollars": "0.2400",
                "last_price_dollars": "0.3000",
                "volume_24h_fp": "1455.1",
                "close_time": "2028-01-31T13:25:00Z",
            }
        ]
    }
    monkeypatch.setattr("app.recession.markets.httpx.get", lambda *a, **k: Resp(data))
    [q] = Kalshi().fetch()
    assert q.probability == pytest.approx(0.23) and q.closes.year == 2028


@pytest.mark.parametrize(
    ("bid", "ask", "expected"),
    [("0.0000", "0.0200", 0.01), ("0.0100", "0.9900", 0.07), ("0.2200", "0.2400", 0.23)],
)
def test_kalshi_zero_bid_counts_and_empty_books_fall_back(monkeypatch, bid, ask, expected):
    market = {
        "title": "Recession?",
        "yes_bid_dollars": bid,
        "yes_ask_dollars": ask,
        "last_price_dollars": "0.0700",
        "close_time": "2028-01-31T13:25:00Z",
    }
    monkeypatch.setattr(
        "app.recession.markets.httpx.get", lambda *a, **k: Resp({"markets": [market]})
    )
    assert Kalshi().fetch()[0].probability == pytest.approx(expected)


def test_polymarket_keeps_only_plain_recession_markets(monkeypatch):
    def ev(slug, question, n=1, closed=False):
        m = {
            "question": question,
            "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps(["0.355", "0.645"]),
            "endDate": "2027-12-31T23:59:00Z",
        }
        return {"slug": slug, "closed": closed, "markets": [m] * n}

    data = {
        "events": [
            ev("us-recession-by-end-of-2027-123", "US recession by end of 2027?"),
            ev("dem-sweep-and-us-recession-by-end-of-2027", "Dem sweep and recession?", n=2),
            ev("us-recession-by-end-of-2025", "US recession by end of 2025?", closed=True),
        ]
    }
    monkeypatch.setattr("app.recession.markets.httpx.get", lambda *a, **k: Resp(data))
    [q] = Polymarket().fetch()
    assert q.question == "US recession by end of 2027?" and q.probability == pytest.approx(0.355)


# --- service ----------------------------------------------------------------------------------


class FakeFred:
    def __init__(self):
        months = pd.date_range("1960-01-01", "2026-10-01", freq="MS")
        n = len(months)
        spread = 1.5 * np.sin(np.arange(n) / 20)
        rec = np.zeros(n, dtype=int)
        for k in range(len(rec)):
            if spread[max(0, k - 14)] < -1.0 and spread[k] > -1.0:
                rec[k : k + 8] = 1
        daily = pd.date_range("2026-11-02", "2026-11-25", freq="B")
        self.data = {
            "GS10": pd.Series(4 + spread / 2, index=months),
            "TB3MS": pd.Series(4 - spread / 2, index=months),
            "USREC": pd.Series(rec[:n], index=months),
            "DGS10": pd.Series(4.1, index=daily),
            "DTB3": pd.Series(3.6, index=daily),
        }
        self.calls = 0

    def observations(self, series_id, start):
        self.calls += 1
        return self.data[series_id]


class FakeMarket:
    def __init__(self, name, prob=0.3, error=None, closes=datetime(2028, 1, 31, tzinfo=UTC)):
        self.name, self.prob, self.error, self.closes = name, prob, error, closes

    def fetch(self):
        if self.error:
            raise self.error
        return [
            MarketQuote(
                self.name,
                "Recession in 2027?",
                "rules",
                self.closes,
                self.prob,
                None,
                None,
                None,
                "https://example.test",
            )
        ]


NOW = datetime(2026, 11, 27, 20, 0, tzinfo=UTC)


def test_service_builds_the_page_and_memoises():
    fred = FakeFred()
    svc = RecessionService(fred, [FakeMarket("Kalshi"), FakeMarket("Polymarket", 0.35)])
    d = svc.get(NOW)
    assert d["available"] and d["as_of"] == date(2026, 11, 1)
    assert d["spread"] == pytest.approx(0.5)  # current month from the daily series
    assert 0 <= d["model"]["probability_12m"] <= 1 and d["nyfed"]["target_month"] == date(
        2027, 11, 1
    )
    assert d["model"]["labels_known_through"] == date(2025, 11, 1)
    assert [m["venue"] for m in d["markets"]] == ["Kalshi", "Polymarket"]
    assert d["history"][0]["date"] >= date(1985, 1, 1)
    calls = fred.calls
    svc.get(NOW + timedelta(minutes=30))
    assert fred.calls == calls


def test_one_market_outage_keeps_the_other_and_the_last_good_quotes():
    kalshi = FakeMarket("Kalshi")
    svc = RecessionService(FakeFred(), [kalshi, FakeMarket("Polymarket")])
    svc.get(NOW)
    kalshi.error = RuntimeError("down")
    d = svc.get(NOW + timedelta(minutes=15))
    assert {m["venue"] for m in d["markets"]} == {"Kalshi", "Polymarket"}  # Kalshi: last good
    assert d["market_errors"] == ["Could not fetch Kalshi right now."]


def test_outage_fallback_drops_markets_that_have_closed():
    kalshi = FakeMarket("Kalshi", closes=NOW + timedelta(minutes=12))
    svc = RecessionService(FakeFred(), [kalshi])
    assert len(svc.get(NOW)["markets"]) == 1
    kalshi.error = RuntimeError("down")
    assert svc.get(NOW + timedelta(minutes=15))["markets"] == []


def test_early_in_a_month_the_latest_month_with_data_is_shown():
    # Dec 1: no December yields yet, so the page reports November rather than relabelling it.
    d = RecessionService(FakeFred(), []).get(datetime(2026, 12, 1, 15, 0, tzinfo=UTC))
    assert d["as_of"] == date(2026, 11, 1) and d["nyfed"]["month"] == date(2026, 11, 1)
    assert d["history"][-1]["date"] == date(2026, 11, 1)


def test_fred_outage_serves_the_last_good_model():
    fred = FakeFred()
    svc = RecessionService(fred, [], model_ttl=timedelta(hours=1))
    first = svc.get(NOW)
    fred.observations = lambda *a: (_ for _ in ()).throw(RuntimeError("FRED down"))
    later = svc.get(NOW + timedelta(hours=2))
    assert later["available"] and later["as_of"] == first["as_of"]
    assert RecessionService(fred, []).get(NOW)["available"] is False


def test_api_reports_unavailable_in_demo(client):
    body = client.get("/api/recession").json()
    assert body["available"] is False and "live" in body["reason"]


# --- drivers ----------------------------------------------------------------------------------


def test_driver_status_respects_direction():
    oil = next(d for d in DRIVERS if d.key == "oil")  # higher is worse
    permits = next(d for d in DRIVERS if d.key == "permits")  # lower is worse
    assert [status(oil, v) for v in (10, 25, 60, None)] == ["calm", "watch", "stressed", "no data"]
    assert [status(permits, v) for v in (5, -10, -25)] == ["calm", "watch", "stressed"]


def test_build_drivers_reads_now_year_ago_and_pre_recession():
    months = pd.date_range("1990-01-01", "2026-10-01", freq="MS")
    usrec = pd.Series(0, index=pd.period_range("1990-01", "2026-10", freq="M"))
    usrec[P("2008-01") : P("2009-06")] = 1
    usrec[P("2020-03") : P("2020-04")] = 1
    sentiment = pd.Series(80.0, index=months)
    sentiment[months >= "2026-01-01"] = 50.0
    sentiment[(months == "2007-07-01")] = 70.0  # 6 months before Jan 2008
    sentiment[(months == "2019-09-01")] = 90.0  # 6 months before Mar 2020
    rows = {r["key"]: r for r in build_drivers({"UMCSENT": sentiment}, usrec)}
    s = rows["sentiment"]
    assert s["value"] == 50 and s["status"] == "stressed" and s["date"] == date(2026, 10, 1)
    assert s["year_ago"] == 80
    assert s["pre_recession_median"] == 80 and s["pre_recession_n"] == 2
    assert rows["oil"]["status"] == "no data"  # its series wasn't supplied


def test_service_reports_missing_driver_series():
    d = RecessionService(FakeFred(), []).get(NOW)
    assert len(d["drivers"]) == len(DRIVERS)
    assert "WTISPLC" in d["drivers_missing"] and all(r["status"] == "no data" for r in d["drivers"])
