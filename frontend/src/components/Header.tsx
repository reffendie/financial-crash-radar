import type { Status } from "../api/types";
import type { Route } from "../hooks/useHashRoute";
import { fmtDateTime } from "../lib/format";

interface Props {
  status: Status | null;
  refreshing: boolean;
  onRefresh: () => void;
  page: Route["page"];
}

export function Header({ status, refreshing, onRefresh, page }: Props) {
  const run = status?.last_run;
  const onRadar = page === "dashboard" || page === "help"; // help opens over the radar
  return (
    <header className="topbar">
      <a className="brand" href="#">
        <span className="logo" aria-hidden>◎</span>
        <div>
          <h1>US Financial Crash Radar</h1>
          <span className="small">Market-stress early-warning system</span>
        </div>
        {status?.data_source === "demo" && <span className="badge demo">DEMO DATA</span>}
      </a>
      <nav className="tabs" aria-label="Pages">
        <a href="#" aria-current={onRadar ? "page" : undefined}>
          Crash radar
        </a>
        <a href="#/outlook" aria-current={page === "outlook" ? "page" : undefined}>
          Outlook
        </a>
        <a href="#/recession" aria-current={page === "recession" ? "page" : undefined}>
          Recession odds
        </a>
        <a href="#/fed" aria-current={page === "fed" ? "page" : undefined}>
          Inflation &amp; Fed
        </a>
      </nav>
      <div className="topbar-right">
        <div className="small run-info">
          {run && (
            <div>
              Last run: {fmtDateTime(run.finished_at ?? run.started_at)} ·{" "}
              <span className={`run-${run.status}`}>{run.status}</span>
            </div>
          )}
          {status?.next_scheduled_run && <div>Next scheduled: {fmtDateTime(status.next_scheduled_run)}</div>}
        </div>
        {onRadar && (
          <button className="primary" onClick={onRefresh} disabled={refreshing}>
            {refreshing ? "Updating…" : "Refresh now"}
          </button>
        )}
      </div>
    </header>
  );
}
