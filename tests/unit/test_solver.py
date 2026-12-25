"""White-box unit tests for src/engine/solver.py (end-to-end L0/L1/L2 snapshots)."""

from __future__ import annotations

import calendar
from datetime import date

import numpy as np
import pytest

from src.engine import evaluate
from src.schemas import (
    CanonicalDailyRow,
    EvaluateRequest,
    L0ScenarioPoint,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)


def _make_l1_table(n_days: int = 20, slope: float = 5.0, g0: float = 200.0) -> RawCanonicalTable:
    rows = []
    for d in range(1, n_days + 1):
        s = 20.0 + (d % 5) * 10.0
        g = g0 + slope * s + (15.0 if d % 2 == 0 else -15.0)
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 12, d),
                gmv_local=g,
                gr_local=g * 1.1,
                spend_ad=s,
                ad_gr_ad=g * 0.9,
                attr_share=0.85,
                is_promo=0,
            )
        )
    return RawCanonicalTable(store_id="S_L1", local_currency="USD", ad_currency="USD", rows=rows)


def test_l1_feasible_snapshot_and_q2_q3_consistency():
    table = _make_l1_table(n_days=20, slope=5.0, g0=200.0)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 20),
        policy=StorePolicyConfig(
            store_id="S_L1",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.15,
            monthly_budget_quota=1500.0,
            target_gmv_ref=10000.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L1"
    assert snap.meta.is_deterministic_l0 is False
    assert snap.q2_feasibility.verdict == "FEASIBLE"
    # At least one Q3 action or status_quo must be feasible
    assert snap.q3_actions.status_quo_feasible or any(a.feasible for a in snap.q3_actions.actions)
    # Q4 daily allocation sums to effective_search_cap
    total_alloc = sum(a.spend for a in snap.q4_pivot.daily_allocation_plan)
    assert total_alloc == pytest.approx(snap.meta.budget_state.effective_search_cap, rel=1e-9)
    assert snap.q4_pivot.target_gmv_progress_mid is not None


def test_l0_intersection_borderline_and_zero_probabilities():
    # Only 5 days -> L0 data insufficient
    rows = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=100.0, spend_ad=20.0)
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="S_L0", local_currency="USD", ad_currency="USD", rows=rows)
    # obs_spend = 100, obs_gmv = 500, target_rho = 0.10 -> delta0 needs extra GMV
    # lo: g0=0, m=0 -> C2 (infeasible)
    # mid: g0=0, m=0 -> C2 (infeasible)
    # hi: g0=100, m=2 -> delta0 = 0.10*(500 + 26*100) - 100 = 210 >= 0 (feasible!)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 5),
        policy=StorePolicyConfig(
            store_id="S_L0",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.10,
            monthly_budget_quota=500.0,
        ),
        overrides=ScenarioOverrides(
            l0_manual_scenarios=[
                L0ScenarioPoint(g0=0.0, m=0.0),
                L0ScenarioPoint(g0=0.0, m=0.0),
                L0ScenarioPoint(g0=100.0, m=2.0),
            ],
            l0_reference_daily_spend=10.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L0"
    assert snap.meta.is_deterministic_l0 is True
    assert snap.q2_feasibility.verdict == "BORDERLINE"
    assert snap.q2_feasibility.reason_code == "L0_PARTIAL_SCENARIO_FEASIBLE"
    assert snap.q2_feasibility.l0_common_feasible is False
    assert snap.q2_feasibility.p_hit_soft_base is None
    # Q4 blocked because mid has m=0.0
    assert snap.q4_pivot.blocked_reason == "ZERO_MARGINAL_RETURN"
    assert snap.q4_pivot.daily_allocation_plan == []


def test_b1_non_positive_downgrades_to_l0_and_blocks_scale_and_q4():
    rows = []
    for d in range(1, 15):
        s = 10.0 + d * 10.0
        g = 1000.0 - 2.0 * s
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 12, d),
                gmv_local=g,
                gr_local=g,
                spend_ad=s,
                ad_gr_ad=g * 0.9,
                attr_share=0.9,
            )
        )
    table = RawCanonicalTable(store_id="S_NEG", local_currency="USD", ad_currency="USD", rows=rows)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 14),
        policy=StorePolicyConfig(
            store_id="S_NEG",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.10,
            monthly_budget_quota=5000.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L0"
    assert snap.meta.l0_reason == "NON_POSITIVE_SLOPE"
    assert snap.meta.l0_slider_reference is not None
    scale_card = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    if snap.q2_feasibility.verdict != "INFEASIBLE":
        assert scale_card.feasible is False
        assert "SCALE_BLOCKED_ZERO_SLOPE" in scale_card.friction_flags
    assert snap.q4_pivot.blocked_reason == "ZERO_MARGINAL_RETURN"
    assert snap.q4_pivot.daily_allocation_plan == []


def test_unconfirmed_budget_locks_scale_and_q4():
    table = _make_l1_table(n_days=20, slope=5.0, g0=200.0)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 20),
        policy=StorePolicyConfig(
            store_id="S_L1",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.15,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.budget_state.budget_confirmed is False
    assert snap.meta.budget_state.scale_locked_by_unconfirmed_budget is True
    scale_card = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert scale_card.feasible is False
    assert "SCALE_LOCKED_UNCONFIRMED_BUDGET" in scale_card.friction_flags
    assert snap.q4_pivot.blocked_reason == "BUDGET_UNCONFIRMED_OR_ZERO"
    assert snap.q4_pivot.daily_allocation_plan == []


def test_l2_full_pipeline_end_to_end():
    rows: list[CanonicalDailyRow] = []
    for (year, month) in [(2025, 9), (2025, 10), (2025, 11)]:
        for d in range(1, calendar.monthrange(year, month)[1] + 1):
            rows.append(
                CanonicalDailyRow(
                    date=date(year, month, d),
                    gmv_local=5000000.0,
                    is_promo=1 if d in (1, 15) else 0,
                )
            )
    for d in range(1, 21):
        s = 20.0 + (d % 5) * 10.0
        g_usd = 200.0 + 4.0 * s
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 12, d),
                gmv_local=g_usd * 26000.0,
                gr_local=g_usd * 26000.0 * 1.05,
                spend_ad=s,
                ad_gr_ad=g_usd * 0.90,
                attr_share=0.90,
                is_promo=1 if d == 12 else 0,
            )
        )
    table = RawCanonicalTable(store_id="S_L2", local_currency="VND", ad_currency="USD", rows=rows)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 20),
        policy=StorePolicyConfig(
            store_id="S_L2",
            local_currency="VND",
            ad_currency="USD",
            target_fee_ratio=0.15,
            monthly_budget_quota=1500.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L2"
    assert snap.meta.fx_calibration.method == "ROBUST_MEDIAN_NATIVE"
    assert snap.meta.fx_calibration.rate_local_per_ad == pytest.approx(26000.0 * 1.05)
    assert snap.audit_trace.mbb_residual_mean_after_centering is not None
    assert abs(snap.audit_trace.mbb_residual_mean_after_centering) < 1e-12
    assert len(snap.q4_pivot.daily_allocation_plan) == 11


def test_zero_gmv_obs_fee_ratio_none_while_projected_rho_inf():
    rows = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=0.0, spend_ad=10.0)
        for d in range(1, 5)
    ]
    table = RawCanonicalTable(store_id="S_ZERO", local_currency="USD", ad_currency="USD", rows=rows)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 4),
        policy=StorePolicyConfig(
            store_id="S_ZERO",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.10,
            monthly_budget_quota=500.0,
        ),
        overrides=ScenarioOverrides(
            l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
            l0_reference_daily_spend=10.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.q1_status.obs_gmv == 0.0
    assert snap.q1_status.obs_spend == 40.0
    assert snap.q1_status.obs_fee_ratio is None
    assert snap.q1_status.status_quo.deterministic_fee_ratio_range == ("INF", "INF")
    assert snap.q2_feasibility.verdict == "INFEASIBLE"
