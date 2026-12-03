// Mirrors backend/app/schemas.py — keep in sync.

export type Band = "low" | "elevated" | "high" | "severe";
export type Group = "trigger" | "fragility";

export interface IndicatorReading {
  key: string;
  name: string;
  group: Group;
  weight: number;
  unit: string;
  description: string;
  score: number | null;
  value: number | null;
}

export interface RiskLatest {
  date: string;
  score: number | null;
  band: Band | null;
  coverage: number;
  trigger_score: number | null;
  fragility_score: number | null;
  spx: number | null;
  change_1m: number | null;
  alert_threshold: number;
  data_source: "live" | "demo";
  indicators: IndicatorReading[];
}

export interface PreviewInput {
  key: string;
  value: number | null;
  as_of: string | null;
  live: boolean; // false = held at the last close
}

export interface PreviewIndicator {
  key: string;
  score: number | null;
  base_score: number | null;
}

/** Score if the market closed at current futures levels. Not a forecast. */
export interface RiskPreview {
  available: boolean;
  reason: string | null;
  base_date: string | null;
  base_as_of: string | null; // when the base S&P 500 value was observed
  base_is_close: boolean; // false = intraday price from a mid-session refresh
  score: number | null;
  band: Band | null;
  trigger_score: number | null;
  fragility_score: number | null;
  base_score: number | null;
  spx: number | null;
  spx_change_pct: number | null;
  es_price: number | null;
  es_as_of: string | null;
  inputs: PreviewInput[];
  indicators: PreviewIndicator[];
}

export interface IndicatorChange {
  key: string;
  name: string;
  group: Group;
  unit: string;
  value_then: number | null;
  value_now: number | null;
  score_then: number | null;
  score_now: number | null;
  contribution: number; // points added to (+) or removed from (-) the score
}

/** What moved the composite score between two stored trading days. */
export interface RiskChanges {
  date_then: string;
  date_now: string;
  score_then: number | null;
  score_now: number | null;
  change: number | null;
  trigger_then: number | null;
  trigger_now: number | null;
  fragility_then: number | null;
  fragility_now: number | null;
  spx_then: number | null;
  spx_now: number | null;
  indicators: IndicatorChange[];
}

export interface RecessionWarning {
  start: string; // first month of the NBER recession
  months_ahead: number | null; // first month at/above the alarm line within 24 months before
}

export interface RecessionFalseAlarm {
  start: string;
  end: string;
  peak: number;
}

/** Our model: P(an NBER recession starts within h months), yield curve only. */
export interface RecessionModel {
  probability_12m: number;
  base_rate_12m: number;
  probability_6m: number;
  base_rate_6m: number;
  labels_known_through: string;
  alarm_threshold: number;
  alarm_months: number;
  alarm_hit_rate: number | null;
  warnings: RecessionWarning[];
  false_alarms: RecessionFalseAlarm[];
  pending_alarms: RecessionFalseAlarm[]; // too recent to judge
}

/** NY Fed model: P(in recession 12 months later). */
export interface NyFedRecession {
  probability_12m: number;
  month: string;
  target_month: string;
}

export interface RecessionMarket {
  venue: string;
  question: string;
  resolves: string;
  closes: string | null;
  probability: number;
  bid: number | null;
  ask: number | null;
  volume_24h: number | null;
  url: string;
}

export interface RecessionHistoryPoint {
  date: string;
  model_12m: number | null;
  nyfed_12m: number | null;
  recession: boolean;
}

/** One economic force that has caused past recessions. Monitoring only: not a model input. */
export interface RecessionDriver {
  key: string;
  group: string;
  label: string;
  description: string;
  unit: string;
  watch: number;
  stressed: number;
  direction: "up" | "down"; // "up": higher is worse
  digits: number;
  signed: boolean; // a change (shown with +/-) rather than a level
  value: number | null;
  date: string | null;
  year_ago: number | null;
  pre_recession_median: number | null; // typical reading 6 months before past recessions
  pre_recession_n: number;
  status: "calm" | "watch" | "stressed" | "no data";
}

