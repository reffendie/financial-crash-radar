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
FRED_RELEASE_DATES_URL = "https://api.stlouisfed.org/fred/release/dates"
# ALFRED: ask for every vintage ever published, and only each observation's first release.
ALFRED_ALL_START = "1776-07-04"
ALFRED_ALL_END = "9999-12-31"
ALFRED_INITIAL_RELEASE_ONLY = 4


class DataSourceError(RuntimeError):
    pass


class DataSource(Protocol):
    name: str
    # Keys whose series are already indexed by public release date, so the frame builder
    # must not shift them by the catalog's publication lag again.
    release_dated_keys: frozenset[str]

    def fetch(self, start: date) -> dict[str, pd.Series]: ...


def _to_series(rows: list[dict], name: str, index_field: str) -> pd.Series:
    s = pd.Series(
        pd.to_numeric([r["value"] for r in rows], errors="coerce"),  # "." = missing
        index=pd.to_datetime([r[index_field] for r in rows]),
        name=name,
        dtype="float64",
    )
    return s.dropna()


def _first_release_frame(rows: list[dict]) -> pd.DataFrame:
    """ALFRED initial-release rows -> DataFrame(value, obs_date) indexed by release date.

    If several observations were first released on the same day, the latest observation
    is the one a reader would have taken as current.
    """
    rows = [r for r in rows if r["value"] != "."]
    rows.sort(key=lambda r: (r["realtime_start"], r["date"]))
    df = _release_frame(
        values=[r["value"] for r in rows],
        obs_dates=[r["date"] for r in rows],
        release_dates=[r["realtime_start"] for r in rows],
    )
    return df[~df.index.duplicated(keep="last")]


def _release_frame(values, obs_dates, release_dates) -> pd.DataFrame:
    df = pd.DataFrame(
        {
            "value": pd.to_numeric(pd.Series(values, dtype="object"), errors="coerce"),
            "obs_date": pd.to_datetime(pd.Series(obs_dates, dtype="object")),
        }
    )
    df.index = pd.DatetimeIndex(pd.to_datetime(pd.Series(release_dates, dtype="object")))
    return df.dropna(subset=["value"]).astype({"value": "float64"})


def _lagged_frame(s: pd.Series, days: int) -> pd.DataFrame:
    """Observation-dated series -> release frame, released `days` after each observation."""
    return _release_frame(
        values=s.to_numpy(), obs_dates=s.index, release_dates=s.index + pd.Timedelta(days=days)
    )


