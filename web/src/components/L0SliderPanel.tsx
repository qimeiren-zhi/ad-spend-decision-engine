import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import type {
  DecisionSnapshot,
  ScenarioOverrides,
} from "../types/snapshot";
import { formatNumber } from "../utils/format";

interface Props {
  snapshot: DecisionSnapshot;
  overrides: ScenarioOverrides;
  connectionMode: ConnectionMode;
  onApply: (next: ScenarioOverrides) => void;
}

/**
 * Interactive L0 manual operating-point controls.
 * Lets operators specify baseline daily GMV (no ads) and expected sales per ad unit.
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
    <div className="rounded-2xl border border-[#EAE9EC] bg-[#F5F5F7] p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="text-[13px] font-semibold text-[#000000]">
            {t("q2.l0Panel.title")}
          </div>
          <p className="mt-0.5 text-[11.5px] text-[#6E6E73]">
            {t("q2.l0Panel.subtitle")}
          </p>
        </div>
        {ref && (
          <span className="rounded-full border border-[#EAE9EC] bg-white px-2.5 py-0.5 text-[11px] text-[#6E6E73] tabular-nums">
            {t("q2.l0Panel.refBounds", {
              min: formatNumber(mMin, 2),
              max: formatNumber(mMax, 2),
            })}
          </span>
        )}
      </div>

      {disabled && (
        <div
          className="mt-2.5 rounded-xl border px-3 py-2 text-[11.5px]"
          style={{
            backgroundColor: CUSTOM.CAUTION_BG,
            borderColor: CUSTOM.CAUTION_BORDER,
            color: CUSTOM.CAUTION_INK,
          }}
        >
          {t("q2.l0Panel.offlineDisabled")}
        </div>
      )}

      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className="block">
          <span className="ledgerix-micro-label mb-1 block">
            {t("q2.l0Panel.g0Label")} ({snapshot.meta.display_currency})
          </span>
          <input
            type="number"
            min={0}
            step={10}
            disabled={disabled}
            value={g0}
            onChange={(e) => setG0(Number(e.target.value) || 0)}
            className="h-9 w-full rounded-xl border border-[#EAE9EC] bg-white px-3 text-[13px] font-medium tabular-nums focus:border-[#000000] focus:outline-none disabled:opacity-50"
          />
        </label>

        <label className="block">
          <span className="ledgerix-micro-label mb-1 flex items-center justify-between">
            <span>{t("q2.l0Panel.mLabel")}</span>
            <span className="font-semibold text-[#000000] tabular-nums">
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
            className="mt-2 w-full"
          />
        </label>

        <label className="block">
          <span className="ledgerix-micro-label mb-1 block">
            {t("q2.l0Panel.refDailySpend")}
          </span>
          <input
            type="number"
            min={0}
            step={10}
            disabled={disabled}
            value={refDailySpend}
            onChange={(e) => setRefDailySpend(e.target.value)}
            placeholder={t("policyBar.unsetPlaceholder")}
            className="h-9 w-full rounded-xl border border-[#EAE9EC] bg-white px-3 text-[13px] font-medium tabular-nums focus:border-[#000000] focus:outline-none disabled:opacity-50"
          />
        </label>
      </div>

      <div className="mt-3 flex items-center justify-end gap-2">
        <button
          type="button"
          onClick={handleReset}
          disabled={disabled}
          className="rounded-full border border-[#EAE9EC] bg-white px-3.5 py-1.5 text-[12px] font-medium text-[#3A3A3C] hover:bg-[#EFEFF2] disabled:opacity-45"
        >
          {t("q2.l0Panel.reset")}
        </button>
        <button
          type="button"
          onClick={handleApply}
          disabled={disabled}
          className="rounded-full bg-[#000000] px-4 py-1.5 text-[12px] font-medium text-white hover:opacity-85 disabled:opacity-45"
        >
          {t("q2.l0Panel.apply")}
        </button>
      </div>
    </div>
  );
}
