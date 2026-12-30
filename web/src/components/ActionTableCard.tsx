import { AlertTriangle, CheckCircle2, Info, Lock, RotateCcw } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import { CUSTOM, MOTION } from "../theme/customTokens";
import type {
  ActionCard,
  ActionType,
  DecisionSnapshot,
  MonthEndSummary,
  ScenarioKey,
  ScenarioOverrides,
} from "../types/snapshot";
import {
  formatCurrency,
  formatFeeRatio,
  formatNumber,
} from "../utils/format";
import { resolveScaleDetailMode } from "../utils/insightCopy";
import { L0SliderPanel } from "./L0SliderPanel";

interface Props {
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  latestMidMonthDate: string | null;
  overrides: ScenarioOverrides;
  connectionMode: ConnectionMode;
  selectedActionType: ActionType;
  selectedScenario?: ScenarioKey;
  platformRoiCap?: number;
  replayTick: number;
  onSelectActionType: (type: ActionType) => void;
  onApplyOverrides: (next: ScenarioOverrides) => void;
  onReviewMidMonth: (date: string) => void;
  onOpenBudgetPopover?: () => void;
}

type FilterMode = "all" | "feasible";

/**
 * Card 3 (lg:col-span-4 · Q3 Action Comparison / Month-Closed Recap).
 */
