/**
 * Pure TypeScript exogenous promo calendar utilities & offline CSV parser.
 *
 * ZERO React/DOM imports so Node can unit-test every path deterministically.
 */

const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const YMD_FLEX_RE = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/;
const MDY_SLASH_RE = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/;

const ACTIVE_TOKENS = new Set([
  "1",
  "1.0",
  "true",
  "yes",
  "y",
  "是",
  "大促",
  "promo",
]);

const INACTIVE_TOKENS = new Set([
  "0",
  "0.0",
  "false",
  "no",
  "n",
  "否",
  "平销",
  "regular",
  "normal",
]);

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

function isValidYmd(year: number, month: number, day: number): boolean {
  if (!Number.isInteger(year) || !Number.isInteger(month) || !Number.isInteger(day)) {
    return false;
  }
  if (year < 1900 || year > 2100 || month < 1 || month > 12 || day < 1) {
    return false;
  }
  const maxDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return day <= maxDay;
}

function formatValidIso(year: number, month: number, day: number): string | null {
  if (!isValidYmd(year, month, day)) return null;
  return `${year}-${pad2(month)}-${pad2(day)}`;
}

/**
 * Filter valid calendar YYYY-MM-DD strings, deduplicate, and sort ascending.
 */
export function normalizePromoDates(dates: Iterable<string>): string[] {
  const out = new Set<string>();
  for (const raw of dates) {
    if (typeof raw !== "string") continue;
    const trimmed = raw.trim();
    const m = ISO_DATE_RE.exec(trimmed);
    if (!m) continue;
    const y = Number(m[1]);
    const mo = Number(m[2]);
    const d = Number(m[3]);
    if (isValidYmd(y, mo, d)) {
      out.add(trimmed);
    }
  }
  return Array.from(out).sort();
}

export interface MergePromoDatesOptions {
  /**
   * Optional list of YYYY-MM strings whose existing dates should be replaced
   * by importedActive rather than merged via union.
   */
  replaceMonths?: string[];
}

/**
 * Merge imported active promo dates into existing promo dates.
 * Defaults to union so uploading a partial 1-day file never clears unrelated days.
 */
export function mergeImportedPromoDates(
  existing: string[],
  importedActive: string[],
  opts?: MergePromoDatesOptions,
): string[] {
  const normExisting = normalizePromoDates(existing);
  const normImported = normalizePromoDates(importedActive);
  const replaceSet =
    opts?.replaceMonths && opts.replaceMonths.length > 0
      ? new Set(opts.replaceMonths.map((m) => m.trim()))
      : null;

  const merged = new Set<string>();
  for (const d of normExisting) {
    if (replaceSet && replaceSet.has(d.slice(0, 7))) {
      continue;
    }
    merged.add(d);
  }
  for (const d of normImported) {
    merged.add(d);
  }
  return Array.from(merged).sort();
}

export interface ClientPromoCsvResult {
  dates: string[];
  monthsCovered: string[];
  totalRowsRead: number;
}

function parseCsvRows(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
      continue;
    }

    if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(field);
      field = "";
    } else if (ch === "\r" || ch === "\n") {
      if (ch === "\r" && text[i + 1] === "\n") {
        i += 1;
      }
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else {
      field += ch;
    }
  }

  if (field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }

  return rows;
}

function normalizeHeader(raw: string): string {
  return raw.replace(/^\uFEFF/, "").trim().replace(/\s+/g, "_").toLowerCase();
}

function parseClientDate(raw: string): string | null {
  const cleaned = raw.trim().replace(/\s+/g, " ");
  if (!cleaned) return null;
  const datePart = cleaned.split(/[T ]/)[0];

  const ymd = YMD_FLEX_RE.exec(datePart);
  if (ymd) {
    return formatValidIso(Number(ymd[1]), Number(ymd[2]), Number(ymd[3]));
  }

  const mdy = MDY_SLASH_RE.exec(datePart);
  if (mdy) {
    return formatValidIso(Number(mdy[3]), Number(mdy[1]), Number(mdy[2]));
  }

  return null;
}

function parseIsPromoToken(raw: string): 0 | 1 {
  const norm = raw.trim().toLowerCase();
  if (ACTIVE_TOKENS.has(norm)) return 1;
  if (INACTIVE_TOKENS.has(norm)) return 0;
  throw new Error(`Invalid is_promo value: "${raw.trim()}"`);
}

/**
 * Parse an exogenous promo calendar CSV offline (mirrors backend load_promo_calendar rules).
 * Handles UTF-8 BOM, date/日期 (required), optional is_promo/是否大促 and day_type/类型,
 * and ignores descriptive columns like event_name/活动名称.
 */
export function parsePromoCsvClient(text: string): ClientPromoCsvResult {
  const cleanText = text.replace(/^\uFEFF/, "");
  const rows = parseCsvRows(cleanText);
  if (rows.length === 0) {
    throw new Error("CSV file is empty.");
  }

  const headerRowIdx = rows.findIndex((r) => r.some((cell) => cell.trim() !== ""));
  if (headerRowIdx < 0) {
    throw new Error("CSV file is empty.");
  }

  const headers = rows[headerRowIdx];
  const headerMap = new Map<string, number>();
  headers.forEach((h, idx) => {
    const key = normalizeHeader(h);
    if (key && !headerMap.has(key)) {
      headerMap.set(key, idx);
    }
  });

  const dateIdx = headerMap.get("date") ?? headerMap.get("日期");
  if (dateIdx === undefined) {
    throw new Error("Missing required date column (date / 日期).");
  }

  const isPromoIdx = headerMap.get("is_promo") ?? headerMap.get("是否大促");
  const dayTypeIdx = headerMap.get("day_type") ?? headerMap.get("类型");

  const promoMap = new Map<string, 0 | 1>();

  for (let i = headerRowIdx + 1; i < rows.length; i++) {
    const row = rows[i];
    if (row.every((cell) => cell.trim() === "")) {
      continue;
    }

    const rawDate = (row[dateIdx] ?? "").trim();
    if (!rawDate) {
      continue;
    }

    const iso = parseClientDate(rawDate);
    if (!iso) {
      throw new Error(`Invalid date on row ${i + 1}: "${rawDate}"`);
    }

    let flag: 0 | 1 = 1;
    const rawIsPromo = isPromoIdx !== undefined ? (row[isPromoIdx] ?? "").trim() : "";
    if (isPromoIdx !== undefined && rawIsPromo !== "") {
      flag = parseIsPromoToken(rawIsPromo);
    } else if (dayTypeIdx !== undefined) {
      const rawType = (row[dayTypeIdx] ?? "").trim().toLowerCase();
      flag =
        rawType === "" ||
        rawType === "promo" ||
        rawType === "大促" ||
        rawType === "1" ||
        rawType === "true" ||
        rawType === "yes"
          ? 1
          : 0;
    }

    const existing = promoMap.get(iso);
    promoMap.set(iso, existing === undefined ? flag : (Math.max(existing, flag) as 0 | 1));
  }

  const activeDates: string[] = [];
  const months = new Set<string>();
  for (const [d, flag] of promoMap.entries()) {
    months.add(d.slice(0, 7));
    if (flag === 1) {
      activeDates.push(d);
    }
  }

  return {
    dates: activeDates.sort(),
    monthsCovered: Array.from(months).sort(),
    totalRowsRead: promoMap.size,
  };
}
