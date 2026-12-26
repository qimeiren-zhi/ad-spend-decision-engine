import { ChevronDown, ChevronUp, Lock, TrendingUp } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type { DecisionSnapshot, ScenarioKey } from "../types/snapshot";
import { formatCurrency, formatFeeRatio, formatPct } from "../utils/format";
import { L3BarcodeLollipopChart } from "./charts/L3BarcodeLollipopChart";

interface Props {
  snapshot: DecisionSnapshot;
  compact?: boolean;
}

const SCENARIO_ORDER: ScenarioKey[] = ["lo", "mid", "hi"];

/**
 * Q4: Switch to GMV Growth — Daily Budget Allocation Plan (L3 Barcode Lollipop)
 * and 3-scenario GMV projections, with clean gate CTA when blocked.
 */
export function Q4Pivot({ snapshot, compact = false }: Props) {
  const { t } = useTranslation();
  const q4 = snapshot.q4_pivot;
  const currency = snapshot.meta.display_currency;
  const isL0 = snapshot.meta.is_deterministic_l0;
  const autoOpen = q4.trigger_mode === "AUTO_INFEASIBLE" || q4.triggered;
  const [manualOpen, setManualOpen] = useState<boolean>(autoOpen);

  const isExpanded = autoOpen || manualOpen || compact;

  return (
    <section className="ledgerix-card p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="ledgerix-micro-label">{t("q4.stepLabel")}</span>
            {q4.trigger_mode === "AUTO_INFEASIBLE" && (
              <span
                className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.04em]"
                style={{ backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }}
              >
                {t("q4.autoExpandedBadge")}
              </span>
            )}
          </div>
          <h2 className="mt-1 text-[20px] font-medium tracking-[-0.02em] text-[#000000]">
            {t("q4.title")}
          </h2>
          {q4.trigger_mode === "OPTIONAL_IF_ABANDON_RATIO" && (
            <p className="mt-0.5 text-[12px] text-[#6E6E73]">{t("q4.optionalHint")}</p>
          )}
        </div>

        {!autoOpen && !compact && (
          <button
            type="button"
            onClick={() => setManualOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-full border border-[#EAE9EC] bg-[#F5F5F7] px-3.5 py-1.5 text-[12px] font-medium text-[#000000] transition-colors hover:bg-[#EFEFF2]"
          >
            <TrendingUp className="h-3.5 w-3.5" />
            <span>{isExpanded ? t("q4.collapse") : t("q4.expand")}</span>
            {isExpanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        )}
      </div>

      {/* Blocked State Gate CTA */}
      {isExpanded && q4.blocked_reason && (
        <div
          className="mt-4 flex items-start gap-3 rounded-2xl border p-4"
          style={{
            backgroundColor: CUSTOM.SURFACE_ALT,
            borderColor: CUSTOM.HAIRLINE,
            color: CUSTOM.INK_SUB,
          }}
        >
          <Lock className="mt-0.5 h-4 w-4 shrink-0 text-[#000000]" />
          <div>
            <div className="text-[13px] font-semibold text-[#000000]">
              {q4.blocked_reason === "BUDGET_UNCONFIRMED_OR_ZERO"
                ? t("q4.blockedBudgetTitle")
                : t("q4.blockedZeroSlopeTitle")}
            </div>
            <p className="mt-0.5 text-[12px] text-[#6E6E73]">
              {q4.blocked_reason === "BUDGET_UNCONFIRMED_OR_ZERO"
                ? t("q4.blockedBudgetBody")
                : t("q4.blockedZeroSlopeBody")}
            </p>
          </div>
        </div>
      )}

      {/* Active Plan */}
      {isExpanded && !q4.blocked_reason && (
        <div className="mt-4 space-y-4">
          {/* Summary KPI pair */}
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-2xl bg-[#F5F5F7] p-3.5">
              <div className="ledgerix-micro-label">{t("q4.approvedCap")}</div>
              <div className="mt-1 text-[22px] font-medium text-[#000000] tabular-nums">
                {formatCurrency(q4.approved_budget_cap, currency, 0)}
              </div>
            </div>
            <div className="rounded-2xl bg-[#F5F5F7] p-3.5">
              <div className="ledgerix-micro-label">{t("q4.targetGmvProgress")}</div>
              <div className="mt-1 text-[22px] font-medium text-[#000000] tabular-nums">
                {formatPct(q4.target_gmv_progress_mid, 1)}
              </div>
            </div>
          </div>

          {/* L3 Barcode Lollipop Chart */}
          <div className="rounded-2xl border border-[#EAE9EC] p-4">
            <L3BarcodeLollipopChart
              plan={q4.daily_allocation_plan}
              currency={currency}
              compact={compact}
            />
          </div>

          {/* 3-Scenario Projections Table */}
          {q4.projections_by_scenario && (
            <div className="overflow-hidden rounded-2xl border border-[#EAE9EC]">
              <table className="w-full text-left text-[12px]">
                <thead className="bg-[#F5F5F7] text-[10px] font-semibold uppercase tracking-[0.06em] text-[#71717A]">
                  <tr>
                    <th className="px-3.5 py-2">{t("q4.colScenario")}</th>
                    <th className="px-3.5 py-2 text-right">
                      {isL0 ? t("q4.colDetGmv") : t("q4.colGmv")}
                    </th>
                    <th className="px-3.5 py-2 text-right">
                      {isL0 ? t("q4.colDetFee") : t("q4.colFeeRatio")}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EAE9EC] tabular-nums">
                  {SCENARIO_ORDER.map((sk) => {
                    const proj = q4.projections_by_scenario?.[sk];
                    if (!proj) return null;
                    const isPrimary = q4.primary_scenario === sk;
                    return (
                      <tr
                        key={sk}
                        style={isPrimary ? { backgroundColor: CUSTOM.HERO_SOFT_BG } : undefined}
                      >
                        <td className="px-3.5 py-2.5 font-medium text-[#000000]">
                          <span>{t(`enums.scenarioShort.${sk}`)}</span>
                          {isPrimary && (
                            <span
                              className="ml-1.5 rounded-full px-1.5 py-0.5 text-[9.5px] font-semibold"
                              style={{ backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }}
                            >
                              {t("q4.primaryBadge")}
                            </span>
                          )}
                        </td>
                        <td className="px-3.5 py-2.5 text-right text-[#000000]">
                          {isL0
                            ? formatCurrency(proj.gmv_deterministic, currency, 0)
                            : `${formatCurrency(proj.gmv_p10, currency, 0)} – ${formatCurrency(proj.gmv_p90, currency, 0)}`}
                        </td>
                        <td className="px-3.5 py-2.5 text-right font-medium text-[#000000]">
                          {isL0
                            ? formatFeeRatio(proj.fee_ratio_deterministic)
                            : formatFeeRatio(proj.fee_ratio_p50)}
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
    </section>
  );
}
