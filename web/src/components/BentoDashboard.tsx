import { useEffect, useMemo, useRef, useState } from "react";
import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import type {
  ActionType,
  DecisionSnapshot,
  MonthEndSummary,
  RawCanonicalTable,
  ScenarioKey,
  ScenarioOverrides,
  StorePolicyConfig,
} from "../types/snapshot";
import {
  pickPreferredAction,
  resolveNextSelectedAction,
} from "../utils/insightCopy";
import { ActionTableCard } from "./ActionTableCard";
import {
  DualCaliberBridgeCard,
  type DualCaliberBridgeData,
} from "./DualCaliberBridgeCard";
import { HeroCard } from "./HeroCard";
import { InsightCard } from "./InsightCard";
import { Q4PivotCard } from "./Q4PivotCard";

interface Props {
  snapshot: DecisionSnapshot | null;
  monthEndSummary: MonthEndSummary | null;
  latestMidMonthDate: string | null;
  table: RawCanonicalTable | null;
  policy: StorePolicyConfig | null;
  promoDates?: string[];
  overrides: ScenarioOverrides;
  connectionMode: ConnectionMode;
  replayTick: number;
  onApplyOverrides: (next: ScenarioOverrides) => void;
  onSelectDecisionDate: (date: string) => void;
  onOpenBudgetPopover: () => void;
}

/**
 * Single-view 5-Card Bento Dashboard supporting both:
 * - Mid-month decision state (DecisionSnapshot)
 * - Month-end closed settlement state (MonthEndSummary)
 */
