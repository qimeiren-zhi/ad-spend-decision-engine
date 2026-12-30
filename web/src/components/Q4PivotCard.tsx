import { Flag, Lock } from "lucide-react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type {
  DecisionSnapshot,
  MonthEndSummary,
  ScenarioKey,
} from "../types/snapshot";
import {
  formatCompactCurrency,
  formatCurrency,
  formatFeeRatio,
  formatNumber,
  formatPct,
} from "../utils/format";
import { resolveCard5PivotTier } from "../utils/insightCopy";
import { L3BarcodeLollipopChart } from "./charts/L3BarcodeLollipopChart";

interface Props {
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  promoDates?: Set<string>;
  hasApprovedCap: boolean;
  targetGmvRef?: number | null;
  selectedScenario: ScenarioKey;
  replayTick: number;
  onOpenBudgetPopover: () => void;
}

const SCENARIO_ORDER: ScenarioKey[] = ["lo", "mid", "hi"];

/**
 * Card 5 (lg:col-span-4 · Q4 GMV Growth Pivot / Month-Closed Final GMV Recap).
 * Exact 3-tier ladder:
 * - Tier 1 (INFEASIBLE): acid-lime badge + 1-line guidance.
 * - Tier 2 (BORDERLINE / Scale-only ROI jump / Stop-only cold start): amber badge + 1-line guidance.
 * - Tier 3 (all other FEASIBLE): NO badge AND NO subtitle.
 */
