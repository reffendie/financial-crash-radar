import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Backtest, HistoryPoint, RiskLatest, Status } from "../api/types";

export interface DashboardData {
  status: Status | null;
  latest: RiskLatest | null;
  backtest: Backtest | null;
  loading: boolean;
  error: string | null;
  noData: boolean;
  refreshing: boolean;
  triggerRefresh: () => Promise<void>;
}

const POLL_MS = 2000;

/** Loads status, latest score and backtest; handles manual refresh + polling while a run is active. */
export function useDashboardData(): DashboardData {
  const [status, setStatus] = useState<Status | null>(null);
  const [latest, setLatest] = useState<RiskLatest | null>(null);
  const [backtest, setBacktest] = useState<Backtest | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [noData, setNoData] = useState(false);
  const pollTimer = useRef<number>();

  const load = useCallback(async () => {
    try {
      const st = await api.status();
      setStatus(st);
      try {
        const [l, b] = await Promise.all([api.latest(), api.backtest()]);
        setLatest(l);
        setBacktest(b);
        setNoData(false);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) setNoData(true);
        else throw e;
      }
      setError(null);
      return st;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  const poll = useCallback(async () => {
    const st = await load();
    if (st?.running) pollTimer.current = window.setTimeout(poll, POLL_MS);
  }, [load]);

  useEffect(() => {
    void poll();
    return () => window.clearTimeout(pollTimer.current);
  }, [poll]);

  const triggerRefresh = useCallback(async () => {
    try {
      await api.refresh();
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 409)) {
        setError(e instanceof Error ? e.message : String(e));
        return;
      }
    }
    setStatus((s) => (s ? { ...s, running: true } : s));
    window.clearTimeout(pollTimer.current);
    pollTimer.current = window.setTimeout(poll, 500);
  }, [poll]);

  return {
    status,
    latest,
    backtest,
    loading,
    error,
    noData,
    refreshing: status?.running ?? false,
    triggerRefresh,
  };
}

/** History for the selected range; refetches when the range or the data's "as of" date changes. */
export function useHistory(start: string | undefined, asOf: string | undefined) {
  const [data, setData] = useState<HistoryPoint[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!asOf) return;
    let cancelled = false;
    api
      .history(start)
      .then((d) => !cancelled && (setData(d), setError(null)))
      .catch((e) => !cancelled && setError(String(e)));
    return () => {
      cancelled = true;
    };
  }, [start, asOf]);

  return { data, error };
}
