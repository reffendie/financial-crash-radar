"""Builds the Inflation & Fed dashboard from FRED series and fed funds futures quotes.

FRED calls go through `FredClient` (key redaction). Results are memoised: FRED data for hours
(it updates at most daily), futures for minutes. Nothing here is stored in the database.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

import pandas as pd

from app.fed.calendar import DECISION_DATES, SEP_DATES
from app.fed.fedwatch import MeetingImplied, implied_path, month_key, next_meeting_outcomes
from app.fed.tariffs import SERIES_IDS as TARIFF_SERIES
from app.fed.tariffs import build_tariffs

logger = logging.getLogger(__name__)

HISTORY_START = date(2014, 1, 1)
CHART_START = pd.Timestamp("2015-01-01")
FUTURES_MONTHS = 16  # this month + 15 more, so the furthest meeting has a no-decision anchor
MONTH_CODES = "FGHJKMNQUVXZ"

# Price indexes: inflation rates are computed from the levels.
PRICE_INDEXES = {
    "core_pce": ("PCEPILFE", "Core PCE (Fed's preferred)"),
    "pce": ("PCEPI", "PCE (headline)"),
    "core_cpi": ("CPILFESL", "Core CPI"),
    "cpi": ("CPIAUCSL", "CPI (headline)"),
}
# Already a 12-month rate.
TRIMMED_MEAN = ("PCETRIM12M159SFRBDAL", "Trimmed-mean PCE (Dallas Fed)")
EXPECTATIONS = {
    "breakeven_5y": ("T5YIE", "5-year breakeven (market)"),
    "forward_5y5y": ("T5YIFR", "5y5y forward breakeven (market)"),
    "michigan_1y": ("MICH", "1-year expectations (Michigan survey)"),
}
OTHER = {
    "target_upper": "DFEDTARU",
    "target_lower": "DFEDTARL",
    "effr": "EFFR",
    "unrate": "UNRATE",
    "nrou": "NROU",  # CBO natural rate of unemployment: quarterly projections out to ~2036
}
TARGET = 2.0
R_STAR_RANGE = (0.5, 1.0)  # neutral real rate assumptions for the Taylor rule


class SeriesSource(Protocol):
    def observations(self, series_id: str, start: date) -> pd.Series: ...


class FuturesSource(Protocol):
    def month_averages(self, months: list[tuple[int, int]]) -> dict[tuple[int, int], float]:
        """(year, month) -> implied average EFFR in % for each contract with a quote."""
        ...


def contract_symbol(ym: tuple[int, int]) -> str:
    y, m = ym
    return f"ZQ{MONTH_CODES[m - 1]}{y % 100:02d}.CBT"


class YahooFedFunds:
    """30-day fed funds futures by contract month. Avoids `ZQ=F`, whose front-month mapping
    on Yahoo jumps between contracts."""

    def month_averages(self, months: list[tuple[int, int]]) -> dict[tuple[int, int], float]:
        import yfinance as yf  # lazy: heavy

        symbols = {contract_symbol(m): m for m in months}
        frame = yf.download(list(symbols), period="10d", progress=False, threads=True)
        out: dict[tuple[int, int], float] = {}
        if frame is None or frame.empty:
            return out
        closes = frame["Close"]
        for sym, ym in symbols.items():
            if sym in closes:
                s = closes[sym].dropna()
                if not s.empty:
                    out[ym] = round(100.0 - float(s.iloc[-1]), 4)
        return out


# --- calculations -------------------------------------------------------------------------


def yoy(level: pd.Series) -> pd.Series:
    return (level / level.shift(12) - 1) * 100


def annualised_3m(level: pd.Series) -> pd.Series:
    return ((level / level.shift(3)) ** 4 - 1) * 100


def as_of(series: pd.Series, when: pd.Timestamp) -> float | None:
    """Value in effect at `when` (last observation on or before it). For CBO projections
    this picks the current quarter, not the 2036 end of the series."""
    s = series.dropna()
    s = s[s.index <= when]
    return None if s.empty else float(s.iloc[-1])


def taylor_rule(core_inflation: float, unrate: float, nrou: float, r_star: float) -> float:
    """Taylor (1993) with an Okun's-law output gap: r* + pi + 0.5(pi - 2) + 0.5 * gap,
    where gap = -2 * (unemployment - natural rate)."""
    gap = -2.0 * (unrate - nrou)
    return r_star + core_inflation + 0.5 * (core_inflation - TARGET) + 0.5 * gap


def _r(x: float | None, nd: int = 2) -> float | None:
    return None if x is None or pd.isna(x) else round(float(x), nd)


@dataclass
class FredSnapshot:
    fetched_at: datetime
    series: dict[str, pd.Series]


@dataclass
class FuturesSnapshot:
    fetched_at: datetime
    month_avg: dict[tuple[int, int], float] = field(default_factory=dict)
    error: str | None = None


def build_dashboard(fred: FredSnapshot, futures: FuturesSnapshot, today: date) -> dict:
    s = fred.series
    inflation = []
    chart = pd.DataFrame(index=pd.DatetimeIndex([]))
    for key, (sid, label) in PRICE_INDEXES.items():
        level = s[sid].dropna()
        y, a3 = yoy(level), annualised_3m(level)
        inflation.append(
            {
                "key": key,
                "label": label,
                "period": level.index[-1].date(),
                "yoy": _r(y.iloc[-1]),
                "yoy_prev": _r(y.iloc[-2]),
                "annualised_3m": _r(a3.iloc[-1]),
            }
        )
        chart = chart.join(y.rename(key), how="outer") if not chart.empty else y.to_frame(key)
    tm = s[TRIMMED_MEAN[0]].dropna()
    inflation.append(
        {
            "key": "trimmed_mean_pce",
            "label": TRIMMED_MEAN[1],
            "period": tm.index[-1].date(),
            "yoy": _r(tm.iloc[-1]),
            "yoy_prev": _r(tm.iloc[-2]),
            "annualised_3m": None,
        }
    )

    expectations = []
    for key, (sid, label) in EXPECTATIONS.items():
        x = s[sid].dropna()
        expectations.append(
            {"key": key, "label": label, "value": _r(x.iloc[-1]), "date": x.index[-1].date()}
        )

    upper, lower = s[OTHER["target_upper"]].dropna(), s[OTHER["target_lower"]].dropna()
    effr = s[OTHER["effr"]].dropna()
    unrate = s[OTHER["unrate"]].dropna()
    now = pd.Timestamp(today)
    nrou = as_of(s[OTHER["nrou"]], now)
    core_now = inflation[0]["yoy"]
    taylor = None
    if core_now is not None and nrou is not None and not unrate.empty:
        lo, hi = (taylor_rule(core_now, float(unrate.iloc[-1]), nrou, r) for r in R_STAR_RANGE)
        taylor = {
            "low": _r(lo),
            "high": _r(hi),
            "core_pce_yoy": core_now,
            "unemployment": _r(unrate.iloc[-1], 1),
            "natural_unemployment": _r(nrou),
            "r_star_low": R_STAR_RANGE[0],
            "r_star_high": R_STAR_RANGE[1],
        }

    policy_monthly = upper.resample("MS").last()
    chart = chart.join(policy_monthly.rename("fed_funds_upper"), how="outer")
    chart = chart[chart.index >= CHART_START]
    history = [
        {"date": ts.date(), **{c: _r(row[c]) for c in chart.columns}}
        for ts, row in chart.iterrows()
    ]

    spot = float(effr.iloc[-1])
    start, path = implied_path(
        futures.month_avg, DECISION_DATES, today, spot, effr.index[-1].date()
    )
    meetings = [_meeting(m) for m in path]
    next_meeting = None
    if path:
        m0 = path[0]
        next_meeting = {
            **_meeting(m0),
            "outcomes": [
                {
                    "change_bp": o.change_bp,
                    "probability": round(o.probability, 4),
                    "target_low": round(float(lower.iloc[-1]) + o.change_bp / 100, 2),
                    "target_high": round(float(upper.iloc[-1]) + o.change_bp / 100, 2),
                }
                for o in next_meeting_outcomes(m0.change_bp)
            ],
        }

    return {
        "available": True,
        "reason": None,
        "as_of": fred.fetched_at,
        "policy": {
            "target_low": _r(lower.iloc[-1]),
            "target_high": _r(upper.iloc[-1]),
            "effr": _r(spot),
            "effr_date": effr.index[-1].date(),
        },
        "inflation": inflation,
        "expectations": expectations,
        "taylor": taylor,
        "futures_start_rate": _r(start, 3),
        "futures_as_of": futures.fetched_at,
        "futures_error": futures.error,
        "next_meeting": next_meeting,
        "meetings": meetings,
        "history": history,
        "tariffs": _tariffs(s, core_now),
    }


def _tariffs(series: dict[str, pd.Series], core_now: float | None) -> dict | None:
    try:
        return build_tariffs(series, core_now)
    except Exception:  # a bad tariff series hides the card, not the page
        logger.exception("Fed dashboard: could not build the tariff card")
        return None


def _meeting(m: MeetingImplied) -> dict:
    return {
        "date": m.decision_date,
        "has_projections": m.decision_date in SEP_DATES,
        "implied_rate": round(m.rate_after, 3),
        "change_bp": round(m.change_bp, 1),
        "cumulative_bp": round(m.cumulative_bp, 1),
    }


def futures_months(today: date) -> list[tuple[int, int]]:
    y, m = month_key(today)
    out = []
    for _ in range(FUTURES_MONTHS):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class FedService:
    def __init__(
        self,
        fred: SeriesSource | None,
        futures: FuturesSource,
        fred_ttl: timedelta = timedelta(hours=6),
        futures_ttl: timedelta = timedelta(minutes=10),
    ) -> None:
        self._fred = fred
        self._futures = futures
        self._fred_ttl, self._futures_ttl = fred_ttl, futures_ttl
        self._fred_snap: FredSnapshot | None = None
        self._fut_snap: FuturesSnapshot | None = None
        self._lock = threading.Lock()

    def _fred_snapshot(self, now: datetime) -> FredSnapshot:
        if self._fred_snap and now - self._fred_snap.fetched_at < self._fred_ttl:
            return self._fred_snap
        ids = [sid for sid, _ in PRICE_INDEXES.values()] + [TRIMMED_MEAN[0]]
        ids += [sid for sid, _ in EXPECTATIONS.values()] + list(OTHER.values())
        series = {sid: self._fred.observations(sid, HISTORY_START) for sid in ids}
        for sid in TARIFF_SERIES:  # optional: a failure here only hides the tariff card
            try:
                series[sid] = self._fred.observations(sid, HISTORY_START)
            except Exception as exc:
                logger.warning("Fed dashboard: tariff series %s failed: %s", sid, exc)
        self._fred_snap = FredSnapshot(now, series)
        return self._fred_snap

    def _futures_snapshot(self, now: datetime, today: date) -> FuturesSnapshot:
        if self._fut_snap and now - self._fut_snap.fetched_at < self._futures_ttl:
            return self._fut_snap
        try:
            snap = FuturesSnapshot(now, self._futures.month_averages(futures_months(today)))
            if not snap.month_avg:
                snap.error = "No fed funds futures quotes available."
        except Exception as exc:  # a futures outage still leaves the inflation data
            logger.warning("Fed dashboard: futures fetch failed: %s", exc)
            snap = FuturesSnapshot(now, error="Could not fetch fed funds futures right now.")
        self._fut_snap = snap
        return snap

    def get(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(UTC)
        if self._fred is None:
            return {"available": False, "reason": "The Inflation & Fed page needs live data."}
        today = now.astimezone(ZoneInfo("America/New_York")).date()
        with self._lock:  # one fetch at a time; concurrent page loads share the result
            try:
                fred = self._fred_snapshot(now)
            except Exception as exc:  # FredClient errors are already redacted
                logger.warning("Fed dashboard: FRED fetch failed: %s", exc)
                if self._fred_snap is None:
                    return {"available": False, "reason": "Could not fetch FRED data right now."}
                fred = self._fred_snap  # serve the last good data; as_of shows its age
            futures = self._futures_snapshot(now, today)
        try:
            return build_dashboard(fred, futures, today)
        except Exception:  # unexpected data shape: report it rather than a 500
            logger.exception("Fed dashboard: could not build the page")
            return {"available": False, "reason": "The inflation data came back incomplete."}

    def warm(self) -> None:
        try:
            self.get()
        except Exception:
            logger.warning("Fed dashboard warm-up failed", exc_info=True)
