import { useMemo, useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { FedDashboard, MeetingOutcome, NextMeeting, TariffImpact } from "../api/types";
import { useFed } from "../hooks/useFed";
import { fmt, fmtDate, fmtDateTime } from "../lib/format";

const TARGET = 2;
const SERIES = [
  { key: "core_pce", label: "Core PCE", color: "#1c3d72" },
  { key: "pce", label: "PCE", color: "#5c7cfa" },
  { key: "core_cpi", label: "Core CPI", color: "#e8590c" },
  { key: "cpi", label: "CPI", color: "#f59f00" },
  { key: "fed_funds_upper", label: "Fed funds (upper)", color: "#868e96" },
] as const;
const CHARTED: ReadonlySet<string> = new Set(SERIES.map((s) => s.key));

const fmtMonth = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", year: "numeric" });
const pct = (n: number | null | undefined, d = 2) => (n == null ? "—" : `${fmt(n, d)}%`);
const bp = (n: number) => `${n > 0 ? "+" : ""}${fmt(n, 0)} bp`;
const range = (lo: number | null | undefined, hi: number | null | undefined) =>
  lo == null || hi == null ? "—" : `${fmt(lo, 2)}–${fmt(hi, 2)}%`;

function outcomeLabel(o: MeetingOutcome): string {
  if (o.change_bp === 0) return "Hold";
  return `${o.change_bp > 0 ? "Hike" : "Cut"} ${Math.abs(o.change_bp)} bp`;
}

function outcomeColor(o: MeetingOutcome): string {
  return o.change_bp > 0 ? "#e8590c" : o.change_bp < 0 ? "#2f9e6b" : "#868e96";
}

export function FedPage() {
  const { data, error } = useFed();

  if (error) return <div className="card error">Could not load the Inflation &amp; Fed data: {error}</div>;
  if (!data) return <div className="card muted">Loading inflation and Fed data… (first load takes a few seconds)</div>;
  if (!data.available) return <div className="card empty muted">{data.reason}</div>;

  return (
    <>
      <NextMeetingCard data={data} />
      <RatePathCard data={data} />
      <InflationCard data={data} />
      {data.tariffs && <TariffCard t={data.tariffs} />}
      <div className="fed-two">
        <ExpectationsCard data={data} />
        <TaylorCard data={data} />
      </div>
      <p className="small muted">
        Meeting odds and the rate path are what fed funds futures price in (the CME FedWatch method), not a forecast.
        Markets often reprice after data releases and Fed speeches. Inflation data: BEA, BLS, Dallas Fed, University of
        Michigan, via FRED. Tariff data: BEA customs duties and Census/BEA goods imports, via FRED. Not investment
        advice.
      </p>
    </>
  );
}

function NextMeetingCard({ data }: { data: FedDashboard }) {
  const p = data.policy;
  const m: NextMeeting | null = data.next_meeting;
  const top = m ? [...m.outcomes].sort((a, b) => b.probability - a.probability)[0] : null;
  return (
    <section className="card fed-next">
      <div>
        <div className="eyebrow">Fed funds target range now</div>
        <div className="fed-big">{range(p?.target_low, p?.target_high)}</div>
        <div className="small muted">
          Effective rate {pct(p?.effr)} on {fmtDate(p?.effr_date)}
        </div>
      </div>
      {m && top ? (
        <div className="fed-next-main">
          <div className="eyebrow">
            Next FOMC decision · {fmtDate(m.date)}
            {m.has_projections && " · with new projections (dot plot)"}
          </div>
          <div className="fed-big" style={{ color: outcomeColor(top) }}>
            {outcomeLabel(top)}: {fmt(top.probability * 100, 0)}%
          </div>
          <div className="prob-bar" role="img" aria-label="Outcome probabilities">
            {m.outcomes.map((o) => (
              <div
                key={o.change_bp}
                style={{ width: `${o.probability * 100}%`, background: outcomeColor(o) }}
                title={`${outcomeLabel(o)}: ${fmt(o.probability * 100, 1)}%`}
              />
            ))}
          </div>
          <ul className="prob-legend small">
            {m.outcomes.map((o) => (
              <li key={o.change_bp}>
                <span className="swatch" style={{ background: outcomeColor(o) }} />
                {outcomeLabel(o)} → {range(o.target_low, o.target_high)}: <b>{fmt(o.probability * 100, 1)}%</b>
              </li>
            ))}
          </ul>
          <div className="small muted">
            Market-implied from fed funds futures (expected change {bp(m.change_bp)}), quotes as of{" "}
            {fmtDateTime(data.futures_as_of)}.
          </div>
        </div>
      ) : (
        <div className="muted">{data.futures_error ?? "No upcoming meeting in the futures data."}</div>
      )}
    </section>
  );
}

/**
 * Y-axis for the rate path, snapped to 25 bp (one hike or cut) so ticks land on round
 * rates. A padded "dataMin - x" domain gives odd labels like 3.74% and lets Recharts
 * drop ticks unevenly. Steps widen to 50 bp when the path spans more than 1.5 points.
 */
function rateAxis(rates: number[]): { domain: [number, number]; ticks: number[] } | null {
  if (!rates.length) return null;
  const lo = Math.min(...rates) - 0.05;
  const hi = Math.max(...rates) + 0.05;
  const step = hi - lo > 1.5 ? 0.5 : 0.25;
  const min = Math.floor(lo / step) * step;
  const max = Math.ceil(hi / step) * step;
  const ticks: number[] = [];
  for (let v = min; v <= max + 1e-9; v += step) ticks.push(Math.round(v * 100) / 100);
  return { domain: [min, max], ticks };
}

function RatePathCard({ data }: { data: FedDashboard }) {
  if (!data.meetings.length) return null;
  const start = data.futures_start_rate;
  const points = [
    { label: "Now", rate: start },
    ...data.meetings.map((m) => ({ label: fmtDate(m.date), rate: m.implied_rate })),
  ];
  const axis = rateAxis(points.map((p) => p.rate).filter((r): r is number => r != null));
  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h3>Market-implied rate path</h3>
          <span className="muted small">
            Effective fed funds rate expected after each meeting. A step of 25 bp is one full hike or cut.
          </span>
        </div>
      </div>
      <div className="fed-path">
        <ResponsiveContainer width="100%" height={220}>
          <ComposedChart data={points} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="#eef1f5" vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0} angle={-20} textAnchor="end" height={50} />
            <YAxis
              domain={axis ? axis.domain : ["auto", "auto"]}
              ticks={axis?.ticks}
              tickFormatter={(v: number) => `${v.toFixed(2)}%`}
              tick={{ fontSize: 11 }}
              width={56}
            />
            <Tooltip formatter={(v: number) => [`${v.toFixed(3)}%`, "Implied rate"]} />
            <Line type="stepAfter" dataKey="rate" stroke="#1c3d72" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
        <table>
          <thead>
            <tr>
              <th>Decision</th>
              <th>Implied rate</th>
              <th>At meeting</th>
              <th>From today</th>
            </tr>
          </thead>
          <tbody>
            {data.meetings.map((m) => (
              <tr key={m.date}>
                <td>
                  {fmtDate(m.date)}
                  {m.has_projections && <span className="weight"> SEP</span>}
                </td>
                <td>{pct(m.implied_rate, 2)}</td>
                <td className={m.change_bp > 2 ? "hike" : m.change_bp < -2 ? "cut" : ""}>{bp(m.change_bp)}</td>
                <td>{bp(m.cumulative_bp)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const CHART_RANGES = [
  { label: "3Y", years: 3 },
  { label: "5Y", years: 5 },
  { label: "Since 2015", years: null },
] as const;

function InflationCard({ data }: { data: FedDashboard }) {
  const [rangeLabel, setRange] = useState<(typeof CHART_RANGES)[number]["label"]>("5Y");
  const [selected, setSelected] = useState("core_pce");
  const years = CHART_RANGES.find((r) => r.label === rangeLabel)?.years ?? null;
  const history = useMemo(() => {
    if (years == null) return data.history;
    const cutoff = new Date();
    cutoff.setFullYear(cutoff.getFullYear() - years);
    const iso = cutoff.toISOString().slice(0, 10);
    return data.history.filter((p) => p.date >= iso);
  }, [data.history, years]);

  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h3>Inflation</h3>
          <span className="muted small">
            12-month change. The Fed targets 2% on PCE; core (ex food and energy) is the best guide to the trend.
            Click a measure to highlight it on the chart.
          </span>
        </div>
        <div className="segmented" role="tablist">
          {CHART_RANGES.map((r) => (
            <button key={r.label} role="tab" aria-selected={rangeLabel === r.label} onClick={() => setRange(r.label)}>
              {r.label}
            </button>
          ))}
        </div>
      </div>
      <div className="fed-tiles">
        {data.inflation.map((m) => {
          const diff = m.yoy != null && m.yoy_prev != null ? m.yoy - m.yoy_prev : null;
          const body = (
            <>
              <div className="small muted">{m.label}</div>
              <div className="fed-tile-value">{pct(m.yoy)}</div>
              <div className="small">
                {diff != null && (
                  <span className={diff > 0 ? "hike" : diff < 0 ? "cut" : ""}>
                    {diff > 0 ? "▲" : diff < 0 ? "▼" : "•"} {fmt(Math.abs(diff), 2)} vs prior month
                  </span>
                )}
              </div>
              {m.annualised_3m != null && <div className="small muted">3-mo annualised {pct(m.annualised_3m)}</div>}
              <div className="small muted">{fmtMonth(m.period)}</div>
            </>
          );
          // Only measures drawn on the chart can be highlighted (the trimmed mean is a tile only).
          if (!CHARTED.has(m.key)) {
            return (
              <div key={m.key} className="fed-tile">
                {body}
              </div>
            );
          }
          return (
            <button
              key={m.key}
              type="button"
              className={m.key === selected ? "fed-tile fed-tile-button primary-tile" : "fed-tile fed-tile-button"}
              aria-pressed={m.key === selected}
              onClick={() => setSelected(m.key)}
            >
              {body}
            </button>
          );
        })}
      </div>
      <ResponsiveContainer width="100%" height={300}>
        <ComposedChart data={history} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#eef1f5" vertical={false} />
          <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(0, 7)} tick={{ fontSize: 11 }} minTickGap={40} />
          <YAxis tickFormatter={(v: number) => `${v}%`} tick={{ fontSize: 11 }} width={44} />
          <Tooltip
            labelFormatter={(d) => fmtMonth(String(d))}
            formatter={(v: number, name: string) => [`${v.toFixed(2)}%`, SERIES.find((s) => s.key === name)?.label ?? name]}
          />
          <Legend formatter={(name: string) => SERIES.find((s) => s.key === name)?.label ?? name} />
          <ReferenceLine y={TARGET} stroke="#2f9e6b" strokeDasharray="4 4" label={{ value: "2% target", fontSize: 11, fill: "#2f9e6b", position: "insideBottomLeft" }} />
          {SERIES.map((s) => (
            <Line
              key={s.key}
              dataKey={s.key}
              stroke={s.color}
              dot={false}
              strokeWidth={s.key === selected ? 2.75 : 1.5}
              strokeOpacity={s.key === selected ? 1 : 0.45}
              strokeDasharray={s.key === "fed_funds_upper" ? "5 3" : undefined}
              type={s.key === "fed_funds_upper" ? "stepAfter" : "monotone"}
              connectNulls
              isAnimationActive={false}
            />
          ))}
        </ComposedChart>
      </ResponsiveContainer>
    </section>
  );
}

function ExpectationsCard({ data }: { data: FedDashboard }) {
  return (
    <section className="card">
      <h3>Inflation expectations</h3>
      <p className="small muted">
        The Fed watches whether people and markets expect inflation to return to 2%. Well-anchored long-run expectations
        let it look through temporary price spikes.
      </p>
      <dl className="fed-list">
        {data.expectations.map((e) => (
          <div key={e.key}>
            <dt>{e.label}</dt>
            <dd>
              {pct(e.value)} <span className="small muted">({fmtDate(e.date)})</span>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function TaylorCard({ data }: { data: FedDashboard }) {
  const t = data.taylor;
  const p = data.policy;
  if (!t) return null;
  const mid = p?.target_low != null && p?.target_high != null ? (p.target_low + p.target_high) / 2 : null;
  // The benchmark is a range (r* between two values), so compare with its nearer edge.
  const comparison =
    mid == null || t.low == null || t.high == null
      ? null
      : mid < t.low
        ? `looser than the benchmark by at least ${fmt(t.low - mid, 2)} points`
        : mid > t.high
          ? `tighter than the benchmark by at least ${fmt(mid - t.high, 2)} points`
          : "within the benchmark range";
  return (
    <section className="card">
      <h3>Policy benchmark (Taylor rule)</h3>
      <p className="small muted">
        A textbook rule for where rates "should" be given inflation and unemployment. A benchmark, not a prediction; the
        Fed doesn't follow it mechanically.
      </p>
      <div className="fed-big">{range(t.low, t.high)}</div>
      <div className="small">
        vs. actual {range(p?.target_low, p?.target_high)}
        {comparison && <> — by this rule, policy is {comparison}.</>}
      </div>
      <dl className="fed-list">
        <div>
          <dt>Core PCE inflation (12-mo)</dt>
          <dd>{pct(t.core_pce_yoy)}</dd>
        </div>
        <div>
          <dt>Unemployment vs. CBO natural rate</dt>
          <dd>
            {pct(t.unemployment, 1)} vs {pct(t.natural_unemployment)}
          </dd>
        </div>
        <div>
          <dt>Neutral real rate (r*) assumed</dt>
          <dd>
            {fmt(t.r_star_low, 1)}–{fmt(t.r_star_high, 1)}%
          </dd>
        </div>
      </dl>
      <p className="small muted">
        Rate = r* + inflation + 0.5 × (inflation − 2) + 0.5 × output gap, with the output gap ≈ −2 × (unemployment −
        natural rate).
      </p>
    </section>
  );
}

const fmtQuarter = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`);
  return `Q${Math.floor(d.getMonth() / 3) + 1} ${d.getFullYear()}`;
};
const estRange = (lo: number, hi: number) => (lo === hi ? fmt(lo, 1) : `${fmt(lo, 1)}–${fmt(hi, 1)}`);

function TariffCard({ t }: { t: TariffImpact }) {
  const diff = t.effective_rate - t.previous_rate;
  const ex = t.core_pce_ex_tariffs;
  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h3>Tariff impact</h3>
          <span className="muted small">
            Effective tariff rate = customs duties collected ÷ goods imports. It runs below the headline tariff rates
            because of exemptions and buyers shifting to lower-tariff goods and countries.
          </span>
        </div>
      </div>
      <div className="fed-tiles">
        <div className="fed-tile">
          <div className="small muted">Effective tariff rate</div>
          <div className="fed-tile-value">{pct(t.effective_rate, 1)}</div>
          <div className="small">
            <span className={diff > 0 ? "hike" : diff < 0 ? "cut" : ""}>
              {diff > 0 ? "▲" : diff < 0 ? "▼" : "•"} {fmt(Math.abs(diff), 1)} vs prior quarter
            </span>
          </div>
          <div className="small muted">{fmtQuarter(t.quarter)}</div>
        </div>
        <div className="fed-tile">
          <div className="small muted">Before the 2025 increases</div>
          <div className="fed-tile-value">{pct(t.baseline_rate, 1)}</div>
          <div className="small muted">{t.baseline_year} average</div>
        </div>
        <div className="fed-tile">
          <div className="small muted">Peak</div>
          <div className="fed-tile-value">{pct(t.peak_rate, 1)}</div>
          <div className="small muted">{fmtQuarter(t.peak_quarter)}</div>
        </div>
        {ex && (
          <div className="fed-tile">
            <div className="small muted">Core PCE without tariffs (rough)</div>
            <div className="fed-tile-value">
              {fmt(ex.low, 1)}–{fmt(ex.high, 1)}%
            </div>
            <div className="small muted">
              vs {pct(ex.core_pce_yoy)} actual, using the {ex.estimate_source} estimate for {ex.estimate_period}
            </div>
          </div>
        )}
      </div>
      <ResponsiveContainer width="100%" height={220}>
        <ComposedChart data={t.history} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#eef1f5" vertical={false} />
          {/* Quarterly data: tick only Q1 dates so each year is labelled once. */}
          <XAxis
            dataKey="date"
            ticks={t.history.filter((p) => p.date.slice(5, 7) === "01").map((p) => p.date)}
            tickFormatter={(d: string) => d.slice(0, 4)}
            tick={{ fontSize: 11 }}
            minTickGap={20}
          />
          <YAxis tickFormatter={(v: number) => `${v}%`} tick={{ fontSize: 11 }} width={44} />
          <Tooltip
            labelFormatter={(d) => fmtQuarter(String(d))}
            formatter={(v: number) => [`${v.toFixed(2)}%`, "Effective tariff rate"]}
          />
          <ReferenceLine
            y={t.baseline_rate}
            stroke="#868e96"
            strokeDasharray="4 4"
            label={{ value: `${t.baseline_year} avg`, fontSize: 11, fill: "#868e96", position: "insideTopLeft" }}
          />
          <Line type="stepAfter" dataKey="rate" stroke="#e8590c" strokeWidth={2} dot={false} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
      <h4>How much it adds to inflation: Fed research</h4>
      <p className="small muted">
        Estimates differ by method and by the month they cover, so all of them are shown. Most of a tariff's effect
        reaches prices within 7–12 months, then fades from the 12-month rate once prices stop rising.
      </p>
      <table>
        <thead>
          <tr>
            <th>Source</th>
            <th>Refers to</th>
            <th>Tariffs added</th>
            <th>Measure</th>
          </tr>
        </thead>
        <tbody>
          {t.estimates.map((e) => (
            <tr key={e.url}>
              <td>
                <a href={e.url} target="_blank" rel="noreferrer">
                  {e.source}
                </a>{" "}
                <span className="small muted">({fmtMonth(e.published)})</span>
              </td>
              <td>{e.period}</td>
              <td>{estRange(e.low, e.high)}</td>
              <td className="small">{e.measure}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
