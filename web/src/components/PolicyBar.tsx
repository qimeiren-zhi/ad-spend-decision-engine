import { FileText, Globe, Upload } from "lucide-react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type { ConnectionMode, DataSourceMode } from "../hooks/useDecisionSnapshot";
import type { DecisionSnapshot, StorePolicyConfig } from "../types/snapshot";

export type LayoutMode = "flow" | "bento";

interface Props {
  snapshot: DecisionSnapshot | null;
  policy: StorePolicyConfig | null;
  decisionDate: string;
  availableDates: string[];
  connectionMode: ConnectionMode;
  dataSource: DataSourceMode;
  layoutMode: LayoutMode;
  showFallbackFx: boolean;
  onLayoutChange: (mode: LayoutMode) => void;
  onDecisionDateChange: (date: string) => void;
  onPolicyChange: (patch: Partial<StorePolicyConfig>) => void;
  onOpenUpload: () => void;
  onOpenEvidence: () => void;
}

/**
 * Clean sticky glass header (NO Dynamic Island!) with:
 * - Product mark + Store alias + Demo/Uploaded badge + Tier pill (L0/L1/L2) + Live/Offline dot
 * - Flow | Bento layout switcher with thick 3px #000000 active baseline
 * - Decision date, target fee ratio, monthly budget / approved cap inputs
 * - Conditional fallback FX rate input (ONLY when fallback warning or FX error)
 * - Upload, Evidence drawer toggle, EN / 中文 switcher
 */
