/**
 * Pure-logic copy & state resolvers for Card 2 (2-Page Insight), Card 3 (Scale Details),
 * and Card 5 (3-Tier Pivot Ladder).
 *
 * ZERO React/DOM imports so Node can unit-test every state deterministically.
 */

import type {
  ActionCard,
  ActionType,
  CanonicalDailyRow,
  DecisionSnapshot,
  FeeRatioValue,
  MonthEndSummary,
  ScenarioKey,
} from "../types/snapshot";

const SCENARIO_ORDER: ScenarioKey[] = ["lo", "mid", "hi"];
const ACTION_PRIORITY: ActionType[] = ["SCALE", "THROTTLE", "STOP"];

export type InsightPage1StateKey =
  | "L12_FEAS_SQ_OK_SCALE_CLEAR"
  | "L12_FEAS_SQ_OK_SCALE_ROI_HURDLE"
  | "L12_FEAS_SQ_OK_SCALE_LOCKED"
  | "L12_FEAS_SQ_OK_SCALE_CAPPED"
  | "L12_FEAS_SQ_FAIL_THROTTLE"
  | "L12_FEAS_SQ_FAIL_SCALE_ONLY"
  | "L12_FEAS_SQ_FAIL_STOP_ONLY"
  | "L12_BORDERLINE"
  | "L12_INFEASIBLE"
  | "L0_COMMON_SQ_OK"
  | "L0_COMMON_SQ_FAIL"
  | "L0_PARTIAL"
  | "L0_INFEASIBLE"
  | "CLOSED_MET"
  | "CLOSED_MISS_FINITE"
  | "CLOSED_MISS_INF"
  | "CLOSED_NO_DATA";

export type L0DotStatus = "pass" | "fail" | "unknown";

export interface InsightPage1Params {
  max85?: number | null;
  reqRoi?: number | null;
  hurdleRoi?: number | null;
  sqHit?: number | null;
  stopHit?: number | null;
  remDays?: number | null;
  lo?: number | null;
  hi?: number | null;
  bestScenario?: ScenarioKey | null;
  bestHit?: number | null;
  gapPp?: number | null;
  passCount?: number | null;
  sqLo?: FeeRatioValue | null;
  sqHi?: FeeRatioValue | null;
  marginPp?: number | null;
  overPp?: number | null;
  actual?: FeeRatioValue | null;
  target?: number | null;
  spend?: number | null;
}

export interface InsightPage1State {
  key: InsightPage1StateKey;
  headlineKey: string;
  sublineKey: string | null;
  params: InsightPage1Params;
  rightKpiValue: FeeRatioValue | null;
  rightKpiLabelKey: string;
  rightKpiActionType?: ActionType;
  l0Dots: Record<ScenarioKey, L0DotStatus>;
}

export type InsightPage2StateKey =
  | "NO_GMV"
  | "FIRST_DAY"
  | "PROMO_PEAK"
  | "REGULAR_PEAK_WITH_PROMO"
  | "NO_PROMO_VOLATILE"
  | "NO_PROMO_STEADY";

export interface InsightPage2Params {
  scopeKey: "card2.p2.scopeMtd" | "card2.p2.scopeClosed";
  date?: string;
  val?: number;
  mult?: number;
  peakDate?: string;
  promoShare?: number;
  promoDays?: number;
  avgGmv?: number;
  days?: number;
}

export interface InsightPage2State {
  key: InsightPage2StateKey;
  headlineKey: string;
  sublineKey: string;
  params: InsightPage2Params;
  daysUsed: number;
  promoDays: number;
  totalGmv: number;
}

export type Card5PivotTier = 1 | 2 | 3;

export type Card5PivotReason =
  | "INFEASIBLE"
  | "BORDERLINE"
  | "SCALE_ONLY_ROI_JUMP"
  | "STOP_ONLY_COLD_START"
  | null;

export interface Card5PivotTierState {
  tier: Card5PivotTier;
  badgeKey: string | null;
  guidanceKey: string | null;
  guidanceParams: {
    daily?: number | null;
    roi?: number | null;
    days?: number | null;
  };
  reason: Card5PivotReason;
}

export type ScaleDetailMode =
  | "FEASIBLE"
  | "UNLOCK_BUDGET"
  | "HURDLE_REACHABLE"
  | "HURDLE_OVER_CAP"
  | "NO_ROI_DATA";

