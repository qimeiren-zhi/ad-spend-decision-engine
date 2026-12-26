import { ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type { DecisionSnapshot, RawCanonicalTable } from "../types/snapshot";
import { formatCurrency, formatFeeRatio, formatNumber, formatPct } from "../utils/format";
import { F3HairlineAreaChart } from "./charts/F3HairlineAreaChart";
import { F9RungWaterfallChart } from "./charts/F9RungWaterfallChart";
import { StatusQuoRangeChart } from "./charts/StatusQuoRangeChart";

interface Props {
  snapshot: DecisionSnapshot;
  table: RawCanonicalTable | null;
}

/**
 * Q1: Current Pace & Dual-Caliber Bridge (operator-first plain language).
 * SSOT Red Line: Pure verbatim reads from snapshot.q1_status and snapshot.meta.
 */
export function Q1Status({ snapshot, table }: Props) {
  const { t } = useTranslation();
  const q1 = snapshot.q1_status;
  const currency = snapshot.meta.display_currency;
  const isL0 = snapshot.meta.is_deterministic_l0;
  const isPartialCoverage = q1.paired_coverage_days < q1.obs_total_days;

  return (
    <section className="space-y-4">
      {/* Main white card */}
      <div className="ledgerix-card p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <span className="ledgerix-micro-label">{t("q1.stepLabel")}</span>
            <h2 className="mt-1 text-[22px] font-medium tracking-[-0.02em] text-[#000000]">
              {t("q1.title")}
            </h2>
            <p className="mt-0.5 text-[13px] text-[#6E6E73]">{t("q1.subtitle")}</p>
          </div>
          <span
            className="rounded-full border px-2.5 py-1 text-[11px] font-medium tabular-nums"
            style={
              isPartialCoverage
                ? {
                    backgroundColor: CUSTOM.CAUTION_BG,
                    borderColor: CUSTOM.CAUTION_BORDER,
                    color: CUSTOM.CAUTION_INK,
                  }
                : {
                    backgroundColor: CUSTOM.SURFACE_ALT,
                    borderColor: CUSTOM.HAIRLINE,
                    color: CUSTOM.INK_SUB,
                  }
            }
          >
            {isPartialCoverage
              ? t("q1.partialCoverageBadge", {
                  paired: q1.paired_coverage_days,
                  total: q1.obs_total_days,
                })
              : t("q1.pairedCoverage", {
                  paired: q1.paired_coverage_days,
                  total: q1.obs_total_days,
                })}
          </span>
        </div>

        {/* 4 Hero KPI figures — airy Regular/Medium Urbanist */}
        <div className="mt-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
          <div className="rounded-2xl bg-[#F5F5F7] p-4">
            <div className="ledgerix-micro-label">{t("q1.obsFeeRatio")}</div>
            <div className="mt-1.5 text-[32px] font-medium leading-none tracking-[-0.02em] text-[#000000] tabular-nums">
              {formatFeeRatio(q1.obs_fee_ratio)}
            </div>
          </div>
          <div className="rounded-2xl bg-[#F5F5F7] p-4">
            <div className="ledgerix-micro-label">{t("q1.targetFeeRatio")}</div>
            <div className="mt-1.5 text-[32px] font-medium leading-none tracking-[-0.02em] text-[#3A3A3C] tabular-nums">
              {formatFeeRatio(q1.target_fee_ratio)}
            </div>
          </div>
          <div className="rounded-2xl bg-[#F5F5F7] p-4">
            <div className="ledgerix-micro-label">{t("q1.obsSpend")}</div>
            <div className="mt-1.5 text-[24px] font-medium leading-tight tracking-[-0.02em] text-[#000000] tabular-nums">
              {formatCurrency(q1.obs_spend, currency, 0)}
            </div>
          </div>
          <div className="rounded-2xl bg-[#F5F5F7] p-4">
            <div className="ledgerix-micro-label">{t("q1.obsGmv")}</div>
            <div className="mt-1.5 text-[24px] font-medium leading-tight tracking-[-0.02em] text-[#000000] tabular-nums">
              {formatCurrency(q1.obs_gmv, currency, 0)}
            </div>
          </div>
        </div>

        {/* Dual-Caliber Bridge Strip (plain operator language!) */}
        <div className="mt-5 rounded-2xl border border-[#EAE9EC] bg-[#FAFAFB] px-4 py-3.5">
          <div className="ledgerix-micro-label mb-2.5">{t("q1.bridgeTitle")}</div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-[11px] text-[#71717A]">{t("q1.bridgePlatRoi")}</div>
              <div className="text-[20px] font-medium tracking-[-0.02em] text-[#000000] tabular-nums">
                {q1.obs_plat_roi !== null ? `${formatNumber(q1.obs_plat_roi, 2)}×` : "—"}
              </div>
            </div>
            <ArrowRight className="hidden h-4 w-4 text-[#A1A1AA] sm:block" />
            <div>
              <div className="text-[11px] text-[#71717A]">{t("q1.bridgeSubsidy")}</div>
              <div className="text-[18px] font-medium tracking-[-0.01em] text-[#000000] tabular-nums">
                {formatNumber(q1.recent_subsidy_factor_s, 3)}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-[#71717A]">{t("q1.bridgeAttr")}</div>
              <div className="text-[18px] font-medium tracking-[-0.01em] text-[#000000] tabular-nums">
                {formatPct(q1.recent_attr_share_a, 1)}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-[#71717A]">{t("q1.bridgeKappa")}</div>
              <div className="text-[18px] font-medium tracking-[-0.01em] text-[#000000] tabular-nums">
                {formatNumber(q1.obs_kappa, 2)}×
              </div>
            </div>
            <ArrowRight className="hidden h-4 w-4 text-[#A1A1AA] sm:block" />
            <div
              className="rounded-xl px-3.5 py-2"
              style={{ backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }}
            >
              <div className="text-[10.5px] font-semibold uppercase tracking-[0.05em]">
                {t("q1.bridgeCompanyFee")}
              </div>
              <div className="text-[20px] font-semibold leading-tight tabular-nums">
                {formatFeeRatio(q1.obs_fee_ratio)}
              </div>
            </div>
          </div>
        </div>

        {/* Status-Quo Range + Waterfall */}
        <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div className="flex flex-col justify-between gap-4 rounded-2xl border border-[#EAE9EC] p-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-[14px] font-semibold text-[#000000]">
                  {t("q1.projectionTitle")}
                </div>
                <div className="mt-0.5 text-[12px] text-[#6E6E73]">
                  {t("q1.remSpendPlan")}:{" "}
                  <span className="font-medium text-[#000000] tabular-nums">
                    {formatCurrency(q1.status_quo.rem_spend_plan, currency, 0)}
                  </span>
                </div>
              </div>
              <div className="text-right">
                <div className="ledgerix-micro-label">{t("q1.hitProb")}</div>
                <div className="mt-0.5 text-[22px] font-medium text-[#000000] tabular-nums">
                  {isL0 ? t("q1.noProbInterval") : formatPct(q1.status_quo.p_hit, 1)}
                </div>
              </div>
            </div>

            <StatusQuoRangeChart
              statusQuo={q1.status_quo}
              targetFeeRatio={q1.target_fee_ratio}
              isL0={isL0}
            />
          </div>

          <div className="rounded-2xl border border-[#EAE9EC] p-4">
            <F9RungWaterfallChart snapshot={snapshot} />
          </div>
        </div>
      </div>

      {/* Insight GMV Area Trend Card */}
      {table && (
        <div className="ledgerix-insight-card p-5">
          <div className="mb-2 flex items-center justify-between gap-2">
            <div>
              <span className="ledgerix-micro-label">{t("q1.insightHeading")}</span>
              <div className="mt-0.5 text-[12px] text-[#3A3A3C]">
                {t("q1.gmvTrendSubtitle", { date: snapshot.meta.decision_date })}
              </div>
            </div>
          </div>
          <F3HairlineAreaChart
            rows={table.rows}
            decisionDate={snapshot.meta.decision_date}
            localCurrency={snapshot.meta.local_currency}
          />
        </div>
      )}
    </section>
  );
}
