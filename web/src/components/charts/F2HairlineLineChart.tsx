import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../../theme/customTokens";
import type { OriginBacktestResult } from "../../types/snapshot";
import { formatNumber } from "../../utils/format";
import { useChartReveal } from "./useChartReveal";

interface Props {
  results: OriginBacktestResult[];
}

/**
 * F2 Hairline Line — transcribed from lieflat-chart basics-gallery.html.
 *
 * Geometry:
 * - Calendar/origin barcode floor ticks along the baseline.
 * - Three crisp polyline series:
 *     Baseline 0: dashed muted gray (#A1A1AA)
 *     Baseline 1: thin slate (#6E6E73)
 *     Proposed v1.6: 1.6px #000000 + #C2FF47 acid-lime nodes
 * - Hollow markers mark is_l0_trigger origins.
 * - Draw-in stroke-dashoffset animation + click-to-replay + hover crosshair tooltip.
 */
export function F2HairlineLineChart({ results }: Props) {
  const { t } = useTranslation();
  const { containerRef, progress, replay } = useChartReveal(MOTION.ENTER_MS);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const maxErr = useMemo(() => {
    const vals: number[] = [];
    for (const r of results) {
      if (r.b0_abs_error_pp !== null) vals.push(r.b0_abs_error_pp);
      if (r.b1_abs_error_pp !== null) vals.push(r.b1_abs_error_pp);
      if (r.proposed_abs_error_pp !== null) vals.push(r.proposed_abs_error_pp);
    }
    return vals.length === 0 ? 1 : Math.max(0.5, ...vals) * 1.15;
  }, [results]);

  if (results.length === 0) {
    return (
      <div className="flex h-36 items-center justify-center rounded-2xl border border-dashed border-[#E5E5EA] text-xs text-[#71717A]">
        —
      </div>
    );
  }

  const W = 500;
  const H = 224;
  const padL = 34;
  const padR = 16;
  const padTop = 22;
  const padBot = 36;
  const chartW = W - padL - padR;
  const chartH = H - padTop - padBot;
  const baseY = padTop + chartH;

  const xOf = (i: number) =>
    results.length === 1 ? padL + chartW / 2 : padL + (i / (results.length - 1)) * chartW;
  const yOf = (v: number) => baseY - (v / maxErr) * chartH;

  const buildPath = (getter: (r: OriginBacktestResult) => number | null) => {
    let d = "";
    let penDown = false;
    results.forEach((r, i) => {
      const v = getter(r);
      if (v === null || !Number.isFinite(v)) {
        penDown = false;
        return;
      }
      d += `${penDown ? "L" : "M"}${xOf(i).toFixed(1)} ${yOf(v).toFixed(1)} `;
      penDown = true;
    });
    return d.trim();
  };

  const pB0 = buildPath((r) => r.b0_abs_error_pp);
  const pB1 = buildPath((r) => r.b1_abs_error_pp);
  const pProp = buildPath((r) => r.proposed_abs_error_pp);

  const yTicks = [0, maxErr * 0.5, maxErr];
  const hovered = hoveredIdx !== null ? results[hoveredIdx] : null;
  const slotW = results.length <= 1 ? chartW : chartW / (results.length - 1);

  return (
    <div ref={containerRef} className="relative select-none">
      {/* Compact legend matching Ledgerix polish */}
      <div className="mb-2 flex flex-wrap items-center gap-3 text-[11px] text-[#6E6E73]">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-3 border-t border-dashed border-[#A1A1AA]" />
          {t("enums.model.baseline0")}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-3 bg-[#6E6E73]" />
          {t("enums.model.baseline1")}
        </span>
        <span className="inline-flex items-center gap-1.5 font-medium text-[#000000]">
          <span
            className="inline-block h-2 w-2 rounded-full border border-[#000000]"
            style={{ backgroundColor: CUSTOM.HERO }}
          />
          {t("enums.model.proposed")}
        </span>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full cursor-pointer overflow-visible"
        role="img"
        aria-label={t("evidence.errorChartTitle")}
        onClick={replay}
        onMouseLeave={() => setHoveredIdx(null)}
      >
        {/* Horizontal ledger guide lines */}
        {yTicks.map((tv, idx) => {
          const y = yOf(tv);
          return (
            <g key={idx}>
              <line
                x1={padL}
                y1={y}
                x2={W - padR}
                y2={y}
                stroke={idx === 0 ? CUSTOM.INK_SUB : CUSTOM.HAIRLINE}
                strokeWidth={idx === 0 ? 0.85 : 0.65}
                opacity={idx === 0 ? 0.35 : 0.9}
              />
              <text
                x={padL - 6}
                y={y + 3}
                textAnchor="end"
                fontSize={9}
                fontWeight={500}
                fill={CUSTOM.MUTED}
                className="tabular-nums"
              >
                {formatNumber(tv, 1)}
              </text>
            </g>
          );
        })}

        {/* Lieflat F2 barcode floor ticks: one hairline tick per origin */}
        {results.map((r, i) => {
          const x = xOf(i);
          return (
            <line
              key={`tick-${r.tau_day}`}
              x1={x}
              y1={baseY}
              x2={x}
              y2={baseY - (r.is_l0_trigger ? 9 : 6)}
              stroke={r.is_l0_trigger ? CUSTOM.INK : CUSTOM.FAINT}
              strokeWidth={r.is_l0_trigger ? 1.1 : 0.7}
            />
          );
        })}

        {/* Baseline 0 (dashed muted gray) */}
        {pB0 && (
          <path
            d={pB0}
            fill="none"
            stroke={CUSTOM.FAINT}
            strokeWidth={1.2}
            strokeDasharray="4 3"
            pathLength={1}
            opacity={progress}
          />
        )}

        {/* Baseline 1 (thin slate) */}
        {pB1 && (
          <path
            d={pB1}
            fill="none"
            stroke={CUSTOM.MUTED}
            strokeWidth={1.2}
            pathLength={1}
            strokeDasharray="1"
            strokeDashoffset={1 - progress}
          />
        )}

        {/* Proposed v1.6 (crisp 1.6px #000000) */}
        {pProp && (
          <path
            d={pProp}
            fill="none"
            stroke={CUSTOM.INK}
            strokeWidth={1.7}
            strokeLinejoin="round"
            pathLength={1}
            strokeDasharray="1"
            strokeDashoffset={1 - progress}
          />
        )}

        {/* Hover crosshair */}
        {hoveredIdx !== null && (
          <line
            x1={xOf(hoveredIdx)}
            y1={padTop}
            x2={xOf(hoveredIdx)}
            y2={baseY}
            stroke={CUSTOM.INK}
            strokeWidth={0.75}
            strokeDasharray="2 2.5"
            opacity={0.4}
          />
        )}

        {/* Nodes: hollow for L0 trigger origins, #C2FF47 ringed for Proposed non-L0 */}
        {results.map((r, i) => {
          const x = xOf(i);
          const isHov = hoveredIdx === i;
          const dotOpacity = Math.max(0, Math.min(1, (progress - 0.35) / 0.65));
          return (
            <g key={`nodes-${r.tau_day}`} opacity={dotOpacity}>
              {r.b0_abs_error_pp !== null && (
                <circle
                  cx={x}
                  cy={yOf(r.b0_abs_error_pp)}
                  r={isHov ? 3.5 : 2.2}
                  fill={r.is_l0_trigger ? CUSTOM.CARD : CUSTOM.FAINT}
                  stroke={CUSTOM.FAINT}
                  strokeWidth={1.1}
                />
              )}
              {r.b1_abs_error_pp !== null && (
                <circle
                  cx={x}
                  cy={yOf(r.b1_abs_error_pp)}
                  r={isHov ? 3.5 : 2.2}
                  fill={r.is_l0_trigger ? CUSTOM.CARD : CUSTOM.MUTED}
                  stroke={CUSTOM.MUTED}
                  strokeWidth={1.1}
                />
              )}
              {r.proposed_abs_error_pp !== null && (
                <circle
                  cx={x}
                  cy={yOf(r.proposed_abs_error_pp)}
                  r={isHov ? 4.8 : 3.6}
                  fill={r.is_l0_trigger ? CUSTOM.CARD : CUSTOM.HERO}
                  stroke={CUSTOM.INK}
                  strokeWidth={1.35}
                />
              )}

              {/* X-axis origin label */}
              <text
                x={x}
                y={baseY + 16}
                textAnchor="middle"
                fontSize={9}
                fontWeight={isHov || r.is_l0_trigger ? 700 : 500}
                fill={r.is_l0_trigger ? CUSTOM.INK : CUSTOM.MUTED}
                className="tabular-nums"
              >
                D{r.tau_day}
              </text>
              {r.is_l0_trigger && (
                <text
                  x={x}
                  y={baseY + 27}
                  textAnchor="middle"
                  fontSize={7.5}
                  fontWeight={700}
                  fill={CUSTOM.INK_SUB}
                >
                  {t("evidence.l0Marker")}
                </text>
              )}

              {/* Invisible hover column */}
              <rect
                x={x - Math.max(12, slotW / 2)}
                y={padTop - 6}
                width={Math.max(24, slotW)}
                height={chartH + 34}
                fill="transparent"
                onMouseEnter={() => setHoveredIdx(i)}
              />
            </g>
          );
        })}
      </svg>

      {hovered && (
        <div className="pointer-events-none absolute right-2 top-8 z-10 rounded-xl border border-[#E5E7EB] bg-white px-3 py-2 text-xs shadow-tooltip">
          <div className="flex items-center gap-1.5 text-[10.5px] font-semibold text-[#71717A]">
            <span>
              {t("evidence.originPrefix")}
              {hovered.tau_day} ({hovered.decision_date})
            </span>
            {hovered.is_l0_trigger && (
              <span className="rounded-full bg-[#EFEFF2] px-1.5 py-0.5 text-[9px] font-bold text-[#000000]">
                L0
              </span>
            )}
          </div>
          <div className="mt-1 space-y-0.5 text-[11px] tabular-nums">
            <div className="flex items-center justify-between gap-4 text-[#6E6E73]">
              <span>{t("enums.model.baseline0")}</span>
              <span>{hovered.b0_abs_error_pp !== null ? `${formatNumber(hovered.b0_abs_error_pp, 2)} pp` : "—"}</span>
            </div>
            <div className="flex items-center justify-between gap-4 text-[#3A3A3C]">
              <span>{t("enums.model.baseline1")}</span>
              <span>{hovered.b1_abs_error_pp !== null ? `${formatNumber(hovered.b1_abs_error_pp, 2)} pp` : "—"}</span>
            </div>
            <div className="flex items-center justify-between gap-4 font-semibold text-[#000000]">
              <span>{t("enums.model.proposed")}</span>
              <span>
                {hovered.proposed_abs_error_pp !== null
                  ? `${formatNumber(hovered.proposed_abs_error_pp, 2)} pp`
                  : "—"}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
