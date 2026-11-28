import { useMemo } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { RecessionDriver, RecessionMarket, RecessionPage as Page } from "../api/types";
import { useRecession } from "../hooks/useRecession";
import { fmt, fmtDate, fmtDateTime } from "../lib/format";

const MODEL_COLOR = "#1c3d72";
const NYFED_COLOR = "#e8590c";
const SOON_DAYS = 75; // markets closing sooner say little about the next 12 months

const pct = (p: number | null | undefined, d = 0) => (p == null ? "—" : `${fmt(p * 100, d)}%`);
const fmtMonth = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", year: "numeric" });
const daysUntil = (iso: string | null) => (iso ? (new Date(iso).getTime() - Date.now()) / 86_400_000 : Infinity);

export function RecessionPage() {
  const { data, error } = useRecession();

  if (error) return <div className="card error">Could not load the recession odds: {error}</div>;
  if (!data) return <div className="card muted">Loading recession odds… (first load takes a few seconds)</div>;
  if (!data.available) return <div className="card empty muted">{data.reason}</div>;

  return (
    <>
      <HeadlineCard data={data} />
      <DriversCard data={data} />
      <MarketsCard data={data} />
      <HistoryCard data={data} />
      <TrackRecordCard data={data} />
      <p className="small muted">
        Each number answers a slightly different question (see the labels), so they are shown side by side, not
        averaged. Recession dates: NBER. Treasury yields: FRED. Market prices: Kalshi and Polymarket public data. Not
        investment advice.
      </p>
    </>
  );
}

function HeadlineCard({ data }: { data: Page }) {
  const m = data.model!;
  const ny = data.nyfed!;
  return (
    <section className="card">
      <h3>Chance of a US recession ahead</h3>
      <p className="small muted">
        Yield-curve models, based on the 10-year minus 3-month Treasury spread:{" "}
        <b>{data.spread != null && data.spread > 0 ? "+" : ""}
          {fmt(data.spread, 2)} points</b>{" "}
        ({fmtMonth(data.as_of!)}). An inverted (negative) curve has come before every recession since 1968, but also
        before some that never came.
      </p>
      <div className="fed-tiles">
        <div className="fed-tile primary-tile">
          <span className="small muted">Our model · next 12 months</span>
          <span className="fed-tile-value">{pct(m.probability_12m)}</span>
          <span className="small">chance a recession starts by {fmtMonth(ny.target_month)}</span>
          <span className="small muted">Long-run average: {pct(m.base_rate_12m)}</span>
        </div>
        <div className="fed-tile">
          <span className="small muted">NY Fed model · 12 months ahead</span>
          <span className="fed-tile-value">{pct(ny.probability_12m)}</span>
          <span className="small">chance the US is in recession in {fmtMonth(ny.target_month)}</span>
          <span className="small muted">Published monthly by the New York Fed</span>
        </div>
        <div className="fed-tile">
          <span className="small muted">Next 6 months</span>
          <span className="fed-tile-value">≈ {pct(m.base_rate_6m)}</span>
          <span className="small">the long-run average (model: {pct(m.probability_6m)})</span>
          <span className="small muted">No model beat the average at 6 months in testing</span>
        </div>
      </div>
      <p className="small muted">
        {verdict(m.probability_12m, m.base_rate_12m)} The yield curve gave false alarms too: it read 90%+ through
        2022–24 and no recession followed (see the track record below).
      </p>
    </section>
  );
}

function verdict(p: number, base: number): string {
  if (p >= 0.5) return "Elevated: the curve is flashing a warning.";
  if (p >= base * 1.5) return "Above the long-run average.";
  if (p <= base * 0.67) return "Below the long-run average.";
  return "About the long-run average: no warning sign from the yield curve.";
}

const STATUS_ORDER = ["stressed", "watch", "calm", "no data"] as const;

function driverValue(d: RecessionDriver, v: number | null): string {
  if (v == null) return "—";
  const r = Number(v.toFixed(d.digits)) || 0; // also turns -0 into 0
  const sign = d.signed && r > 0 ? "+" : "";
  const unit = d.unit === "%" ? "%" : d.unit === "% net" ? "%" : ` ${d.unit}`;
  return `${sign}${fmt(r, d.digits)}${unit}`;
}

function threshold(d: RecessionDriver): string {
  const op = d.direction === "up" ? "≥" : "≤";
  return `watch ${op} ${driverValue(d, d.watch)}, stressed ${op} ${driverValue(d, d.stressed)}`;
}

