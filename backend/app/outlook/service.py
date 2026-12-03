"""Builds the Outlook page: next-week range and odds, events, sectors, and new-cash timing.

Separate from the crash-risk score: nothing here is stored or feeds the score. Prices are
memoised for an hour; on a failed refresh the last good page is served (as_of shows its age).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

import pandas as pd

from app.outlook import analytics as A
from app.outlook.events import RELEASES, WINDOW_DAYS, upcoming_events

logger = logging.getLogger(__name__)

NY = ZoneInfo("America/New_York")
START = date(1990, 1, 1)
SPX, VIX = "^GSPC", "^VIX"
TICKERS = [SPX, VIX, A.BENCHMARK, *(s.ticker for s in A.SECTORS)]
# Daily bars for today are only final a little after the close.
SETTLED = time(16, 15)
RETRY_AFTER = timedelta(minutes=5)  # after a failed build, don't hit the sources on every load


class PriceSource(Protocol):
    def closes(self, tickers: list[str], start: date) -> pd.DataFrame:
        """Daily closes (dividend-adjusted for ETFs), one column per ticker."""
        ...


class FredSource(Protocol):
    def observations(self, series_id: str, start: date) -> pd.Series: ...
    def release_dates(self, release_id: int, start: date, end: date) -> list[date]: ...


class YahooCloses:
    def closes(self, tickers: list[str], start: date) -> pd.DataFrame:
        import yfinance as yf  # lazy: heavy

        frame = yf.download(
            tickers, start=start.isoformat(), auto_adjust=True, progress=False, threads=True
        )
        if frame is None or frame.empty:
            raise ValueError("Yahoo Finance returned no data")
        closes = frame["Close"]
        closes.index = pd.to_datetime(closes.index).tz_localize(None)
        return closes


def completed_sessions(closes: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Drop today's bar while the session is still open (it is a live price, not a close)."""
    ny = now.astimezone(NY)
    if ny.time() < SETTLED and len(closes) and closes.index[-1].date() == ny.date():
        return closes.iloc[:-1]
    return closes


class OutlookService:
    def __init__(
        self,
        fred: FredSource | None,
        prices: PriceSource,
        bands: Callable[[], pd.Series],
        ttl: timedelta = timedelta(hours=1),
    ) -> None:
        self._fred = fred
        self._prices = prices
        self._bands = bands  # crash-radar band by date (point-in-time), from the database
        self._ttl = ttl
        self._cache: tuple[datetime, dict] | None = None
        self._lock = threading.Lock()

    def _events(self, today: date) -> tuple[list[dict], str | None]:
        dates: dict[int, list[date]] = {}
        failed = []
        end = today + timedelta(days=WINDOW_DAYS)
        for rel in RELEASES:
            try:
                dates[rel.release_id] = self._fred.release_dates(rel.release_id, today, end)
            except Exception as exc:  # FredClient errors are already redacted
                logger.warning("Outlook: release %s dates failed: %s", rel.release_id, exc)
                failed.append(rel.label)
        error = f"Could not load release dates for: {', '.join(failed)}." if failed else None
        return upcoming_events(today, dates), error

    def _build(self, now: datetime) -> dict:
        closes = completed_sessions(self._prices.closes(TICKERS, START), now)
        spx, vix = closes[SPX].dropna(), closes[VIX].dropna()
        if spx.empty or vix.empty:
            raise ValueError("S&P 500 or VIX download failed")
        try:
            bands = self._bands()
        except Exception as exc:
            logger.warning("Outlook: could not read crash-radar bands: %s", exc)
            bands = pd.Series(dtype=object)
        tbill = self._fred.observations("DTB3", START)
        events, events_error = self._events(now.astimezone(NY).date())
        return {
            "available": True,
            "as_of": spx.index[-1].date(),
            "range": A.weekly_range(spx, vix),
            "odds": A.big_week_odds(spx, vix),
            "events": events,
            "events_error": events_error,
            "sectors": A.sector_table(closes),
            "cash": {
                **A.lump_vs_spread(closes[A.BENCHMARK], tbill, bands),
                "current_band": None if bands.empty else bands.sort_index().iloc[-1],
            },
            "fetched_at": now,
        }

    def get(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(UTC)
        if self._fred is None:
            return {"available": False, "reason": "The Outlook page needs live data."}
        with self._lock:  # one build at a time; concurrent page loads share the result
            if self._cache and now - self._cache[0] < self._ttl:
                return self._cache[1]
            try:
                data = self._build(now)
            except Exception as exc:  # FredClient errors are already redacted
                logger.warning("Outlook: build failed: %s", exc)
                data = (
                    self._cache[1]  # last good page; as_of shows its age
                    if self._cache and self._cache[1]["available"]
                    else {"available": False, "reason": "Could not fetch market data right now."}
                )
                self._cache = (now - self._ttl + RETRY_AFTER, data)
                return data
            self._cache = (now, data)
            return data
