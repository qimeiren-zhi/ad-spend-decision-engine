import { RotateCw } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type { FeeRatioValue } from "../types/snapshot";
import { formatFeeRatio, formatNumber, formatPct } from "../utils/format";
import { F9BridgeWaterfallChart } from "./charts/F9BridgeWaterfallChart";

export interface DualCaliberBridgeData {
  obs_plat_roi: number | null;
  obs_kappa: number | null;
  obs_fee_ratio: FeeRatioValue | null;
  recent_subsidy_factor_s: number | null;
  recent_attr_share_a: number | null;
  paired_coverage_days: number;
  obs_total_days: number;
}

interface Props {
  bridge: DualCaliberBridgeData;
  replayTick: number;
}

/**
 * Card 4 (lg:col-span-4 · Q1 Dual-Caliber Bridge).
 * Works seamlessly for both mid-month DecisionSnapshot and full-month MonthEndSummary.
 */
export function DualCaliberBridgeCard({ bridge, replayTick }: Props) {
  const { t } = useTranslation();
  const [localReplay, setLocalReplay] = useState(0);

  const platRoi = bridge.obs_plat_roi;
  const hasPairedRoi = platRoi !== null && Number.isFinite(platRoi) && platRoi > 0;
  const obsFee = typeof bridge.obs_fee_ratio === "number" ? bridge.obs_fee_ratio : null;
  const displayKappa =
    hasPairedRoi && bridge.obs_kappa !== null
      ? `${formatNumber(bridge.obs_kappa, 2)}×`
      : "—";
  const netGapPp =
    hasPairedRoi && obsFee !== null
      ? (obsFee - 1 / platRoi) * 100
      : null;
  const isPartial = bridge.paired_coverage_days < bridge.obs_total_days;

  return (
    <article className="bento-card flex min-w-0 flex-col justify-between gap-3 p-5">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#71717A]">
            {t("card4.eyebrow")}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <span className="font-mono text-[24px] font-semibold leading-none text-[#000000] tabular-nums">
              {t("card4.bridgeLabel")} {displayKappa}
            </span>
            {netGapPp !== null && (
              <span
                className="rounded-full px-2 py-0.5 font-mono text-[12px] font-semibold text-[#000000] tabular-nums"
                style={{ backgroundColor: CUSTOM.HERO }}
              >
                {t("card4.netGapBadge", {
                  gap: `${netGapPp >= 0 ? "+" : ""}${netGapPp.toFixed(2)}pp`,
                })}
              </span>
            )}
          </div>
          <div className="mt-1 text-[12px] text-[#6E6E73] tabular-nums">
            {t("card4.subtitle", {
              roi: hasPairedRoi ? `${formatNumber(platRoi, 2)}×` : "—",
              fee: formatFeeRatio(bridge.obs_fee_ratio, 2),
            })}
          </div>
        </div>

        <button
          type="button"
          onClick={() => setLocalReplay((n) => n + 1)}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
          title={t("card4.replayTitle")}
          aria-label={t("card4.replayTitle")}
        >
          <RotateCw className="h-3.5 w-3.5" />
        </button>
      </div>

      {hasPairedRoi ? (
        <F9BridgeWaterfallChart
          obsPlatRoi={bridge.obs_plat_roi}
          obsFeeRatio={bridge.obs_fee_ratio}
          replayTick={replayTick + localReplay}
        />
      ) : (
        <div className="flex h-[182px] items-center justify-center rounded-2xl bg-white/60 px-4 text-center text-[12px] text-[#71717A]">
          {t("card4.noData")}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-[#E5E4E8] pt-2.5 text-[12px] tabular-nums">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[#52525B]">
          <span>
            {t("card4.footerSubsidy", {
              val: formatNumber(bridge.recent_subsidy_factor_s, 3),
            })}
          </span>
          <span className="text-[#A1A1AA]">·</span>
          <span>
            {t("card4.footerAttr", {
              val: formatPct(bridge.recent_attr_share_a, 1),
            })}
          </span>
        </div>

        <span
          title={isPartial ? t("card4.matchedPartialTip") : undefined}
          className={`rounded-full px-2 py-0.5 font-mono text-[11.5px] font-medium ${
            isPartial ? "cursor-help" : ""
          }`}
          style={
            isPartial
              ? { backgroundColor: CUSTOM.CAUTION_BG, color: CUSTOM.CAUTION_INK }
              : { color: CUSTOM.MUTED }
          }
        >
          {t("card4.footerMatched", {
            paired: bridge.paired_coverage_days,
            total: bridge.obs_total_days,
          })}
        </span>
      </div>
    </article>
  );
}
