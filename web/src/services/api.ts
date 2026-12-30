import type {
  ApiErrorPayload,
  BacktestApiRequest,
  BacktestReport,
  DecisionSnapshot,
  DemoBundleResponse,
  EvaluateApiRequest,
  MonthEndSummary,
  MonthEndSummaryApiRequest,
  OfflineSnapshotMap,
  PromoCalendarParseResponse,
  PromoPresetResponse,
  RawCanonicalTable,
  StorePolicyConfig,
  ValidateApiResponse,
} from "../types/snapshot";
import { normalizePromoDates } from "../utils/promoCalendar";

const DEFAULT_API_BASE = "http://127.0.0.1:8000";

export const API_BASE_URL: string = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? DEFAULT_API_BASE
).replace(/\/+$/, "");

export class ApiRequestError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly detail?: unknown;

  constructor(status: number, code: string, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

async function parseErrorResponse(res: Response): Promise<ApiRequestError> {
  try {
    const body = (await res.json()) as ApiErrorPayload;
    const code = String(body.error_code ?? body.code ?? `HTTP_${res.status}`);
    const msg =
      typeof body.detail === "string"
        ? body.detail
        : typeof body.message === "string"
          ? body.message
          : res.statusText || "Request failed";
    return new ApiRequestError(res.status, code, msg, body.detail);
  } catch {
    return new ApiRequestError(
      res.status,
      `HTTP_${res.status}`,
      res.statusText || "Request failed",
    );
  }
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit = {},
  timeoutMs = 8000,
): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    window.clearTimeout(timer);
  }
}

export interface OfflineDemoBundle {
  table: RawCanonicalTable;
  policy: StorePolicyConfig;
  backtest: BacktestReport;
  snapshots: OfflineSnapshotMap;
  available_decision_dates: string[];
  default_decision_date: string;
  promo_presets: string[];
  promo_dates: string[];
}

export interface OfflineSnapshotResolution {
  snapshot: DecisionSnapshot;
  resolvedKey: string;
  snapped: boolean;
}

const KNOWN_OFFLINE_PRESETS = [
  "vn_sea_promo_preset",
  "th_sea_promo_preset",
  "id_sea_promo_preset",
  "us_promo_preset",
];

/**
 * Parse a snapshot key of the form "YYYY-MM-DD|rho=0.10" into components.
 */
function parseSnapshotKey(key: string): { date: string; rho: number } | null {
  const m = /^(\d{4}-\d{2}-\d{2})\|rho=([0-9.]+)$/.exec(key);
  if (!m) return null;
  const rho = Number(m[2]);
  if (!Number.isFinite(rho)) return null;
  return { date: m[1], rho };
}

/**
 * Resolve the exact or nearest precomputed offline snapshot key.
 * Pure lookup — ZERO metric recomputation.
 */
export function resolveOfflineSnapshot(
  snapshots: OfflineSnapshotMap,
  decisionDate: string,
  targetFeeRatio: number,
): OfflineSnapshotResolution | null {
  const exactKey = `${decisionDate}|rho=${targetFeeRatio.toFixed(2)}`;
  if (snapshots[exactKey]) {
    return { snapshot: snapshots[exactKey], resolvedKey: exactKey, snapped: false };
  }

  const keys = Object.keys(snapshots);
  if (keys.length === 0) return null;

  const targetMs = Date.parse(decisionDate);
  let bestKey = keys[0];
  let bestScore = Number.POSITIVE_INFINITY;

  for (const key of keys) {
    const parsed = parseSnapshotKey(key);
    if (!parsed) continue;
    const dMs = Date.parse(parsed.date);
    const dayDiff = Number.isFinite(targetMs) && Number.isFinite(dMs)
      ? Math.abs(dMs - targetMs) / 86_400_000
      : 9999;
    const rhoDiff = Math.abs(parsed.rho - targetFeeRatio);
    // Prioritize exact/nearest date, then nearest rho
    const score = dayDiff * 100 + rhoDiff * 100;
    if (score < bestScore) {
      bestScore = score;
      bestKey = key;
    }
  }

  return {
    snapshot: snapshots[bestKey],
    resolvedKey: bestKey,
    snapped: bestKey !== exactKey,
  };
}

