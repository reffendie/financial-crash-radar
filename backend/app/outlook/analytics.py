"""Outlook page analytics: next-week range, big-week odds, sectors, and lump sum vs. spreading in.

Deliberately no direction call. A week's direction is close to a coin flip, but its *size* is
fairly predictable (volatility clusters, and the VIX prices it), and so are the odds of an
unusually large move. Every number here is a historical frequency, not a fitted model, so there
is nothing to overfit; the out-of-sample check shows whether the odds would have held up live.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

HORIZON = 5  # trading days in a week
YEAR = 252

# --- next-week range ------------------------------------------------------------------------

# (label, lower quantile, upper quantile) of past 1-week moves measured in VIX-implied units.
RANGES = (("2 weeks in 3", 0.16, 0.84), ("9 weeks in 10", 0.05, 0.95))


def forward_return(close: pd.Series, h: int = HORIZON) -> pd.Series:
    """Return over the next h trading days (NaN for the last h days: not yet known)."""
    return close.shift(-h) / close - 1


def implied_move(vix: pd.Series | float, h: int = HORIZON):
    """One standard deviation of an h-day move implied by the VIX (annualised %)."""
    return vix / 100 * math.sqrt(h / YEAR)


def _r(x, nd: int = 4) -> float | None:
    return None if x is None or pd.isna(x) else round(float(x), nd)


def weekly_range(spx: pd.Series, vix: pd.Series) -> dict:
    """Calibrated next-week range for the S&P 500.

    The VIX's textbook ±1 standard deviation range would hold ~68% of weeks, but the VIX usually
    overstates later moves (investors pay up for protection), so the range is calibrated: past
    weekly moves are divided by the VIX-implied move at the time, and the quantiles of that ratio
    are scaled by today's.
    """
    df = pd.concat({"spx": spx, "vix": vix}, axis=1).dropna()
    z = (forward_return(df["spx"]) / implied_move(df["vix"])).dropna()
    last = df.iloc[-1]
    sigma = implied_move(float(last["vix"]))
    ranges = []
    for label, lo_q, hi_q in RANGES:
        lo, hi = float(z.quantile(lo_q)) * sigma, float(z.quantile(hi_q)) * sigma
        ranges.append(
            {
                "label": label,
                "coverage": round(hi_q - lo_q, 2),
                "low_pct": _r(lo * 100, 2),
                "high_pct": _r(hi * 100, 2),
                "low_level": _r(last["spx"] * (1 + lo), 0),
                "high_level": _r(last["spx"] * (1 + hi), 0),
            }
        )
    realized_all = (df["spx"].pct_change().rolling(20).std() * math.sqrt(YEAR) * 100).dropna()
    realized = float(realized_all.iloc[-1]) if len(realized_all) else None
    return {
        "as_of": df.index[-1].date(),
        "spx": _r(last["spx"], 2),
        "vix": _r(last["vix"], 2),
        "implied_move_pct": _r(sigma * 100, 2),
        "textbook_coverage": _r((z.abs() <= 1).mean(), 3),
        "realized_vol_20d": _r(realized, 1),
        "ranges": ranges,
        "since": z.index[0].date(),
        "n_days": len(z),
        "vol_gap": vol_gap(z, df["vix"], realized_all, realized, float(last["vix"])),
    }


RV_GAP = 10.0  # realized vol this many points above the VIX: the VIX may be lagging


def vol_gap(
    z: pd.Series, vix: pd.Series, realized: pd.Series, rv_now: float | None, vix_now: float
) -> dict | None:
    """When the last 20 days swung far more than the VIX implies, the VIX may be lagging. Shows
    how often, in past cases like that, the week fell below the usual 9-in-10 range."""
    if rv_now is None or rv_now - vix_now < RV_GAP:
        return None
    lo_q = RANGES[-1][1]
    low = z.quantile(lo_q)
    gap = (realized - vix).reindex(z.index)
    similar = z[gap >= RV_GAP]
    return {
        "realized": _r(rv_now, 1),
        "vix": _r(vix_now, 1),
        "n_days": len(similar),
        "below_low": _r((similar < low).mean(), 3) if len(similar) else None,
        "expected_below_low": lo_q,
    }


# --- big-week odds by VIX level -------------------------------------------------------------

VIX_EDGES = (0.0, 15.0, 20.0, 25.0, 30.0, 40.0, math.inf)
MOVES = {"p_down3": -0.03, "p_down5": -0.05, "p_up3": 0.03}
MIN_BUCKET = 250  # trading days of history a bucket needs before its own odds are used live
WARMUP = 3 * YEAR  # out-of-sample check starts once there are 3 years of outcomes
PRED_BINS = (0.0, 0.03, 0.06, 0.10, 0.20, 1.01)


def _hits(fwd: pd.Series) -> dict[str, pd.Series]:
    out = {}
    for key, cut in MOVES.items():
        hit = (fwd <= cut) if cut < 0 else (fwd >= cut)
        out[key] = hit.astype(float).where(fwd.notna())
    return out


def _bucket_label(lo: float, hi: float) -> str:
    if math.isinf(hi):
        return f"VIX {lo:g}+"
    return f"VIX under {hi:g}" if lo == 0 else f"VIX {lo:g} to {hi:g}"


def vix_buckets(vix: pd.Series) -> pd.Series:
    return pd.cut(vix, list(VIX_EDGES), right=False, labels=False)


def big_week_odds(spx: pd.Series, vix: pd.Series) -> dict:
    """How often a week fell 3%+, fell 5%+ or rose 3%+, by the VIX level at the start of it."""
    df = pd.concat({"spx": spx, "vix": vix}, axis=1).dropna()
    fwd = forward_return(df["spx"])
    bucket = vix_buckets(df["vix"])
    hits = _hits(fwd)
    known = fwd.notna()
    current = int(bucket.iloc[-1])

    def row(mask: pd.Series, label: str, lo: float | None, hi: float | None, is_current: bool):
        m = mask & known
        return {
            "label": label,
            "vix_low": lo,
            "vix_high": None if hi is None or math.isinf(hi) else hi,
            "n_days": int(m.sum()),
            **{k: _r(h[m].mean(), 3) if m.any() else None for k, h in hits.items()},
            "current": is_current,
        }

    rows = [
        row(bucket == i, _bucket_label(lo, hi), lo, hi, i == current)
        for i, (lo, hi) in enumerate(itertools.pairwise(VIX_EDGES))
    ]
    base = row(pd.Series(True, index=df.index), "All weeks", None, None, False)
    return {"rows": rows, "base": base, **out_of_sample(bucket, hits)}


def realtime_odds(bucket: pd.Series, hit: pd.Series) -> tuple[pd.Series, pd.Series]:
    """(odds for each date's VIX bucket, all-weeks odds) as they would have been shown that day.

    Uses only weeks whose outcome was known by that day's close: a week starting HORIZON trading
    days earlier or before. A bucket with under MIN_BUCKET known days falls back to all weeks.
    """
    known = hit.notna().astype(float)
    h = hit.fillna(0.0)
    all_n = known.cumsum().shift(HORIZON, fill_value=0)
    all_h = h.cumsum().shift(HORIZON, fill_value=0)
    clim = all_h / all_n.where(all_n > 0)
    pred = pd.Series(np.nan, index=bucket.index)
    for b in range(len(VIX_EDGES) - 1):
        in_b = (bucket == b).astype(float)
        b_n = (known * in_b).cumsum().shift(HORIZON, fill_value=0)
        b_h = (h * in_b).cumsum().shift(HORIZON, fill_value=0)
        own = (b_h / b_n.where(b_n > 0)).where(b_n >= MIN_BUCKET, clim)
        pred = pred.where(bucket != b, own)
    return pred, clim


def out_of_sample(bucket: pd.Series, hits: dict[str, pd.Series]) -> dict:
    """Replay the odds as they would have been shown at the time (see `realtime_odds`), scored
    on non-overlapping weeks after a warm-up against the all-weeks average known at the time.
    Brier skill above 0 means splitting by VIX added information; 0 means none.
    """
    n = len(bucket)
    pos = np.arange(n)
    eval_mask = (pos >= WARMUP) & (pos % HORIZON == (n - 1) % HORIZON)
    out: dict = {}
    for key, hit in hits.items():
        pred, clim = realtime_odds(bucket, hit)
        sel = pd.Series(eval_mask, index=bucket.index) & hit.notna() & pred.notna()
        y, p, c = hit[sel], pred[sel], clim[sel]
        brier, brier_clim = ((p - y) ** 2).mean(), ((c - y) ** 2).mean()
        out[key] = {"pred": p, "y": y, "skill": 1 - brier / brier_clim if brier_clim > 0 else None}

    d3 = out["p_down3"]
    bins = pd.cut(d3["pred"], list(PRED_BINS), right=False)
    calibration = []
    for interval, grp in d3["y"].groupby(bins, observed=True):
        lo, hi = interval.left, min(interval.right, 1.0)
        calibration.append(
            {
                "label": f"{lo:.0%} to {hi:.0%}" if hi < 1 else f"{lo:.0%}+",
                "n": len(grp),
                "predicted": _r(d3["pred"][grp.index].mean(), 3),
                "actual": _r(grp.mean(), 3),
            }
        )
    return {
        "skill_down3": _r(out["p_down3"]["skill"], 3),
        "skill_down5": _r(out["p_down5"]["skill"], 3),
        "skill_up3": _r(out["p_up3"]["skill"], 3),
        "calibration": calibration,
        "oos_since": d3["y"].index[0].date() if len(d3["y"]) else None,
        "oos_weeks": len(d3["y"]),
    }


# --- sectors --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sector:
    ticker: str
    name: str
    group: str  # Morningstar super-sector: cyclical | sensitive | defensive


SECTORS: tuple[Sector, ...] = (
    Sector("XLK", "Technology", "sensitive"),
    Sector("XLC", "Communication Services", "sensitive"),
    Sector("XLI", "Industrials", "sensitive"),
    Sector("XLE", "Energy", "sensitive"),
    Sector("XLY", "Consumer Discretionary", "cyclical"),
    Sector("XLF", "Financials", "cyclical"),
    Sector("XLB", "Materials", "cyclical"),
    Sector("XLRE", "Real Estate", "cyclical"),
    Sector("XLV", "Health Care", "defensive"),
    Sector("XLP", "Consumer Staples", "defensive"),
    Sector("XLU", "Utilities", "defensive"),
)
BENCHMARK = "SPY"
BAD_WEEK = -0.03


def _ret(s: pd.Series, n: int) -> float | None:
    return float(s.iloc[-1] / s.iloc[-1 - n] - 1) if len(s) > n else None


def sector_row(s: pd.Series, spy: pd.Series, ticker: str, name: str, group: str) -> dict:
    """Trend, momentum, risk and bad-week behaviour for one (dividend-adjusted) ETF."""
    s = s.dropna()
    r12, spy12 = _ret(s, YEAR), _ret(spy.dropna(), YEAR)
    ma200 = s.iloc[-200:].mean() if len(s) >= 200 else None
    high = s.iloc[-YEAR:].max()
    weekly = pd.concat({"s": s, "m": spy}, axis=1).dropna().resample("W-FRI").last().pct_change()
    weekly = weekly.dropna()
    recent = weekly.iloc[-104:]
    beta = recent["s"].cov(recent["m"]) / recent["m"].var() if len(recent) >= 52 else None
    bad = weekly[weekly["m"] <= BAD_WEEK]
    capture = bad["s"].mean() / bad["m"].mean() if len(bad) >= 10 else None
    return {
        "ticker": ticker,
        "name": name,
        "group": group,
        "since": s.index[0].date(),
        "r_1w": _r(_ret(s, HORIZON)),
        "r_1m": _r(_ret(s, 21)),
        "r_3m": _r(_ret(s, 63)),
        "r_12m": _r(r12),
        "rel_12m": _r(r12 - spy12) if r12 is not None and spy12 is not None else None,
        "vs_200d": _r(s.iloc[-1] / ma200 - 1) if ma200 else None,
        "drawdown": _r(s.iloc[-1] / high - 1),
        "vol_3m": _r(s.pct_change().iloc[-63:].std() * math.sqrt(YEAR)) if len(s) > 63 else None,
        "beta": _r(beta, 2),
        "bad_week_capture": _r(capture, 2),
        "bad_weeks": len(bad),
    }


def sector_table(closes: pd.DataFrame) -> list[dict]:
    spy = closes[BENCHMARK]
    rows = [sector_row(spy, spy, BENCHMARK, "S&P 500 (benchmark)", "benchmark")]
    for sec in SECTORS:
        if sec.ticker in closes and closes[sec.ticker].notna().sum() > HORIZON:
            rows.append(sector_row(closes[sec.ticker], spy, sec.ticker, sec.name, sec.group))
    return rows


# --- putting new cash in: lump sum vs. 12 monthly installments --------------------------------

BAND_ORDER = ("low", "elevated", "high", "severe")
INSTALLMENTS = 12


def lump_vs_spread(
    total_return: pd.Series, tbill_pct: pd.Series, bands: pd.Series | None = None
) -> dict:
    """Invest everything on the first trading day of a month, or 1/12 at the start of each of the
    next 12 months (waiting cash earns the 3-month T-bill rate). Both are valued 12 months after
    the start. Split by the crash-radar band on the start date (point-in-time scores).
    """
    px = total_return.dropna()
    rate = tbill_pct.reindex(px.index).ffill().fillna(0.0)
    cash = (1 + rate / 100) ** (1 / YEAR)
    cash_idx = cash.shift(1, fill_value=1.0).cumprod()
    starts = px.groupby(px.index.to_period("M")).head(1).index
    rows = []
    for i in range(len(starts) - INSTALLMENTS):
        t0, end = starts[i], starts[i + INSTALLMENTS]
        lump = px[end] / px[t0]
        spread = (
            sum(
                (cash_idx[starts[i + k]] / cash_idx[t0]) * (px[end] / px[starts[i + k]])
                for k in range(INSTALLMENTS)
            )
            / INSTALLMENTS
        )
        rows.append((t0, lump - 1, spread - 1))
    d = pd.DataFrame(rows, columns=["start", "lump", "spread"]).set_index("start")
    if bands is not None and not bands.empty:
        d["band"] = bands.sort_index().reindex(d.index, method="ffill")
    else:
        d["band"] = None

    def summary(g: pd.DataFrame, band: str | None) -> dict:
        edge = g["lump"] - g["spread"]
        return {
            "band": band,
            "n": len(g),
            "lump_win_rate": _r((edge > 0).mean(), 3),
            "median_edge": _r(edge.median()),
            "lump_median": _r(g["lump"].median()),
            "spread_median": _r(g["spread"].median()),
            "lump_worst": _r(g["lump"].min()),
            "spread_worst": _r(g["spread"].min()),
        }

    rows_out = [summary(d, None)]
    rows_out += [summary(d[d["band"] == b], b) for b in BAND_ORDER if (d["band"] == b).any()]
    return {
        "rows": rows_out,
        "since": d.index[0].date() if len(d) else None,
        "until": d.index[-1].date() if len(d) else None,
    }
