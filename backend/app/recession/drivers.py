"""Recession drivers: the economic forces that have caused past US recessions, with today's reading.

A monitor, not a model: nothing here is fitted, scored or fed into any probability. Each driver has
fixed "watch" and "stressed" lines set from economic history (not tuned to a backtest), and the
page shows its typical reading 6 months before past NBER recessions for context. Values use
today's (revised) FRED data, which is fine for monitoring but would not be for a backtest.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import pandas as pd

from app.recession.model import monthly_rate, recession_starts, to_monthly

PRE_RECESSION_MONTHS = 6

# Series the drivers need: monthly/weekly/quarterly from 1960, daily ones only for recent months.
DRIVER_SERIES = (
    "FEDFUNDS", "PCEPILFE", "WTISPLC", "DRTSCILM", "TOTBKCR", "PERMIT", "NEWORDER", "CP",
    "TEMPHELPS", "AWHMAN", "ICSA", "UMCSENT",
)  # fmt: skip
DRIVER_DAILY = ("EFFR", "DCOILWTICO")


def _yoy(m: pd.Series, n: int = 12) -> pd.Series:
    return (m / m.shift(n) - 1) * 100


def _monthly_index(s: pd.Series) -> pd.Series:
    """Quarterly/irregular monthly series -> gap-free monthly series, carried forward."""
    s = s.dropna()
    idx = pd.period_range(s.index.min(), s.index.max(), freq="M")
    return s.reindex(idx).ffill()


def fed_funds(s: dict[str, pd.Series]) -> pd.Series:
    return monthly_rate(s["FEDFUNDS"], s["EFFR"])


def real_rate(s):
    ff = fed_funds(s)
    core = _yoy(to_monthly(s["PCEPILFE"]))
    return (ff - core.reindex(ff.index).ffill()).dropna()


def hikes_12m(s):
    ff = _monthly_index(fed_funds(s))
    return ff - ff.shift(12)


def oil_yoy(s):
    return _yoy(_monthly_index(monthly_rate(s["WTISPLC"], s["DCOILWTICO"])))


def lending_standards(s):
    return to_monthly(s["DRTSCILM"])


def bank_credit_yoy(s):
    return _yoy(to_monthly(s["TOTBKCR"]))


def permits_yoy(s):
    return _yoy(to_monthly(s["PERMIT"]))


def capex_yoy(s):
    return _yoy(to_monthly(s["NEWORDER"]))


def profits_yoy(s):
    q = s["CP"].dropna()
    y = (q / q.shift(4) - 1) * 100  # quarterly series: 4 quarters back
    return to_monthly(y)


def temp_help_yoy(s):
    return _yoy(to_monthly(s["TEMPHELPS"]))


def factory_hours_chg(s):
    m = to_monthly(s["AWHMAN"])
    return m - m.shift(12)


def claims_vs_low(s):
    c4 = s["ICSA"].dropna().rolling(4).mean()
    rel = (c4 / c4.rolling(52).min() - 1) * 100
    return rel.dropna().groupby(rel.dropna().index.to_period("M")).last()


def sentiment(s):
    return to_monthly(s["UMCSENT"])


@dataclass(frozen=True)
class Driver:
    key: str
    group: str
    label: str
    description: str
    unit: str
    compute: Callable[[dict[str, pd.Series]], pd.Series]
    watch: float
    stressed: float
    direction: str  # "up": higher is worse; "down": lower is worse
    digits: int = 1
    signed: bool = True  # a change (shown with +/-) rather than a level


DRIVERS: tuple[Driver, ...] = (
    Driver(
        "real_rate", "Fed policy", "Real policy rate",
        "Fed funds minus core PCE inflation. Above the neutral range (about 0.5-1%) the Fed is "
        "actively slowing the economy; most recessions followed a period of tight policy.",
        "%", real_rate, watch=1.0, stressed=2.0, direction="up", digits=2, signed=False,
    ),
    Driver(
        "hikes_12m", "Fed policy", "Fed hikes, past 12 months",
        "Change in the fed funds rate over a year. Fast hiking cycles preceded 1969, 1973, 1980, "
        "1981, 1990, 2000 and 2007. (Upcoming hikes priced by futures are on the Fed page.)",
        "pts", hikes_12m, watch=1.0, stressed=2.0, direction="up", digits=2,
    ),
    Driver(
        "oil", "Energy", "Oil price, vs a year ago",
        "WTI crude. Oil spikes drain spending power and push the Fed to stay tight: 1973, "
        "1979-80, 1990 and 2008 all followed big jumps. 2022 (+70%) did not end in recession.",
        "%", oil_yoy, watch=25.0, stressed=50.0, direction="up", digits=0,
    ),
    Driver(
        "lending", "Credit", "Banks tightening business loans",
        "Net % of banks tightening standards for business loans (Fed survey, quarterly). Readings "
        "of 40%+ came with the 1990, 2001, 2008 and 2020 recessions.",
        "% net", lending_standards, watch=20.0, stressed=40.0, direction="up", digits=0,
        signed=False,
    ),
    Driver(
        "bank_credit", "Credit", "Bank credit growth",
        "Total bank lending and securities, vs a year ago. Credit stalling means less spending "
        "and investment.",
        "%", bank_credit_yoy, watch=2.0, stressed=0.0, direction="down",
    ),
    Driver(
        "permits", "Housing", "Building permits, vs a year ago",
        "Housing turns down before most recessions (2006-07 most dramatically).",
        "%", permits_yoy, watch=-10.0, stressed=-20.0, direction="down", digits=0,
    ),
    Driver(
        "capex", "Business", "Core capital-goods orders, vs a year ago",
        "Business investment orders (ex-defense, ex-aircraft). Falling orders mean companies are "
        "pulling back, as in 2001 and 2008.",
        "%", capex_yoy, watch=0.0, stressed=-10.0, direction="down",
    ),
    Driver(
        "profits", "Business", "Corporate profits, vs a year ago",
        "Falling profits lead to cuts in investment and then jobs (quarterly).",
        "%", profits_yoy, watch=0.0, stressed=-10.0, direction="down",
    ),
    Driver(
        "temp_help", "Early job signs", "Temp-help jobs, vs a year ago",
        "Firms cut temporary staff first. Note it fell through 2023-24 without a recession.",
        "%", temp_help_yoy, watch=-2.0, stressed=-5.0, direction="down",
    ),
    Driver(
        "hours", "Early job signs", "Factory weekly hours, change over a year",
        "Employers cut hours before headcount.",
        "hrs", factory_hours_chg, watch=-0.5, stressed=-1.0, direction="down",
    ),
    Driver(
        "claims", "Early job signs", "Jobless claims vs their 1-year low",
        "4-week average of initial claims relative to its lowest level of the past year.",
        "%", claims_vs_low, watch=10.0, stressed=20.0, direction="up", digits=0, signed=False,
    ),
    Driver(
        "sentiment", "Consumers", "Consumer sentiment (Michigan)",
        "Consumers drive about two-thirds of spending. It has been unusually low since 2022 "
        "without a recession, so it's a weak signal on its own.",
        "index", sentiment, watch=70.0, stressed=60.0, direction="down", digits=0, signed=False,
    ),
)  # fmt: skip


def status(d: Driver, value: float | None) -> str:
    if value is None or pd.isna(value):
        return "no data"
    worse = (lambda a, b: a >= b) if d.direction == "up" else (lambda a, b: a <= b)
    if worse(value, d.stressed):
        return "stressed"
    if worse(value, d.watch):
        return "watch"
    return "calm"


def _asof(m: pd.Series, p: pd.Period) -> float | None:
    s = m[m.index <= p]
    return None if s.empty else float(s.iloc[-1])


def build_drivers(series: dict[str, pd.Series], usrec: pd.Series) -> list[dict]:
    """One row per driver. A driver whose series is missing is reported as "no data"."""
    starts = [p for p in recession_starts(usrec).loc[lambda s: s == 1].index]
    out = []
    for d in DRIVERS:
        row = {
            "key": d.key, "group": d.group, "label": d.label, "description": d.description,
            "unit": d.unit, "watch": d.watch, "stressed": d.stressed, "direction": d.direction,
            "digits": d.digits, "signed": d.signed, "value": None, "date": None, "year_ago": None,
            "pre_recession_median": None, "pre_recession_n": 0,
        }  # fmt: skip
        try:
            m = d.compute(series).dropna()
        except KeyError:  # a series failed to download
            m = pd.Series(dtype=float)
        if not m.empty:
            last = m.index[-1]
            pre = [
                v
                for s in starts
                if s - PRE_RECESSION_MONTHS >= m.index[0]
                and (v := _asof(m, s - PRE_RECESSION_MONTHS)) is not None
            ]
            row.update(
                value=round(float(m.iloc[-1]), 3) + 0.0,  # + 0.0 turns -0.0 into 0.0
                date=last.to_timestamp().date(),
                year_ago=None if (v := _asof(m, last - 12)) is None else round(v, 3),
                pre_recession_median=None if not pre else round(float(pd.Series(pre).median()), 3),
                pre_recession_n=len(pre),
            )
        row["status"] = status(d, row["value"])
        out.append(row)
    return out


def driver_start(series_id: str) -> date:
    return date(2020, 1, 1) if series_id in DRIVER_DAILY else date(1960, 1, 1)
