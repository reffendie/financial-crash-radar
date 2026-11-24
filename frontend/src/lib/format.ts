import type { Band } from "../api/types";

export const BAND_META: Record<Band, { label: string; color: string; summary: string }> = {
  low: {
    label: "Low",
    color: "#2f9e6b",
    summary: "Few warning signs. Market stress and fragility are near historical norms.",
  },
  elevated: {
    label: "Elevated",
    color: "#d39e00",
    summary: "Some warning signs are flashing. Worth watching, but this level is common.",
  },
  high: {
    label: "High",
    color: "#e8590c",
    summary: "Several signals agree. Historically, large drawdowns were more likely from here.",
  },
  severe: {
    label: "Severe",
    color: "#c92a2a",
    summary: "Broad, acute stress across markets. Typical of active sell-offs and crises.",
  },
};

export const BAND_RANGES: { band: Band; from: number; to: number }[] = [
  { band: "low", from: 0, to: 25 },
  { band: "elevated", from: 25, to: 50 },
  { band: "high", from: 50, to: 70 },
  { band: "severe", from: 70, to: 100 },
];

export function bandFor(score: number | null | undefined): Band | null {
  if (score == null) return null;
  return BAND_RANGES.find((r) => score < r.to)?.band ?? "severe";
}

export function colorFor(score: number | null | undefined): string {
  const band = bandFor(score);
  return band ? BAND_META[band].color : "#adb5bd";
}

export function fmt(n: number | null | undefined, digits = 1): string {
  return n == null ? "—" : n.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function yearsAgo(years: number): string {
  const d = new Date();
  d.setFullYear(d.getFullYear() - years);
  return d.toISOString().slice(0, 10);
}
