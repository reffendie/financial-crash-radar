import { BacktestPanel } from "./components/BacktestPanel";
import { ChangesCard } from "./components/ChangesCard";
import { FedPage } from "./components/FedPage";
import { OutlookPage } from "./components/OutlookPage";
import { RecessionPage } from "./components/RecessionPage";
import { Header } from "./components/Header";
import { HistoryChart } from "./components/HistoryChart";
import { IndicatorGrid } from "./components/IndicatorGrid";
import { ScoreSummary } from "./components/ScoreSummary";
import { HelpDrawer } from "./components/HelpDrawer";
import { useDashboardData } from "./hooks/useDashboardData";
import { useHashRoute } from "./hooks/useHashRoute";
import { usePreview } from "./hooks/usePreview";

export default function App() {
  const { status, latest, backtest, loading, error, noData, refreshing, triggerRefresh } = useDashboardData();
  const lastRun = status?.last_run;
  const route = useHashRoute();
  const onRadar = route.page === "dashboard" || route.page === "help";
  const preview = usePreview(latest ? `${latest.date}:${lastRun?.id ?? ""}` : undefined, onRadar);

  return (
    <div className="app">
      <Header status={status} refreshing={refreshing} onRefresh={triggerRefresh} page={route.page} />
      <main>
        {route.page === "fed" ? (
          <FedPage />
        ) : route.page === "recession" ? (
          <RecessionPage />
        ) : route.page === "outlook" ? (
          <OutlookPage />
        ) : (
          <>
        {error && (
          <div className="card error" role="alert">
            Could not reach the backend: {error}. Is the API running on port 8000?
          </div>
        )}
        {lastRun?.status === "failed" && (
          <div className="card error" role="alert">
            Last data update failed: {lastRun.error}
          </div>
        )}
        {loading && <div className="card muted">Loading…</div>}
        {!loading && noData && (
          <div className="card empty">
            <h2>No data yet</h2>
            <p className="muted">
              {refreshing
                ? "Downloading 35+ years of market and economic data and computing the score. This takes about a minute."
                : "Run the pipeline to download data and compute the first score."}
            </p>
            {!refreshing && (
              <button className="primary" onClick={triggerRefresh}>
                Run now
              </button>
            )}
          </div>
        )}
        {latest && (
          <>
            <ScoreSummary latest={latest} preview={preview} />
            <ChangesCard asOf={`${latest.date}:${lastRun?.id ?? ""}`} />
            <HistoryChart asOf={latest.date} alertThreshold={latest.alert_threshold} />
            <IndicatorGrid indicators={latest.indicators} />
          </>
        )}
        {backtest && <BacktestPanel bt={backtest} />}
          </>
        )}
      </main>
      <footer className="small muted">
        US Financial Crash Radar estimates US market stress from public data (FRED, Yahoo Finance). No model can reliably predict
        crashes; high readings have often been followed by calm markets, and crashes can begin from low readings. This
        is not investment advice.
      </footer>
      {route.page === "help" && <HelpDrawer latest={latest} backtest={backtest} section={route.section} />}
    </div>
  );
}