export interface RecessionPage {
  available: boolean;
  reason?: string | null;
  as_of?: string | null;
  spread?: number | null;
  spread_bey?: number | null;
  model?: RecessionModel | null;
  nyfed?: NyFedRecession | null;
  markets: RecessionMarket[];
  market_errors: string[];
  markets_fetched_at?: string | null;
  history: RecessionHistoryPoint[];
  drivers: RecessionDriver[];
  drivers_missing: string[];
}

export interface HistoryPoint {
  date: string;
  score: number | null;
  spx: number | null;
  spx_high?: number | null; // S&P all-time high as of this date
}

export interface RunStatus {
  id: number;
  status: "running" | "success" | "failed";
  trigger: string;
  data_source: string;
  started_at: string;
  finished_at: string | null;
  rows_written: number;
  error: string | null;
}

export interface Status {
  running: boolean;
  data_source: string;
  scheduler_enabled: boolean;
  next_scheduled_run: string | null;
  last_run: RunStatus | null;
}

export interface ThresholdStat {
  threshold: number;
  pct_time_signaled: number;
  precision: number | null;
  recall: number | null;
  lift: number | null;
}

export interface Episode {
  peak_date: string;
  trough_date: string;
  drawdown_pct: number;
  score_at_peak: number | null;
  max_score_before_trough: number | null;
  first_alert_date: string | null;
  lead_days: number | null;
}

export interface BandStat {
  lower: number;
  upper: number; // exclusive; 101 for the top band
  days: number;
  periods: number;
  hit_rate: number | null;
  median_return_6m: number | null;
  median_return_12m: number | null;
}

export interface Backtest {
  horizon_days: number;
  event_drawdown_pct: number;
  alert_threshold: number;
  period_start: string | null;
  period_end: string | null;
  base_rate_pct: number | null;
  thresholds: ThresholdStat[];
  episodes: Episode[];
  bands?: BandStat[]; // absent in backtests saved before this field existed
}

// --- Inflation & Fed dashboard (mirrors FedDashboard in backend/app/schemas.py) ---

export interface InflationMeasure {
  key: string;
  label: string;
  period: string;
  yoy: number | null;
  yoy_prev: number | null;
  annualised_3m: number | null;
}

export interface ExpectationReading {
  key: string;
  label: string;
  value: number | null;
  date: string;
}

export interface PolicyRate {
  target_low: number | null;
  target_high: number | null;
  effr: number | null;
  effr_date: string;
}

export interface TaylorRule {
  low: number | null;
  high: number | null;
  core_pce_yoy: number;
  unemployment: number | null;
  natural_unemployment: number | null;
  r_star_low: number;
  r_star_high: number;
}

export interface MeetingPath {
  date: string;
  has_projections: boolean;
  implied_rate: number;
  change_bp: number;
  cumulative_bp: number;
}

export interface MeetingOutcome {
  change_bp: number;
  probability: number;
  target_low: number;
  target_high: number;
}

export interface NextMeeting extends MeetingPath {
  outcomes: MeetingOutcome[];
}

export interface FedHistoryPoint {
  date: string;
  core_pce: number | null;
  pce: number | null;
  core_cpi: number | null;
  cpi: number | null;
  fed_funds_upper: number | null;
}

export interface TariffPoint {
  date: string;
  rate: number;
}

/** A published estimate of tariffs' effect on inflation, quoted as-is. */
export interface TariffEstimate {
  source: string;
  published: string;
  period: string;
  low: number;
  high: number;
  measure: string;
  url: string;
}

export interface CorePceExTariffs {
  low: number;
  high: number;
  core_pce_yoy: number;
  estimate_source: string;
  estimate_period: string;
}