function DriversCard({ data }: { data: Page }) {
  const drivers = data.drivers;
  if (!drivers.length) return null;
  const counts = STATUS_ORDER.map((s) => [s, drivers.filter((d) => d.status === s).length] as const).filter(
    ([, n]) => n > 0,
  );
  const groups = [...new Set(drivers.map((d) => d.group))];
  return (
    <section className="card">
      <h3>What drives recessions, and where each stands</h3>
      <p className="small muted">
        The forces behind past US recessions. A monitor, not a forecast: nothing here feeds the probabilities above.
        Watch and stressed lines are fixed from economic history.
      </p>
      <div className="driver-summary">
        {counts.map(([s, n]) => (
          <span key={s} className={`driver-pill ${s.replace(" ", "-")}`}>
            {n} {s}
          </span>
        ))}
      </div>
      <div className="table-wrap">
        <table className="drivers">
          <thead>
            <tr>
              <th>Driver</th>
              <th className="num">Now</th>
              <th className="num">A year ago</th>
              <th className="num" title="Median reading 6 months before each past recession that the data covers">
                Typical 6 mo before a recession
              </th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => (
              <DriverGroup key={g} group={g} drivers={drivers.filter((d) => d.group === g)} />
            ))}
          </tbody>
        </table>
      </div>
      {data.drivers_missing.length > 0 && (
        <p className="small error">Could not fetch: {data.drivers_missing.join(", ")}.</p>
      )}
      <p className="small muted">
        "Typical" is the median across past recessions the series covers (n shown); some series only start in the
        1990s. Data: FRED (Fed, BEA, BLS, Census, EIA, University of Michigan), latest revised values.
      </p>
    </section>
  );
}

function DriverGroup({ group, drivers }: { group: string; drivers: RecessionDriver[] }) {
  return (
    <>
      <tr className="driver-group">
        <td colSpan={5}>{group}</td>
      </tr>
      {drivers.map((d) => (
        <tr key={d.key}>
          <td>
            <div className="driver-label">{d.label}</div>
            <div className="small muted">{d.description}</div>
          </td>
          <td className="num">
            <b>{driverValue(d, d.value)}</b>
            <div className="small muted">{d.date ? fmtMonth(d.date) : ""}</div>
          </td>
          <td className="num">{driverValue(d, d.year_ago)}</td>
          <td className="num">
            {driverValue(d, d.pre_recession_median)}
            <div className="small muted">{d.pre_recession_n ? `n=${d.pre_recession_n}` : ""}</div>
          </td>
          <td>
            <span className={`driver-pill ${d.status.replace(" ", "-")}`}>{d.status}</span>
            <div className="small muted">{threshold(d)}</div>
          </td>
        </tr>
      ))}
    </>
  );
}

