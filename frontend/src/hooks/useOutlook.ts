import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { OutlookPage } from "../api/types";

const REFRESH_MS = 10 * 60 * 1000;

/** Outlook page data, loaded only while that page is open. */
export function useOutlook(): { data: OutlookPage | null; error: string | null } {
  const [data, setData] = useState<OutlookPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      api
        .outlook()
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
