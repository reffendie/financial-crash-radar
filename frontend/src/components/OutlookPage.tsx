import { useMemo, useState } from "react";
import type { OutlookCash, OutlookEvent, OutlookOdds, OutlookRangeBlock, OutlookSector } from "../api/types";
import { useOutlook } from "../hooks/useOutlook";
import { BAND_META, fmt, fmtDate, fmtDateTime } from "../lib/format";

const pct = (p: number | null | undefined, d = 1) => (p == null ? "—" : `${fmt(p * 100, d)}%`);
const signedPct = (p: number | null | undefined, d = 1) =>
  p == null ? "—" : `${p > 0 ? "+" : ""}${fmt(p * 100, d)}%`;
const signClass = (p: number | null | undefined) => (p == null || p === 0 ? undefined : p > 0 ? "pos" : "neg");
const weeks = (days: number) => Math.round(days / 5).toLocaleString();

export function OutlookPage() {
  const { data, error } = useOutlook();

  if (error) return <div className="card error">Could not load the outlook: {error}</div>;
  if (!data) return <div className="card muted">Loading the outlook… (first load downloads 35 years of prices)</div>;
  if (!data.available) return <div className="card empty muted">{data.reason}</div>;

  return (
    <>
      <IntroCard />
      {data.range && <RangeCard r={data.range} />}
      {data.odds && <OddsCard odds={data.odds} />}
      <EventsCard events={data.events} error={data.events_error} />
      {data.sectors.length > 0 && <SectorsCard sectors={data.sectors} />}
      {data.cash && <CashCard cash={data.cash} />}
      <p className="small muted">
        Prices as of the {fmtDate(data.as_of)} close (Yahoo Finance; ETFs include dividends). T-bill rates and release
        dates: FRED. Fed meetings: federalreserve.gov. Every figure is a historical frequency, not a forecast. Updated{" "}
        {fmtDateTime(data.fetched_at)}. Not investment advice.
      </p>
    </>
  );
}

function IntroCard() {
  return (
    <section className="card">
      <h3>What this page can and can't tell you</h3>
      <p className="small">
        No one can reliably call next week's <b>direction</b>: historically the S&amp;P 500 rose in about 57% of
        all weeks, and no public signal has beaten that by enough to matter. What <i>can</i> be estimated is the{" "}
        <b>size</b> of the likely move, the <b>odds of an unusually big week</b>, and <b>what's on the calendar</b>.
        For long-term money, the evidence points the same way the best-known investors do: what you buy and what you
        pay for it matter far more than which week you buy it.
      </p>
    </section>
  );
}

function RangeCard({ r }: { r: OutlookRangeBlock }) {
  const [r68, r90] = r.ranges;
  const gap = r.vol_gap;
  return (
    <section className="card">
      <h3>Next week for the S&amp;P 500: how big a move is normal?</h3>
      <p className="small muted">
        From the {fmtDate(r.as_of)} close of <b>{fmt(r.spx, 0)}</b>. A range, not a direction call.
      </p>
      <div className="fed-tiles">
        {[r68, r90].map((x, i) => (
          <div key={x.label} className={`fed-tile${i === 0 ? " primary-tile" : ""}`}>
            <span className="small muted">{x.label}</span>
            <span className="fed-tile-value">
              {fmt(x.low_pct, 1)}% to +{fmt(x.high_pct, 1)}%
            </span>
            <span className="small">
              {fmt(x.low_level, 0)} – {fmt(x.high_level, 0)}
            </span>
            <span className="small muted">
              {i === 0 ? "Typical week at today's VIX" : `A week outside this happens ~${Math.round((1 - x.coverage) * 52)} times a year`}
            </span>
          </div>
        ))}
        <div className="fed-tile">
          <span className="small muted">VIX (expected volatility)</span>
          <span className="fed-tile-value">{fmt(r.vix, 1)}</span>
          <span className="small">Textbook 1-week move: ±{fmt(r.implied_move_pct, 1)}%</span>
          <span className="small muted">
            {pct(r.textbook_coverage, 0)} of weeks stayed inside it, not 68%: the VIX tends to overstate moves
          </span>
        </div>
        <div className="fed-tile">
          <span className="small muted">Last 20 days, actual volatility</span>
          <span className="fed-tile-value">{fmt(r.realized_vol_20d, 1)}</span>
          <span className="small">annualised, same units as the VIX</span>
        </div>
      </div>
      {gap && (
        <div className="alert-banner">
          Recent daily swings ({fmt(gap.realized, 0)}) have been far bigger than the VIX ({fmt(gap.vix, 0)}) implies.
          In past periods like this ({weeks(gap.n_days)} weeks since 1990), {pct(gap.below_low, 0)} of weeks fell below
          the 9-in-10 range, against the usual {pct(gap.expected_below_low, 0)}. Treat the lower end as optimistic.
        </div>
      )}
      <p className="small muted preview-note">
        How it's calibrated: every week since {new Date(r.since).getFullYear()}, the S&amp;P 500's move was measured in
        units of the move the VIX implied at the time. The ranges are the middle 68% and 90% of those past moves,
        scaled by today's VIX. They lean slightly upward because the market has risen more often than it has fallen.
      </p>
    </section>
  );
}

