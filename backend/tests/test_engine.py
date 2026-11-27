from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.data.demo import DemoDataSource
from app.engine.backtest import (
    band_stats,
    episodes,
    find_bear_markets,
    forward_drawdown,
    run_backtest,
    sustained_alerts,
)
from app.engine.frame import build_frame
from app.engine.scoring import band_for, compute_scores
from app.indicators import INDICATORS
from app.indicators.definitions import INDICATORS as DEFS
from app.indicators.definitions import ramp


def test_ramp_both_directions():
    x = pd.Series([10.0, 15, 25, 35, 50])
    assert ramp(x, 15, 35).tolist() == [0, 0, 50, 100, 100]
    y = pd.Series([0.1, 0.0, -0.05, -0.1, -0.3])
    assert ramp(y, 0.0, -0.1).round(6).tolist() == [0, 0, 50, 100, 100]


def test_weights_sum_to_one():
    assert sum(i.weight for i in INDICATORS) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("score", "band"),
    [
        (0, "low"),
        (24.9, "low"),
        (25, "elevated"),
        (55, "high"),
        (70, "severe"),
        (100, "severe"),
        (None, None),
        (float("nan"), None),
    ],
)
def test_bands(score, band):
    assert band_for(score) == band


def test_frame_applies_publication_lag_without_lookahead():
    days = pd.bdate_range("2024-01-01", "2024-06-28")
    spx = pd.Series(np.linspace(100, 110, len(days)), index=days)
    gdp = pd.Series([100.0, 200.0], index=pd.to_datetime(["2024-01-01", "2024-04-01"]))
    frame = build_frame({"spx": spx, "gdp": gdp})
    # GDP for Q1 (dated Jan 1) has a 120-day lag -> not visible until ~Apr 30
    assert frame.loc["2024-04-15", "gdp"] != frame.loc["2024-04-15", "gdp"]  # NaN
    assert frame.loc["2024-05-01", "gdp"] == 100.0
    assert frame.loc["2024-06-28", "gdp"] == 100.0  # Q2 value not public until late July


def test_frame_does_not_shift_release_dated_series():
    days = pd.bdate_range("2024-01-01", "2024-06-28")
    spx = pd.Series(np.linspace(100, 110, len(days)), index=days)
    # ALFRED-style: already indexed by the date each value was released
    gdp = pd.Series([100.0], index=pd.to_datetime(["2024-04-25"]))
    nfci = pd.Series([0.1], index=pd.to_datetime(["2024-04-01"]))
    frame = build_frame({"spx": spx, "gdp": gdp, "nfci": nfci}, release_dated=frozenset({"gdp"}))
    assert frame.loc["2024-04-25", "gdp"] == 100.0  # no extra 120-day shift
    assert frame.loc["2024-04-24", "gdp"] != frame.loc["2024-04-24", "gdp"]  # NaN before release
    # Series not marked as release-dated still get their publication lag (NFCI: 5 days)
    assert frame.loc["2024-04-04", "nfci"] != frame.loc["2024-04-04", "nfci"]
    assert frame.loc["2024-04-08", "nfci"] == 0.1


def test_forward_drawdown():
    spx = pd.Series([100, 90, 80, 120, 130, 140.0])
    fwd = forward_drawdown(spx, horizon=2)
    assert fwd.iloc[0] == pytest.approx(-0.2)  # min of next 2 = 80
    assert np.isnan(fwd.iloc[-1])


def test_find_bear_markets():
    prices = pd.Series([100, 110, 80, 70, 90, 115, 120, 100, 119.0])
    eps = find_bear_markets(prices, threshold=-0.2)
    assert eps == [(1, 3, pytest.approx(70 / 110 - 1))]


def test_demo_pipeline_scores_are_bounded_and_rise_in_stress():
    raw = DemoDataSource(end=date(2026, 6, 30)).fetch(date(1990, 1, 1))
    frame = build_frame(raw)
    res = compute_scores(frame)
    comp = res.composite.dropna()
    assert comp.between(0, 100).all()
    assert res.coverage.max() == pytest.approx(1.0)
    # During demo crash windows the score must be far above its median
    assert comp.max() > 70
    assert comp.median() < 30
    bt = run_backtest(res.composite, frame["spx"], 50)
    assert bt["episodes"], "demo data contains bear markets"
    assert {t["threshold"] for t in bt["thresholds"]} == {30, 40, 50, 60, 70}


def test_missing_indicator_renormalises_weights():
    raw = DemoDataSource(end=date(2026, 6, 30)).fetch(date(2010, 1, 1))
    raw.pop("vix3m")
    res = compute_scores(build_frame(raw))
    assert res.scores["vix_term"].isna().all()
    assert res.coverage.iloc[-1] == pytest.approx(0.90)
    assert res.composite.dropna().between(0, 100).all()


def _indicator(key: str):
    return next(i for i in DEFS if i.key == key)


def _steps(*segments: tuple[int, float]) -> pd.Series:
    """Business-day series built from (length, value) segments."""
    values = np.concatenate([np.full(n, v) for n, v in segments])
    return pd.Series(values, index=pd.bdate_range("2000-01-03", periods=len(values)))