const EMPTY_DOTS: Record<ScenarioKey, L0DotStatus> = {
  lo: "unknown",
  mid: "unknown",
  hi: "unknown",
};

function findAction(snapshot: DecisionSnapshot, type: ActionType): ActionCard | null {
  return snapshot.q3_actions.actions.find((a) => a.action_type === type) ?? null;
}

/**
 * Preferred default action priority: SCALE -> THROTTLE -> STOP.
 * Falls back to the first action in snapshot if none are feasible, or "THROTTLE" if absent.
 */
export function pickPreferredAction(snapshot: DecisionSnapshot | null): ActionType {
  if (!snapshot || snapshot.q3_actions.actions.length === 0) return "THROTTLE";
  for (const t of ACTION_PRIORITY) {
    const match = snapshot.q3_actions.actions.find(
      (a) => a.action_type === t && a.feasible,
    );
    if (match) return match.action_type;
  }
  return snapshot.q3_actions.actions[0].action_type;
}

/**
 * Resolve next selected action when a snapshot updates.
 * - If userPinnedAction is set: keep it only while feasible OR action_type === "SCALE" (inspectable hurdle).
 * - Otherwise drop the pin and always re-pick by priority so relaxing constraints recovers from STOP.
 */
export function resolveNextSelectedAction(
  snapshot: DecisionSnapshot | null,
  userPinnedAction: ActionType | null,
): { actionType: ActionType; nextPin: ActionType | null } {
  if (userPinnedAction !== null && snapshot) {
    const match = snapshot.q3_actions.actions.find(
      (a) => a.action_type === userPinnedAction,
    );
    if (match && (match.feasible || match.action_type === "SCALE")) {
      return { actionType: userPinnedAction, nextPin: userPinnedAction };
    }
  }
  return { actionType: pickPreferredAction(snapshot), nextPin: null };
}

function pickDefaultAction(snapshot: DecisionSnapshot): ActionCard | null {
  for (const t of ACTION_PRIORITY) {
    const match = snapshot.q3_actions.actions.find(
      (a) => a.action_type === t && a.feasible,
    );
    if (match) return match;
  }
  return snapshot.q3_actions.actions[0] ?? null;
}

function computeL0Dots(snapshot: DecisionSnapshot): Record<ScenarioKey, L0DotStatus> {
  const q2 = snapshot.q2_feasibility;
  const map = q2.l0_feasible_by_scenario;
  if (map) {
    return {
      lo: map.lo === true ? "pass" : map.lo === false ? "fail" : "unknown",
      mid: map.mid === true ? "pass" : map.mid === false ? "fail" : "unknown",
      hi: map.hi === true ? "pass" : map.hi === false ? "fail" : "unknown",
    };
  }
  if (q2.l0_common_feasible === true) {
    return { lo: "pass", mid: "pass", hi: "pass" };
  }
  if (q2.verdict === "INFEASIBLE" || q2.reason_code === "L0_INFEASIBLE") {
    return { lo: "fail", mid: "fail", hi: "fail" };
  }
  return { lo: "unknown", mid: "unknown", hi: "unknown" };
}

function maxFeasibleSpendHi(snapshot: DecisionSnapshot): number | null {
  let maxHi: number | null = null;
  for (const a of snapshot.q3_actions.actions) {
    if (!a.feasible) continue;
    const candidate = a.rem_spend_hi ?? a.recommended_rem_spend;
    if (typeof candidate === "number" && Number.isFinite(candidate)) {
      if (maxHi === null || candidate > maxHi) {
        maxHi = candidate;
      }
    }
  }
  return maxHi;
}

function pickBestScenario(snapshot: DecisionSnapshot): {
  scenario: ScenarioKey;
  prob: number | null;
} {
  const probs = snapshot.q2_feasibility.p_hit_all_by_scenario;
  if (probs) {
    let bestSk: ScenarioKey = snapshot.q2_feasibility.active_scenario ?? "mid";
    let bestVal = -1;
    for (const sk of SCENARIO_ORDER) {
      const v = probs[sk];
      if (typeof v === "number" && Number.isFinite(v) && v > bestVal) {
        bestVal = v;
        bestSk = sk;
      }
    }
    if (bestVal >= 0) {
      return { scenario: bestSk, prob: bestVal };
    }
  }
  return {
    scenario: snapshot.q2_feasibility.active_scenario ?? "mid",
    prob: snapshot.q2_feasibility.best_p_hit_all ?? null,
  };
}

