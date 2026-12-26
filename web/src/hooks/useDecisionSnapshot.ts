import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiRequestError,
  backtestLive,
  evaluateLive,
  fetchDemoLive,
  loadOfflineDemoBundle,
  resolveOfflineSnapshot,
} from "../services/api";
import type {
  BacktestReport,
  DecisionSnapshot,
  OfflineSnapshotMap,
  RawCanonicalTable,
  ScenarioOverrides,
  StorePolicyConfig,
  ValidateApiResponse,
} from "../types/snapshot";

export type ConnectionMode = "live" | "offline";
export type DataSourceMode = "demo" | "uploaded";

export interface DecisionError {
  code: string;
  message: string;
}

export interface DecisionSnapshotState {
  table: RawCanonicalTable | null;
  policy: StorePolicyConfig | null;
  decisionDate: string;
  availableDates: string[];
  overrides: ScenarioOverrides;
  snapshot: DecisionSnapshot | null;
  backtest: BacktestReport | null;
  promoPresets: string[];
  connectionMode: ConnectionMode;
  dataSource: DataSourceMode;
  loading: boolean;
  initializing: boolean;
  error: DecisionError | null;
  offlineSnappedKey: string | null;
  offlineOverrideWarning: boolean;
  setDecisionDate: (date: string) => void;
  updatePolicy: (patch: Partial<StorePolicyConfig>) => void;
  setOverrides: (next: ScenarioOverrides) => void;
  applyUploadedTable: (res: ValidateApiResponse) => void;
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
 * ZERO business metric recomputation — all metrics come verbatim from
 * DecisionSnapshot / BacktestReport returned by FastAPI or static demo JSON.
 */
export function useDecisionSnapshot(): DecisionSnapshotState {
  const [table, setTable] = useState<RawCanonicalTable | null>(null);
  const [policy, setPolicy] = useState<StorePolicyConfig | null>(null);
  const [decisionDate, setDecisionDateState] = useState<string>("");
  const [availableDates, setAvailableDates] = useState<string[]>([]);
  const [overrides, setOverridesState] = useState<ScenarioOverrides>({});
  const [snapshot, setSnapshot] = useState<DecisionSnapshot | null>(null);
  const [backtest, setBacktest] = useState<BacktestReport | null>(null);
  const [promoPresets, setPromoPresets] = useState<string[]>([]);
  const [connectionMode, setConnectionMode] = useState<ConnectionMode>("offline");
  const [dataSource, setDataSource] = useState<DataSourceMode>("demo");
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

    try {
      const bundle = await fetchDemoLive();
      skipNextEvalRef.current = true;
      setConnectionMode("live");
      setDataSource("demo");
      setTable(bundle.table);
      setPolicy(bundle.policy);
      setDecisionDateState(bundle.default_decision_date);
      setAvailableDates(bundle.available_decision_dates);
      setSnapshot(bundle.snapshot);
      setBacktest(bundle.backtest);
      setPromoPresets(bundle.promo_presets);
      setOverridesState({});

      // Preload offline map quietly in case API disconnects mid-session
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
        skipNextEvalRef.current = true;
        setConnectionMode("offline");
        setDataSource("demo");
        setTable(offline.table);
        setPolicy(offline.policy);
        setDecisionDateState(offline.default_decision_date);
        setAvailableDates(offline.available_decision_dates);
        setBacktest(offline.backtest);
        setPromoPresets(offline.promo_presets);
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

  // Debounced /evaluate effect (live API) or offline snapshot lookup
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
          setSnapshot(nextSnap);
          setConnectionMode("live");
        })
        .catch((err: unknown) => {
          if (seq !== evalSeqRef.current) return;
          if (err instanceof ApiRequestError) {
            setError({ code: err.code, message: err.message });
          } else {
            // Network drop during live session → fall back smoothly if demo data
            if (dataSource === "demo" && Object.keys(offlineMapRef.current).length > 0) {
              const resolved = resolveOfflineSnapshot(
                offlineMapRef.current,
                decisionDate,
                policy.target_fee_ratio,
              );
              if (resolved) {
                setConnectionMode("offline");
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

  const updatePolicy = useCallback((patch: Partial<StorePolicyConfig>) => {
    setPolicy((prev) => (prev ? { ...prev, ...patch } : prev));
  }, []);

  const setOverrides = useCallback((next: ScenarioOverrides) => {
    setOverridesState(next);
  }, []);

  const applyUploadedTable = useCallback(
    (res: ValidateApiResponse) => {
      const nextDates = res.available_decision_dates;
      const nextDate =
        nextDates[nextDates.length - 1] ?? res.date_max ?? "";
      const nextPolicy: StorePolicyConfig = {
        store_id: res.table.store_id,
        local_currency: res.table.local_currency,
        ad_currency: res.table.ad_currency,
        target_fee_ratio: policy?.target_fee_ratio ?? 0.1,
        target_gmv_ref: null,
        target_gmv_currency: null,
        monthly_budget_quota: null,
        monthly_budget_quota_ratio: 0.1,
        remaining_approved_cap: null,
        budget_currency: res.table.ad_currency,
        fallback_fx_rate: null,
        platform_roi_cap: policy?.platform_roi_cap ?? 20.0,
        deduct_refund_in_gmv: policy?.deduct_refund_in_gmv ?? false,
      };

      setConnectionMode("live");
      setDataSource("uploaded");
      setTable(res.table);
      setPolicy(nextPolicy);
      setAvailableDates(nextDates);
      setDecisionDateState(nextDate);
      setOverridesState({});
      setOfflineSnappedKey(null);
      setOfflineOverrideWarning(false);
      setError(null);

      // Refresh conditional backtest for the uploaded store's latest month
      if (nextDate.length >= 7) {
        const year = Number(nextDate.slice(0, 4));
        const month = Number(nextDate.slice(5, 7));
        if (Number.isFinite(year) && Number.isFinite(month)) {
          backtestLive({
            table: res.table,
            policy: nextPolicy,
            year,
            month,
          })
            .then((report) => setBacktest(report))
            .catch(() => setBacktest(null));
        }
      }
    },
    [policy],
  );

  const resetToDemo = useCallback(async () => {
    await loadDemo();
  }, [loadDemo]);

  const retryEvaluate = useCallback(() => {
    setRetryTick((n) => n + 1);
  }, []);

  const dismissError = useCallback(() => {
    setError(null);
  }, []);

  return {
    table,
    policy,
    decisionDate,
    availableDates,
    overrides,
    snapshot,
    backtest,
    promoPresets,
    connectionMode,
    dataSource,
    loading,
    initializing,
    error,
    offlineSnappedKey,
    offlineOverrideWarning,
    setDecisionDate,
    updatePolicy,
    setOverrides,
    applyUploadedTable,
    resetToDemo,
    retryEvaluate,
    dismissError,
  };
}
