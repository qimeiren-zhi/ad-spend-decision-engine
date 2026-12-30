import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../theme/customTokens";
import type {
  ActionCard,
  DecisionSnapshot,
  MonthEndSummary,
  RawCanonicalTable,
  ScenarioKey,
} from "../types/snapshot";
import {
  formatCompactCurrency,
  formatCurrency,
  formatFeeRatio,
  formatNumber,
  formatPct,
} from "../utils/format";
import {
  resolveInsightPage1State,
  resolveInsightPage2State,
} from "../utils/insightCopy";
import { F3HairlineAreaChart } from "./charts/F3HairlineAreaChart";
import { useChartReveal } from "./charts/useChartReveal";

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

interface Props {
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  table: RawCanonicalTable | null;
  promoDates?: Set<string>;
  selectedAction: ActionCard | null;
  selectedScenario: ScenarioKey;
  replayTick: number;
}

const SCENARIO_ORDER: ScenarioKey[] = ["lo", "mid", "hi"];

/**
 * Card 2 (lg:col-span-4 · Acid-Lime Radial Insight Card).
 * Dynamic 2-Page Insight:
 * - Page 1 (17 MECE states): feasibility verdict / L0 3-scenario check / month-end settlement.
 * - Page 2 (6 MECE states): strictly causal daily GMV pulse analysis.
 */
