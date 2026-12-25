"""Step 5: Layer 1 exact accounting kernel, 3-state budget, master inequality & ROI guardrail.

Strictly aligned with MATH_SPEC.md v1.5 §2.1 & §3.1–§3.3.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from src.schemas.data_contract import StorePolicyConfig
from src.schemas.snapshot import BudgetStateMeta, FeeRatioValue, GuardrailInfo, MasterRegime

from .estimator import RealInterval
from .fx_calibrator import CalibratedRow, ConvertedPolicyValues


@dataclass(slots=True)
class AccountingMetrics:
    """Realized current-month alignment metrics (Q1)."""

    obs_spend: float
    obs_gmv: float
    obs_fee_ratio: Optional[FeeRatioValue]
    obs_total_days: int
    paired_coverage_days: int
    obs_plat_roi: Optional[float]
    obs_kappa: Optional[float]
    recent_subsidy_factor_s: Optional[float]
    recent_attr_share_a: Optional[float]
    p_tau: list[CalibratedRow]


@dataclass(slots=True)
class MasterInequalityResult:
    """Exact 4-regime solution of the master fee-ratio inequality on [0, search_cap]."""

    regime: MasterRegime
    delta0: float
    interval: Optional[RealInterval]


@dataclass(slots=True)
class GuardrailResult:
    """High-spend guardrail info and exact feasible domains C_hard, C_soft, C_all."""

    info: GuardrailInfo
    c_hard: list[RealInterval]
    c_soft: list[RealInterval]
    c_all: list[RealInterval]


def merge_intervals(intervals: list[RealInterval]) -> list[RealInterval]:
    """Merge overlapping or touching valid intervals into sorted disjoint intervals."""
    valid = [iv for iv in intervals if iv.is_valid()]
    if not valid:
        return []
    valid.sort(key=lambda iv: (iv.lo, 0 if iv.lo_closed else 1))
    merged: list[RealInterval] = [valid[0]]
    for iv in valid[1:]:
        last = merged[-1]
        if iv.lo < last.hi or (iv.lo == last.hi and (last.hi_closed or iv.lo_closed)):
            if iv.hi > last.hi:
                new_hi, new_hi_c = iv.hi, iv.hi_closed
            elif iv.hi == last.hi:
                new_hi, new_hi_c = last.hi, last.hi_closed or iv.hi_closed
            else:
                new_hi, new_hi_c = last.hi, last.hi_closed
            merged[-1] = RealInterval(last.lo, new_hi, last.lo_closed, new_hi_c)
        else:
            merged.append(iv)
    return merged


def intersect_intervals(
    list_a: list[RealInterval],
    list_b: list[RealInterval],
) -> list[RealInterval]:
    """Exact intersection of two unions of intervals."""
    out: list[RealInterval] = []
    for a in list_a:
        if not a.is_valid():
            continue
        for b in list_b:
            if not b.is_valid():
                continue
            if a.lo > b.lo:
                lo, lo_c = a.lo, a.lo_closed
            elif b.lo > a.lo:
                lo, lo_c = b.lo, b.lo_closed
            else:
                lo, lo_c = a.lo, a.lo_closed and b.lo_closed

            if a.hi < b.hi:
                hi, hi_c = a.hi, a.hi_closed
            elif b.hi < a.hi:
                hi, hi_c = b.hi, b.hi_closed
            else:
                hi, hi_c = a.hi, a.hi_closed and b.hi_closed

            cand = RealInterval(lo, hi, lo_c, hi_c)
            if cand.is_valid():
                out.append(cand)
    return merge_intervals(out)


def intervals_contain(intervals: list[RealInterval], x: float) -> bool:
    """Return True if x lies inside any interval in `intervals`."""
    return any(iv.contains(x) for iv in intervals)


def compute_accounting_metrics(
    rows: list[CalibratedRow],
    w_tau: list[CalibratedRow],
    decision_date: date,
    rate_local_per_ad: float,
) -> AccountingMetrics:
    """Compute exact current-month Q1 metrics strictly using paired mask P_tau."""
    curr_rows = [
        r
        for r in rows
        if r.date.year == decision_date.year
        and r.date.month == decision_date.month
        and r.date <= decision_date
    ]
    obs_spend = sum(r.s_c for r in curr_rows if r.s_c is not None)
    obs_gmv = sum(
        r.g_c if r.g_c is not None else (r.g_eff_local / rate_local_per_ad)
        for r in curr_rows
    )
    obs_total_days = len(curr_rows)
    obs_fee_ratio: Optional[FeeRatioValue] = (
        None if obs_gmv <= 0.0 else float(obs_spend / obs_gmv)
    )

    # Paired mask P_tau: current-month rows with both spend and ad_gr observed
    p_tau = [r for r in curr_rows if r.s_c is not None and r.y_c is not None]
    p_sum_s = sum(r.s_c for r in p_tau if r.s_c is not None)
    p_sum_y = sum(r.y_c for r in p_tau if r.y_c is not None)
    p_sum_g = sum(r.g_c for r in p_tau if r.g_c is not None)

    obs_plat_roi = float(p_sum_y / p_sum_s) if p_sum_s > 0.0 else None
    obs_kappa = float(p_sum_g / p_sum_y) if p_sum_y > 0.0 else None

    # Recent subsidy factor s = sum(G) / sum(GR)
    recent_s: Optional[float] = None
    for pool in (w_tau, p_tau):
        gr_pool = [r for r in pool if r.gr_c is not None and r.gr_c > 0.0 and r.g_c is not None]
        if gr_pool:
            sum_gr = sum(r.gr_c for r in gr_pool if r.gr_c is not None)
            if sum_gr > 0.0:
                recent_s = float(sum(r.g_c for r in gr_pool if r.g_c is not None) / sum_gr)
                break
    if recent_s is None:
        local_gr = [r for r in curr_rows if r.gr_local is not None and r.gr_local > 0.0]
        if local_gr:
            sum_gr_l = sum(r.gr_local for r in local_gr if r.gr_local is not None)
            if sum_gr_l > 0.0:
                recent_s = float(sum(r.g_eff_local for r in local_gr) / sum_gr_l)

    # Recent attribution share a = sum(a_t * GR_local_t) / sum(GR_local_t)
    recent_a: Optional[float] = None
    for pool in (w_tau, p_tau):
        a_pool = [
            r
            for r in pool
            if r.attr_share is not None and r.gr_local is not None and r.gr_local > 0.0
        ]
        if a_pool:
            sum_gr_l = sum(r.gr_local for r in a_pool if r.gr_local is not None)
            if sum_gr_l > 0.0:
                val = sum(
                    r.attr_share * r.gr_local
                    for r in a_pool
                    if r.attr_share is not None and r.gr_local is not None
                ) / sum_gr_l
                recent_a = float(min(1.0, max(0.0, val)))
                break
    if recent_a is None:
        a_vals = [r.attr_share for r in w_tau if r.attr_share is not None]
        if not a_vals:
            a_vals = [r.attr_share for r in curr_rows if r.attr_share is not None]
        if a_vals:
            recent_a = float(min(1.0, max(0.0, sum(a_vals) / len(a_vals))))

    return AccountingMetrics(
        obs_spend=float(obs_spend),
        obs_gmv=float(obs_gmv),
        obs_fee_ratio=obs_fee_ratio,
        obs_total_days=obs_total_days,
        paired_coverage_days=len(p_tau),
        obs_plat_roi=obs_plat_roi,
        obs_kappa=obs_kappa,
        recent_subsidy_factor_s=recent_s,
        recent_attr_share_a=recent_a,
        p_tau=p_tau,
    )


def compute_budget_state(
    policy_values: ConvertedPolicyValues,
    obs_spend: float,
    s_rem_sq: float,
) -> BudgetStateMeta:
    """Compute exact 3-state budget bounds (MATH_SPEC.md v1.5 §2.1)."""
    quota_c = policy_values.monthly_budget_quota_c
    cap_c = policy_values.remaining_approved_cap_c

    if quota_c is not None:
        rem_soft = max(0.0, quota_c - obs_spend)
        eff_cap = cap_c if cap_c is not None else rem_soft
        return BudgetStateMeta(
            monthly_budget_quota=float(quota_c),
            remaining_soft_budget=float(rem_soft),
            effective_search_cap=float(eff_cap),
            budget_confirmed=True,
            scale_locked_by_unconfirmed_budget=False,
        )
    if cap_c is not None:
        return BudgetStateMeta(
            monthly_budget_quota=None,
            remaining_soft_budget=float(cap_c),
            effective_search_cap=float(cap_c),
            budget_confirmed=True,
            scale_locked_by_unconfirmed_budget=False,
        )
    return BudgetStateMeta(
        monthly_budget_quota=None,
        remaining_soft_budget=float(s_rem_sq),
        effective_search_cap=float(s_rem_sq),
        budget_confirmed=False,
        scale_locked_by_unconfirmed_budget=True,
    )


def solve_master_inequality(
    obs_spend: float,
    obs_gmv: float,
    g_org_rem: float,
    m_bar: float,
    target_fee_ratio: float,
    search_cap: float,
) -> MasterInequalityResult:
    """Solve (1 - rho* * m_bar) * S_rem <= delta0 on [0, search_cap] with zero-denominator rule."""
    delta0 = target_fee_ratio * (obs_gmv + g_org_rem) - obs_spend
    coeff = 1.0 - target_fee_ratio * m_bar

    if delta0 >= 0.0:
        if coeff > 0.0:
            regime: MasterRegime = "A"
            s_max = delta0 / coeff
            interval: Optional[RealInterval] = RealInterval(0.0, min(s_max, search_cap), True, True)
        else:
            regime = "B"
            interval = RealInterval(0.0, search_cap, True, True)
    else:
        if coeff < 0.0:
            regime = "C1"
            s_min = (-delta0) / (-coeff)
            interval = (
                RealInterval(s_min, search_cap, True, True) if s_min <= search_cap else None
            )
        else:
            regime = "C2"
            interval = None

    # Zero-denominator rule: if G_obs + G_org_rem == 0, exclude single point S_rem = 0
    if interval is not None and (obs_gmv + g_org_rem) <= 0.0:
        if interval.lo == 0.0:
            interval = RealInterval(0.0, interval.hi, lo_closed=False, hi_closed=interval.hi_closed)
            if not interval.is_valid():
                interval = None

    return MasterInequalityResult(regime=regime, delta0=float(delta0), interval=interval)


def compute_guardrail_domains(
    w_tau: list[CalibratedRow],
    p_tau: list[CalibratedRow],
    s_bar_ref: float,
    s_rem_sq: float,
    obs_spend: float,
    obs_gmv: float,
    target_fee_ratio: float,
    budget_state: BudgetStateMeta,
    policy: StorePolicyConfig,
) -> GuardrailResult:
    """Compute high-spend guardrail H_tau and exact domains C_hard, C_soft, C_all (MATH_SPEC §3.3)."""
    search_cap = budget_state.effective_search_cap

    # Select H_tau with specified fallback chain
    h_tau = [
        r
        for r in w_tau
        if (
            r.y_c is not None
            and r.y_c > 0.0
            and r.s_c is not None
            and r.s_c > 0.0
            and r.s_c >= s_bar_ref
        )
    ]
    if not h_tau:
        h_tau = [
            r
            for r in w_tau
            if r.y_c is not None and r.y_c > 0.0 and r.s_c is not None and r.s_c > 0.0
        ]
    if not h_tau:
        h_tau = [
            r
            for r in p_tau
            if r.y_c is not None and r.y_c > 0.0 and r.s_c is not None and r.s_c > 0.0
        ]

    if not h_tau:
        info = GuardrailInfo(
            high_spend_kappa=None,
            high_spend_plat_roi=None,
            roi_guard_cap=None,
        )
        c_hard = [RealInterval(0.0, search_cap, True, True)]
    else:
        h_g = sum(r.g_c for r in h_tau if r.g_c is not None)
        h_y = sum(r.y_c for r in h_tau if r.y_c is not None)
        h_s = sum(r.s_c for r in h_tau if r.s_c is not None)
        high_spend_kappa = float(h_g / h_y)
        high_spend_plat_roi = float(h_y / h_s)
        roi_guard_cap = float(max(float(policy.platform_roi_cap), high_spend_plat_roi))
        info = GuardrailInfo(
            high_spend_kappa=high_spend_kappa,
            high_spend_plat_roi=high_spend_plat_roi,
            roi_guard_cap=roi_guard_cap,
        )

        low_seg = RealInterval(0.0, min(s_rem_sq, search_cap), True, True)
        if search_cap <= s_rem_sq:
            c_hard = [low_seg]
        else:
            # Expansion segment: S in (s_rem_sq, search_cap] satisfying
            # G_req(S) <= roi_guard_cap * high_spend_kappa * S
            # <=> (1/rho* - roi_guard_cap * kappa) * S <= obs_gmv - obs_spend / rho*
            a_g = (1.0 / target_fee_ratio) - roi_guard_cap * high_spend_kappa
            c_g = obs_gmv - obs_spend / target_fee_ratio

            exp_lo = s_rem_sq
            exp_hi = search_cap
            exp_lo_c = exp_lo > 0.0
            exp_hi_c = True

            if a_g > 0.0:
                bound = c_g / a_g
                if bound < exp_hi:
                    exp_hi = bound
                    exp_hi_c = True
            elif a_g == 0.0:
                if c_g < 0.0:
                    exp_hi = exp_lo - 1.0  # empty
            else:  # a_g < 0.0
                bound = c_g / a_g
                if bound > exp_lo:
                    exp_lo = bound
                    exp_lo_c = bound > 0.0

            high_seg = RealInterval(exp_lo, exp_hi, exp_lo_c, exp_hi_c)
            c_hard = merge_intervals([low_seg, high_seg])

    soft_bound = min(search_cap, budget_state.remaining_soft_budget)
    c_soft = intersect_intervals(c_hard, [RealInterval(0.0, soft_bound, True, True)])
    c_all = intersect_intervals(c_hard, [RealInterval(0.0, search_cap, True, True)])

    return GuardrailResult(info=info, c_hard=c_hard, c_soft=c_soft, c_all=c_all)
