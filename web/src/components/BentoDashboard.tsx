import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import { CUSTOM } from "../theme/customTokens";
import type {
  DecisionSnapshot,
  RawCanonicalTable,
  ScenarioKey,
  ScenarioOverrides,
} from "../types/snapshot";
import { formatCurrency, formatFeeRatio, formatNumber, formatPct } from "../utils/format";
import { F3HairlineAreaChart } from "./charts/F3HairlineAreaChart";
import { F9RungWaterfallChart } from "./charts/F9RungWaterfallChart";
import { StatusQuoRangeChart } from "./charts/StatusQuoRangeChart";
import { L0SliderPanel } from "./L0SliderPanel";
import { verdictStyles } from "./Q2Verdict";
import { Q3ActionCards } from "./Q3ActionCards";
import { Q4Pivot } from "./Q4Pivot";

interface Props {
  snapshot: DecisionSnapshot;
  table: RawCanonicalTable | null;
  overrides: ScenarioOverrides;
  connectionMode: ConnectionMode;
  onApplyOverrides: (next: ScenarioOverrides) => void;
}

const SCENARIOS: ScenarioKey[] = ["lo", "mid", "hi"];

/**
 * Ledgerix-inspired asymmetric 2-row Bento Dashboard (NO Dynamic Island!):
 *
 * Row 1 (~65% / 35% = lg:col-span-8 / lg:col-span-4):
 *   - Left wide Hero card (#FFFFFF, hairline border): Q1+Q2 Verdict & Pace Statement
 *     (verdict pill, Current vs Target Fee Ratio, status_quo_feasible alert pill,
 *      F9RungWaterfallChart, StatusQuoRangeChart, 3-scenario probability bars)
 *   - Right Insight card (soft #FFFFFF → #C2FF47 edge gradient):
 *     F3HairlineAreaChart + Platform ROI / Bridge / Ad-Attributed Share comparison
 *
 * Row 2 (lg:col-span-7 / lg:col-span-5):
 *   - Left: Q3 Action Execution Deck (+ inline L0SliderPanel when L0 active)
 *   - Right: Q4 GMV Growth Pivot Card (L3BarcodeLollipopChart + 3-scenario projections)
 */
