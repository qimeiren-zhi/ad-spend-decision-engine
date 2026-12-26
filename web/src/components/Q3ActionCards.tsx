import { AlertTriangle, CheckCircle2, PauseCircle, TrendingDown, TrendingUp } from "lucide-react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type { ActionCard, ActionType, DecisionSnapshot } from "../types/snapshot";
import { formatCurrency, formatFeeRatio, formatNumber, formatPct } from "../utils/format";

interface Props {
  snapshot: DecisionSnapshot;
  compact?: boolean;
}

const ACTION_ICONS: Record<ActionType, typeof PauseCircle> = {
  STOP: PauseCircle,
  THROTTLE: TrendingDown,
  SCALE: TrendingUp,
};

function ActionOptionCard({
  card,
  currency,
  isL0,
  compact,
}: {
  card: ActionCard;
  currency: string;
  isL0: boolean;
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const Icon = ACTION_ICONS[card.action_type];
  const feasible = card.feasible;
  const isScale = card.action_type === "SCALE";

  return (
    <div
      className="flex flex-col justify-between rounded-2xl border p-4 transition-colors"
      style={{
        borderColor: feasible ? CUSTOM.INK : CUSTOM.HAIRLINE,
        backgroundColor: feasible ? CUSTOM.CARD : "#FAFAFB",
      }}
    >
      <div>
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <div
              className="flex h-8 w-8 items-center justify-center rounded-xl"
              style={
                feasible
                  ? { backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }
                  : { backgroundColor: CUSTOM.SURFACE_ALT, color: CUSTOM.MUTED }
              }
            >
              <Icon className="h-4 w-4" />
            </div>
            <div>
              <div className="text-[14px] font-semibold text-[#000000]">
                {t(`enums.action.${card.action_type}`)}
              </div>
              {!compact && (
                <div className="text-[11px] text-[#6E6E73]">
                  {t(`enums.actionSubtitle.${card.action_type}`)}
                </div>
              )}
            </div>
          </div>
          <span
            className="shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-semibold"
            style={
              feasible
                ? { backgroundColor: CUSTOM.OK_BG, color: CUSTOM.OK_INK }
                : { backgroundColor: CUSTOM.SURFACE_ALT, color: CUSTOM.MUTED }
            }
          >
            {feasible ? t("q3.feasible") : t("q3.infeasible")}
          </span>
        </div>

        {/* Key Numbers */}
        {feasible ? (
          <div className="mt-4 space-y-2.5 text-[12px]">
            <div>
              <div className="ledgerix-micro-label">{t("q3.recommendedSpend")}</div>
              <div className="mt-0.5 text-[24px] font-medium leading-tight tracking-[-0.02em] text-[#000000] tabular-nums">
                {formatCurrency(card.recommended_rem_spend, currency, 0)}
              </div>
              <div className="text-[11px] text-[#6E6E73] tabular-nums">
                {t("q3.spendRange")}: {formatCurrency(card.rem_spend_lo, currency, 0)} –{" "}
                {formatCurrency(card.rem_spend_hi, currency, 0)}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 border-t border-[#EAE9EC] pt-2.5">
              <div>
                <div className="text-[10.5px] text-[#71717A]">{t("q3.dailyAvg")}</div>
                <div className="font-medium text-[#000000] tabular-nums">
                  {formatCurrency(card.daily_spend_avg, currency, 0)}
                </div>
              </div>
              <div>
                <div className="text-[10.5px] text-[#71717A]">{t("q3.hitProb")}</div>
                <div className="font-medium text-[#000000] tabular-nums">
                  {isL0 ? "—" : formatPct(card.p_hit, 1)}
                </div>
              </div>
            </div>

            <div className="border-t border-[#EAE9EC] pt-2.5">
              <div className="text-[10.5px] text-[#71717A]">
                {isL0 ? t("q3.deterministicFee") : t("q3.projectedFee")}
              </div>
              <div className="font-medium text-[#000000] tabular-nums">
                {isL0
                  ? formatFeeRatio(card.deterministic_fee_ratio)
                  : `${formatFeeRatio(card.fee_ratio_p10)} · ${formatFeeRatio(card.fee_ratio_p50)} · ${formatFeeRatio(card.fee_ratio_p90)}`}
              </div>
            </div>

            {/* Required Platform ROI — STRICTLY on SCALE only! */}
            {isScale && (
              <div
                className="rounded-xl px-3 py-2"
                style={{ backgroundColor: CUSTOM.HERO_SOFT_BG }}
              >
                <div className="text-[10.5px] font-semibold uppercase tracking-[0.05em] text-[#3F6212]">
                  {t("q3.reqPlatRoi")}
                </div>
                <div className="text-[16px] font-semibold text-[#000000] tabular-nums">
                  {card.req_plat_roi !== null ? `${formatNumber(card.req_plat_roi, 2)}×` : "—"}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="mt-4 rounded-xl bg-[#EFEFF2]/70 px-3 py-4 text-center text-[12px] text-[#6E6E73]">
            {t("q3.noOption")}
          </div>
        )}
      </div>

      {/* Friction Flags */}
      <div className="mt-3 flex flex-wrap gap-1.5 border-t border-[#F2F2F4] pt-2.5">
        {card.friction_flags.length > 0 ? (
          card.friction_flags.map((flag) => (
            <span
              key={flag}
              className="rounded-full border px-2 py-0.5 text-[10.5px] font-medium"
              style={{
                backgroundColor: CUSTOM.CAUTION_BG,
                borderColor: "#FDE68A",
                color: CUSTOM.CAUTION_INK,
              }}
            >
              {t(`enums.friction.${flag}`)}
            </span>
          ))
        ) : (
          <span className="text-[11px] text-[#71717A]">{t("q3.noneFriction")}</span>
        )}
      </div>
    </div>
  );
}

/**
 * Q3: Action Options (Pause Ads / Throttle Spend / Scale Spend).
 * - Shows prominent amber action callout when status_quo_feasible === false && verdict !== "INFEASIBLE".
 * - Shows req_plat_roi STRICTLY on SCALE only.
 */
export function Q3ActionCards({ snapshot, compact = false }: Props) {
  const { t } = useTranslation();
  const q3 = snapshot.q3_actions;
  const verdict = snapshot.q2_feasibility.verdict;
  const currency = snapshot.meta.display_currency;
  const isL0 = snapshot.meta.is_deterministic_l0;
  const needsInterventionCallout = !q3.status_quo_feasible && verdict !== "INFEASIBLE";

  return (
    <section className="ledgerix-card p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="ledgerix-micro-label">{t("q3.stepLabel")}</span>
          <h2 className="mt-1 text-[20px] font-medium tracking-[-0.02em] text-[#000000]">
            {t("q3.title")}
          </h2>
        </div>
        {q3.effective_scenario && (
          <span className="rounded-full bg-[#EFEFF2] px-2.5 py-1 text-[11px] font-medium text-[#3A3A3C]">
            {t("q3.effectiveScenario")}: {t(`enums.scenarioShort.${q3.effective_scenario}`)}
          </span>
        )}
      </div>

      {/* Prominent amber action callout when status quo misses target while month is still salvageable */}
      {needsInterventionCallout && (
        <div
          className="mt-4 flex items-start gap-2.5 rounded-2xl border px-4 py-3"
          style={{
            backgroundColor: CUSTOM.CAUTION_BG,
            borderColor: CUSTOM.CAUTION_BORDER,
            color: CUSTOM.CAUTION_INK,
          }}
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div className="text-[12.5px]">
            <div className="font-semibold">{t("q3.statusQuoWarnTitle")}</div>
            <div className="mt-0.5 text-[12px] opacity-90">{t("q3.statusQuoWarnBody")}</div>
          </div>
        </div>
      )}

      {q3.status_quo_feasible && (
        <div
          className="mt-4 flex items-center gap-2 rounded-2xl border px-4 py-2.5 text-[12.5px] font-medium"
          style={{
            backgroundColor: CUSTOM.OK_BG,
            borderColor: CUSTOM.OK_BORDER,
            color: CUSTOM.OK_INK,
          }}
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{t("q3.statusQuoOk")}</span>
        </div>
      )}

      <div className={`mt-4 grid grid-cols-1 gap-3.5 ${compact ? "md:grid-cols-3" : "lg:grid-cols-3"}`}>
        {q3.actions.map((card) => (
          <ActionOptionCard
            key={card.action_type}
            card={card}
            currency={currency}
            isL0={isL0}
            compact={compact}
          />
        ))}
      </div>
    </section>
  );
}
