import { BAND_META, BAND_RANGES } from "../lib/format";

const CX = 120;
const CY = 120;
const R = 95;
const STROKE = 22;

function polar(pct: number, r = R) {
  const angle = Math.PI * (1 - pct / 100); // 0 -> left, 100 -> right
  return { x: CX + r * Math.cos(angle), y: CY - r * Math.sin(angle) };
}

function arc(from: number, to: number) {
  const a = polar(from);
  const b = polar(to);
  return `M ${a.x} ${a.y} A ${R} ${R} 0 0 1 ${b.x} ${b.y}`;
}

interface Props {
  score: number | null;
}

/** Semicircular 0-100 gauge with coloured risk bands and a needle. */
export function RiskGauge({ score }: Props) {
  const needle = score == null ? null : polar(Math.min(100, Math.max(0, score)), R - 30);
  return (
    <svg viewBox="-12 0 264 134" className="gauge" role="img" aria-label={`Crash risk score ${score ?? "unavailable"} of 100`}>
      {BAND_RANGES.map((r) => (
        <path
          key={r.band}
          d={arc(r.from + 0.6, r.to - 0.6)}
          stroke={BAND_META[r.band].color}
          strokeWidth={STROKE}
          fill="none"
          opacity={0.9}
        />
      ))}
      {[0, 25, 50, 70, 100].map((t) => {
        const p = polar(t, R + 20);
        return (
          <text key={t} x={p.x} y={p.y + 4} textAnchor="middle" className="gauge-tick">
            {t}
          </text>
        );
      })}
      {needle && (
        <>
          <line x1={CX} y1={CY} x2={needle.x} y2={needle.y} stroke="#212529" strokeWidth={4} strokeLinecap="round" />
          <circle cx={CX} cy={CY} r={8} fill="#212529" />
        </>
      )}
    </svg>
  );
}
