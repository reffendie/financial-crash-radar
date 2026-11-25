"""Synthetic demo data source.

Generates internally consistent series with a few built-in crash episodes, so the whole
system (pipeline, API, dashboard, backtest) can be run and tested without API keys or
network access. The numbers are NOT real market data and the UI labels them as demo.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

# (position in timeline 0..1, crash length in business days, crash depth as total log return)
_EPISODES: tuple[tuple[float, int, float], ...] = (
    (0.30, 160, -0.45),
    (0.52, 120, -0.35),
    (0.80, 25, -0.32),
    (0.92, 180, -0.25),
)


class DemoDataSource:
    name = "demo"
    release_dated_keys: frozenset[str] = frozenset()  # all series are dated by observation

    def __init__(self, seed: int = 42, end: date | None = None) -> None:
        self._seed = seed
        self._end = end

    def fetch(self, start: date) -> dict[str, pd.Series]:
        rng = np.random.default_rng(self._seed)
        end = pd.Timestamp(self._end or date.today())
        idx = pd.bdate_range(pd.Timestamp(start), end)
        n = len(idx)
        t = np.arange(n)

        stress = np.zeros(n)  # fast-moving market stress
        fragility = np.zeros(n)  # slow build-up of imbalances before a crash
        crash_drift = np.zeros(n)
        for pos, length, depth in _EPISODES:
            peak = int(pos * n)
            if peak + length >= n:
                continue
            # fragility builds ~2 years before the peak and fades after the trough
            build = np.clip((t - (peak - 500)) / 500, 0, 1) * (t <= peak + length)
            fade = np.clip(1 - (t - (peak + length)) / 120, 0, 1) * (t > peak + length)
            fragility = np.maximum(fragility, build + fade)
            # stress starts creeping up ~60 days before the peak, spikes during the crash
            pre = np.clip((t - (peak - 60)) / 60, 0, 1) * 0.35 * (t < peak)
            during = ((t >= peak) & (t <= peak + length)).astype(float)
            after = np.exp(-(t - (peak + length)) / 60) * (t > peak + length)
            stress = np.maximum(stress, pre + during + after * 0.8)
            crash_drift[peak : peak + length] += depth / length

        noise = rng.standard_normal(n)
        rets = 0.00035 + crash_drift + 0.007 * (1 + 2.0 * stress) * noise
        spx = 350 * np.exp(np.cumsum(rets))

        def ar_noise(scale: float, phi: float = 0.97) -> np.ndarray:
            e = rng.standard_normal(n) * scale
            out = np.zeros(n)
            for i in range(1, n):
                out[i] = phi * out[i - 1] + e[i]
            return out

        vix = np.clip(13 + 28 * stress + ar_noise(0.6), 9, 85)
        vix3m = vix / (0.86 + 0.24 * stress + ar_noise(0.004))
        baa10y = 1.9 + 1.8 * stress + 0.35 * fragility + ar_noise(0.02)
        nfci = -0.55 + 1.3 * stress + ar_noise(0.02)
        t10y3m = 1.6 - 2.4 * fragility * (stress < 0.9) + 0.9 * stress + ar_noise(0.03)
        lagged_stress = np.concatenate([np.zeros(80), stress[:-80]])
        sahm = np.clip(0.1 + 0.7 * lagged_stress + ar_noise(0.01), -0.2, None)

        spy = spx / 10
        rsp = spy * 0.6 * np.exp(-0.12 * fragility + ar_noise(0.002))
        gdp = 6000 * np.exp(0.045 * t / 252)
        equity_mv = (
            gdp
            * 1000
            * (0.9 + 0.9 * fragility)
            * (spx / pd.Series(spx).rolling(252, min_periods=1).mean().to_numpy())
        )

        daily = pd.DataFrame(
            {
                "spx": spx,
                "vix": vix,
                "vix3m": vix3m,
                "rsp": rsp,
                "spy": spy,
                "t10y3m": t10y3m,
                "baa10y": baa10y,
                "nfci": nfci,
                "sahm": sahm,
                "equity_mv": equity_mv,
                "gdp": gdp,
            },
            index=idx,
        )
        out = {k: daily[k] for k in ("spx", "vix", "rsp", "spy", "t10y3m", "baa10y")}
        out["vix3m"] = daily["vix3m"].loc["2006-07-17":]  # real index starts mid-2006
        out["nfci"] = daily["nfci"].resample("W-FRI").last()
        out["sahm"] = daily["sahm"].resample("MS").first()
        # Demo values are sampled on the quarter's first day, so that day's S&P is the reference.
        out["equity_mv_per_spx"] = (daily["equity_mv"] / daily["spx"]).resample("QS").first()
        out["gdp"] = daily["gdp"].resample("QS").first()
        return out
