import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { RiskPreview } from "../api/types";

const REFRESH_MS = 5 * 60 * 1000;

/**
 * Futures preview, fetched apart from the main dashboard data so a quote outage never
 * blanks the page. Reloads every 5 minutes and whenever `reloadKey` changes (new run).
 */
export function usePreview(reloadKey: string | undefined): RiskPreview | null {
  const [preview, setPreview] = useState<RiskPreview | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      api
        .preview()
        .then((p) => !cancelled && setPreview(p))
        .catch(() => !cancelled && setPreview(null));
    void load();
    const timer = window.setInterval(load, REFRESH_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [reloadKey]);

  return preview;
}