export function Q4PivotCard({
  snapshot,
  monthEndSummary,
  promoDates,
  hasApprovedCap,
  targetGmvRef = null,
  selectedScenario,
  replayTick,
  onOpenBudgetPopover,
}: Props) {
  const { t } = useTranslation();
  const panelAnimKey = `${monthEndSummary?.decision_date ?? snapshot?.meta.decision_date ?? ""}-${replayTick}`;

  if (monthEndSummary) {
    const cur = monthEndSummary.display_currency;
    return (
      <article className="bento-card flex min-w-0 flex-col justify-between gap-4 p-5">
        <div className="space-y-3">
          <div className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#71717A]">
            {t("closed.card5Eyebrow")}
          </div>

          <div className="flex items-end justify-between gap-3">
            <div>
              <div className="font-mono text-[24px] font-semibold leading-none text-[#000000] tabular-nums">
                {formatCurrency(monthEndSummary.obs_gmv, cur, 0)}
              </div>
              <div className="mt-1 text-[12px] text-[#6E6E73]">
                {t("closed.card5FinalGmv")}
              </div>
            </div>

            <div className="text-right">
              <div className="font-mono text-[20px] font-semibold leading-none text-[#000000] tabular-nums">
                {formatPct(monthEndSummary.target_gmv_progress, 1)}
              </div>
              <div className="mt-1 text-[12px] text-[#6E6E73]">
                {t("closed.card5GmvProgress")}
              </div>
            </div>
          </div>
        </div>

        <div
          key={panelAnimKey}
          className="lx-slide-up flex flex-1 flex-col items-center justify-center rounded-2xl bg-white/80 px-5 py-6 text-center"
          style={{ animationDuration: "380ms" }}
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-[#EAE9EE] text-[#000000]">
            <Flag className="h-4 w-4" />
          </div>
          <h3 className="mt-3 text-[14.5px] font-semibold text-[#000000]">
            {t("closed.card5Title")}
          </h3>
          <p className="mt-1.5 text-[12px] leading-relaxed text-[#6E6E73]">
            {t("closed.card5Body")}
          </p>
        </div>
      </article>
    );
  }

  if (!snapshot) return null;

  const q4 = snapshot.q4_pivot;
  const currency = snapshot.meta.display_currency;
  const isL0 = snapshot.meta.is_deterministic_l0;
  const budgetConfirmed = snapshot.meta.budget_state.budget_confirmed;
  const isQuotaExhausted =
    q4.blocked_reason === "BUDGET_UNCONFIRMED_OR_ZERO" &&
    budgetConfirmed &&
    snapshot.meta.budget_state.effective_search_cap === 0;

  const pivotTier = resolveCard5PivotTier(snapshot);
  const showMtdFallbackProgress = Boolean(
    q4.blocked_reason &&
      q4.target_gmv_progress_mid === null &&
      targetGmvRef !== null &&
      targetGmvRef > 0,
  );
  const displayedGmvProgress = showMtdFallbackProgress
    ? snapshot.q1_status.obs_gmv / targetGmvRef!
    : q4.target_gmv_progress_mid;
  const displayedGmvProgressLabel = showMtdFallbackProgress
    ? t("card5.mtdGmvProgress")
    : t("card5.gmvProgress");

  const guidanceText = pivotTier.guidanceKey
    ? t(pivotTier.guidanceKey, {
        daily: formatCurrency(pivotTier.guidanceParams.daily, currency, 0),
        roi: formatNumber(pivotTier.guidanceParams.roi, 2),
        days: pivotTier.guidanceParams.days ?? snapshot.meta.remaining_days,
      })
    : null;

  return (
    <article
      className={`bento-card flex min-w-0 flex-col justify-between gap-3 p-5 transition-opacity ${
        pivotTier.tier === 3 && q4.blocked_reason ? "opacity-90" : ""
      }`}
    >
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#71717A]">
            {t("card5.eyebrow")}
          </span>
          {pivotTier.badgeKey && (
            <span
              className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
              style={
                pivotTier.tier === 1
                  ? { backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }
                  : {
                      backgroundColor: CUSTOM.CAUTION_BG,
                      color: CUSTOM.CAUTION_INK,
                      border: `1px solid ${CUSTOM.CAUTION_BORDER}`,
                    }
              }
            >
              {t(pivotTier.badgeKey)}
            </span>
          )}
        </div>

        {guidanceText && (
          <p className="text-[11.5px] leading-snug text-[#52525B]">
            {guidanceText}
          </p>
        )}

        <div className="flex items-end justify-between gap-3">
          <div>
            <div className="font-mono text-[24px] font-semibold leading-none text-[#000000] tabular-nums">
              {budgetConfirmed
                ? formatCurrency(q4.approved_budget_cap, currency, 0)
                : "—"}
            </div>
            <div className="mt-1 text-[12px] text-[#6E6E73]">
              {hasApprovedCap
                ? t("card5.approvedCap")
                : t("card5.softBudgetLeft")}
            </div>
          </div>

          <div className="text-right">
            <div className="font-mono text-[20px] font-semibold leading-none text-[#000000] tabular-nums">
              {formatPct(displayedGmvProgress, 1)}
            </div>
            <div className="mt-1 text-[12px] text-[#6E6E73]">
              {displayedGmvProgressLabel}
            </div>
          </div>
        </div>
      </div>

      {q4.blocked_reason ? (
        <div
          key={panelAnimKey}
          className="lx-slide-up flex flex-1 flex-col items-center justify-center rounded-2xl bg-white/80 px-5 py-6 text-center"
          style={{ animationDuration: "380ms" }}
        >
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#EAE9EE] text-[#000000]">
            <Lock className="h-4 w-4" />
          </div>
          <div className="mt-2.5 text-[13.5px] font-semibold text-[#000000]">
            {q4.blocked_reason === "BUDGET_UNCONFIRMED_OR_ZERO"
              ? isQuotaExhausted
                ? t("card5.blockedQuotaUsedTitle")
                : t("card5.blockedBudgetTitle")
              : t("card5.blockedZeroSlopeTitle")}
          </div>
          <p className="mt-1 text-[12px] leading-relaxed text-[#6E6E73]">
            {q4.blocked_reason === "BUDGET_UNCONFIRMED_OR_ZERO"
              ? isQuotaExhausted
                ? t("card5.blockedQuotaUsedBody")
                : t("card5.blockedBudgetBody")
              : t("card5.blockedZeroSlopeBody")}
          </p>
          {q4.blocked_reason === "BUDGET_UNCONFIRMED_OR_ZERO" && (
            <button
              type="button"
              onClick={onOpenBudgetPopover}
              className="mt-3.5 rounded-full bg-[#000000] px-4 py-1.5 text-[12px] font-medium text-white transition-opacity hover:opacity-85"
            >
              {isQuotaExhausted
                ? t("card5.blockedQuotaUsedCta")
                : t("card5.blockedBudgetCta")}
            </button>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="rounded-2xl bg-white/75 p-3">
            <L3BarcodeLollipopChart
              plan={q4.daily_allocation_plan}
              currency={currency}
              promoDates={promoDates}
              promoMultiplier={snapshot.audit_trace.promo_multiplier_used}
              compact
              replayTick={replayTick}
            />
          </div>

          {q4.projections_by_scenario && (
            <div className="overflow-hidden rounded-2xl bg-white/80">
              <table className="w-full border-collapse text-left text-[12px]">
                <thead>
                  <tr className="border-b border-[#EAE9EE] text-[11px] font-medium text-[#71717A]">
                    <th className="px-3 py-1.5">{t("card5.colScenario")}</th>
                    <th className="px-2 py-1.5 text-right">
                      {isL0 ? t("card5.colDetGmv") : t("card5.colGmv")}
                    </th>
                    <th className="px-3 py-1.5 text-right">{t("card5.colFee")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EAE9EE] tabular-nums">
                  {SCENARIO_ORDER.map((sk) => {
                    const proj = q4.projections_by_scenario?.[sk];
                    if (!proj) return null;
                    const isPrimary = sk === q4.primary_scenario;
                    const isActive = sk === selectedScenario;
                    return (
                      <tr
                        key={sk}
                        style={
                          isPrimary || isActive
                            ? { backgroundColor: CUSTOM.HERO_SOFT_BG }
                            : undefined
                        }
                      >
                        <td className="whitespace-nowrap px-3 py-1.5 font-medium text-[#000000]">
                          <span>{t(`enums.scenarioShort.${sk}`)}</span>
                          {isPrimary && (
                            <span
                              className="ml-1.5 rounded-full px-1.5 py-0.5 text-[10px] font-semibold text-[#000000]"
                              style={{ backgroundColor: CUSTOM.HERO }}
                            >
                              {t("card5.primaryBadge")}
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-2 py-1.5 text-right font-mono text-[#18181B]">
                          {isL0
                            ? formatCompactCurrency(proj.gmv_deterministic, currency)
                            : `${formatCompactCurrency(proj.gmv_p10, currency)}–${formatCompactCurrency(proj.gmv_p90, currency)}`}
                        </td>
                        <td className="whitespace-nowrap px-3 py-1.5 text-right font-mono font-medium text-[#000000]">
                          {isL0
                            ? formatFeeRatio(proj.fee_ratio_deterministic, 2)
                            : formatFeeRatio(proj.fee_ratio_p50, 2)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </article>
  );
}
