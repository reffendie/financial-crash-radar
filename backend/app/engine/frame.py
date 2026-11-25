"""Align raw series of mixed frequencies onto one point-in-time daily frame."""

from __future__ import annotations

import pandas as pd

from app.data.catalog import SERIES_BY_KEY


def build_frame(
    raw: dict[str, pd.Series], release_dated: frozenset[str] = frozenset()
) -> pd.DataFrame:
    """Return a trading-day DataFrame (index = S&P 500 trading days).

    Each series is first shifted by its publication lag (so a value only appears once it
    was public), then forward-filled onto the trading calendar. Keys in `release_dated`
    are already indexed by their real release date (ALFRED) and are not shifted again.
    No value is ever back-filled, which keeps the history free of look-ahead bias.
    """
    if "spx" not in raw or raw["spx"].empty:
        raise ValueError("S&P 500 series ('spx') is required to build the frame")

    calendar = raw["spx"].sort_index().index.normalize()
    columns: dict[str, pd.Series] = {}
    for key, series in raw.items():
        s = series.dropna().sort_index()
        s.index = pd.to_datetime(s.index).normalize()
        s = s[~s.index.duplicated(keep="last")]
        spec = SERIES_BY_KEY.get(key)
        if spec and spec.publication_lag_days and key not in release_dated:
            s.index = s.index + pd.Timedelta(days=spec.publication_lag_days)
        # union with calendar -> ffill -> keep only trading days
        columns[key] = s.reindex(s.index.union(calendar)).ffill().reindex(calendar)

    frame = pd.DataFrame(columns, index=calendar)
    frame.index.name = "date"
    return frame
