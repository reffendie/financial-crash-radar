"""Scheduled market-moving events for the coming week.

Big scheduled releases reliably make a week's moves larger, though not in a predictable
direction. Release dates come from FRED's release calendar (it lists scheduled future dates);
FOMC decisions from the hard-coded Fed calendar. Release times are the agencies' standard times.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from app.fed.calendar import DECISION_DATES, SEP_DATES


@dataclass(frozen=True)
class Release:
    release_id: int  # FRED release id
    kind: str
    label: str
    time_et: str
    note: str


RELEASES: tuple[Release, ...] = (
    Release(
        10,
        "cpi",
        "Consumer prices (CPI)",
        "08:30",
        "Inflation surprises move rate expectations, and with them stocks and bonds.",
    ),
    Release(
        50,
        "jobs",
        "Jobs report (payrolls, unemployment)",
        "08:30",
        "The broadest monthly read on the economy; it also feeds the Sahm rule.",
    ),
    Release(
        54,
        "pce",
        "PCE inflation and consumer spending",
        "08:30",
        "Core PCE is the inflation measure the Fed targets.",
    ),
    Release(53, "gdp", "GDP", "08:30", "Quarterly growth estimate (advance, second or third)."),
)
WINDOW_DAYS = 7


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def upcoming_events(
    today: date,
    release_dates: dict[int, list[date]],
    days: int = WINDOW_DAYS,
    fomc: tuple[date, ...] = DECISION_DATES,
) -> list[dict]:
    """Events from today through today + days, in date order."""
    end = today + timedelta(days=days)
    events: list[dict] = []
    for d in fomc:
        if today <= d <= end:
            sep = " with new projections (dot plot)" if d in SEP_DATES else ""
            events.append(
                {
                    "date": d,
                    "time_et": "14:00",
                    "kind": "fomc",
                    "label": f"Fed rate decision{sep}",
                    "note": "Press conference at 14:30. See the Inflation & Fed page for odds.",
                }
            )
    for rel in RELEASES:
        for d in release_dates.get(rel.release_id, []):
            if today <= d <= end:
                events.append(
                    {
                        "date": d,
                        "time_et": rel.time_et,
                        "kind": rel.kind,
                        "label": rel.label,
                        "note": rel.note,
                    }
                )
    for year, month in {(today.year, today.month), (end.year, end.month)}:
        if month % 3 == 0 and today <= (d := third_friday(year, month)) <= end:
            events.append(
                {
                    "date": d,
                    "time_et": None,
                    "kind": "expiry",
                    "label": "Quarterly options and futures expiry",
                    "note": "Heavy trading volume; can add noise to prices that day.",
                }
            )
    return sorted(events, key=lambda e: (e["date"], e["time_et"] or "99"))
