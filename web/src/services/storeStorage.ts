/**
 * Browser-local multi-store persistence (localStorage).
 *
 * Scope (FRONTEND_SPEC.md v1.0):
 * - No backend SQL in v1; uploaded stores persist across refreshes per browser.
 * - Stores ONLY raw canonical tables & store policy configs (never derived DecisionSnapshots).
 * - Future v2 swaps cleanly to GET /stores backed by PostgreSQL + TikTokApiAdapter.
 */

import type { RawCanonicalTable, StorePolicyConfig } from "../types/snapshot";

export const DEMO_STORE_ID = "__demo__";
const STORAGE_KEY = "fee_ratio_local_stores_v1";

function sanitizeLegacyPolicy(policy: StorePolicyConfig): StorePolicyConfig {
  // Clear legacy untouched 10% auto monthly soft-budget default so stores are not stuck on 0.1
  if (
    policy.monthly_budget_quota === null &&
    policy.monthly_budget_quota_ratio === 0.1
  ) {
    return {
      ...policy,
      monthly_budget_quota_ratio: null,
    };
  }
  return policy;
}

export interface LocalStoreRecord {
  id: string;
  store_id: string;
  table: RawCanonicalTable;
  policy: StorePolicyConfig;
  promoDates?: string[];
  available_decision_dates: string[];
  default_decision_date: string;
  updated_at: string;
}

export function loadLocalStores(): LocalStoreRecord[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (item): item is LocalStoreRecord =>
          Boolean(
            item &&
              typeof item === "object" &&
              typeof (item as LocalStoreRecord).id === "string" &&
              typeof (item as LocalStoreRecord).store_id === "string" &&
              (item as LocalStoreRecord).table &&
              (item as LocalStoreRecord).policy,
          ),
      )
      .map((item) => ({
        ...item,
        policy: sanitizeLegacyPolicy(item.policy),
      }));
  } catch {
    return [];
  }
}

function saveLocalStores(records: LocalStoreRecord[]): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
  } catch {
    // Ignore storage quota errors gracefully
  }
}

export function upsertLocalStore(record: LocalStoreRecord): LocalStoreRecord[] {
  const existing = loadLocalStores();
  const idx = existing.findIndex((r) => r.id === record.id);
  const next = [...existing];
  if (idx >= 0) {
    next[idx] = record;
  } else {
    next.unshift(record);
  }
  saveLocalStores(next);
  return next;
}

export function updateLocalStorePolicy(
  id: string,
  policy: StorePolicyConfig,
): LocalStoreRecord[] {
  const existing = loadLocalStores();
  const idx = existing.findIndex((r) => r.id === id);
  if (idx < 0) return existing;
  const next = [...existing];
  next[idx] = {
    ...next[idx],
    policy,
    updated_at: new Date().toISOString(),
  };
  saveLocalStores(next);
  return next;
}

export function updateLocalStorePromoDates(
  id: string,
  promoDates: string[],
): LocalStoreRecord[] {
  const existing = loadLocalStores();
  const idx = existing.findIndex((r) => r.id === id);
  if (idx < 0) return existing;
  const next = [...existing];
  next[idx] = {
    ...next[idx],
    promoDates,
    updated_at: new Date().toISOString(),
  };
  saveLocalStores(next);
  return next;
}

export function removeLocalStore(id: string): LocalStoreRecord[] {
  const next = loadLocalStores().filter((r) => r.id !== id);
  saveLocalStores(next);
  return next;
}

export function makeLocalStoreId(storeName: string): string {
  const slug = storeName
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fa5_-]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return `local_${slug || "store"}`;
}
