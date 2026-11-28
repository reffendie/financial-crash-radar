"""Split a change in the composite score into per-indicator contributions.

The composite is a weighted mean over the indicators that have a score that day:
    composite = sum(w_i * s_i) / W,   W = sum of weights with data.
So the change between two days splits exactly as
    contribution_i = w_i * s_i,now / W_now - w_i * s_i,then / W_then
(a missing score counts as 0 with its weight left out of W). The contributions add up to the
change in the composite, up to rounding of the stored sub-scores.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from app.indicators.definitions import Indicator


def _weighted_terms(scores: Mapping[str, float | None], indicators: Iterable[Indicator]) -> dict:
    inds = [i for i in indicators if scores.get(i.key) is not None]
    total = sum(i.weight for i in inds)
    if total == 0:
        return {}
    return {i.key: i.weight * scores[i.key] / total for i in inds}


def contributions(
    then: Mapping[str, float | None],
    now: Mapping[str, float | None],
    indicators: Iterable[Indicator],
) -> dict[str, float]:
    """Points each indicator added to (+) or removed from (-) the composite between two days."""
    indicators = list(indicators)
    a, b = _weighted_terms(then, indicators), _weighted_terms(now, indicators)
    return {i.key: b.get(i.key, 0.0) - a.get(i.key, 0.0) for i in indicators}
