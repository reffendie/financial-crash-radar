import type { IndicatorReading, RiskPreview } from "../api/types";
import { BAND_META, colorFor, fmt, fmtDate } from "../lib/format";

const VOL_LABEL: Record<string, string> = { vix: "VIX", vix3m: "VIX3M" };

function fmtET(iso: string | null): string {
  if (!iso) return "—";
  return (
    new Date(iso).toLocaleString(undefined, {
      timeZone: "America/New_York",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }) + " ET"
  );
}

function signed(n: number | null, digits = 1, suffix = ""): string {
  if (n == null) return "—";
  return `${n > 0 ? "+" : ""}${fmt(n, digits)}${suffix}`;
}

/** "What if it closed now" score from E-mini futures and the latest VIX. Not a forecast. */
export function FuturesPreview({ preview, indicators }: { preview: RiskPreview | null; indicators: IndicatorReading[] }) {
  if (!preview) return null;
  if (!preview.available) {
    // Demo mode or no cache yet: nothing useful to show.
    if (!preview.reason || /live data|refresh first|cache/i.test(preview.reason)) return null;
    return <p className="preview-note small muted">Futures preview unavailable: {preview.reason}</p>;
  }

  const delta = preview.score != null && preview.base_score != null ? preview.score - preview.base_score : null;
  const band = preview.band ? BAND_META[preview.band] : null;
  const baseLabel = preview.base_is_close
    ? `${fmtDate(preview.base_date)} close`
    : `last refresh (${fmtET(preview.base_as_of)})`;
  const names = Object.fromEntries(indicators.map((i) => [i.key, i.name]));
  const movers = preview.indicators
    .filter((i) => i.score != null && i.base_score != null && Math.abs(i.score - i.base_score) >= 0.5)
    .sort((a, b) => Math.abs(b.score! - b.base_score!) - Math.abs(a.score! - a.base_score!))
    .slice(0, 3);

  return (
    <div className="preview" aria-label="Futures preview">
      <div className="preview-head">
        <div>
          <div className="eyebrow">Futures preview · if the market closed now</div>
          <div className="preview-score">
            <span style={{ color: colorFor(preview.score) }}>{fmt(preview.score, 0)}</span>
            <span className={`preview-delta ${delta == null ? "" : delta > 0 ? "up" : "down"}`}>
              {signed(delta)} vs {baseLabel}
            </span>
            {band && <span className="preview-band" style={{ color: band.color }}>{band.label}</span>}
          </div>
        </div>
        <dl className="preview-parts">
          <div>
            <dt>Triggers</dt>
            <dd style={{ color: colorFor(preview.trigger_score) }}>{fmt(preview.trigger_score, 0)}</dd>
          </div>
          <div>
            <dt>Fragility</dt>
            <dd style={{ color: colorFor(preview.fragility_score) }}>{fmt(preview.fragility_score, 0)}</dd>
          </div>
          <div>
            <dt>S&amp;P implied</dt>
            <dd>{fmt(preview.spx, 0)}</dd>
          </div>
        </dl>
      </div>
      <p className="small muted preview-detail">
        S&amp;P 500 futures {signed(preview.spx_change_pct, 2, "%")} since the {preview.base_is_close ? "last close" : "last refresh"} (quote {fmtET(preview.es_as_of)}).{" "}
        {preview.inputs.map((i) => (
          <span key={i.key}>
            {VOL_LABEL[i.key] ?? i.key} {fmt(i.value, 1)} ({i.live ? `quote ${fmtET(i.as_of)}` : preview.base_is_close ? "held at close" : "held at last refresh"}).{" "}
          </span>
        ))}
        {movers.length > 0 && (
          <>
            Biggest moves:{" "}
            {movers.map((m, n) => (
              <span key={m.key}>
                {n > 0 && ", "}
                {names[m.key] ?? m.key} {fmt(m.base_score, 0)}→{fmt(m.score, 0)}
              </span>
            ))}
            .{" "}
          </>
        )}
        Other inputs are held at their latest values. Quotes may be delayed. An estimate, not a forecast.
      </p>
    </div>
  );
}