/**
 * Resolve Card 2 Page 1 into one of 17 exact MECE states.
 */
export function resolveInsightPage1State(
  snapshot: DecisionSnapshot | null,
  monthEndSummary: MonthEndSummary | null,
  selectedScenario: ScenarioKey,
  selectedAction?: ActionCard | null,
): InsightPage1State {
  // ---- Month-end closed (4 MECE states) ----
  if (monthEndSummary !== null) {
    const target = monthEndSummary.target_fee_ratio;
    const actual = monthEndSummary.obs_fee_ratio;

    if (monthEndSummary.achieved === true) {
      const marginPp =
        typeof actual === "number" && Number.isFinite(actual)
          ? Math.max(0, (target - actual) * 100)
          : 0;
      return {
        key: "CLOSED_MET",
        headlineKey: "card2.p1.CLOSED_MET.head",
        sublineKey: "card2.p1.CLOSED_MET.sub",
        params: { marginPp, actual, target },
        rightKpiValue: target,
        rightKpiLabelKey: "closed.card2BarTarget",
        l0Dots: EMPTY_DOTS,
      };
    }

    if (monthEndSummary.achieved === false) {
      if (actual === "INF") {
        return {
          key: "CLOSED_MISS_INF",
          headlineKey: "card2.p1.CLOSED_MISS_INF.head",
          sublineKey: "card2.p1.CLOSED_MISS_INF.sub",
          params: { spend: monthEndSummary.obs_spend, target },
          rightKpiValue: target,
          rightKpiLabelKey: "closed.card2BarTarget",
          l0Dots: EMPTY_DOTS,
        };
      }
      const overPp =
        typeof actual === "number" && Number.isFinite(actual)
          ? Math.max(0, (actual - target) * 100)
          : 0;
      return {
        key: "CLOSED_MISS_FINITE",
        headlineKey: "card2.p1.CLOSED_MISS_FINITE.head",
        sublineKey: "card2.p1.CLOSED_MISS_FINITE.sub",
        params: { overPp, actual, target },
        rightKpiValue: target,
        rightKpiLabelKey: "closed.card2BarTarget",
        l0Dots: EMPTY_DOTS,
      };
    }

    return {
      key: "CLOSED_NO_DATA",
      headlineKey: "card2.p1.CLOSED_NO_DATA.head",
      sublineKey: "card2.p1.CLOSED_NO_DATA.sub",
      params: { target },
      rightKpiValue: target,
      rightKpiLabelKey: "closed.card2BarTarget",
      l0Dots: EMPTY_DOTS,
    };
  }

  // Defensive fallback if snapshot is absent
  if (!snapshot) {
    return {
      key: "CLOSED_NO_DATA",
      headlineKey: "card2.p1.CLOSED_NO_DATA.head",
      sublineKey: "card2.p1.CLOSED_NO_DATA.sub",
      params: { target: null },
      rightKpiValue: null,
      rightKpiLabelKey: "card1.legendTarget",
      l0Dots: EMPTY_DOTS,
    };
  }

  const isL0 = snapshot.meta.is_deterministic_l0;
  const q1 = snapshot.q1_status;
  const q2 = snapshot.q2_feasibility;
  const sqOk = snapshot.q3_actions.status_quo_feasible;
  const stop = findAction(snapshot, "STOP");
  const throttle = findAction(snapshot, "THROTTLE");
  const scale = findAction(snapshot, "SCALE");
  const activeAction =
    selectedAction !== undefined ? selectedAction : pickDefaultAction(snapshot);

  // Right KPI matches scenario projection for L1/L2 feasible actions,
  // and strictly falls back to target_fee_ratio when infeasible (including L0_INFEASIBLE).
  const rightKpiValue: FeeRatioValue | null = activeAction?.feasible
    ? isL0
      ? (activeAction.projections_by_scenario?.[selectedScenario]
          ?.deterministic_fee_ratio ?? activeAction.deterministic_fee_ratio)
      : (activeAction.projections_by_scenario?.[selectedScenario]
          ?.fee_ratio_p50 ?? activeAction.fee_ratio_p50)
    : q1.target_fee_ratio;
  const rightKpiLabelKey = activeAction?.feasible
    ? isL0
      ? "card2.p1RightLabelDet"
      : "card2.p1RightLabel"
    : "card1.legendTarget";
  const rightKpiActionType = activeAction?.feasible
    ? activeAction.action_type
    : undefined;

  // ---- Deterministic L0 (4 MECE states) ----
  if (isL0) {
    const l0Dots = computeL0Dots(snapshot);
    const reason = q2.reason_code;

    if (reason === "L0_COMMON_FEASIBLE" || q2.l0_common_feasible === true) {
      const hi = maxFeasibleSpendHi(snapshot);
      if (sqOk) {
        return {
          key: "L0_COMMON_SQ_OK",
          headlineKey: "card2.p1.L0_COMMON_SQ_OK.head",
          sublineKey: "card2.p1.L0_COMMON_SQ_OK.sub",
          params: { hi },
          rightKpiValue,
          rightKpiLabelKey,
          rightKpiActionType,
          l0Dots,
        };
      }
      return {
        key: "L0_COMMON_SQ_FAIL",
        headlineKey: "card2.p1.L0_COMMON_SQ_FAIL.head",
        sublineKey: "card2.p1.L0_COMMON_SQ_FAIL.sub",
        params: { hi },
        rightKpiValue,
        rightKpiLabelKey,
        rightKpiActionType,
        l0Dots,
      };
    }

    if (
      reason === "L0_PARTIAL_SCENARIO_FEASIBLE" ||
      q2.verdict === "BORDERLINE"
    ) {
      const dotValues = SCENARIO_ORDER.map((sk) => l0Dots[sk]);
      const realPass = dotValues.filter((s) => s === "pass").length;
      const passCount = realPass > 0 ? realPass : 1;
      return {
        key: "L0_PARTIAL",
        headlineKey: "card2.p1.L0_PARTIAL.head",
        sublineKey: "card2.p1.L0_PARTIAL.sub",
        params: { passCount },
        rightKpiValue,
        rightKpiLabelKey,
        rightKpiActionType,
        l0Dots,
      };
    }

    const sqRange = q1.status_quo.deterministic_fee_ratio_range;
    return {
      key: "L0_INFEASIBLE",
      headlineKey: "card2.p1.L0_INFEASIBLE.head",
      sublineKey: "card2.p1.L0_INFEASIBLE.sub",
      params: {
        sqLo: sqRange?.[0] ?? null,
        sqHi: sqRange?.[1] ?? null,
      },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots,
    };
  }

  // ---- Probabilistic L1/L2 (9 MECE states) ----
  if (q2.verdict === "INFEASIBLE") {
    const bestHit = q2.best_p_hit_all ?? stop?.p_hit ?? 0;
    const rawGapPp =
      typeof q1.obs_fee_ratio === "number" && Number.isFinite(q1.obs_fee_ratio)
        ? (q1.obs_fee_ratio - q1.target_fee_ratio) * 100
        : null;
    const hasOverGap = rawGapPp !== null && rawGapPp > 0;
    return {
      key: "L12_INFEASIBLE",
      headlineKey: "card2.p1.L12_INFEASIBLE.head",
      sublineKey: hasOverGap
        ? "card2.p1.L12_INFEASIBLE.sub"
        : "card2.p1.L12_INFEASIBLE.subNoGap",
      params: {
        bestHit,
        gapPp: hasOverGap ? rawGapPp : null,
        target: q1.target_fee_ratio,
      },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots: EMPTY_DOTS,
    };
  }

  if (q2.verdict === "BORDERLINE") {
    const best = pickBestScenario(snapshot);
    return {
      key: "L12_BORDERLINE",
      headlineKey: "card2.p1.L12_BORDERLINE.head",
      sublineKey: "card2.p1.L12_BORDERLINE.sub",
      params: {
        bestScenario: best.scenario,
        bestHit: best.prob ?? q2.best_p_hit_all ?? 0,
      },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots: EMPTY_DOTS,
    };
  }

  // FEASIBLE + Status Quo OK (4 states)
  if (sqOk) {
    const sqHit = q1.status_quo.p_hit ?? 0;
    if (scale?.feasible) {
      const hasRoiJump = scale.friction_flags.includes("ROI_JUMP_GT_20PCT_RISK");
      if (hasRoiJump) {
        return {
          key: "L12_FEAS_SQ_OK_SCALE_ROI_HURDLE",
          headlineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_ROI_HURDLE.head",
          sublineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_ROI_HURDLE.sub",
          params: {
            max85: scale.rem_spend_hi ?? scale.recommended_rem_spend,
            reqRoi: scale.req_plat_roi,
          },
          rightKpiValue,
          rightKpiLabelKey,
          rightKpiActionType,
          l0Dots: EMPTY_DOTS,
        };
      }
      return {
        key: "L12_FEAS_SQ_OK_SCALE_CLEAR",
        headlineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_CLEAR.head",
        sublineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_CLEAR.sub",
        params: {
          max85:
            scale.rem_spend_hi ??
            scale.recommended_rem_spend ??
            throttle?.rem_spend_hi ??
            null,
        },
        rightKpiValue,
        rightKpiLabelKey,
        rightKpiActionType,
        l0Dots: EMPTY_DOTS,
      };
    }

    if (snapshot.meta.budget_state.scale_locked_by_unconfirmed_budget) {
      return {
        key: "L12_FEAS_SQ_OK_SCALE_LOCKED",
        headlineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_LOCKED.head",
        sublineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_LOCKED.sub",
        params: { sqHit },
        rightKpiValue,
        rightKpiLabelKey,
        rightKpiActionType,
        l0Dots: EMPTY_DOTS,
      };
    }

    return {
      key: "L12_FEAS_SQ_OK_SCALE_CAPPED",
      headlineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_CAPPED.head",
      sublineKey: "card2.p1.L12_FEAS_SQ_OK_SCALE_CAPPED.sub",
      params: { sqHit },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots: EMPTY_DOTS,
    };
  }

  // FEASIBLE + Status Quo FAIL (3 states)
  if (throttle?.feasible) {
    const firstReachable = scale?.scale_hurdles?.find((h) => !h.exceeds_roi_cap) ?? null;
    const hurdleRoi = firstReachable ? firstReachable.req_plat_roi : null;
    return {
      key: "L12_FEAS_SQ_FAIL_THROTTLE",
      headlineKey: "card2.p1.L12_FEAS_SQ_FAIL_THROTTLE.head",
      sublineKey:
        hurdleRoi !== null
          ? "card2.p1.L12_FEAS_SQ_FAIL_THROTTLE.sub"
          : "card2.p1.L12_FEAS_SQ_FAIL_THROTTLE.subNoHurdle",
      params: {
        max85: throttle.rem_spend_hi ?? throttle.recommended_rem_spend,
        hurdleRoi,
      },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots: EMPTY_DOTS,
    };
  }

  if (scale?.feasible && !stop?.feasible) {
    return {
      key: "L12_FEAS_SQ_FAIL_SCALE_ONLY",
      headlineKey: "card2.p1.L12_FEAS_SQ_FAIL_SCALE_ONLY.head",
      sublineKey: "card2.p1.L12_FEAS_SQ_FAIL_SCALE_ONLY.sub",
      params: {
        lo: scale.rem_spend_lo ?? scale.recommended_rem_spend,
        hi: scale.rem_spend_hi ?? scale.recommended_rem_spend,
        reqRoi: scale.req_plat_roi,
      },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots: EMPTY_DOTS,
    };
  }

  if (stop?.feasible) {
    return {
      key: "L12_FEAS_SQ_FAIL_STOP_ONLY",
      headlineKey: "card2.p1.L12_FEAS_SQ_FAIL_STOP_ONLY.head",
      sublineKey: "card2.p1.L12_FEAS_SQ_FAIL_STOP_ONLY.sub",
      params: {
        stopHit: stop.p_hit ?? 0,
        remDays: snapshot.meta.remaining_days,
      },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots: EMPTY_DOTS,
    };
  }

  // Fallback for hypothetical FEASIBLE with only scale feasible alongside missing stop card
  if (scale?.feasible) {
    return {
      key: "L12_FEAS_SQ_FAIL_SCALE_ONLY",
      headlineKey: "card2.p1.L12_FEAS_SQ_FAIL_SCALE_ONLY.head",
      sublineKey: "card2.p1.L12_FEAS_SQ_FAIL_SCALE_ONLY.sub",
      params: {
        lo: scale.rem_spend_lo ?? scale.recommended_rem_spend,
        hi: scale.rem_spend_hi ?? scale.recommended_rem_spend,
        reqRoi: scale.req_plat_roi,
      },
      rightKpiValue,
      rightKpiLabelKey,
      rightKpiActionType,
      l0Dots: EMPTY_DOTS,
    };
  }

  const best = pickBestScenario(snapshot);
  return {
    key: "L12_BORDERLINE",
    headlineKey: "card2.p1.L12_BORDERLINE.head",
    sublineKey: "card2.p1.L12_BORDERLINE.sub",
    params: {
      bestScenario: best.scenario,
      bestHit: best.prob ?? q2.best_p_hit_all ?? 0,
    },
    rightKpiValue,
    rightKpiLabelKey,
    rightKpiActionType,
    l0Dots: EMPTY_DOTS,
  };
}

