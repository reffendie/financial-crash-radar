"""Indicator definitions.

Each indicator turns one or more raw series into:
  * ``value``  - a human-readable underlying reading (e.g. VIX = 27.4)
  * ``score``  - a 0-100 stress sub-score (0 = calm, 100 = historically extreme stress)

Indicators belong to one of two groups:
  * ``trigger``   - fast signals that react as stress actually hits markets
  * ``fragility`` - slow signals describing how vulnerable the system is

Thresholds are deliberately simple and documented so the score stays explainable.
To add an indicator, write a compute function and append an ``Indicator`` to INDICATORS.
The dashboard's help panel explains each formula in plain English; update
frontend/src/lib/indicatorHelp.ts whenever thresholds, windows or weights change here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

Group = Literal["trigger", "fragility"]


@dataclass(frozen=True)
class IndicatorResult:
    value: pd.Series
    score: pd.Series


@dataclass(frozen=True)
class Indicator:
    key: str
    name: str
    group: Group
    weight: float
    unit: str
    description: str
    compute: Callable[[pd.DataFrame], IndicatorResult]
    required: tuple[str, ...]


def ramp(x: pd.Series, calm: float, stress: float) -> pd.Series:
    """Linear map: value at `calm` -> 0, at `stress` -> 100, clipped. Works in both directions."""
    return ((x - calm) / (stress - calm)).clip(0, 1) * 100


def _col(df: pd.DataFrame, key: str) -> pd.Series:
    return df[key] if key in df else pd.Series(np.nan, index=df.index)


# --- trigger indicators -------------------------------------------------------------------


def _vix_level(df: pd.DataFrame) -> IndicatorResult:
    vix = _col(df, "vix")
    return IndicatorResult(value=vix, score=ramp(vix, calm=15, stress=35))


def _vix_term_structure(df: pd.DataFrame) -> IndicatorResult:
    # VIX above VIX3M ("backwardation") means traders pay up for near-term protection.
    ratio = _col(df, "vix") / _col(df, "vix3m")
    return IndicatorResult(value=ratio, score=ramp(ratio, calm=0.88, stress=1.05))


def _credit_spread(df: pd.DataFrame) -> IndicatorResult:
    spread = _col(df, "baa10y")
    # Level is scored as the distance above the spread's own 2-year low, not a fixed floor.
    # BAA10Y compares ~25-year bonds with the 10-year Treasury, so the 10s-30s Treasury slope
    # moves its baseline for years at a time (e.g. ~1.6-1.9% in 2021-22), hiding real widening.
    above_low = spread - spread.rolling(504, min_periods=252).min()
    change_3m = spread - spread.shift(63)
    score = 0.5 * ramp(above_low, calm=0.25, stress=1.5) + 0.5 * ramp(
        change_3m, calm=0.0, stress=0.75
    )
    return IndicatorResult(value=spread, score=score)


def _financial_conditions(df: pd.DataFrame) -> IndicatorResult:
    nfci = _col(df, "nfci")  # 0 = average conditions; positive = tighter than average
    return IndicatorResult(value=nfci, score=ramp(nfci, calm=-0.5, stress=0.5))


def _market_trend(df: pd.DataFrame) -> IndicatorResult:
    spx = _col(df, "spx")
    vs_200d = spx / spx.rolling(200, min_periods=150).mean() - 1
    drawdown = spx / spx.rolling(252, min_periods=60).max() - 1
    score = 0.5 * ramp(vs_200d, calm=0.05, stress=-0.10) + 0.5 * ramp(
        drawdown, calm=-0.03, stress=-0.20
    )
    return IndicatorResult(value=drawdown * 100, score=score)


# --- fragility indicators -----------------------------------------------------------------


def _breadth(df: pd.DataFrame) -> IndicatorResult:
    # Equal-weight lagging cap-weight = gains concentrated in a few mega-caps.
    rel = _col(df, "rsp") / _col(df, "spy")
    change_6m = (rel / rel.shift(126) - 1) * 100
    return IndicatorResult(value=change_6m, score=ramp(change_6m, calm=0.0, stress=-8.0))


def _sahm_recovering(df: pd.DataFrame) -> pd.Series:
    """True once a recession signal is clearly over: the Sahm reading has fallen at least
    0.4pp from a 1-year peak that reached the 0.5 recession level.

    Without this, the Sahm rule stays maxed out for about a year after each recession
    (its 12-month low still includes pre-recession unemployment), and the yield curve's
    inversion memory keeps scoring the recovery as a new warning ("post-recession echo").
    """
    sahm = _col(df, "sahm")
    peak_1y = sahm.rolling(252, min_periods=60).max()
    return (peak_1y >= 0.5) & (peak_1y - sahm >= 0.4)


def _yield_curve(df: pd.DataFrame) -> IndicatorResult:
    curve = _col(df, "t10y3m")
    inversion_score = ramp(curve, calm=0.5, stress=-1.0)
    # The "un-inversion": curve was inverted in the last 2 years and is now re-steepening.
    # Historically recessions (and the worst equity drawdowns) cluster in this window.
    min_2y = curve.rolling(504, min_periods=60).min()
    resteepening = curve - min_2y
    # Forget an inversion once the recession it warned about has come and gone, i.e. a Sahm
    # recovery happened after the last inverted day. A new inversion re-arms the memory.
    pos = pd.Series(np.arange(len(df)), index=df.index)
    last_inverted = pos.where(curve < 0).ffill().fillna(-1)
    last_recovery = pos.where(_sahm_recovering(df)).ffill().fillna(-1)
    memory = (min_2y < 0) & (last_inverted > last_recovery)
    after_inversion = memory.astype(float) * (50 + 0.5 * ramp(resteepening, 0.0, 1.5))
    score = pd.concat([inversion_score, after_inversion], axis=1).max(axis=1, skipna=False)
    score = score.where(curve.notna())
    return IndicatorResult(value=curve, score=score)


def _sahm_rule(df: pd.DataFrame) -> IndicatorResult:
    sahm = _col(df, "sahm")  # >= 0.5 has signalled every US recession since 1970
    score = ramp(sahm, calm=0.0, stress=0.5).where(~_sahm_recovering(df), 0.0)
    return IndicatorResult(value=sahm, score=score.where(sahm.notna()))


def _valuation(df: pd.DataFrame) -> IndicatorResult:
    # "Buffett indicator": equity market value / GDP, scored by its own historical percentile
    # using only data available at each date (expanding window, no look-ahead).
    # Quarterly stock market value, marked to market daily with the S&P 500 (see catalog.py).
    # It reads ~100 most days since 2015 because the ratio is at record highs. Kept on purpose:
    # rolling or detrended percentiles were tested and lost the 2000/2007/2022 alerts (see README).
    equity_mv = _col(df, "equity_mv_per_spx") * _col(df, "spx")
    ratio = equity_mv / 1000 / _col(df, "gdp") * 100
    pct = ratio.expanding(min_periods=252 * 5).rank(pct=True)
    return IndicatorResult(value=ratio, score=ramp(pct, calm=0.5, stress=0.95))


INDICATORS: tuple[Indicator, ...] = (
    Indicator(
        "vix",
        "Volatility (VIX)",
        "trigger",
        0.15,
        "index pts",
        "Expected 30-day S&P 500 volatility. Calm below 15, extreme stress above 35.",
        _vix_level,
        ("vix",),
    ),
    Indicator(
        "vix_term",
        "Volatility term structure",
        "trigger",
        0.10,
        "VIX / VIX3M",
        "Above 1.0 means near-term fear exceeds 3-month fear (backwardation), "
        "typical of acute sell-offs.",
        _vix_term_structure,
        ("vix", "vix3m"),
    ),
    Indicator(
        "credit",
        "Credit spreads",
        "trigger",
        0.15,
        "% (Baa - 10y)",
        "Extra yield demanded on corporate debt. Rising spreads mean lenders see default risk.",
        _credit_spread,
        ("baa10y",),
    ),
    Indicator(
        "fin_conditions",
        "Financial conditions (NFCI)",
        "trigger",
        0.10,
        "index",
        "Chicago Fed index of funding, credit and leverage conditions. 0 = average; "
        "positive = tighter.",
        _financial_conditions,
        ("nfci",),
    ),
    Indicator(
        "trend",
        "Market trend",
        "trigger",
        0.15,
        "% from 1y high",
        "S&P 500 below its 200-day average and falling from its high confirms a downtrend.",
        _market_trend,
        ("spx",),
    ),
    Indicator(
        "yield_curve",
        "Yield curve",
        "fragility",
        0.12,
        "% (10y - 3m)",
        "Inversion, and especially re-steepening after inversion, has preceded most US recessions. "
        "The memory of an inversion is dropped once the recession that followed is over.",
        _yield_curve,
        ("t10y3m", "sahm"),  # sahm: drops the inversion memory after a recession
    ),
    Indicator(
        "sahm",
        "Labor market (Sahm rule)",
        "fragility",
        0.08,
        "pp",
        "Rise in the 3-month unemployment average vs its 12-month low. 0.5+ signals recession; "
        "scores 0 once unemployment is clearly falling after a spike.",
        _sahm_rule,
        ("sahm",),
    ),
    Indicator(
        "valuation",
        "Valuation (market cap / GDP)",
        "fragility",
        0.10,
        "% of GDP",
        "How expensive stocks are relative to the economy, vs this measure's own history. "
        "The quarterly stock market value is updated daily with the S&P 500.",
        _valuation,
        ("equity_mv_per_spx", "spx", "gdp"),
    ),
    Indicator(
        "breadth",
        "Market breadth",
        "fragility",
        0.05,
        "% (6m, EW vs CW)",
        "Equal-weight S&P lagging the cap-weighted index means a narrow, top-heavy rally.",
        _breadth,
        ("rsp", "spy"),
    ),
)

assert abs(sum(i.weight for i in INDICATORS) - 1.0) < 1e-9, "indicator weights must sum to 1"
