import { useEffect, useRef } from "react";
import type { Backtest, Group, IndicatorReading, RiskLatest } from "../api/types";
import { closeHelp, helpHref } from "../hooks/useHashRoute";
import { BAND_META, BAND_RANGES, colorFor, fmt } from "../lib/format";
import { INDICATOR_HELP, clip, rampRaw } from "../lib/indicatorHelp";

// Order and names match the dashboard; used when the backend isn't reachable.
const FALLBACK: Pick<IndicatorReading, "key" | "name" | "group" | "weight" | "unit" | "description">[] = [
  { key: "vix", name: "Volatility (VIX)", group: "trigger", weight: 0.15, unit: "index pts", description: "" },
  { key: "vix_term", name: "Volatility term structure", group: "trigger", weight: 0.1, unit: "VIX / VIX3M", description: "" },
  { key: "credit", name: "Credit spreads", group: "trigger", weight: 0.15, unit: "% (Baa - 10y)", description: "" },
  { key: "fin_conditions", name: "Financial conditions (NFCI)", group: "trigger", weight: 0.1, unit: "index", description: "" },
  { key: "trend", name: "Market trend", group: "trigger", weight: 0.15, unit: "% from 1y high", description: "" },
  { key: "yield_curve", name: "Yield curve", group: "fragility", weight: 0.12, unit: "% (10y - 3m)", description: "" },
  { key: "sahm", name: "Labor market (Sahm rule)", group: "fragility", weight: 0.08, unit: "pp", description: "" },
  { key: "valuation", name: "Valuation (market cap / GDP)", group: "fragility", weight: 0.1, unit: "% of GDP", description: "" },
  { key: "breadth", name: "Market breadth", group: "fragility", weight: 0.05, unit: "% (6m, EW vs CW)", description: "" },
];

const GROUP_TITLE: Record<Group, string> = { trigger: "Stress triggers", fragility: "Fragility" };
const GROUP_INTRO: Record<Group, string> = {
  trigger:
    "Fast signals that react within days as stress hits markets. They confirm a sell-off is under way more than they predict one. Together they make up 65% of the overall score.",
  fragility:
    "Slow signals, updated weekly to quarterly, describing how vulnerable the economy and market are. They give earlier but less precise warning. Together they make up 35% of the overall score.",
};

const TOPICS = [
  { key: "composite", label: "Overall score" },
  { key: "trigger", label: "Stress triggers" },
  { key: "fragility", label: "Fragility" },
  { key: "data", label: "About the data" },
] as const;

function digits(unit: string) {
  return unit.includes("/") ? 3 : 2;
}

function Formula({ lines }: { lines: string[] }) {
  return (
    <div className="formula">
      {lines.map((l) => (
        <code key={l}>{l}</code>
      ))}
    </div>
  );
}

function WorkedExample({ ind }: { ind: IndicatorReading }) {
  const help = INDICATOR_HELP[ind.key];
  if (!help || ind.value == null || ind.score == null) return null;
  const d = digits(ind.unit);
  if (!help.ramp) {
    return (
      <div className="worked">
        <div className="worked-title">Today</div>
        <p>
          Reading <strong>{fmt(ind.value, d)}</strong> {ind.unit} → stress score{" "}
          <strong style={{ color: colorFor(ind.score) }}>{fmt(ind.score, 1)}</strong>
        </p>
        <p className="muted small">{help.noExampleReason}</p>
      </div>
    );
  }
  const { calm, stress } = help.ramp;
  const raw = rampRaw(ind.value, help.ramp);
  const clipped = clip(raw);
  const note = raw > 100 ? " → capped at 100" : raw < 0 ? " → floored at 0" : "";
  return (
    <div className="worked">
      <div className="worked-title">Worked example with today's reading</div>
      <code>
        ({fmt(ind.value, d)} − {fmt(calm, d)}) ÷ ({fmt(stress, d)} − {fmt(calm, d)}) × 100 = {fmt(raw, 1)}
        {note}
      </code>
      <p>
        Stress score <strong style={{ color: colorFor(clipped) }}>{fmt(clipped, 1)}</strong>
        {Math.abs(clipped - ind.score) >= 0.5 && (
          <span className="muted small"> (dashboard shows {fmt(ind.score, 1)}; the difference is rounding)</span>
        )}
      </p>
    </div>
  );
}

