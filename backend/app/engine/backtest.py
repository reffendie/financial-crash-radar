"""Backtest the composite score against what the S&P 500 actually did next.

Two complementary views:
  1. Threshold stats - when the score was above X, how often did a >=15% drawdown follow
     within ~6 months (precision), and what share of those drawdowns were flagged (recall)?
  2. Episodes - for every >=20% bear market in the data, when did the score first cross the
     alert threshold relative to the market peak (lead time)?
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

HORIZON_DAYS = 126  # ~6 months of trading days
EVENT_DRAWDOWN = -0.15
BEAR_DRAWDOWN = -0.20
LOOKBACK_DAYS = 252  # how far before a peak an alert can count as "early warning"


def forward_drawdown(spx: pd.Series, horizon: int = HORIZON_DAYS) -> pd.Series:
    """Worst return from today's close over the next `horizon` trading days (NaN at the end)."""
    future_min = spx[::-1].rolling(horizon, min_periods=horizon).min()[::-1].shift(-1)
    return future_min / spx - 1


@dataclass
class ThresholdStat:
    threshold: float
    pct_time_signaled: float
    precision: float | None
    recall: float | None
    lift: float | None


@dataclass
class Episode:
    peak_date: str
    trough_date: str
    drawdown_pct: float
    score_at_peak: float | None
    max_score_before_trough: float | None
    first_alert_date: str | None
    lead_days: int | None  # trading days before the peak (negative = alert came after peak)


def threshold_stats(
    score: pd.Series, spx: pd.Series, thresholds: list[float]
) -> list[ThresholdStat]:
    fwd = forward_drawdown(spx)
    df = pd.DataFrame({"score": score, "fwd": fwd}).dropna()
    if df.empty:
        return []
    event = df["fwd"] <= EVENT_DRAWDOWN
    base_rate = event.mean()
    stats = []
    for th in thresholds:
        signal = df["score"] >= th
        precision = event[signal].mean() if signal.any() else None
        recall = signal[event].mean() if event.any() else None
        stats.append(
            ThresholdStat(
                threshold=th,
                pct_time_signaled=round(float(signal.mean()) * 100, 1),
                precision=None if precision is None else round(float(precision) * 100, 1),
                recall=None if recall is None else round(float(recall) * 100, 1),
                lift=None
                if precision is None or base_rate == 0
                else round(float(precision / base_rate), 2),
            )
        )
    return stats


def find_bear_markets(
    spx: pd.Series, threshold: float = BEAR_DRAWDOWN
) -> list[tuple[int, int, float]]:
    """Return (peak_idx, trough_idx, drawdown) for each peak-to-trough decline beyond threshold."""
    prices = spx.to_numpy()
    episodes: list[tuple[int, int, float]] = []
    peak_i, i, n = 0, 0, len(prices)
    while i < n:
        if prices[i] >= prices[peak_i]:
            peak_i = i
        elif prices[i] / prices[peak_i] - 1 <= threshold:
            # in a bear market: find the trough before price recovers to the old peak
            j = i
            trough_i = i
            while j < n and prices[j] < prices[peak_i]:
                if prices[j] < prices[trough_i]:
                    trough_i = j
                j += 1
            episodes.append((peak_i, trough_i, float(prices[trough_i] / prices[peak_i] - 1)))
            peak_i = j if j < n else n - 1
            i = j
            continue
        i += 1
    return episodes


def episodes(score: pd.Series, spx: pd.Series, alert_threshold: float) -> list[Episode]:
    spx = spx.dropna()
    score = score.reindex(spx.index)
    dates = spx.index
    out = []
    for peak_i, trough_i, dd in find_bear_markets(spx):
        if score.iloc[: trough_i + 1].notna().sum() == 0:
            continue  # no score history yet for this episode
        window = score.iloc[max(0, peak_i - LOOKBACK_DAYS) : trough_i + 1]
        alerts = window[window >= alert_threshold]
        first_alert = alerts.index[0] if not alerts.empty else None
        lead = None
        if first_alert is not None:
            lead = int(peak_i - dates.get_loc(first_alert))
        at_peak = score.iloc[peak_i]
        out.append(
            Episode(
                peak_date=dates[peak_i].date().isoformat(),
                trough_date=dates[trough_i].date().isoformat(),
                drawdown_pct=round(dd * 100, 1),
                score_at_peak=None if np.isnan(at_peak) else round(float(at_peak), 1),
                max_score_before_trough=None
                if window.dropna().empty
                else round(float(window.max()), 1),
                first_alert_date=None if first_alert is None else first_alert.date().isoformat(),
                lead_days=lead,
            )
        )
    return out


def run_backtest(score: pd.Series, spx: pd.Series, alert_threshold: float) -> dict:
    valid = score.dropna()
    fwd = forward_drawdown(spx)
    labelled = pd.DataFrame({"s": score, "f": fwd}).dropna()
    return {
        "horizon_days": HORIZON_DAYS,
        "event_drawdown_pct": EVENT_DRAWDOWN * 100,
        "alert_threshold": alert_threshold,
        "period_start": None if valid.empty else valid.index[0].date().isoformat(),
        "period_end": None if valid.empty else valid.index[-1].date().isoformat(),
        "base_rate_pct": None
        if labelled.empty
        else round(float((labelled["f"] <= EVENT_DRAWDOWN).mean()) * 100, 1),
        "thresholds": [asdict(s) for s in threshold_stats(score, spx, [30, 40, 50, 60, 70])],
        "episodes": [asdict(e) for e in episodes(score, spx, alert_threshold)],
    }
