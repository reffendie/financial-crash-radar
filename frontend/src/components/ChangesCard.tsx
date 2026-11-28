import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { IndicatorChange, RiskChanges } from "../api/types";
import { colorFor, fmt, fmtDate } from "../lib/format";

const PERIODS = [
  { label: "1 day", days: 1 },
  { label: "1 week", days: 5 },
  { label: "1 month", days: 21 }, // same as MONTH_TRADING_DAYS in backend routes.py
] as const;

const RISK_UP = "#c92a2a";
const RISK_DOWN = "#2f9e6b";

function signed(n: number | null | undefined, digits = 1): string {
  if (n == null) return "—";
  const r = Number(n.toFixed(digits));
  return `${r > 0 ? "+" : ""}${fmt(r, digits)}`;
}

/** How much each indicator moved the score since an earlier trading day. */
export function ChangesCard({ asOf }: { asOf: string }) {
  const [days, setDays] = useState<number>(1);
  const [data, setData] = useState<RiskChanges | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .changes(days)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        setError(null);
      })
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      cancelled = true;
    };
  }, [days, asOf]);

  const max = data ? Math.max(0.5, ...data.indicators.map((i) => Math.abs(i.contribution))) : 1;
  const moved = data?.indicators.filter((i) => Math.abs(i.contribution) >= 0.05) ?? [];
  const unchanged = data ? data.indicators.length - moved.length : 0;

  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h3>What changed</h3>
          <span className="muted small">
            Points each indicator added to or took off the score. They add up to the total change.
          </span>
        </div>
        <div className="segmented" role="tablist">
          {PERIODS.map((p) => (
            <button key={p.days} role="tab" aria-selected={days === p.days} onClick={() => setDays(p.days)}>
              {p.label}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="muted small">Could not load changes: {error}</p>}
      {data && (
        <>
          <div className="changes-head">
            <span className="small muted">
              {fmtDate(data.date_then)} → {fmtDate(data.date_now)}
            </span>
            <span className="changes-total">
              <span style={{ color: colorFor(data.score_then) }}>{fmt(data.score_then)}</span>
              {" → "}
              <span style={{ color: colorFor(data.score_now) }}>{fmt(data.score_now)}</span>
              <span
                className="changes-delta"
                style={{ color: (data.change ?? 0) > 0 ? RISK_UP : (data.change ?? 0) < 0 ? RISK_DOWN : undefined }}
              >
                {signed(data.change)}
              </span>
            </span>
            <span className="small muted">
              Triggers {fmt(data.trigger_then, 0)} → {fmt(data.trigger_now, 0)} · Fragility {fmt(data.fragility_then, 0)} →{" "}
              {fmt(data.fragility_now, 0)} · S&amp;P 500 {fmt(data.spx_then, 0)} → {fmt(data.spx_now, 0)}
            </span>
          </div>

          {moved.length === 0 ? (
            <p className="muted small">No indicator moved the score by more than 0.05 points.</p>
          ) : (
            <ul className="changes-list">
              {moved.map((i) => (
                <ChangeRow key={i.key} item={i} max={max} />
              ))}
            </ul>
          )}
          {unchanged > 0 && moved.length > 0 && (
            <p className="small muted">
              {unchanged} other indicator{unchanged > 1 ? "s" : ""} didn't move the score.
            </p>
          )}
        </>
      )}
    </section>
  );
}

function ChangeRow({ item, max }: { item: IndicatorChange; max: number }) {
  const width = `${(Math.abs(item.contribution) / max) * 50}%`;
  const up = item.contribution > 0;
  const digits = Math.abs(item.value_now ?? 0) < 10 ? 2 : 1;
  return (
    <li className="change-row">
      <div className="change-name">
        <a href={`#/help/${item.key}`}>{item.name}</a>
        <span className="small muted">
          {fmt(item.value_then, digits)} → {fmt(item.value_now, digits)} {item.unit} · score {fmt(item.score_then, 0)} →{" "}
          {fmt(item.score_now, 0)}
        </span>
      </div>
      <div className="change-bar" aria-hidden>
        <div
          className="change-fill"
          style={{
            width,
            background: up ? RISK_UP : RISK_DOWN,
            [up ? "left" : "right"]: "50%",
          }}
        />
      </div>
      <div className="change-value" style={{ color: up ? RISK_UP : RISK_DOWN }}>
        {signed(item.contribution)}
      </div>
    </li>
  );
}
