import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import { CUSTOM } from "../theme/customTokens";
import type { DecisionSnapshot, ScenarioKey, ScenarioOverrides, VerdictType } from "../types/snapshot";
import { formatCurrency, formatNumber, formatPct } from "../utils/format";
import { L0SliderPanel } from "./L0SliderPanel";

interface Props {
  snapshot: DecisionSnapshot;
  overrides: ScenarioOverrides;
  connectionMode: ConnectionMode;
  onApplyOverrides: (next: ScenarioOverrides) => void;
}

const SCENARIOS: ScenarioKey[] = ["lo", "mid", "hi"];

export function verdictStyles(verdict: VerdictType) {
  if (verdict === "FEASIBLE") {
    return {
      bg: CUSTOM.HERO,
      border: CUSTOM.INK,
      ink: CUSTOM.INK,
      softBg: CUSTOM.OK_BG,
      softInk: CUSTOM.OK_INK,
      Icon: CheckCircle2,
    };
  }
  if (verdict === "BORDERLINE") {
    return {
      bg: CUSTOM.CAUTION_BG,
      border: CUSTOM.CAUTION_BORDER,
      ink: CUSTOM.CAUTION_INK,
      softBg: CUSTOM.CAUTION_BG,
      softInk: CUSTOM.CAUTION_INK,
      Icon: AlertTriangle,
    };
  }
  return {
    bg: CUSTOM.ALERT_BG,
    border: CUSTOM.ALERT_BORDER,
    ink: CUSTOM.ALERT_INK,
    softBg: CUSTOM.ALERT_BG,
    softInk: CUSTOM.ALERT_INK,
    Icon: XCircle,
  };
}

/**
 * Q2: Feasibility Verdict ("Can We Hit Target?").
 * ZERO academic jargon — no Master Inequality, no Regime A/B/C1/C2 letters.
 */