function skillText(s: number | null) {
  if (s == null) return "—";
  if (s < 0.005) return "no better than the all-weeks average";
  return `${fmt(s * 100, 1)}% better than the all-weeks average`;
}

function OddsCard({ odds }: { odds: OutlookOdds }) {
  const current = odds.rows.find((r) => r.current);
  return (
    <section className="card">
      <h3>Odds of a big week, by how nervous the market is</h3>
      <p className="small muted">
        Share of past weeks (since 1990) that moved this much, grouped by the VIX at the start of the week.
        {current && (
          <>
            {" "}
            Today's VIX puts us in the <b>{current.label}</b> row.
          </>
        )}
      </p>
      <div className="table-wrap">
        <table className="drivers">
          <thead>
            <tr>
              <th>VIX at the start of the week</th>
              <th className="num">Weeks of history</th>
              <th className="num">Fell 3% or more</th>
              <th className="num">Fell 5% or more</th>
              <th className="num">Rose 3% or more</th>
            </tr>
          </thead>
          <tbody>
            {odds.rows.map((r) => (
              <tr key={r.label} className={r.current ? "highlight" : undefined}>
                <td>
                  {r.label} {r.current && <span className="tag">now</span>}
                </td>
                <td className="num">{weeks(r.n_days)}</td>
                <td className="num">{pct(r.p_down3)}</td>
                <td className="num">{pct(r.p_down5)}</td>
                <td className="num">{pct(r.p_up3)}</td>
              </tr>
            ))}
            <tr className="muted">
              <td>{odds.base.label}</td>
              <td className="num">{weeks(odds.base.n_days)}</td>
              <td className="num">{pct(odds.base.p_down3)}</td>
              <td className="num">{pct(odds.base.p_down5)}</td>
              <td className="num">{pct(odds.base.p_up3)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="small">
        A high VIX raises the odds of a big <b>up</b> week as much as a big down week: it measures how big moves are
        likely to be, not which way. For new money that means a bumpier ride, not necessarily a worse result.
      </p>
      <h4>Would these odds have worked in real time?</h4>
      <p className="small muted">
        Replayed week by week since {fmtDate(odds.oos_since)} ({odds.oos_weeks.toLocaleString()} weeks), using only
        outcomes known at the time. Accuracy (Brier skill) for a 3%+ fall: {skillText(odds.skill_down3)}; 5%+ fall:{" "}
        {skillText(odds.skill_down5)}; 3%+ rise: {skillText(odds.skill_up3)}. Modest, but real: the VIX tells you
        something about the size of the coming week and little about its direction.
      </p>
      {odds.calibration.length > 0 && (
        <div className="table-wrap">
          <table className="drivers compact">
            <thead>
              <tr>
                <th>Odds of a 3%+ fall shown at the time</th>
                <th className="num">Weeks</th>
                <th className="num">Average shown</th>
                <th className="num">What happened</th>
              </tr>
            </thead>
            <tbody>
              {odds.calibration.map((c) => (
                <tr key={c.label}>
                  <td>{c.label}</td>
                  <td className="num">{c.n.toLocaleString()}</td>
                  <td className="num">{pct(c.predicted)}</td>
                  <td className="num">{pct(c.actual)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const EVENT_ICON: Record<OutlookEvent["kind"], string> = {
  fomc: "🏛",
  cpi: "📈",
  pce: "📈",
  jobs: "👷",
  gdp: "🏭",
  expiry: "⏱",
};

function EventsCard({ events, error }: { events: OutlookEvent[]; error: string | null }) {
  return (
    <section className="card">
      <h3>Scheduled this week</h3>
      <p className="small muted">
        Big scheduled releases tend to make moves larger around them, in either direction. Times are New York time.
      </p>
      {events.length === 0 ? (
        <p className="small">No major scheduled releases in the next 7 days.</p>
      ) : (
        <ul className="events">
          {events.map((e) => (
            <li key={`${e.date}-${e.kind}`}>
              <span className="event-date">
                {new Date(`${e.date}T00:00:00`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}
                {e.time_et && <span className="muted"> · {e.time_et}</span>}
              </span>
              <span>
                <span aria-hidden>{EVENT_ICON[e.kind]} </span>
                <b>{e.label}</b>
                <span className="small muted"> {e.note}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="small muted">{error}</p>}
      <p className="small muted">Company earnings dates aren't included (no free source).</p>
    </section>
  );
}

type SortKey = keyof Pick<
  OutlookSector,
  "r_1w" | "r_1m" | "r_3m" | "r_12m" | "rel_12m" | "vs_200d" | "drawdown" | "vol_3m" | "beta" | "bad_week_capture"
>;

const SECTOR_COLS: { key: SortKey; label: string; title: string; signed: boolean }[] = [
  { key: "r_1w", label: "1 wk", title: "Return over the last 5 trading days", signed: true },
  { key: "r_1m", label: "1 mo", title: "Return over the last 21 trading days", signed: true },
  { key: "r_3m", label: "3 mo", title: "Return over the last 63 trading days", signed: true },
  { key: "r_12m", label: "12 mo", title: "Return over the last 252 trading days, dividends included", signed: true },
  { key: "rel_12m", label: "vs S&P 12 mo", title: "12-month return minus the S&P 500's (relative strength)", signed: true },
  { key: "vs_200d", label: "vs 200-day", title: "Price vs its 200-day average: above = uptrend", signed: true },
  { key: "drawdown", label: "From 52-wk high", title: "How far below its highest close of the past year", signed: true },
  { key: "vol_3m", label: "Volatility", title: "Annualised volatility over the last 3 months", signed: false },
  { key: "beta", label: "Beta", title: "Sensitivity to the S&P 500 over 2 years of weekly returns (1 = moves with it)", signed: false },
  {
    key: "bad_week_capture",
    label: "In bad weeks",
    title: "Average move in weeks the S&P 500 fell 3%+, as a share of the S&P's move (lower = held up better)",
    signed: false,
  },
];

const GROUP_LABEL: Record<OutlookSector["group"], string> = {
  benchmark: "",
  cyclical: "Cyclical",
  sensitive: "Sensitive",
  defensive: "Defensive",
};

function SectorsCard({ sectors }: { sectors: OutlookSector[] }) {
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "rel_12m", desc: true });
  const [bench, rest] = [sectors.filter((s) => s.group === "benchmark"), sectors.filter((s) => s.group !== "benchmark")];
  const sorted = useMemo(() => {
    const val = (s: OutlookSector) => s[sort.key] ?? (sort.desc ? -Infinity : Infinity);
    return [...rest].sort((a, b) => (sort.desc ? val(b) - val(a) : val(a) - val(b)));
  }, [rest, sort]);
  const onSort = (key: SortKey) => setSort((s) => ({ key, desc: s.key === key ? !s.desc : true }));

  const cell = (s: OutlookSector, c: (typeof SECTOR_COLS)[number]) => {
    const v = s[c.key];
    if (c.key === "beta" || c.key === "bad_week_capture") return fmt(v, 2);
    if (c.key === "vol_3m") return pct(v, 0);
    return <span className={signClass(v)}>{signedPct(v)}</span>;
  };

  return (
    <section className="card">
      <h3>Sectors: trend, momentum and how they hold up</h3>
      <p className="small muted">
        The 11 S&amp;P 500 sector funds (SPDR ETFs). Click a column to sort. Hover a heading for its definition.
      </p>
      <div className="table-wrap">
        <table className="drivers sectors">
          <thead>
            <tr>
              <th>Sector</th>
              {SECTOR_COLS.map((c) => (
                <th key={c.key} className="num" title={c.title}>
                  <button className="th-sort" onClick={() => onSort(c.key)} aria-sort={sort.key === c.key ? (sort.desc ? "descending" : "ascending") : undefined}>
                    {c.label}
                    {sort.key === c.key ? (sort.desc ? " ▾" : " ▴") : ""}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {[...bench, ...sorted].map((s) => (
              <tr key={s.ticker} className={s.group === "benchmark" ? "highlight" : undefined}>
                <td>
                  {s.name} <span className="small muted">{s.ticker}</span>
                  {GROUP_LABEL[s.group] && <span className={`tag group-${s.group}`}>{GROUP_LABEL[s.group]}</span>}
                </td>
                {SECTOR_COLS.map((c) => (
                  <td key={c.key} className="num">
                    {cell(s, c)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="two-col small">
        <div>
          <h4>How to read it</h4>
          <p>
            <b>Trend and momentum</b> (12-month return vs the S&amp;P, price vs 200-day average): sectors that led over
            the past 6–12 months have tended to keep leading for a few more months. That effect is well documented, but
            it reverses sharply at market turning points, so it's context, not a signal.
          </p>
          <p>
            <b>Defensive</b> sectors (staples, health care, utilities) have usually fallen less in bad weeks ("In bad
            weeks" below 1) and lagged in strong markets. Measured since each fund started (1998 for most; 2015 Real
            Estate, 2018 Communication Services).
          </p>
        </div>
        <div>
          <h4>What's missing</h4>
          <p>
            <b>Valuation.</b> Long-term investors like Buffett care most about the price paid relative to what a
            business earns, and over 10 years valuation has mattered far more than momentum. Free data sources don't
            provide reliable sector P/E history, so it isn't shown here. Check a fund provider's fact sheet for current
            P/E before tilting new money toward a sector.
          </p>
        </div>
      </div>
    </section>
  );
}

function CashCard({ cash }: { cash: OutlookCash }) {
  const all = cash.rows.find((r) => r.band == null);
  const now = cash.rows.find((r) => r.band != null && r.band === cash.current_band);
  const bandLabel = (b: OutlookCash["current_band"]) => (b ? BAND_META[b].label : "");
  return (
    <section className="card">
      <h3>Putting new cash in: all at once, or spread over 12 months?</h3>
      <p className="small muted">
        Every month from {fmtDate(cash.since)} to {fmtDate(cash.until)}: put a lump sum into the S&amp;P 500 (SPY,
        dividends reinvested) on the first trading day, or invest 1/12 of it at the start of each of the next 12 months
        while the rest earns the 3-month T-bill rate. Both compared 12 months after the start, grouped by the crash
        radar's reading on the start date.
      </p>
      {all && (
        <p>
          Overall, investing <b>all at once won {pct(all.lump_win_rate, 0)}</b> of the time, by a typical{" "}
          {signedPct(all.median_edge)} after a year. Markets rise more often than not, so money waiting on the sidelines
          usually misses out.
          {now && cash.current_band && (
            <>
              {" "}
              The radar is <b>{bandLabel(cash.current_band)}</b> now. Starting in that band, all at once won{" "}
              <b>{pct(now.lump_win_rate, 0)}</b> of {now.n} start months.
            </>
          )}
        </p>
      )}
      <div className="table-wrap">
        <table className="drivers">
          <thead>
            <tr>
              <th>Radar at the start</th>
              <th className="num">Start months</th>
              <th className="num">All at once won</th>
              <th className="num" title="Median of (all at once − spread in), 12 months after the start">
                Typical edge
              </th>
              <th className="num">Typical 12 mo: all at once / spread</th>
              <th className="num">Worst 12 mo: all at once / spread</th>
            </tr>
          </thead>
          <tbody>
            {cash.rows.map((r) => (
              <tr
                key={r.band ?? "all"}
                className={r.band == null ? "muted" : r.band === cash.current_band ? "highlight" : undefined}
              >
                <td>
                  {r.band ? (
                    <>
                      <span className="band-dot" style={{ background: BAND_META[r.band].color }} /> {BAND_META[r.band].label}
                      {r.band === cash.current_band && <span className="tag">now</span>}
                    </>
                  ) : (
                    "All start months"
                  )}
                </td>
                <td className="num">{r.n}</td>
                <td className="num">{pct(r.lump_win_rate, 0)}</td>
                <td className="num">
                  <span className={signClass(r.median_edge)}>{signedPct(r.median_edge)}</span>
                </td>
                <td className="num">
                  {signedPct(r.lump_median)} / {signedPct(r.spread_median)}
                </td>
                <td className="num">
                  {signedPct(r.lump_worst)} / {signedPct(r.spread_worst)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">
        Read with care: neighbouring start months share 11 of their 12 months, so the High and Crisis rows rest on only
        a few episodes, mostly 2001–02 and 2008–09 (plus 1998, 2011, 2020 and 2025). Spreading in mainly buys a smaller worst case and less regret, usually
        at the cost of some return. Taxes and fees are ignored. Past results, not a recommendation.
      </p>
    </section>
  );
}
