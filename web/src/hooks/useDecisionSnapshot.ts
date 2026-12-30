import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiRequestError,
  backtestLive,
  evaluateLive,
  fetchDemoLive,
  fetchMonthEndSummaryLive,
  loadOfflineDemoBundle,
  resolveOfflineSnapshot,
} from "../services/api";
import {
  DEMO_STORE_ID,
  loadLocalStores,
  makeLocalStoreId,
  removeLocalStore,
  updateLocalStorePolicy,
  updateLocalStorePromoDates,
  upsertLocalStore,
  type LocalStoreRecord,
} from "../services/storeStorage";
import type {
  BacktestReport,
  DecisionSnapshot,
  MonthEndSummary,
  OfflineSnapshotMap,
  RawCanonicalTable,
  ScenarioOverrides,
  StorePolicyConfig,
  ValidateApiResponse,
} from "../types/snapshot";
import { normalizePromoDates } from "../utils/promoCalendar";

export type ConnectionMode = "live" | "offline";
export type DataSourceMode = "demo" | "uploaded";

export interface DecisionError {
  code: string;
  message: string;
}

export interface StoreOption {
  id: string;
  name: string;
  isDemo: boolean;
}

export function isLastDayOfMonth(isoDate: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(isoDate)) return false;
  const year = Number(isoDate.slice(0, 4));
  const month = Number(isoDate.slice(5, 7));
  const day = Number(isoDate.slice(8, 10));
  if (!Number.isFinite(year) || !Number.isFinite(month) || !Number.isFinite(day)) {
    return false;
  }
  const daysInMonth = new Date(year, month, 0).getDate();
  return day === daysInMonth;
}

function extractMonthEndDates(table: RawCanonicalTable): string[] {
  const pairedMonths = new Set<string>();
  for (const row of table.rows) {
    if (row.spend_ad !== null) {
      pairedMonths.add(row.date.slice(0, 7));
    }
  }
  const out = new Set<string>();
  for (const row of table.rows) {
    if (isLastDayOfMonth(row.date) && pairedMonths.has(row.date.slice(0, 7))) {
      out.add(row.date);
    }
  }
  return Array.from(out).sort();
}

function fallbackPromoDatesFromTable(table: RawCanonicalTable): string[] {
  return normalizePromoDates(
    table.rows.filter((r) => r.is_promo === 1).map((r) => r.date),
  );
}

export interface DecisionSnapshotState {
  table: RawCanonicalTable | null;
  policy: StorePolicyConfig | null;
  decisionDate: string;
  availableDates: string[];
  midMonthDates: string[];
  overrides: ScenarioOverrides;
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  isMonthEndClosed: boolean;
  backtest: BacktestReport | null;
  promoPresets: string[];
  promoDates: string[];
  connectionMode: ConnectionMode;
  dataSource: DataSourceMode;
  activeStoreId: string;
  storeOptions: StoreOption[];
  loading: boolean;
  initializing: boolean;
  error: DecisionError | null;
  offlineSnappedKey: string | null;
  offlineOverrideWarning: boolean;
  setDecisionDate: (date: string) => void;
  updatePolicy: (patch: Partial<StorePolicyConfig>) => void;
  setOverrides: (next: ScenarioOverrides) => void;
  setPromoDates: (nextDates: string[]) => void;
  applyUploadedTable: (res: ValidateApiResponse) => string;
  selectStore: (storeId: string) => Promise<void>;
  deleteLocalStore: (storeId: string) => Promise<void>;
  exportSnapshotJson: () => string | null;
  resetToDemo: () => Promise<void>;
  retryEvaluate: () => void;
  dismissError: () => void;
}

const DEBOUNCE_MS = 180;

function hasActiveOverrides(overrides: ScenarioOverrides): boolean {
  return Boolean(
    overrides.promo_multiplier != null ||
      overrides.slope_multipliers != null ||
      (overrides.l0_manual_scenarios && overrides.l0_manual_scenarios.length > 0) ||
      overrides.l0_reference_daily_spend != null,
  );
}