export function Q2Verdict({ snapshot, overrides, connectionMode, onApplyOverrides }: Props) {
  const { t } = useTranslation();
  const q2 = snapshot.q2_feasibility;
  const isL0 = snapshot.meta.is_deterministic_l0;
  const fx = snapshot.meta.fx_calibration;
  const currency = snapshot.meta.display_currency;
  const vs = verdictStyles(q2.verdict);
  const VerdictIcon = vs.Icon;

  return (
    <section className="ledgerix-card p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <span className="ledgerix-micro-label">{t("q2.stepLabel")}</span>
          <h2 className="mt-1 text-[22px] font-medium tracking-[-0.02em] text-[#000000]">
            {t("q2.title")}
          </h2>
          <p className="mt-1.5 text-[13.5px] leading-relaxed text-[#3A3A3C]">
            {t(`enums.q2Reason.${q2.reason_code}`)}
          </p>
        </div>

        {/* High-contrast verdict pill */}
        <div
          className="inline-flex items-center gap-2 rounded-full border px-4 py-2 text-[14px] font-semibold"
          style={{
            backgroundColor: vs.bg,
            borderColor: vs.border,
            color: vs.ink,
          }}
        >
          <VerdictIcon className="h-4 w-4" />
          <span>{t(`enums.verdict.${q2.verdict}`)}</span>
        </div>
      </div>

      {/* FX Fallback Notice */}
      {fx.fallback_warning && (
        <div
          className="mt-4 flex items-start gap-2 rounded-2xl border px-3.5 py-2.5 text-[12px]"
          style={{
            backgroundColor: CUSTOM.CAUTION_BG,
            borderColor: CUSTOM.CAUTION_BORDER,
            color: CUSTOM.CAUTION_INK,
          }}
        >
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <span className="font-semibold">{t("q2.fxWarningTitle")}: </span>
            {t("q2.fxWarningBody", { method: t(`enums.fxMethod.${fx.method}`) })}
          </div>
        </div>
      )}

      {/* Key Verdict Stats Row */}
      <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-2xl bg-[#F5F5F7] p-3.5">
          <div className="ledgerix-micro-label">{t("q2.activeThreshold")}</div>
          <div className="mt-1 text-[22px] font-medium text-[#000000] tabular-nums">
            {formatPct(q2.active_threshold_theta, 0)}
          </div>
        </div>
        <div className="rounded-2xl bg-[#F5F5F7] p-3.5">
          <div className="ledgerix-micro-label">{t("q2.pHitSoftBase")}</div>
          <div className="mt-1 text-[22px] font-medium text-[#000000] tabular-nums">
            {isL0 ? "—" : formatPct(q2.p_hit_soft_base, 1)}
          </div>
        </div>
        <div className="rounded-2xl bg-[#F5F5F7] p-3.5">
          <div className="ledgerix-micro-label">{t("q2.stopHeadroom")}</div>
          <div className="mt-1 text-[22px] font-medium text-[#000000] tabular-nums">
            {formatCurrency(q2.stop_headroom_delta0_mid, currency, 0)}
          </div>
        </div>
        <div className="rounded-2xl bg-[#F5F5F7] p-3.5">
          <div className="ledgerix-micro-label">{t("q2.guardrailCap")}</div>
          <div className="mt-1 text-[22px] font-medium text-[#000000] tabular-nums">
            {q2.guardrail.roi_guard_cap !== null
              ? `${formatNumber(q2.guardrail.roi_guard_cap, 2)}×`
              : "—"}
          </div>
        </div>
      </div>

      {/* 3-Scenario Probability Bars (L1/L2) OR L0 Intersection Card */}
      {!isL0 && q2.p_hit_all_by_scenario ? (
        <div className="mt-5">
          <div className="ledgerix-micro-label mb-3">{t("q2.scenarioMatrixTitle")}</div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {SCENARIOS.map((sk) => {
              const prob = q2.p_hit_all_by_scenario?.[sk] ?? 0;
              const isActive = q2.active_scenario === sk;
              const pct = Math.max(0, Math.min(100, prob * 100));
              const regimeCode = q2.master_regime_by_scenario[sk];
              return (
                <div
                  key={sk}
                  className="rounded-2xl border p-4 transition-colors"
                  style={{
                    borderColor: isActive ? CUSTOM.INK : CUSTOM.HAIRLINE,
                    backgroundColor: isActive ? "#FAFAFB" : CUSTOM.CARD,
                  }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12.5px] font-semibold text-[#000000]">
                      {t(`enums.scenario.${sk}`)}
                    </span>
                    <span className="text-[18px] font-medium text-[#000000] tabular-nums">
                      {formatPct(prob, 1)}
                    </span>
                  </div>
                  <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-[#EFEFF2]">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{
                        width: `${pct}%`,
                        backgroundColor:
                          q2.active_threshold_theta !== null && prob >= q2.active_threshold_theta
                            ? CUSTOM.HERO
                            : CUSTOM.INK,
                      }}
                    />
                  </div>
                  <div className="mt-2 text-[11px] text-[#6E6E73]">
                    {t(`enums.regime.${regimeCode}`)}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="mt-5 space-y-4">
          <div className="rounded-2xl border border-[#EAE9EC] bg-[#FAFAFB] p-4">
            <div className="ledgerix-micro-label">{t("q2.l0IntersectionTitle")}</div>
            <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
              <div className="text-[13.5px] font-medium text-[#000000]">
                {q2.l0_common_feasible ? t("q2.l0CommonYes") : t("q2.l0CommonNo")}
              </div>
              {snapshot.meta.l0_reason && (
                <span className="rounded-full bg-[#EFEFF2] px-2.5 py-0.5 text-[11px] text-[#3A3A3C]">
                  {t(`enums.l0Reason.${snapshot.meta.l0_reason}`)}
                </span>
              )}
            </div>
          </div>
          <L0SliderPanel
            snapshot={snapshot}
            overrides={overrides}
            connectionMode={connectionMode}
            onApply={onApplyOverrides}
          />
        </div>
      )}
    </section>
  );
}
