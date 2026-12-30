import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../../theme/customTokens";
import type { CanonicalDailyRow } from "../../types/snapshot";
import { formatCompactCurrency, formatCurrency } from "../../utils/format";
import { useChartReveal } from "./useChartReveal";

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

interface Props {
  rows: CanonicalDailyRow[];
  decisionDate: string;
  localCurrency: string;
  promoDates?: Set<string>;
  compact?: boolean;
  replayTick?: number;
}

/**
 * F3 Hairline Area — transcribed from lieflat-chart basics-gallery.html.
 *
 * Geometry:
 * - Individual vertical hairline stems standing from floor to each day's GMV peak.
 * - Soft #C2FF47 acid-lime vertical gradient wash underneath for Ledgerix Insight elegance.
 * - Crisp 1.4px #000000 contour polyline drawn in via stroke-dashoffset.
 * - Peak day & promo days highlighted with #C2FF47 ringed nodes.
 * - Interactive hover crosshair tooltip + click-to-replay reveal.
 *
 * Causal Safety:
 * - Strictly filters same-month rows where date <= decisionDate (no future leakage!).
 */
export function F3HairlineAreaChart({
  rows,
  decisionDate,
  localCurrency,
  promoDates,
  compact = false,
  replayTick = 0,
}: Props) {
  const { t } = useTranslation();
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const isRowPromo = (r: CanonicalDailyRow) =>
    promoDates ? promoDates.has(r.date) : r.is_promo === 1;

  const series = useMemo(() => {
    const ym = decisionDate.slice(0, 7);
    return rows
      .filter((r) => r.date.slice(0, 7) === ym && r.date <= decisionDate)
      .sort((a, b) => a.date.localeCompare(b.date));
  }, [rows, decisionDate]);

  const { containerRef, elapsedMs, replayKey, replay } = useChartReveal(
    MOTION.ENTER_SLOW_MS,
    `${decisionDate}|${series.length}`,
  );

  useEffect(() => {
    if (replayTick > 0) replay();
  }, [replayTick, replay]);

  const pArea = MOTION.cubicOut(clamp01((elapsedMs - 80) / 560));
  const pLine = MOTION.easeStroke(clamp01((elapsedMs - 160) / 760));
  const pDot = MOTION.cubicOut(clamp01((elapsedMs - 680) / 340));

  const maxVal = useMemo(() => {
    if (series.length === 0) return 1;
    return Math.max(1, ...series.map((r) => r.gmv_local));
  }, [series]);

  const peakIdx = useMemo(() => {
    if (series.length === 0) return -1;
    let best = 0;
    for (let i = 1; i < series.length; i++) {
      if (series[i].gmv_local > series[best].gmv_local) best = i;
    }
    return best;
  }, [series]);

  const W = compact ? 360 : 460;
  const H = compact ? 168 : 196;
  const padL = 10;
  const padR = 10;
  const padTop = 28;
  const padBot = 26;
  const chartW = W - padL - padR;
  const chartH = H - padTop - padBot;
  const baseY = padTop + chartH;

  const xOf = (i: number) =>
    series.length <= 1 ? padL + chartW / 2 : padL + (i / (series.length - 1)) * chartW;
  const yOf = (v: number) => baseY - (v / maxVal) * chartH;

  const linePath = useMemo(() => {
    if (series.length === 0) return "";
    return series
      .map((r, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)} ${yOf(r.gmv_local).toFixed(1)}`)
      .join(" ");
  }, [series, maxVal, chartW, chartH]);

  const areaPath = useMemo(() => {
    if (series.length === 0) return "";
    return `${linePath} L${xOf(series.length - 1).toFixed(1)} ${baseY.toFixed(1)} L${xOf(0).toFixed(1)} ${baseY.toFixed(1)} Z`;
  }, [linePath, series, baseY]);

  const gradId = `lx-f3-grad-${replayKey}`;

  if (series.length === 0) {
    return (
      <div className="flex h-36 items-center justify-center rounded-2xl border border-dashed border-[#E5E5EA] text-xs text-[#71717A]">
        —
      </div>
    );
  }

  const firstDay = series[0].date.slice(5);
  const lastDay = series[series.length - 1].date.slice(5);
  const hoveredRow = hoveredIdx !== null ? series[hoveredIdx] : null;

  return (
    <div ref={containerRef} className="relative select-none">
      <div className="mb-1 flex items-center justify-end gap-2">
        <span className="rounded bg-white/55 px-1.5 py-0.5 font-mono text-[11px] font-medium uppercase leading-none text-[#71717A]">
          {localCurrency}
        </span>
        <div className="flex items-center gap-1.5 text-[11.5px] text-[#5B6354]">
          <span
            className="inline-block h-2 w-2 rounded-full border border-[#000000]"
            style={{ backgroundColor: CUSTOM.HERO }}
          />
          {t("card2.p2PromoLegend")}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full cursor-pointer overflow-visible"
        role="img"
        aria-label={t("card2.p2Title")}
        onClick={replay}
        onMouseLeave={() => setHoveredIdx(null)}
      >
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={CUSTOM.HERO} stopOpacity="0.42" />
            <stop offset="100%" stopColor={CUSTOM.HERO} stopOpacity="0.02" />
          </linearGradient>
        </defs>

        {/* Baseline ledger hairline */}
        <line
          x1={padL}
          y1={baseY}
          x2={W - padR}
          y2={baseY}
          stroke={CUSTOM.INK}
          strokeWidth={0.8}
          opacity={0.25}
        />

        {/* Soft lime gradient wash underneath */}
        <path
          d={areaPath}
          fill={`url(#${gradId})`}
          opacity={pArea}
        />

        {/* Lieflat F3 Hairline Area: one crisp vertical stem per day from floor to peak */}
        {series.map((r, i) => {
          const x = xOf(i);
          const yTarget = yOf(r.gmv_local);
          const isPeak = i === peakIdx;
          const isPromo = isRowPromo(r);
          const delay = Math.min(i * MOTION.STAGGER_DAY_MS, 380);
          const stemProgress = MOTION.cubicOut(clamp01((elapsedMs - delay) / 280));
          const yCurrent = baseY - (baseY - yTarget) * stemProgress;
          const isHovered = hoveredIdx === i;

          return (
            <line
              key={r.date}
              x1={x}
              y1={baseY}
              x2={x}
              y2={yCurrent}
              stroke={isHovered || isPeak || isPromo ? CUSTOM.INK : CUSTOM.INK_SUB}
              strokeWidth={isHovered ? 1.5 : isPeak || isPromo ? 1.15 : 0.65}
              opacity={isHovered ? 1 : isPeak ? 0.95 : isPromo ? 0.78 : 0.28}
            />
          );
        })}

        {/* Crisp 1.4px contour polyline with draw-in stroke-dashoffset */}
        <path
          d={linePath}
          fill="none"
          stroke={CUSTOM.INK}
          strokeWidth={1.4}
          strokeLinejoin="round"
          strokeLinecap="round"
          pathLength={1}
          strokeDasharray="1"
          strokeDashoffset={1 - pLine}
          opacity={pLine > 0.002 ? 1 : 0}
        />

        {/* Promo ticks & peak ringed dot */}
        {series.map((r, i) => {
          const isPeak = i === peakIdx;
          const isPromo = isRowPromo(r);
          const isHovered = hoveredIdx === i;
          if (!isPeak && !isPromo && !isHovered) return null;

          const x = xOf(i);
          const y = yOf(r.gmv_local);
          return (
            <g key={`dot-${r.date}`} opacity={pDot}>
              <circle
                cx={x}
                cy={y}
                r={(isPeak || isHovered ? 4.3 : 3.1) * pDot}
                fill={CUSTOM.HERO}
                stroke={CUSTOM.INK}
                strokeWidth={1.25}
              />
              {isPeak && hoveredIdx === null && (
                <text
                  x={Math.min(W - 34, Math.max(34, x))}
                  y={Math.max(12, y - 9)}
                  textAnchor="middle"
                  fontSize={12}
                  fontWeight={700}
                  fill={CUSTOM.INK}
                  className="tabular-nums"
                  style={{
                    paintOrder: "stroke",
                    stroke: "#F4FBE7",
                    strokeWidth: 3.5,
                  }}
                >
                  {formatCompactCurrency(r.gmv_local, localCurrency)}
                </text>
              )}
            </g>
          );
        })}

        {/* Interactive hover crosshair */}
        {hoveredIdx !== null && hoveredRow && (
          <line
            x1={xOf(hoveredIdx)}
            y1={padTop - 4}
            x2={xOf(hoveredIdx)}
            y2={baseY}
            stroke={CUSTOM.INK}
            strokeWidth={0.75}
            strokeDasharray="2 2.5"
            opacity={0.45}
          />
        )}

        {/* Date anchors */}
        <text x={padL} y={H - 4} fontSize={12} fontFamily="JetBrains Mono, ui-monospace, monospace" fill={CUSTOM.INSIGHT_MUTED}>
          {firstDay}
        </text>
        <text
          x={W - padR}
          y={H - 4}
          textAnchor="end"
          fontSize={12}
          fontFamily="JetBrains Mono, ui-monospace, monospace"
          fill={CUSTOM.INSIGHT_MUTED}
        >
          {lastDay}
        </text>

        {/* Invisible per-day hit zones */}
        {series.map((r, i) => {
          const hitW = series.length <= 1 ? chartW : chartW / (series.length - 1);
          return (
            <rect
              key={`hit-${r.date}`}
              x={xOf(i) - hitW / 2}
              y={padTop - 8}
              width={Math.max(8, hitW)}
              height={chartH + 14}
              fill="transparent"
              onMouseEnter={() => setHoveredIdx(i)}
            />
          );
        })}
      </svg>

      {hoveredRow && (
        <div
          className="pointer-events-none absolute left-2 top-7 z-10 rounded-xl border border-[#E5E7EB] bg-white px-3 py-2 text-xs shadow-tooltip"
        >
          <div className="flex items-center gap-1.5 text-[10.5px] font-semibold text-[#71717A]">
            <span>{hoveredRow.date}</span>
            {isRowPromo(hoveredRow) && (
              <span
                className="rounded-full px-1.5 py-0.5 text-[9.5px] font-semibold text-[#000000]"
                style={{ backgroundColor: CUSTOM.HERO }}
              >
                {t("card2.p2PromoLegend")}
              </span>
            )}
          </div>
          <div className="mt-0.5 text-[14px] font-medium text-[#000000] tabular-nums">
            {formatCurrency(hoveredRow.gmv_local, localCurrency, 0)}
          </div>
        </div>
      )}
    </div>
  );
}
