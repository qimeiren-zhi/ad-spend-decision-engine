import {
  Calendar,
  ChevronLeft,
  ChevronRight,
  Download,
  Upload,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import {
  ApiRequestError,
  fetchPromoPresetLive,
  parsePromoCalendar,
} from "../services/api";
import { CUSTOM } from "../theme/customTokens";
import {
  mergeImportedPromoDates,
  normalizePromoDates,
  parsePromoCsvClient,
} from "../utils/promoCalendar";

interface Props {
  decisionDate: string;
  promoDates: string[];
  promoPresets: string[];
  connectionMode: ConnectionMode;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onPromoDatesChange: (nextDates: string[]) => void;
}

const WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

function shiftYearMonth(ym: string, deltaMonths: number): string {
  const y = Number(ym.slice(0, 4));
  const m = Number(ym.slice(5, 7));
  if (!Number.isFinite(y) || !Number.isFinite(m)) return ym;
  const dt = new Date(Date.UTC(y, m - 1 + deltaMonths, 1));
  return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, "0")}`;
}

function fallbackYearMonth(decisionDate: string): string {
  if (/^\d{4}-\d{2}/.test(decisionDate)) return decisionDate.slice(0, 7);
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}

/**
 * Exogenous Promo Calendar Popover (Ledgerix pill trigger + white rounded-2xl card).
 * Single SSOT writer for store promoDates across Q1-Q4 evaluation & all chart highlights.
 */
export function PromoCalendarPopover({
  decisionDate,
  promoDates,
  promoPresets,
  connectionMode,
  open,
  onOpenChange,
  onPromoDatesChange,
}: Props) {
  const { t } = useTranslation();
  const rootRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const currentYm = fallbackYearMonth(decisionDate);
  const [viewMonth, setViewMonth] = useState<string>(currentYm);
  const [uploading, setUploading] = useState(false);
  const [presetValue, setPresetValue] = useState("");
  const [feedback, setFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  // Sync displayed month to decisionDate's month whenever opened
  useEffect(() => {
    if (open) {
      setViewMonth(fallbackYearMonth(decisionDate));
      setFeedback(null);
      setPresetValue("");
    }
  }, [open, decisionDate]);

  // Auto-dismiss success feedback after 4s
  useEffect(() => {
    if (!feedback || feedback.kind !== "success") return;
    const timer = window.setTimeout(() => setFeedback(null), 4000);
    return () => window.clearTimeout(timer);
  }, [feedback]);

  // Close on outside click or Escape
  useEffect(() => {
    if (!open) return;
    const onMouseDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        onOpenChange(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onOpenChange(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onOpenChange]);

  const promoSet = useMemo(() => new Set(normalizePromoDates(promoDates)), [promoDates]);

  const currentMonthCount = useMemo(() => {
    let n = 0;
    for (const d of promoSet) {
      if (d.slice(0, 7) === currentYm) n += 1;
    }
    return n;
  }, [promoSet, currentYm]);

  const viewMonthCount = useMemo(() => {
    let n = 0;
    for (const d of promoSet) {
      if (d.slice(0, 7) === viewMonth) n += 1;
    }
    return n;
  }, [promoSet, viewMonth]);

  const calendarCells = useMemo(() => {
    const year = Number(viewMonth.slice(0, 4));
    const month = Number(viewMonth.slice(5, 7));
    if (!Number.isFinite(year) || !Number.isFinite(month)) return [];
    const firstWeekdaySun0 = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
    const mondayOffset = (firstWeekdaySun0 + 6) % 7;
    const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();

    const cells: Array<{ iso: string; day: number } | null> = [];
    for (let i = 0; i < mondayOffset; i++) {
      cells.push(null);
    }
    for (let d = 1; d <= daysInMonth; d++) {
      cells.push({
        iso: `${year}-${String(month).padStart(2, "0")}-${String(d).padStart(2, "0")}`,
        day: d,
      });
    }
    return cells;
  }, [viewMonth]);

  const handleToggleDay = (iso: string) => {
    const next = new Set(promoSet);
    if (next.has(iso)) {
      next.delete(iso);
    } else {
      next.add(iso);
    }
    onPromoDatesChange(Array.from(next).sort());
  };

  const handleClearMonth = () => {
    const next = Array.from(promoSet).filter((d) => d.slice(0, 7) !== viewMonth);
    onPromoDatesChange(next);
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;

    setFeedback(null);
    const lowerName = file.name.toLowerCase();
    const isExcel = lowerName.endsWith(".xlsx") || lowerName.endsWith(".xlsm");

    setUploading(true);
    try {
      if (connectionMode === "live") {
        const res = await parsePromoCalendar(file);
        const merged = mergeImportedPromoDates(promoDates, res.dates);
        onPromoDatesChange(merged);
        setFeedback({
          kind: "success",
          text: t("promoCalendar.importSuccess", {
            count: res.dates.length,
            months: res.months_covered.length,
          }),
        });
      } else {
        if (isExcel) {
          setFeedback({
            kind: "error",
            text: t("promoCalendar.offlineXlsxError"),
          });
          return;
        }
        const text = await file.text();
        const parsed = parsePromoCsvClient(text);
        const merged = mergeImportedPromoDates(promoDates, parsed.dates);
        onPromoDatesChange(merged);
        setFeedback({
          kind: "success",
          text: t("promoCalendar.importSuccess", {
            count: parsed.dates.length,
            months: parsed.monthsCovered.length,
          }),
        });
      }
    } catch (err: unknown) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : err instanceof Error
            ? err.message
            : t("promoCalendar.importErrorFallback");
      setFeedback({
        kind: "error",
        text: msg || t("promoCalendar.importErrorFallback"),
      });
    } finally {
      setUploading(false);
    }
  };

  const handlePresetChange = async (e: React.ChangeEvent<HTMLSelectElement>) => {
    const name = e.target.value;
    setPresetValue("");
    if (!name || connectionMode !== "live") return;
    setFeedback(null);
    setUploading(true);
    try {
      const res = await fetchPromoPresetLive(name);
      const merged = mergeImportedPromoDates(promoDates, res.dates);
      onPromoDatesChange(merged);
      const labelKey = `upload.presets.${name}`;
      const translated = t(labelKey);
      const presetLabel = translated !== labelKey ? translated : name;
      setFeedback({
        kind: "success",
        text: t("promoCalendar.presetImported", {
          preset: presetLabel,
          count: res.dates.length,
        }),
      });
    } catch (err: unknown) {
      setFeedback({
        kind: "error",
        text:
          err instanceof Error
            ? err.message
            : t("promoCalendar.importErrorFallback"),
      });
    } finally {
      setUploading(false);
    }
  };

  const templateHref = `${import.meta.env.BASE_URL}templates/promo_calendar_template.csv`;

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        onClick={() => onOpenChange(!open)}
        aria-expanded={open}
        aria-label={t("promoCalendar.ariaLabel")}
        className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-[#F5F5F7] px-3.5 py-2 text-[12px] font-medium text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
      >
        <Calendar className="h-3.5 w-3.5 text-[#52525B]" />
        <span className="tabular-nums">
          {t("promoCalendar.pillLabel", { count: currentMonthCount })}
        </span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label={t("promoCalendar.ariaLabel")}
          className="absolute left-0 top-[calc(100%+8px)] z-40 w-[340px] space-y-3 rounded-2xl border border-[#EAE9EC] bg-white p-4 text-[12px] shadow-xl sm:left-auto sm:right-0"
        >
          {/* Month Header */}
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setViewMonth((ym) => shiftYearMonth(ym, -1))}
                aria-label={t("promoCalendar.prevMonth")}
                className="flex h-7 w-7 items-center justify-center rounded-full bg-[#F5F5F7] text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <span className="min-w-[74px] text-center font-mono text-[13.5px] font-semibold text-[#000000] tabular-nums">
                {viewMonth}
              </span>
              <button
                type="button"
                onClick={() => setViewMonth((ym) => shiftYearMonth(ym, 1))}
                aria-label={t("promoCalendar.nextMonth")}
                className="flex h-7 w-7 items-center justify-center rounded-full bg-[#F5F5F7] text-[#18181B] transition-colors hover:bg-[#EAE9EE]"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>

            {viewMonth !== currentYm && (
              <button
                type="button"
                onClick={() => setViewMonth(currentYm)}
                className="text-[11.5px] font-medium text-[#52525B] underline decoration-[#C2FF47] decoration-2 underline-offset-4 transition-colors hover:text-[#000000]"
              >
                {t("promoCalendar.backToCurrent")}
              </button>
            )}
          </div>

          {/* 7-Column Monday-First Grid */}
          <div className="space-y-1">
            <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-medium text-[#8E8E93]">
              {WEEKDAY_KEYS.map((wk) => (
                <div key={wk} className="py-0.5">
                  {t(`promoCalendar.weekdays.${wk}`)}
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-1">
              {calendarCells.map((cell, idx) => {
                if (!cell) {
                  return <div key={`blank-${idx}`} className="h-8" />;
                }
                const isActive = promoSet.has(cell.iso);
                const isDecisionDay = cell.iso === decisionDate;
                return (
                  <button
                    key={cell.iso}
                    type="button"
                    onClick={() => handleToggleDay(cell.iso)}
                    aria-pressed={isActive}
                    aria-label={cell.iso}
                    className={`flex h-8 w-full items-center justify-center rounded-full font-mono text-[12px] tabular-nums transition-colors ${
                      isActive
                        ? "font-bold text-[#000000] hover:brightness-95"
                        : "text-[#18181B] hover:bg-[#F5F5F7]"
                    } ${isDecisionDay ? "ring-1 ring-[#000000] ring-offset-1" : ""}`}
                    style={isActive ? { backgroundColor: CUSTOM.HERO } : undefined}
                  >
                    {cell.day}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Compact Sub-bar */}
          <div className="flex items-center justify-between text-[11.5px] text-[#6E6E73]">
            <span className="tabular-nums">
              {t("promoCalendar.monthCount", { count: viewMonthCount })}
            </span>
            <button
              type="button"
              disabled={viewMonthCount === 0}
              onClick={handleClearMonth}
              className="font-medium text-[#52525B] transition-colors hover:text-[#000000] disabled:cursor-not-allowed disabled:opacity-40"
            >
              {t("promoCalendar.clearMonth")}
            </button>
          </div>

          {/* Bulk Upload & Template Section */}
          <div className="space-y-2 border-t border-[#EAE9EC] pt-3">
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,.xlsx,.xlsm"
              onChange={(e) => {
                void handleFileChange(e);
              }}
              className="hidden"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                disabled={uploading}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F5F7] px-3 py-1.5 text-[11.5px] font-medium text-[#18181B] transition-colors hover:bg-[#EAE9EE] disabled:opacity-50"
              >
                <Upload className="h-3.5 w-3.5" />
                <span>{t("promoCalendar.bulkUpload")}</span>
              </button>

              <a
                href={templateHref}
                download="promo_calendar_template.csv"
                className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[#000000] underline decoration-[#C2FF47] decoration-2 underline-offset-4 hover:opacity-75"
              >
                <Download className="h-3.5 w-3.5" />
                <span>{t("promoCalendar.downloadTemplate")}</span>
              </a>
            </div>

            {connectionMode === "live" && promoPresets.length > 0 && (
              <select
                value={presetValue}
                disabled={uploading}
                onChange={(e) => {
                  void handlePresetChange(e);
                }}
                aria-label={t("promoCalendar.presetPlaceholder")}
                className="h-8 w-full rounded-xl bg-[#F5F5F7] px-2.5 text-[11.5px] font-medium text-[#18181B] focus:bg-white focus:outline-none focus:ring-1 focus:ring-black/25 disabled:opacity-50"
              >
                <option value="">{t("promoCalendar.presetPlaceholder")}</option>
                {promoPresets.map((p) => {
                  const key = `upload.presets.${p}`;
                  const label = t(key);
                  return (
                    <option key={p} value={p}>
                      {label !== key ? label : p}
                    </option>
                  );
                })}
              </select>
            )}

            {feedback && (
              <div
                role="status"
                className="rounded-xl px-2.5 py-1.5 text-[11.5px] leading-snug"
                style={
                  feedback.kind === "success"
                    ? { backgroundColor: CUSTOM.HERO_SOFT_BG, color: CUSTOM.OK_INK }
                    : { backgroundColor: CUSTOM.ALERT_BG, color: CUSTOM.ALERT_INK }
                }
              >
                {feedback.text}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
