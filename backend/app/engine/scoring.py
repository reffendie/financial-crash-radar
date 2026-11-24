"""Combine indicator sub-scores into the composite crash-risk score."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.indicators import INDICATORS, Indicator

BANDS: tuple[tuple[float, str], ...] = (
    (25, "low"),
    (50, "elevated"),
    (70, "high"),
    (101, "severe"),
)


def band_for(score: float | None) -> str | None:
    if score is None or np.isnan(score):
        return None
    for upper, label in BANDS:
        if score < upper:
            return label
    return "severe"


@dataclass(frozen=True)
class ScoreResult:
    values: pd.DataFrame  # raw indicator readings, one column per indicator key
    scores: pd.DataFrame  # 0-100 sub-scores, one column per indicator key
    composite: pd.Series
    trigger: pd.Series
    fragility: pd.Series
    coverage: pd.Series  # share of total weight with data available on each date


def _weighted(
    scores: pd.DataFrame, indicators: tuple[Indicator, ...]
) -> tuple[pd.Series, pd.Series]:
    """Weighted mean over available sub-scores (weights renormalised), plus coverage."""
    weights = pd.Series({i.key: i.weight for i in indicators})
    sub = scores[weights.index]
    available = sub.notna()
    w = available.mul(weights, axis=1)
    weight_sum = w.sum(axis=1)
    mean = (sub.fillna(0) * w).sum(axis=1) / weight_sum.replace(0, np.nan)
    return mean, weight_sum / weights.sum()


def compute_scores(frame: pd.DataFrame, min_coverage: float = 0.5) -> ScoreResult:
    values, scores = {}, {}
    for ind in INDICATORS:
        res = ind.compute(frame)
        values[ind.key] = res.value
        scores[ind.key] = res.score
    values_df = pd.DataFrame(values, index=frame.index)
    scores_df = pd.DataFrame(scores, index=frame.index)

    composite, coverage = _weighted(scores_df, INDICATORS)
    composite = composite.where(coverage >= min_coverage)

    groups = {}
    for group in ("trigger", "fragility"):
        members = tuple(i for i in INDICATORS if i.group == group)
        g_score, g_cov = _weighted(scores_df, members)
        groups[group] = g_score.where(g_cov >= min_coverage)

    return ScoreResult(
        values=values_df,
        scores=scores_df,
        composite=composite,
        trigger=groups["trigger"],
        fragility=groups["fragility"],
        coverage=coverage,
    )