export function BentoDashboard({
  snapshot,
  monthEndSummary,
  latestMidMonthDate,
  table,
  policy,
  promoDates,
  overrides,
  connectionMode,
  replayTick,
  onApplyOverrides,
  onSelectDecisionDate,
  onOpenBudgetPopover,
}: Props) {
  const [selectedScenario, setSelectedScenario] = useState<ScenarioKey>(
    snapshot?.q2_feasibility.active_scenario ?? "mid",
  );
  const [userPinnedAction, setUserPinnedAction] = useState<ActionType | null>(null);
  const [selectedActionType, setSelectedActionType] = useState<ActionType>(() =>
    pickPreferredAction(snapshot),
  );
  const contextKey = [
    snapshot?.meta.store_alias ?? "",
    snapshot?.meta.decision_date ?? "",
    snapshot?.q1_status.target_fee_ratio ?? "",
    snapshot?.meta.budget_state.budget_confirmed ? "1" : "0",
    snapshot?.meta.budget_state.effective_search_cap ?? "",
  ].join("|");
  const lastContextKeyRef = useRef<string>(contextKey);
  const [localHeroReplay, setLocalHeroReplay] = useState(0);

  useEffect(() => {
    if (snapshot?.q2_feasibility.active_scenario) {
      setSelectedScenario(snapshot.q2_feasibility.active_scenario);
    }
  }, [
    snapshot?.meta.store_alias,
    snapshot?.meta.decision_date,
    snapshot?.q2_feasibility.active_scenario,
  ]);

  useEffect(() => {
    if (!snapshot) return;
    const contextChanged = lastContextKeyRef.current !== contextKey;
    lastContextKeyRef.current = contextKey;
    const effectivePin = contextChanged ? null : userPinnedAction;
    const { actionType, nextPin } = resolveNextSelectedAction(
      snapshot,
      effectivePin,
    );
    if (nextPin !== userPinnedAction) {
      setUserPinnedAction(nextPin);
    }
    setSelectedActionType((prev) => (prev === actionType ? prev : actionType));
  }, [snapshot, contextKey, userPinnedAction]);

  const handleSelectActionType = (type: ActionType) => {
    setUserPinnedAction(type);
    setSelectedActionType(type);
  };

  const selectedAction =
    monthEndSummary || !snapshot
      ? null
      : (snapshot.q3_actions.actions.find(
          (a) => a.action_type === selectedActionType,
        ) ?? null);

  const promoDateSet = useMemo(() => {
    if (promoDates !== undefined) {
      return new Set(promoDates);
    }
    const set = new Set<string>();
    for (const row of table?.rows ?? []) {
      if (row.is_promo === 1) {
        set.add(row.date);
      }
    }
    return set;
  }, [promoDates, table]);

  const bridgeData: DualCaliberBridgeData | null = monthEndSummary
    ? {
        obs_plat_roi: monthEndSummary.obs_plat_roi,
        obs_kappa: monthEndSummary.obs_kappa,
        obs_fee_ratio: monthEndSummary.obs_fee_ratio,
        recent_subsidy_factor_s: monthEndSummary.recent_subsidy_factor_s,
        recent_attr_share_a: monthEndSummary.recent_attr_share_a,
        paired_coverage_days: monthEndSummary.paired_coverage_days,
        obs_total_days: monthEndSummary.obs_total_days,
      }
    : snapshot
      ? {
          obs_plat_roi: snapshot.q1_status.obs_plat_roi,
          obs_kappa: snapshot.q1_status.obs_kappa,
          obs_fee_ratio: snapshot.q1_status.obs_fee_ratio,
          recent_subsidy_factor_s: snapshot.q1_status.recent_subsidy_factor_s,
          recent_attr_share_a: snapshot.q1_status.recent_attr_share_a,
          paired_coverage_days: snapshot.q1_status.paired_coverage_days,
          obs_total_days: snapshot.q1_status.obs_total_days,
        }
      : null;

  return (
    <div className="mx-auto max-w-[1360px] space-y-4 lx-slide-up">
      {/* Row 1: 8 : 4 */}
      <section className="grid grid-cols-1 items-stretch gap-4 lg:grid-cols-12">
        <div className="flex min-w-0 lg:col-span-8">
          <div className="w-full">
            <HeroCard
              snapshot={snapshot}
              monthEndSummary={monthEndSummary}
              table={table}
              promoDates={promoDateSet}
              deductRefundInGmv={Boolean(policy?.deduct_refund_in_gmv)}
              selectedScenario={selectedScenario}
              selectedAction={selectedAction}
              replayTick={replayTick + localHeroReplay}
              onSelectScenario={setSelectedScenario}
              onReplay={() => setLocalHeroReplay((n) => n + 1)}
            />
          </div>
        </div>

        <div className="flex min-w-0 lg:col-span-4">
          <div className="w-full [&>article]:h-full">
            <InsightCard
              snapshot={snapshot}
              monthEndSummary={monthEndSummary}
              table={table}
              promoDates={promoDateSet}
              selectedAction={selectedAction}
              selectedScenario={selectedScenario}
              replayTick={replayTick}
            />
          </div>
        </div>
      </section>

      {/* Row 2: 4 : 4 : 4 */}
      <section className="grid grid-cols-1 items-stretch gap-4 lg:grid-cols-12">
        <div className="flex min-w-0 lg:col-span-4">
          <div className="w-full [&>article]:h-full">
            <ActionTableCard
              snapshot={snapshot}
              monthEndSummary={monthEndSummary}
              latestMidMonthDate={latestMidMonthDate}
              overrides={overrides}
              connectionMode={connectionMode}
              selectedActionType={selectedActionType}
              selectedScenario={selectedScenario}
              platformRoiCap={policy?.platform_roi_cap ?? 20}
              replayTick={replayTick}
              onSelectActionType={handleSelectActionType}
              onApplyOverrides={onApplyOverrides}
              onReviewMidMonth={onSelectDecisionDate}
              onOpenBudgetPopover={onOpenBudgetPopover}
            />
          </div>
        </div>

        <div className="flex min-w-0 lg:col-span-4">
          <div className="w-full [&>article]:h-full">
            {bridgeData && (
              <DualCaliberBridgeCard
                bridge={bridgeData}
                replayTick={replayTick}
              />
            )}
          </div>
        </div>

        <div className="flex min-w-0 lg:col-span-4">
          <div className="w-full [&>article]:h-full">
            <Q4PivotCard
              snapshot={snapshot}
              monthEndSummary={monthEndSummary}
              promoDates={promoDateSet}
              hasApprovedCap={
                policy?.remaining_approved_cap !== null &&
                policy?.remaining_approved_cap !== undefined
              }
              targetGmvRef={
                policy?.target_gmv_ref != null &&
                (!policy.target_gmv_currency ||
                  !snapshot ||
                  policy.target_gmv_currency === snapshot.meta.display_currency)
                  ? policy.target_gmv_ref
                  : null
              }
              selectedScenario={selectedScenario}
              replayTick={replayTick}
              onOpenBudgetPopover={onOpenBudgetPopover}
            />
          </div>
        </div>
      </section>
    </div>
  );
}
