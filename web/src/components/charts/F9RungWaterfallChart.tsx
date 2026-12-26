import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../../theme/customTokens";
import type { DecisionSnapshot } from "../../types/snapshot";
import { formatCompactCurrency, formatCurrency } from "../../utils/format";
import { useChartReveal } from "./useChartReveal";

interface Props {
  snapshot: DecisionSnapshot;
  compact?: boolean;
}

interface WaterfallItem {
  id: string;
  label: string;
  value: number;
  base: number;
  top: number;
  tone: "spent" | "soft" | "pace" | "cap" | "quota";
  isCumulative: boolean;
}

/**
 * F9 Rung Waterfall — transcribed from lieflat-chart basics-gallery.html.
 *
 * Geometry:
 * - Each bar is a crisp ladder of horizontal rungs spaced evenly.
 * - Dashed hairline step hand-offs link sequential budget steps.
 * - Acid-lime (#C2FF47) highlight caps with #000000 ink strokes mark remaining headroom.
 * - Click chart to replay reveal animation; respects prefers-reduced-motion.
 *
 * SSOT Red Line:
 * - Every displayed numeric label is read verbatim from DecisionSnapshot.
 */
export function F9RungWaterfallChart({ snapshot, compact = false }: Props) {
  const { t } = useTranslation();
  const { containerRef, progress, replay } = useChartReveal(MOTION.ENTER_MS);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const currency = snapshot.meta.display_currency;
  const obsSpend = Math.max(0, snapshot.q1_status.obs_spend);
  const remSoft = Math.max(0, snapshot.meta.budget_state.remaining_soft_budget);
  const remPace = Math.max(0, snapshot.q1_status.status_quo.rem_spend_plan);
  const monthlyQuota = snapshot.meta.budget_state.monthly_budget_quota;
  const approvedCap = Math.max(0, snapshot.q4_pivot.approved_budget_cap);

  const items: WaterfallItem[] = useMemo(() => {
    const list: WaterfallItem[] = [
      {
        id: "spent",
        label: t("q1.waterfallSpent"),
        value: obsSpend,
        base: 0,
        top: obsSpend,
        tone: "spent",
        isCumulative: true,
      },
      {
        id: "soft_rem",
        label: t("q1.waterfallSoftRem"),
        value: remSoft,
        base: obsSpend,
        top: obsSpend + remSoft,
        tone: "soft",
        isCumulative: false,
      },
      {
        id: "pace_rem",
        label: t("q1.waterfallPaceRem"),
        value: remPace,
        base: 0,
        top: remPace,
        tone: "pace",
        isCumulative: true,
      },
    ];

    if (approvedCap > 0) {
      list.push({
        id: "approved_cap",
        label: t("q1.waterfallCap"),
        value: approvedCap,
        base: 0,
        top: approvedCap,
        tone: "cap",
        isCumulative: true,
      });
    } else if (monthlyQuota !== null && monthlyQuota > 0) {
      list.push({
        id: "monthly_quota",
        label: t("q1.waterfallQuota"),
        value: monthlyQuota,
        base: 0,
        top: monthlyQuota,
        tone: "quota",
        isCumulative: true,
      });
    }

    return list;
  }, [approvedCap, monthlyQuota, obsSpend, remPace, remSoft, t]);

  const maxVal = Math.max(
    1,
    ...items.map((it) => it.top),
    monthlyQuota ?? 0,
  );

  const W = compact ? 420 : 480;
  const H = compact ? 200 : 228;
  const padL = 16;
  const padR = 16;
  const padTop = 32;
  const padBot = 36;
  const chartW = W - padL - padR;
  const chartH = H - padTop - padBot;
  const baseY = padTop + chartH;
  const yOf = (v: number) => baseY - (v / maxVal) * chartH;

  const colCount = items.length;
  const slotW = chartW / Math.max(1, colCount);
  const hw = Math.min(22, slotW * 0.24);
  const rungStep = 5.2;

  // Ledger background horizontal hairlines
  const gridTicks = [0, 0.25, 0.5, 0.75, 1];

  // Deterministic pseudo-random wobble matching lieflat-chart mono-tokens.js
  const rnd = (i: number, k: number) =>
    Math.abs(((i * 73856093) ^ (k * 19349663)) % 1000) / 1000;

  return (
    <div ref={containerRef} className="relative select-none">
      <div className="mb-2 flex items-center justify-between gap-2">
        <span className="ledgerix-micro-label">{t("q1.waterfallTitle")}</span>
        <span className="text-[11px] text-[#71717A]">{t("q1.replayHint")}</span>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full cursor-pointer overflow-visible"
        role="img"
        aria-label={t("q1.waterfallTitle")}
        onClick={replay}
      >
        {/* Subtle ledger paper horizontal hairlines */}
        {gridTicks.map((ratio, idx) => {
          const y = baseY - ratio * chartH;
          return (
            <line
              key={idx}
              x1={padL}
              y1={y}
              x2={W - padR}
              y2={y}
              stroke={idx === 0 ? CUSTOM.INK_SUB : CUSTOM.HAIRLINE}
              strokeWidth={idx === 0 ? 0.9 : 0.65}
              opacity={idx === 0 ? 0.35 : 0.9}
            />
          );
        })}

        {/* Rung columns & dashed step hand-off connectors */}
        {items.map((item, i) => {
          const cx = padL + slotW * (i + 0.5);
          const yBase = yOf(item.base);
          const yTop = yOf(item.top);
          const colHeight = Math.max(0, yBase - yTop);
          const totalRungs = Math.max(
            item.value > 0 ? 2 : 0,
            Math.round(colHeight / rungStep),
          );

          // Staggered progress slice per column
          const colStart = i * 0.12;
          const localP = Math.max(0, Math.min(1, (progress - colStart) / (1 - Math.min(0.45, colStart))));
          const visibleRungs = Math.floor(totalRungs * localP);

          const isHovered = hoveredIdx === i;
          const isSoftLime = item.tone === "soft";
          const isPace = item.tone === "pace";
          const isCap = item.tone === "cap";

          // Step hand-off from Spent MTD → Remaining Soft Budget
          const showConnector = i === 0 && items.length > 1;
          const nextCx = padL + slotW * (i + 1.5);

          return (
            <g
              key={item.id}
              onMouseEnter={() => setHoveredIdx(i)}
              onMouseLeave={() => setHoveredIdx(null)}
              className="transition-opacity duration-150"
              style={{ opacity: hoveredIdx === null || isHovered ? 1 : 0.45 }}
            >
              {/* Soft acid-lime highlight pill behind Remaining Soft Budget */}
              {isSoftLime && item.value > 0 && localP > 0 && (
                <rect
                  x={cx - hw - 5}
                  y={yBase - colHeight * localP - 4}
                  width={(hw + 5) * 2}
                  height={colHeight * localP + 8}
                  rx={8}
                  fill={CUSTOM.HERO}
                  fillOpacity={0.32}
                />
              )}

              {/* Stacked crisp horizontal rungs */}
              {Array.from({ length: visibleRungs }).map((_, k) => {
                const y = yBase - k * rungStep - 2;
                if (y < yTop - 1) return null;
                const wobble = hw - 1.6 + rnd(k + 1, i + 2) * 3.0;
                const stroke = isSoftLime
                  ? CUSTOM.INK
                  : isPace
                    ? CUSTOM.MUTED
                    : isCap
                      ? CUSTOM.HERO_DARK_TEXT
                      : CUSTOM.INK;
                const dashed = isPace;
                return (
                  <line
                    key={k}
                    x1={cx - wobble}
                    y1={y}
                    x2={cx + wobble}
                    y2={y}
                    stroke={stroke}
                    strokeWidth={isSoftLime ? 1.35 : 1.15}
                    strokeLinecap="round"
                    strokeDasharray={dashed ? "3 2.6" : undefined}
                    opacity={dashed ? 0.8 : 0.58 + rnd(k + 3, i + 5) * 0.42}
                  />
                );
              })}

              {/* Small lime terminal marker dot on top of active rungs */}
              {isSoftLime && item.value > 0 && localP > 0.7 && (
                <circle
                  cx={cx}
                  cy={yTop - 2}
                  r={3}
                  fill={CUSTOM.HERO}
                  stroke={CUSTOM.INK}
                  strokeWidth={1.1}
                />
              )}

              {/* Dashed hand-off connector from Spent MTD top to Soft Rem base */}
              {showConnector && (
                <line
                  x1={cx + hw + 3}
                  y1={yTop}
                  x2={nextCx - hw - 5}
                  y2={yTop}
                  stroke={CUSTOM.FAINT}
                  strokeWidth={0.9}
                  strokeDasharray="2.5 3"
                  opacity={Math.max(0, Math.min(1, (localP - 0.35) / 0.65))}
                />
              )}

              {/* Invisible wide hover target */}
              <rect
                x={cx - slotW * 0.44}
                y={padTop}
                width={slotW * 0.88}
                height={chartH + padBot - 4}
                fill="transparent"
              />

              {/* Direct numeric label above rung stack (verbatim!) */}
              <text
                x={cx}
                y={Math.max(14, (isSoftLime ? yTop - 9 : yTop - 8))}
                textAnchor="middle"
                fontSize={11.5}
                fontWeight={600}
                fill={isPace ? CUSTOM.INK_SUB : CUSTOM.INK}
                className="tabular-nums"
                opacity={Math.max(0, Math.min(1, (localP - 0.25) / 0.5))}
              >
                {formatCompactCurrency(item.value, currency)}
              </text>

              {/* Category label below baseline */}
              <text
                x={cx}
                y={baseY + 18}
                textAnchor="middle"
                fontSize={9.5}
                fontWeight={600}
                letterSpacing="0.03em"
                fill={isHovered ? CUSTOM.INK : CUSTOM.MUTED}
              >
                {item.label}
              </text>
            </g>
          );
        })}
      </svg>

      {/* Floating white tooltip card */}
      {hoveredIdx !== null && items[hoveredIdx] && (
        <div
          className="pointer-events-none absolute right-2 top-8 z-10 rounded-xl border border-[#E5E7EB] bg-white px-3 py-2 text-xs shadow-tooltip"
          style={{ minWidth: 148 }}
        >
          <div className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#71717A]">
            {items[hoveredIdx].label}
          </div>
          <div className="mt-0.5 text-[15px] font-medium text-[#000000] tabular-nums">
            {formatCurrency(items[hoveredIdx].value, currency, 0)}
          </div>
        </div>
      )}
    </div>
  );
}
