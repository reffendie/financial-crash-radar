import type { Band } from "../api/types";

export const BAND_META: Record<Band, { label: string; heading: string; color: string; summary: string }> = {
  low: {
    label: "Low",
    heading: "Low risk",
    color: "#2f9e6b",
    summary: "Few warning signs. Market stress and fragility are near historical norms.",
  },
  elevated: {
    label: "Elevated",
    heading: "Elevated risk",
    color: "#d39e00",
    summary: "Some warning signs are flashing. Worth watching, but this level is common.",
  },
  high: {
    label: "High",
    heading: "High risk",
    color: "#e8590c",
    summary:
      "Stress is building, often while prices are still near their highs. Historically, large declines followed more often from this zone than from any other.",
  },
  // The API key stays "severe"; readings this high have come during crashes, not before them.
  severe: {
    label: "Crisis",
    heading: "Crisis under way",
    color: "#c92a2a",
    summary:
      "An acute sell-off is already happening. Past readings this high came mid-crash, often near the bottom, and the market was usually higher a year later. Not a sell signal on its own.",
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
