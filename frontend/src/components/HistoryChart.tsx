import { useMemo, useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useHistory } from "../hooks/useDashboardData";
import { BAND_META, BAND_RANGES, fmt, fmtDate, yearsAgo } from "../lib/format";

const RANGES = [
  { label: "1Y", years: 1 },
  { label: "5Y", years: 5 },
  { label: "10Y", years: 10 },
  { label: "Max", years: null },
] as const;

interface Props {
  asOf: string;
  alertThreshold: number;
}

/**
 * First date of each calendar year, thinned to at most ~12 labels. Year-only labels on
 * Recharts' evenly spaced ticks can repeat a year (two ticks in 2017); anchoring ticks to
 * year starts makes each label appear once.
 */
function firstOfEachYear(dates: string[]): string[] {
  const starts: string[] = [];
  let prev = "";
  for (const d of dates) {
    const y = d.slice(0, 4);
    if (y !== prev) starts.push(d);
    prev = y;
  }
  // A range starting late in a year (10Y from Dec 2016) would put that year's label right
  // next to the following one; skip a partial first year.
  if (starts.length > 1 && starts[0].slice(5, 7) > "03") starts.shift();
  const step = Math.ceil(starts.length / 12);
  return starts.filter((_, i) => i % step === 0);
}

export function HistoryChart({ asOf, alertThreshold }: Props) {
  const [range, setRange] = useState<(typeof RANGES)[number]["label"]>("10Y");
  const years = RANGES.find((r) => r.label === range)?.years ?? null;
  const start = useMemo(() => (years ? yearsAgo(years) : undefined), [years]);
  const { data, error } = useHistory(start, asOf);
  const longRange = years == null || years >= 10;
  const yearTicks = useMemo(
    () => (longRange && data ? firstOfEachYear(data.map((p) => p.date)) : undefined),
    [longRange, data],
  );

  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h3>Risk score vs. S&amp;P 500</h3>
          <span className="muted small">Shaded bands: low / elevated / high / severe. S&amp;P 500 on a log scale.</span>
        </div>
        <div className="segmented" role="tablist">
          {RANGES.map((r) => (
            <button key={r.label} role="tab" aria-selected={range === r.label} onClick={() => setRange(r.label)}>
              {r.label}
            </button>
          ))}
        </div>
      </div>
      {error ? (
        <p className="error">{error}</p>
      ) : (
        <div className="chart">
          <ResponsiveContainer width="100%" height={340}>
            <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
              {BAND_RANGES.map((b) => (
                <ReferenceArea
                  key={b.band}
                  yAxisId="score"
                  y1={b.from}
                  y2={b.to}
                  fill={BAND_META[b.band].color}
                  fillOpacity={0.07}
                  ifOverflow="hidden"
                />
              ))}
              <CartesianGrid stroke="#e9ecef" vertical={false} />
              <XAxis
                dataKey="date"
                ticks={yearTicks}
                tickFormatter={(d: string) => (longRange ? d.slice(0, 4) : d.slice(0, 7))}
                minTickGap={40}
                tick={{ fontSize: 12 }}
              />
              <YAxis yAxisId="score" domain={[0, 100]} ticks={[0, 25, 50, 70, 100]} tick={{ fontSize: 12 }} />
              <YAxis
                yAxisId="spx"
                orientation="right"
                scale="log"
                domain={["auto", "auto"]}
                tickFormatter={(v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                tick={{ fontSize: 12 }}
                width={56}
              />
              <ReferenceLine
                yAxisId="score"
                y={alertThreshold}
                stroke="#495057"
                strokeDasharray="4 4"
                label={{ value: "alert", position: "insideTopLeft", fontSize: 11, fill: "#495057" }}
              />
              <Tooltip
                labelFormatter={(d) => fmtDate(String(d))}
                formatter={(v, name) => [fmt(Number(v), name === "Risk score" ? 1 : 0), name]}
              />
              <Line yAxisId="spx" dataKey="spx" name="S&P 500" stroke="#868e96" strokeWidth={1.2} dot={false} isAnimationActive={false} />
              <Line yAxisId="score" dataKey="score" name="Risk score" stroke="#1c3d72" strokeWidth={1.8} dot={false} connectNulls={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
