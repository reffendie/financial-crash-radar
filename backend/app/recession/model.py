"""Recession-probability math. Pure functions on monthly pandas series (PeriodIndex, freq M).

Two yield-curve models, each answering a different question:

* NY Fed model (Estrella-Mishkin probit with the New York Fed's published coefficients):
  P(the US is in recession 12 months from now) = Phi(-0.5333 - 0.6330 * spread), where spread is
  the 10-year Treasury yield minus the 3-month bill on a bond-equivalent basis, monthly averages.
  Checked against published values (Oct 2026: 12.4%, May 2023: 70.9%).
* Our model: P(an NBER recession STARTS within the next h months), a ridge logistic regression
  on the 10y-3m spread (bill on a discount basis), refitted on labels that were known at the time.
  An offline test (2026-11-27) found it has some skill at 12 months and none at 6 months, and that
  it gave 90-99% through 2022-24 when no recession came.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import erf, sqrt

import numpy as np
import pandas as pd

NYFED_ALPHA, NYFED_BETA = -0.5333, -0.6330
ANNOUNCE_LAG = 12  # months before NBER would have dated a recession
MODEL_START = pd.Period("1968-01", "M")
REALTIME_START = pd.Period("1985-01", "M")
RIDGE = 1.0
ALARM = 0.5


def bond_equivalent(discount_pct: pd.Series | float) -> pd.Series | float:
    """3-month (91-day) bill: discount yield -> bond-equivalent yield, both in percent."""
    d = discount_pct / 100
    return 100 * 365 * d / (360 - 91 * d)


def nyfed_probability(spread_bey: pd.Series) -> pd.Series:
    phi = np.vectorize(lambda x: 0.5 * (1 + erf(x / sqrt(2))))
    return pd.Series(phi(NYFED_ALPHA + NYFED_BETA * spread_bey.to_numpy()), index=spread_bey.index)


def to_monthly(s: pd.Series) -> pd.Series:
    s = s.dropna()
    return s.groupby(s.index.to_period("M")).mean()


def monthly_rate(monthly: pd.Series, daily: pd.Series) -> pd.Series:
    """FRED monthly averages, extended with daily-data averages for months not yet published."""
    return to_monthly(monthly).combine_first(to_monthly(daily))


def recession_starts(usrec: pd.Series) -> pd.Series:
    """1.0 in the first month of each NBER recession (USREC 0 -> 1)."""
    return ((usrec == 1) & (usrec.shift(1) == 0)).astype(float)


def start_targets(usrec: pd.Series, h: int, last_known: pd.Period) -> pd.Series:
    """1 if a recession starts in months t+1..t+h; NaN while in recession or not yet known."""
    starts = recession_starts(usrec)
    y = (sum(starts.shift(-k) for k in range(1, h + 1)) > 0).astype(float)
    y[usrec == 1] = np.nan
    y[y.index > last_known - h] = np.nan
    return y


@dataclass
class Logit:
    mu: np.ndarray
    sd: np.ndarray
    beta: np.ndarray

    def predict(self, X: np.ndarray) -> np.ndarray:
        Z = np.c_[np.ones(len(X)), (X - self.mu) / self.sd]
        return 1 / (1 + np.exp(-(Z @ self.beta)))


def fit_logit(X: np.ndarray, y: np.ndarray, ridge: float = RIDGE) -> Logit:
    """Ridge logistic regression by IRLS on standardised inputs (intercept unpenalised)."""
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1
    Z = np.c_[np.ones(len(X)), (X - mu) / sd]
    b = np.zeros(Z.shape[1])
    pen = np.r_[0, np.full(Z.shape[1] - 1, ridge)]
    for _ in range(100):
        p = 1 / (1 + np.exp(-Z @ b))
        H = (Z * (p * (1 - p) + 1e-9)[:, None]).T @ Z + np.diag(pen)
        step = np.linalg.solve(H, Z.T @ (y - p) - pen * b)
        b += step
        if np.abs(step).max() < 1e-8:
            break
    return Logit(mu, sd, b)


def current_probability(spread: pd.Series, y: pd.Series) -> float:
    """Fit on every label known today and score the latest month."""
    ok = y.notna() & spread.notna()
    m = fit_logit(spread[ok].to_numpy()[:, None], y[ok].to_numpy())
    return float(m.predict(np.array([[spread.dropna().iloc[-1]]]))[0])


def realtime_path(spread: pd.Series, y: pd.Series, h: int) -> pd.Series:
    """What the model would have said each month, fitted only on labels known by then."""
    out = {}
    ok = spread.notna()
    for T in spread.loc[REALTIME_START:].index:
        train = y.notna() & ok & (y.index + h + ANNOUNCE_LAG <= T)
        if not ok[T] or train.sum() < 60 or y[train].sum() < 2:
            continue
        m = fit_logit(spread[train].to_numpy()[:, None], y[train].to_numpy())
        out[T] = float(m.predict(np.array([[spread[T]]]))[0])
    return pd.Series(out, dtype=float)


def scorecard(
    path: pd.Series, y: pd.Series, usrec: pd.Series, h: int, last_known: pd.Period
) -> dict:
    """How the real-time path did: warnings before recessions, false alarms, calibration.

    An alarm is judged only once its window (h + 6 months) has passed and NBER would have dated
    a recession in it (`last_known`); newer alarms are reported as pending.
    """
    starts = [p for p in recession_starts(usrec).loc[lambda s: s == 1].index if p > path.index[0]]
    warnings = []
    for s in starts:
        seg = path[(path.index >= s - 24) & (path.index <= s - 1)]
        hit = seg[seg >= ALARM]
        warnings.append({"start": s, "months_ahead": None if hit.empty else (s - hit.index[0]).n})

    episodes: list[list[pd.Period]] = []
    for T in path.index[path >= ALARM]:
        if episodes and (T - episodes[-1][-1]).n <= 6:
            episodes[-1].append(T)
        else:
            episodes.append([T])
    false_alarms, pending = [], []
    for e in episodes:
        if any(0 <= (s - e[0]).n <= h + 6 for s in starts):
            continue
        item = {"start": e[0], "end": e[-1], "peak": float(path[e].max())}
        (false_alarms if e[0] + h + 6 <= last_known else pending).append(item)

    known = y.reindex(path.index)
    alarm = (path >= ALARM) & known.notna()
    return {
        "base_rate": float(y.mean()),
        "alarm_months": int(alarm.sum()),
        "alarm_hit_rate": None if alarm.sum() == 0 else float(known[alarm].mean()),
        "warnings": warnings,
        "false_alarms": false_alarms,
        "pending_alarms": pending,
    }
