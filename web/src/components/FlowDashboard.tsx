import type { ConnectionMode } from "../hooks/useDecisionSnapshot";
import type { DecisionSnapshot, RawCanonicalTable, ScenarioOverrides } from "../types/snapshot";
import { Q1Status } from "./Q1Status";
import { Q2Verdict } from "./Q2Verdict";
import { Q3ActionCards } from "./Q3ActionCards";
import { Q4Pivot } from "./Q4Pivot";

interface Props {
  snapshot: DecisionSnapshot;
  table: RawCanonicalTable | null;
  overrides: ScenarioOverrides;
  connectionMode: ConnectionMode;
  onApplyOverrides: (next: ScenarioOverrides) => void;
}

/**
 * Guided vertical 01 → 02 → 03 → 04 decision workflow.
 */
export function FlowDashboard({
  snapshot,
  table,
  overrides,
  connectionMode,
  onApplyOverrides,
}: Props) {
  return (
    <div className="mx-auto max-w-6xl space-y-5 lx-slide-up">
      <Q1Status snapshot={snapshot} table={table} />
      <Q2Verdict
        snapshot={snapshot}
        overrides={overrides}
        connectionMode={connectionMode}
        onApplyOverrides={onApplyOverrides}
      />
      <Q3ActionCards snapshot={snapshot} />
      <Q4Pivot snapshot={snapshot} />
    </div>
  );
}
