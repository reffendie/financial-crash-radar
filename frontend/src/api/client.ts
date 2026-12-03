import type {
  Backtest,
  FedDashboard,
  HistoryPoint,
  OutlookPage,
  RecessionPage,
  RiskChanges,
  RiskLatest,
  RiskPreview,
  Status,
} from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "/api";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, init);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  status: () => request<Status>("/status"),
  latest: () => request<RiskLatest>("/risk/latest"),
  preview: () => request<RiskPreview>("/risk/preview"),
  recession: () => request<RecessionPage>("/recession"),
  outlook: () => request<OutlookPage>("/outlook"),
  changes: (days: number) => request<RiskChanges>(`/risk/changes?days=${days}`),
  fed: () => request<FedDashboard>("/fed"),
  history: (start?: string, maxPoints = 1500) => {
    const params = new URLSearchParams({ max_points: String(maxPoints) });
    if (start) params.set("start", start);
    return request<HistoryPoint[]>(`/risk/history?${params}`);
  },
  backtest: () => request<Backtest>("/backtest"),
  refresh: () => request<{ status: string }>("/refresh", { method: "POST" }),
};
