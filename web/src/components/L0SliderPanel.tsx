import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import { CUSTOM } from "../theme/customTokens";
import type { DecisionSnapshot, ScenarioOverrides } from "../types/snapshot";
import { formatNumber } from "../utils/format";

interface Props {
  snapshot: DecisionSnapshot;
  overrides: ScenarioOverrides;
  connectionMode: ConnectionMode;
  onApply: (next: ScenarioOverrides) => void;
}

/**
 * Compact inline L0 manual operating-point controls rendered inside Card 3
 * ONLY when meta.is_deterministic_l0 === true.
 */
export function L0SliderPanel({
  snapshot,
  overrides,
  connectionMode,
  onApply,
}: Props) {
  const { t } = useTranslation();
  const ref = snapshot.meta.l0_slider_reference;
  const existing = overrides.l0_manual_scenarios?.[0];

  const defaultG0 = existing?.g0 ?? ref?.g_bar_w ?? 0;
  const defaultM = existing?.m ?? (ref ? ref.m_range[0] : 0);
  const mMin = ref?.m_range[0] ?? 0;
  const mMax = ref?.m_range[1] ?? Math.max(10, defaultM * 2);

  const [g0, setG0] = useState<number>(defaultG0);
  const [m, setM] = useState<number>(defaultM);
  const [refDailySpend, setRefDailySpend] = useState<string>(
    overrides.l0_reference_daily_spend != null
      ? String(overrides.l0_reference_daily_spend)
      : "",
  );

  useEffect(() => {
    setG0(existing?.g0 ?? ref?.g_bar_w ?? 0);
    setM(existing?.m ?? (ref ? ref.m_range[0] : 0));
  }, [existing?.g0, existing?.m, ref?.g_bar_w, ref?.m_range]);

  const disabled = connectionMode === "offline";

  const handleApply = () => {
    const parsedSpend = refDailySpend.trim() ? Number(refDailySpend) : null;
    onApply({
      ...overrides,
      l0_manual_scenarios: [{ g0, m }],
      l0_reference_daily_spend:
        parsedSpend !== null && Number.isFinite(parsedSpend) && parsedSpend >= 0
          ? parsedSpend
          : null,
    });
  };

  const handleReset = () => {
    setG0(ref?.g_bar_w ?? 0);
    setM(ref?.m_range[0] ?? 0);
    setRefDailySpend("");
    onApply({
      ...overrides,
      l0_manual_scenarios: null,
      l0_reference_daily_spend: null,
    });
  };

  return (
    <div className="rounded-2xl bg-white p-3.5 text-[12px]">
      <div className="flex flex-wrap items-start justify-between gap-1.5">
        <div>
          <div className="font-semibold text-[#000000]">
            {t("card3.l0Panel.title")}
          </div>
          <p className="mt-0.5 text-[11.5px] text-[#6E6E73]">
            {t("card3.l0Panel.subtitle")}
          </p>
        </div>
        {ref && (
          <span className="rounded-full bg-[#F5F5F7] px-2 py-0.5 font-mono text-[11px] text-[#6E6E73] tabular-nums">
            {t("card3.l0Panel.refBounds", {
              min: formatNumber(mMin, 2),
              max: formatNumber(mMax, 2),
            })}
          </span>
        )}
      </div>

      {disabled && (
        <div
          className="mt-2 rounded-xl px-2.5 py-1.5 text-[11.5px]"
          style={{
            backgroundColor: CUSTOM.CAUTION_BG,
            color: CUSTOM.CAUTION_INK,
          }}
        >
          {t("card3.l0Panel.offlineDisabled")}
        </div>
      )}

      <div className="mt-2.5 space-y-2.5">
        <div className="grid grid-cols-2 gap-2.5">
          <label className="block">
            <span className="mb-1 block text-[11px] font-medium text-[#71717A]">
              {t("card3.l0Panel.g0Label")} ({snapshot.meta.display_currency})
            </span>
            <input
              type="number"
              min={0}
              step={10}
              disabled={disabled}
              value={g0}
              onChange={(e) => setG0(Number(e.target.value) || 0)}
              className="h-8 w-full rounded-xl bg-[#F5F5F7] px-2.5 font-mono text-[12px] font-medium text-[#000000] tabular-nums focus:outline-none focus:ring-1 focus:ring-black/25 disabled:opacity-50"
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-[11px] font-medium text-[#71717A]">
              {t("card3.l0Panel.refDailySpend")}
            </span>
            <input
              type="number"
              min={0}
              step={10}
              disabled={disabled}
              value={refDailySpend}
              onChange={(e) => setRefDailySpend(e.target.value)}
              placeholder={t("policyBar.budgetUnset")}
              className="h-8 w-full rounded-xl bg-[#F5F5F7] px-2.5 font-mono text-[12px] font-medium text-[#000000] tabular-nums focus:outline-none focus:ring-1 focus:ring-black/25 disabled:opacity-50"
            />
          </label>
        </div>

        <label className="block">
          <span className="mb-1 flex items-center justify-between text-[11px] font-medium text-[#71717A]">
            <span>{t("card3.l0Panel.mLabel")}</span>
            <span className="font-mono font-semibold text-[#000000] tabular-nums">
              {formatNumber(m, 2)}
            </span>
          </span>
          <input
            type="range"
            min={mMin}
            max={Math.max(mMin + 1, mMax)}
            step={0.1}
            disabled={disabled}
            value={m}
            onChange={(e) => setM(Number(e.target.value))}
            className="mono-slider w-full"
          />
        </label>
      </div>

      <div className="mt-2.5 flex items-center justify-end gap-2">
        <button
          type="button"
          onClick={handleReset}
          disabled={disabled}
          className="rounded-full bg-[#F5F5F7] px-3 py-1 text-[11.5px] font-medium text-[#3A3A3C] hover:bg-[#EAE9EE] disabled:opacity-45"
        >
          {t("card3.l0Panel.reset")}
        </button>
        <button
          type="button"
          onClick={handleApply}
          disabled={disabled}
          className="rounded-full bg-[#000000] px-3.5 py-1 text-[11.5px] font-medium text-white hover:opacity-85 disabled:opacity-45"
        >
          {t("card3.l0Panel.apply")}
        </button>
      </div>
    </div>
  );
}
