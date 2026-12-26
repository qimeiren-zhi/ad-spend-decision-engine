import { AlertCircle, RotateCcw, Upload, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiRequestError, validateUploadLive } from "../services/api";
import { CUSTOM } from "../theme/customTokens";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import type { ValidateApiResponse } from "../types/snapshot";

interface Props {
  open: boolean;
  connectionMode: ConnectionMode;
  promoPresets: string[];
  onClose: () => void;
  onSuccess: (res: ValidateApiResponse) => void;
  onResetToDemo: () => Promise<void>;
}

export function UploadModal({
  open,
  connectionMode,
  promoPresets,
  onClose,
  onSuccess,
  onResetToDemo,
}: Props) {
  const { t } = useTranslation();
  const [file, setFile] = useState<File | null>(null);
  const [promoFile, setPromoFile] = useState<File | null>(null);
  const [localCurrency, setLocalCurrency] = useState("VND");
  const [adCurrency, setAdCurrency] = useState("USD");
  const [dateFormat, setDateFormat] = useState("");
  const [promoPreset, setPromoPreset] = useState("");
  const [sheetName, setSheetName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!file) {
      setErrorMsg(t("upload.missingFile"));
      return;
    }

    const formData = new FormData();
    formData.append("file", file);
    formData.append("local_currency", localCurrency.trim().toUpperCase() || "USD");
    formData.append("ad_currency", adCurrency.trim().toUpperCase() || "USD");
    if (dateFormat) formData.append("date_format", dateFormat);
    if (promoPreset && !promoFile) formData.append("promo_preset", promoPreset);
    if (promoFile) formData.append("promo_file", promoFile);
    if (sheetName.trim()) formData.append("sheet_name", sheetName.trim());

    setSubmitting(true);
    try {
      const res = await validateUploadLive(formData);
      onSuccess(res);
      onClose();
      setFile(null);
      setPromoFile(null);
    } catch (err: unknown) {
      if (err instanceof ApiRequestError) {
        const key = `errors.${err.code}`;
        const translated = t(key);
        setErrorMsg(translated !== key ? `${translated} (${err.message})` : err.message);
      } else {
        setErrorMsg(t("errors.NETWORK_OFFLINE"));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleReset = async () => {
    setErrorMsg(null);
    await onResetToDemo();
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="upload-modal-title"
    >
      <div className="ledgerix-card w-full max-w-lg overflow-hidden p-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2
              id="upload-modal-title"
              className="text-[19px] font-semibold tracking-[-0.02em] text-[#000000]"
            >
              {t("upload.title")}
            </h2>
            <p className="mt-1 text-[12.5px] text-[#6E6E73]">{t("upload.subtitle")}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full p-1.5 text-[#6E6E73] transition-colors hover:bg-[#F5F5F7] hover:text-[#000000]"
            aria-label={t("evidence.close")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {connectionMode === "offline" && (
          <div
            className="mt-4 rounded-2xl border px-3.5 py-2.5 text-[12px]"
            style={{
              backgroundColor: CUSTOM.CAUTION_BG,
              borderColor: CUSTOM.CAUTION_BORDER,
              color: CUSTOM.CAUTION_INK,
            }}
          >
            {t("upload.offlineUploadNote")}
          </div>
        )}

        {errorMsg && (
          <div
            className="mt-4 flex items-start gap-2 rounded-2xl border px-3.5 py-2.5 text-[12px]"
            style={{
              backgroundColor: CUSTOM.ALERT_BG,
              borderColor: CUSTOM.ALERT_BORDER,
              color: CUSTOM.ALERT_INK,
            }}
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
          {/* Primary file */}
          <label className="block">
            <span className="ledgerix-micro-label mb-1 block">{t("upload.fileLabel")}</span>
            <input
              type="file"
              accept=".xlsx,.xlsm,.csv"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="block w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-3 py-2 text-[12.5px] text-[#000000] file:mr-3 file:rounded-lg file:border-0 file:bg-[#000000] file:px-3 file:py-1 file:text-[11.5px] file:font-medium file:text-white"
            />
          </label>

          {/* Currencies & Date Format */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="block">
              <span className="ledgerix-micro-label mb-1 block">{t("upload.localCurrency")}</span>
              <input
                type="text"
                value={localCurrency}
                onChange={(e) => setLocalCurrency(e.target.value)}
                maxLength={6}
                className="h-9 w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-3 text-[12.5px] font-medium uppercase focus:border-[#000000] focus:bg-white focus:outline-none"
              />
            </label>
            <label className="block">
              <span className="ledgerix-micro-label mb-1 block">{t("upload.adCurrency")}</span>
              <input
                type="text"
                value={adCurrency}
                onChange={(e) => setAdCurrency(e.target.value)}
                maxLength={6}
                className="h-9 w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-3 text-[12.5px] font-medium uppercase focus:border-[#000000] focus:bg-white focus:outline-none"
              />
            </label>
            <label className="block">
              <span className="ledgerix-micro-label mb-1 block">{t("upload.dateFormat")}</span>
              <select
                value={dateFormat}
                onChange={(e) => setDateFormat(e.target.value)}
                className="h-9 w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-2.5 text-[12px] font-medium focus:border-[#000000] focus:bg-white focus:outline-none"
              >
                <option value="">{t("upload.dateFormatAuto")}</option>
                <option value="%m/%d/%Y">{t("upload.dateFormatUS")}</option>
                <option value="%d/%m/%Y">{t("upload.dateFormatEU")}</option>
              </select>
            </label>
          </div>

          {/* Promo Preset & Sheet Name */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="ledgerix-micro-label mb-1 block">{t("upload.promoPreset")}</span>
              <select
                value={promoPreset}
                onChange={(e) => setPromoPreset(e.target.value)}
                className="h-9 w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-2.5 text-[12px] font-medium focus:border-[#000000] focus:bg-white focus:outline-none"
              >
                <option value="">{t("upload.promoPresetNone")}</option>
                {promoPresets.map((p) => {
                  const k = `upload.presets.${p}`;
                  const label = t(k);
                  return (
                    <option key={p} value={p}>
                      {label !== k ? label : p}
                    </option>
                  );
                })}
              </select>
            </label>
            <label className="block">
              <span className="ledgerix-micro-label mb-1 block">{t("upload.sheetName")}</span>
              <input
                type="text"
                value={sheetName}
                onChange={(e) => setSheetName(e.target.value)}
                placeholder={t("upload.sheetNamePlaceholder")}
                className="h-9 w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-3 text-[12px] focus:border-[#000000] focus:bg-white focus:outline-none"
              />
            </label>
          </div>

          {/* Optional Custom Promo CSV */}
          <label className="block">
            <span className="ledgerix-micro-label mb-1 block">{t("upload.customPromoFile")}</span>
            <input
              type="file"
              accept=".csv"
              onChange={(e) => setPromoFile(e.target.files?.[0] ?? null)}
              className="block w-full rounded-xl border border-[#EAE9EC] bg-[#F5F5F7] px-3 py-1.5 text-[12px] text-[#3A3A3C] file:mr-3 file:rounded-lg file:border-0 file:bg-[#EFEFF2] file:px-2.5 file:py-1 file:text-[11px] file:font-medium file:text-[#000000]"
            />
          </label>

          {/* Footer actions */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#EAE9EC] pt-4">
            <button
              type="button"
              onClick={handleReset}
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] font-medium text-[#6E6E73] transition-colors hover:bg-[#F5F5F7] hover:text-[#000000]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              {t("upload.resetToDemo")}
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-full border border-[#EAE9EC] bg-white px-4 py-1.5 text-[12.5px] font-medium text-[#3A3A3C] hover:bg-[#F5F5F7]"
              >
                {t("upload.cancel")}
              </button>
              <button
                type="submit"
                disabled={submitting || connectionMode === "offline"}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#000000] px-4 py-1.5 text-[12.5px] font-medium text-white transition-opacity hover:opacity-85 disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Upload className="h-3.5 w-3.5" />
                {submitting ? t("upload.validating") : t("upload.submit")}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
