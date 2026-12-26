import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../../theme/customTokens";
import type { FeeRatioValue, StatusQuoProjection } from "../../types/snapshot";
import { formatFeeRatio } from "../../utils/format";
import { useChartReveal } from "./useChartReveal";

interface Props {
  statusQuo: StatusQuoProjection;
  targetFeeRatio: number;
  isL0: boolean;
}

function toFinite(v: FeeRatioValue | null | undefined): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  return null;
}

/**
 * Clean hairline SVG range capsule showing Status-Quo [P10, P50, P90]
 * (or L0 deterministic interval) against the dashed target fee-ratio line.
 *
 * SSOT Red Line: Pure verbatim plotting of StatusQuoProjection & targetFeeRatio.
 */
export function StatusQuoRangeChart({ statusQuo, targetFeeRatio, isL0 }: Props) {
  const { t } = useTranslation();
  const { containerRef, progress, replay } = useChartReveal(MOTION.ENTER_MS);

  const detLo = toFinite(statusQuo.deterministic_fee_ratio_range?.[0]);
  const detHi = toFinite(statusQuo.deterministic_fee_ratio_range?.[1]);

  const lo = isL0 ? detLo : toFinite(statusQuo.fee_ratio_p10);
  const mid = isL0 ? null : toFinite(statusQuo.fee_ratio_p50);
  const hi = isL0 ? detHi : toFinite(statusQuo.fee_ratio_p90);

  const rawPoints = [targetFeeRatio, lo, mid, hi].filter(
    (v): v is number => v !== null && Number.isFinite(v),
  );

  const hasInf =
    statusQuo.fee_ratio_p10 === "INF" ||
    statusQuo.fee_ratio_p50 === "INF" ||
    statusQuo.fee_ratio_p90 === "INF" ||
    statusQuo.deterministic_fee_ratio_range?.[0] === "INF" ||
    statusQuo.deterministic_fee_ratio_range?.[1] === "INF";

  if (rawPoints.length === 0) {
    return (
      <div className="rounded-2xl border border-[#EAE9EC] bg-[#F5F5F7] px-4 py-3 text-xs text-[#6E6E73]">
        {hasInf ? `${t("q1.chartRangeLabel")}: ∞` : "—"}
      </div>
    );
  }

  const rawMin = Math.min(...rawPoints);
  const rawMax = Math.max(...rawPoints);
  const span = Math.max(0.02, rawMax - rawMin);
  const domainMin = Math.max(0, rawMin - span * 0.25);
  const domainMax = rawMax + span * 0.25;

  const W = 460;
  const H = 86;
  const padL = 16;
  const padR = 16;
  const trackY = 44;
  const trackW = W - padL - padR;

  const xOf = (v: number) =>
    padL + ((v - domainMin) / Math.max(1e-6, domainMax - domainMin)) * trackW;

  const targetX = xOf(targetFeeRatio);
  const hasBand = lo !== null && hi !== null;
  const bandX1 = hasBand ? xOf(Math.min(lo, hi)) : targetX;
  const bandX2 = hasBand ? xOf(Math.max(lo, hi)) : targetX;
  const midX = mid !== null ? xOf(mid) : null;
  const animW = Math.max(6, (bandX2 - bandX1) * progress);

  const midBeatsTarget = mid !== null && mid <= targetFeeRatio;

  return (
    <div ref={containerRef} className="select-none">
      <div className="mb-1 flex items-center justify-between text-[11px]">
        <span className="ledgerix-micro-label">
          {isL0 ? t("q1.detRange") : t("q1.likelyRange")}
        </span>
        <span className="text-[#6E6E73] tabular-nums">
          {isL0
            ? `${formatFeeRatio(statusQuo.deterministic_fee_ratio_range?.[0])} – ${formatFeeRatio(statusQuo.deterministic_fee_ratio_range?.[1])}`
            : `${formatFeeRatio(statusQuo.fee_ratio_p10)} · ${formatFeeRatio(statusQuo.fee_ratio_p50)} · ${formatFeeRatio(statusQuo.fee_ratio_p90)}`}
        </span>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full cursor-pointer overflow-visible"
        role="img"
        aria-label={t("q1.chartRangeLabel")}
        onClick={replay}
      >
        {/* Background hairline track */}
        <line
          x1={padL}
          y1={trackY}
          x2={W - padR}
          y2={trackY}
          stroke={CUSTOM.HAIRLINE}
          strokeWidth={6}
          strokeLinecap="round"
        />

        {/* Animated range capsule [P10, P90] */}
        {hasBand && (
          <rect
            x={bandX1}
            y={trackY - 7}
            width={animW}
            height={14}
            rx={7}
            fill={midBeatsTarget ? CUSTOM.HERO : CUSTOM.SURFACE_ALT}
            stroke={CUSTOM.INK}
            strokeWidth={1.2}
            opacity={Math.min(1, 0.25 + progress * 0.75)}
          />
        )}

        {/* Dashed target fee-ratio reference line */}
        <line
          x1={targetX}
          y1={18}
          x2={targetX}
          y2={trackY + 20}
          stroke={CUSTOM.INK}
          strokeWidth={1.3}
          strokeDasharray="3 3"
        />
        <text
          x={Math.min(W - 44, Math.max(44, targetX))}
          y={12}
          textAnchor="middle"
          fontSize={9.5}
          fontWeight={700}
          fill={CUSTOM.INK}
          className="tabular-nums"
        >
          {t("q1.chartLegendTarget")} {formatFeeRatio(targetFeeRatio, 1)}
        </text>

        {/* P50 median node */}
        {midX !== null && (
          <g opacity={Math.max(0, Math.min(1, (progress - 0.3) / 0.7))}>
            <circle
              cx={midX}
              cy={trackY}
              r={5.5}
              fill={CUSTOM.INK}
              stroke={CUSTOM.CARD}
              strokeWidth={1.6}
            />
            <text
              x={midX}
              y={trackY + 25}
              textAnchor="middle"
              fontSize={9.5}
              fontWeight={700}
              fill={CUSTOM.INK}
              className="tabular-nums"
            >
              P50 {formatFeeRatio(statusQuo.fee_ratio_p50)}
            </text>
          </g>
        )}

        {/* Endpoints labels for domain edges */}
        <text x={padL} y={H - 4} fontSize={8.5} fill={CUSTOM.MUTED} className="tabular-nums">
          {formatFeeRatio(domainMin, 1)}
        </text>
        <text
          x={W - padR}
          y={H - 4}
          textAnchor="end"
          fontSize={8.5}
          fill={CUSTOM.MUTED}
          className="tabular-nums"
        >
          {formatFeeRatio(domainMax, 1)}
        </text>
      </svg>
    </div>
  );
}