function IndicatorTopic({
  ind,
  live,
  prev,
  next,
}: {
  ind: IndicatorReading;
  live: boolean;
  prev?: IndicatorReading;
  next?: IndicatorReading;
}) {
  const help = INDICATOR_HELP[ind.key];
  return (
    <>
      <a className="crumb small" href={helpHref(ind.group)}>
        {GROUP_TITLE[ind.group]}
      </a>
      <div className="drawer-title-row">
        <h3>{ind.name}</h3>
        <span className="weight" title="Weight in the overall score">
          {Math.round(ind.weight * 100)}% of score
        </span>
      </div>
      {!help ? (
        <p>{ind.description}</p>
      ) : (
        <>
          <p>{help.what}</p>
          <p>
            <strong>Why it matters: </strong>
            {help.why}
          </p>
          <h4>Reading ({ind.unit})</h4>
          <Formula lines={help.value} />
          <h4>Stress score (0–100)</h4>
          <Formula lines={help.score} />
          <p>
            <strong>How to read it: </strong>
            {help.reading}
          </p>
          {live && <WorkedExample ind={ind} />}
          <p className="muted small">Data: {help.source}</p>
        </>
      )}
      <nav className="drawer-pager">
        {prev ? <a href={helpHref(prev.key)}>‹ {prev.name}</a> : <span />}
        {next ? <a href={helpHref(next.key)}>{next.name} ›</a> : <span />}
      </nav>
    </>
  );
}

function GroupTopic({ group, indicators }: { group: Group; indicators: IndicatorReading[] }) {
  return (
    <>
      <h3>{GROUP_TITLE[group]}</h3>
      <p>{GROUP_INTRO[group]}</p>
      <ul className="topic-list">
        {indicators
          .filter((i) => i.group === group)
          .map((i) => (
            <li key={i.key}>
              <a href={helpHref(i.key)}>
                <span>{i.name}</span>
                <span className="muted small">
                  {Math.round(i.weight * 100)}%
                  {i.score != null && (
                    <>
                      {" · "}
                      <span style={{ color: colorFor(i.score) }}>{fmt(i.score, 0)}/100</span>
                    </>
                  )}{" "}
                  ›
                </span>
              </a>
            </li>
          ))}
      </ul>
    </>
  );
}

