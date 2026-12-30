/**
 * Exact 1:1 TypeScript contract mirroring src/schemas/
 * (data_contract.py, snapshot.py, backtest.py) plus API transport types.
 *
 * SSOT Rule: Pure data shapes only. ZERO derived business metric helpers here.
 */

// ---------------------------------------------------------------------------
// Shared Literal / Union Types
// ---------------------------------------------------------------------------

export type ScenarioKey = "lo" | "mid" | "hi";

export type CapabilityTier = "L0" | "L1" | "L2";

export type VerdictType = "FEASIBLE" | "BORDERLINE" | "INFEASIBLE";

export type MasterRegime = "A" | "B" | "C1" | "C2";

export type ActionType = "STOP" | "THROTTLE" | "SCALE";

export type FxMethod =
  | "SAME_CURRENCY"
  | "ROBUST_MEDIAN_NATIVE"
  | "FALLBACK_PREV_MONTH"
  | "FALLBACK_USER_RATE";

export type L0Reason =
  | "INSUFFICIENT_NON_PROMO_DAYS"
  | "ZERO_SPEND_VARIATION"
  | "NON_POSITIVE_SLOPE";

export type Q4BlockedReason =
  | "BUDGET_UNCONFIRMED_OR_ZERO"
  | "ZERO_MARGINAL_RETURN";

export type PromoSource =
  | "SPEND_CONTROLLED_WLS"
  | "DEFAULT_CONFIG"
  | "USER_OVERRIDE";

export type FrictionFlag =
  | "COLD_START_RISK_GT_5D"
  | "LOW_SPEND_NO_ROI_GUARDRAIL"
  | "SCALE_BLOCKED_ZERO_SLOPE"
  | "SCALE_LOCKED_UNCONFIRMED_BUDGET"
  | "EXCEEDS_SEARCH_CAP"
  | "EXCEEDS_SOFT_BUDGET_APPROVAL_REQUIRED"
  | "ROI_JUMP_GT_20PCT_RISK";

export type Q2ReasonCode =
  | "FEASIBLE_WITHIN_SOFT_BUDGET"
  | "BORDERLINE_SENSITIVE_OR_APPROVAL_NEEDED"
  | "INFEASIBLE_ALL_SCENARIOS"
  | "L0_COMMON_FEASIBLE"
  | "L0_PARTIAL_SCENARIO_FEASIBLE"
  | "L0_INFEASIBLE";

export type Q4TriggerMode =
  | "AUTO_INFEASIBLE"
  | "OPTIONAL_IF_ABANDON_RATIO"
  | "NOT_TRIGGERED";

export type ModelKey = "baseline0" | "baseline1" | "proposed";

export type FeeRatioValue = number | "INF";

export type ApiErrorCode =
  | "TIER3_SHEET_FORBIDDEN"
  | "FX_CALIBRATION_FAILED"
  | "INVALID_DECISION_DATE"
  | "UPLOAD_VALIDATION_FAILED";

// ---------------------------------------------------------------------------
// data_contract.py
// ---------------------------------------------------------------------------

export interface CanonicalDailyRow {
  date: string; // YYYY-MM-DD
  gmv_local: number;
  gr_local: number | null;
  refund_local: number | null;
  spend_ad: number | null;
  spend_other_ad: number;
  ad_gr_ad: number | null;
  attr_share: number | null;
  is_promo: 0 | 1;
}

export interface RawCanonicalTable {
  store_id: string;
  local_currency: string;
  ad_currency: string;
  rows: CanonicalDailyRow[];
}

export interface IngestAudit {
  source_files: string[];
  rows_loaded: number;
  skipped_tier3_sheets: string[];
  missing_optional_columns: string[];
}

export interface StorePolicyConfig {
  store_id: string;
  local_currency: string;
  ad_currency: string;
  target_fee_ratio: number;
  target_gmv_ref: number | null;
  target_gmv_currency: string | null;
  monthly_budget_quota: number | null;
  monthly_budget_quota_ratio: number | null;
  remaining_approved_cap: number | null;
  budget_currency: string | null;
  fallback_fx_rate: number | null;
  platform_roi_cap: number;
  deduct_refund_in_gmv: boolean;
}

export interface L0ScenarioPoint {
  g0: number;
  m: number;
}

export interface ScenarioOverrides {
  promo_multiplier?: number | null;
  slope_multipliers?: Record<ScenarioKey, number> | null;
  l0_manual_scenarios?: L0ScenarioPoint[] | null;
  l0_reference_daily_spend?: number | null;
  promo_dates_override?: string[] | null;
}

export interface EvaluateRequest {
  decision_date: string;
  policy: StorePolicyConfig;
  overrides: ScenarioOverrides;
}

// ---------------------------------------------------------------------------
// snapshot.py
// ---------------------------------------------------------------------------