export function PolicyBar({
  snapshot,
  policy,
  decisionDate,
  availableDates,
  connectionMode,
  dataSource,
  layoutMode,
  showFallbackFx,
  onLayoutChange,
  onDecisionDateChange,
  onPolicyChange,
  onOpenUpload,
  onOpenEvidence,
}: Props) {
  const { t, i18n } = useTranslation();

  const toggleLanguage = () => {
    const next = i18n.language.startsWith("zh") ? "en" : "zh";
    void i18n.changeLanguage(next);
  };

  const tier = snapshot?.meta.capability_tier;
  const storeAlias = snapshot?.meta.store_alias ?? policy?.store_id ?? "Store";
  const remainingDays = snapshot?.meta.remaining_days;
  const totalDays = snapshot?.meta.month_total_days;

  const parseNullableNumber = (raw: string): number | null => {
    const trimmed = raw.trim();
    if (!trimmed) return null;
    const val = Number(trimmed);
    return Number.isFinite(val) && val >= 0 ? val : null;
  };

  const targetPctValue = policy ? Number((policy.target_fee_ratio * 100).toFixed(2)) : 10;

  return (
    <header className="sticky top-0 z-30 border-b border-[#EAE9EC] bg-white/85 backdrop-blur-md">
      <div className="mx-auto max-w-[1380px] px-4 py-3 sm:px-6">
        {/* Top Row: Identity, Layout Tabs, Utility Actions */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Left: Product Mark & Badges */}
          <div className="flex min-w-0 flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-2">
              <div
                className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#000000]/10 font-semibold text-[#000000]"
                style={{ backgroundColor: CUSTOM.HERO }}
                aria-hidden="true"
              >
                L
              </div>
              <div className="leading-tight">
                <div className="text-[15px] font-semibold tracking-[-0.02em] text-[#000000]">
                  {t("app.title")}
                </div>
                <div className="hidden text-[11px] text-[#71717A] sm:block">
                  {t("app.subtitle")}
                </div>
              </div>
            </div>

            <span className="hidden h-5 w-px bg-[#EAE9EC] md:inline-block" />

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="rounded-full bg-[#EFEFF2] px-2.5 py-0.5 text-[11px] font-medium text-[#000000]">
                {storeAlias}
              </span>
              <span
                className="rounded-full px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-[0.04em]"
                style={
                  dataSource === "demo"
                    ? { backgroundColor: CUSTOM.HERO_SOFT_BG, color: CUSTOM.HERO_DARK_TEXT }
                    : { backgroundColor: CUSTOM.INK, color: CUSTOM.CARD }
                }
              >
                {t(`app.dataSource.${dataSource}`)}
              </span>
              {tier && (
                <span className="rounded-full border border-[#E5E5EA] bg-white px-2 py-0.5 text-[10.5px] font-semibold text-[#3A3A3C]">
                  {tier}
                </span>
              )}
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#EAE9EC] bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#3A3A3C]">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{
                    backgroundColor:
                      connectionMode === "live" ? "#22C55E" : CUSTOM.CAUTION_BORDER,
                  }}
                />
                {t(`app.connection.${connectionMode}`)}
              </span>
            </div>
          </div>

          {/* Center: Flow | Bento Switcher with thick 3px #000000 active baseline */}
          <nav
            aria-label={t("app.layout.label")}
            className="flex items-center gap-5 border-b border-transparent"
          >
            {(["flow", "bento"] as const).map((mode) => {
              const active = layoutMode === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  onClick={() => onLayoutChange(mode)}
                  className={`relative pb-1.5 pt-1 text-[13px] transition-colors ${
                    active
                      ? "font-semibold text-[#000000]"
                      : "font-medium text-[#71717A] hover:text-[#000000]"
                  }`}
                >
                  {t(`app.layout.${mode}`)}
                  {active && (
                    <span
                      className="absolute bottom-0 left-0 right-0 h-[3px] rounded-full bg-[#000000]"
                      aria-hidden="true"
                    />
                  )}
                </button>
              );
            })}
          </nav>

          {/* Right: Actions */}
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onOpenUpload}
              className="inline-flex items-center gap-1.5 rounded-full border border-[#EAE9EC] bg-white px-3 py-1.5 text-[12px] font-medium text-[#000000] transition-colors hover:bg-[#F5F5F7]"
            >
              <Upload className="h-3.5 w-3.5" />
              <span>{t("policyBar.upload")}</span>
            </button>
            <button
              type="button"
              onClick={onOpenEvidence}
              className="inline-flex items-center gap-1.5 rounded-full bg-[#000000] px-3 py-1.5 text-[12px] font-medium text-white transition-opacity hover:opacity-85"
            >
              <FileText className="h-3.5 w-3.5" />
              <span>{t("policyBar.methodology")}</span>
            </button>
            <button
              type="button"
              onClick={toggleLanguage}
              className="inline-flex items-center gap-1 rounded-full border border-[#EAE9EC] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#3A3A3C] transition-colors hover:bg-[#F5F5F7]"
              title="Switch language"
            >
              <Globe className="h-3.5 w-3.5" />
              <span>{t("policyBar.language")}</span>
            </button>
          </div>
        </div>

        {/* Bottom Control Strip: Decision Date, Target Fee Ratio, Budgets, Conditional FX */}
        <div className="mt-2.5 flex flex-wrap items-end gap-3 border-t border-[#F2F2F4] pt-2.5">
          {/* Decision Date */}
          <label className="flex flex-col gap-1">
            <span className="ledgerix-micro-label flex items-center gap-1.5">
              {t("policyBar.decisionDate")}
              {remainingDays !== undefined && totalDays !== undefined && (
                <span className="font-normal normal-case tracking-normal text-[#71717A]">
                  · {t("policyBar.daysRemaining", { remaining: remainingDays, total: totalDays })}
                </span>
              )}
            </span>
            <select
              value={decisionDate}
              onChange={(e) => onDecisionDateChange(e.target.value)}
              className="h-8 rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-2.5 text-[12.5px] font-medium text-[#000000] tabular-nums focus:border-[#000000] focus:bg-white focus:outline-none"
            >
              {availableDates.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </label>

          {/* Target Fee Ratio (%) */}
          <label className="flex flex-col gap-1">
            <span className="ledgerix-micro-label">{t("policyBar.targetFeeRatio")}</span>
            <div className="flex items-center gap-1.5">
              <div className="relative">
                <input
                  type="number"
                  step={0.5}
                  min={1}
                  max={60}
                  value={targetPctValue}
                  onChange={(e) => {
                    const num = Number(e.target.value);
                    if (Number.isFinite(num) && num > 0 && num < 100) {
                      onPolicyChange({ target_fee_ratio: Number((num / 100).toFixed(4)) });
                    }
                  }}
                  className="h-8 w-[84px] rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] pl-2.5 pr-6 text-[12.5px] font-medium text-[#000000] tabular-nums focus:border-[#000000] focus:bg-white focus:outline-none"
                />
                <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[11px] text-[#71717A]">
                  %
                </span>
              </div>
              {connectionMode === "offline" && (
                <div className="hidden items-center gap-1 sm:flex">
                  {[0.08, 0.1, 0.12].map((rho) => {
                    const active = Math.abs((policy?.target_fee_ratio ?? 0.1) - rho) < 0.004;
                    return (
                      <button
                        key={rho}
                        type="button"
                        onClick={() => onPolicyChange({ target_fee_ratio: rho })}
                        className="rounded-lg px-2 py-1 text-[11px] font-medium tabular-nums transition-colors"
                        style={
                          active
                            ? { backgroundColor: CUSTOM.HERO, color: CUSTOM.INK }
                            : { backgroundColor: CUSTOM.SURFACE_ALT, color: CUSTOM.INK_SUB }
                        }
                      >
                        {(rho * 100).toFixed(0)}%
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </label>

          {/* Monthly Budget Quota */}
          <label className="flex flex-col gap-1">
            <span className="ledgerix-micro-label">{t("policyBar.monthlyBudgetQuota")}</span>
            <input
              type="number"
              min={0}
              step={100}
              placeholder={t("policyBar.unsetPlaceholder")}
              value={policy?.monthly_budget_quota ?? ""}
              onChange={(e) =>
                onPolicyChange({ monthly_budget_quota: parseNullableNumber(e.target.value) })
              }
              className="h-8 w-[124px] rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-2.5 text-[12.5px] font-medium text-[#000000] tabular-nums placeholder:text-[#A1A1AA] focus:border-[#000000] focus:bg-white focus:outline-none"
            />
          </label>

          {/* Remaining Approved Cap */}
          <label className="flex flex-col gap-1">
            <span className="ledgerix-micro-label">{t("policyBar.remainingApprovedCap")}</span>
            <input
              type="number"
              min={0}
              step={100}
              placeholder={t("policyBar.unsetPlaceholder")}
              value={policy?.remaining_approved_cap ?? ""}
              onChange={(e) =>
                onPolicyChange({ remaining_approved_cap: parseNullableNumber(e.target.value) })
              }
              className="h-8 w-[124px] rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-2.5 text-[12.5px] font-medium text-[#000000] tabular-nums placeholder:text-[#A1A1AA] focus:border-[#000000] focus:bg-white focus:outline-none"
            />
          </label>

          {/* Conditional Fallback FX Input (ONLY shown when fallback_warning or FX error) */}
          {showFallbackFx && (
            <label className="flex flex-col gap-1">
              <span
                className="ledgerix-micro-label"
                style={{ color: CUSTOM.CAUTION_INK }}
              >
                {t("policyBar.fallbackFxRate")}
              </span>
              <input
                type="number"
                min={0}
                step={0.01}
                placeholder="e.g. 25000"
                value={policy?.fallback_fx_rate ?? ""}
                onChange={(e) =>
                  onPolicyChange({ fallback_fx_rate: parseNullableNumber(e.target.value) })
                }
                title={t("policyBar.fallbackFxHint")}
                className="h-8 w-[128px] rounded-xl border px-2.5 text-[12.5px] font-medium tabular-nums focus:outline-none"
                style={{
                  borderColor: CUSTOM.CAUTION_BORDER,
                  backgroundColor: CUSTOM.CAUTION_BG,
                  color: CUSTOM.CAUTION_INK,
                }}
              />
            </label>
          )}
        </div>
      </div>
    </header>
  );
}