def test_sahm_scores_rising_unemployment_but_not_the_recovery():
    # calm -> recession spike to 2.0 -> clear recovery (1.4 = 0.6 below the 1-year peak)
    sahm = _steps((100, 0.0), (60, 0.6), (60, 2.0), (60, 1.8), (60, 1.4))
    score = _indicator("sahm").compute(pd.DataFrame({"sahm": sahm})).score
    assert score.iloc[50] == 0  # calm
    assert score.iloc[130] == 100  # recession signal (0.6 >= 0.5)
    assert score.iloc[250] == 100  # still near the peak: not yet a recovery
    assert score.iloc[-1] == 0  # fallen 0.6 from the peak: echo suppressed


def test_yield_curve_forgets_inversion_after_recovery_but_rearms_on_new_inversion():
    n_inv, n_rec, n_new = 120, 300, 80
    curve = _steps((100, 1.0), (n_inv, -0.5), (n_rec, 1.5), (n_new, -0.2), (60, 1.0))
    # Sahm: recession during the steepening, then recovery well before the new inversion
    sahm = _steps((100 + n_inv, 0.0), (100, 1.5), (200, 0.5), (n_new + 60, 0.5))
    df = pd.DataFrame({"t10y3m": curve, "sahm": sahm})
    score = _indicator("yield_curve").compute(df).score
    steep_during_recession = 100 + n_inv + 50
    after_recovery = 100 + n_inv + n_rec - 5
    after_new_inversion = len(curve) - 10
    assert score.iloc[steep_during_recession] >= 50  # memory of the inversion still active
    assert score.iloc[after_recovery] == 0  # recession over: inversion forgotten
    assert score.iloc[after_new_inversion] >= 50  # a new inversion re-arms the memory


def test_credit_scores_widening_from_a_low_base_not_a_fixed_level():
    # Two years near 1.6%, then a widening to 2.4% (below the old fixed 2.0-3.5% scale's midpoint)
    low_base = _steps((504, 1.6), (130, 2.4))
    score = _indicator("credit").compute(pd.DataFrame({"baa10y": low_base})).score
    assert score.iloc[500] == 0  # flat at its 2-year low: calm
    assert score.iloc[-1] == pytest.approx(50 * (0.8 - 0.25) / 1.25)  # 0.8 above the 2-year low
    # A permanently high but flat spread stops scoring once it becomes the new 2-year low
    high_flat = _steps((800, 3.5))
    score = _indicator("credit").compute(pd.DataFrame({"baa10y": high_flat})).score
    assert score.dropna().iloc[-1] == 0


def test_band_stats_cover_every_scored_day():
    raw = DemoDataSource(end=date(2026, 6, 30)).fetch(date(1995, 1, 1))
    frame = build_frame(raw)
    comp = compute_scores(frame).composite
    bands = band_stats(comp, frame["spx"])
    assert [(b.lower, b.upper) for b in bands] == [(0, 25), (25, 50), (50, 60), (60, 70), (70, 101)]
    labelled = pd.DataFrame({"s": comp, "f": forward_drawdown(frame["spx"])}).dropna()
    assert sum(b.days for b in bands) == len(labelled)
    assert all(b.periods <= b.days for b in bands)


def test_valuation_has_no_lookahead_when_history_is_truncated():
    raw = DemoDataSource(end=date(2026, 6, 30)).fetch(date(1995, 1, 1))
    full = _indicator("valuation").compute(build_frame(raw))
    cut = pd.Timestamp("2015-06-30")
    truncated = build_frame({k: s[s.index <= cut] for k, s in raw.items()})
    part = _indicator("valuation").compute(truncated)
    pd.testing.assert_series_equal(full.value[:cut], part.value[:cut], check_names=False)
    pd.testing.assert_series_equal(full.score[:cut], part.score[:cut], check_names=False)


def test_valuation_moves_daily_with_the_market():
    raw = DemoDataSource(end=date(2026, 6, 30)).fetch(date(1995, 1, 1))
    frame = build_frame(raw)
    value = _indicator("valuation").compute(frame).value.dropna()
    # between quarterly releases the reading now changes from day to day
    assert value.diff().ne(0).mean() > 0.9
    ratio = value / frame["spx"].reindex(value.index)
    changed = ratio.pct_change().abs() > 1e-9  # ...and only because the S&P 500 moved
    assert changed.mean() < 0.05


def test_sustained_alerts_ignore_short_spikes():
    score = pd.Series([10, 60, 10, 55, 56, 57, 58, 10, 70, 70.0])
    assert sustained_alerts(score, 50, min_days=3).tolist() == [
        False,
        False,
        False,
        True,
        True,
        True,
        True,
        False,
        False,
        False,
    ]


def test_episode_lead_ignores_one_day_spike():
    days = pd.bdate_range("2020-01-01", periods=400)
    prices = np.concatenate([np.linspace(100, 120, 300), np.linspace(120, 80, 100)])
    spx = pd.Series(prices, index=days)
    score = pd.Series(10.0, index=days)
    score.iloc[100] = 90  # one-day spike, 200 days before the peak (day 300, the last 120)
    score.iloc[290:300] = 60  # sustained alert, 10 days before the peak
    (ep,) = episodes(score, spx, alert_threshold=50)
    assert ep.lead_days == 10
