import { ChevronDown, Globe, Trash2, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type {
  ConnectionMode,
  DataSourceMode,
  StoreOption,
} from "../hooks/useDecisionSnapshot";
import { isLastDayOfMonth } from "../hooks/useDecisionSnapshot";
import { CUSTOM } from "../theme/customTokens";
import type {
  DecisionSnapshot,
  MonthEndSummary,
  StorePolicyConfig,
} from "../types/snapshot";
import { PromoCalendarPopover } from "./PromoCalendarPopover";

interface Props {
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  isMonthEndClosed: boolean;
  policy: StorePolicyConfig | null;
  decisionDate: string;
  availableDates: string[];
  promoDates: string[];
  promoPresets: string[];
  connectionMode: ConnectionMode;
  dataSource: DataSourceMode;
  activeStoreId: string;
  storeOptions: StoreOption[];
  showFallbackFx: boolean;
  budgetPopoverOpen: boolean;
  promoPopoverOpen: boolean;
  onBudgetPopoverChange: (open: boolean) => void;
  onPromoPopoverChange: (open: boolean) => void;
  onPromoDatesChange: (nextDates: string[]) => void;
  onDecisionDateChange: (date: string) => void;
  onPolicyChange: (patch: Partial<StorePolicyConfig>) => void;
  onSelectStore: (storeId: string) => void;
  onDeleteLocalStore: (storeId: string) => void;
  onOpenUpload: () => void;
  onOpenEvidence: () => void;
  onExportSnapshot: () => void;
  onReplayAll: () => void;
}

/**
 * Minimal double-row header aligned with FRONTEND_SPEC.md v1.0 §2:
 * - Row 1: Acid-lime starburst logo + Multi-store switcher + Source + Plain-language Tier + Connection | Evidence + EN/ZH
 * - Row 2: Breadcrumb with inline Decision Date + Enlarged Bold Title | (FX) + 6%-30% Slider + Budget Popover + Upload + Export Snapshot
 * NO Flow/Bento toggle, NO search box, NO decorative icon rail.
 */
export function PolicyBar({
  snapshot,
  monthEndSummary,
  isMonthEndClosed,
  policy,
  decisionDate,
  availableDates,
  promoDates,
  promoPresets,
  connectionMode,
  dataSource,
  activeStoreId,
  storeOptions,
  showFallbackFx,
  budgetPopoverOpen,
  promoPopoverOpen,
  onBudgetPopoverChange,
  onPromoPopoverChange,
  onPromoDatesChange,
  onDecisionDateChange,
  onPolicyChange,
  onSelectStore,
  onDeleteLocalStore,
  onOpenUpload,
  onOpenEvidence,
  onExportSnapshot,
  onReplayAll,
}: Props) {
  const { t, i18n } = useTranslation();

  const [storeMenuOpen, setStoreMenuOpen] = useState(false);
  const [hardDraft, setHardDraft] = useState("");
  const [gmvDraft, setGmvDraft] = useState("");

  const storeMenuRef = useRef<HTMLDivElement>(null);
  const budgetPopRef = useRef<HTMLDivElement>(null);

  // Sync draft inputs whenever budget popover opens
  useEffect(() => {
    if (budgetPopoverOpen) {
      setHardDraft(
        policy?.remaining_approved_cap != null
          ? String(policy.remaining_approved_cap)
          : "",
      );
      setGmvDraft(
        policy?.target_gmv_ref != null ? String(policy.target_gmv_ref) : "",
      );
    }
  }, [
    budgetPopoverOpen,
    policy?.remaining_approved_cap,
    policy?.target_gmv_ref,
  ]);

  // Close dropdowns on outside click or Escape key
  useEffect(() => {
    const onMouseDown = (e: MouseEvent) => {
      if (
        storeMenuRef.current &&
        !storeMenuRef.current.contains(e.target as Node)
      ) {
        setStoreMenuOpen(false);
      }
      if (
        budgetPopoverOpen &&
        budgetPopRef.current &&
        !budgetPopRef.current.contains(e.target as Node)
      ) {
        onBudgetPopoverChange(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (budgetPopoverOpen) onBudgetPopoverChange(false);
        if (storeMenuOpen) setStoreMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [budgetPopoverOpen, storeMenuOpen, onBudgetPopoverChange]);

  const toggleLanguage = () => {
    const next = i18n.language.startsWith("zh") ? "en" : "zh";
    void i18n.changeLanguage(next);
  };

  const parseNullableNumber = (raw: string): number | null => {
    const trimmed = raw.trim();
    if (!trimmed) return null;
    const val = Number(trimmed);
    return Number.isFinite(val) && val >= 0 ? val : null;
  };

  const handleApplyBudget = () => {
    const nextGmvTarget = parseNullableNumber(gmvDraft);
    const hasGmvTarget = nextGmvTarget !== null && nextGmvTarget > 0;
    onPolicyChange({
      monthly_budget_quota: null,
      monthly_budget_quota_ratio: null,
      remaining_approved_cap: parseNullableNumber(hardDraft),
      target_gmv_ref: hasGmvTarget ? nextGmvTarget : null,
      target_gmv_currency: hasGmvTarget ? (policy?.ad_currency ?? "USD") : null,
    });
    onBudgetPopoverChange(false);
  };

  const handleClearBudget = () => {
    setHardDraft("");
    onPolicyChange({
      monthly_budget_quota: null,
      monthly_budget_quota_ratio: null,
      remaining_approved_cap: null,
    });
    onBudgetPopoverChange(false);
  };

  const activeClosed = isMonthEndClosed && monthEndSummary !== null;
  const tier = snapshot?.meta.capability_tier;
  const storeAlias =
    (activeClosed ? monthEndSummary.store_alias : snapshot?.meta.store_alias) ??
    policy?.store_id ??
    "Store";
  const remainingDays = snapshot?.meta.remaining_days;
  const totalDays = activeClosed
    ? monthEndSummary.month_total_days
    : snapshot?.meta.month_total_days;
  const targetPct = policy ? Number((policy.target_fee_ratio * 100).toFixed(1)) : 10.0;
  const clampedSliderPct = Math.min(30, Math.max(6, targetPct));

  const budgetConfirmed = Boolean(
    (activeClosed
      ? monthEndSummary.monthly_budget_quota != null
      : snapshot?.meta.budget_state.budget_confirmed) ||
      policy?.remaining_approved_cap != null,
  );
  const displayBudgetAmt =
    policy?.remaining_approved_cap != null
      ? policy.remaining_approved_cap
      : activeClosed
        ? monthEndSummary.monthly_budget_quota
        : snapshot?.meta.budget_state.budget_confirmed
          ? snapshot.meta.budget_state.effective_search_cap
          : null;
  const displayCurrency =
    (activeClosed
      ? monthEndSummary.display_currency
      : snapshot?.meta.display_currency) ??
    policy?.ad_currency ??
    "USD";
  const budgetLabel = !budgetConfirmed
    ? `${t("policyBar.budgetPill")} · ${t("policyBar.budgetUnset")}`
    : `${
        policy?.remaining_approved_cap != null
          ? t("policyBar.approvedCapPill")
          : t("policyBar.budgetPill")
      } · ${displayCurrency} ${
        displayBudgetAmt != null ? Math.round(displayBudgetAmt).toLocaleString("en-US") : "—"
      }`;

  const tierTooltipText = activeClosed
    ? t("closed.tierTooltip")
    : tier
      ? snapshot?.meta.l0_reason && tier === "L0"
        ? `${t("enums.l0Reason." + snapshot.meta.l0_reason)} — ${t("policyBar.tierTooltip.L0")}`
        : t(`policyBar.tierTooltip.${tier}`)
      : "";

  return (
    <header className="relative z-30 w-full bg-[#FFFFFF]">
      <div className="mx-auto max-w-[1360px] space-y-4 px-4 pb-2 pt-4 sm:px-6 lg:px-8">
        {/* Row 1: Identity, Multi-Store Switcher, Plain-Language Tier & Utilities */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {/* Acid-Lime Starburst Logo (click to replay all chart animations) */}
            <button
              type="button"
              onClick={onReplayAll}
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition-transform hover:scale-105"
              style={{ backgroundColor: CUSTOM.HERO }}
              title={t("app.replayAllTitle")}
              aria-label={t("app.replayAllTitle")}
            >
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path
                  d="M12 2V22M2 12H22M4.93 4.93L19.07 19.07M19.07 4.93L4.93 19.07"
                  stroke="#000000"
                  strokeWidth="2.1"
                  strokeLinecap="round"
                />
                <circle cx="12" cy="12" r="2.6" fill="#000000" />
              </svg>
            </button>

            {/* Browser-Local Multi-Store Switcher Dropdown */}
            <div className="relative" ref={storeMenuRef}>
              <button
                type="button"
                onClick={() => {
                  setStoreMenuOpen((v) => {
                    const next = !v;
                    if (next) {
                      onBudgetPopoverChange(false);
                      onPromoPopoverChange(false);
                    }
                    return next;
                  });
                }}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F5F7] px-3 py-1 text-[12px] font-medium text-[#000000] transition-colors hover:bg-[#EAE9EE]"
                aria-label={t("policyBar.storeSwitcherLabel")}
              >
                <span className="max-w-[160px] truncate">{storeAlias}</span>
                <ChevronDown className="h-3.5 w-3.5 text-[#71717A]" />
              </button>

              {storeMenuOpen && (
                <div className="absolute left-0 top-[calc(100%+6px)] z-40 w-[260px] rounded-[18px] border border-[#EAE9EC] bg-white p-2 shadow-xl">
                  <div className="px-2.5 pb-1.5 pt-1 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#8E8E93]">
                    {t("policyBar.storeSwitcherLabel")}
                  </div>
                  <div className="max-h-56 space-y-0.5 overflow-y-auto">
                    {storeOptions.map((opt) => {
                      const active = opt.id === activeStoreId;
                      return (
                        <div
                          key={opt.id}
                          className={`flex items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-[12.5px] transition-colors ${
                            active
                              ? "bg-[#F5F5F7] font-semibold text-[#000000]"
                              : "text-[#3A3A3C] hover:bg-[#F5F5F7]/70"
                          }`}
                        >
                          <button
                            type="button"
                            onClick={() => {
                              setStoreMenuOpen(false);
                              onSelectStore(opt.id);
                            }}
                            className="flex min-w-0 flex-1 items-center justify-between gap-2 text-left"
                          >
                            <span className="truncate">{opt.name}</span>
                            <span
                              className="shrink-0 rounded-full px-1.5 py-0.5 text-[10.5px] font-semibold"
                              style={
                                opt.isDemo
                                  ? {
                                      backgroundColor: CUSTOM.HERO_SOFT_BG,
                                      color: CUSTOM.OK_INK,
                                    }
                                  : {
                                      backgroundColor: CUSTOM.SURFACE_ALT,
                                      color: CUSTOM.INK_SUB,
                                    }
                              }
                            >
                              {opt.isDemo
                                ? t("policyBar.demoStoreTag")
                                : t("policyBar.localStoreTag")}
                            </span>
                          </button>

                          {!opt.isDemo && (
                            <button
                              type="button"
                              onClick={() => onDeleteLocalStore(opt.id)}
                              className="shrink-0 rounded-full p-1 text-[#8E8E93] transition-colors hover:bg-[#FEF2F2] hover:text-[#991B1B]"
                              title={t("policyBar.deleteStore")}
                              aria-label={t("policyBar.deleteStore")}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>

                  <div className="mt-1.5 border-t border-[#EAE9EC] pt-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setStoreMenuOpen(false);
                        onOpenUpload();
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-[12px] font-medium text-[#000000] transition-colors hover:bg-[#F5F5F7]"
                    >
                      <Upload className="h-3.5 w-3.5" />
                      <span>{t("policyBar.uploadNewStore")}</span>
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Data Source Badge */}
            <span
              className="rounded-full px-2.5 py-0.5 text-[12px] font-semibold"
              style={
                dataSource === "demo"
                  ? { backgroundColor: CUSTOM.HERO_SOFT_BG, color: CUSTOM.OK_INK }
                  : { backgroundColor: CUSTOM.INK, color: CUSTOM.CARD }
              }
            >
              {t(`app.dataSource.${dataSource}`)}
            </span>

            {/* Plain-Language Capability Tier Badge OR Settled Final Badge */}
            {(activeClosed || tier) && (
              <span
                title={tierTooltipText}
                className="cursor-help rounded-full border border-[#E5E4E8] px-2.5 py-0.5 text-[12px] font-medium"
                style={
                  activeClosed
                    ? {
                        backgroundColor: CUSTOM.HERO,
                        borderColor: CUSTOM.INK,
                        color: CUSTOM.INK,
                      }
                    : {
                        backgroundColor: "#FFFFFF",
                        color: "#3A3A3C",
                      }
                }
              >
                {activeClosed ? t("closed.tierBadge") : t(`enums.tier.${tier}`)}
              </span>
            )}

            {/* Live / Offline Dot */}
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#EAE9EC] bg-white px-2.5 py-0.5 text-[12px] text-[#3A3A3C]">
              <span
                className="h-2 w-2 rounded-full"
                style={{
                  backgroundColor:
                    connectionMode === "live" ? "#22C55E" : CUSTOM.CAUTION_BORDER,
                }}
              />
              <span>{t(`app.connection.${connectionMode}`)}</span>
            </span>
          </div>

          {/* Right Utilities: Evidence & EN / 中文 */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onOpenEvidence}
              className="whitespace-nowrap rounded-full border border-[#EAE9EC] bg-white px-3 py-1 text-[12px] font-medium text-[#18181B] transition-colors hover:bg-[#F5F5F7]"
            >
              {t("policyBar.evidence")}
            </button>
            <button
              type="button"
              onClick={toggleLanguage}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-[#F5F5F7] px-3 py-1 text-[12px] font-medium text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
              title={t("policyBar.switchLanguageTitle")}
            >
              <Globe className="h-3.5 w-3.5" />
              <span>{t("policyBar.language")}</span>
            </button>
          </div>
        </div>

        {/* Row 2: Enlarged Bold Title + Inline τ | (FX) + 6%-30% Slider + Budget Popover + Upload + Export Snapshot */}
        <div className="flex flex-wrap items-end justify-between gap-4 pt-1">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-1.5 text-[12px] text-[#71717A]">
              <span>
                {t("app.breadcrumb")} · {t("policyBar.decisionDate")}
              </span>
              <select
                value={decisionDate}
                onChange={(e) => onDecisionDateChange(e.target.value)}
                aria-label={t("policyBar.decisionDateAria")}
                className="cursor-pointer rounded-full bg-[#F5F5F7] px-2.5 py-0.5 font-mono text-[12px] font-medium text-[#000000] tabular-nums transition-colors hover:bg-[#EAE9EE] focus:outline-none focus:ring-1 focus:ring-black/25"
              >
                {availableDates.map((d) => (
                  <option key={d} value={d}>
                    {isLastDayOfMonth(d) ? t("closed.dateOption", { date: d }) : d}
                  </option>
                ))}
              </select>
              {activeClosed ? (
                <span className="font-mono font-medium text-[#18181B] tabular-nums">
                  · {t("closed.headerProgress", { total: totalDays })}
                </span>
              ) : (
                remainingDays !== undefined &&
                totalDays !== undefined && (
                  <span className="font-mono tabular-nums">
                    · {t("policyBar.daysRemaining", { remaining: remainingDays, total: totalDays })}
                  </span>
                )
              )}
            </div>

            <h1 className="text-[32px] font-bold leading-none tracking-[-0.03em] text-[#000000] sm:text-[38px]">
              {t("app.title")}
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-2 sm:gap-2.5">
            {/* Conditional Manual FX Rate Input (ONLY shown on FX fallback warning / error) */}
            {showFallbackFx && (
              <label
                className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px]"
                style={{
                  backgroundColor: CUSTOM.CAUTION_BG,
                  borderColor: CUSTOM.CAUTION_BORDER,
                  color: CUSTOM.CAUTION_INK,
                }}
              >
                <span className="whitespace-nowrap font-medium">
                  {t("policyBar.fallbackFxRate")}
                </span>
                <input
                  type="number"
                  step={100}
                  min={0}
                  value={policy?.fallback_fx_rate ?? ""}
                  onChange={(e) => {
                    const num = parseNullableNumber(e.target.value);
                    onPolicyChange({ fallback_fx_rate: num && num > 0 ? num : null });
                  }}
                  placeholder={
                    snapshot?.meta.fx_calibration.rate_local_per_ad
                      ? String(Math.round(snapshot.meta.fx_calibration.rate_local_per_ad))
                      : "FX"
                  }
                  className="w-20 rounded-full border border-[#F59E0B]/40 bg-white px-2 py-0.5 font-mono text-[12px] text-[#000000] tabular-nums focus:outline-none"
                />
              </label>
            )}

            {/* Target Fee-Ratio: discrete 8% | 10% | 12% presets offline, full 6%-30% slider live */}
            <div className="flex select-none items-center gap-2.5 rounded-full bg-[#F5F5F7] px-3.5 py-2 text-[12px]">
              <span className="whitespace-nowrap font-medium text-[#6E6E73]">
                {t("policyBar.targetFeeRatio")}
              </span>
              {connectionMode === "offline" ? (
                <div
                  className="flex items-center gap-1"
                  role="group"
                  aria-label={t("policyBar.targetFeeRatio")}
                >
                  {[8, 10, 12].map((presetPct) => {
                    const active = Math.abs(targetPct - presetPct) < 0.25;
                    return (
                      <button
                        key={presetPct}
                        type="button"
                        onClick={() =>
                          onPolicyChange({
                            target_fee_ratio: Number((presetPct / 100).toFixed(4)),
                          })
                        }
                        className={`rounded-full px-2.5 py-0.5 font-mono text-[12px] tabular-nums transition-colors ${
                          active
                            ? "font-bold text-[#000000]"
                            : "text-[#6E6E73] hover:bg-white hover:text-[#000000]"
                        }`}
                        style={active ? { backgroundColor: CUSTOM.HERO } : undefined}
                      >
                        {presetPct}%
                      </button>
                    );
                  })}
                </div>
              ) : (
                <>
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-[12px] text-[#8E8E93] tabular-nums">6%</span>
                    <input
                      type="range"
                      min={6.0}
                      max={30.0}
                      step={0.5}
                      value={clampedSliderPct}
                      onChange={(e) => {
                        const pct = Number(e.target.value);
                        if (Number.isFinite(pct)) {
                          onPolicyChange({ target_fee_ratio: Number((pct / 100).toFixed(4)) });
                        }
                      }}
                      className="mono-slider w-28 sm:w-32"
                      aria-label={`${t("policyBar.targetFeeRatio")} 6% – 30%`}
                    />
                    <span className="font-mono text-[12px] text-[#8E8E93] tabular-nums">30%</span>
                  </div>
                  <span
                    className="min-w-[56px] rounded-full px-2.5 py-0.5 text-center font-mono font-bold text-[#000000] tabular-nums"
                    style={{ backgroundColor: CUSTOM.HERO }}
                  >
                    {targetPct.toFixed(1)}%
                  </span>
                </>
              )}
            </div>

            {/* Budget Settings Popover Trigger (Option A) */}
            <div className="relative" ref={budgetPopRef}>
              <button
                type="button"
                onClick={() => {
                  const next = !budgetPopoverOpen;
                  if (next) {
                    setStoreMenuOpen(false);
                    onPromoPopoverChange(false);
                  }
                  onBudgetPopoverChange(next);
                }}
                className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-[#F5F5F7] px-3.5 py-2 text-[12px] font-medium text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
              >
                <span
                  className="h-2 w-2 rounded-full"
                  style={{
                    backgroundColor: budgetConfirmed ? "#22C55E" : CUSTOM.CAUTION_BORDER,
                  }}
                />
                <span className="tabular-nums">{budgetLabel}</span>
                <ChevronDown className="h-3.5 w-3.5 text-[#71717A]" />
              </button>

              {budgetPopoverOpen && (
                <div className="absolute right-0 top-[calc(100%+8px)] z-40 w-[300px] space-y-3 rounded-[18px] border border-[#EAE9EC] bg-white p-4 text-[12px] shadow-xl">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[#000000]">
                      {t("policyBar.budgetPopoverTitle")}
                    </span>
                    <button
                      type="button"
                      onClick={() => onBudgetPopoverChange(false)}
                      className="text-[#71717A] hover:text-[#000000]"
                    >
                      {t("policyBar.close")}
                    </button>
                  </div>

                  <label className="block space-y-1">
                    <span className="text-[#6E6E73]">
                      {t("policyBar.remainingApprovedCap")}
                    </span>
                    <input
                      type="number"
                      min={0}
                      step={100}
                      value={hardDraft}
                      onChange={(e) => setHardDraft(e.target.value)}
                      placeholder={t("policyBar.hardCapPlaceholder")}
                      className="w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-3 py-1.5 font-mono text-[12px] text-[#000000] tabular-nums focus:border-[#000000] focus:bg-white focus:outline-none"
                    />
                  </label>

                  <label className="block space-y-1">
                    <span className="text-[#6E6E73]">
                      {t("policyBar.targetGmvRef", {
                        currency: policy?.ad_currency ?? displayCurrency,
                      })}
                    </span>
                    <input
                      type="number"
                      min={0}
                      step={1000}
                      value={gmvDraft}
                      onChange={(e) => setGmvDraft(e.target.value)}
                      placeholder={t("policyBar.targetGmvPlaceholder")}
                      className="w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-3 py-1.5 font-mono text-[12px] text-[#000000] tabular-nums focus:border-[#000000] focus:bg-white focus:outline-none"
                    />
                  </label>

                  <div className="flex items-center justify-between pt-1">
                    <button
                      type="button"
                      onClick={handleClearBudget}
                      className="text-[#71717A] hover:text-[#000000]"
                    >
                      {t("policyBar.clearBudget")}
                    </button>
                    <button
                      type="button"
                      onClick={handleApplyBudget}
                      className="rounded-full bg-[#000000] px-3.5 py-1.5 font-medium text-white transition-opacity hover:opacity-85"
                    >
                      {t("policyBar.applyBudget")}
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Exogenous Promo Calendar Popover */}
            <PromoCalendarPopover
              decisionDate={decisionDate}
              promoDates={promoDates}
              promoPresets={promoPresets}
              connectionMode={connectionMode}
              open={promoPopoverOpen}
              onOpenChange={(next) => {
                if (next) {
                  setStoreMenuOpen(false);
                  onBudgetPopoverChange(false);
                }
                onPromoPopoverChange(next);
              }}
              onPromoDatesChange={onPromoDatesChange}
            />

            {/* Upload Data Pill */}
            <button
              type="button"
              onClick={onOpenUpload}
              className="whitespace-nowrap rounded-full bg-[#F5F5F7] px-3.5 py-2 text-[12px] font-medium text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
            >
              {t("policyBar.upload")}
            </button>

            {/* Signature Pure-Black Export Snapshot Pill */}
            <button
              type="button"
              disabled={!snapshot && !monthEndSummary}
              onClick={onExportSnapshot}
              className="whitespace-nowrap rounded-full bg-[#000000] px-4 py-2 text-[12px] font-medium text-white transition-colors hover:bg-[#18181B] disabled:cursor-not-allowed disabled:opacity-45"
            >
              {t("policyBar.exportSnapshot")}
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