export function InsightCard({
  snapshot,
  monthEndSummary,
  table,
  promoDates,
  selectedAction,
  selectedScenario,
  replayTick,
}: Props) {
  const { t } = useTranslation();
  const [page, setPage] = useState<0 | 1>(0);

  const isClosed = monthEndSummary !== null;
  const isL0 = isClosed ? true : Boolean(snapshot?.meta.is_deterministic_l0);
  const currency = isClosed
    ? monthEndSummary.display_currency
    : (snapshot?.meta.display_currency ?? "USD");
  const decisionDate = isClosed
    ? monthEndSummary.decision_date
    : (snapshot?.meta.decision_date ?? "");
  const localCurrency = isClosed
    ? monthEndSummary.local_currency
    : (snapshot?.meta.local_currency ?? "VND");

  const { containerRef, elapsedMs, replay } = useChartReveal(
    MOTION.ENTER_MS,
    `${decisionDate}|${isClosed ? "closed" : "mid"}|${page}|${selectedScenario}|${isL0}`,
  );

  useEffect(() => {
    if (replayTick > 0) replay();
  }, [replayTick, replay]);

  const togglePage = () => setPage((p) => (p === 0 ? 1 : 0));

  const thetaPct =
    !isClosed && snapshot?.q2_feasibility.active_threshold_theta != null
      ? Math.round(snapshot.q2_feasibility.active_threshold_theta * 100)
      : null;

  const p1State = resolveInsightPage1State(
    snapshot,
    monthEndSummary,
    selectedScenario,
    selectedAction,
  );
  const p2State = resolveInsightPage2State(
    table?.rows ?? [],
    decisionDate,
    isClosed,
    promoDates,
  );

  const renderClosedPage1 = () => {
    const rawActual = monthEndSummary!.obs_fee_ratio;
    const isInf = rawActual === "INF";
    const isNoData = monthEndSummary!.achieved === null;
    const actual = typeof rawActual === "number" ? rawActual : null;
    const target = monthEndSummary!.target_fee_ratio;
    const maxV = Math.max(0.01, actual ?? 0, target) * 1.25;
    const barX = 12;
    const barW = 316;
    const actualW = isInf
      ? barW
      : actual !== null
        ? Math.max(8, (actual / maxV) * barW)
        : 0;
    const targetX = barX + (target / maxV) * barW;
    const pBar = MOTION.cubicOut(clamp01(elapsedMs / 540));
    const pLine = MOTION.cubicOut(clamp01((elapsedMs - 320) / 300));
    const pLbl = MOTION.cubicOut(clamp01((elapsedMs - 480) / 220));

    return (
      <svg
        viewBox="0 0 340 144"
        className="block h-auto w-full cursor-pointer"
        role="img"
        aria-label={t("closed.card2BarActual")}
        onClick={replay}
      >
        <text x={barX} y={32} fontSize={12} fontWeight={600} fill="#000000">
          {t("closed.card2BarActual")}
        </text>
        <rect x={barX} y={42} width={barW} height={26} rx={13} fill="#FFFFFF" opacity={0.78} />

        {!isNoData && actualW > 0 && (
          <rect
            x={barX}
            y={42}
            width={Math.max(0, actualW * pBar)}
            height={26}
            rx={13}
            fill={monthEndSummary!.achieved ? CUSTOM.HERO : CUSTOM.INK}
            stroke={CUSTOM.INK}
            strokeWidth={monthEndSummary!.achieved ? 1.1 : 0}
          />
        )}

        {isInf && (
          <text
            x={barX + barW - 14}
            y={60}
            textAnchor="end"
            fontSize={14}
            fontWeight={700}
            fontFamily="JetBrains Mono, ui-monospace, monospace"
            fill="#FFFFFF"
            opacity={pLbl}
          >
            ∞
          </text>
        )}

        {isNoData && (
          <text
            x={barX + barW / 2}
            y={60}
            textAnchor="middle"
            fontSize={12}
            fontWeight={600}
            fill={CUSTOM.INSIGHT_MUTED}
          >
            {t("closed.noData")}
          </text>
        )}

        <line
          x1={targetX}
          x2={targetX}
          y1={36}
          y2={36 + 50 * pLine}
          stroke={CUSTOM.INK}
          strokeWidth={1.5}
          strokeDasharray="4 3"
          opacity={pLine}
        />
        <text
          x={targetX > 250 ? targetX - 5 : targetX + 5}
          y={104}
          textAnchor={targetX > 250 ? "end" : "start"}
          fontSize={12}
          fontWeight={700}
          fontFamily="JetBrains Mono, ui-monospace, monospace"
          fill={CUSTOM.INK}
          className="tabular-nums"
          opacity={pLbl}
        >
          {t("closed.card2BarTarget")} {formatFeeRatio(target, 2)}
        </text>
      </svg>
    );
  };

  const renderPage1Chart = () => {
    if (isClosed) return renderClosedPage1();
    if (!snapshot) return null;

    if (isL0) {
      const l0Dots = p1State.l0Dots;
      const footerText =
        p1State.key === "L0_INFEASIBLE"
          ? t("card2.p1L0AllMiss")
          : p1State.key === "L0_PARTIAL"
            ? t("card2.p1L0PartialNote", { count: p1State.params.passCount ?? 1 })
            : t("card2.p1L0CommonYes");

      return (
        <svg
          viewBox="0 0 340 144"
          className="block h-auto w-full cursor-pointer"
          role="img"
          aria-label={t("card2.p1L0Title")}
          onClick={replay}
        >
          <rect x={12} y={12} width={316} height={118} rx={16} fill="#FFFFFF" opacity={0.72} />
          <text x={170} y={36} textAnchor="middle" fontSize={12} fontWeight={600} fill="#000000">
            {t("card2.p1L0Title")}
          </text>
          {SCENARIO_ORDER.map((sk, idx) => {
            const cx = 74 + idx * 96;
            const status = l0Dots[sk];
            const pDot = MOTION.cubicOut(clamp01((elapsedMs - idx * 110) / 280));
            return (
              <g key={sk} opacity={pDot}>
                <circle
                  cx={cx}
                  cy={74}
                  r={16 * pDot}
                  fill={
                    status === "pass"
                      ? CUSTOM.HERO
                      : status === "fail"
                        ? CUSTOM.ALERT_BG
                        : "#E5E4E8"
                  }
                  stroke={status === "fail" ? CUSTOM.ALERT_BORDER : CUSTOM.INK}
                  strokeWidth={1.2}
                />
                <text
                  x={cx}
                  y={79}
                  textAnchor="middle"
                  fontSize={13}
                  fontWeight={700}
                  fill={status === "fail" ? CUSTOM.ALERT_INK : "#000000"}
                >
                  {status === "pass" ? "✓" : status === "fail" ? "×" : "—"}
                </text>
                <text x={cx} y={108} textAnchor="middle" fontSize={12} fill={CUSTOM.INSIGHT_MUTED}>
                  {t(`enums.scenarioShort.${sk}`)}
                </text>
              </g>
            );
          })}
          <text
            x={170}
            y={125}
            textAnchor="middle"
            fontSize={11.5}
            fill={CUSTOM.INSIGHT_MUTED}
            opacity={MOTION.cubicOut(clamp01((elapsedMs - 340) / 240))}
          >
            {footerText}
          </text>
        </svg>
      );
    }

    const probs = snapshot.q2_feasibility.p_hit_all_by_scenario;
    const plotTop = 26;
    const plotBot = 114;
    const plotH = plotBot - plotTop;
    const colXs = [108, 198, 288];
    const colW = 44;
    const ty = thetaPct !== null ? plotBot - (thetaPct / 100) * plotH : null;
    const pLine = MOTION.cubicOut(clamp01((elapsedMs - 340) / 340));
    const pBadge = MOTION.cubicOut(clamp01((elapsedMs - 500) / 240));

    return (
      <svg
        viewBox="0 0 340 144"
        className="block h-auto w-full cursor-pointer"
        role="img"
        aria-label={t("card2.eyebrow", { page: 1 })}
        onClick={replay}
      >
        <line
          x1={66}
          x2={330}
          y1={plotBot}
          y2={plotBot}
          stroke={CUSTOM.INSIGHT_GRID}
          strokeWidth={1}
          opacity={0.65}
        />

        {SCENARIO_ORDER.map((sk, i) => {
          const cx = colXs[i];
          const x = cx - colW / 2;
          const p = probs?.[sk] ?? 0;
          const pct = Math.max(0, Math.min(100, p * 100));
          const h = Math.max(4, (pct / 100) * plotH);
          const pBar = MOTION.cubicOut(clamp01((elapsedMs - i * MOTION.STAGGER_BAR_MS) / 420));
          const curH = Math.max(0, h * pBar);
          const curY = plotBot - curH;
          const lblOpacity = clamp01((pBar - 0.35) / 0.65);
          const meets = thetaPct !== null ? pct >= thetaPct : false;
          const isSelected = selectedScenario === sk;

          return (
            <g key={sk}>
              <rect x={x} y={plotTop} width={colW} height={plotH} rx={10} fill="#FFFFFF" opacity={0.55} />
              <rect
                x={x}
                y={curY}
                width={colW}
                height={curH}
                rx={10}
                fill={meets ? CUSTOM.INK : CUSTOM.INSIGHT_BAR_MUTED}
              />
              {isSelected && meets && curH > 12 && (
                <rect
                  x={x + 8}
                  y={curY + 5}
                  width={colW - 16}
                  height={4}
                  rx={2}
                  fill={CUSTOM.HERO}
                  opacity={lblOpacity}
                />
              )}
              <text
                x={cx}
                y={Math.max(16, curY - 7)}
                textAnchor="middle"
                fontSize={12}
                fontWeight={700}
                fontFamily="JetBrains Mono, ui-monospace, monospace"
                fill={meets ? CUSTOM.INK : CUSTOM.INSIGHT_MUTED}
                className="tabular-nums"
                opacity={lblOpacity}
              >
                {formatPct(p, 0)}
              </text>
              <text
                x={cx}
                y={plotBot + 20}
                textAnchor="middle"
                fontSize={12}
                fontWeight={isSelected ? 700 : 400}
                fill={isSelected ? CUSTOM.INK : CUSTOM.INSIGHT_MUTED}
              >
                {t(`enums.scenarioShort.${sk}`)}
              </text>
            </g>
          );
        })}

        {ty !== null && thetaPct !== null && (
          <g>
            <line
              x1={66}
              x2={66 + (330 - 66) * pLine}
              y1={ty}
              y2={ty}
              stroke={CUSTOM.INK}
              strokeWidth={1.2}
              strokeDasharray="4 3"
              opacity={pLine}
            />
            <g
              opacity={pBadge}
              transform={`translate(0, ${((1 - pBadge) * 4).toFixed(2)})`}
            >
              <rect
                x={2}
                y={Math.max(plotTop + 1, Math.min(plotBot - 19, ty - 9))}
                width={60}
                height={18}
                rx={9}
                fill={CUSTOM.HERO}
                stroke={CUSTOM.INK}
                strokeWidth={0.8}
              />
              <text
                x={32}
                y={Math.max(plotTop + 1, Math.min(plotBot - 19, ty - 9)) + 13}
                textAnchor="middle"
                fontSize={12}
                fontWeight={700}
                fontFamily="JetBrains Mono, ui-monospace, monospace"
                fill={CUSTOM.INK}
                className="tabular-nums"
              >
                {`${thetaPct}%`}
              </text>
            </g>
          </g>
        )}
      </svg>
    );
  };

  const formatInsightAmount = (
    val: number | null | undefined,
    cur: string,
  ): string =>
    val !== null &&
    val !== undefined &&
    Number.isFinite(val) &&
    Math.abs(val) < 1000
      ? formatCurrency(val, cur, 0)
      : formatCompactCurrency(val, cur);

  // Formatted interpolation params for Page 1 & Page 2
  const p1Fmt: Record<string, string | number> = {
    max85: formatInsightAmount(p1State.params.max85, currency),
    reqRoi: formatNumber(p1State.params.reqRoi, 2),
    hurdleRoi: formatNumber(p1State.params.hurdleRoi, 2),
    sqHit: formatPct(p1State.params.sqHit, 0),
    stopHit: formatPct(p1State.params.stopHit, 0),
    remDays: p1State.params.remDays ?? 0,
    lo: formatInsightAmount(p1State.params.lo, currency),
    hi: formatInsightAmount(p1State.params.hi, currency),
    bestScenario: p1State.params.bestScenario
      ? t(`enums.scenarioShort.${p1State.params.bestScenario}`)
      : "—",
    bestHit: formatPct(p1State.params.bestHit, 0),
    gapPp:
      p1State.params.gapPp != null
        ? `${formatNumber(p1State.params.gapPp, 2)}pp`
        : "—",
    passCount: p1State.params.passCount ?? 1,
    sqLo: formatFeeRatio(p1State.params.sqLo, 2),
    sqHi: formatFeeRatio(p1State.params.sqHi, 2),
    marginPp:
      p1State.params.marginPp != null
        ? `${formatNumber(p1State.params.marginPp, 2)}pp`
        : "—",
    overPp:
      p1State.params.overPp != null
        ? `${formatNumber(p1State.params.overPp, 2)}pp`
        : "—",
    actual: formatFeeRatio(p1State.params.actual, 2),
    target: formatFeeRatio(p1State.params.target, 2),
    spend: formatInsightAmount(p1State.params.spend, currency),
  };

  const p2Fmt: Record<string, string | number> = {
    scope: t(p2State.params.scopeKey),
    date: p2State.params.date ?? "",
    val: formatCompactCurrency(p2State.params.val, localCurrency),
    mult: formatNumber(p2State.params.mult, 1),
    peakDate: p2State.params.peakDate ?? "",
    promoShare: formatPct(p2State.params.promoShare, 0),
    promoDays: p2State.params.promoDays ?? 0,
    avgGmv: formatCompactCurrency(p2State.params.avgGmv, localCurrency),
    days: p2State.params.days ?? 0,
  };

  const titleLines =
    page === 0
      ? t(p1State.headlineKey, p1Fmt).split("\n")
      : t(p2State.headlineKey, p2Fmt).split("\n");

  const sublineText =
    page === 0
      ? p1State.sublineKey
        ? t(p1State.sublineKey, p1Fmt)
        : null
      : t(p2State.sublineKey, p2Fmt);

  const leftVal =
    page === 0
      ? isClosed
        ? formatFeeRatio(monthEndSummary.obs_fee_ratio, 2)
        : isL0
          ? formatFeeRatio(
              snapshot?.q1_status.status_quo.deterministic_fee_ratio_range?.[0],
              2,
            )
          : formatFeeRatio(snapshot?.q1_status.status_quo.fee_ratio_p50, 2)
      : formatCompactCurrency(
          isClosed ? monthEndSummary.obs_spend : snapshot?.q1_status.obs_spend,
          currency,
        );

  const leftLbl =
    page === 0
      ? isClosed
        ? t("closed.card2BarActual")
        : t("card2.p1LeftLabel")
      : isClosed
        ? t("card2.p2LeftLabelClosed")
        : t("card2.p2LeftLabel");

  const rightVal =
    page === 0
      ? formatFeeRatio(p1State.rightKpiValue, 2)
      : formatCompactCurrency(
          isClosed ? monthEndSummary.obs_gmv : snapshot?.q1_status.obs_gmv,
          currency,
        );

  const rightLbl =
    page === 0
      ? p1State.rightKpiActionType
        ? t(p1State.rightKpiLabelKey, {
            action: t(`enums.action.${p1State.rightKpiActionType}`),
          })
        : t(p1State.rightKpiLabelKey)
      : isClosed
        ? t("card2.p2RightLabelClosed")
        : t("card2.p2RightLabel");

  return (
    <article className="bento-insight-card flex min-w-0 flex-col justify-between gap-4 p-5 sm:p-6">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#5B6354]">
          {t("card2.eyebrow", { page: page + 1 })}
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={togglePage}
            className="flex h-7 w-7 items-center justify-center rounded-full bg-white/85 text-[#000000] transition-colors hover:bg-white"
            aria-label={t("card2.prev")}
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={togglePage}
            className="flex h-7 w-7 items-center justify-center rounded-full bg-white/85 text-[#000000] transition-colors hover:bg-white"
            aria-label={t("card2.next")}
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="px-1 text-center">
        <h2 className="text-[17px] font-semibold leading-snug tracking-[-0.015em] text-[#000000]">
          {titleLines.map((line, i) => (
            <span key={i}>
              {line}
              {i < titleLines.length - 1 && <br />}
            </span>
          ))}
        </h2>
        {sublineText && (
          <div className="mt-1 text-[12px] text-[#5B6354] tabular-nums">
            {sublineText}
          </div>
        )}
      </div>

      <div className="w-full" ref={containerRef}>
        {page === 0 ? (
          renderPage1Chart()
        ) : table ? (
          <F3HairlineAreaChart
            rows={table.rows}
            decisionDate={decisionDate}
            localCurrency={localCurrency}
            promoDates={promoDates}
            compact
            replayTick={replayTick}
          />
        ) : (
          <div className="flex h-36 items-center justify-center text-[12px] text-[#5B6354]">
            —
          </div>
        )}
      </div>

      <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2 pt-0.5">
        <div className="min-w-0 text-left">
          <div className="truncate font-mono text-[22px] font-semibold leading-none text-[#000000] tabular-nums sm:text-[24px]">
            {leftVal}
          </div>
          <div className="mt-1 truncate text-[12px] text-[#5B6354]">{leftLbl}</div>
        </div>
        <span className="h-2 w-2 shrink-0 rounded-full bg-[#000000]" aria-hidden="true" />
        <div className="min-w-0 text-right">
          <div className="truncate font-mono text-[22px] font-semibold leading-none text-[#000000] tabular-nums sm:text-[24px]">
            {rightVal}
          </div>
          <div className="mt-1 truncate text-[12px] text-[#5B6354]">{rightLbl}</div>
        </div>
      </div>
    </article>
  );
}