export async function loadOfflineDemoBundle(): Promise<OfflineDemoBundle> {
  const base = import.meta.env.BASE_URL;
  const [tableRes, policyRes, backtestRes, snapsRes, promoDatesRes] =
    await Promise.all([
      fetch(`${base}demo/store_alpha_sea_table.json`),
      fetch(`${base}demo/store_alpha_sea_policy.json`),
      fetch(`${base}demo/backtest_report_2025_12.json`),
      fetch(`${base}demo/offline_snapshots.json`),
      fetch(`${base}demo/store_alpha_sea_promo_dates.json`).catch(() => null),
    ]);

  if (!tableRes.ok || !policyRes.ok || !backtestRes.ok || !snapsRes.ok) {
    throw new Error("Failed to load static offline demo bundle from /demo/.");
  }

  const table = (await tableRes.json()) as RawCanonicalTable;
  const policy = (await policyRes.json()) as StorePolicyConfig;
  const backtest = (await backtestRes.json()) as BacktestReport;
  const snapshots = (await snapsRes.json()) as OfflineSnapshotMap;

  let promo_dates: string[];
  if (promoDatesRes && promoDatesRes.ok) {
    const rawPromo = (await promoDatesRes.json()) as unknown;
    promo_dates = Array.isArray(rawPromo)
      ? normalizePromoDates(rawPromo.filter((x): x is string => typeof x === "string"))
      : normalizePromoDates(table.rows.filter((r) => r.is_promo === 1).map((r) => r.date));
  } else {
    promo_dates = normalizePromoDates(
      table.rows.filter((r) => r.is_promo === 1).map((r) => r.date),
    );
  }

  const dateSet = new Set<string>();
  for (const key of Object.keys(snapshots)) {
    const parsed = parseSnapshotKey(key);
    if (parsed) dateSet.add(parsed.date);
  }
  const available_decision_dates = Array.from(dateSet).sort();
  const default_decision_date = available_decision_dates.includes("2025-12-20")
    ? "2025-12-20"
    : available_decision_dates[available_decision_dates.length - 1] ?? "2025-12-20";

  return {
    table,
    policy,
    backtest,
    snapshots,
    available_decision_dates,
    default_decision_date,
    promo_presets: KNOWN_OFFLINE_PRESETS,
    promo_dates,
  };
}

export async function fetchDemoLive(): Promise<DemoBundleResponse> {
  const res = await fetchWithTimeout(`${API_BASE_URL}/demo`, { method: "GET" }, 5000);
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as DemoBundleResponse;
}

export async function evaluateLive(
  payload: EvaluateApiRequest,
): Promise<DecisionSnapshot> {
  const res = await fetchWithTimeout(
    `${API_BASE_URL}/evaluate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    10000,
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as DecisionSnapshot;
}

export async function validateUploadLive(formData: FormData): Promise<ValidateApiResponse> {
  const res = await fetchWithTimeout(
    `${API_BASE_URL}/validate`,
    {
      method: "POST",
      body: formData,
    },
    20000,
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as ValidateApiResponse;
}

export async function backtestLive(
  payload: BacktestApiRequest,
): Promise<BacktestReport> {
  const res = await fetchWithTimeout(
    `${API_BASE_URL}/backtest`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    20000,
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as BacktestReport;
}

export async function parsePromoCalendar(
  file: File,
): Promise<PromoCalendarParseResponse> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await fetchWithTimeout(
    `${API_BASE_URL}/parse-promo-calendar`,
    {
      method: "POST",
      body: formData,
    },
    15000,
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as PromoCalendarParseResponse;
}

export async function fetchPromoPresetLive(
  presetName: string,
): Promise<PromoPresetResponse> {
  const res = await fetchWithTimeout(
    `${API_BASE_URL}/promo-presets/${encodeURIComponent(presetName)}`,
    { method: "GET" },
    5000,
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as PromoPresetResponse;
}

export async function fetchMonthEndSummaryLive(
  payload: MonthEndSummaryApiRequest,
): Promise<MonthEndSummary> {
  const res = await fetchWithTimeout(
    `${API_BASE_URL}/month-end-summary`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    10000,
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as MonthEndSummary;
}
