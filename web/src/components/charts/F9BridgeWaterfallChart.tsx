import { useEffect, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM, MOTION } from "../../theme/customTokens";
import type { FeeRatioValue } from "../../types/snapshot";
import { useChartReveal } from "./useChartReveal";

interface Props {
  obsPlatRoi: number | null;
  obsFeeRatio: FeeRatioValue | null;
  replayTick: number;
}

/** Deterministic pseudo-random helper for subtle rung width jitter. */
function detJitter(a: number, b: number): number {
  return Math.abs(((a * 73856093) ^ (b * 19349663)) % 1000) / 1000;
}

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

/**
 * 3-step lossless F9 Rung Waterfall for Card 4 (Dual-Caliber Bridge):
 * Works identically for mid-month DecisionSnapshot AND full-month MonthEndSummary.
 */
export function F9BridgeWaterfallChart({
  obsPlatRoi,
  obsFeeRatio,
  replayTick,
}: Props) {
  const { t } = useTranslation();
  const obsFee = typeof obsFeeRatio === "number" ? obsFeeRatio : null;

  const { containerRef, elapsedMs, replay } = useChartReveal(
    MOTION.ENTER_MS,
    `${obsPlatRoi ?? "na"}|${obsFee ?? "na"}`,
  );

  useEffect(() => {
    if (replayTick > 0) replay();
  }, [replayTick, replay]);

  const data = useMemo(() => {
    if (
      obsPlatRoi === null ||
      !Number.isFinite(obsPlatRoi) ||
      obsPlatRoi <= 0 ||
      obsFee === null
    ) {
      return null;
    }
    const impliedFee = 1 / obsPlatRoi;
    const netGap = obsFee - impliedFee;
    return {
      impliedPct: impliedFee * 100,
      gapPct: netGap * 100,
      companyPct: obsFee * 100,
    };
  }, [obsPlatRoi, obsFee]);

  if (!data) {
    return (
      <div className="flex h-[182px] items-center justify-center rounded-2xl bg-white/60 px-4 text-center text-[12px] text-[#71717A]">
        {t("card4.noData")}
      </div>
    );
  }

  const maxVal = Math.max(data.impliedPct, data.companyPct, 1);
  const scaleTop = maxVal * 1.24;
  const W = 360;
  const H = 188;
  const base = 152;
  const topY = 34;
  const chartH = base - topY;
  const yOf = (pct: number) => base - (Math.max(0, pct) / scaleTop) * chartH;

  const xs = [68, 180, 292];
  const halfW = 24;

  const columns = [
    {
      key: "platform",
      label: t("card4.stepPlatform"),
      from: 0,
      to: data.impliedPct,
      valText: `${data.impliedPct.toFixed(2)}%`,
      isGap: false,
    },
    {
      key: "gap",
      label: t("card4.stepGap"),
      from: Math.min(data.impliedPct, data.companyPct),
      to: Math.max(data.impliedPct, data.companyPct),
      valText: `${data.gapPct >= 0 ? "+" : ""}${data.gapPct.toFixed(2)}pp`,
      isGap: true,
    },
    {
      key: "company",
      label: t("card4.stepCompany"),
      from: 0,
      to: data.companyPct,
      valText: `${data.companyPct.toFixed(2)}%`,
      isGap: false,
    },
  ];

  const rungGapPx = 6.5;
  const pB1 = MOTION.cubicOut(clamp01((elapsedMs - 200) / 220));
  const pB2 = MOTION.cubicOut(clamp01((elapsedMs - 380) / 220));
  const b1Start = xs[0] + halfW + 4;
  const b1End = xs[1] - halfW - 4;
  const b2Start = xs[1] + halfW + 4;
  const b2End = xs[2] - halfW - 4;

  return (
    <div ref={containerRef} className="w-full select-none overflow-x-auto">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="block h-auto w-full min-w-[260px] cursor-pointer overflow-visible"
        role="img"
        aria-label={t("card4.eyebrow")}
        onClick={replay}
      >
        <line x1={22} x2={338} y1={base + 4} y2={base + 4} stroke="#D3D2D4" strokeWidth={1} />

        {pB1 > 0.01 && (
          <line
            x1={b1Start}
            x2={b1Start + (b1End - b1Start) * pB1}
            y1={yOf(data.impliedPct)}
            y2={yOf(data.impliedPct)}
            stroke="#8E8E93"
            strokeWidth={0.9}
            strokeDasharray="3 3"
            opacity={pB1}
          />
        )}
        {pB2 > 0.01 && (
          <line
            x1={b2Start}
            x2={b2Start + (b2End - b2Start) * pB2}
            y1={yOf(data.companyPct)}
            y2={yOf(data.companyPct)}
            stroke="#8E8E93"
            strokeWidth={0.9}
            strokeDasharray="3 3"
            opacity={pB2}
          />
        )}

        {columns.map((col, colIdx) => {
          const x = xs[colIdx];
          const yLow = yOf(col.from);
          const yHigh = yOf(col.to);
          const spanPx = Math.max(8, yLow - yHigh);
          const count = Math.max(2, Math.floor(spanPx / rungGapPx));
          const colStart = colIdx * MOTION.STAGGER_RUNG_MS;
          const pLbl = MOTION.cubicOut(clamp01((elapsedMs - (colStart + 260)) / 220));
          const pBand = MOTION.cubicOut(clamp01((elapsedMs - colStart) / 360));

          const rungs = Array.from({ length: count }, (_, k) => {
            const frac = count <= 1 ? 0.5 : k / (count - 1);
            const ry = yLow - frac * spanPx;
            const jitterW = halfW - 2 + detJitter(k + 1, colIdx + 3) * 3.5;
            const pRung = MOTION.cubicOut(
              clamp01((elapsedMs - (colStart + frac * 280)) / 160),
            );
            const targetOpacity = col.isGap
              ? 0.95
              : 0.65 + detJitter(k, colIdx + 7) * 0.35;
            return { k, ry, jitterW, opacity: targetOpacity * pRung };
          });

          const labelY = Math.max(16, yHigh - 12);

          return (
            <g key={col.key}>
              {col.isGap && (
                <rect
                  x={x - halfW - 2}
                  y={yHigh - 3}
                  width={(halfW + 2) * 2}
                  height={Math.max(10, yLow - yHigh + 6)}
                  rx={6}
                  fill={CUSTOM.HERO}
                  opacity={0.28 * pBand}
                />
              )}

              {rungs.map((r) => (
                <line
                  key={r.k}
                  x1={x - r.jitterW}
                  x2={x + r.jitterW}
                  y1={r.ry}
                  y2={r.ry}
                  stroke={CUSTOM.INK}
                  strokeWidth={col.isGap ? 1.8 : 1.4}
                  strokeDasharray={col.isGap ? "4 2.5" : undefined}
                  strokeLinecap="round"
                  opacity={r.opacity}
                />
              ))}

              {col.isGap ? (
                <g
                  opacity={pLbl}
                  transform={`translate(0, ${((1 - pLbl) * 4).toFixed(2)})`}
                >
                  <rect
                    x={x - 32}
                    y={labelY - 14}
                    width={64}
                    height={20}
                    rx={10}
                    fill={CUSTOM.HERO}
                    stroke={CUSTOM.INK}
                    strokeWidth={0.8}
                  />
                  <text
                    x={x}
                    y={labelY}
                    textAnchor="middle"
                    fontSize={12}
                    fontWeight={700}
                    fontFamily="JetBrains Mono, ui-monospace, monospace"
                    fill={CUSTOM.INK}
                    className="tabular-nums"
                  >
                    {col.valText}
                  </text>
                </g>
              ) : (
                <text
                  x={x}
                  y={labelY}
                  textAnchor="middle"
                  fontSize={12.5}
                  fontWeight={700}
                  fontFamily="JetBrains Mono, ui-monospace, monospace"
                  fill={CUSTOM.INK}
                  className="tabular-nums"
                  opacity={pLbl}
                  transform={`translate(0, ${((1 - pLbl) * 4).toFixed(2)})`}
                >
                  {col.valText}
                </text>
              )}

              <text
                x={x}
                y={base + 23}
                textAnchor="middle"
                fontSize={12}
                fontWeight={colIdx === 2 ? 600 : 400}
                fill={colIdx === 2 ? CUSTOM.INK : CUSTOM.MUTED}
              >
                {col.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