class FredClient:
    """Minimal FRED REST client with retries."""

    def __init__(
        self,
        api_key: str,
        timeout: float = 30.0,
        retries: int = 3,
        alfred_timeout: float = 120.0,
        alfred_retries: int = 2,
    ) -> None:
        self._api_key = api_key
        self._timeout = timeout
        self._retries = retries
        # ALFRED's full-archive queries are computed server-side and can take a minute
        # (NFCI's ~800 weekly vintages has been seen at ~50s), so they get more time.
        self._alfred_timeout = alfred_timeout
        self._alfred_retries = alfred_retries

    def observations(self, series_id: str, start: date) -> pd.Series:
        """Today's (fully revised) values, indexed by observation date."""
        rows = self._get_rows(series_id, observation_start=start.isoformat())
        return _to_series(rows, series_id, index_field="date")

    def first_releases(self, series_id: str, start: date, publication_lag_days: int) -> pd.Series:
        """Each observation's first-published value, indexed by the date it was released."""
        values = self.first_release_frame(series_id, start, publication_lag_days)["value"]
        return values.rename(series_id)

    def first_release_frame(
        self, series_id: str, start: date, publication_lag_days: int
    ) -> pd.DataFrame:
        """Like `first_releases`, plus each value's observation date (column `obs_date`).

        Uses ALFRED, FRED's vintage archive. ALFRED only tracks releases from the series'
        first archived vintage onward; observations that predate it are taken from that
        earliest vintage and dated `observation date + publication_lag_days`, as before.

        If ALFRED fails or returns nothing, falls back to today's revised values (shifted
        by the publication lag) so one slow archive query can't block the daily update.
        """
        try:
            releases = self._alfred_first_releases(series_id, start, publication_lag_days)
        except DataSourceError as exc:
            logger.warning("ALFRED unavailable for %s (%s); using revised data", series_id, exc)
            releases = _release_frame([], [], [])
        if releases.empty:
            logger.warning("No ALFRED releases for %s; using revised data", series_id)
            return _lagged_frame(self.observations(series_id, start), publication_lag_days)
        return releases

    def _alfred_first_releases(
        self, series_id: str, start: date, publication_lag_days: int
    ) -> pd.DataFrame:
        alfred = {"timeout": self._alfred_timeout, "retries": self._alfred_retries}
        rows = self._get_rows(
            series_id,
            **alfred,
            observation_start=start.isoformat(),
            realtime_start=ALFRED_ALL_START,
            realtime_end=ALFRED_ALL_END,
            output_type=ALFRED_INITIAL_RELEASE_ONLY,
        )
        releases = _first_release_frame(rows)
        if releases.empty:
            return releases

        first_tracked_obs = min(pd.Timestamp(r["date"]) for r in rows)
        first_release = releases.index[0]
        earliest = self._get_rows(
            series_id,
            **alfred,
            observation_start=start.isoformat(),
            realtime_start=first_release.date().isoformat(),
            realtime_end=first_release.date().isoformat(),
        )
        backfill = _to_series(earliest, series_id, index_field="date")
        backfill = _lagged_frame(backfill[backfill.index < first_tracked_obs], publication_lag_days)
        # Never let an older observation's value appear on/after a real release.
        backfill = backfill[backfill.index < first_release]
        return pd.concat([backfill, releases])

    def release_dates(self, release_id: int, start: date, end: date) -> list[date]:
        """Publication dates of a FRED release (e.g. 10 = CPI) between start and end,
        including scheduled future dates that FRED already knows about."""
        rows = self._request(
            FRED_RELEASE_DATES_URL,
            "release_dates",
            f"release {release_id}",
            {
                "release_id": release_id,
                "realtime_start": start.isoformat(),
                "realtime_end": end.isoformat(),
                "include_release_dates_with_no_data": "true",
                "sort_order": "asc",
            },
        )
        return sorted({date.fromisoformat(r["date"]) for r in rows})

    def _get_rows(
        self,
        series_id: str,
        timeout: float | None = None,
        retries: int | None = None,
        **extra: str | int,
    ) -> list[dict]:
        return self._request(
            FRED_URL,
            "observations",
            f"series {series_id}",
            {"series_id": series_id, **extra},
            timeout,
            retries,
        )

    def _request(
        self,
        url: str,
        result_key: str,
        label: str,
        extra: dict[str, str | int],
        timeout: float | None = None,
        retries: int | None = None,
    ) -> list[dict]:
        params = {**extra, "api_key": self._api_key, "file_type": "json"}
        timeout = timeout or self._timeout
        retries = retries or self._retries
        last_error: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                resp = httpx.get(url, params=params, timeout=timeout)
                resp.raise_for_status()
                return resp.json()[result_key]
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                last_error = exc
                logger.warning("FRED %s attempt %d failed: %s", label, attempt, self._redact(exc))
                if attempt < retries:
                    time.sleep(2**attempt)
        raise DataSourceError(f"FRED {label} failed: {self._redact(last_error)}")

    def _redact(self, exc: Exception | None) -> str:
        """httpx error messages include the request URL, which contains the API key."""
        msg = str(exc)
        return msg.replace(self._api_key, "***") if self._api_key else msg


def divide_by_quarter_end_spx(releases: pd.DataFrame, spx: pd.Series) -> pd.Series:
    """Divide each quarterly value by the S&P 500 close at its quarter end.

    `releases` is indexed by release date with an `obs_date` column (FRED dates a quarter by
    its first day; Z.1 levels are measured at the quarter's last day). Uses the last close on
    or before the quarter end, which always precedes the release, so no look-ahead.
    """
    spx = spx.dropna().sort_index()
    quarter_end = releases["obs_date"] + pd.offsets.QuarterEnd(0)
    reference = quarter_end.where(quarter_end <= releases.index, releases.index)
    spx_ref = spx.asof(pd.DatetimeIndex(reference))
    out = pd.Series(releases["value"].to_numpy() / spx_ref.to_numpy(), index=releases.index)
    return out.dropna()


class LiveDataSource:
    """FRED (macro, rates, credit) + Yahoo Finance via yfinance (prices, volatility)."""

    name = "live"
    release_dated_keys = frozenset(s.key for s in SERIES if s.alfred)

    def __init__(
        self, fred_api_key: str | None, timeout: float = 30.0, alfred_timeout: float = 120.0
    ) -> None:
        if not fred_api_key:
            raise DataSourceError(
                "FRED_API_KEY is not set. Get a free key at "
                "https://fred.stlouisfed.org/docs/api/api_key.html and add it to backend/.env"
            )
        self._fred = FredClient(fred_api_key, timeout=timeout, alfred_timeout=alfred_timeout)

    def fetch(self, start: date) -> dict[str, pd.Series]:
        out: dict[str, pd.Series] = {}
        per_spx: dict[str, pd.DataFrame] = {}
        for spec in SERIES:
            if spec.provider == "fred" and spec.per_spx:
                per_spx[spec.key] = self._fred.first_release_frame(
                    spec.source_id, start, spec.publication_lag_days
                )
            elif spec.provider == "fred" and spec.alfred:
                out[spec.key] = self._fred.first_releases(
                    spec.source_id, start, spec.publication_lag_days
                )
            elif spec.provider == "fred":
                out[spec.key] = self._fred.observations(spec.source_id, start)
        out.update(self._fetch_yahoo([s for s in SERIES if s.provider == "yahoo"], start))
        for key, releases in per_spx.items():
            out[key] = divide_by_quarter_end_spx(releases, out["spx"]).rename(key)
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
