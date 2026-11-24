"""Data source implementations.

Every source returns ``dict[series_key, pd.Series]`` with a DatetimeIndex, so the rest of
the system never depends on a specific provider. Swap or add providers by implementing
the ``DataSource`` protocol.
"""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Protocol

import httpx
import pandas as pd

from app.data.catalog import SERIES, SeriesSpec

logger = logging.getLogger(__name__)

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


class DataSourceError(RuntimeError):
    pass


class DataSource(Protocol):
    name: str

    def fetch(self, start: date) -> dict[str, pd.Series]: ...


class FredClient:
    """Minimal FRED REST client with retries."""

    def __init__(self, api_key: str, timeout: float = 30.0, retries: int = 3) -> None:
        self._api_key = api_key
        self._timeout = timeout
        self._retries = retries

    def observations(self, series_id: str, start: date) -> pd.Series:
        params = {
            "series_id": series_id,
            "api_key": self._api_key,
            "file_type": "json",
            "observation_start": start.isoformat(),
        }
        last_error: Exception | None = None
        for attempt in range(1, self._retries + 1):
            try:
                resp = httpx.get(FRED_URL, params=params, timeout=self._timeout)
                resp.raise_for_status()
                rows = resp.json()["observations"]
                s = pd.Series(
                    pd.to_numeric([r["value"] for r in rows], errors="coerce"),  # "." = missing
                    index=pd.to_datetime([r["date"] for r in rows]),
                    name=series_id,
                )
                return s.dropna()
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "FRED %s attempt %d failed: %s", series_id, attempt, self._redact(exc)
                )
                time.sleep(2**attempt)
        raise DataSourceError(f"FRED series {series_id} failed: {self._redact(last_error)}")

    def _redact(self, exc: Exception | None) -> str:
        """httpx error messages include the request URL, which contains the API key."""
        msg = str(exc)
        return msg.replace(self._api_key, "***") if self._api_key else msg


class LiveDataSource:
    """FRED (macro, rates, credit) + Yahoo Finance via yfinance (prices, volatility)."""

    name = "live"

    def __init__(self, fred_api_key: str | None, timeout: float = 30.0) -> None:
        if not fred_api_key:
            raise DataSourceError(
                "FRED_API_KEY is not set. Get a free key at "
                "https://fred.stlouisfed.org/docs/api/api_key.html and add it to backend/.env"
            )
        self._fred = FredClient(fred_api_key, timeout=timeout)

    def fetch(self, start: date) -> dict[str, pd.Series]:
        out: dict[str, pd.Series] = {}
        for spec in SERIES:
            if spec.provider == "fred":
                out[spec.key] = self._fred.observations(spec.source_id, start)
        out.update(self._fetch_yahoo([s for s in SERIES if s.provider == "yahoo"], start))
        return out

    @staticmethod
    def _fetch_yahoo(specs: list[SeriesSpec], start: date) -> dict[str, pd.Series]:
        import yfinance as yf  # imported lazily: heavy, and unused in demo mode

        tickers = [s.source_id for s in specs]
        frame = yf.download(
            tickers, start=start.isoformat(), auto_adjust=True, progress=False, threads=True
        )
        if frame is None or frame.empty:
            raise DataSourceError("Yahoo Finance returned no data")
        closes = frame["Close"]
        out: dict[str, pd.Series] = {}
        for spec in specs:
            if spec.source_id not in closes:
                logger.warning("Yahoo ticker %s missing from download", spec.source_id)
                continue
            s = closes[spec.source_id].dropna()
            s.index = pd.to_datetime(s.index).tz_localize(None)
            out[spec.key] = s
        if "spx" not in out:
            raise DataSourceError("S&P 500 (^GSPC) download failed; cannot score or backtest")
        return out