/**
 * Resolve Card 2 Page 2 (daily GMV pulse) into one of 6 exact MECE states.
 * Strictly causal: filters same YYYY-MM and date <= decisionDate (zero future leakage!).
 * Optional promoDates Set overrides row.is_promo as the SSOT exogenous calendar.
 */
export function resolveInsightPage2State(
  rows: CanonicalDailyRow[],
  decisionDate: string,
  isClosed: boolean,
  promoDates?: Set<string>,
): InsightPage2State {
  const scopeKey = isClosed ? "card2.p2.scopeClosed" : "card2.p2.scopeMtd";
  const ym = decisionDate.slice(0, 7);
  const filtered = rows
    .filter((r) => r.date.slice(0, 7) === ym && r.date <= decisionDate)
    .sort((a, b) => a.date.localeCompare(b.date));

  const isRowPromo = (r: CanonicalDailyRow): boolean =>
    promoDates ? promoDates.has(r.date) : r.is_promo === 1;

  let totalGmv = 0;
  let promoDays = 0;
  let promoGmv = 0;
  let regDays = 0;
  let regGmv = 0;
  let peakRow: CanonicalDailyRow | null = null;

  for (const r of filtered) {
    const gmv = Number.isFinite(r.gmv_local) ? Math.max(0, r.gmv_local) : 0;
    totalGmv += gmv;
    if (isRowPromo(r)) {
      promoDays += 1;
      promoGmv += gmv;
    } else {
      regDays += 1;
      regGmv += gmv;
    }
    if (!peakRow || gmv > (Number.isFinite(peakRow.gmv_local) ? Math.max(0, peakRow.gmv_local) : 0)) {
      peakRow = r;
    }
  }

  const shortDecisionDate = decisionDate.length >= 10 ? decisionDate.slice(5) : decisionDate;

  if (filtered.length === 0 || totalGmv <= 0 || !peakRow) {
    return {
      key: "NO_GMV",
      headlineKey: "card2.p2.NO_GMV.head",
      sublineKey: "card2.p2.NO_GMV.sub",
      params: { scopeKey, date: shortDecisionDate },
      daysUsed: filtered.length,
      promoDays,
      totalGmv,
    };
  }

  if (filtered.length === 1) {
    return {
      key: "FIRST_DAY",
      headlineKey: "card2.p2.FIRST_DAY.head",
      sublineKey: "card2.p2.FIRST_DAY.sub",
      params: {
        scopeKey,
        date: peakRow.date.slice(5),
        val: Math.max(0, peakRow.gmv_local),
      },
      daysUsed: 1,
      promoDays,
      totalGmv,
    };
  }

  const avgGmv = totalGmv / filtered.length;
  const peakGmv = Math.max(0, peakRow.gmv_local);
  const peakDate = peakRow.date.slice(5);

  if (isRowPromo(peakRow)) {
    const regAvg = regDays > 0 ? regGmv / regDays : avgGmv;
    const mult = regAvg > 0 ? peakGmv / regAvg : 1;
    const promoShare = totalGmv > 0 ? promoGmv / totalGmv : 0;
    return {
      key: "PROMO_PEAK",
      headlineKey: "card2.p2.PROMO_PEAK.head",
      sublineKey: "card2.p2.PROMO_PEAK.sub",
      params: {
        scopeKey,
        mult,
        peakDate,
        promoShare,
      },
      daysUsed: filtered.length,
      promoDays,
      totalGmv,
    };
  }

  if (promoDays > 0) {
    return {
      key: "REGULAR_PEAK_WITH_PROMO",
      headlineKey: "card2.p2.REGULAR_PEAK_WITH_PROMO.head",
      sublineKey: "card2.p2.REGULAR_PEAK_WITH_PROMO.sub",
      params: {
        scopeKey,
        peakDate,
        promoDays,
      },
      daysUsed: filtered.length,
      promoDays,
      totalGmv,
    };
  }

  const peakVsAvg = avgGmv > 0 ? peakGmv / avgGmv : 0;
  if (peakVsAvg >= 1.5) {
    return {
      key: "NO_PROMO_VOLATILE",
      headlineKey: "card2.p2.NO_PROMO_VOLATILE.head",
      sublineKey: "card2.p2.NO_PROMO_VOLATILE.sub",
      params: {
        scopeKey,
        mult: peakVsAvg,
        peakDate,
        avgGmv,
      },
      daysUsed: filtered.length,
      promoDays,
      totalGmv,
    };
  }

  return {
    key: "NO_PROMO_STEADY",
    headlineKey: "card2.p2.NO_PROMO_STEADY.head",
    sublineKey: "card2.p2.NO_PROMO_STEADY.sub",
    params: {
      scopeKey,
      days: filtered.length,
      avgGmv,
    },
    daysUsed: filtered.length,
    promoDays,
    totalGmv,
  };
}

