import { AlertTriangle, CheckCircle2, RotateCw, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type {
  ActionCard,
  DecisionSnapshot,
  MonthEndSummary,
  RawCanonicalTable,
  ScenarioKey,
  VerdictType,
} from "../types/snapshot";
import { formatFeeRatio } from "../utils/format";
import { HeroStatementChart } from "./charts/HeroStatementChart";

interface Props {
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  table: RawCanonicalTable | null;
  promoDates?: Set<string>;
  deductRefundInGmv: boolean;
  selectedScenario: ScenarioKey;
  selectedAction: ActionCard | null;
  replayTick: number;
  onSelectScenario: (s: ScenarioKey) => void;
  onReplay: () => void;
}

const SCENARIOS: ScenarioKey[] = ["lo", "mid", "hi"];

function verdictPillStyle(verdict: VerdictType) {
  if (verdict === "FEASIBLE") {
    return {
      bg: CUSTOM.HERO,
      border: CUSTOM.INK,
      ink: CUSTOM.INK,
      Icon: CheckCircle2,
    };
  }
  if (verdict === "BORDERLINE") {
    return {
      bg: CUSTOM.CAUTION_BG,
      border: CUSTOM.CAUTION_BORDER,
      ink: CUSTOM.CAUTION_INK,
      Icon: AlertTriangle,
    };
  }
  return {
    bg: CUSTOM.ALERT_BG,
    border: CUSTOM.ALERT_BORDER,
    ink: CUSTOM.ALERT_INK,
    Icon: XCircle,
  };
}

/**
 * Card 1 (lg:col-span-8 · Hero Statement Card).
 * Seamlessly renders both mid-month decision state and month-end closed settlement state.
 */
export function HeroCard({
  snapshot,
  monthEndSummary,
  table,
  promoDates,
  deductRefundInGmv,
  selectedScenario,
  selectedAction,
  replayTick,
  onSelectScenario,
  onReplay,
}: Props) {
  const { t } = useTranslation();
  const isClosed = monthEndSummary !== null;

  const obsFeeRatio = isClosed
    ? monthEndSummary.obs_fee_ratio
    : (snapshot?.q1_status.obs_fee_ratio ?? null);
  const targetFeeRatio = isClosed
    ? monthEndSummary.target_fee_ratio
    : (snapshot?.q1_status.target_fee_ratio ?? 0.1);

  const pill = isClosed
    ? monthEndSummary.achieved === true
      ? {
          bg: CUSTOM.HERO,
          border: CUSTOM.INK,
          ink: CUSTOM.INK,
          Icon: CheckCircle2,
          label: t("closed.targetMet"),
        }
      : monthEndSummary.achieved === false
        ? {
            bg: CUSTOM.ALERT_BG,
            border: CUSTOM.ALERT_BORDER,
            ink: CUSTOM.ALERT_INK,
            Icon: XCircle,
            label: t("closed.overTarget"),
          }
        : {
            bg: "#EAE9EE",
            border: "#D3D2D4",
            ink: CUSTOM.MUTED,
            Icon: AlertTriangle,
            label: t("closed.noData"),
          }
    : (() => {
        const v = snapshot?.q2_feasibility.verdict ?? "BORDERLINE";
        const s = verdictPillStyle(v);
        const sqPHit = snapshot?.q1_status.status_quo.p_hit ?? null;
        const theta = snapshot?.q2_feasibility.active_threshold_theta ?? 0.7;
        const sqSafeUnderOwnPace = Boolean(
          snapshot &&
            sqPHit !== null &&
            sqPHit >= theta &&
            snapshot.meta.budget_state.effective_search_cap <
              snapshot.q1_status.status_quo.rem_spend_plan,
        );
        const label =
          v === "FEASIBLE"
            ? snapshot?.q3_actions.status_quo_feasible || sqSafeUnderOwnPace
              ? t("enums.verdict.FEASIBLE")
              : t("enums.verdict.FEASIBLE_SAVABLE")
            : t(`enums.verdict.${v}`);
        return { ...s, label };
      })();

  const PillIcon = pill.Icon;

  return (
    <article className="bento-card flex min-w-0 flex-col justify-between gap-4 p-5 sm:p-6">
      {/* Eyebrow & Replay */}
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#71717A]">
          {t("card1.eyebrow")}
        </span>
        <button
          type="button"
          onClick={onReplay}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-white text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
          title={t("card1.replayTitle")}
          aria-label={t("card1.replayTitle")}
        >
          <RotateCw className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* Legend | Centered KPI + Verdict/Settled Pill | Scenario Tabs */}
      <div className="grid grid-cols-1 items-center gap-3 md:grid-cols-3">
        <div className="order-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[12px] text-[#6E6E73] md:order-1">
          <span className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-2.5 rounded-full border border-[#000000]/40"
              style={{ backgroundColor: CUSTOM.HERO }}
            />
            {t("card1.legendPromo")}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-[2.5px] rounded-full bg-[#CBCAD0]" />
            {t("card1.legendSpend")}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-[2px] w-3 rounded-full bg-[#000000]" />
            {t("card1.legendFee")}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0 w-3 border-t border-dashed border-[#000000]" />
            {t("card1.legendTarget")}
          </span>
        </div>

        <div className="order-1 text-left md:order-2 md:text-center">
          <div className="flex flex-wrap items-center gap-2.5 md:justify-center">
            <span className="font-mono text-[34px] font-semibold leading-none tracking-[-0.03em] text-[#000000] tabular-nums sm:text-[38px]">
              {formatFeeRatio(obsFeeRatio, 2)}
            </span>
            <span
              className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[12px] font-semibold"
              style={{
                backgroundColor: pill.bg,
                borderColor: pill.border,
                color: pill.ink,
              }}
            >
              <PillIcon className="h-3.5 w-3.5 shrink-0" />
              {pill.label}
            </span>
          </div>
          <div className="mt-1.5 flex flex-col items-start text-[12px] text-[#6E6E73] tabular-nums md:items-center">
            <span>
              {t(isClosed ? "closed.card1KpiSub" : "card1.kpiSub", {
                target: formatFeeRatio(targetFeeRatio, 2),
              })}
            </span>
          </div>
        </div>

        {isClosed ? (
          <div className="order-3 flex items-center text-[12px] font-medium text-[#52525B] md:justify-end">
            {t("closed.card1TabLabel")}
          </div>
        ) : (
          <div className="order-3 flex items-center text-[12px] md:justify-end">
            <div
              role="tablist"
              aria-label={t("card1.scenarioAria")}
              className="flex items-center gap-3.5"
            >
              {SCENARIOS.map((sk) => {
                const active = selectedScenario === sk;
                return (
                  <button
                    key={sk}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => onSelectScenario(sk)}
                    className={`u-tab ${active ? "is-active" : ""}`}
                  >
                    {t(`enums.scenarioShort.${sk}`)}
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      <HeroStatementChart
        snapshot={snapshot}
        monthEndSummary={monthEndSummary}
        table={table}
        promoDates={promoDates}
        deductRefundInGmv={deductRefundInGmv}
        selectedScenario={selectedScenario}
        selectedAction={selectedAction}
        replayTick={replayTick}
      />
    </article>
  );
}
