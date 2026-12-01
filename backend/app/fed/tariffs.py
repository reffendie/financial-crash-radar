"""Tariff impact card for the Inflation & Fed page.

Live part: the effective tariff rate, customs duties collected / goods imports (both FRED).
It is lower than the statutory rates because of exemptions and trade shifting toward
lower-tariff goods and countries, but it tracks what importers actually pay.

Impact on inflation: published Federal Reserve estimates, quoted as-is with their dates.
This app does not model pass-through itself; the estimates disagree (method matters), so
all of them are shown.
"""

from __future__ import annotations

import pandas as pd

# Customs duties, quarterly, billions of dollars SAAR (BEA NIPA).
DUTIES = "B235RC1Q027SBEA"
# Goods imports, monthly, millions of dollars SA (balance of payments basis).
IMPORTS = "BOPGIMP"
SERIES_IDS = (DUTIES, IMPORTS)

BASELINE_YEAR = 2024  # last full year before the 2025 tariff increases
CHART_START = pd.Timestamp("2015-01-01")

# Contribution of tariffs to core PCE inflation, in percentage points of the 12-month rate,
# unless `measure` says otherwise. Newest first. Update when new research is published.
RESEARCH_ESTIMATES = [
    {
        "source": "Minneapolis Fed",
        "published": "2026-08-01",
        "period": "July 2026",
        "low": 0.2,
        "high": 0.4,
        "measure": "Core PCE inflation, pp",
        "url": "https://www.minneapolisfed.org/article/2026/initially-delayed-the-pass-through-of-tariffs-to-consumer-prices-has-arrived",
    },
    {
        "source": "Dallas Fed",
        "published": "2026-05-05",
        "period": "March 2026",
        "low": 0.8,
        "high": 0.8,
        "measure": "Core PCE inflation, pp",
        "url": "https://www.dallasfed.org/research/economics/2026/0505",
    },
    {
        "source": "Minneapolis Fed",
        "published": "2026-04-01",
        "period": "Early 2026",
        "low": 0.5,
        "high": 0.5,
        "measure": "Core PCE inflation, pp",
        "url": "https://www.minneapolisfed.org/article/2026/tariffs-cant-explain-rising-goods-inflation",
    },
    {
        "source": "Federal Reserve Board",
        "published": "2026-04-08",
        "period": "Through February 2026",
        "low": 0.8,
        "high": 0.8,
        "measure": "Core PCE price level, %",
        "url": "https://www.federalreserve.gov/econres/notes/feds-notes/detecting-tariff-effects-on-consumer-prices-in-real-time-part-II-20260408.html",
    },
]


def effective_tariff_rate(duties: pd.Series, imports: pd.Series) -> pd.Series:
    """Quarterly duties / annualised goods imports, in %. Quarters with fewer than three
    months of imports are dropped so a partial quarter can't distort the latest reading."""
    duties = duties.dropna()
    imports = imports.dropna()
    q = imports.resample("QS").agg(["mean", "count"])
    annual_bn = (q["mean"] * 12 / 1000)[q["count"] == 3]
    rate = (duties / annual_bn * 100).dropna()
    return rate[rate.index.isin(duties.index)]


def build_tariffs(series: dict[str, pd.Series], core_pce_yoy: float | None) -> dict | None:
    """Card data, or None when the tariff series are missing (the rest of the page still
    renders)."""
    duties, imports = series.get(DUTIES), series.get(IMPORTS)
    if duties is None or imports is None or duties.dropna().empty or imports.dropna().empty:
        return None
    rate = effective_tariff_rate(duties, imports)
    baseline = rate[rate.index.year == BASELINE_YEAR]
    if len(rate) < 2 or baseline.empty:
        return None

    latest_q, latest = rate.index[-1], float(rate.iloc[-1])
    peak_q = rate.idxmax()
    base = float(baseline.mean())

    # Newest estimate of the core PCE *rate* contribution, applied to the latest reading.
    newest = next(e for e in RESEARCH_ESTIMATES if "inflation" in e["measure"])
    ex_tariffs = None
    if core_pce_yoy is not None:
        ex_tariffs = {
            "low": round(core_pce_yoy - newest["high"], 2),
            "high": round(core_pce_yoy - newest["low"], 2),
            "core_pce_yoy": core_pce_yoy,
            "estimate_source": newest["source"],
            "estimate_period": newest["period"],
        }

    chart = rate[rate.index >= CHART_START]
    return {
        "effective_rate": round(latest, 2),
        "quarter": latest_q.date(),
        "previous_rate": round(float(rate.iloc[-2]), 2),
        "baseline_rate": round(base, 2),
        "baseline_year": BASELINE_YEAR,
        "peak_rate": round(float(rate.max()), 2),
        "peak_quarter": peak_q.date(),
        "history": [{"date": ts.date(), "rate": round(float(v), 2)} for ts, v in chart.items()],
        "estimates": RESEARCH_ESTIMATES,
        "core_pce_ex_tariffs": ex_tariffs,
    }