/**
 * Single SSOT state hook for the entire decision workspace.
 * - Mid-month dates (H >= 1) call POST /evaluate -> DecisionSnapshot.
 * - Month-end closed dates (H = 0) call read-only POST /month-end-summary -> MonthEndSummary.
 * ZERO business metric recomputation in frontend code.
 */
export function useDecisionSnapshot(): DecisionSnapshotState {
  const [table, setTable] = useState<RawCanonicalTable | null>(null);
  const [policy, setPolicy] = useState<StorePolicyConfig | null>(null);
  const [decisionDate, setDecisionDateState] = useState<string>("");
  const [midMonthDates, setMidMonthDates] = useState<string[]>([]);
  const [overrides, setOverridesState] = useState<ScenarioOverrides>({});
  const [snapshot, setSnapshot] = useState<DecisionSnapshot | null>(null);
  const [monthEndSummary, setMonthEndSummary] = useState<MonthEndSummary | null>(null);
  const [backtest, setBacktest] = useState<BacktestReport | null>(null);
  const [promoPresets, setPromoPresets] = useState<string[]>([]);
  const [promoDates, setPromoDatesState] = useState<string[]>([]);
  const [connectionMode, setConnectionMode] = useState<ConnectionMode>("offline");
  const [dataSource, setDataSource] = useState<DataSourceMode>("demo");
  const [localStores, setLocalStores] = useState<LocalStoreRecord[]>(() =>
    typeof window !== "undefined" ? loadLocalStores() : [],
  );
  const [activeStoreId, setActiveStoreId] = useState<string>(DEMO_STORE_ID);
  const [demoStoreName, setDemoStoreName] = useState<string>("Store_Alpha_SEA");
  const [loading, setLoading] = useState<boolean>(false);
  const [initializing, setInitializing] = useState<boolean>(true);
  const [error, setError] = useState<DecisionError | null>(null);
  const [offlineSnappedKey, setOfflineSnappedKey] = useState<string | null>(null);
  const [offlineOverrideWarning, setOfflineOverrideWarning] = useState<boolean>(false);

  const offlineMapRef = useRef<OfflineSnapshotMap>({});
  const skipNextEvalRef = useRef<boolean>(false);
  const evalSeqRef = useRef<number>(0);
  const debounceTimerRef = useRef<number | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  const loadDemo = useCallback(async () => {
    setInitializing(true);
    setError(null);
    setOfflineSnappedKey(null);
    setOfflineOverrideWarning(false);
    setMonthEndSummary(null);

    try {
      const bundle = await fetchDemoLive();
      const nextPromoDates = Array.isArray(bundle.promo_dates)
        ? normalizePromoDates(bundle.promo_dates)
        : fallbackPromoDatesFromTable(bundle.table);
      skipNextEvalRef.current = true;
      setConnectionMode("live");
      setDataSource("demo");
      setActiveStoreId(DEMO_STORE_ID);
      setDemoStoreName(bundle.snapshot.meta.store_alias || bundle.table.store_id);
      setTable(bundle.table);
      setPolicy(bundle.policy);
      setDecisionDateState(bundle.default_decision_date);
      setMidMonthDates(bundle.available_decision_dates);
      setSnapshot(bundle.snapshot);
      setBacktest(bundle.backtest);
      setPromoPresets(bundle.promo_presets);
      setPromoDatesState(nextPromoDates);
      setOverridesState({ promo_dates_override: nextPromoDates });

      loadOfflineDemoBundle()
        .then((off) => {
          offlineMapRef.current = off.snapshots;
        })
        .catch(() => {
          // Ignore background preload error
        });
    } catch {
      try {
        const offline = await loadOfflineDemoBundle();
        offlineMapRef.current = offline.snapshots;
        const resolved = resolveOfflineSnapshot(
          offline.snapshots,
          offline.default_decision_date,
          offline.policy.target_fee_ratio,
        );
        const nextPromoDates = Array.isArray(offline.promo_dates)
          ? normalizePromoDates(offline.promo_dates)
          : fallbackPromoDatesFromTable(offline.table);
        skipNextEvalRef.current = true;
        setConnectionMode("offline");
        setDataSource("demo");
        setActiveStoreId(DEMO_STORE_ID);
        setDemoStoreName(
          resolved?.snapshot.meta.store_alias || offline.table.store_id,
        );
        setTable(offline.table);
        setPolicy(offline.policy);
        setDecisionDateState(offline.default_decision_date);
        setMidMonthDates(offline.available_decision_dates);
        setBacktest(offline.backtest);
        setPromoPresets(offline.promo_presets);
        setPromoDatesState(nextPromoDates);
        setOverridesState({});
        if (resolved) {
          setSnapshot(resolved.snapshot);
          setOfflineSnappedKey(resolved.snapped ? resolved.resolvedKey : null);
        }
      } catch {
        setError({
          code: "NETWORK_OFFLINE",
          message: "Unable to connect to Live API or load offline demo bundle.",
        });
      }
    } finally {
      setInitializing(false);
    }
  }, []);

  useEffect(() => {
    void loadDemo();
  }, [loadDemo]);

  // Merge month-end dates into selectable dropdown ONLY in live mode
  const availableDates = useMemo(() => {
    if (!table || connectionMode !== "live") return midMonthDates;
    const set = new Set<string>(midMonthDates);
    for (const d of extractMonthEndDates(table)) {
      set.add(d);
    }
    return Array.from(set).sort();
  }, [table, midMonthDates, connectionMode]);

  const isMonthEndClosed = Boolean(
    connectionMode === "live" && decisionDate && isLastDayOfMonth(decisionDate),
  );

  // Debounced /evaluate (H >= 1) OR /month-end-summary (H = 0)
  useEffect(() => {
    if (initializing || !table || !policy || !decisionDate) return;
    if (skipNextEvalRef.current) {
      skipNextEvalRef.current = false;
      return;
    }

    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current);
    }

    debounceTimerRef.current = window.setTimeout(() => {
      const seq = ++evalSeqRef.current;

      if (connectionMode === "offline" && dataSource === "demo") {
        setMonthEndSummary(null);
        setOfflineOverrideWarning(hasActiveOverrides(overrides));
        const resolved = resolveOfflineSnapshot(
          offlineMapRef.current,
          decisionDate,
          policy.target_fee_ratio,
        );
        if (resolved) {
          setSnapshot(resolved.snapshot);
          setOfflineSnappedKey(resolved.snapped ? resolved.resolvedKey : null);
          setError(null);
        }
        return;
      }

      setLoading(true);
      setError(null);
      setOfflineOverrideWarning(false);
      setOfflineSnappedKey(null);

      if (isLastDayOfMonth(decisionDate)) {
        fetchMonthEndSummaryLive({
          table,
          decision_date: decisionDate,
          policy,
        })
          .then((summary) => {
            if (seq !== evalSeqRef.current) return;
            setMonthEndSummary(summary);
            setConnectionMode("live");
          })
          .catch((err: unknown) => {
            if (seq !== evalSeqRef.current) return;
            if (err instanceof ApiRequestError) {
              setError({ code: err.code, message: err.message });
            } else {
              setError({
                code: "NETWORK_OFFLINE",
                message: err instanceof Error ? err.message : "Network error",
              });
            }
          })
          .finally(() => {
            if (seq === evalSeqRef.current) {
              setLoading(false);
            }
          });
        return;
      }

      evaluateLive({
        table,
        request: {
          decision_date: decisionDate,
          policy,
          overrides,
        },
      })
        .then((nextSnap) => {
          if (seq !== evalSeqRef.current) return;
          setMonthEndSummary(null);
          setSnapshot(nextSnap);
          setConnectionMode("live");
        })
        .catch((err: unknown) => {
          if (seq !== evalSeqRef.current) return;
          if (err instanceof ApiRequestError) {
            setError({ code: err.code, message: err.message });
          } else {
            if (dataSource === "demo" && Object.keys(offlineMapRef.current).length > 0) {
              const resolved = resolveOfflineSnapshot(
                offlineMapRef.current,
                decisionDate,
                policy.target_fee_ratio,
              );
              if (resolved) {
                setConnectionMode("offline");
                setMonthEndSummary(null);
                setSnapshot(resolved.snapshot);
                setOfflineSnappedKey(resolved.snapped ? resolved.resolvedKey : null);
                setError({
                  code: "NETWORK_OFFLINE",
                  message: "Live API unreachable — showing offline demo snapshot.",
                });
                return;
              }
            }
            setError({
              code: "NETWORK_OFFLINE",
              message: err instanceof Error ? err.message : "Network error",
            });
          }
        })
        .finally(() => {
          if (seq === evalSeqRef.current) {
            setLoading(false);
          }
        });
    }, DEBOUNCE_MS);

    return () => {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
      }
    };
  }, [initializing, table, policy, decisionDate, overrides, connectionMode, dataSource, retryTick]);

  const setDecisionDate = useCallback((nextDate: string) => {
    setDecisionDateState(nextDate);
  }, []);

  const updatePolicy = useCallback(
    (patch: Partial<StorePolicyConfig>) => {
      setPolicy((prev) => {
        if (!prev) return prev;
        const next = { ...prev, ...patch };
        if (activeStoreId !== DEMO_STORE_ID) {
          setLocalStores(updateLocalStorePolicy(activeStoreId, next));
        }
        return next;
      });
    },
    [activeStoreId],
  );

  const setOverrides = useCallback((next: ScenarioOverrides) => {
    setOverridesState(next);
  }, []);

  const setPromoDates = useCallback(
    (nextDates: string[]) => {
      const normalized = normalizePromoDates(nextDates);
      setPromoDatesState(normalized);
      if (activeStoreId !== DEMO_STORE_ID) {
        setLocalStores(updateLocalStorePromoDates(activeStoreId, normalized));
      }
      if (connectionMode === "live") {
        setOverridesState((prev) => ({
          ...prev,
          promo_dates_override: normalized,
        }));
      }
    },
    [activeStoreId, connectionMode],
  );

  const runBacktestForStore = useCallback(
    (nextTable: RawCanonicalTable, nextPolicy: StorePolicyConfig, targetDate: string) => {
      if (targetDate.length >= 7) {
        const year = Number(targetDate.slice(0, 4));
        const month = Number(targetDate.slice(5, 7));
        if (Number.isFinite(year) && Number.isFinite(month)) {
          backtestLive({
            table: nextTable,
            policy: nextPolicy,
            year,
            month,
          })
            .then((report) => setBacktest(report))
            .catch(() => setBacktest(null));
        }
      }
    },
    [],
  );

  const applyUploadedTable = useCallback(
    (res: ValidateApiResponse): string => {
      const nextMidDates = res.available_decision_dates;
      const monthEnds = extractMonthEndDates(res.table);
      const latestMonthEnd = monthEnds.length > 0 ? monthEnds[monthEnds.length - 1] : null;
      const nextDefaultDate =
        res.date_max && isLastDayOfMonth(res.date_max) && monthEnds.includes(res.date_max)
          ? res.date_max
          : nextMidDates[nextMidDates.length - 1] ?? latestMonthEnd ?? res.date_max ?? "";

      const nextPolicy: StorePolicyConfig = {
        store_id: res.table.store_id,
        local_currency: res.table.local_currency,
        ad_currency: res.table.ad_currency,
        target_fee_ratio: policy?.target_fee_ratio ?? 0.1,
        target_gmv_ref: null,
        target_gmv_currency: null,
        monthly_budget_quota: null,
        monthly_budget_quota_ratio: null,
        remaining_approved_cap: null,
        budget_currency: res.table.ad_currency,
        fallback_fx_rate: null,
        platform_roi_cap: policy?.platform_roi_cap ?? 20.0,
        deduct_refund_in_gmv: policy?.deduct_refund_in_gmv ?? false,
      };

      const nextPromoDates = Array.isArray(res.promo_dates)
        ? normalizePromoDates(res.promo_dates)
        : fallbackPromoDatesFromTable(res.table);

      const recordId = makeLocalStoreId(res.table.store_id);
      const record: LocalStoreRecord = {
        id: recordId,
        store_id: res.table.store_id,
        table: res.table,
        policy: nextPolicy,
        promoDates: nextPromoDates,
        available_decision_dates: nextMidDates,
        default_decision_date: nextDefaultDate,
        updated_at: new Date().toISOString(),
      };
      setLocalStores(upsertLocalStore(record));

      setConnectionMode("live");
      setDataSource("uploaded");
      setActiveStoreId(recordId);
      setTable(res.table);
      setPolicy(nextPolicy);
      setMidMonthDates(nextMidDates);
      setDecisionDateState(nextDefaultDate);
      setMonthEndSummary(null);
      setPromoDatesState(nextPromoDates);
      setOverridesState({ promo_dates_override: nextPromoDates });
      setOfflineSnappedKey(null);
      setOfflineOverrideWarning(false);
      setError(null);

      runBacktestForStore(res.table, nextPolicy, nextDefaultDate);
      return res.table.store_id;
    },
    [policy, runBacktestForStore],
  );

  const selectStore = useCallback(
    async (storeId: string) => {
      if (storeId === DEMO_STORE_ID) {
        await loadDemo();
        return;
      }
      const found = localStores.find((s) => s.id === storeId);
      if (!found) return;

      const nextPromoDates = Array.isArray(found.promoDates)
        ? normalizePromoDates(found.promoDates)
        : fallbackPromoDatesFromTable(found.table);

      setDataSource("uploaded");
      setActiveStoreId(found.id);
      setTable(found.table);
      setPolicy(found.policy);
      setMidMonthDates(found.available_decision_dates);
      setDecisionDateState(found.default_decision_date);
      setMonthEndSummary(null);
      setPromoDatesState(nextPromoDates);
      setOverridesState(
        connectionMode === "live" ? { promo_dates_override: nextPromoDates } : {},
      );
      setOfflineSnappedKey(null);
      setOfflineOverrideWarning(false);
      setError(null);
      setRetryTick((n) => n + 1);

      runBacktestForStore(found.table, found.policy, found.default_decision_date);
    },
    [connectionMode, loadDemo, localStores, runBacktestForStore],
  );

  const deleteLocalStore = useCallback(
    async (storeId: string) => {
      if (storeId === DEMO_STORE_ID) return;
      const updated = removeLocalStore(storeId);
      setLocalStores(updated);
      if (activeStoreId === storeId) {
        await loadDemo();
      }
    },
    [activeStoreId, loadDemo],
  );

  const exportSnapshotJson = useCallback((): string | null => {
    const payload = isMonthEndClosed && monthEndSummary ? monthEndSummary : snapshot;
    if (!payload) return null;
    const alias =
      isMonthEndClosed && monthEndSummary
        ? monthEndSummary.store_alias
        : snapshot!.meta.store_alias;
    const dStr =
      isMonthEndClosed && monthEndSummary
        ? monthEndSummary.decision_date
        : snapshot!.meta.decision_date;
    const safeAlias = alias.replace(/[^a-zA-Z0-9\u4e00-\u9fa5_-]+/g, "_");
    const suffix = isMonthEndClosed && monthEndSummary ? "_settled" : "";
    const filename = `${safeAlias}_${dStr}${suffix}.json`;
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: "application/json;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    return filename;
  }, [isMonthEndClosed, monthEndSummary, snapshot]);

  const resetToDemo = useCallback(async () => {
    await loadDemo();
  }, [loadDemo]);

  const retryEvaluate = useCallback(() => {
    setRetryTick((n) => n + 1);
  }, []);

  const dismissError = useCallback(() => {
    setError(null);
  }, []);

  const storeOptions = useMemo<StoreOption[]>(() => {
    return [
      { id: DEMO_STORE_ID, name: demoStoreName, isDemo: true },
      ...localStores.map((s) => ({
        id: s.id,
        name: s.store_id,
        isDemo: false,
      })),
    ];
  }, [demoStoreName, localStores]);

  return {
    table,
    policy,
    decisionDate,
    availableDates,
    midMonthDates,
    overrides,
    snapshot,
    monthEndSummary,
    isMonthEndClosed,
    backtest,
    promoPresets,
    promoDates,
    connectionMode,
    dataSource,
    activeStoreId,
    storeOptions,
    loading,
    initializing,
    error,
    offlineSnappedKey,
    offlineOverrideWarning,
    setDecisionDate,
    updatePolicy,
    setOverrides,
    setPromoDates,
    applyUploadedTable,
    selectStore,
    deleteLocalStore,
    exportSnapshotJson,
    resetToDemo,
    retryEvaluate,
    dismissError,
  };
}
