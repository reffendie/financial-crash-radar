"""Futures preview: what the score would be if the market closed at current futures levels.

This is a "what if it closed now" estimate, not a forecast. It reuses the raw series cached
by the last pipeline run and replaces only the fast market inputs:

* S&P 500 = last cached value x (E-mini future now / E-mini future when that value was
  observed). Using the future's move, not its level, keeps the futures basis out of it.
* VIX and VIX3M = their latest quote, only if it is newer than that moment.

"When that value was observed" is the cash close (16:00, or 13:00 on half-days), or the
refresh time if the last run happened during the session and cached an intraday price.

Everything else (credit, NFCI, yield curve, Sahm, GDP, breadth ETFs) stays at its last value.
The preview is never written to the database, the history or the backtest.

Known limitation: ``ES=F`` is the front-month contract. Across a quarterly roll (mid-March,
June, September, December) the ratio includes the gap between the two contracts.
"""

from __future__ import annotations

import logging
import pickle
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

import pandas as pd

from app.engine.frame import build_frame
from app.engine.scoring import band_for, compute_scores

logger = logging.getLogger(__name__)

NY = ZoneInfo("America/New_York")
CASH_CLOSE = time(16, 0)
ES_TICKER = "ES=F"
SPX_TICKER = "^GSPC"
VOL_TICKERS = {"vix": "^VIX", "vix3m": "^VIX3M"}
# The E-mini bar used as the reference price must be at most this far before the reference.
MAX_REF_GAP = timedelta(hours=1)
# Cboe volatility indexes keep printing ~15 min after the close; only later quotes are new.
VOL_SETTLE = timedelta(minutes=15)
# A reference this far before the cutoff means the session had already ended (a real close).
CLOSED_GAP = timedelta(minutes=10)
# Index bars this far before the cutoff count as the same session.
SESSION_WINDOW = timedelta(hours=8)


# --- raw-series cache ---------------------------------------------------------------------


def raw_cache_path(database_url: str) -> Path | None:
    """Store the cache next to a file-backed SQLite database; no cache otherwise."""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix) or ":memory:" in database_url:
        return None
    db = Path(database_url[len(prefix) :])
    return db.with_name(f"{db.stem}.raw.pkl")


