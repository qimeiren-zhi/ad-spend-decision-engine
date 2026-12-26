import { AlertCircle, Loader2, RefreshCw, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { BentoDashboard } from "./components/BentoDashboard";
import { EvidenceDrawer } from "./components/EvidenceDrawer";
import { FlowDashboard } from "./components/FlowDashboard";
import { PolicyBar, type LayoutMode } from "./components/PolicyBar";
import { UploadModal } from "./components/UploadModal";
import { useDecisionSnapshot } from "./hooks/useDecisionSnapshot";
import { CUSTOM } from "./theme/customTokens";

export function App() {
  const { t } = useTranslation();
  const state = useDecisionSnapshot();

  const [layoutMode, setLayoutMode] = useState<LayoutMode>("flow");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [evidenceOpen, setEvidenceOpen] = useState(false);

  const showFallbackFx = Boolean(
    state.snapshot?.meta.fx_calibration.fallback_warning ||
      state.error?.code === "FX_CALIBRATION_FAILED",
  );

  return (
    <div className="min-h-screen bg-[#F5F5F7] text-[#000000]">
      <PolicyBar
        snapshot={state.snapshot}
        policy={state.policy}
        decisionDate={state.decisionDate}
        availableDates={state.availableDates}
        connectionMode={state.connectionMode}
        dataSource={state.dataSource}
        layoutMode={layoutMode}
        showFallbackFx={showFallbackFx}
        onLayoutChange={setLayoutMode}
        onDecisionDateChange={state.setDecisionDate}
        onPolicyChange={state.updatePolicy}
        onOpenUpload={() => setUploadOpen(true)}
        onOpenEvidence={() => setEvidenceOpen(true)}
      />

      <main className="px-4 py-6 sm:px-6">
        {/* Global notices */}
        <div className="mx-auto mb-4 max-w-[1380px] space-y-2">
          {state.offlineSnappedKey && (
            <div
              className="flex items-center justify-between gap-2 rounded-2xl border px-4 py-2 text-[12px]"
              style={{
                backgroundColor: CUSTOM.CAUTION_BG,
                borderColor: CUSTOM.CAUTION_BORDER,
                color: CUSTOM.CAUTION_INK,
              }}
            >
              <span>
                {t("app.offlineSnappedNotice", { key: state.offlineSnappedKey })}
              </span>
            </div>
          )}

          {state.offlineOverrideWarning && (
            <div
              className="rounded-2xl border px-4 py-2 text-[12px]"
              style={{
                backgroundColor: CUSTOM.CAUTION_BG,
                borderColor: CUSTOM.CAUTION_BORDER,
                color: CUSTOM.CAUTION_INK,
              }}
            >
              {t("app.offlineOverrideNote")}
            </div>
          )}

          {state.error && (
            <div
              className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-2.5 text-[12.5px]"
              style={{
                backgroundColor: CUSTOM.ALERT_BG,
                borderColor: CUSTOM.ALERT_BORDER,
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
                  className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-semibold text-[#991B1B]"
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

        {/* Workspace body */}
        {state.initializing ? (
          <div className="mx-auto flex h-64 max-w-6xl items-center justify-center">
            <div className="flex items-center gap-2.5 rounded-full border border-[#EAE9EC] bg-white px-5 py-2.5 text-[13px] font-medium text-[#3A3A3C] shadow-ledgerix">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>{t("app.loading")}</span>
            </div>
          </div>
        ) : state.snapshot ? (
          layoutMode === "flow" ? (
            <FlowDashboard
              snapshot={state.snapshot}
              table={state.table}
              overrides={state.overrides}
              connectionMode={state.connectionMode}
              onApplyOverrides={state.setOverrides}
            />
          ) : (
            <BentoDashboard
              snapshot={state.snapshot}
              table={state.table}
              overrides={state.overrides}
              connectionMode={state.connectionMode}
              onApplyOverrides={state.setOverrides}
            />
          )
        ) : (
          <div className="mx-auto flex h-56 max-w-4xl items-center justify-center rounded-[24px] border border-dashed border-[#D4D4D8] bg-white text-[13px] text-[#6E6E73]">
            {t("app.noSnapshot")}
          </div>
        )}
      </main>

      <UploadModal
        open={uploadOpen}
        connectionMode={state.connectionMode}
        promoPresets={state.promoPresets}
        onClose={() => setUploadOpen(false)}
        onSuccess={state.applyUploadedTable}
        onResetToDemo={state.resetToDemo}
      />

      {state.snapshot && (
        <EvidenceDrawer
          open={evidenceOpen}
          snapshot={state.snapshot}
          backtest={state.backtest}
          onClose={() => setEvidenceOpen(false)}
        />
      )}
    </div>
  );
}

export default App;
