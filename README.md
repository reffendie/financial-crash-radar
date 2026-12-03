# US Financial Crash Radar

A US stock-market stress early-warning system (S&P 500, US Treasuries, US credit and US
economic data). It pulls free market and economic data every
trading day, scores 9 warning signals that have historically come before major drawdowns,
combines them into a single **0–100 crash-risk score**, backtests that score against every
20%+ bear market since 1990, and shows everything on a React dashboard.

> **Read this first.** No system can reliably predict crashes. High scores have often been
> followed by calm markets, and some crashes (e.g. the 2020 COVID crash) started from low
> readings. Treat the score as a gauge of *current risk conditions*, not a forecast of
> *when*. This is not investment advice.

## Architecture

```
frontend/  React 18 + TypeScript + Vite + Recharts      → dashboard (port 5173)
backend/   Python 3.11+ FastAPI + pandas + SQLAlchemy   → API, risk engine, scheduler (port 8000)
             app/data/        FRED/ALFRED + Yahoo Finance clients, synthetic demo source
             app/engine/      point-in-time alignment, composite scoring, backtest
             app/indicators/  the 9 indicator definitions (one place to tune/add signals)
             app/fed/         Inflation & Fed page: FOMC calendar, FedWatch math, Taylor rule
             app/recession/   Recession odds page: yield-curve models, prediction markets
             app/outlook/     Outlook page: next-week range/odds, events, sectors, new-cash timing
             app/services/    pipeline orchestration, daily APScheduler job, futures preview
             app/api/         REST endpoints
             tests/           pytest suite (runs fully offline on demo data)
```

Data flow: `fetch → align (with publication lags, no look-ahead) → score → backtest → SQLite → API → dashboard`

## Quick start

