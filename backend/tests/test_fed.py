from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from app.fed.calendar import DECISION_DATES, upcoming
from app.fed.fedwatch import implied_path, next_meeting_outcomes
from app.fed.service import (
    EXPECTATIONS,
    OTHER,
    PRICE_INDEXES,
    TRIMMED_MEAN,
    FedService,
    as_of,
    contract_symbol,
    futures_months,
    taylor_rule,
)

NOV, DEC, JAN, FEB = (2026, 11), (2026, 12), (2027, 1), (2027, 2)


def test_calendar_skips_the_2027_strategy_meeting():
    assert date(2027, 10, 27) not in DECISION_DATES
    assert date(2026, 12, 9) in DECISION_DATES
    assert upcoming(date(2026, 12, 9))[0] == date(2026, 12, 9)  # decision day still upcoming
    assert list(DECISION_DATES) == sorted(DECISION_DATES)


def test_meeting_month_formula_recovers_a_25bp_hike():
    # Nov anchor 3.88; Dec 9 hike to 4.13 -> Dec average = (9*3.88 + 22*4.13) / 31
    dec_avg = (9 * 3.88 + 22 * 4.13) / 31
    start, path = implied_path({NOV: 3.88, DEC: dec_avg}, DECISION_DATES, date(2026, 11, 27), 3.9)
    assert start == 3.88  # this month's contract, not spot, when there's no decision this month
    assert path[0].decision_date == date(2026, 12, 9)
    assert path[0].rate_after == pytest.approx(4.13)
    assert path[0].change_bp == pytest.approx(25.0)


def test_no_decision_month_after_a_meeting_is_used_as_the_anchor():
    # Jan 27 decision: only 4 days after it, so Feb (no meeting) gives the post-meeting rate.
    months = {NOV: 3.88, DEC: 3.88, JAN: 3.95, FEB: 4.10}
    _, path = implied_path(months, DECISION_DATES, date(2026, 11, 27), 3.88)
    jan = next(m for m in path if m.decision_date == date(2027, 1, 27))
    assert jan.rate_after == pytest.approx(4.10)
    assert jan.cumulative_bp == pytest.approx(22.0)


def test_starting_rate_is_spot_around_a_decision_in_the_current_month():
    months = {DEC: 4.05, JAN: 4.13}
    start, path = implied_path(months, DECISION_DATES, date(2026, 12, 3), spot=3.88)
    assert start == 3.88 and path[0].decision_date == date(2026, 12, 9)
    start, path = implied_path(months, DECISION_DATES, date(2026, 12, 15), spot=4.13)
    assert start == 4.13 and path[0].decision_date == date(2027, 1, 27)


def test_day_after_a_decision_uses_the_contract_not_the_stale_spot_rate():
    # Dec 10: FRED's latest EFFR (3.88) is still Dec 9's, before the hike took effect.
    months = {DEC: (9 * 3.88 + 22 * 4.13) / 31, JAN: (27 * 4.13 + 4 * 4.29) / 31, FEB: 4.29}
    start, path = implied_path(months, DECISION_DATES, date(2026, 12, 10), 3.88, date(2026, 12, 9))
    assert start == pytest.approx(4.13)
    assert path[0].decision_date == date(2027, 1, 27)
    assert path[0].change_bp == pytest.approx(16.0)
    # Once EFFR shows the new rate, spot is used directly.
    start, _ = implied_path(months, DECISION_DATES, date(2026, 12, 11), 4.13, date(2026, 12, 10))
    assert start == 4.13


def test_path_stops_at_the_first_missing_contract():
    _, path = implied_path({NOV: 3.88, DEC: 3.88}, DECISION_DATES, date(2026, 11, 27), 3.88)
    assert [m.decision_date for m in path] == [date(2026, 12, 9)]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (24.7, [(0.0, 0.012), (25.0, 0.988)]),
        (-10.0, [(-25.0, 0.4), (0.0, 0.6)]),
        (0.0, [(0.0, 1.0)]),
        (37.5, [(25.0, 0.5), (50.0, 0.5)]),
    ],
)
def test_next_meeting_outcomes(change, expected):
    got = [(o.change_bp, round(o.probability, 3)) for o in next_meeting_outcomes(change)]
    assert got == expected


def test_contract_symbols_and_months():
    assert contract_symbol((2026, 12)) == "ZQZ26.CBT"
    assert contract_symbol((2027, 1)) == "ZQF27.CBT"
    months = futures_months(date(2026, 11, 27))
    assert months[0] == NOV and months[2] == JAN and len(months) == 16


def test_as_of_uses_the_current_quarter_of_a_projection_series():
    proj = pd.Series(
        [4.5, 4.4, 4.0], index=pd.to_datetime(["2026-07-01", "2026-10-01", "2036-10-01"])
    )
    assert as_of(proj, pd.Timestamp("2026-11-27")) == 4.4


def test_taylor_rule():
    # r* 0.5 + pi 3 + 0.5*(3-2) + 0.5*(-2*(4.0-4.5)) = 0.5 + 3 + 0.5 + 0.5
    assert taylor_rule(3.0, 4.0, 4.5, 0.5) == pytest.approx(4.5)


# --- service with fakes -------------------------------------------------------------------


def _monthly(values, start="2014-01-01") -> pd.Series:
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"))


