import type { Backtest } from "../api/types";
import { colorFor, fmt, fmtDate } from "../lib/format";

function leadText(lead: number | null) {
  if (lead == null) return "No alert";
  if (lead === 0) return "At the peak";
  const months = Math.abs(lead) / 21;
  const span = months >= 1 ? `${fmt(months, 1)} mo` : `${Math.abs(lead)} days`;
  return lead > 0 ? `${span} before peak` : `${span} after peak`;
}

export function BacktestPanel({ bt }: { bt: Backtest }) {
  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h3>Backtest: how the score has performed</h3>
          <span className="muted small">
            {fmtDate(bt.period_start)} – {fmtDate(bt.period_end)}. An "event" is a fall of{" "}
            {Math.abs(bt.event_drawdown_pct)}%+ within the next {Math.round(bt.horizon_days / 21)} months
            (happens {fmt(bt.base_rate_pct)}% of the time).
          </span>
        </div>
      </div>

      <div className="two-col">
        <div>
          <h4>When the score was at or above…</h4>
          <table>
            <thead>
              <tr>
                <th>Threshold</th>
                <th title="Share of all days the score was at/above the threshold">% of days</th>
                <th title="When signalling, how often an event followed">Hit rate</th>
                <th title="Share of all event days that were signalled in advance">Events caught</th>
                <th title="Hit rate divided by the base rate">Lift</th>
              </tr>
            </thead>
            <tbody>
              {bt.thresholds.map((t) => (
                <tr key={t.threshold} className={t.threshold === bt.alert_threshold ? "highlight" : ""}>
                  <td>{t.threshold}</td>
                  <td>{fmt(t.pct_time_signaled)}%</td>
                  <td>{t.precision == null ? "—" : `${fmt(t.precision)}%`}</td>
                  <td>{t.recall == null ? "—" : `${fmt(t.recall)}%`}</td>
                  <td>{t.lift == null ? "—" : `${fmt(t.lift, 1)}×`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div>
          <h4>Every 20%+ bear market in the data</h4>
          <table>
            <thead>
              <tr>
                <th>Peak</th>
                <th>Fall</th>
                <th>Score at peak</th>
                <th>Max score</th>
                <th>First alert (≥{bt.alert_threshold})</th>
              </tr>
            </thead>
            <tbody>
              {bt.episodes.length === 0 && (
                <tr>
                  <td colSpan={5} className="muted">No 20%+ declines in this period.</td>
                </tr>
              )}
              {bt.episodes.map((e) => (
                <tr key={e.peak_date}>
                  <td>{fmtDate(e.peak_date)}</td>
                  <td className="down">{fmt(e.drawdown_pct)}%</td>
                  <td style={{ color: colorFor(e.score_at_peak) }}>{fmt(e.score_at_peak, 0)}</td>
                  <td style={{ color: colorFor(e.max_score_before_trough) }}>{fmt(e.max_score_before_trough, 0)}</td>
                  <td>{leadText(e.lead_days)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <p className="muted small">
        Read this honestly: a usable warning shows up before the peak. Alerts that only fire after the peak mean the
        score confirms a decline instead of predicting it, which is still useful for managing risk.
      </p>
    </section>
  );
}
