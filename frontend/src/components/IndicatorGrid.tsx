import type { Group, IndicatorReading } from "../api/types";
import { helpHref } from "../hooks/useHashRoute";
import { colorFor, fmt } from "../lib/format";

const GROUP_LABEL: Record<Group, { title: string; subtitle: string }> = {
  trigger: { title: "Stress triggers", subtitle: "Fast signals that react as stress hits markets" },
  fragility: { title: "Fragility", subtitle: "Slow signals describing how vulnerable the system is" },
};

function valueDigits(unit: string) {
  return unit.includes("/") ? 2 : unit.startsWith("index") ? 2 : 1;
}

function IndicatorCard({ ind }: { ind: IndicatorReading }) {
  const color = colorFor(ind.score);
  return (
    <article className="indicator">
      <header>
        <h4>
          {ind.name}
          <a className="info-btn" href={helpHref(ind.key)} aria-label={`How ${ind.name} is calculated`} title="How it's calculated">
            ⓘ
          </a>
        </h4>
        <span className="weight" title="Weight in the composite score">
          {Math.round(ind.weight * 100)}%
        </span>
      </header>
      <div className="indicator-reading">
        <span className="indicator-value">{fmt(ind.value, valueDigits(ind.unit))}</span>
        <span className="muted small">{ind.unit}</span>
      </div>
      <div className="bar" aria-label={`Stress sub-score ${fmt(ind.score, 0)} of 100`}>
        <div className="bar-fill" style={{ width: `${ind.score ?? 0}%`, background: color }} />
      </div>
      <div className="indicator-score small" style={{ color }}>
        {ind.score == null ? "No data" : `Stress ${fmt(ind.score, 0)} / 100`}
      </div>
      <p className="muted small">{ind.description}</p>
    </article>
  );
}

export function IndicatorGrid({ indicators }: { indicators: IndicatorReading[] }) {
  return (
    <>
      {(["trigger", "fragility"] as const).map((group) => (
        <section key={group} className="card">
          <div className="section-head">
            <div>
              <h3>{GROUP_LABEL[group].title}</h3>
              <span className="muted small">{GROUP_LABEL[group].subtitle}</span>
            </div>
            <a className="help-link small" href={helpHref(group)}>
              How these are calculated →
            </a>
          </div>
          <div className="indicator-grid">
            {indicators
              .filter((i) => i.group === group)
              .map((i) => (
                <IndicatorCard key={i.key} ind={i} />
              ))}
          </div>
        </section>
      ))}
    </>
  );
}
