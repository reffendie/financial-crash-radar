import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { FedDashboard } from "../api/types";

const REFRESH_MS = 10 * 60 * 1000;

/** Inflation & Fed data, loaded only while that page is open, apart from the radar's data. */
export function useFed(): { data: FedDashboard | null; error: string | null } {
  const [data, setData] = useState<FedDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      api
        .fed()
        .then((d) => {
          if (cancelled) return;
          setData(d);
          setError(null);
        })
        .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)));
    void load();
    const timer = window.setInterval(load, REFRESH_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  return { data, error };
}
