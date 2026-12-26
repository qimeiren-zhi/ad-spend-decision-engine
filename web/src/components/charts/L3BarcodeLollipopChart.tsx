import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../../theme/customTokens";
import type { DailyAllocation } from "../../types/snapshot";
import { formatCompactCurrency, formatCurrency, formatNumber } from "../../utils/format";
import { useChartReveal } from "./useChartReveal";

interface Props {
  plan: DailyAllocation[];
  currency: string;
  compact?: boolean;
}

/**
 * L3 Barcode Lollipop — transcribed from lieflat-chart lupi-gallery.html.
 *
 * Geometry:
 * - Full-height hairline "barcode" calendar backdrop (one 0.7px line per day).
 * - Crisp vertical pill-cap stems from baseline to allocated spend.
 * - #C2FF47 acid-lime ringed dots for promo / peak days (psi > 1.05).
 * - Minimum-spacing anti-collision top labels for top peaks.
 * - Staggered stem grow animation + click-to-replay + hover tooltip.
 */
export function L3BarcodeLollipopChart({ plan, currency, compact = false }: Props) {
  const { t } = useTranslation();
  const { containerRef, progress, replay } = useChartReveal(MOTION.ENTER_SLOW_MS);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const maxSpend = useMemo(() => {
    if (plan.length === 0) return 1;
    return Math.max(1, ...plan.map((d) => d.spend));
  }, [plan]);

  // Top-3 peaks kept at least 3 days apart (adapted from lupi-gallery min-gap rule)
  const labeledIndices = useMemo(() => {
    const minGap = plan.length > 14 ? 4 : 2;
    const sorted = [...plan.keys()].sort((a, b) => plan[b].spend - plan[a].spend);
    const chosen: number[] = [];
    for (const idx of sorted) {
      if (chosen.every((c) => Math.abs(c - idx) >= minGap)) {
        chosen.push(idx);
      }
      if (chosen.length >= (compact ? 2 : 3)) break;
    }
    return new Set(chosen);
  }, [plan, compact]);

  if (plan.length === 0) {
    return (
      <div className="flex h-36 items-center justify-center rounded-2xl border border-dashed border-[#E5E5EA] text-xs text-[#71717A]">
        {t("q4.noPlan")}
      </div>
    );
  }

  const W = compact ? 380 : 620;
  const H = compact ? 186 : 216;
  const padL = 16;
  const padR = 16;
  const padTop = 30;
  const padBot = 30;
  const chartW = W - padL - padR;
  const chartH = H - padTop - padBot;
  const baseY = padTop + chartH;

  const xOf = (i: number) =>
    plan.length === 1 ? padL + chartW / 2 : padL + (i / (plan.length - 1)) * chartW;
  const yOf = (spend: number) => baseY - (spend / maxSpend) * chartH;

  const hoveredItem = hoveredIdx !== null ? plan[hoveredIdx] : null;
  const slotW = plan.length <= 1 ? chartW : chartW / (plan.length - 1);

  return (
    <div ref={containerRef} className="relative select-none">
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
        <span className="ledgerix-micro-label">{t("q4.allocationChartTitle")}</span>
        <div className="flex items-center gap-3 text-[11px] text-[#6E6E73]">
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-1.5 w-1.5 rounded-full bg-[#000000]" />
            {t("q4.allocationSpend")}
          </span>
          <span className="inline-flex items-center gap-1">
            <span
              className="inline-block h-2 w-2 rounded-full border border-[#000000]"
              style={{ backgroundColor: CUSTOM.HERO }}
            />
            {t("q4.promoPeakTag")}
          </span>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full cursor-pointer overflow-visible"
        role="img"
        aria-label={t("q4.allocationChartTitle")}
        onClick={replay}
        onMouseLeave={() => setHoveredIdx(null)}
      >
        {/* Full-height barcode hairline field: one hairline per calendar day */}
        {plan.map((item, i) => {
          const x = xOf(i);
          return (
            <line
              key={`grid-${item.date}`}
              x1={x}
              y1={padTop - 4}
              x2={x}
              y2={baseY}
              stroke={CUSTOM.HAIRLINE}
              strokeWidth={0.75}
            />
          );
        })}

        {/* Baseline ledger hairline */}
        <line
          x1={padL - 4}
          y1={baseY}
          x2={W - padR + 4}
          y2={baseY}
          stroke={CUSTOM.INK}
          strokeWidth={0.9}
          opacity={0.3}
        />

        {/* Lollipop stems & dots with staggered reveal */}
        {plan.map((item, i) => {
          const x = xOf(i);
          const isPeakPromo = item.psi > 1.05;
          const isLabeled = labeledIndices.has(i);
          const isHovered = hoveredIdx === i;

          const start = (i / Math.max(1, plan.length)) * 0.35;
          const localP = Math.max(0, Math.min(1, (progress - start) / (1 - start)));
          const yTarget = yOf(item.spend);
          const yCurrent = baseY - (baseY - yTarget) * localP;

          return (
            <g
              key={item.date}
              style={{ opacity: hoveredIdx === null || isHovered ? 1 : 0.42 }}
              className="transition-opacity duration-150"
            >
              {/* Crisp vertical hairline stem with pill cap */}
              <line
                x1={x}
                y1={baseY}
                x2={x}
                y2={yCurrent}
                stroke={isPeakPromo || isHovered ? CUSTOM.INK : CUSTOM.INK_SUB}
                strokeWidth={isHovered ? 2 : isPeakPromo ? 1.45 : 0.95}
                strokeLinecap="round"
              />

              {/* Terminal dot */}
              {localP > 0.1 && (
                <circle
                  cx={x}
                  cy={yCurrent}
                  r={isHovered ? 5.2 : isPeakPromo ? 4.4 : 2.9}
                  fill={isPeakPromo ? CUSTOM.HERO : CUSTOM.INK}
                  stroke={isPeakPromo ? CUSTOM.INK : "none"}
                  strokeWidth={isPeakPromo ? 1.2 : 0}
                />
              )}

              {/* Anti-collision top peak labels */}
              {isLabeled && localP > 0.72 && (
                <text
                  x={Math.min(W - 28, Math.max(28, x))}
                  y={Math.max(13, yTarget - 10)}
                  textAnchor="middle"
                  fontSize={9.5}
                  fontWeight={700}
                  fill={CUSTOM.INK}
                  className="tabular-nums"
                  style={{
                    paintOrder: "stroke",
                    stroke: CUSTOM.CARD,
                    strokeWidth: 3.5,
                  }}
                >
                  {formatCompactCurrency(item.spend, currency)}
                </text>
              )}

              {/* Invisible generous hit target */}
              <rect
                x={x - Math.max(6, slotW / 2)}
                y={padTop - 8}
                width={Math.max(12, slotW)}
                height={chartH + 20}
                fill="transparent"
                onMouseEnter={() => setHoveredIdx(i)}
              />
            </g>
          );
        })}

        {/* First, middle, last date labels */}
        <text x={padL} y={H - 7} fontSize={9} fontWeight={600} fill={CUSTOM.MUTED}>
          {plan[0].date.slice(5)}
        </text>
        {plan.length >= 5 && (
          <text
            x={xOf(Math.floor(plan.length / 2))}
            y={H - 7}
            textAnchor="middle"
            fontSize={9}
            fontWeight={600}
            fill={CUSTOM.MUTED}
          >
            {plan[Math.floor(plan.length / 2)].date.slice(5)}
          </text>
        )}
        <text
          x={W - padR}
          y={H - 7}
          textAnchor="end"
          fontSize={9}
          fontWeight={600}
          fill={CUSTOM.MUTED}
        >
          {plan[plan.length - 1].date.slice(5)}
        </text>
      </svg>

      {hoveredItem && (
        <div className="pointer-events-none absolute right-2 top-8 z-10 rounded-xl border border-[#E5E7EB] bg-white px-3 py-2 text-xs shadow-tooltip">
          <div className="flex items-center gap-1.5 text-[10.5px] font-semibold text-[#71717A]">
            <span>{hoveredItem.date}</span>
            {hoveredItem.psi > 1.05 && (
              <span
                className="rounded-full px-1.5 py-0.5 text-[9.5px] font-semibold text-[#000000]"
                style={{ backgroundColor: CUSTOM.HERO }}
              >
                {t("q4.promoPeakTag")}
              </span>
            )}
          </div>
          <div className="mt-0.5 text-[14px] font-medium text-[#000000] tabular-nums">
            {formatCurrency(hoveredItem.spend, currency, 0)}
          </div>
          <div className="mt-0.5 text-[11px] text-[#6E6E73] tabular-nums">
            {t("q4.allocationPsi")}: {formatNumber(hoveredItem.psi, 2)}×
          </div>
        </div>
      )}
    </div>
  );
}
