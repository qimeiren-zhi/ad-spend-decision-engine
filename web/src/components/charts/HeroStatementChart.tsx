import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../../theme/customTokens";
import type {
  ActionCard,
  DecisionSnapshot,
  FeeRatioValue,
  MonthEndSummary,
  RawCanonicalTable,
  ScenarioKey,
} from "../../types/snapshot";
import {
  formatCurrency,
  formatFeeRatio,
  formatPct,
} from "../../utils/format";
import { useChartReveal } from "./useChartReveal";

interface Props {
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  table: RawCanonicalTable | null;
  promoDates?: Set<string>;
  deductRefundInGmv: boolean;
  selectedScenario: ScenarioKey;
  selectedAction: ActionCard | null;
  replayTick: number;
}

interface HistPoint {
  date: string;
  dayNum: number;
  daySpendAd: number;
  cumFeeRatio: number | null;
  isPromo: boolean;
}

function toFinite(v: FeeRatioValue | null | undefined): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function parseDayNum(isoDate: string): number {
  const d = Number(isoDate.slice(8, 10));
  return Number.isFinite(d) && d >= 1 ? d : 1;
}

/** Fritsch-Carlson monotone cubic Bezier spline (passes strictly through every point, no overshoot). */
function buildMonotoneSplinePath(pts: Array<[number, number]>): string {
  const n = pts.length;
  if (n === 0) return "";
  if (n === 1) return `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  if (n === 2) {
    return `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)} L${pts[1][0].toFixed(1)},${pts[1][1].toFixed(1)}`;
  }

  const dx: number[] = [];
  const dy: number[] = [];
  const m: number[] = [];
  for (let i = 0; i < n - 1; i++) {
    dx.push(pts[i + 1][0] - pts[i][0]);
    dy.push(pts[i + 1][1] - pts[i][1]);
    m.push(dx[i] === 0 ? 0 : dy[i] / dx[i]);
  }

  const t: number[] = new Array(n);
  t[0] = m[0];
  t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) {
    t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  }

  for (let i = 0; i < n - 1; i++) {
    if (m[i] === 0) {
      t[i] = 0;
      t[i + 1] = 0;
    } else {
      const a = t[i] / m[i];
      const b = t[i + 1] / m[i];
      const s = a * a + b * b;
      if (s > 9) {
        const k = 3 / Math.sqrt(s);
        t[i] = k * a * m[i];
        t[i + 1] = k * b * m[i];
      }
    }
  }

  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3;
    const cx1 = pts[i][0] + h;
    const cy1 = pts[i][1] + t[i] * h;
    const cx2 = pts[i + 1][0] - h;
    const cy2 = pts[i + 1][1] - t[i + 1] * h;
    d += ` C${cx1.toFixed(1)},${cy1.toFixed(1)} ${cx2.toFixed(1)},${cy2.toFixed(1)} ${pts[i + 1][0].toFixed(1)},${pts[i + 1][1].toFixed(1)}`;
  }
  return d;
}

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

function estimatePillWidth(label: string): number {
  let w = 0;
  for (const ch of label) {
    w += ch.charCodeAt(0) > 0x7f ? 11.2 : 6.5;
  }
  return Math.max(48, Math.ceil(w + 18));
}

function estimateTextWidth(label: string, cjkPx = 12.8, asciiPx = 7.4): number {
  let w = 0;
  for (const ch of label) {
    w += ch.charCodeAt(0) > 0x7f ? cjkPx : asciiPx;
  }
  return Math.ceil(w);
}

/**
 * Card 1 Hero Dual-Zone Chart:
 * - Mid-month mode (snapshot !== null): left actuals (t <= tau) + flush-right month-end anchor capsule.
 * - Month-end closed mode (monthEndSummary !== null): 100% full-month actuals (1..M),
 *   ZERO gray forecast box, ZERO guide rays, ZERO prediction capsule.
 */
export function HeroStatementChart({
  snapshot,
  monthEndSummary,
  table,
  promoDates,
  deductRefundInGmv,
  selectedScenario,
  selectedAction,
  replayTick,
}: Props) {
  const { t } = useTranslation();
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const [hoverAnchor, setHoverAnchor] = useState<boolean>(false);

  const isClosed = monthEndSummary !== null;
  const currency = isClosed
    ? monthEndSummary.display_currency
    : (snapshot?.meta.display_currency ?? "USD");
  const isL0 = isClosed ? true : Boolean(snapshot?.meta.is_deterministic_l0);
  const targetRatio = isClosed
    ? monthEndSummary.target_fee_ratio
    : (snapshot?.q1_status.target_fee_ratio ?? 0.1);
  const rate = isClosed
    ? monthEndSummary.fx_calibration.rate_local_per_ad
    : (snapshot?.meta.fx_calibration.rate_local_per_ad ?? 1);
  const decisionDate = isClosed
    ? monthEndSummary.decision_date
    : (snapshot?.meta.decision_date ?? "");
  const monthDays = Math.max(
    28,
    isClosed
      ? monthEndSummary.month_total_days
      : (snapshot?.meta.month_total_days ?? 31),
  );
  const tauDay = Math.min(monthDays, parseDayNum(decisionDate));

  // Strictly causal same-month historical rows (date <= decision_date)
  const histSeries = useMemo<HistPoint[]>(() => {
    if (!table || rate <= 0 || !decisionDate) return [];
    const ym = decisionDate.slice(0, 7);
    const filtered = table.rows
      .filter((r) => r.date.slice(0, 7) === ym && r.date <= decisionDate)
      .sort((a, b) => a.date.localeCompare(b.date));

    let cumSpend = 0;
    let cumGmv = 0;
    return filtered.map((r) => {
      const daySpend = (r.spend_ad ?? 0) + (r.spend_other_ad ?? 0);
      const effectiveGmvLocal = deductRefundInGmv
        ? Math.max(0, r.gmv_local - (r.refund_local ?? 0))
        : r.gmv_local;
      const dayGmv = effectiveGmvLocal / rate;
      cumSpend += daySpend;
      cumGmv += dayGmv;
      return {
        date: r.date,
        dayNum: parseDayNum(r.date),
        daySpendAd: daySpend,
        cumFeeRatio: cumGmv > 0 ? cumSpend / cumGmv : null,
        isPromo: promoDates ? promoDates.has(r.date) : r.is_promo === 1,
      };
    });
  }, [table, promoDates, decisionDate, rate, deductRefundInGmv]);

  const { containerRef, elapsedMs, replay } = useChartReveal(
    MOTION.HERO_TOTAL_MS,
    `${decisionDate}|${histSeries.length}|${isClosed ? "closed" : "mid"}|${rate}|${deductRefundInGmv ? 1 : 0}`,
  );

  useEffect(() => {
    if (replayTick > 0) replay();
  }, [replayTick, replay]);

  // 3-stage Hero choreography timings (ms)
  const tMs = elapsedMs;
  const pCurve = MOTION.easeStroke(clamp01(tMs / MOTION.HERO_CURVE_MS));
  const pTau = MOTION.cubicOut(clamp01((tMs - 460) / 180));
  const pRay = MOTION.cubicOut(clamp01((tMs - 500) / 240));
  const pAnchor = MOTION.cubicOut(clamp01((tMs - 620) / 260));
  const pCard = MOTION.cubicOut(clamp01((tMs - (isClosed ? 480 : 520)) / 240));
  const transitionsReady = !isClosed && tMs >= MOTION.HERO_TOTAL_MS;
  const scenarioTransitionCls = transitionsReady ? "hero-scenario-transition" : undefined;

  const peakDailySpend = useMemo(
    () => Math.max(0, ...histSeries.map((h) => h.daySpendAd)),
    [histSeries],
  );

  // Mid-month anchor values (only used when !isClosed)
  const sq = snapshot?.q1_status.status_quo;
  const sqLo = isClosed
    ? null
    : isL0
      ? toFinite(sq?.deterministic_fee_ratio_range?.[0])
      : toFinite(sq?.fee_ratio_p10);
  const sqHi = isClosed
    ? null
    : isL0
      ? toFinite(sq?.deterministic_fee_ratio_range?.[1])
      : toFinite(sq?.fee_ratio_p90);
  const sqMid = isClosed || isL0 ? null : toFinite(sq?.fee_ratio_p50);

  const actFeasible = !isClosed && Boolean(selectedAction?.feasible);
  const useSelectedAnchor = !isClosed && Boolean(selectedAction && actFeasible);
  const selectedForecast = useSelectedAnchor
    ? (selectedAction?.projections_by_scenario?.[selectedScenario] ?? selectedAction)
    : null;

  const primLo = isClosed
    ? null
    : useSelectedAnchor
      ? isL0
        ? toFinite(selectedForecast?.deterministic_fee_ratio)
        : toFinite(selectedForecast?.fee_ratio_p10)
      : sqLo;
  const primHi = isClosed
    ? null
    : useSelectedAnchor
      ? isL0
        ? toFinite(selectedForecast?.deterministic_fee_ratio)
        : toFinite(selectedForecast?.fee_ratio_p90)
      : sqHi;
  const primMid = isClosed
    ? null
    : useSelectedAnchor
      ? isL0
        ? null
        : toFinite(selectedForecast?.fee_ratio_p50)
      : sqMid;

  const obsRatio = isClosed
    ? toFinite(monthEndSummary.obs_fee_ratio)
    : toFinite(snapshot?.q1_status.obs_fee_ratio);

  // Shared Y domain anchored across Status Quo and ALL scenarios of the selected action
  // so switching lo | mid | hi keeps the left actuals curve and ghost anchor rock-steady.
  const { yMin, yMax } = useMemo(() => {
    const vals: number[] = [targetRatio];
    if (obsRatio !== null) vals.push(obsRatio);
    histSeries.forEach((p) => {
      if (p.cumFeeRatio !== null && Number.isFinite(p.cumFeeRatio)) {
        vals.push(p.cumFeeRatio);
      }
    });
    [sqLo, sqHi, sqMid, primLo, primHi, primMid].forEach((v) => {
      if (v !== null && Number.isFinite(v)) vals.push(v);
    });
    if (useSelectedAnchor && selectedAction?.projections_by_scenario) {
      (["lo", "mid", "hi"] as const).forEach((sk) => {
        const fc = selectedAction.projections_by_scenario?.[sk];
        if (!fc) return;
        const cands = isL0
          ? [fc.deterministic_fee_ratio]
          : [fc.fee_ratio_p10, fc.fee_ratio_p50, fc.fee_ratio_p90];
        cands.forEach((raw) => {
          const n = toFinite(raw);
          if (n !== null) vals.push(n);
        });
      });
    }

    const rawMin = Math.min(...vals);
    const rawMax = Math.max(...vals);
    const span = Math.max(0.03, rawMax - rawMin);
    return {
      yMin: Math.max(0, rawMin - span * 0.22),
      yMax: rawMax + span * 0.42,
    };
  }, [
    targetRatio,
    obsRatio,
    histSeries,
    sqLo,
    sqHi,
    sqMid,
    primLo,
    primHi,
    primMid,
    useSelectedAnchor,
    selectedAction,
    isL0,
  ]);

  // Flush full-width uniform calendar axis
  const W = 820;
  const H = 242;
  const X_LEFT = 58;
  const X_MONTH_END = 804;
  const X_RIGHT = 816;
  const Y_TOP = 24;
  const Y_BOTTOM = 212;
  const plotH = Y_BOTTOM - Y_TOP;

  const calSpan = X_MONTH_END - X_LEFT;
  const dayStep = calSpan / Math.max(1, monthDays - 1);
  const xOfDay = (dayNum: number) =>
    X_LEFT + ((Math.max(1, Math.min(monthDays, dayNum)) - 1) / Math.max(1, monthDays - 1)) * calSpan;

  const xTau = isClosed ? X_MONTH_END : xOfDay(tauDay);
  const anchorX = X_MONTH_END;
  const capHalfW = 10;
  const rightGapPx = X_MONTH_END - xTau;

  const yOf = (v: number) => {
    const clamped = Math.max(yMin, Math.min(yMax, v));
    return Y_BOTTOM - ((clamped - yMin) / Math.max(1e-6, yMax - yMin)) * plotH;
  };
  const targetY = yOf(targetRatio);

  const yTicks = useMemo(() => {
    const count = 4;
    const arr: number[] = [];
    for (let i = 0; i < count; i++) {
      arr.push(yMin + (i / (count - 1)) * (yMax - yMin));
    }
    return arr;
  }, [yMin, yMax]);

  const curvePts = useMemo<Array<[number, number]>>(() => {
    const pts: Array<[number, number]> = [];
    histSeries.forEach((p) => {
      if (p.cumFeeRatio !== null && Number.isFinite(p.cumFeeRatio)) {
        pts.push([xOfDay(p.dayNum), yOf(p.cumFeeRatio)]);
      }
    });
    return pts;
  }, [histSeries, yMin, yMax, monthDays]);

  const splinePath = useMemo(() => buildMonotoneSplinePath(curvePts), [curvePts]);
  const tauPt = curvePts.length > 0 ? curvePts[curvePts.length - 1] : null;

  const primBeatsTarget = (() => {
    if (isClosed) return Boolean(monthEndSummary.achieved);
    if (isL0) return primHi !== null && primHi <= targetRatio;
    return primMid !== null && primMid <= targetRatio;
  })();

  const hasPrimVals = !isClosed && primLo !== null && primHi !== null;
  const yPrimHi = hasPrimVals ? yOf(Math.max(primLo!, primHi!)) : null;
  const yPrimLo = hasPrimVals ? yOf(Math.min(primLo!, primHi!)) : null;
  const yPrimMid = primMid !== null ? yOf(primMid) : null;

  // Compact floating white focus card anchored cleanly over the top plot area
  const cardH = 56;
  const cardY = 6;
  const cardBottom = cardY + cardH;

  const anchorReadoutText = (() => {
    if (isClosed) return null;
    if (isL0) {
      if (primHi === null) return null;
      return `${(primHi * 100).toFixed(2)}%`;
    }
    if (primMid === null) return null;
    return `P50 ${(primMid * 100).toFixed(2)}%`;
  })();
  const tauLabelsTight = !isClosed && rightGapPx < 96;
  const collidesWithTauLabel =
    tauPt !== null &&
    yPrimHi !== null &&
    tauLabelsTight &&
    Math.abs(tauPt[1] - yPrimHi) < 28;
  const anchorReadoutBelow =
    yPrimLo !== null &&
    ((yPrimHi !== null && yPrimHi < cardBottom + 24) || collidesWithTauLabel);
  const rawAnchorReadoutY = anchorReadoutBelow
    ? Math.min(Y_BOTTOM - 6, yPrimLo! + 18)
    : yPrimHi !== null
      ? Math.max(Y_TOP + 12, yPrimHi - 9)
      : Y_TOP + 12;
  const anchorReadoutY =
    Math.abs(rawAnchorReadoutY - 4 - targetY) < 11
      ? rawAnchorReadoutY + 14 <= Y_BOTTOM - 4
        ? rawAnchorReadoutY + 14
        : Math.max(Y_TOP + 12, rawAnchorReadoutY - 14)
      : rawAnchorReadoutY;

  const MIN_LABEL_SEP = 22;
  const tauMinY = cardBottom + 14;
  const tauMaxY = Y_BOTTOM - 4;
  const tauLabelY = (() => {
    if (!tauPt || obsRatio === null) return tauMinY;
    const raw = Math.max(tauMinY, Math.min(tauMaxY, tauPt[1] - 10));
    const hitsTarget = (y: number) => Math.abs(y - 4 - targetY) < 12;
    const hitsAnchor = (y: number) =>
      tauLabelsTight &&
      anchorReadoutText !== null &&
      Math.abs(y - anchorReadoutY) < MIN_LABEL_SEP;

    let y = raw;
    if (hitsTarget(y)) {
      const below = tauPt[1] + 20;
      const above = raw - 12;
      if (below <= tauMaxY && !hitsAnchor(below)) {
        y = below;
      } else if (above >= tauMinY && !hitsAnchor(above)) {
        y = above;
      } else if (below <= tauMaxY) {
        y = below;
      } else {
        y = Math.max(tauMinY, above);
      }
    }

    if (hitsAnchor(y)) {
      const above = anchorReadoutY - MIN_LABEL_SEP;
      const below = anchorReadoutY + MIN_LABEL_SEP;
      const candidates = [above, below].filter((c) => c >= tauMinY && c <= tauMaxY);
      const cleanCandidates = candidates.filter((c) => !hitsTarget(c));
      const pool = cleanCandidates.length > 0 ? cleanCandidates : candidates;
      if (pool.length > 0) {
        pool.sort((a, b) => Math.abs(a - raw) - Math.abs(b - raw));
        y = pool[0];
      }
    }

    return Math.max(tauMinY, Math.min(tauMaxY, y));
  })();

  // Focus card copy (settled final summary OR mid-month Q3 action)
  const focusActionName = selectedAction
    ? t(`enums.actionFull.${selectedAction.action_type}`)
    : t("card1.statusQuoName");

  const focusHeaderText = isClosed
    ? t("closed.card1FocusTitle", {
        val: formatCurrency(monthEndSummary.obs_spend, currency, 0),
      })
    : selectedAction
      ? selectedAction.feasible
        ? t("card1.focusRemSpend", {
            action: focusActionName,
            spend: formatCurrency(selectedAction.recommended_rem_spend, currency, 0),
          })
        : focusActionName
      : t("card1.focusRemSpend", {
          action: focusActionName,
          spend: formatCurrency(sq?.rem_spend_plan, currency, 0),
        });

  const focusBadgeText = (() => {
    if (isClosed) {
      if (monthEndSummary.achieved === null) return t("closed.noData");
      return monthEndSummary.achieved
        ? t("closed.targetMet")
        : t("closed.overTarget");
    }
    if (isL0) {
      return t("card1.focusNoProb", {
        status: selectedAction
          ? selectedAction.feasible
            ? t("card3.feasible")
            : t("card3.infeasible")
          : t(`enums.verdict.${snapshot?.q2_feasibility.verdict ?? "BORDERLINE"}`),
      });
    }
    if (selectedAction) {
      return selectedAction.feasible
        ? t("card1.focusHitRate", {
            pct: formatPct(selectedForecast?.p_hit ?? selectedAction.p_hit, 0),
          })
        : t("card3.infeasible");
    }
    return t("card1.focusHitRate", { pct: formatPct(sq?.p_hit, 0) });
  })();

  const focusRow2 = (() => {
    if (isClosed) {
      const gap = monthEndSummary.fee_ratio_gap_pp;
      const gapStr =
        gap !== null ? `${gap >= 0 ? "+" : ""}${gap.toFixed(2)}pp` : "—";
      return t("closed.card1FocusRow2", {
        actual: formatFeeRatio(monthEndSummary.obs_fee_ratio, 2),
        target: formatFeeRatio(monthEndSummary.target_fee_ratio, 2),
        gap: gapStr,
      });
    }
    if (selectedAction && !selectedAction.feasible) {
      return t("card1.focusUnavailable");
    }
    if (isL0) {
      if (useSelectedAnchor) {
        return t("card1.focusRangeDetSingle", {
          val: formatFeeRatio(
            selectedForecast?.deterministic_fee_ratio ??
              selectedAction?.deterministic_fee_ratio,
            2,
          ),
        });
      }
      return t("card1.focusRangeDet", {
        lo: formatFeeRatio(sq?.deterministic_fee_ratio_range?.[0], 2),
        hi: formatFeeRatio(sq?.deterministic_fee_ratio_range?.[1], 2),
      });
    }
    return t("card1.focusRange", {
      lo: formatFeeRatio(primLo, 2),
      hi: formatFeeRatio(primHi, 2),
    });
  })();

  const activeScenarioLabel = !isClosed
    ? useSelectedAnchor
      ? t(`enums.scenarioShort.${selectedScenario}`)
      : t("card1.ghostStatusQuo")
    : "";
  const scenarioPillW = activeScenarioLabel
    ? estimatePillWidth(activeScenarioLabel)
    : 0;

  const focusBadgeBg = isClosed
    ? monthEndSummary.achieved === true
      ? CUSTOM.HERO
      : monthEndSummary.achieved === false
        ? CUSTOM.ALERT_BG
        : "#EAE9EE"
    : selectedAction
      ? selectedAction.feasible && primBeatsTarget
        ? CUSTOM.HERO
        : "#EAE9EE"
      : primBeatsTarget
        ? CUSTOM.HERO
        : "#EAE9EE";

  const focusBadgeInk =
    isClosed && monthEndSummary.achieved === false ? CUSTOM.ALERT_INK : CUSTOM.INK;
  const focusBadgeW = isClosed ? 86 : isL0 ? 116 : 78;

  const cardW = isClosed
    ? 308
    : Math.min(
        X_RIGHT - X_LEFT - 12,
        Math.max(
          276,
          estimateTextWidth(focusHeaderText) + scenarioPillW + 46,
          estimateTextWidth(focusRow2, 11.4, 6.9) + 28,
        ),
      );
  const cardX = isClosed
    ? X_RIGHT - cardW
    : Math.max(X_LEFT + 6, Math.min(X_RIGHT - cardW, xTau - 36));

  const hoveredPoint = hoveredIdx !== null ? histSeries[hoveredIdx] : null;
  const monthPrefix = decisionDate.slice(5, 7);
  const firstDayLabel = `${monthPrefix}-01`;
  const midDay = Math.floor(monthDays / 2);
  const xMid = xOfDay(midDay);
  const monthEndLabel = `${monthPrefix}/${String(monthDays).padStart(2, "0")}`;

  const showFirstTick = xTau - X_LEFT > 68;
  const showMidTick = xMid - X_LEFT > 76 && (isClosed || xTau - xMid > 76);
  const tauTightToEnd = !isClosed && X_RIGHT - xTau < 96;

  const targetPillY = Math.max(Y_TOP - 4, Math.min(Y_BOTTOM - 18, targetY - 10));

  return (
    <div ref={containerRef} className="relative w-full select-none overflow-x-auto">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="block h-auto w-full min-w-[600px] cursor-pointer overflow-visible"
        role="img"
        aria-label={t("card1.eyebrow")}
        onClick={replay}
        onMouseLeave={() => {
          setHoveredIdx(null);
          setHoverAnchor(false);
        }}
      >
        <defs>
          <filter id="hero-focus-shadow" x="-10%" y="-15%" width="120%" height="145%">
            <feDropShadow dx="0" dy="6" stdDeviation="8" floodColor="#000000" floodOpacity="0.06" />
          </filter>
        </defs>

        {/* Unelapsed gray calendar zone ONLY in mid-month mode */}
        {!isClosed && (
          <rect
            x={xTau}
            y={Y_TOP}
            width={Math.max(0, X_RIGHT - xTau)}
            height={plotH}
            rx={6}
            fill={CUSTOM.BENTO_ALT}
            opacity={0.62}
          />
        )}

        {/* Horizontal Y grid lines & ticks */}
        {yTicks.map((val, idx) => {
          const y = yOf(val);
          const nearTargetPill = Math.abs(y - targetY) < 18;
          return (
            <g key={idx}>
              <line
                x1={X_LEFT}
                x2={X_RIGHT}
                y1={y}
                y2={y}
                stroke={CUSTOM.GRID}
                strokeWidth={1}
              />
              {!nearTargetPill && (
                <text
                  x={X_LEFT - 10}
                  y={y + 4}
                  textAnchor="end"
                  fontSize={12}
                  fontFamily="JetBrains Mono, ui-monospace, monospace"
                  fill={CUSTOM.MUTED}
                  className="tabular-nums"
                >
                  {(val * 100).toFixed(1)}%
                </text>
              )}
            </g>
          );
        })}

        {/* Baseline */}
        <line
          x1={X_LEFT}
          x2={X_RIGHT}
          y1={Y_BOTTOM}
          y2={Y_BOTTOM}
          stroke="#CFCED4"
          strokeWidth={1}
        />

        {/* Stage 1: Daily spend pulses (~15ms/day wave from left to right) */}
        {histSeries.map((pt, idx) => {
          const x = xOfDay(pt.dayNum);
          const maxPulseH = plotH * 0.34;
          const pulseH =
            peakDailySpend > 0 ? (pt.daySpendAd / peakDailySpend) * maxPulseH : 0;
          const delay = Math.min(idx * MOTION.STAGGER_DAY_MS, 350);
          const pPulse = MOTION.cubicOut(clamp01((tMs - delay) / 220));
          const curH = pulseH * pPulse;
          const pPromo = MOTION.cubicOut(clamp01((tMs - (delay + 120)) / 180));
          const isHovered = hoveredIdx !== null && histSeries[hoveredIdx]?.date === pt.date;
          return (
            <g key={pt.date}>
              <line
                x1={x}
                y1={Y_BOTTOM}
                x2={x}
                y2={Y_BOTTOM - curH}
                stroke={isHovered || pt.isPromo ? CUSTOM.INK_DARK : CUSTOM.PULSE_MUTED}
                strokeWidth={isHovered ? 3.2 : pt.isPromo ? 2.6 : 2}
                strokeLinecap="round"
              />
              {pt.isPromo && pulseH > 1 && pPromo > 0.01 && (
                <circle
                  cx={x}
                  cy={Y_BOTTOM - curH - 5}
                  r={2.8 * pPromo}
                  fill={CUSTOM.HERO}
                  stroke={CUSTOM.INK}
                  strokeWidth={1}
                  opacity={pPromo}
                />
              )}
            </g>
          );
        })}

        {/* Stage 1: Monotone cubic Bezier spline drawn like a pen stroke in 0.5s */}
        {splinePath && (
          <path
            d={splinePath}
            fill="none"
            stroke={CUSTOM.INK}
            strokeWidth={2.2}
            strokeLinecap="round"
            strokeLinejoin="round"
            pathLength={1}
            strokeDasharray="1"
            strokeDashoffset={1 - pCurve}
            opacity={pCurve > 0.002 ? 1 : 0}
          />
        )}

        {/* Horizontal Target line rho* */}
        <line
          x1={X_LEFT}
          x2={X_RIGHT}
          y1={targetY}
          y2={targetY}
          stroke={CUSTOM.INK}
          strokeWidth={1.25}
          strokeDasharray="5 4"
        />

        {/* Target acid-lime pill pinned on left Y-axis */}
        <g>
          <rect
            x={0}
            y={targetPillY}
            width={56}
            height={20}
            rx={10}
            fill={CUSTOM.HERO}
            stroke={CUSTOM.INK}
            strokeWidth={0.9}
          />
          <text
            x={28}
            y={targetPillY + 14}
            textAnchor="middle"
            fontSize={11}
            fontWeight={700}
            fontFamily="JetBrains Mono, ui-monospace, monospace"
            fill={CUSTOM.INK}
            className="tabular-nums"
          >
            {(targetRatio * 100).toFixed(2)}%
          </text>
        </g>

        {/* Vertical divider at τ (mid-month ONLY) */}
        {!isClosed && (
          <line
            x1={xTau}
            x2={xTau}
            y1={Y_TOP}
            y2={Y_BOTTOM}
            stroke={CUSTOM.INK_DARK}
            strokeWidth={1.2}
            strokeDasharray="4 3"
          />
        )}

        {/* Stage 2: Endpoint dot & value label at τ / month-end */}
        {tauPt && (
          <g opacity={pTau}>
            <circle
              cx={tauPt[0]}
              cy={tauPt[1]}
              r={(isClosed ? 5.2 : 4.5) * pTau}
              fill={isClosed ? (monthEndSummary.achieved ? CUSTOM.HERO : CUSTOM.INK) : CUSTOM.INK}
              stroke={isClosed ? CUSTOM.INK : CUSTOM.CARD}
              strokeWidth={1.6}
            />
            {obsRatio !== null && (
              <text
                x={tauPt[0] - 9}
                y={tauLabelY}
                textAnchor="end"
                fontSize={12}
                fontWeight={700}
                fontFamily="JetBrains Mono, ui-monospace, monospace"
                fill={CUSTOM.INK}
                className="tabular-nums"
                style={{
                  paintOrder: "stroke",
                  stroke: CUSTOM.BENTO,
                  strokeWidth: 4,
                  strokeLinejoin: "round",
                }}
              >
                {(obsRatio * 100).toFixed(2)}%
              </text>
            )}
          </g>
        )}

        {/* Stage 3: Straight dashed guide rays extending from τ toward month-end (mid-month ONLY) */}
        {!isClosed && tauPt && yPrimHi !== null && yPrimLo !== null && rightGapPx >= 10 && pRay > 0.01 && (() => {
          const rayX = tauPt[0] + (anchorX - capHalfW - tauPt[0]) * pRay;
          const rayYHi = tauPt[1] + (yPrimHi - tauPt[1]) * pRay;
          const rayYLo = tauPt[1] + (yPrimLo - tauPt[1]) * pRay;
          const fanPath = `M${tauPt[0].toFixed(1)},${tauPt[1].toFixed(1)} L${rayX.toFixed(1)},${rayYHi.toFixed(1)} L${rayX.toFixed(1)},${rayYLo.toFixed(1)} Z`;
          return (
            <g opacity={pRay}>
              <path
                d={fanPath}
                className={scenarioTransitionCls}
                fill={primBeatsTarget ? CUSTOM.HERO : "#8E8E93"}
                opacity={primBeatsTarget ? 0.17 : 0.12}
              />
              <line
                x1={tauPt[0]}
                y1={tauPt[1]}
                x2={rayX}
                y2={rayYHi}
                className={scenarioTransitionCls}
                stroke="#52525B"
                strokeWidth={1.1}
                strokeDasharray="4 3"
              />
              <line
                x1={tauPt[0]}
                y1={tauPt[1]}
                x2={rayX}
                y2={rayYLo}
                className={scenarioTransitionCls}
                stroke="#52525B"
                strokeWidth={1.1}
                strokeDasharray="4 3"
              />
            </g>
          );
        })()}

        {/* Stage 3: Primary Month-End Anchor Capsule (mid-month ONLY) */}
        {!isClosed && yPrimHi !== null && yPrimLo !== null && (
          <g
            opacity={pAnchor}
            transform={`translate(0, ${((1 - pAnchor) * 6).toFixed(2)})`}
            onMouseEnter={() => {
              setHoveredIdx(null);
              setHoverAnchor(true);
            }}
            onMouseLeave={() => setHoverAnchor(false)}
          >
            <rect
              x={anchorX - capHalfW}
              y={Math.abs(yPrimLo - yPrimHi) < 4 ? yPrimHi - 5 : yPrimHi}
              width={capHalfW * 2}
              height={Math.max(10, yPrimLo - yPrimHi)}
              rx={9}
              className={scenarioTransitionCls}
              fill={primBeatsTarget ? CUSTOM.HERO : "#E5E4E8"}
              stroke={CUSTOM.INK}
              strokeWidth={1.4}
            />
            {Math.abs(yPrimLo - yPrimHi) >= 4 &&
              [yPrimHi, yPrimLo].map((yy, i) => (
                <line
                  key={i}
                  x1={anchorX - capHalfW - 2}
                  x2={anchorX + capHalfW + 2}
                  y1={yy}
                  y2={yy}
                  className={scenarioTransitionCls}
                  stroke={CUSTOM.INK}
                  strokeWidth={1.4}
                  strokeLinecap="round"
                />
              ))}
            {!isL0 && yPrimMid !== null && (
              <circle
                cx={anchorX}
                cy={yPrimMid}
                r={4.5}
                className={scenarioTransitionCls}
                fill={CUSTOM.INK}
                stroke={CUSTOM.CARD}
                strokeWidth={1.5}
              />
            )}
            {anchorReadoutText && (
              <text
                x={X_RIGHT}
                y={anchorReadoutY}
                textAnchor="end"
                fontSize={12}
                fontWeight={700}
                fontFamily="JetBrains Mono, ui-monospace, monospace"
                fill={CUSTOM.INK}
                className={`tabular-nums${scenarioTransitionCls ? ` ${scenarioTransitionCls}` : ""}`}
                style={{
                  paintOrder: "stroke",
                  stroke: CUSTOM.BENTO,
                  strokeWidth: 4.5,
                  strokeLinejoin: "round",
                }}
              >
                {anchorReadoutText}
              </text>
            )}
            <rect
              x={anchorX - 24}
              y={Math.max(Y_TOP, yPrimHi - 24)}
              width={36}
              height={Math.max(48, yPrimLo - yPrimHi + 48)}
              fill="transparent"
            />
          </g>
        )}

        {/* Stage 3: Compact Floating White Focus Card (3px solid black bottom bar) */}
        <g
          filter="url(#hero-focus-shadow)"
          pointerEvents="none"
          opacity={pCard}
          transform={`translate(0, ${((1 - pCard) * 5).toFixed(2)})`}
        >
          <rect
            x={cardX}
            y={cardY}
            width={cardW}
            height={cardH}
            rx={11}
            fill={CUSTOM.CARD}
          />
          <rect
            x={cardX + 2}
            y={cardY + cardH - 3.5}
            width={cardW - 4}
            height={3.5}
            rx={1.75}
            fill={CUSTOM.INK}
          />
          <text
            x={cardX + 14}
            y={cardY + 22}
            fontSize={12.5}
            fontWeight={700}
            fill={CUSTOM.INK}
          >
            {focusHeaderText}
          </text>
          {isClosed ? (
            <>
              <rect
                x={cardX + cardW - focusBadgeW - 12}
                y={cardY + 8}
                width={focusBadgeW}
                height={20}
                rx={10}
                fill={focusBadgeBg}
              />
              <text
                x={cardX + cardW - focusBadgeW / 2 - 12}
                y={cardY + 22}
                textAnchor="middle"
                fontSize={11}
                fontWeight={700}
                fontFamily="JetBrains Mono, ui-monospace, monospace"
                fill={focusBadgeInk}
                className="tabular-nums"
              >
                {focusBadgeText}
              </text>
            </>
          ) : (
            activeScenarioLabel && (
              <g className={scenarioTransitionCls}>
                <rect
                  x={cardX + cardW - scenarioPillW - 12}
                  y={cardY + 8}
                  width={scenarioPillW}
                  height={20}
                  rx={10}
                  fill="#F0EFF3"
                />
                <text
                  x={cardX + cardW - scenarioPillW / 2 - 12}
                  y={cardY + 22}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={600}
                  fill="#3A3A3C"
                >
                  {activeScenarioLabel}
                </text>
              </g>
            )
          )}
          <text
            x={cardX + 14}
            y={cardY + 43}
            fontSize={11.5}
            fontFamily="JetBrains Mono, ui-monospace, monospace"
            fill="#52525B"
            className={`tabular-nums${scenarioTransitionCls ? ` ${scenarioTransitionCls}` : ""}`}
          >
            {focusRow2}
          </text>
        </g>

        {/* Flush Uniform X-axis Date Ticks */}
        {showFirstTick && (
          <text
            x={X_LEFT}
            y={Y_BOTTOM + 22}
            fontSize={12}
            fontFamily="JetBrains Mono, ui-monospace, monospace"
            fill={CUSTOM.MUTED}
          >
            {firstDayLabel}
          </text>
        )}
        {showMidTick && (
          <text
            x={xMid}
            y={Y_BOTTOM + 22}
            textAnchor="middle"
            fontSize={12}
            fontFamily="JetBrains Mono, ui-monospace, monospace"
            fill={CUSTOM.MUTED}
          >
            {`${monthPrefix}-${String(midDay).padStart(2, "0")}`}
          </text>
        )}
        {!isClosed && (
          <text
            x={tauTightToEnd ? xTau - 5 : xTau}
            y={Y_BOTTOM + 22}
            textAnchor={tauTightToEnd ? "end" : "middle"}
            fontSize={12}
            fontWeight={700}
            fontFamily="JetBrains Mono, ui-monospace, monospace"
            fill={CUSTOM.INK}
          >
            {decisionDate.slice(5)}
          </text>
        )}
        <text
          x={X_RIGHT}
          y={Y_BOTTOM + 22}
          textAnchor="end"
          fontSize={12}
          fontWeight={700}
          fontFamily="JetBrains Mono, ui-monospace, monospace"
          fill={CUSTOM.INK}
        >
          {monthEndLabel}
        </text>

        {/* Invisible per-day hover hit targets */}
        {histSeries.map((pt, i) => (
          <rect
            key={`hit-${pt.date}`}
            x={xOfDay(pt.dayNum) - Math.max(8, dayStep / 2)}
            y={Y_TOP}
            width={Math.max(16, dayStep)}
            height={plotH}
            fill="transparent"
            onMouseEnter={() => {
              setHoverAnchor(false);
              setHoveredIdx(i);
            }}
          />
        ))}

        {/* Hover crosshair */}
        {hoveredIdx !== null && histSeries[hoveredIdx] && (
          <line
            x1={xOfDay(histSeries[hoveredIdx].dayNum)}
            x2={xOfDay(histSeries[hoveredIdx].dayNum)}
            y1={Y_TOP}
            y2={Y_BOTTOM}
            stroke={CUSTOM.INK}
            strokeWidth={0.8}
            strokeDasharray="2 3"
            opacity={0.45}
            pointerEvents="none"
          />
        )}
      </svg>

      {/* Historical Day Hover Tooltip */}
      {hoveredPoint && (
        <div className="pointer-events-none absolute left-16 top-2 z-20 rounded-xl border border-[#E5E4E8] bg-white px-3 py-2 text-[12px] shadow-tooltip">
          <div className="flex items-center gap-1.5 font-mono text-[11.5px] font-semibold text-[#71717A]">
            <span>{hoveredPoint.date}</span>
            {hoveredPoint.isPromo && (
              <span
                className="rounded-full px-1.5 py-0.5 text-[10.5px] font-semibold text-[#000000]"
                style={{ backgroundColor: CUSTOM.HERO }}
              >
                {t("card1.legendPromo")}
              </span>
            )}
          </div>
          <div className="mt-1 flex items-baseline justify-between gap-4 tabular-nums">
            <span className="text-[#6E6E73]">{t("card1.tooltipSpend")}</span>
            <span className="font-mono font-semibold text-[#000000]">
              {formatCurrency(hoveredPoint.daySpendAd, currency, 0)}
            </span>
          </div>
          <div className="flex items-baseline justify-between gap-4 tabular-nums">
            <span className="text-[#6E6E73]">{t("card1.tooltipFee")}</span>
            <span className="font-mono font-semibold text-[#000000]">
              {formatFeeRatio(hoveredPoint.cumFeeRatio, 2)}
            </span>
          </div>
        </div>
      )}

      {/* Month-End Anchor Hover Tooltip (mid-month ONLY) */}
      {!isClosed && hoverAnchor && (
        <div className="pointer-events-none absolute bottom-12 right-5 z-20 rounded-xl border border-[#E5E4E8] bg-white px-3.5 py-2.5 text-[12px] shadow-tooltip">
          <div className="flex items-center justify-between gap-3 font-semibold text-[#000000]">
            <span>
              {monthEndLabel} · {focusActionName}
              {activeScenarioLabel ? ` · ${activeScenarioLabel}` : ""}
            </span>
            <span
              className="rounded-full px-1.5 py-0.5 font-mono text-[10.5px] font-bold text-[#000000]"
              style={{ backgroundColor: focusBadgeBg }}
            >
              {focusBadgeText}
            </span>
          </div>
          {isL0 ? (
            <div className="mt-1 font-mono text-[#52525B] tabular-nums">
              {focusRow2}
            </div>
          ) : (
            <div className="mt-1 space-y-0.5 font-mono text-[11.5px] tabular-nums">
              <div className="flex justify-between gap-4 text-[#52525B]">
                <span>P90</span>
                <span>{formatFeeRatio(primHi, 2)}</span>
              </div>
              <div className="flex justify-between gap-4 font-bold text-[#000000]">
                <span>P50</span>
                <span>{formatFeeRatio(primMid, 2)}</span>
              </div>
              <div className="flex justify-between gap-4 text-[#52525B]">
                <span>P10</span>
                <span>{formatFeeRatio(primLo, 2)}</span>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
