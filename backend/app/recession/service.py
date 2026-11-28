"""Builds the Recession odds page: two yield-curve models plus prediction-market odds.

Separate from the crash-risk score: nothing here is stored or feeds the score. FRED data and the
fitted models are memoised for hours, market quotes for minutes, and each part fails on its own
(the last good data is served during an outage).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

import pandas as pd

from app.recession import model as M
from app.recession.drivers import DRIVER_DAILY, DRIVER_SERIES, build_drivers, driver_start
from app.recession.markets import MarketQuote, MarketSource

logger = logging.getLogger(__name__)

FRED_START = date(1960, 1, 1)
DAILY_START = date(2020, 1, 1)
SERIES = ("GS10", "TB3MS", "DGS10", "DTB3", "USREC")


class SeriesSource(Protocol):
    def observations(self, series_id: str, start: date) -> pd.Series: ...


@dataclass
class ModelSnapshot:
    fetched_at: datetime
    data: dict


@dataclass
class MarketSnapshot:
    fetched_at: datetime
    quotes: list[MarketQuote] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _r(x: float | None, nd: int = 3) -> float | None:
    return None if x is None or pd.isna(x) else round(float(x), nd)


def _month(p: pd.Period) -> date:
    return p.to_timestamp().date()


def build_models(series: dict[str, pd.Series], today: date) -> dict:
    """Everything that comes from FRED: both models, their history and our scorecard."""
    gs10 = M.monthly_rate(series["GS10"], series["DGS10"])
    tb3 = M.monthly_rate(series["TB3MS"], series["DTB3"])
    usrec = M.to_monthly(series["USREC"]).astype(int)
    end = pd.Period(today, "M")
    idx = pd.period_range(M.MODEL_START, end, freq="M")
    g, t = gs10.reindex(idx), tb3.reindex(idx)
    # No carry-forward: early in a month, before its first daily yields, the latest month with
    # data is the previous one, and the page says so.
    spread = (g - t).dropna()  # discount basis, as in the tested model
    spread_bey = (g - M.bond_equivalent(t)).dropna()
    usrec = usrec.reindex(idx)
    last_known = end - M.ANNOUNCE_LAG

    horizons = {}
    for h in (6, 12):
        y = M.start_targets(usrec, h, last_known)
        horizons[h] = {
            "probability": M.current_probability(spread, y),
            "base_rate": float(y.mean()),
            "y": y,
        }
    y12 = horizons[12]["y"]
    path = M.realtime_path(spread, y12, 12)
    card = M.scorecard(path, y12, usrec, 12, last_known)
    nyfed = M.nyfed_probability(spread_bey)

    hist_idx = path.index
    history = [
        {
            "date": _month(p),
            "model_12m": _r(path.get(p)),
            "nyfed_12m": _r(nyfed.get(p)),
            "recession": bool(usrec.get(p) == 1),
        }
        for p in hist_idx
    ]
    latest = spread.index[-1]
    return {
        "as_of": _month(latest),
        "spread": _r(spread.iloc[-1], 2),
        "spread_bey": _r(spread_bey.iloc[-1], 2),
        "model": {
            "probability_12m": _r(horizons[12]["probability"]),
            "base_rate_12m": _r(horizons[12]["base_rate"]),
            "probability_6m": _r(horizons[6]["probability"]),
            "base_rate_6m": _r(horizons[6]["base_rate"]),
            "labels_known_through": _month(last_known),
            "alarm_threshold": M.ALARM,
            "alarm_months": card["alarm_months"],
            "alarm_hit_rate": _r(card["alarm_hit_rate"]),
            "warnings": [
                {"start": _month(w["start"]), "months_ahead": w["months_ahead"]}
                for w in card["warnings"]
            ],
            "false_alarms": [
                {"start": _month(f["start"]), "end": _month(f["end"]), "peak": _r(f["peak"])}
                for f in card["false_alarms"]
            ],
            "pending_alarms": [
                {"start": _month(f["start"]), "end": _month(f["end"]), "peak": _r(f["peak"])}
                for f in card["pending_alarms"]
            ],
        },
        "nyfed": {
            "probability_12m": _r(nyfed.iloc[-1]),
            "month": _month(spread_bey.index[-1]),
            "target_month": _month(spread_bey.index[-1] + 12),
        },
        "history": history,
    }


class RecessionService:
    def __init__(
        self,
        fred: SeriesSource | None,
        markets: list[MarketSource],
        model_ttl: timedelta = timedelta(hours=6),
        market_ttl: timedelta = timedelta(minutes=10),
    ) -> None:
        self._fred = fred
        self._markets = markets
        self._model_ttl, self._market_ttl = model_ttl, market_ttl
        self._model: ModelSnapshot | None = None
        self._mkt: MarketSnapshot | None = None
        self._lock = threading.Lock()

    def _model_snapshot(self, now: datetime) -> ModelSnapshot:
        if self._model and now - self._model.fetched_at < self._model_ttl:
            return self._model
        series = {
            sid: self._fred.observations(sid, DAILY_START if sid.startswith("D") else FRED_START)
            for sid in SERIES
        }
        today = now.astimezone(ZoneInfo("America/New_York")).date()
        data = build_models(series, today)
        # Drivers: each series on its own, so one failed download only blanks its row.
        dseries, missing = {}, []
        for sid in DRIVER_SERIES + DRIVER_DAILY:
            try:
                dseries[sid] = self._fred.observations(sid, driver_start(sid))
            except Exception as exc:  # FredClient errors are already redacted
                logger.warning("Recession page: %s fetch failed: %s", sid, exc)
                missing.append(sid)
        data["drivers"] = build_drivers(dseries, M.to_monthly(series["USREC"]).astype(int))
        data["drivers_missing"] = missing
        self._model = ModelSnapshot(now, data)
        return self._model

    def _market_snapshot(self, now: datetime) -> MarketSnapshot:
        if self._mkt and now - self._mkt.fetched_at < self._market_ttl:
            return self._mkt
        prev: dict[str, list[MarketQuote]] = {}
        for q in self._mkt.quotes if self._mkt else []:
            prev.setdefault(q.venue, []).append(q)
        snap = MarketSnapshot(now)
        for src in self._markets:
            try:
                quotes = src.fetch()
                if not quotes:
                    raise ValueError("no open recession markets")
                snap.quotes += quotes
            except Exception as exc:  # one venue down must not hide the rest
                logger.warning("Recession page: %s fetch failed: %s", src.name, exc)
                # last good quotes, minus any market that has since closed
                snap.quotes += [
                    q for q in prev.get(src.name, []) if q.closes is None or q.closes > now
                ]
                snap.errors.append(f"Could not fetch {src.name} right now.")
        snap.quotes.sort(key=lambda q: (q.closes is None, q.closes or now, q.venue))
        self._mkt = snap
        return snap

    def get(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(UTC)
        if self._fred is None:
            return {"available": False, "reason": "The Recession odds page needs live data."}
        with self._lock:  # one fetch at a time; concurrent page loads share the result
            try:
                snap = self._model_snapshot(now)
            except Exception as exc:  # FredClient errors are already redacted
                logger.warning("Recession page: model build failed: %s", exc)
                if self._model is None:
                    return {"available": False, "reason": "Could not fetch FRED data right now."}
                snap = self._model  # last good data; as_of shows its age
            markets = self._market_snapshot(now)
        return {
            "available": True,
            **snap.data,
            "markets": [asdict(q) for q in markets.quotes],
            "market_errors": markets.errors,
            "markets_fetched_at": markets.fetched_at,
        }
