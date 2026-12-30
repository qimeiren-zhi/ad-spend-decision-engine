import { AlertCircle, Download, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import { ApiRequestError, validateUploadLive } from "../services/api";
import { CUSTOM } from "../theme/customTokens";
import type { ValidateApiResponse } from "../types/snapshot";

interface Props {
  open: boolean;
  connectionMode: ConnectionMode;
  promoPresets: string[];
  onClose: () => void;
  onSuccess: (res: ValidateApiResponse) => void;
}

const STANDARD_TEMPLATE_CSV = [
  "date,gmv_local,gr_local,refund_local,spend_ad,ad_gr_ad,attr_share,is_promo",
  "2025-12-01,25000000,27500000,500000,100.00,980.00,0.92,0",
  "2025-12-02,28400000,31200000,300000,115.50,1120.00,0.94,0",
  "2025-12-12,62000000,68200000,900000,260.00,2450.00,0.96,1",
].join("\n");

function deriveStoreName(filename: string): string {
  return filename
    .replace(/\.(xlsx|xlsm|csv)$/i, "")
    .replace(/[_-]+/g, " ")
    .trim();
}

/**
 * Wide Upload & Clean-Room Validation Modal (FRONTEND_SPEC.md v1.0 §4.1):
 * - Drag-and-drop .xlsx/.csv zone + Download Standard Template CSV link
 * - Store Name (store_id) input auto-filled from filename
 * - Local / Ad currency & Promo preset select + optional custom promo CSV
 * - NO sheet-name input, NO date-format selector, NO "Reset to Demo" button
 * - Success closes modal immediately, saves to browser-local multi-store, & refreshes dashboard
 * - HTTP 422 TIER3_SHEET_FORBIDDEN stays open with dark #18181B plain-language intercept card
 */
export function UploadModal({
  open,
  connectionMode,
  promoPresets,
  onClose,
  onSuccess,
}: Props) {
  const { t } = useTranslation();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [file, setFile] = useState<File | null>(null);
  const [promoFile, setPromoFile] = useState<File | null>(null);
  const [storeName, setStoreName] = useState("");
  const [localCurrency, setLocalCurrency] = useState("VND");
  const [adCurrency, setAdCurrency] = useState("USD");
  const [promoPreset, setPromoPreset] = useState("");
  const [dragging, setDragging] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [tier3Blocked, setTier3Blocked] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const pickMainFile = (selected: File | null) => {
    setFile(selected);
    setTier3Blocked(false);
    setErrorMsg(null);
    if (selected) {
      setStoreName((prev) => (prev.trim() ? prev : deriveStoreName(selected.name)));
    }
  };

  const handleDownloadTemplate = () => {
    const blob = new Blob([`\uFEFF${STANDARD_TEMPLATE_CSV}`], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "fee_ratio_daily_template.csv";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setTier3Blocked(false);
    if (!file) {
      setErrorMsg(t("upload.missingFile"));
      return;
    }

    const finalStoreName =
      storeName.trim() || deriveStoreName(file.name) || "Uploaded_Store";

    const formData = new FormData();
    formData.append("file", file);
    formData.append("store_id", finalStoreName);
    formData.append("local_currency", localCurrency.trim().toUpperCase() || "USD");
    formData.append("ad_currency", adCurrency.trim().toUpperCase() || "USD");
    if (promoPreset && !promoFile) formData.append("promo_preset", promoPreset);
    if (promoFile) formData.append("promo_file", promoFile);

    setSubmitting(true);
    try {
      const res = await validateUploadLive(formData);
      // Pass-through: close modal immediately, save store locally, and refresh 5-card dashboard
      onSuccess(res);
      setFile(null);
      setPromoFile(null);
      setStoreName("");
      setTier3Blocked(false);
      setErrorMsg(null);
      onClose();
    } catch (err: unknown) {
      if (err instanceof ApiRequestError) {
        if (err.code === "TIER3_SHEET_FORBIDDEN") {
          setTier3Blocked(true);
          return;
        }
        const key = `errors.${err.code}`;
        const translated = t(key);
        setErrorMsg(translated !== key ? translated : err.message);
      } else {
        setErrorMsg(t("errors.NETWORK_OFFLINE"));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="upload-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="max-h-[90vh] w-full max-w-2xl space-y-5 overflow-y-auto rounded-[24px] bg-white p-6 shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="font-mono text-[12px] uppercase tracking-[0.08em] text-[#71717A]">
              {t("upload.eyebrow")}
            </div>
            <h2
              id="upload-modal-title"
              className="mt-0.5 text-[22px] font-semibold tracking-[-0.02em] text-[#000000]"
            >
              {t("upload.title")}
            </h2>
            <p className="mt-1 text-[12.5px] text-[#6E6E73]">{t("upload.subtitle")}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#F5F5F7] text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
            aria-label={t("evidence.close")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {connectionMode === "offline" && (
          <div
            className="rounded-2xl px-4 py-2.5 text-[12px]"
            style={{
              backgroundColor: CUSTOM.CAUTION_BG,
              color: CUSTOM.CAUTION_INK,
            }}
          >
            {t("upload.offlineUploadNote")}
          </div>
        )}

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4">
          {/* Drag & Drop Zone */}
          <div
            onDragEnter={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={(e) => {
              e.preventDefault();
              setDragging(false);
            }}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              const dropped = e.dataTransfer.files?.[0] ?? null;
              pickMainFile(dropped);
            }}
            onClick={() => fileInputRef.current?.click()}
            className={`cursor-pointer rounded-[18px] border border-dashed p-5 transition-colors ${
              dragging
                ? "border-[#000000] bg-white"
                : "border-[#D3D2D4] bg-[#F5F5F7] hover:bg-[#EFEFF2]"
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xlsm,.csv"
              onChange={(e) => pickMainFile(e.target.files?.[0] ?? null)}
              className="hidden"
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-0.5">
                <div className="text-[14px] font-semibold text-[#000000]">
                  {file ? t("upload.selectedFile", { name: file.name }) : t("upload.dropTitle")}
                </div>
                <div className="text-[12px] text-[#6E6E73]">{t("upload.dropSubtitle")}</div>
              </div>
              <span className="rounded-full bg-white px-2.5 py-1 font-mono text-[11.5px] font-medium text-[#18181B]">
                UTF-8 / XLSX
              </span>
            </div>
          </div>

          {/* Store Name + Currencies */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-12">
            <label className="block sm:col-span-6">
              <span className="mb-1 block text-[12px] font-medium text-[#6E6E73]">
                {t("upload.storeName")}
              </span>
              <input
                type="text"
                value={storeName}
                onChange={(e) => setStoreName(e.target.value)}
                placeholder={t("upload.storeNamePlaceholder")}
                className="h-9 w-full rounded-xl bg-[#F5F5F7] px-3 text-[12.5px] font-medium text-[#000000] focus:bg-white focus:outline-none focus:ring-1 focus:ring-black/25"
              />
            </label>
            <label className="block sm:col-span-3">
              <span className="mb-1 block text-[12px] font-medium text-[#6E6E73]">
                {t("upload.localCurrency")}
              </span>
              <input
                type="text"
                value={localCurrency}
                onChange={(e) => setLocalCurrency(e.target.value)}
                maxLength={6}
                className="h-9 w-full rounded-xl bg-[#F5F5F7] px-3 font-mono text-[12.5px] font-medium uppercase text-[#000000] focus:bg-white focus:outline-none focus:ring-1 focus:ring-black/25"
              />
            </label>
            <label className="block sm:col-span-3">
              <span className="mb-1 block text-[12px] font-medium text-[#6E6E73]">
                {t("upload.adCurrency")}
              </span>
              <input
                type="text"
                value={adCurrency}
                onChange={(e) => setAdCurrency(e.target.value)}
                maxLength={6}
                className="h-9 w-full rounded-xl bg-[#F5F5F7] px-3 font-mono text-[12.5px] font-medium uppercase text-[#000000] focus:bg-white focus:outline-none focus:ring-1 focus:ring-black/25"
              />
            </label>
          </div>

          {/* Promo Preset + Custom Promo CSV */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-1 block text-[12px] font-medium text-[#6E6E73]">
                {t("upload.promoPreset")}
              </span>
              <select
                value={promoPreset}
                onChange={(e) => setPromoPreset(e.target.value)}
                className="h-9 w-full rounded-xl bg-[#F5F5F7] px-3 text-[12.5px] font-medium text-[#000000] focus:bg-white focus:outline-none focus:ring-1 focus:ring-black/25"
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

            <div className="block">
              <div className="mb-1 flex items-center justify-between gap-2">
                <label
                  htmlFor="upload-promo-file"
                  className="text-[12px] font-medium text-[#6E6E73]"
                >
                  {t("upload.customPromoFile")}
                </label>
                <a
                  href={`${import.meta.env.BASE_URL}templates/promo_calendar_template.csv`}
                  download="promo_calendar_template.csv"
                  className="inline-flex items-center gap-1 whitespace-nowrap text-[11px] font-medium text-[#000000] underline decoration-[#C2FF47] decoration-2 underline-offset-2 hover:opacity-75"
                >
                  <Download className="h-3 w-3" />
                  <span>{t("upload.downloadPromoTemplate")}</span>
                </a>
              </div>
              <input
                id="upload-promo-file"
                type="file"
                accept=".csv,.xlsx,.xlsm"
                onChange={(e) => setPromoFile(e.target.files?.[0] ?? null)}
                className="block h-9 w-full rounded-xl bg-[#F5F5F7] px-2.5 py-1.5 text-[12px] text-[#3A3A3C] file:mr-2.5 file:rounded-lg file:border-0 file:bg-white file:px-2.5 file:py-0.5 file:text-[11.5px] file:font-medium file:text-[#000000]"
              />
            </div>
          </div>

          {/* Dark High-Contrast Tier 3 Clean-Room Intercept Card */}
          {tier3Blocked && (
            <div className="space-y-2 rounded-[16px] bg-[#18181B] p-4 text-white">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[14px] font-semibold text-white">
                  {t("upload.tier3Title")}
                </span>
                <span className="font-mono text-[11px] text-[#FCA5A5]">
                  TIER3_SHEET_FORBIDDEN
                </span>
              </div>
              <p className="text-[12.5px] leading-relaxed text-white/85">
                {t("upload.tier3Body")}
              </p>
              <div className="flex justify-end pt-1">
                <button
                  type="button"
                  onClick={() => {
                    setTier3Blocked(false);
                    setFile(null);
                  }}
                  className="rounded-full bg-white px-3.5 py-1 text-[12px] font-medium text-[#000000] transition-colors hover:bg-[#C2FF47]"
                >
                  {t("upload.tier3Reset")}
                </button>
              </div>
            </div>
          )}

          {/* Standard Validation Error */}
          {errorMsg && !tier3Blocked && (
            <div
              className="flex items-start gap-2 rounded-2xl px-4 py-2.5 text-[12.5px]"
              style={{
                backgroundColor: CUSTOM.ALERT_BG,
                color: CUSTOM.ALERT_INK,
              }}
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Footer: Template CSV link + Required hint | Cancel & Submit */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E5E4E8] pt-4">
            <div className="space-y-0.5">
              <button
                type="button"
                onClick={handleDownloadTemplate}
                className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#000000] underline decoration-[#C2FF47] decoration-2 underline-offset-4 hover:opacity-75"
              >
                <Download className="h-3.5 w-3.5" />
                <span>{t("upload.downloadTemplate")}</span>
              </button>
              <div className="font-mono text-[11px] text-[#71717A]">
                {t("upload.requiredColsHint")}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-full bg-[#F5F5F7] px-4 py-2 text-[12.5px] font-medium text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
              >
                {t("upload.cancel")}
              </button>
              <button
                type="submit"
                disabled={submitting || connectionMode === "offline"}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#000000] px-4 py-2 text-[12.5px] font-medium text-white transition-opacity hover:opacity-85 disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Upload className="h-3.5 w-3.5" />
                <span>{submitting ? t("upload.validating") : t("upload.submit")}</span>
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