class FakeFred:
    def __init__(self):
        n = 155  # Jan 2014 .. Nov 2026
        level = _monthly(100 * 1.0025 ** np.arange(n))  # ~3% a year
        daily = pd.date_range("2024-01-01", "2026-11-25", freq="B")
        self.data = {sid: level for sid, _ in PRICE_INDEXES.values()}
        self.data[TRIMMED_MEAN[0]] = _monthly([2.5] * n)
        self.data.update({sid: pd.Series(2.2, index=daily) for sid, _ in EXPECTATIONS.values()})
        self.data[OTHER["target_upper"]] = pd.Series(4.0, index=daily)
        self.data[OTHER["target_lower"]] = pd.Series(3.75, index=daily)
        self.data[OTHER["effr"]] = pd.Series(3.88, index=daily)
        self.data[OTHER["unrate"]] = _monthly([4.1] * n)
        self.data[OTHER["nrou"]] = pd.Series(
            [4.4, 4.0], index=pd.to_datetime(["2026-10-01", "2036-10-01"])
        )
        self.calls = 0

    def observations(self, series_id, start):
        self.calls += 1
        return self.data[series_id]


class FakeFutures:
    def __init__(self, error=None):
        self.error = error

    def month_averages(self, months):
        if self.error:
            raise self.error
        return {NOV: 3.88, DEC: (9 * 3.88 + 22 * 4.13) / 31, JAN: 4.13}


NOW = datetime(2026, 11, 27, 20, 0, tzinfo=UTC)


def test_service_builds_the_dashboard():
    fred = FakeFred()
    svc = FedService(fred, FakeFutures())
    d = svc.get(NOW)
    assert d["available"]
    assert d["policy"]["target_low"] == 3.75 and d["policy"]["effr"] == 3.88
    core = d["inflation"][0]
    assert core["key"] == "core_pce" and core["yoy"] == pytest.approx(3.04, abs=0.01)
    assert d["taylor"]["natural_unemployment"] == 4.4  # current quarter, not 2036
    nm = d["next_meeting"]
    assert nm["date"] == date(2026, 12, 9) and nm["has_projections"]
    assert [(o["change_bp"], o["target_high"]) for o in nm["outcomes"]] == [(25.0, 4.25)]
    assert d["history"][0]["date"] == date(2015, 1, 1)
    calls = fred.calls
    svc.get(NOW + timedelta(minutes=5))
    assert fred.calls == calls  # FRED memoised


def test_futures_outage_keeps_the_inflation_data():
    d = FedService(FakeFred(), FakeFutures(error=RuntimeError("down"))).get(NOW)
    assert d["available"] and d["futures_error"] and d["next_meeting"] is None
    assert d["inflation"]


def test_fred_outage_serves_the_last_good_data():
    fred = FakeFred()
    svc = FedService(fred, FakeFutures(), fred_ttl=timedelta(hours=1))
    first = svc.get(NOW)
    fred.observations = lambda *a: (_ for _ in ()).throw(RuntimeError("FRED down"))
    later = svc.get(NOW + timedelta(hours=2))
    assert later["available"] and later["as_of"] == first["as_of"]


def test_unavailable_without_fred():
    assert FedService(None, FakeFutures()).get(NOW)["available"] is False


def test_api_reports_unavailable_in_demo(client):
    body = client.get("/api/fed").json()
    assert body["available"] is False and "live" in body["reason"]


# --- tariff impact card -------------------------------------------------------------------


def _tariff_series():
    from app.fed.tariffs import DUTIES, IMPORTS

    quarters = pd.date_range("2023-01-01", "2026-07-01", freq="QS")
    # 2.5% on $3,200bn a year through 2024, then 10%, then 7% in the latest quarter.
    rates = [2.5] * 8 + [2.5, 8.0, 10.0, 11.0, 9.5, 8.0, 7.0]
    duties = pd.Series([r * 32 for r in rates], index=quarters)  # $bn SAAR
    imports = pd.Series(
        3_200_000 / 12, index=pd.date_range("2023-01-01", "2026-10-01", freq="MS")
    )  # $mn a month; Oct 2026 is a partial quarter with no duties yet
    return {DUTIES: duties, IMPORTS: imports}


def test_effective_tariff_rate_drops_partial_quarters():
    from app.fed.tariffs import DUTIES, IMPORTS, effective_tariff_rate

    s = _tariff_series()
    rate = effective_tariff_rate(s[DUTIES], s[IMPORTS].iloc[:-2])  # Sep 2026 missing too
    assert rate.index[-1] == pd.Timestamp("2026-04-01")
    assert rate.iloc[0] == pytest.approx(2.5)


def test_build_tariffs():
    from app.fed.tariffs import build_tariffs

    t = build_tariffs(_tariff_series(), core_pce_yoy=3.26)
    assert t["effective_rate"] == pytest.approx(7.0) and t["quarter"] == date(2026, 7, 1)
    assert t["previous_rate"] == pytest.approx(8.0)
    assert t["baseline_rate"] == pytest.approx(2.5) and t["baseline_year"] == 2024
    assert t["peak_rate"] == pytest.approx(11.0) and t["peak_quarter"] == date(2025, 10, 1)
    ex = t["core_pce_ex_tariffs"]  # newest estimate: 0.2-0.4 pp
    assert (ex["low"], ex["high"]) == (2.86, 3.06)
    assert t["estimates"][0]["published"] >= t["estimates"][-1]["published"]


def test_build_tariffs_without_data():
    from app.fed.tariffs import build_tariffs

    assert build_tariffs({}, 3.0) is None


def test_tariff_card_in_dashboard_and_optional():
    fred = FakeFred()
    assert FedService(fred, FakeFutures()).get(NOW)["tariffs"] is None  # series missing
    fred.data.update(_tariff_series())
    d = FedService(fred, FakeFutures()).get(NOW)
    assert d["available"] and d["tariffs"]["effective_rate"] == pytest.approx(7.0)