function MarketsCard({ data }: { data: Page }) {
  const ahead = data.markets.filter((m) => daysUntil(m.closes) > SOON_DAYS);
  const soon = data.markets.filter((m) => daysUntil(m.closes) <= SOON_DAYS);
  return (
    <section className="card">
      <h3>Prediction markets</h3>
      <p className="small muted">
        What traders are betting, with real money. Markets react to news the yield curve can't see, but thin markets
        can be noisy, and each venue defines "recession" its own way.
      </p>
      {data.market_errors.map((e) => (
        <p key={e} className="small error">
          {e}
        </p>
      ))}
      {data.markets.length === 0 ? (
        <p className="muted small">No open recession markets right now.</p>
      ) : (
        <div className="table-wrap">
          <table className="rec-markets">
            <thead>
              <tr>
                <th>Market</th>
                <th className="num">Chance</th>
                <th className="num">Bid–ask</th>
                <th className="num">24h volume</th>
                <th>Counts as recession</th>
              </tr>
            </thead>
            <tbody>
              {ahead.map((m) => (
                <MarketRow key={m.url + m.question} m={m} />
              ))}
              {soon.map((m) => (
                <MarketRow key={m.url + m.question} m={m} soon />
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="small muted">
        Prices as of {fmtDateTime(data.markets_fetched_at)}.
        {soon.length > 0 && " Greyed-out markets settle within weeks, so they say little about the year ahead."}
      </p>
    </section>
  );
}

function MarketRow({ m, soon = false }: { m: RecessionMarket; soon?: boolean }) {
  return (
    <tr className={soon ? "muted" : undefined}>
      <td>
        <a href={m.url} target="_blank" rel="noopener noreferrer">
          {m.venue}
        </a>
        : {m.question}
        <div className="small muted">Closes {fmtDate(m.closes)}</div>
      </td>
      <td className="num rec-prob">{pct(m.probability)}</td>
      <td className="num small">
        {m.bid != null && m.ask != null ? `${fmt(m.bid * 100, 0)}–${fmt(m.ask * 100, 0)}¢` : "—"}
      </td>
      <td className="num small">{m.volume_24h == null ? "—" : `$${fmt(m.volume_24h, 0)}`}</td>
      <td className="small">{m.resolves}</td>
    </tr>
  );
}

function HistoryCard({ data }: { data: Page }) {
  const rows = useMemo(
    () =>
      data.history.map((h) => ({
        date: h.date,
        model: h.model_12m == null ? null : h.model_12m * 100,
        nyfed: h.nyfed_12m == null ? null : h.nyfed_12m * 100,
      })),
    [data.history],
  );
  const recessions = useMemo(() => {
    const out: { from: string; to: string }[] = [];
    data.history.forEach((h, i) => {
      if (!h.recession) return;
      // End each band at the next month so a one-month recession still shows.
      const to = data.history[i + 1]?.date ?? h.date;
      if (data.history[i - 1]?.recession) out[out.length - 1].to = to;
      else out.push({ from: h.date, to });
    });
    return out;
  }, [data.history]);

  return (
    <section className="card">
      <h3>What the models said at the time</h3>
      <p className="small muted">
        Our model is shown as it would have read each month, fitted only on information available then. Grey bands are
        recessions.
      </p>
      <div style={{ width: "100%", height: 320 }}>
        <ResponsiveContainer>
          <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e9ecef" />
            <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(0, 4)} minTickGap={40} />
            <YAxis domain={[0, 100]} unit="%" width={48} />
            {recessions.map((r) => (
              <ReferenceArea key={r.from} x1={r.from} x2={r.to} fill="#adb5bd" fillOpacity={0.35} />
            ))}
            <ReferenceLine y={50} stroke="#adb5bd" strokeDasharray="4 4" />
            <Tooltip
              labelFormatter={(d) => fmtMonth(String(d))}
              formatter={(v) => (typeof v === "number" ? `${fmt(v, 0)}%` : "—")}
            />
            <Legend />
            <Line
              dataKey="model"
              name="Our model: recession starts within 12 months"
              stroke={MODEL_COLOR}
              dot={false}
              strokeWidth={2}
              isAnimationActive={false}
            />
            <Line
              dataKey="nyfed"
              name="NY Fed model: in recession 12 months later"
              stroke={NYFED_COLOR}
              dot={false}
              strokeWidth={1.5}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}

function TrackRecordCard({ data }: { data: Page }) {
  const m = data.model!;
  const thr = pct(m.alarm_threshold);
  return (
    <section className="card">
      <h3>How good is our 12-month model?</h3>
      <p className="small muted">
        Replayed month by month since 1985 using only what was known at the time, including the year or so NBER takes
        to date a recession.
      </p>
      <div className="fed-two">
        <div>
          <h4>Warnings before recessions (first month at {thr}+)</h4>
          <dl className="fed-list">
            {m.warnings.map((w) => (
              <div key={w.start}>
                <dt>Recession from {fmtMonth(w.start)}</dt>
                <dd>{w.months_ahead == null ? "missed" : `${w.months_ahead} months ahead`}</dd>
              </div>
            ))}
          </dl>
          <p className="small muted">
            The 2020 warning came from the 2019 inversion; the recession itself was caused by COVID.
          </p>
        </div>
        <div>
          <h4>Alarms with no recession within 18 months</h4>
          <dl className="fed-list">
            {m.false_alarms.map((f) => (
              <div key={f.start}>
                <dt>
                  {fmtMonth(f.start)} – {fmtMonth(f.end)}
                </dt>
                <dd>peak {pct(f.peak)}</dd>
              </div>
            ))}
          </dl>
          {m.pending_alarms.map((f) => (
            <p key={f.start} className="small">
              <b>Still open:</b> alarm since {fmtMonth(f.start)} (peak {pct(f.peak)}). Too recent to judge yet.
            </p>
          ))}
          <p className="small muted">The 2006–07 alarm was early: the recession began in January 2008.</p>
        </div>
      </div>
      <p className="small">
        When the model read {thr} or more ({m.alarm_months} months), a recession started within 12 months{" "}
        <b>{pct(m.alarm_hit_rate)}</b> of the time. Treat a high reading as "risk is elevated", not "a recession is
        coming". Outcomes are scored through {fmtMonth(m.labels_known_through)}.
      </p>
    </section>
  );
}