export function BentoDashboard({
  snapshot,
  table,
  overrides,
  connectionMode,
  onApplyOverrides,
}: Props) {
  const { t } = useTranslation();
  const q1 = snapshot.q1_status;
  const q2 = snapshot.q2_feasibility;
  const q3 = snapshot.q3_actions;
  const fx = snapshot.meta.fx_calibration;
  const isL0 = snapshot.meta.is_deterministic_l0;
  const currency = snapshot.meta.display_currency;
  const vs = verdictStyles(q2.verdict);
  const VerdictIcon = vs.Icon;

  const needsActionPill = !q3.status_quo_feasible && q2.verdict !== "INFEASIBLE";

  return (
    <div className="mx-auto max-w-[1380px] space-y-5 lx-slide-up">
      {/* Row 1: ~65% / 35% */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left wide Hero Verdict & Pace Card */}
        <section className="ledgerix-card flex flex-col justify-between p-6 lg:col-span-8">
          <div>
            {/* Top row: micro-label + status pills */}
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="ledgerix-micro-label">{t("q2.stepLabel")}</span>
                <span
                  className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12px] font-semibold"
                  style={{
                    backgroundColor: vs.bg,
                    borderColor: vs.border,
                    color: vs.ink,
                  }}
                >
                  <VerdictIcon className="h-3.5 w-3.5" />
                  {t(`enums.verdict.${q2.verdict}`)}
                </span>
                {needsActionPill && (
                  <span
                    className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold"
                    style={{
                      backgroundColor: CUSTOM.CAUTION_BG,
                      borderColor: CUSTOM.CAUTION_BORDER,
                      color: CUSTOM.CAUTION_INK,
                    }}
                  >
                    <AlertTriangle className="h-3 w-3" />
                    {t("q3.statusQuoWarnTitle")}
                  </span>
                )}
                {q3.status_quo_feasible && (
                  <span
                    className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium"
                    style={{
                      backgroundColor: CUSTOM.OK_BG,
                      borderColor: CUSTOM.OK_BORDER,
                      color: CUSTOM.OK_INK,
                    }}
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    {t("q3.statusQuoOk")}
                  </span>
                )}
              </div>

              <span className="text-[11.5px] text-[#71717A] tabular-nums">
                {t("q1.pairedCoverage", {
                  paired: q1.paired_coverage_days,
                  total: q1.obs_total_days,
                })}
              </span>
            </div>

            {/* Headline KPI figures: Current vs Target + MTD Spend/GMV */}
            <div className="mt-4 flex flex-wrap items-end justify-between gap-6 border-b border-[#EAE9EC] pb-5">
              <div className="flex flex-wrap items-end gap-6">
                <div>
                  <div className="ledgerix-micro-label">{t("q1.obsFeeRatio")}</div>
                  <div className="mt-1 text-[36px] font-medium leading-none tracking-[-0.02em] text-[#000000] tabular-nums">
                    {formatFeeRatio(q1.obs_fee_ratio)}
                  </div>
                </div>
                <div className="border-l border-[#EAE9EC] pl-5">
                  <div className="ledgerix-micro-label">{t("q1.targetFeeRatio")}</div>
                  <div className="mt-1 text-[28px] font-normal leading-none tracking-[-0.02em] text-[#6E6E73] tabular-nums">
                    {formatFeeRatio(q1.target_fee_ratio)}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-5">
                <div>
                  <div className="ledgerix-micro-label">{t("q1.obsSpend")}</div>
                  <div className="mt-1 text-[22px] font-medium leading-none tracking-[-0.02em] text-[#000000] tabular-nums">
                    {formatCurrency(q1.obs_spend, currency, 0)}
                  </div>
                </div>
                <div>
                  <div className="ledgerix-micro-label">{t("q1.obsGmv")}</div>
                  <div className="mt-1 text-[22px] font-medium leading-none tracking-[-0.02em] text-[#000000] tabular-nums">
                    {formatCurrency(q1.obs_gmv, currency, 0)}
                  </div>
                </div>
              </div>
            </div>

            <p className="mt-3 text-[13px] text-[#3A3A3C]">
              {t(`enums.q2Reason.${q2.reason_code}`)}
            </p>

            {fx.fallback_warning && (
              <div
                className="mt-2.5 flex items-start gap-2 rounded-xl border px-3 py-2 text-[11.5px]"
                style={{
                  backgroundColor: CUSTOM.CAUTION_BG,
                  borderColor: CUSTOM.CAUTION_BORDER,
                  color: CUSTOM.CAUTION_INK,
                }}
              >
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>
                  {t("q2.fxWarningBody", { method: t(`enums.fxMethod.${fx.method}`) })}
                </span>
              </div>
            )}
          </div>

          {/* Center visual row: Waterfall + Status-Quo Range */}
          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-12">
            <div className="rounded-2xl border border-[#EAE9EC] bg-[#FAFAFB] p-3.5 md:col-span-7">
              <F9RungWaterfallChart snapshot={snapshot} compact />
            </div>
            <div className="flex flex-col justify-between gap-3 rounded-2xl border border-[#EAE9EC] bg-[#FAFAFB] p-3.5 md:col-span-5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-[12.5px] font-semibold text-[#000000]">
                    {t("q1.projectionTitle")}
                  </div>
                  <div className="text-[11px] text-[#6E6E73] tabular-nums">
                    {formatCurrency(q1.status_quo.rem_spend_plan, currency, 0)}
                  </div>
                </div>
                <div className="text-right">
                  <div className="ledgerix-micro-label">{t("q1.hitProb")}</div>
                  <div className="text-[20px] font-medium text-[#000000] tabular-nums">
                    {isL0 ? "—" : formatPct(q1.status_quo.p_hit, 1)}
                  </div>
                </div>
              </div>
              <StatusQuoRangeChart
                statusQuo={q1.status_quo}
                targetFeeRatio={q1.target_fee_ratio}
                isL0={isL0}
              />
            </div>
          </div>

          {/* 3-scenario probability bars */}
          {!isL0 && q2.p_hit_all_by_scenario ? (
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
              {SCENARIOS.map((sk) => {
                const prob = q2.p_hit_all_by_scenario?.[sk] ?? 0;
                const pct = Math.max(0, Math.min(100, prob * 100));
                const meets =
                  q2.active_threshold_theta !== null && prob >= q2.active_threshold_theta;
                return (
                  <div key={sk} className="rounded-xl bg-[#F5F5F7] px-3.5 py-2.5">
                    <div className="flex items-center justify-between text-[11.5px]">
                      <span className="font-medium text-[#3A3A3C]">
                        {t(`enums.scenarioShort.${sk}`)}
                      </span>
                      <span className="font-semibold text-[#000000] tabular-nums">
                        {formatPct(prob, 1)}
                      </span>
                    </div>
                    <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[#E5E5EA]">
                      <div
                        className="h-full rounded-full transition-all duration-500"
                        style={{
                          width: `${pct}%`,
                          backgroundColor: meets ? CUSTOM.HERO : CUSTOM.INK,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="mt-4 rounded-xl bg-[#F5F5F7] px-3.5 py-2.5 text-[12px] text-[#3A3A3C]">
              {q2.l0_common_feasible ? t("q2.l0CommonYes") : t("q2.l0CommonNo")}
            </div>
          )}
        </section>

        {/* Right Insight Card: Soft #FFFFFF → #C2FF47 edge gradient */}
        <section className="ledgerix-insight-card flex flex-col justify-between p-6 lg:col-span-4">
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="ledgerix-micro-label">{t("q1.insightHeading")}</span>
              <span
                className="rounded-full px-2.5 py-0.5 text-[10.5px] font-semibold text-[#000000]"
                style={{ backgroundColor: CUSTOM.HERO }}
              >
                {snapshot.meta.decision_date}
              </span>
            </div>

            <div className="mt-4">
              {table ? (
                <F3HairlineAreaChart
                  rows={table.rows}
                  decisionDate={snapshot.meta.decision_date}
                  localCurrency={snapshot.meta.local_currency}
                  compact
                />
              ) : (
                <div className="flex h-36 items-center justify-center text-xs text-[#71717A]">
                  —
                </div>
              )}
            </div>
          </div>

          {/* Concise Platform ROI / Bridge / Ad-Attributed Share flanking a center dot badge */}
          <div className="mt-5 rounded-2xl border border-[#000000]/8 bg-white/80 p-4 backdrop-blur-sm">
            <div className="flex items-center justify-between gap-2">
              <div className="text-left">
                <div className="ledgerix-micro-label">{t("q1.bridgePlatRoi")}</div>
                <div className="mt-1 text-[26px] font-medium leading-none tracking-[-0.02em] text-[#000000] tabular-nums">
                  {q1.obs_plat_roi !== null ? `${formatNumber(q1.obs_plat_roi, 2)}×` : "—"}
                </div>
              </div>

              <div
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-[#000000]/15 text-[11px] font-bold text-[#000000]"
                style={{ backgroundColor: CUSTOM.HERO }}
                title={t("q1.bridgeKappa")}
              >
                →
              </div>

              <div className="text-right">
                <div className="ledgerix-micro-label">{t("q1.bridgeKappa")}</div>
                <div className="mt-1 text-[26px] font-medium leading-none tracking-[-0.02em] text-[#000000] tabular-nums">
                  {formatNumber(q1.obs_kappa, 2)}×
                </div>
              </div>
            </div>

            <div className="mt-3.5 grid grid-cols-2 gap-3 border-t border-[#EAE9EC] pt-3 text-[12px]">
              <div>
                <div className="text-[10.5px] text-[#71717A]">{t("q1.bridgeAttr")}</div>
                <div className="mt-0.5 text-[16px] font-medium text-[#000000] tabular-nums">
                  {formatPct(q1.recent_attr_share_a, 1)}
                </div>
              </div>
              <div className="text-right">
                <div className="text-[10.5px] text-[#71717A]">{t("q1.bridgeSubsidy")}</div>
                <div className="mt-0.5 text-[16px] font-medium text-[#000000] tabular-nums">
                  {formatNumber(q1.recent_subsidy_factor_s, 3)}
                </div>
              </div>
            </div>
          </div>
        </section>
      </div>

      {/* Row 2: lg:col-span-7 / lg:col-span-5 */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-7">
          <Q3ActionCards snapshot={snapshot} compact />
          {isL0 && (
            <div className="ledgerix-card p-5">
              <L0SliderPanel
                snapshot={snapshot}
                overrides={overrides}
                connectionMode={connectionMode}
                onApply={onApplyOverrides}
              />
            </div>
          )}
        </div>

        <div className="lg:col-span-5">
          <Q4Pivot snapshot={snapshot} compact />
        </div>
      </div>
    </div>
  );
}