export function ActionTableCard({
  snapshot,
  monthEndSummary,
  latestMidMonthDate,
  overrides,
  connectionMode,
  selectedActionType,
  selectedScenario,
  platformRoiCap = 20,
  replayTick,
  onSelectActionType,
  onApplyOverrides,
  onReviewMidMonth,
  onOpenBudgetPopover,
}: Props) {
  const { t } = useTranslation();
  const [filter, setFilter] = useState<FilterMode>("all");

  const animKey = `${snapshot?.meta.store_alias ?? monthEndSummary?.store_alias ?? ""}|${snapshot?.meta.decision_date ?? monthEndSummary?.decision_date ?? ""}|${monthEndSummary ? "closed" : "open"}|${filter}|${replayTick}`;

  if (monthEndSummary) {
    const cur = monthEndSummary.display_currency;
    return (
      <article className="bento-card flex min-w-0 flex-col justify-between gap-4 p-5">
        <div>
          <div className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#71717A]">
            {t("closed.card3Eyebrow")}
          </div>

          <div
            key={animKey}
            className="lx-slide-up mt-4 flex flex-col items-center rounded-2xl bg-white/80 px-5 py-6 text-center"
            style={{ animationDuration: "380ms" }}
          >
            <div
              className="flex h-10 w-10 items-center justify-center rounded-full"
              style={{ backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }}
            >
              <CheckCircle2 className="h-5 w-5" />
            </div>
            <h3 className="mt-3 text-[15px] font-semibold text-[#000000]">
              {t("closed.card3Title")}
            </h3>
            <p className="mt-1.5 text-[12.5px] leading-relaxed text-[#6E6E73]">
              {t("closed.card3Body")}
            </p>

            {latestMidMonthDate && (
              <button
                type="button"
                onClick={() => onReviewMidMonth(latestMidMonthDate)}
                className="mt-4 inline-flex items-center gap-1.5 rounded-full bg-[#000000] px-4 py-1.5 text-[12px] font-medium text-white transition-opacity hover:opacity-85"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>{t("closed.card3ReviewBtn", { date: latestMidMonthDate.slice(5) })}</span>
              </button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 border-t border-[#E5E4E8] pt-3 tabular-nums">
          <div>
            <div className="text-[11.5px] text-[#71717A]">{t("closed.card3TotalSpend")}</div>
            <div className="mt-0.5 font-mono text-[18px] font-semibold text-[#000000]">
              {formatCurrency(monthEndSummary.obs_spend, cur, 0)}
            </div>
          </div>
          <div className="text-right">
            <div className="text-[11.5px] text-[#71717A]">{t("closed.card3DailyAvg")}</div>
            <div className="mt-0.5 font-mono text-[18px] font-semibold text-[#000000]">
              {formatCurrency(monthEndSummary.daily_spend_avg, cur, 0)}
            </div>
          </div>
        </div>
      </article>
    );
  }

  if (!snapshot) return null;

  const q3 = snapshot.q3_actions;
  const verdict = snapshot.q2_feasibility.verdict;
  const isL0 = snapshot.meta.is_deterministic_l0;
  const currency = snapshot.meta.display_currency;
  const budgetState = snapshot.meta.budget_state;
  const quotaExhausted =
    budgetState.budget_confirmed && budgetState.effective_search_cap === 0;
  const sqPHit = snapshot.q1_status.status_quo.p_hit;
  const activeTheta = snapshot.q2_feasibility.active_threshold_theta ?? 0.7;
  const sqSafeUnderOwnPace =
    sqPHit !== null &&
    sqPHit >= activeTheta &&
    budgetState.effective_search_cap < snapshot.q1_status.status_quo.rem_spend_plan;
  const showQuotaUsedWarning =
    !q3.status_quo_feasible &&
    quotaExhausted &&
    sqPHit !== null &&
    sqPHit >= 0.7;
  const showPaceExceedsWarning =
    !q3.status_quo_feasible &&
    !showQuotaUsedWarning &&
    !sqSafeUnderOwnPace &&
    verdict !== "INFEASIBLE";
  const showScenarioMismatchBadge = Boolean(
    selectedScenario &&
      q3.effective_scenario &&
      selectedScenario !== q3.effective_scenario,
  );

  const selected: ActionCard | null =
    q3.actions.find((a) => a.action_type === selectedActionType) ??
    q3.actions[0] ??
    null;

  const activeScenarioKey: ScenarioKey | null =
    selectedScenario ?? q3.effective_scenario ?? null;

  const resolveActionForecast = (row: ActionCard) =>
    row.feasible && activeScenarioKey
      ? (row.projections_by_scenario?.[activeScenarioKey] ?? row)
      : row;

  const selectedForecast = selected ? resolveActionForecast(selected) : null;
  const selectedHasScenarioForecast = Boolean(
    selected?.feasible &&
      activeScenarioKey &&
      selected.projections_by_scenario?.[activeScenarioKey],
  );
  const feeScenarioLabel = activeScenarioKey
    ? t(`enums.scenarioShort.${activeScenarioKey}`)
    : "";

  const visibleRows =
    filter === "feasible" ? q3.actions.filter((a) => a.feasible) : q3.actions;

  return (
    <article className="bento-card flex min-w-0 flex-col justify-between gap-4 p-5">
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#71717A]">
                {t("card3.eyebrow")}
              </span>
              {showScenarioMismatchBadge &&
                q3.effective_scenario &&
                selectedScenario && (
                  <span className="rounded-full bg-[#EAE9EE] px-2 py-0.5 text-[10.5px] font-medium text-[#52525B]">
                    {t("card3.budgetFeePreviewBadge", {
                      base: t(`enums.scenarioShort.${q3.effective_scenario}`),
                      selected: t(`enums.scenarioShort.${selectedScenario}`),
                    })}
                  </span>
                )}
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="font-mono text-[24px] font-semibold leading-none text-[#000000] tabular-nums">
                {selected?.feasible
                  ? formatCurrency(selected.recommended_rem_spend, currency, 0)
                  : "—"}
              </span>
              <span className="text-[12px] text-[#6E6E73]">{t("card3.kpiSub")}</span>
            </div>
          </div>

          <div className="flex items-center gap-3 pt-1 text-[12px]">
            {(["all", "feasible"] as const).map((fm) => (
              <button
                key={fm}
                type="button"
                onClick={() => setFilter(fm)}
                className={`u-tab ${filter === fm ? "is-active" : ""}`}
              >
                {fm === "all" ? t("card3.filterAll") : t("card3.filterFeasible")}
              </button>
            ))}
          </div>
        </div>

        {(showQuotaUsedWarning || showPaceExceedsWarning) && (
          <div
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-1.5 text-[12px]"
            style={{
              backgroundColor: CUSTOM.CAUTION_BG,
              borderColor: "#FDE68A",
              color: CUSTOM.CAUTION_INK,
            }}
          >
            <div className="flex min-w-0 flex-1 items-center gap-2">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>
                {showQuotaUsedWarning
                  ? t("card3.statusQuoQuotaUsedWarn")
                  : t("card3.statusQuoWarn")}
              </span>
            </div>
            {quotaExhausted && onOpenBudgetPopover && (
              <button
                type="button"
                onClick={onOpenBudgetPopover}
                className="shrink-0 whitespace-nowrap rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-[#92400E] transition-colors hover:bg-[#FEF3C7]"
              >
                {t("card3.setApprovedCapLink")}
              </button>
            )}
          </div>
        )}

        <div className="w-full overflow-x-auto">
          <table className="w-full min-w-[270px] border-collapse text-left">
            <thead>
              <tr className="border-b border-[#E5E4E8] text-[12px] font-medium text-[#71717A]">
                <th className="py-2 pr-2">{t("card3.colAction")}</th>
                <th className="px-2 py-2 text-right">{t("card3.colSpend")}</th>
                <th className="px-2 py-2 text-right">{t("card3.colFee")}</th>
                <th className="py-2 pl-2 text-right">{t("card3.colStatus")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E5E4E8] text-[12px]">
              {visibleRows.length === 0 ? (
                <tr>
                  <td colSpan={4} className="py-6 text-center text-[#71717A]">
                    {t("card3.emptyFiltered")}
                  </td>
                </tr>
              ) : (
                visibleRows.map((row, idx) => {
                  const isSel = selected?.action_type === row.action_type;
                  const rowForecast = resolveActionForecast(row);
                  const feeVal = isL0
                    ? rowForecast.deterministic_fee_ratio
                    : rowForecast.fee_ratio_p50;

                  const isScaleBlockedInspectable =
                    !row.feasible && row.action_type === "SCALE";
                  return (
                    <tr
                      key={`${row.action_type}-${animKey}`}
                      onClick={() => onSelectActionType(row.action_type)}
                      className={`lx-slide-up cursor-pointer transition-colors ${
                        isSel
                          ? "bg-white"
                          : isScaleBlockedInspectable
                            ? "hover:bg-white/75"
                            : "hover:bg-white/60"
                      }`}
                      style={{
                        animationDelay: `${idx * MOTION.STAGGER_ROW_MS}ms`,
                        animationDuration: "380ms",
                      }}
                    >
                      <td className="whitespace-nowrap py-3 pl-1.5 pr-2">
                        <div className="flex items-center gap-2">
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${
                              isSel ? "bg-[#000000]" : "bg-[#D3D2D4]"
                            }`}
                          />
                          <span className="font-semibold text-[#000000]">
                            {t(`enums.action.${row.action_type}`)}
                          </span>
                          {isScaleBlockedInspectable && (
                            <span
                              tabIndex={0}
                              aria-label={t("card3.scaleHurdleIconTip")}
                              className="group/info relative inline-flex cursor-help items-center outline-none"
                            >
                              <Info className="h-3 w-3 text-[#71717A]" />
                              <span
                                role="tooltip"
                                className="pointer-events-none absolute bottom-full left-0 z-30 mb-1.5 whitespace-nowrap rounded-lg bg-[#18181B] px-2.5 py-1 text-[11px] font-medium text-white opacity-0 shadow-md transition-opacity duration-75 group-hover/info:opacity-100 group-focus-visible/info:opacity-100"
                              >
                                {t("card3.scaleHurdleIconTip")}
                              </span>
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-2 py-3 text-right font-mono text-[#000000] tabular-nums">
                        {row.feasible
                          ? formatCurrency(row.recommended_rem_spend, currency, 0)
                          : "—"}
                      </td>
                      <td className="whitespace-nowrap px-2 py-3 text-right font-mono text-[#18181B] tabular-nums">
                        {row.feasible ? formatFeeRatio(feeVal, 2) : "—"}
                      </td>
                      <td className="whitespace-nowrap py-3 pl-2 pr-1.5 text-right">
                        <span
                          className="inline-flex rounded-full px-2 py-0.5 font-medium"
                          style={
                            row.feasible
                              ? { backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }
                              : { backgroundColor: "#E5E4E8", color: CUSTOM.MUTED }
                          }
                        >
                          {row.feasible ? t("card3.feasible") : t("card3.infeasible")}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="space-y-2.5">
        {selected && (
          <div
            key={`${selected.action_type}-${animKey}`}
            className="lx-detail-enter rounded-2xl bg-white/80 px-3.5 py-2.5 text-[12px]"
          >
            {selected.feasible ? (
              <div className="space-y-1 text-[#18181B] tabular-nums">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="font-mono font-medium">
                    {t("card3.detailRange", {
                      lo: formatCurrency(selected.rem_spend_lo, currency, 0),
                      hi: formatCurrency(selected.rem_spend_hi, currency, 0),
                    })}
                  </span>
                  <span className="text-[#A1A1AA]">·</span>
                  <span className="font-mono text-[#52525B]">
                    {t("card3.detailDaily", {
                      val: formatCurrency(selected.daily_spend_avg, currency, 0),
                    })}
                  </span>
                  {selected.action_type === "SCALE" &&
                    selected.req_plat_roi !== null && (
                      <>
                        <span className="text-[#A1A1AA]">·</span>
                        <span
                          className="rounded-full px-2 py-0.5 font-mono text-[11.5px] font-semibold text-[#000000]"
                          style={{ backgroundColor: CUSTOM.HERO }}
                        >
                          {t("card3.detailReqRoi", {
                            val: `${formatNumber(selected.req_plat_roi, 2)}×`,
                          })}
                        </span>
                      </>
                    )}
                </div>
                {selectedForecast && (selectedHasScenarioForecast || !isL0) && (
                  <div className="font-mono text-[11.5px] text-[#52525B]">
                    {isL0
                      ? t("card3.detailFeeDet", {
                          scenario: feeScenarioLabel,
                          val: formatFeeRatio(
                            selectedForecast.deterministic_fee_ratio,
                            2,
                          ),
                        })
                      : t("card3.detailFeeBand", {
                          lo: formatFeeRatio(selectedForecast.fee_ratio_p10, 2),
                          hi: formatFeeRatio(selectedForecast.fee_ratio_p90, 2),
                        })}
                  </div>
                )}
              </div>
            ) : selected.action_type === "SCALE" ? (
              (() => {
                const scaleMode = resolveScaleDetailMode(snapshot, selected);
                if (scaleMode === "UNLOCK_BUDGET") {
                  return (
                    <div className="space-y-2 text-[#18181B]">
                      <div className="text-[12px] leading-relaxed text-[#52525B]">
                        {t("card3.scaleUnlockPrompt")}
                      </div>
                      {onOpenBudgetPopover && (
                        <button
                          type="button"
                          onClick={onOpenBudgetPopover}
                          className="rounded-full bg-[#000000] px-3 py-1 text-[11.5px] font-medium text-white transition-opacity hover:opacity-85"
                        >
                          {t("card3.scaleUnlockCta")}
                        </button>
                      )}
                    </div>
                  );
                }
                if (scaleMode === "HURDLE_REACHABLE") {
                  const hurdles = (selected.scale_hurdles ?? []).filter(
                    (h) => !h.exceeds_roi_cap,
                  );
                  const h12 = hurdles.find(
                    (h) => Math.abs(h.pace_multiplier - 1.2) < 0.05,
                  );
                  const h15 = hurdles.find(
                    (h) => Math.abs(h.pace_multiplier - 1.5) < 0.05,
                  );
                  const line1 =
                    h12 && h15
                      ? t("card3.scaleHurdleReachableLine1", {
                          d12: formatCurrency(h12.daily_spend_avg, currency, 0),
                          r12: formatNumber(h12.req_plat_roi, 2),
                          d15: formatCurrency(h15.daily_spend_avg, currency, 0),
                          r15: formatNumber(h15.req_plat_roi, 2),
                        })
                      : t("card3.scaleHurdleReachableSingle", {
                          d: formatCurrency(hurdles[0].daily_spend_avg, currency, 0),
                          mult: formatNumber(hurdles[0].pace_multiplier, 1),
                          r: formatNumber(hurdles[0].req_plat_roi, 2),
                        });
                  return (
                    <div className="space-y-1.5 leading-relaxed text-[#18181B]">
                      <div className="text-[12px] font-medium tabular-nums">
                        {line1}
                      </div>
                      <div className="text-[11.5px] text-[#52525B]">
                        {t("card3.scaleHurdleReachableLine2")}
                      </div>
                    </div>
                  );
                }
                if (scaleMode === "HURDLE_OVER_CAP") {
                  return (
                    <div className="space-y-1.5 leading-relaxed text-[#18181B]">
                      <div className="text-[12px] font-medium tabular-nums">
                        {t("card3.scaleHurdleOverCapLine1", {
                          cap: formatNumber(platformRoiCap, 0),
                        })}
                      </div>
                      <div className="text-[11.5px] text-[#52525B]">
                        {t("card3.scaleHurdleOverCapLine2")}
                      </div>
                    </div>
                  );
                }
                return <div className="text-[#6E6E73]">{t("card3.detailBlocked")}</div>;
              })()
            ) : (
              <div className="text-[#6E6E73]">{t("card3.detailBlocked")}</div>
            )}

            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {selected.friction_flags.length > 0 ? (
                selected.friction_flags.map((flag) => {
                  const isLocked =
                    flag === "SCALE_LOCKED_UNCONFIRMED_BUDGET" ||
                    flag === "EXCEEDS_SEARCH_CAP" ||
                    flag === "SCALE_BLOCKED_ZERO_SLOPE";
                  const isInfo = flag === "LOW_SPEND_NO_ROI_GUARDRAIL";
                  const Icon = isLocked ? Lock : isInfo ? Info : AlertTriangle;

                  return (
                    <span
                      key={flag}
                      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-medium"
                      style={
                        isLocked
                          ? { backgroundColor: "#EAE9EE", color: "#18181B" }
                          : isInfo
                            ? { backgroundColor: "#F2FCE2", color: CUSTOM.OK_INK }
                            : { backgroundColor: CUSTOM.CAUTION_BG, color: CUSTOM.CAUTION_INK }
                      }
                    >
                      <Icon className="h-3 w-3 shrink-0" />
                      <span>{t(`enums.friction.${flag}`)}</span>
                    </span>
                  );
                })
              ) : (
                <span className="text-[11.5px] text-[#71717A]">
                  {t("card3.detailNoFriction")}
                </span>
              )}
            </div>
          </div>
        )}

        {isL0 && (
          <L0SliderPanel
            snapshot={snapshot}
            overrides={overrides}
            connectionMode={connectionMode}
            onApply={onApplyOverrides}
          />
        )}
      </div>
    </article>
  );
}