export interface FxCalibrationMeta {
  rate_local_per_ad: number;
  method: FxMethod;
  valid_days_used: number;
  fallback_warning: boolean;
}

export interface BudgetStateMeta {
  monthly_budget_quota: number | null;
  remaining_soft_budget: number;
  effective_search_cap: number;
  budget_confirmed: boolean;
  scale_locked_by_unconfirmed_budget: boolean;
}

export interface L0SliderReference {
  g_bar_w: number;
  s_bar_w: number;
  m_range: [number, number];
}

export interface SnapshotMeta {
  store_alias: string;
  decision_date: string;
  month_total_days: number;
  remaining_days: number;
  capability_tier: CapabilityTier;
  is_deterministic_l0: boolean;
  l0_reason: L0Reason | null;
  display_currency: string;
  local_currency: string;
  fx_calibration: FxCalibrationMeta;
  budget_state: BudgetStateMeta;
  l0_slider_reference: L0SliderReference | null;
  is_anonymized_demo: boolean;
}

export interface StatusQuoProjection {
  rem_spend_plan: number;
  fee_ratio_p10: FeeRatioValue | null;
  fee_ratio_p50: FeeRatioValue | null;
  fee_ratio_p90: FeeRatioValue | null;
  deterministic_fee_ratio_range: [FeeRatioValue | null, FeeRatioValue | null] | null;
  p_hit: number | null;
}

export interface Q1Status {
  obs_spend: number;
  obs_gmv: number;
  obs_fee_ratio: FeeRatioValue | null;
  target_fee_ratio: number;
  paired_coverage_days: number;
  obs_total_days: number;
  obs_plat_roi: number | null;
  obs_kappa: number | null;
  recent_subsidy_factor_s: number | null;
  recent_attr_share_a: number | null;
  status_quo: StatusQuoProjection;
}

export interface GuardrailInfo {
  high_spend_kappa: number | null;
  high_spend_plat_roi: number | null;
  roi_guard_cap: number | null;
}

export interface Q2Feasibility {
  verdict: VerdictType;
  active_threshold_theta: number | null;
  active_scenario: ScenarioKey | null;
  p_hit_soft_base: number | null;
  p_hit_all_by_scenario: Record<ScenarioKey, number> | null;
  best_p_hit_all: number | null;
  l0_common_feasible: boolean | null;
  l0_feasible_by_scenario?: Record<ScenarioKey, boolean> | null;
  master_regime_by_scenario: Record<ScenarioKey, MasterRegime>;
  stop_headroom_delta0_mid: number;
  guardrail: GuardrailInfo;
  reason_code: Q2ReasonCode;
}

export interface ActionScenarioForecast {
  fee_ratio_p10: FeeRatioValue | null;
  fee_ratio_p50: FeeRatioValue | null;
  fee_ratio_p90: FeeRatioValue | null;
  deterministic_fee_ratio: FeeRatioValue | null;
  p_hit: number | null;
}

export interface ScaleHurdle {
  pace_multiplier: number;
  rem_spend: number;
  daily_spend_avg: number;
  req_plat_roi: number;
  exceeds_roi_cap: boolean;
}

export interface ActionCard {
  action_type: ActionType;
  feasible: boolean;
  rem_spend_lo: number | null;
  rem_spend_hi: number | null;
  recommended_rem_spend: number | null;
  daily_spend_avg: number | null;
  req_plat_roi: number | null;
  fee_ratio_p10: FeeRatioValue | null;
  fee_ratio_p50: FeeRatioValue | null;
  fee_ratio_p90: FeeRatioValue | null;
  deterministic_fee_ratio: FeeRatioValue | null;
  p_hit: number | null;
  projections_by_scenario?: Record<ScenarioKey, ActionScenarioForecast> | null;
  scale_hurdles?: ScaleHurdle[] | null;
  friction_flags: FrictionFlag[];
}

export interface Q3Actions {
  effective_scenario: ScenarioKey | null;
  status_quo_feasible: boolean;
  actions: ActionCard[];
}

export interface ScenarioProjection {
  gmv_p10: number | null;
  gmv_p50: number | null;
  gmv_p90: number | null;
  fee_ratio_p50: FeeRatioValue | null;
  gmv_deterministic: number | null;
  fee_ratio_deterministic: FeeRatioValue | null;
}

export interface DailyAllocation {
  date: string;
  psi: number;
  spend: number;
}

export interface Q4Pivot {
  triggered: boolean;
  trigger_mode: Q4TriggerMode;
  blocked_reason: Q4BlockedReason | null;
  approved_budget_cap: number;
  primary_scenario: ScenarioKey;
  projections_by_scenario: Record<ScenarioKey, ScenarioProjection> | null;
  target_gmv_progress_mid: number | null;
  daily_allocation_plan: DailyAllocation[];
}

