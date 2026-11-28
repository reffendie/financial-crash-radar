"""Catalog of every raw series the risk engine uses.

`publication_lag_days` shifts each observation forward to the date it was actually
publicly available, so the backtest never uses data before it was released
(e.g. a quarterly GDP figure dated Jan 1 is not known until roughly late April).

Series with `alfred=True` are revised heavily after release. In live mode they are fetched
from ALFRED (FRED's vintage archive) as *first-release* values dated by their actual
release date, so the backtest sees the numbers as originally published rather than
today's revised history. `publication_lag_days` is then only used for observations that
predate ALFRED's archive for that series.

Series with `per_spx=True` are stored divided by the S&P 500 close on the date the value
refers to (for Z.1 stock market value: the quarter end). The indicator multiplies back by
today's S&P 500, which marks the quarterly figure to market every day. The quarter-end close
was already public when the figure was released, so this adds no look-ahead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SeriesSpec:
    key: str
    provider: Literal["fred", "yahoo"]
    source_id: str
    description: str
    publication_lag_days: int = 0
    alfred: bool = False
    per_spx: bool = False


SERIES: tuple[SeriesSpec, ...] = (
    # Yahoo Finance (daily closes)
    SeriesSpec("spx", "yahoo", "^GSPC", "S&P 500 index"),
    SeriesSpec("vix", "yahoo", "^VIX", "CBOE Volatility Index (30-day)"),
    SeriesSpec("vix3m", "yahoo", "^VIX3M", "CBOE 3-Month Volatility Index"),
    SeriesSpec("rsp", "yahoo", "RSP", "S&P 500 Equal Weight ETF"),
    SeriesSpec("spy", "yahoo", "SPY", "S&P 500 cap-weighted ETF"),
    # FRED
    SeriesSpec("t10y3m", "fred", "T10Y3M", "10-year minus 3-month Treasury spread (%)", 1),
    SeriesSpec("baa10y", "fred", "BAA10Y", "Moody's Baa corporate minus 10-year Treasury (%)", 1),
    SeriesSpec(
        "nfci", "fred", "NFCI", "Chicago Fed National Financial Conditions Index", 5, alfred=True
    ),
    # Dated the 1st of the month; out with the jobs report, as late as ~day 40 (e.g. Dec 2025 data
    # on Jan 9, 2026). 41 days never lands before the release (barring shutdown delays).
    SeriesSpec("sahm", "fred", "SAHMREALTIME", "Real-time Sahm rule recession indicator", 41),
    SeriesSpec(
        "equity_mv_per_spx",
        "fred",
        "NCBEILQ027S",
        "Nonfinancial corporate equities, market value ($M) ÷ S&P 500 at the quarter end",
        160,
        alfred=True,
        per_spx=True,
    ),
    SeriesSpec("gdp", "fred", "GDP", "Nominal GDP ($B, SAAR)", 120, alfred=True),
)

SERIES_BY_KEY = {s.key: s for s in SERIES}