/**
 * Resolve Card 5 (Q4 GMV Pivot) 3-tier recommendation ladder.
 * Tier 3 explicitly returns null badgeKey AND null guidanceKey (zero clutter!).
 */
export function resolveCard5PivotTier(
  snapshot: DecisionSnapshot,
): Card5PivotTierState {
  const verdict = snapshot.q2_feasibility.verdict;
  if (verdict === "INFEASIBLE") {
    return {
      tier: 1,
      badgeKey: "card5.tier1Badge",
      guidanceKey: "card5.tier1Guidance",
      guidanceParams: {},
      reason: "INFEASIBLE",
    };
  }

  if (verdict === "BORDERLINE") {
    return {
      tier: 2,
      badgeKey: "card5.tier2Badge",
      guidanceKey: "card5.tier2GuidanceBorderline",
      guidanceParams: {},
      reason: "BORDERLINE",
    };
  }

  const stop = findAction(snapshot, "STOP");
  const throttle = findAction(snapshot, "THROTTLE");
  const scale = findAction(snapshot, "SCALE");

  const scaleOnly = Boolean(scale?.feasible && !throttle?.feasible && !stop?.feasible);
  if (scaleOnly && scale && scale.friction_flags.includes("ROI_JUMP_GT_20PCT_RISK")) {
    return {
      tier: 2,
      badgeKey: "card5.tier2Badge",
      guidanceKey: "card5.tier2GuidanceScaleRoi",
      guidanceParams: {
        daily: scale.daily_spend_avg,
        roi: scale.req_plat_roi,
      },
      reason: "SCALE_ONLY_ROI_JUMP",
    };
  }

  const stopOnly = Boolean(stop?.feasible && !throttle?.feasible && !scale?.feasible);
  if (stopOnly && stop && stop.friction_flags.includes("COLD_START_RISK_GT_5D")) {
    return {
      tier: 2,
      badgeKey: "card5.tier2Badge",
      guidanceKey: "card5.tier2GuidanceStopColdStart",
      guidanceParams: {
        days: snapshot.meta.remaining_days,
      },
      reason: "STOP_ONLY_COLD_START",
    };
  }

  return {
    tier: 3,
    badgeKey: null,
    guidanceKey: null,
    guidanceParams: {},
    reason: null,
  };
}

/**
 * Resolve Card 3 SCALE row detail presentation mode.
 */
export function resolveScaleDetailMode(
  snapshot: DecisionSnapshot,
  scaleCard: ActionCard | null,
): ScaleDetailMode {
  if (!scaleCard) return "NO_ROI_DATA";
  if (scaleCard.feasible) return "FEASIBLE";
  if (
    snapshot.q3_actions.status_quo_feasible &&
    !scaleCard.feasible &&
    snapshot.meta.budget_state.scale_locked_by_unconfirmed_budget
  ) {
    return "UNLOCK_BUDGET";
  }
  const hurdles = scaleCard.scale_hurdles;
  if (hurdles && hurdles.length > 0) {
    if (hurdles.some((h) => !h.exceeds_roi_cap)) {
      return "HURDLE_REACHABLE";
    }
    return "HURDLE_OVER_CAP";
  }
  return "NO_ROI_DATA";
}