**Prerequisites:** Python 3.11+, Node 18+, and a free FRED API key
(https://fred.stlouisfed.org/docs/api/api_key.html; takes about a minute).

```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # then paste your FRED_API_KEY into .env
uvicorn app.main:app --reload --port 8000

# 2. Frontend (new terminal)
cd frontend
npm install
npm run dev                                            # open http://localhost:5173
```

On first start the backend sees an empty database and downloads ~35 years of data in the
background (about a minute). The dashboard shows progress and fills in when it's done.

**No API key yet?** Set `DATA_SOURCE=demo` in `backend/.env` to run the whole system on
synthetic data. The dashboard shows a yellow **DEMO DATA** badge so it can't be mistaken
for real readings.

Interactive API docs: http://localhost:8000/docs

## The indicators

| Group | Indicator | Source | Weight | Calm → stress |
|---|---|---|---|---|
| Trigger | Volatility (VIX) | Yahoo `^VIX` | 15% | 15 → 35 |
| Trigger | Volatility term structure | `^VIX / ^VIX3M` | 10% | 0.88 → 1.05 (backwardation) |
| Trigger | Credit spreads | FRED `BAA10Y` | 15% | distance above 2-year low 0.25→1.5pp and 3-month widening 0→0.75pp |
| Trigger | Financial conditions | ALFRED `NFCI` (first release) | 10% | −0.5 → +0.5 |
| Trigger | Market trend | Yahoo `^GSPC` | 15% | vs 200-day avg +5%→−10%; drawdown −3%→−20% |
| Fragility | Yield curve | FRED `T10Y3M` | 12% | inversion +0.5→−1.0%, plus a re-steepening-after-inversion signal (dropped once the recession that followed is over) |
| Fragility | Labor market (Sahm rule) | FRED `SAHMREALTIME` | 8% | 0 → 0.5; 0 once the reading is 0.4+ below its 1-year peak (recovery) |
| Fragility | Valuation (market cap / GDP) | ALFRED `NCBEILQ027S`, `GDP` (first release), marked to market daily with `^GSPC` | 10% | expanding historical percentile 50th → 95th |
| Fragility | Market breadth | Yahoo `RSP / SPY` | 5% | 6-month relative change 0 → −8% |

Each indicator becomes a 0–100 sub-score. The composite is the weighted average of the
sub-scores that have data, with weights renormalised (e.g. `^VIX3M` only starts in 2006).
**Coverage** shows how much of the total weight had data. If coverage is below 50%, no
score is shown.

Bands: **Low** < 25 ≤ **Elevated** < 50 ≤ **High** < 70 ≤ **Crisis** (API key `severe`).
Scores of 70+ have come during crashes already under way, often near the bottom, so the
dashboard labels them "Crisis under way" and not as a signal to sell.

To tune or add a signal, edit `backend/app/indicators/definitions.py`. Each indicator is a
small pure function plus a metadata entry, and a test checks that the weights still sum to 1.
The dashboard's **How it works** side panel (the ⓘ next to each indicator) explains every
formula with worked examples from today's data; its text lives in `frontend/src/lib/indicatorHelp.ts`, so update
it when you change a threshold, window or weight.

## Backtest methodology

* **Point-in-time:** each series is shifted forward by its publication lag before
  alignment. For example, quarterly GDP isn't used until about 120 days after its reference
  date, and nothing is back-filled.
* **First-release data for revised series:** `GDP`, `NCBEILQ027S` and `NFCI` are revised
  after publication, so they come from ALFRED (FRED's archive of past versions). Each value
  is the figure *as first published*, dated by its actual release day, so no publication
  lag is needed for them. Observations older than ALFRED's archive for that series use the
  earliest archived version plus the publication lag.
* **Threshold table:** for each threshold, the share of days the score was at or above it,
  the *hit rate* (how often a 15%+ fall followed within 6 months), *events caught* (recall),
  and *lift* (hit rate ÷ base rate).
* **Band table:** for each score band, how often a 15%+ fall followed within 6 months and the
  median S&P 500 return over the next 6 and 12 months (shown in the help panel).
* **Episode table:** every 20%+ peak-to-trough decline, the score at the peak, the highest
  score before the trough, and when the score first crossed the alert threshold relative to
  the peak. An alert only counts once the score stays at or above the threshold for 3 trading
  days in a row, so one-day spikes aren't credited as early warnings.

Known limitations, worth reading before trusting the numbers:

* ALFRED's archive starts in Dec 1991 for `GDP`, May 2011 for `NFCI` and Jun 2013 for
  `NCBEILQ027S`. Before those dates the backtest uses values from the earliest archived
  version, which were revised before then and may differ from what was known at the time;
  this affects valuation and financial conditions in the 2000 and 2008 episodes. `NFCI`
  didn't exist before 2011 at all; its earlier history was built later.
* First releases are chained across GDP benchmark revisions, which can create small level
  jumps in the market-cap/GDP ratio and its historical percentile.
* The other FRED series use today's values. Market rates (`T10Y3M`, `BAA10Y`) are
  essentially never revised, and `SAHMREALTIME` is already built from first-release data.
* Valuation has scored near 100 most days since 2015, because market cap / GDP has been at or near
  record highs (241% in Nov 2026 vs 160% at the 2000 peak). This is deliberate: rolling 10–20 year
  percentiles barely change it (and 10–15 years lose the 2022 alert), and trend-adjusted versions
  lose the 2000 and 2007 early warnings. It mostly adds a steady ~10 points to the composite.
* The thresholds and weights are hand-set from well-known historical behaviour, not
  fitted. That avoids overfitting but isn't optimised. With only about 6 bear markets since
  1990, any fitted model would be badly overfit.
* Trigger signals tend to *confirm* sell-offs at or just after the peak. The slow
  fragility signals are what give earlier warning, and they also stay high for long
  stretches.

## Daily schedule

APScheduler runs the pipeline Monday–Friday at **18:30 America/New_York**, after the US
close and once FRED has updated. Change this with `SCHEDULE_HOUR`, `SCHEDULE_MINUTE` and
`SCHEDULE_TIMEZONE`. The scheduler runs inside the API process, so the backend has to stay
running for the daily update to happen. Each run recomputes the full history, so data
revisions are picked up (except for the ALFRED series, which deliberately keep their
first-release values), and is recorded in the `pipeline_runs` table. You can also click
**Refresh now** in the dashboard or call `POST /api/refresh`.

## What changed

The dashboard's **What changed** card explains a move in the score over 1 day, 1 week or 1
month. Because the composite is a weighted mean over the indicators with data, the change
splits exactly into per-indicator contributions:
`w_i × score_i,now ÷ W_now − w_i × score_i,then ÷ W_then` (W = total weight with data). They add
up to the total change, up to rounding of the stored sub-scores. It reads stored history only
(`backend/app/engine/attribution.py`, `GET /api/risk/changes`).

## Futures preview

Between runs, the dashboard shows a **futures preview**: the score if the market closed at
the current futures levels. It is a "what if it closed now" estimate, not a forecast of
tomorrow.

* S&P 500 = last cached close × the E-mini future's (`ES=F`) move since that close. Using the
  move rather than the futures level keeps the futures basis out of it. On half-days the
  reference is the 13:00 close; after a mid-session refresh it is the refresh time.
* VIX and VIX3M = their latest Yahoo quote, only if it is newer than that reference.
* Everything else (credit, NFCI, yield curve, Sahm, valuation inputs, breadth ETFs) is held
  at its last value.

Each pipeline run caches its raw series next to the database (`data/<db name>.raw.pkl`), so
the preview never calls FRED. The preview is computed on request (memoised for 60 s) and is
never stored, so it can't leak into the history or the backtest. It is only available with
live data. Known limitation: across a quarterly futures roll (mid-March, June, September,
December) the move includes the gap between the two contracts.

## Inflation & Fed page

A second page (**Inflation & Fed** tab, `#/fed`) shows inflation and what markets expect the
Fed to do. It is separate from the crash-risk score and feeds nothing into it.

* **Inflation:** 12-month and 3-month annualised change in PCE, core PCE (the Fed's target
  measure), CPI and core CPI, computed from the FRED index levels, plus the Dallas Fed
  trimmed-mean PCE. Charted against the 2% target and the fed funds upper bound.
* **Expectations:** 5-year and 5y5y-forward breakevens (`T5YIE`, `T5YIFR`) and the Michigan
  1-year survey (`MICH`).
* **Next FOMC decision:** cut/hold/hike odds from 30-day fed funds futures (Yahoo `ZQ<month><yy>.CBT`
  contracts), using the CME FedWatch method. A contract settles on the month's average
  effective rate, so for a decision on day d of an N-day month,
  `average = d/N × rate before + (N−d)/N × rate after`. Where the month after a meeting has
  no decision, its contract is used directly as the post-meeting rate. The expected change is
  split between the two nearest 25 bp outcomes. Later meetings show the implied rate path
  only. The generic `ZQ=F` symbol is avoided because Yahoo's front-month mapping jumps.
* **Taylor rule:** r* + core PCE + 0.5 × (core PCE − 2) + 0.5 × output gap, with the gap from
  Okun's law (−2 × (unemployment − CBO natural rate for the current quarter)), shown for r* of
  0.5–1.0%. A benchmark, not a prediction.

FOMC decision dates are hard-coded in `backend/app/fed/calendar.py` with their sources; update
them when the Fed publishes a new schedule. The page needs live data (unavailable in demo
mode). FRED data is memoised for 6 hours and futures for 10 minutes; nothing is stored.

## Recession odds page

`#/recession` shows the chance of a US recession 6 and 12 months ahead, from three independent
sources shown side by side (each defines the event differently, so they're never averaged):

| Source | Question it answers |
|---|---|
| **Our model** | Will an NBER recession *start* within the next 12 (or 6) months? |
| **NY Fed model** | Will the US be *in* recession 12 months from now? |
| **Prediction markets** (Kalshi, Polymarket) | Two negative GDP quarters (Polymarket also counts an NBER call) by the market's end date |

- **Our model** is a ridge logistic regression on the 10-year minus 3-month Treasury spread,
  fitted on NBER recession starts since 1968. Labels count only once NBER would have dated the
  recession (about 12 months later). The page replays it month by month since 1985 using only
  what was known at the time and shows its track record: warnings 9–24 months before the 1990,
  2001 and 2008 recessions (2020's came from the 2019 inversion, but COVID caused that recession),
  plus false alarms, including 90–99% through 2022–24 with no recession. At 6 months no model
  beat the long-run average in testing, so the page leads with the average there.
  An offline test of other inputs (credit spreads, jobless claims, Fed hikes, building permits,
  S&P 500) found none improved on the yield curve alone.
- **NY Fed model**: the New York Fed's published probit,
  `Φ(−0.5333 − 0.6330 × spread)`, with the 3-month bill on a bond-equivalent basis (matches
  their published values, e.g. 12.4% for Oct 2026).
- **Markets**: Kalshi series `KXRECSSNBER` and Polymarket "US recession by end of …" events, from
  their public APIs (no keys). Markets that settle within weeks are greyed out.

**What drives recessions** (a panel on the same page) lists the forces behind past US recessions,
grouped as Fed policy (real policy rate, hikes over 12 months), energy (oil vs a year ago), credit
(bank lending standards, bank credit growth), housing (permits), business (capital-goods orders,
profits), early job signs (temp help, factory hours, jobless claims) and consumers (sentiment).
Each row shows today's reading, a year ago, the median reading 6 months before past recessions,
and a calm / watch / stressed status against fixed lines set from economic history. It's a
monitor, not a model: nothing is fitted, and nothing feeds the probabilities
(`backend/app/recession/drivers.py`).

It's separate from the crash-risk score: nothing is stored, and nothing feeds the score. FRED data
and the fitted model are cached for 6 hours, market prices for 10 minutes. It needs live data
(unavailable in demo mode). Code: `backend/app/recession/`.

## Outlook page

`#/outlook` answers "what conditions am I putting new money into this week?" It does **not** call
next week's direction: the S&P 500 rose in about 57% of weeks since 1990, and no public signal
beats that by enough to matter. What it shows instead (code: `backend/app/outlook/`):

* **Next-week range:** the VIX's textbook 1-week move (VIX × √(5/252)) overstates real moves
  (about 83% of weeks, not 68%, stayed inside ±1 standard deviation), so the range is calibrated: every
  past weekly move is divided by the VIX-implied move at the time, and the middle 68% / 90% of
  those ratios are scaled by today's VIX. When realized 20-day volatility runs 10+ points above
  the VIX, a warning shows how often similar past weeks fell below the 90% range.
* **Big-week odds by VIX level:** how often a week fell 3%+, fell 5%+ or rose 3%+, grouped by the
  VIX at its start. A high VIX raises the odds of big up weeks as much as big down weeks. A real-time
  replay (only outcomes known at the time, non-overlapping weeks) reports Brier skill against the
  all-weeks average and a calibration table: small but positive skill.
* **Scheduled events** in the next 7 days: FOMC decisions (`fed/calendar.py`), CPI, jobs, PCE and
  GDP release dates from FRED's release calendar, and quarterly options expiry. No earnings dates.
* **Sectors:** the 11 SPDR sector ETFs (dividend-adjusted): returns, 12-month return vs the S&P 500,
  price vs 200-day average, drawdown from the 52-week high, volatility, 2-year weekly beta, and
  average move in weeks the S&P fell 3%+ relative to the S&P's. No valuation (no free P/E history).
* **Lump sum vs. spreading in:** for every month since 1993, investing all at once in SPY vs 1/12 a
  month over 12 months (cash earning the 3-month T-bill rate), valued 12 months later and grouped
  by the crash radar's band on the start date. Overall all-at-once won about three times in four;
  starting in the High band it won well under half, but those rows rest on a few overlapping episodes.

Live data only (unavailable in demo mode). Prices are memoised for an hour; nothing is stored, and
nothing feeds the crash-risk score.

## API

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Liveness |
| GET | `/api/status` | Running flag, last run, next scheduled run |
| GET | `/api/risk/latest` | Latest composite, band, group scores, all indicator readings |
| GET | `/api/risk/history?start=&end=&max_points=` | Daily score + S&P 500 and its all-time high to date (downsampled) |
| GET | `/api/risk/changes?days=1` | Score change vs. N trading days earlier, split into each indicator's contribution |
| GET | `/api/risk/preview` | Futures preview: score if the market closed at current futures/VIX levels (not stored) |
| GET | `/api/recession` | Recession odds: our yield-curve model, the NY Fed model, prediction markets, track record |
| GET | `/api/outlook` | Next-week range and big-move odds, scheduled events, sectors, lump sum vs. spreading in |
| GET | `/api/fed` | Inflation measures, expectations, Taylor rule, market-implied FOMC odds and rate path |
| GET | `/api/backtest` | Threshold stats and bear-market episodes |
| POST | `/api/refresh` | Start a pipeline run (202; 409 if one is already running) |

## Development

```bash
cd backend && pytest && ruff check . && ruff format --check .   # runs offline
cd frontend && npm run typecheck && npm run build
```

`make dev-backend`, `make dev-frontend`, `make test` and `make demo` are shortcuts.
`docker compose up` runs the backend in a container with a persistent data volume.

## Kubernetes

Manifests are in `k8s/base/` (plain YAML plus a `kustomization.yaml`), with a local-cluster
overlay in `k8s/overlays/local/`. Two images:

* `crash-radar-api` (`backend/Dockerfile`): the FastAPI app with the daily scheduler.
* `crash-radar-web` (`frontend/Dockerfile`): the built dashboard served by unprivileged
  nginx on port 8080, which also proxies `/api` to the API Service. The browser sees one
  origin, so no CORS setup is needed.

```bash
# 1. Build and push the images (replace REGISTRY)
docker build -t REGISTRY/crash-radar-api:v1 backend && docker push REGISTRY/crash-radar-api:v1
docker build -t REGISTRY/crash-radar-web:v1 frontend && docker push REGISTRY/crash-radar-web:v1
cd k8s/base && kustomize edit set image \
  crash-radar-api=REGISTRY/crash-radar-api:v1 crash-radar-web=REGISTRY/crash-radar-web:v1

# 2. Namespace + FRED key Secret (from your shell, never from a committed file)
kubectl apply -f namespace.yaml
kubectl -n crash-radar create secret generic crash-radar-secrets \
  --from-literal=FRED_API_KEY="$FRED_API_KEY"

# 3. Everything else (edit the host/ingressClassName in ingress.yaml first)
kubectl apply -k .
kubectl -n crash-radar port-forward svc/crash-radar-web 8080:80   # or use the Ingress
```

For a cluster on your own machine (OrbStack, Docker Desktop, kind), the local overlay uses
images built locally with a `:dev` tag (no registry) and leaves out the Ingress:

```bash
docker build -t crash-radar-api:dev backend
docker build -t crash-radar-web:dev frontend
kubectl create namespace crash-radar
kubectl -n crash-radar create secret generic crash-radar-secrets \
  --from-literal=FRED_API_KEY="$FRED_API_KEY"
kubectl apply -k k8s/overlays/local
kubectl -n crash-radar port-forward svc/crash-radar-web 8080:80
```

kind needs the images loaded into the cluster first (`kind load docker-image crash-radar-api:dev crash-radar-web:dev`).

Constraints:

* **The API must stay at one replica** (`strategy: Recreate`). It writes SQLite on a
  ReadWriteOnce volume and runs the scheduler in-process; two pods would fight over the file
  and run the pipeline twice. Scaling out needs Postgres and a CronJob calling
  `POST /api/refresh` instead of the in-process scheduler.
* The volume (`crash-radar-data`, 1 Gi) holds the database and the futures-preview cache. On
  first start with an empty volume, the API runs the pipeline once in the background.
* Settings live in the `crash-radar-config` ConfigMap (same names as the env vars). Set
  `DATA_SOURCE=demo` to run without a FRED key.
* The dashboard has no login and `POST /api/refresh` is open. Keep the Ingress internal or
  put authentication in front of it.
* On a local cluster without a registry (kind, Docker Desktop), load the images into the
  cluster and use a non-`latest` tag so Kubernetes doesn't try to pull them.

## Ideas for next steps

* Email/Slack alerts when the score crosses the threshold (the pipeline already knows the
  previous and new values)
* Postgres instead of SQLite for multi-user deployment (only `DATABASE_URL` changes)

## Disclaimer

This project is for information and education only. It is not investment, financial, tax or
legal advice, and nothing it shows is a recommendation to buy or sell anything. The scores,
backtests, recession odds and futures preview can be wrong, late or based on incomplete data.
Market data comes from third-party providers (FRED/ALFRED, Yahoo Finance, Kalshi, Polymarket)
under their own terms of use; check those terms before relying on or redistributing the data.
Use it at your own risk.

## License

[MIT](LICENSE)