function BandOutcomes({ bt }: { bt: Backtest }) {
  const bands = bt.bands;
  if (!bands?.length) return null;
  const pct = (n: number | null) => (n == null ? "—" : `${n > 0 ? "+" : ""}${fmt(n, 1)}%`);
  const top = bands[bands.length - 1];
  return (
    <div className="worked">
      <div className="worked-title">What the S&amp;P 500 did next, by score</div>
      <table>
        <thead>
          <tr>
            <th>Score</th>
            <th>Days</th>
            <th title={`Share of days followed by a ${Math.abs(bt.event_drawdown_pct)}%+ fall within 6 months`}>
              {Math.abs(bt.event_drawdown_pct)}%+ fall
            </th>
            <th>Median 6m</th>
            <th>Median 12m</th>
          </tr>
        </thead>
        <tbody>
          {bands.map((b) => (
            <tr key={b.lower}>
              <td>
                <span className="band-dot" style={{ background: colorFor(b.lower) }} />{" "}
                {b.upper > 100 ? `${b.lower}+` : `${b.lower}–${b.upper}`}
              </td>
              <td>{b.days.toLocaleString()}</td>
              <td>{b.hit_rate == null ? "—" : `${fmt(b.hit_rate, 0)}%`}</td>
              <td>{pct(b.median_return_6m)}</td>
              <td>{pct(b.median_return_12m)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">
        From the backtest, {bt.period_start?.slice(0, 4)}–{bt.period_end?.slice(0, 4)}. The highest scores came during
        crashes that were already under way, often near the bottom, which is why returns after {top.lower}+ were
        mostly positive. The {top.lower}+ row comes from only {top.periods} separate period
        {top.periods === 1 ? "" : "s"}, so treat it as a rough guide.
      </p>
    </div>
  );
}

function CompositeTopic({ latest, bt }: { latest: RiskLatest | null; bt: Backtest | null }) {
  const withData = latest?.indicators.filter((i) => i.score != null) ?? [];
  const weightSum = withData.reduce((s, i) => s + i.weight, 0);
  const total = withData.reduce((s, i) => s + i.weight * (i.score ?? 0), 0);
  return (
    <>
      <h3>How the overall score is built</h3>
      <p>
        Every indicator is turned into a stress score from 0 (calm) to 100 (historically extreme stress) using the same
        straight-line <strong>ramp</strong>:
      </p>
      <Formula lines={["ramp(x, calm, stress) = (x − calm) ÷ (stress − calm) × 100, then limited to 0–100"]} />
      <p>
        At the <em>calm</em> level the score is 0; at the <em>stress</em> level it's 100; in between it rises in a
        straight line. Beyond either end it stays at 0 or 100. The same formula works when lower readings are worse (for
        example the trend, breadth and yield curve), because <em>stress</em> is then smaller than <em>calm</em>.
      </p>
      <p>The overall crash-risk score is the weighted average of the indicator scores:</p>
      <Formula
        lines={[
          "Score = Σ (weight × indicator score) ÷ Σ weight   (over indicators that have data)",
          "Coverage = Σ weight of indicators with data   (no score is shown below 50%)",
        ]}
      />
      <p>
        If an indicator has no data on a date (for example VIX3M before 2006), its weight is shared out among the
        others. The <a href={helpHref("trigger")}>Stress triggers</a> score (65% of total weight) and{" "}
        <a href={helpHref("fragility")}>Fragility</a> score (35%) are the same weighted average, taken within each
        group.
      </p>
      {latest && latest.score != null && (
        <div className="worked">
          <div className="worked-title">Worked example with today's readings</div>
          <table>
            <thead>
              <tr>
                <th>Indicator</th>
                <th>Weight</th>
                <th>Score</th>
                <th>W × S</th>
              </tr>
            </thead>
            <tbody>
              {latest.indicators.map((i) => (
                <tr key={i.key}>
                  <td>
                    <a href={helpHref(i.key)}>{i.name}</a>
                  </td>
                  <td>{Math.round(i.weight * 100)}%</td>
                  <td>{fmt(i.score, 1)}</td>
                  <td>{i.score == null ? "—" : fmt(i.weight * i.score, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <code>
            {fmt(total, 2)} ÷ {fmt(weightSum, 2)} = {fmt(total / weightSum, 2)}
          </code>
          <p>
            Overall score <strong style={{ color: colorFor(latest.score) }}>{fmt(latest.score, 1)}</strong>
          </p>
        </div>
      )}
      <h4>Risk bands</h4>
      <div className="bands">
        {BAND_RANGES.map((r) => (
          <div key={r.band} className="band-row">
            <span className="band-dot" style={{ background: BAND_META[r.band].color }} />
            <strong>{BAND_META[r.band].label}</strong>
            <span className="muted">{r.to === 100 ? `${r.from} and above` : `${r.from} to under ${r.to}`}</span>
            <span className="muted small">{BAND_META[r.band].summary}</span>
          </div>
        ))}
      </div>
      {bt && <BandOutcomes bt={bt} />}
    </>
  );
}

function DataTopic() {
  return (
    <>
      <h3>About the data</h3>
      <p>
        The backtest only uses data that was public on each date. Each series is delayed by its usual publication lag
        (for example, quarterly GDP isn't used until about 120 days after the quarter starts).
      </p>
      <p>
        GDP, stock market value and NFCI are revised after they're published, so they come from ALFRED (FRED's archive
        of past versions) as first published. ALFRED's archive starts in Dec 1991 for GDP, May 2011 for NFCI and Jun
        2013 for stock market value; earlier dates use the oldest archived version.
      </p>
      <p>
        Market prices come from Yahoo Finance and economic data from FRED, updated every weekday at 6:30 pm New York
        time.
      </p>
    </>
  );
}

export function HelpDrawer({
  latest,
  backtest,
  section,
}: {
  latest: RiskLatest | null;
  backtest: Backtest | null;
  section: string | null;
}) {
  const indicators: IndicatorReading[] =
    latest?.indicators ?? FALLBACK.map((f) => ({ ...f, score: null, value: null }));
  const topic = section ?? "composite";
  const idx = indicators.findIndex((i) => i.key === topic);
  const ind = idx >= 0 ? indicators[idx] : null;
  const activeTab = ind ? ind.group : topic;

  const bodyRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  // Esc closes; lock page scroll while open; focus the close button for keyboard users.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeHelp();
    window.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
    };
  }, []);

  useEffect(() => {
    bodyRef.current?.scrollTo({ top: 0 });
  }, [topic]);

  let content;
  if (ind) {
    content = (
      <IndicatorTopic ind={ind} live={latest != null} prev={indicators[idx - 1]} next={indicators[idx + 1]} />
    );
  } else if (topic === "trigger" || topic === "fragility") {
    content = <GroupTopic group={topic} indicators={indicators} />;
  } else if (topic === "data") {
    content = <DataTopic />;
  } else {
    content = <CompositeTopic latest={latest} bt={backtest} />;
  }

  return (
    <div className="drawer-root">
      <div className="drawer-backdrop" onClick={closeHelp} aria-hidden />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-heading">
        <header className="drawer-head">
          <h2 id="drawer-heading">How it works</h2>
          <button ref={closeRef} className="drawer-close" onClick={closeHelp} aria-label="Close help">
            ✕
          </button>
        </header>
        <nav className="drawer-tabs" aria-label="Help topics">
          {TOPICS.map((t) => (
            <a key={t.key} href={helpHref(t.key)} aria-current={activeTab === t.key ? "page" : undefined}>
              {t.label}
            </a>
          ))}
        </nav>
        <div className="drawer-body" ref={bodyRef}>
          {content}
        </div>
      </aside>
    </div>
  );
}