def save_raw_cache(
    path: Path,
    raw: dict[str, pd.Series],
    release_dated: frozenset[str],
    source: str,
    fetched_at: datetime,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    payload = {
        "raw": raw,
        "release_dated": release_dated,
        "source": source,
        "fetched_at": fetched_at,
    }
    with tmp.open("wb") as f:
        pickle.dump(payload, f)
    tmp.replace(path)


def load_raw_cache(path: Path) -> dict | None:
    if not path.exists():
        return None
    with path.open("rb") as f:  # written only by this app (save_raw_cache)
        cached = pickle.load(f)
    cached.setdefault("fetched_at", datetime.fromtimestamp(path.stat().st_mtime, UTC))
    return cached


# --- quotes -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Quote:
    price: float
    as_of: datetime  # UTC, end of the bar the price comes from


@dataclass(frozen=True)
class MarketQuotes:
    ref_time: datetime  # when the cached S&P 500 value was observed (close or refresh time)
    es_now: Quote | None
    es_at_ref: Quote | None  # E-mini price at ref_time
    vol: dict[str, Quote] = field(default_factory=dict)  # "vix" / "vix3m" latest quotes


class QuoteSource(Protocol):
    def fetch(self, cutoff: datetime) -> MarketQuotes:
        """Quotes for a preview whose cached S&P 500 value was observed no later than
        ``cutoff`` (16:00 New York on its date, or the refresh time if earlier)."""
        ...


def _bars(ticker: str, interval: str = "5m") -> pd.Series:
    import yfinance as yf  # lazy: heavy

    hist = yf.Ticker(ticker).history(period="5d", interval=interval, prepost=True)
    if hist is None or hist.empty:
        return pd.Series(dtype="float64")
    s = hist["Close"].dropna()
    s.index = pd.to_datetime(s.index).tz_convert(UTC) + pd.Timedelta(interval)  # bar end
    return s


def _last(s: pd.Series, before: datetime | None = None) -> Quote | None:
    if before is not None:
        s = s[s.index <= before]
    if s.empty:
        return None
    return Quote(float(s.iloc[-1]), s.index[-1].to_pydatetime())


def session_reference(spx_bars: pd.Series, cutoff: datetime) -> datetime:
    """End of the last cash S&P 500 bar at or before ``cutoff`` on the same session.

    Finds the real close on half-days (13:00) and the refresh time for intraday runs.
    Falls back to ``cutoff`` if there are no bars for that session.
    """
    same_session = spx_bars[(spx_bars.index <= cutoff) & (spx_bars.index > cutoff - SESSION_WINDOW)]
    return same_session.index[-1].to_pydatetime() if not same_session.empty else cutoff


class YahooQuoteSource:
    """Latest E-mini S&P 500, VIX and VIX3M bars from Yahoo Finance (may be delayed)."""

    def fetch(self, cutoff: datetime) -> MarketQuotes:
        try:
            ref = session_reference(_bars(SPX_TICKER), cutoff)
        except Exception:  # without index bars, assume the regular close / refresh time
            logger.warning("Preview: could not fetch %s bars", SPX_TICKER)
            ref = cutoff
        es = _bars(ES_TICKER)
        vol = {}
        for key, ticker in VOL_TICKERS.items():
            try:
                q = _last(_bars(ticker))
            except Exception:  # a missing VIX quote just holds the last value
                logger.warning("Preview: could not fetch %s", ticker)
                q = None
            if q is not None:
                vol[key] = q
        return MarketQuotes(ref_time=ref, es_now=_last(es), es_at_ref=_last(es, ref), vol=vol)


# --- preview computation ------------------------------------------------------------------


@dataclass
class PreviewResult:
    available: bool
    reason: str | None = None
    base_date: pd.Timestamp | None = None
    base_as_of: datetime | None = None  # when the base S&P 500 value was observed
    base_is_close: bool = True  # False = base is an intraday price from a mid-session refresh
    score: float | None = None
    band: str | None = None
    trigger_score: float | None = None
    fragility_score: float | None = None
    base_score: float | None = None
    spx: float | None = None
    spx_change_pct: float | None = None
    es_price: float | None = None
    es_as_of: datetime | None = None
    vol: dict[str, dict] = field(default_factory=dict)  # key -> {value, as_of, live}
    indicators: dict[str, dict] = field(default_factory=dict)  # key -> {score, base_score}


def regular_close(last_cash_date: pd.Timestamp) -> datetime:
    """16:00 New York time on the date of the last cash S&P 500 row, in UTC."""
    return datetime.combine(last_cash_date.date(), CASH_CLOSE, NY).astimezone(UTC)


def preview_cutoff(last_cash_date: pd.Timestamp, fetched_at: datetime) -> datetime:
    """The latest moment the cached S&P 500 value can have been observed."""
    return min(regular_close(last_cash_date), fetched_at)


def _num(x) -> float | None:
    return None if x is None or pd.isna(x) else float(x)


def compute_preview(
    raw: dict[str, pd.Series],
    release_dated: frozenset[str],
    quotes: MarketQuotes,
    fetched_at: datetime,
    min_coverage: float = 0.5,
) -> PreviewResult:
    spx = raw["spx"].dropna().sort_index()
    last_date = pd.Timestamp(spx.index[-1]).normalize()
    ref = quotes.ref_time
    cutoff = preview_cutoff(last_date, fetched_at)
    is_close = cutoff == regular_close(last_date) or cutoff - ref >= CLOSED_GAP
    if quotes.es_now is None or quotes.es_at_ref is None:
        return PreviewResult(False, "No E-mini S&P 500 futures quote available.", last_date)
    if ref - quotes.es_at_ref.as_of > MAX_REF_GAP:
        return PreviewResult(
            False, "No futures price near the last cash close to compare against.", last_date
        )

    ratio = quotes.es_now.price / quotes.es_at_ref.price
    preview_date = last_date + pd.Timedelta(days=1)  # any date after the last row works
    extended = dict(raw)
    extended["spx"] = pd.concat([spx, pd.Series([float(spx.iloc[-1]) * ratio], [preview_date])])
    vol_info = {}
    settle = VOL_SETTLE if is_close else timedelta(0)
    for key, q in quotes.vol.items():
        if key not in raw:
            continue
        live = q.as_of > ref + settle
        if live:
            s = raw[key].dropna().sort_index()
            extended[key] = pd.concat([s, pd.Series([q.price], [preview_date])])
        vol_info[key] = {"live": live, "as_of": q.as_of}

    frame = build_frame(extended, release_dated=release_dated)
    result = compute_scores(frame, min_coverage=min_coverage)
    new, base = frame.index[-1], frame.index[-2]
    for key in VOL_TICKERS:
        if key in frame:
            info = vol_info.setdefault(key, {"live": False, "as_of": None})
            info["value"] = _num(frame.at[new, key])

    score = _num(result.composite.get(new))
    return PreviewResult(
        available=True,
        base_date=base,
        base_as_of=ref,
        base_is_close=is_close,
        score=score,
        band=band_for(score),
        trigger_score=_num(result.trigger.get(new)),
        fragility_score=_num(result.fragility.get(new)),
        base_score=_num(result.composite.get(base)),
        spx=_num(frame.at[new, "spx"]),
        spx_change_pct=(ratio - 1) * 100,
        es_price=quotes.es_now.price,
        es_as_of=quotes.es_now.as_of,
        vol=vol_info,
        indicators={
            k: {
                "score": _num(result.scores.at[new, k]),
                "base_score": _num(result.scores.at[base, k]),
            }
            for k in result.scores.columns
        },
    )


class PreviewService:
    """Loads the cached raw series, fetches quotes and caches the answer briefly."""

    def __init__(
        self, cache_path: Path | None, quotes: QuoteSource, min_coverage: float, ttl: float = 60
    ) -> None:
        self._path = cache_path
        self._quotes = quotes
        self._min_coverage = min_coverage
        self._ttl = timedelta(seconds=ttl)
        self._memo: tuple[datetime, float, PreviewResult] | None = None

    def get(self, now: datetime | None = None) -> PreviewResult:
        now = now or datetime.now(UTC)
        if self._path is None:
            return PreviewResult(False, "No raw-data cache is configured.")
        mtime = self._path.stat().st_mtime if self._path.exists() else 0.0
        if self._memo and self._memo[1] == mtime and now - self._memo[0] < self._ttl:
            return self._memo[2]
        cached = load_raw_cache(self._path)
        if cached is None:
            return PreviewResult(False, "Run a data refresh first; the preview reuses its data.")
        if cached["source"] != "live":
            return PreviewResult(False, "The futures preview needs live data.")
        raw, fetched_at = cached["raw"], cached["fetched_at"]
        cutoff = preview_cutoff(pd.Timestamp(raw["spx"].dropna().index.max()), fetched_at)
        try:
            quotes = self._quotes.fetch(cutoff)
        except Exception as exc:  # quote outages must not break the dashboard
            logger.warning("Preview: quote fetch failed: %s", exc)
            return PreviewResult(False, "Could not fetch futures quotes right now.")
        result = compute_preview(
            raw, cached["release_dated"], quotes, fetched_at, self._min_coverage
        )
        self._memo = (now, mtime, result)
        return result
