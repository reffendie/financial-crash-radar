"""FOMC policy-decision dates (the second day of each meeting, when the decision is announced).

Sources (checked 2026-11-27):
* 2026: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
* 2027 + Jan 2028: https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm
  ("revised tentative schedule", last update 2026-11-12)

Dates are tentative until confirmed at the preceding meeting. The October 26-27, 2027 meeting is
a monetary policy strategy meeting with no policy decision, so it is not listed. Update this list
when the Fed publishes a new schedule (usually each summer for the following year).
"""

from __future__ import annotations

from datetime import date

DECISION_DATES: tuple[date, ...] = (
    # 2026
    date(2026, 1, 28),
    date(2026, 3, 18),
    date(2026, 4, 29),
    date(2026, 6, 17),
    date(2026, 7, 29),
    date(2026, 9, 16),
    date(2026, 10, 28),
    date(2026, 12, 9),
    # 2027 (Oct 26-27 strategy meeting: no decision)
    date(2027, 1, 27),
    date(2027, 3, 17),
    date(2027, 4, 28),
    date(2027, 6, 9),
    date(2027, 7, 28),
    date(2027, 9, 15),
    date(2027, 11, 17),
    # 2028
    date(2028, 1, 26),
)

# Meetings that publish a Summary of Economic Projections (the "dot plot").
SEP_DATES: frozenset[date] = frozenset(
    {date(2026, 3, 18), date(2026, 6, 17), date(2026, 9, 16), date(2026, 12, 9)}
)


def upcoming(today: date, dates: tuple[date, ...] = DECISION_DATES) -> list[date]:
    """Decision dates on or after `today` (a decision announced today is still upcoming)."""
    return [d for d in dates if d >= today]
