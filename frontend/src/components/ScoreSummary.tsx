import type { RiskLatest, RiskPreview } from "../api/types";
import { BAND_META, colorFor, fmt, fmtDate } from "../lib/format";
import { FuturesPreview } from "./FuturesPreview";
import { RiskGauge } from "./RiskGauge";

export function ScoreSummary({ latest, preview }: { latest: RiskLatest; preview: RiskPreview | null }) {
  const band = latest.band ? BAND_META[latest.band] : null;
  const delta = latest.change_1m;
  const alert = latest.score != null && latest.score >= latest.alert_threshold;

  return (
    <section className="card summary">
      <div className="summary-gauge">
        <RiskGauge score={latest.score} />
        <div className="summary-score" style={{ color: colorFor(latest.score) }}>
          {fmt(latest.score, 0)}
          <span className="summary-of">/100</span>
        </div>
      </div>

      <div className="summary-text">
        <div className="eyebrow">Crash risk as of {fmtDate(latest.date)}</div>
        <h2 style={{ color: band?.color }}>{band ? band.heading : "Insufficient data"}</h2>
        <p className="muted">{band?.summary}</p>
        {alert && (
          <div className="alert-banner" role="alert">
            Score is at or above your alert threshold ({latest.alert_threshold}).
          </div>
        )}

        <dl className="stats">
          <div>
            <dt>1-month change</dt>
            <dd className={delta == null ? "" : delta > 0 ? "up" : "down"}>
              {delta == null ? "—" : `${delta > 0 ? "+" : ""}${fmt(delta)}`}
            </dd>
          </div>
          <div>
            <dt title="Fast signals: volatility, credit, financial conditions, trend">Stress triggers</dt>
            <dd style={{ color: colorFor(latest.trigger_score) }}>{fmt(latest.trigger_score, 0)}</dd>
          </div>
          <div>
            <dt title="Slow signals: yield curve, labor market, valuation, breadth">Fragility</dt>
            <dd style={{ color: colorFor(latest.fragility_score) }}>{fmt(latest.fragility_score, 0)}</dd>
          </div>
          <div>
            <dt>S&amp;P 500</dt>
            <dd>{fmt(latest.spx, 0)}</dd>
          </div>
          <div>
            <dt title="Share of indicator weight with data available">Data coverage</dt>
            <dd>{fmt(latest.coverage * 100, 0)}%</dd>
          </div>
        </dl>
        <FuturesPreview preview={preview} indicators={latest.indicators} />
      </div>
    </section>
  );
}
