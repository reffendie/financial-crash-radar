import type { Status } from "../api/types";
import { fmtDateTime } from "../lib/format";

interface Props {
  status: Status | null;
  refreshing: boolean;
  onRefresh: () => void;
}

export function Header({ status, refreshing, onRefresh }: Props) {
  const run = status?.last_run;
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
        <button className="primary" onClick={onRefresh} disabled={refreshing}>
          {refreshing ? "Updating…" : "Refresh now"}
        </button>
      </div>
    </header>
  );
}
