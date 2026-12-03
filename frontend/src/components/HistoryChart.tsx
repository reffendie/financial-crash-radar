import { useMemo, useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Band, Episode, HistoryPoint } from "../api/types";
import { useHistory } from "../hooks/useDashboardData";
import { BAND_META, BAND_RANGES, bandFor, fmtDate, yearsAgo } from "../lib/format";

const RANGES = [
  { label: "1Y", years: 1 },
  { label: "5Y", years: 5 },
  { label: "10Y", years: 10 },
  { label: "Max", years: null },
] as const;

const INK = "#1f2933";
const SPX_TICKS = [100, 200, 300, 500, 1000, 1500, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 10000, 15000, 20000];
const MARGIN = { top: 8, right: 100, bottom: 0, left: 0 };
const Y_AXIS_WIDTH = 52;
const LABEL_GAP_PX = 150; // about one label's width

interface Props {
  asOf: string;
  episodes: Episode[];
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

/**
 * Runs of consecutive days in the same risk band, as background areas. Each run ends where
 * the next begins so the background has no gaps; days without a score get no colour.
 */
function bandRuns(points: HistoryPoint[]): { x1: string; x2: string; band: Band }[] {
  const runs: { x1: string; x2: string; band: Band }[] = [];
  let cur: { x1: string; band: Band | null } | null = null;
  for (const p of points) {
    const band = bandFor(p.score);
    if (cur && band === cur.band) continue;
    if (cur?.band) runs.push({ x1: cur.x1, x2: p.date, band: cur.band });
    cur = { x1: p.date, band };
  }
  if (cur?.band && points.length) runs.push({ x1: cur.x1, x2: points[points.length - 1].date, band: cur.band });
  return runs;
}

/** Log-scale S&P domain with headroom (room below for the bear-market low labels), and round ticks spaced so labels don't collide. */
function spxAxis(points: HistoryPoint[]): { domain: [number, number]; ticks: number[] } | null {
  const v = points.map((p) => p.spx).filter((x): x is number => x != null && x > 0);
  if (!v.length) return null;
  const domain: [number, number] = [Math.min(...v) * 0.8, Math.max(...v) * 1.06];
  const span = Math.log(domain[1]) - Math.log(domain[0]);
  const ticks: number[] = [];
  for (const t of SPX_TICKS) {
    if (t < domain[0] || t > domain[1]) continue;
    if (ticks.length && Math.log(t) - Math.log(ticks[ticks.length - 1]) < span / 7) continue;
    ticks.push(t);
  }
  return { domain, ticks };
}

/** Closest plotted point to a date (episode dates may fall between downsampled points). */
function nearest(points: HistoryPoint[], iso: string): HistoryPoint | null {
  const t = Date.parse(iso);
  let best: HistoryPoint | null = null;
  for (const p of points) {
    if (p.spx == null) continue;
    if (!best || Math.abs(Date.parse(p.date) - t) < Math.abs(Date.parse(best.date) - t)) best = p;
  }
  return best;
}

const pctBelowHigh = (p: HistoryPoint): number | null =>
  p.spx != null && p.spx_high ? (p.spx / p.spx_high - 1) * 100 : null;
const spxText = (v: number) => Math.round(v).toLocaleString();

interface TagLine {
  text: string;
  color?: string;
  bold?: boolean;
}

/** A small label with a white background, readable over the band colours. */
function Tag({ x, y, lines, anchor = "start", border = "#adb5bd" }: {
  x: number;
  y: number;
  lines: TagLine[];
  anchor?: "start" | "middle" | "end";
  border?: string;
}) {
  const lineH = 14;
  const w = Math.max(...lines.map((l) => l.text.length)) * 6.6 + 12;
  const h = lines.length * lineH + 6;
  const left = anchor === "start" ? x : anchor === "end" ? x - w : x - w / 2;
  const top = y - lineH + 1;
  return (
    <g pointerEvents="none">
      <rect x={left} y={top} width={w} height={h} rx={4} fill="#fff" fillOpacity={0.94} stroke={border} />
      {lines.map((l, i) => (
        <text
          key={i}
          x={left + 6}
          y={y + 1 + i * lineH}
          fontSize={12}
          fontWeight={l.bold ? 600 : 400}
          fill={l.color ?? INK}
        >
          {l.text}
        </text>
      ))}
    </g>
  );
}

const scoreLine = (score: number | null | undefined, prefix: string): TagLine => {
  const band = bandFor(score);
  return band
    ? { text: `${prefix} ${score!.toFixed(0)} · ${BAND_META[band].label}`, color: BAND_META[band].color }
    : { text: `${prefix} n/a`, color: "#6b7785" };
};

/**
 * Hover cursor: a dotted line with the S&P value tagged where it crosses the line and the
 * day's risk score at the top. Recharts passes the cursor the plot area and active point;
 * the S&P's y is computed from the same log domain the axis uses.
 */
function HoverCursor(props: {
  points?: { x: number; y: number }[];
  top?: number;
  left?: number;
  width?: number;
  height?: number;
  payload?: { payload: HistoryPoint }[];
  domain: [number, number];
}) {
  const { points, top = 0, left = 0, width = 0, height = 0, payload, domain } = props;
  const p = payload?.[0]?.payload;
  if (!points?.length || !p) return null;
  const x = points[0].x;
  const flip = x > left + width - 190; // keep tags inside the plot near the right edge
  const dx = flip ? -10 : 10;
  const anchor = flip ? "end" : "start";
  const band = bandFor(p.score);
  const dd = pctBelowHigh(p);
  let sy: number | null = null;
  if (p.spx != null) {
    const [lo, hi] = domain.map(Math.log);
    sy = top + height * (1 - (Math.log(p.spx) - lo) / (hi - lo));
  }
  return (
    <g pointerEvents="none">
      <line x1={x} x2={x} y1={top} y2={top + height} stroke={INK} strokeDasharray="3 3" />
      <Tag
        x={x + dx}
        y={top + 16}
        anchor={anchor}
        border={band ? BAND_META[band].color : undefined}
        lines={[
          { text: fmtDate(p.date), color: "#495057" },
          band
            ? { text: `Risk score ${p.score!.toFixed(1)} · ${BAND_META[band].label}`, color: BAND_META[band].color, bold: true }
            : { text: "Risk score: n/a", color: "#6b7785", bold: true },
        ]}
      />
      {sy != null && p.spx != null && (
        <>
          <circle cx={x} cy={sy} r={5} fill={INK} stroke="#fff" strokeWidth={2} />
          <Tag
            x={x + dx}
            y={sy + 4}
            anchor={anchor}
            lines={[
              { text: `S&P ${spxText(p.spx)}`, bold: true },
              ...(dd == null
                ? []
                : [{ text: dd > -0.05 ? "at its high" : `${dd.toFixed(1)}% below its high`, color: "#495057" }]),
            ]}
          />
        </>
      )}
    </g>
  );
}

export function HistoryChart({ asOf, episodes }: Props) {
  const [range, setRange] = useState<(typeof RANGES)[number]["label"]>("10Y");
  const years = RANGES.find((r) => r.label === range)?.years ?? null;
  const start = useMemo(() => (years ? yearsAgo(years) : undefined), [years]);
  const { data, error } = useHistory(start, asOf);
  const longRange = years == null || years >= 10;
  const yearTicks = useMemo(
    () => (longRange && data ? firstOfEachYear(data.map((p) => p.date)) : undefined),
    [longRange, data],
  );
  const runs = useMemo(() => bandRuns(data), [data]);
  const [chartWidth, setChartWidth] = useState(900);
  const axis = useMemo(() => spxAxis(data), [data]);

  // Bear markets (20%+ falls) whose high or low is inside the range, snapped to plotted points.
  const marks = useMemo(() => {
    if (!data.length) return [];
    const first = data[0].date;
    const last = data[data.length - 1].date;
    const marks = episodes
      .filter((e) => e.trough_date >= first && e.peak_date <= last)
      .map((e) => ({
        e,
        high: e.peak_date >= first ? nearest(data, e.peak_date) : null,
        low: e.trough_date <= last ? nearest(data, e.trough_date) : null,
        labelHigh: false,
        labelLow: false,
      }));
    // Labels only where they fit: on long ranges nearby bear markets (2020 and 2022) would
    // overlap. Deepest falls get labels first; the rest keep their circles and hover.
    const pxPerMs = (chartWidth - MARGIN.left - MARGIN.right - Y_AXIS_WIDTH) / (Date.parse(last) - Date.parse(first));
    const taken = { high: [] as number[], low: [] as number[] };
    const fits = (kind: "high" | "low", iso: string) => {
      const x = Date.parse(iso) * pxPerMs;
      if (taken[kind].some((t) => Math.abs(t - x) < LABEL_GAP_PX)) return false;
      taken[kind].push(x);
      return true;
    };
    for (const m of [...marks].sort((a, b) => a.e.drawdown_pct - b.e.drawdown_pct)) {
      m.labelHigh = m.high != null && fits("high", m.high.date);
      m.labelLow = m.low != null && fits("low", m.low.date);
    }
    return marks;
  }, [data, episodes, chartWidth]);

  const latest = data.length ? data[data.length - 1] : null;
  const latestScored = useMemo(() => [...data].reverse().find((p) => p.score != null) ?? null, [data]);
  const latestBand = bandFor(latestScored?.score);

  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h3>Risk score vs. S&amp;P 500</h3>
          <span className="muted small">
            S&amp;P 500 (log scale) on the risk band it was in each day, as scored at the time. Circles mark each 20%+
            bear market&apos;s high and low. Hover for the values on any day.
          </span>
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
          <ResponsiveContainer width="100%" height={400} onResize={(w) => setChartWidth(w)}>
            <ComposedChart data={data} margin={MARGIN}>
              {runs.map((r) => (
                <ReferenceArea
                  key={r.x1}
                  x1={r.x1}
                  x2={r.x2}
                 
                  fill={BAND_META[r.band].color}
                  fillOpacity={0.3}
                  stroke="none"
                  ifOverflow="hidden"
                />
              ))}
              <CartesianGrid stroke="#fff" strokeOpacity={0.6} vertical={false} />
              <XAxis
                dataKey="date"
                ticks={yearTicks}
                tickFormatter={(d: string) => (longRange ? d.slice(0, 4) : d.slice(0, 7))}
                minTickGap={40}
                tick={{ fontSize: 12 }}
              />
              <YAxis
               
                scale="log"
                domain={axis?.domain ?? ["auto", "auto"]}
                ticks={axis?.ticks}
                allowDataOverflow
                tickFormatter={(v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                tick={{ fontSize: 12 }}
                width={Y_AXIS_WIDTH}
              />
              {/* A white halo under the line keeps it readable over every band colour. */}
              <Line dataKey="spx" stroke="#fff" strokeOpacity={0.85} strokeWidth={4} dot={false} isAnimationActive={false} activeDot={false} />
              <Line dataKey="spx" name="S&P 500" stroke={INK} strokeWidth={1.8} dot={false} isAnimationActive={false} activeDot={false} />
              {marks.map(({ e, high, low, labelHigh, labelLow }) => [
                high?.spx != null && (
                  <ReferenceDot
                    key={`h${e.peak_date}`}
                   
                    x={high.date}
                    y={high.spx}
                    ifOverflow="visible"
                    shape={({ cx, cy }: { cx: number; cy: number }) => (
                      <g>
                        <circle cx={cx} cy={cy} r={3.5} fill="#fff" stroke={INK} strokeWidth={1.5} />
                        {labelHigh && (
                          <Tag
                            x={cx}
                            y={cy - 26}
                            anchor="middle"
                            lines={[{ text: `High ${spxText(high.spx!)}`, bold: true }, scoreLine(e.score_at_peak, "Score")]}
                          />
                        )}
                      </g>
                    )}
                  />
                ),
                low?.spx != null && (
                  <ReferenceDot
                    key={`l${e.trough_date}`}
                   
                    x={low.date}
                    y={low.spx}
                    ifOverflow="visible"
                    shape={({ cx, cy }: { cx: number; cy: number }) => (
                      <g>
                        <circle cx={cx} cy={cy} r={3.5} fill="#fff" stroke={INK} strokeWidth={1.5} />
                        {labelLow && (
                          <Tag
                          x={cx}
                          y={cy + 22}
                          anchor="middle"
                          lines={[
                            { text: `Low ${spxText(low.spx!)} (${e.drawdown_pct.toFixed(1)}%)`, bold: true },
                            scoreLine(e.max_score_before_trough, "Peak score"),
                          ]}
                        />
                        )}
                      </g>
                    )}
                  />
                ),
              ])}
              {latest?.spx != null && (
                <ReferenceDot
                 
                  x={latest.date}
                  y={latest.spx}
                  ifOverflow="visible"
                  shape={({ cx, cy }: { cx: number; cy: number }) => (
                    <g>
                      <circle cx={cx} cy={cy} r={4} fill={INK} />
                      <Tag
                        x={cx + 10}
                        y={cy + 4}
                        border={latestBand ? BAND_META[latestBand].color : undefined}
                        lines={[
                          { text: spxText(latest.spx!), bold: true },
                          ...(latestBand
                            ? [
                                { text: `Score ${latestScored!.score!.toFixed(1)}`, color: BAND_META[latestBand].color, bold: true },
                                { text: BAND_META[latestBand].label, color: BAND_META[latestBand].color },
                              ]
                            : []),
                        ]}
                      />
                    </g>
                  )}
                />
              )}
              <Tooltip
                content={() => null}
                cursor={axis ? <HoverCursor domain={axis.domain} /> : false}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
          <div className="chart-legend small muted">
            {BAND_RANGES.map((b) => (
              <span key={b.band}>
                <i style={{ background: BAND_META[b.band].color }} />
                {BAND_META[b.band].label} ({b.to >= 100 ? `${b.from}+` : `${b.from}–${b.to}`})
              </span>
            ))}
            <span>Peak score: highest reading from the market high to the low.</span>
          </div>
        </div>
      )}
    </section>
  );
}