export interface AuditTrace {
  spec_version: string;
  bootstrap_seed: number;
  bootstrap_B: number;
  block_length_L: number | null;
  wls_half_life_days: number;
  mbb_weighting: string | null;
  mbb_residual_mean_after_centering: number | null;
  mbb_n_eff: number | null;
  mbb_n_eff_np: number | null;
  mbb_dof_scale: number | null;
  mbb_hist_level_length: number | null;
  non_promo_days_used: number;
  promo_days_used: number;
  promo_multiplier_used: number;
  promo_multiplier_source: PromoSource;
  wls_slope_raw: number | null;
  wls_slope_clipped: number | null;
  slope_max_cap: number | null;
  scenario_multipliers: Record<ScenarioKey, number> | null;
}

export interface DecisionSnapshot {
  meta: SnapshotMeta;
  q1_status: Q1Status;
  q2_feasibility: Q2Feasibility;
  q3_actions: Q3Actions;
  q4_pivot: Q4Pivot;
  audit_trace: AuditTrace;
}

// ---------------------------------------------------------------------------
// backtest.py
// ---------------------------------------------------------------------------

export interface OriginBacktestResult {
  tau_day: number;
  decision_date: string;
  capability_tier: CapabilityTier;
  is_l0_trigger: boolean;
  l0_reason: L0Reason | null;
  actual_rem_spend_series: number[];
  actual_fee_ratio: FeeRatioValue | null;
  b0_pred_fee_ratio: FeeRatioValue | null;
  b1_pred_fee_ratio: FeeRatioValue | null;
  proposed_pred_fee_ratio: FeeRatioValue | null;
  b0_abs_error_pp: number | null;
  b1_abs_error_pp: number | null;
  proposed_abs_error_pp: number | null;
}

export interface BacktestMetricSummary {
  n_origins: number;
  mae_pp: number | null;
  rmse_pp: number | null;
}

export interface BacktestReport {
  store_id: string;
  year: number;
  month: number;
  display_currency: string;
  is_anonymized_demo: boolean;
  origins: number[];
  l0_trigger_origins: number[];
  evaluated_non_l0_origins: number[];
  origin_results: OriginBacktestResult[];
  summary: Record<ModelKey, BacktestMetricSummary>;
}

// ---------------------------------------------------------------------------
// API Transport Types
// ---------------------------------------------------------------------------

export type OfflineSnapshotMap = Record<string, DecisionSnapshot>;

export interface DemoBundleResponse {
  table: RawCanonicalTable;
  policy: StorePolicyConfig;
  default_decision_date: string;
  available_decision_dates: string[];
  snapshot: DecisionSnapshot;
  backtest: BacktestReport;
  promo_presets: string[];
  promo_dates?: string[];
}

export interface ValidateApiResponse {
  table: RawCanonicalTable;
  audit: IngestAudit;
  date_min: string | null;
  date_max: string | null;
  available_decision_dates: string[];
  promo_days_count: number;
  promo_dates?: string[];
}

export interface PromoCalendarParseResponse {
  dates: string[];
  months_covered: string[];
  total_rows_read: number;
}

export interface PromoPresetResponse {
  preset: string;
  dates: string[];
}

export interface EvaluateApiRequest {
  table: RawCanonicalTable;
  request: EvaluateRequest;
}

export interface BacktestApiRequest {
  table: RawCanonicalTable;
  policy: StorePolicyConfig;
  year: number;
  month: number;
  origins?: number[];
  overrides?: ScenarioOverrides | null;
}

export interface ApiErrorPayload {
  error_code?: ApiErrorCode | string;
  detail?: string | unknown;
  code?: ApiErrorCode | string;
  message?: string;
}

// ---------------------------------------------------------------------------
// Read-only Month-End Settlement (H = 0, POST /month-end-summary)
// ---------------------------------------------------------------------------

export interface MonthEndSummary {
  store_alias: string;
  decision_date: string;
  month_total_days: number;
  display_currency: string;
  local_currency: string;
  obs_spend: number;
  obs_gmv: number;
  obs_fee_ratio: FeeRatioValue | null;
  target_fee_ratio: number;
  achieved: boolean | null;
  fee_ratio_gap_pp: number | null;
  daily_spend_avg: number;
  monthly_budget_quota: number | null;
  target_gmv_ref: number | null;
  target_gmv_progress: number | null;
  paired_coverage_days: number;
  obs_total_days: number;
  obs_plat_roi: number | null;
  obs_kappa: number | null;
  recent_subsidy_factor_s: number | null;
  recent_attr_share_a: number | null;
  fx_calibration: FxCalibrationMeta;
}

export interface MonthEndSummaryApiRequest {
  table: RawCanonicalTable;
  decision_date: string;
  policy: StorePolicyConfig;
}
