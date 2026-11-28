"""Market-implied FOMC path from 30-day fed funds futures (the CME FedWatch method).

A fed funds futures contract settles at 100 minus the *average* effective fed funds rate
(EFFR) over its calendar month. For a month with a decision on day d of N days:

    month average = (d / N) * rate before + ((N - d) / N) * rate after

(the new rate takes effect the day after the decision). Rates chain month to month. Where the
month after a meeting has no decision, its contract is the cleanest read of the post-meeting
rate, so it is used as an anchor. Everything is in EFFR terms; the target range moves by the
same number of basis points.

Probabilities are given only for the next meeting, as the split between the two nearest
25 bp outcomes. Later meetings show the implied rate path, not probabilities.
"""

from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from datetime import date

STEP_BP = 25.0


@dataclass(frozen=True)
class MeetingImplied:
    decision_date: date
    rate_before: float  # implied EFFR, %
    rate_after: float
    change_bp: float  # expected change at this meeting
    cumulative_bp: float  # expected change from the starting rate


@dataclass(frozen=True)
class Outcome:
    change_bp: float  # multiple of 25 bp
    probability: float  # 0..1


def month_key(d: date) -> tuple[int, int]:
    return (d.year, d.month)


def _next_month(ym: tuple[int, int]) -> tuple[int, int]:
    y, m = ym
    return (y + 1, 1) if m == 12 else (y, m + 1)


def implied_path(
    month_avg: dict[tuple[int, int], float],
    decisions: list[date] | tuple[date, ...],
    today: date,
    spot: float,
    spot_date: date | None = None,
) -> tuple[float, list[MeetingImplied]]:
    """Return (starting rate, implied rate around each upcoming decision).

    `month_avg` maps (year, month) -> implied average EFFR in % (100 - futures price).
    `decisions` may include past dates; only decisions on or after `today` are reported.
    `spot` is the latest EFFR (dated `spot_date`), used as the starting rate when this month's
    contract can't be (a decision later this month, or one already made this month). FRED
    publishes EFFR a day late and a new rate takes effect the day after the decision, so just
    after a decision `spot` can still be the old rate; the post-decision rate is then derived
    from this month's contract instead. Stops at the first month without a contract.
    """
    by_month: dict[tuple[int, int], date] = {month_key(d): d for d in decisions}
    ym = month_key(today)
    this_month = by_month.get(ym)
    if this_month is None:
        start = month_avg.get(ym, spot)  # no decision this month: its contract is the anchor
        ym = _next_month(ym)
    elif this_month < today:
        n, d = calendar.monthrange(*ym)[1], this_month.day
        stale = spot_date is not None and spot_date <= this_month
        if stale and ym in month_avg and d < n:
            start = (n * month_avg[ym] - d * spot) / (n - d)  # spot is the pre-decision rate
        else:
            start = spot  # this month's decision is already in the spot rate
        ym = _next_month(ym)
    else:
        start = spot  # decision later this month: today's rate is the "before" rate
    current = start
    out: list[MeetingImplied] = []
    while ym in month_avg:
        avg = month_avg[ym]
        decision = by_month.get(ym)
        if decision is None:
            current = avg
        else:
            n = calendar.monthrange(*ym)[1]
            d = decision.day
            nxt = _next_month(ym)
            if nxt in month_avg and nxt not in by_month:
                after = month_avg[nxt]  # clean anchor: next month has no decision
            elif d < n:
                after = (n * avg - d * current) / (n - d)
            else:
                break  # decision on the last day with no later anchor: not identifiable
            out.append(
                MeetingImplied(
                    decision_date=decision,
                    rate_before=current,
                    rate_after=after,
                    change_bp=(after - current) * 100,
                    cumulative_bp=(after - start) * 100,
                )
            )
            current = after
        ym = _next_month(ym)
    return start, out


def next_meeting_outcomes(change_bp: float) -> list[Outcome]:
    """Split an expected change between the two nearest multiples of 25 bp."""
    steps = change_bp / STEP_BP
    lower = math.floor(steps)
    p_upper = steps - lower
    outcomes = [Outcome(lower * STEP_BP, 1 - p_upper), Outcome((lower + 1) * STEP_BP, p_upper)]
    return [o for o in outcomes if o.probability > 0.0005]