/** Effective tariff rate (customs duties / goods imports) and research estimates of its inflation effect. */
export interface TariffImpact {
  effective_rate: number;
  quarter: string;
  previous_rate: number;
  baseline_rate: number;
  baseline_year: number;
  peak_rate: number;
  peak_quarter: string;
  history: TariffPoint[];
  estimates: TariffEstimate[];
  core_pce_ex_tariffs: CorePceExTariffs | null;
}

/** Inflation measures and the market-implied FOMC path. Market pricing, not a forecast. */
export interface FedDashboard {
  available: boolean;
  reason: string | null;
  as_of: string | null;
  policy: PolicyRate | null;
  inflation: InflationMeasure[];
  expectations: ExpectationReading[];
  taylor: TaylorRule | null;
  futures_start_rate: number | null;
  futures_as_of: string | null;
  futures_error: string | null;
  next_meeting: NextMeeting | null;
  meetings: MeetingPath[];
  history: FedHistoryPoint[];
  tariffs: TariffImpact | null;
}

// --- Outlook page (mirrors backend/app/schemas.py) ---------------------------------------------

export interface OutlookRange {
  label: string;
  coverage: number;
  low_pct: number | null;
  high_pct: number | null;
  low_level: number | null;
  high_level: number | null;
}

/** Recent realized volatility far above the VIX: the VIX may be lagging. */
export interface OutlookVolGap {
  realized: number;
  vix: number;
  n_days: number;
  below_low: number | null;
  expected_below_low: number;
}

export interface OutlookRangeBlock {
  as_of: string;
  spx: number;
  vix: number;
  implied_move_pct: number;
  textbook_coverage: number;
  realized_vol_20d: number | null;
  ranges: OutlookRange[];
  since: string;
  n_days: number;
  vol_gap: OutlookVolGap | null;
}

export interface OutlookOddsRow {
  label: string;
  vix_low: number | null;
  vix_high: number | null;
  n_days: number;
  p_down3: number | null;
  p_down5: number | null;
  p_up3: number | null;
  current: boolean;
}

export interface OutlookCalibrationRow {
  label: string;
  n: number;
  predicted: number | null;
  actual: number | null;
}

export interface OutlookOdds {
  rows: OutlookOddsRow[];
  base: OutlookOddsRow;
  skill_down3: number | null;
  skill_down5: number | null;
  skill_up3: number | null;
  calibration: OutlookCalibrationRow[];
  oos_since: string | null;
  oos_weeks: number;
}

export interface OutlookEvent {
  date: string;
  time_et: string | null;
  kind: "fomc" | "cpi" | "jobs" | "pce" | "gdp" | "expiry";
  label: string;
  note: string;
}

export interface OutlookSector {
  ticker: string;
  name: string;
  group: "benchmark" | "cyclical" | "sensitive" | "defensive";
  since: string;
  r_1w: number | null;
  r_1m: number | null;
  r_3m: number | null;
  r_12m: number | null;
  rel_12m: number | null;
  vs_200d: number | null;
  drawdown: number | null;
  vol_3m: number | null;
  beta: number | null;
  bad_week_capture: number | null;
  bad_weeks: number;
}

export interface OutlookCashRow {
  band: Band | null;
  n: number;
  lump_win_rate: number | null;
  median_edge: number | null;
  lump_median: number | null;
  spread_median: number | null;
  lump_worst: number | null;
  spread_worst: number | null;
}

export interface OutlookCash {
  rows: OutlookCashRow[];
  since: string | null;
  until: string | null;
  current_band: Band | null;
}

/** Next-week range and big-move odds, events, sectors, new-cash timing. Not a direction call. */
export interface OutlookPage {
  available: boolean;
  reason: string | null;
  as_of: string | null;
  range: OutlookRangeBlock | null;
  odds: OutlookOdds | null;
  events: OutlookEvent[];
  events_error: string | null;
  sectors: OutlookSector[];
  cash: OutlookCash | null;
  fetched_at: string | null;
}
