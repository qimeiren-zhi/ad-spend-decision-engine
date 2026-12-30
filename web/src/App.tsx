import { AlertCircle, Loader2, RefreshCw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { BentoDashboard } from "./components/BentoDashboard";
import { EvidenceDrawer } from "./components/EvidenceDrawer";
import { PolicyBar } from "./components/PolicyBar";
import { UploadModal } from "./components/UploadModal";
import { useDecisionSnapshot } from "./hooks/useDecisionSnapshot";
import { CUSTOM } from "./theme/customTokens";
import type { ValidateApiResponse } from "./types/snapshot";

export function App() {
  const { t } = useTranslation();
  const state = useDecisionSnapshot();

  const [uploadOpen, setUploadOpen] = useState(false);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [budgetPopoverOpen, setBudgetPopoverOpen] = useState(false);
  const [promoPopoverOpen, setPromoPopoverOpen] = useState(false);
  const [replayTick, setReplayTick] = useState(0);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2400);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const showFallbackFx = Boolean(
    (state.isMonthEndClosed
      ? state.monthEndSummary?.fx_calibration.fallback_warning
      : state.snapshot?.meta.fx_calibration.fallback_warning) ||
      state.error?.code === "FX_CALIBRATION_FAILED",
  );

  const activeMonthEnd = state.isMonthEndClosed ? state.monthEndSummary : null;
  const activeFooterDate =
    activeMonthEnd?.decision_date ?? state.snapshot?.meta.decision_date ?? "";
  const latestMidMonthDate = (() => {
    if (activeMonthEnd) {
      const ym = activeMonthEnd.decision_date.slice(0, 7);
      const sameMonth = state.midMonthDates.filter(
        (d) => d.slice(0, 7) === ym && d < activeMonthEnd.decision_date,
      );
      if (sameMonth.length > 0) return sameMonth[sameMonth.length - 1];
    }
    return state.midMonthDates.length > 0
      ? state.midMonthDates[state.midMonthDates.length - 1]
      : null;
  })();

  const handleExportSnapshot = () => {
    const filename = state.exportSnapshotJson();
    if (filename) {
      setToast(t("app.exportedToast", { filename }));
    }
  };

  const handleSelectStore = async (storeId: string) => {
    const opt = state.storeOptions.find((o) => o.id === storeId);
    await state.selectStore(storeId);
    if (opt) setToast(t("app.storeSwitchedToast", { name: opt.name }));
  };

  const handleDeleteLocalStore = async (storeId: string) => {
    const opt = state.storeOptions.find((o) => o.id === storeId);
    await state.deleteLocalStore(storeId);
    if (opt) setToast(t("app.storeDeletedToast", { name: opt.name }));
  };

  const handleUploadSuccess = (res: ValidateApiResponse) => {
    const savedName = state.applyUploadedTable(res);
    setToast(t("app.storeSwitchedToast", { name: savedName }));
  };

  return (
    <div className="min-h-screen bg-[#FFFFFF] text-[#18181B]">
      <PolicyBar
        snapshot={state.snapshot}
        monthEndSummary={activeMonthEnd}
        isMonthEndClosed={state.isMonthEndClosed}
        policy={state.policy}
        decisionDate={state.decisionDate}
        availableDates={state.availableDates}
        promoDates={state.promoDates}
        promoPresets={state.promoPresets}
        connectionMode={state.connectionMode}
        dataSource={state.dataSource}
        activeStoreId={state.activeStoreId}
        storeOptions={state.storeOptions}
        showFallbackFx={showFallbackFx}
        budgetPopoverOpen={budgetPopoverOpen}
        promoPopoverOpen={promoPopoverOpen}
        onBudgetPopoverChange={(open) => {
          setBudgetPopoverOpen(open);
          if (open) setPromoPopoverOpen(false);
        }}
        onPromoPopoverChange={(open) => {
          setPromoPopoverOpen(open);
          if (open) setBudgetPopoverOpen(false);
        }}
        onPromoDatesChange={state.setPromoDates}
        onDecisionDateChange={state.setDecisionDate}
        onPolicyChange={state.updatePolicy}
        onSelectStore={handleSelectStore}
        onDeleteLocalStore={handleDeleteLocalStore}
        onOpenUpload={() => setUploadOpen(true)}
        onOpenEvidence={() => setEvidenceOpen(true)}
        onExportSnapshot={handleExportSnapshot}
        onReplayAll={() => setReplayTick((n) => n + 1)}
      />

      <main className="px-4 pb-8 pt-3 sm:px-6 lg:px-8">
        {/* Conditional slim global notices (zero height when clean) */}
        {(showFallbackFx ||
          state.offlineSnappedKey ||
          state.offlineOverrideWarning ||
          state.error ||
          state.loading) && (
          <div className="mx-auto mb-3 max-w-[1360px] space-y-2">
            {showFallbackFx && (
              <div
                className="rounded-2xl px-4 py-2 text-[12px]"
                style={{
                  backgroundColor: CUSTOM.CAUTION_BG,
                  color: CUSTOM.CAUTION_INK,
                }}
              >
                {t("policyBar.fallbackFxNotice")}
              </div>
            )}

            {state.offlineSnappedKey && (
              <div
                className="rounded-2xl px-4 py-2 text-[12px]"
                style={{
                  backgroundColor: CUSTOM.CAUTION_BG,
                  color: CUSTOM.CAUTION_INK,
                }}
              >
                {t("app.offlineSnappedNotice", { key: state.offlineSnappedKey })}
              </div>
            )}

            {state.offlineOverrideWarning && (
              <div
                className="rounded-2xl px-4 py-2 text-[12px]"
                style={{
                  backgroundColor: CUSTOM.CAUTION_BG,
                  color: CUSTOM.CAUTION_INK,
                }}
              >
                {t("app.offlineOverrideNote")}
              </div>
            )}

            {state.error && (
              <div
                className="flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-2 text-[12.5px]"
                style={{
                  backgroundColor: CUSTOM.ALERT_BG,
                  color: CUSTOM.ALERT_INK,
                }}
              >
                <div className="flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  <span>
                    {t(`errors.${state.error.code}`, {
                      defaultValue: state.error.message,
                    })}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={state.retryEvaluate}
                    className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11.5px] font-semibold text-[#991B1B]"
                  >
                    <RefreshCw className="h-3 w-3" />
                    {t("app.retry")}
                  </button>
                  <button
                    type="button"
                    onClick={state.dismissError}
                    className="rounded-full p-1 hover:bg-black/5"
                    aria-label={t("app.dismiss")}
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}

            {state.loading && (
              <div className="flex items-center gap-2 px-1 text-[12px] text-[#6E6E73]">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>{t("app.loading")}</span>
              </div>
            )}
          </div>
        )}

        {/* Single-View 5-Card Bento Workspace */}
        {state.initializing ? (
          <div className="mx-auto flex h-72 max-w-[1360px] items-center justify-center">
            <div className="flex items-center gap-2.5 rounded-full bg-[#F5F5F7] px-5 py-2.5 text-[13px] font-medium text-[#18181B]">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>{t("app.loading")}</span>
            </div>
          </div>
        ) : state.snapshot || activeMonthEnd ? (
          <div
            className={`transition-opacity duration-200 ${
              state.loading ? "opacity-75" : "opacity-100"
            }`}
          >
            <BentoDashboard
              snapshot={state.snapshot}
              monthEndSummary={activeMonthEnd}
              latestMidMonthDate={latestMidMonthDate}
              table={state.table}
              policy={state.policy}
              promoDates={state.promoDates}
              overrides={state.overrides}
              connectionMode={state.connectionMode}
              replayTick={replayTick}
              onApplyOverrides={state.setOverrides}
              onSelectDecisionDate={state.setDecisionDate}
              onOpenBudgetPopover={() => {
                setPromoPopoverOpen(false);
                setBudgetPopoverOpen(true);
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
            />
          </div>
        ) : (
          <div className="mx-auto flex h-56 max-w-[1360px] items-center justify-center rounded-[24px] bg-[#F5F5F7] text-[13px] text-[#6E6E73]">
            {t("app.noSnapshot")}
          </div>
        )}

        {/* Minimal 1-line footer */}
        {(state.snapshot || activeMonthEnd) && (
          <footer className="mx-auto mt-6 flex max-w-[1360px] flex-wrap items-center justify-between gap-2 text-[12px] text-[#8E8E93]">
            <span>
              {t("app.footerNote", { date: activeFooterDate })}
            </span>
            <button
              type="button"
              onClick={() => setEvidenceOpen(true)}
              className="underline decoration-[#D3D2D4] underline-offset-4 transition-colors hover:text-[#000000]"
            >
              {t("app.footerBoundaryLink")}
            </button>
          </footer>
        )}
      </main>

      <UploadModal
        open={uploadOpen}
        connectionMode={state.connectionMode}
        promoPresets={state.promoPresets}
        onClose={() => setUploadOpen(false)}
        onSuccess={handleUploadSuccess}
      />

      {state.snapshot && (
        <EvidenceDrawer
          open={evidenceOpen}
          snapshot={state.snapshot}
          backtest={state.backtest}
          onClose={() => setEvidenceOpen(false)}
        />
      )}

      {/* Subtle top-center toast feedback */}
      {toast && (
        <div
          role="status"
          className="fixed left-1/2 top-5 z-50 -translate-x-1/2 whitespace-nowrap rounded-full bg-[#000000] px-4 py-2 text-[12px] font-medium text-white shadow-lg"
        >
          {toast}
        </div>
      )}
    </div>
  );
}

export default App;
