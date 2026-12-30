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


def _scale_table(table: RawCanonicalTable, factor: float) -> RawCanonicalTable:
    scaled_rows = [
        r.model_copy(
            update={
                "gmv_local": r.gmv_local * factor,
                "gr_local": (r.gr_local * factor) if r.gr_local is not None else None,
                "refund_local": (r.refund_local * factor) if r.refund_local is not None else None,
                "spend_ad": (r.spend_ad * factor) if r.spend_ad is not None else None,
                "spend_other_ad": r.spend_other_ad * factor,
                "ad_gr_ad": (r.ad_gr_ad * factor) if r.ad_gr_ad is not None else None,
            }
        )
        for r in table.rows
    ]
    return table.model_copy(update={"rows": scaled_rows})


def _fr_val(v: float | str | None) -> float:
    assert v is not None
    return float("inf") if v == "INF" else float(v)


def test_action_projections_by_scenario_l1_ordering_and_identity():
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
    eff = snap.q3_actions.effective_scenario
    assert eff is not None

    for card in snap.q3_actions.actions:
        if card.feasible and card.recommended_rem_spend is not None:
            proj = card.projections_by_scenario
            assert proj is not None
            assert set(proj.keys()) == {"lo", "mid", "hi"}
            # Bit-for-bit equality with top-level ActionCard fields at effective_scenario
            eff_f = proj[eff]
            assert eff_f.fee_ratio_p10 == card.fee_ratio_p10
            assert eff_f.fee_ratio_p50 == card.fee_ratio_p50
            assert eff_f.fee_ratio_p90 == card.fee_ratio_p90
            assert eff_f.deterministic_fee_ratio is None
            assert card.deterministic_fee_ratio is None
            assert eff_f.p_hit == card.p_hit
            # All scenarios populated with L1/L2 probabilities
            for k in ("lo", "mid", "hi"):
                assert proj[k].deterministic_fee_ratio is None
                assert proj[k].p_hit is not None
                assert proj[k].fee_ratio_p50 is not None
        else:
            assert card.projections_by_scenario is None

    # Physical ordering on STOP: low slope retains highest intercept g0 -> lowest fee ratio
    stop_card = next(a for a in snap.q3_actions.actions if a.action_type == "STOP")
    assert stop_card.feasible and stop_card.projections_by_scenario is not None
    assert (
        _fr_val(stop_card.projections_by_scenario["lo"].fee_ratio_p50)
        <= _fr_val(stop_card.projections_by_scenario["mid"].fee_ratio_p50)
        <= _fr_val(stop_card.projections_by_scenario["hi"].fee_ratio_p50)
    )

    # Physical ordering on SCALE (when feasible): high slope gains more GMV -> lowest fee ratio
    scale_card = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    if scale_card.feasible and scale_card.projections_by_scenario is not None:
        assert (
            _fr_val(scale_card.projections_by_scenario["hi"].fee_ratio_p50)
            <= _fr_val(scale_card.projections_by_scenario["mid"].fee_ratio_p50)
            <= _fr_val(scale_card.projections_by_scenario["lo"].fee_ratio_p50)
        )


def test_action_projections_by_scenario_scale_feasible_ordering():
    # Higher quota & generous target_fee_ratio ensures SCALE is feasible
    table = _make_l1_table(n_days=20, slope=6.0, g0=250.0)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 20),
        policy=StorePolicyConfig(
            store_id="S_L1_SCALE",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.20,
            monthly_budget_quota=4000.0,
            target_gmv_ref=10000.0,
        ),
    )
    snap = evaluate(table, req)
    scale_card = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert scale_card.feasible is True
    assert scale_card.recommended_rem_spend is not None
    assert scale_card.projections_by_scenario is not None
    eff = snap.q3_actions.effective_scenario
    assert eff is not None
    assert scale_card.projections_by_scenario[eff].fee_ratio_p50 == scale_card.fee_ratio_p50
    assert scale_card.projections_by_scenario[eff].p_hit == scale_card.p_hit
    assert (
        _fr_val(scale_card.projections_by_scenario["hi"].fee_ratio_p50)
        <= _fr_val(scale_card.projections_by_scenario["mid"].fee_ratio_p50)
        <= _fr_val(scale_card.projections_by_scenario["lo"].fee_ratio_p50)
    )


def test_action_projections_by_scenario_l0_deterministic():
    rows = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=100.0, spend_ad=20.0)
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="S_L0_PROJ", local_currency="USD", ad_currency="USD", rows=rows)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 5),
        policy=StorePolicyConfig(
            store_id="S_L0_PROJ",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.10,
            monthly_budget_quota=500.0,
        ),
        overrides=ScenarioOverrides(
            l0_manual_scenarios=[
                L0ScenarioPoint(g0=100.0, m=0.5),
                L0ScenarioPoint(g0=120.0, m=1.0),
                L0ScenarioPoint(g0=150.0, m=2.0),
            ],
            l0_reference_daily_spend=10.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L0"
    assert snap.meta.is_deterministic_l0 is True
    eff = snap.q3_actions.effective_scenario
    assert eff is not None

    feasible_cards = [c for c in snap.q3_actions.actions if c.feasible]
    assert len(feasible_cards) > 0
    for card in snap.q3_actions.actions:
        if card.feasible and card.recommended_rem_spend is not None:
            proj = card.projections_by_scenario
            assert proj is not None
            assert set(proj.keys()) == {"lo", "mid", "hi"}
            for k in ("lo", "mid", "hi"):
                f = proj[k]
                assert f.fee_ratio_p10 is None
                assert f.fee_ratio_p50 is None
                assert f.fee_ratio_p90 is None
                assert f.p_hit is None
                assert f.deterministic_fee_ratio is not None
            assert proj[eff].deterministic_fee_ratio == card.deterministic_fee_ratio
        else:
            assert card.projections_by_scenario is None

    # Verify ordering matches deterministic manual scenarios on STOP (higher g0 -> lower fee ratio)
    stop_card = next(a for a in snap.q3_actions.actions if a.action_type == "STOP")
    assert stop_card.feasible and stop_card.projections_by_scenario is not None
    assert (
        _fr_val(stop_card.projections_by_scenario["hi"].deterministic_fee_ratio)
        < _fr_val(stop_card.projections_by_scenario["mid"].deterministic_fee_ratio)
        < _fr_val(stop_card.projections_by_scenario["lo"].deterministic_fee_ratio)
    )


def test_action_projections_by_scenario_scaling_invariance():
    c = 3.7
    table = _make_l1_table(n_days=20, slope=6.0, g0=250.0)
    scaled_table = _scale_table(table, c)

    req_base = EvaluateRequest(
        decision_date=date(2025, 12, 20),
        policy=StorePolicyConfig(
            store_id="S_INV",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.20,
            monthly_budget_quota=4000.0,
            target_gmv_ref=10000.0,
        ),
    )
    req_scaled = EvaluateRequest(
        decision_date=date(2025, 12, 20),
        policy=StorePolicyConfig(
            store_id="S_INV",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.20,
            monthly_budget_quota=4000.0 * c,
            target_gmv_ref=10000.0 * c,
        ),
    )
    snap_base = evaluate(table, req_base)
    snap_scaled = evaluate(scaled_table, req_scaled)

    for a_b, a_s in zip(snap_base.q3_actions.actions, snap_scaled.q3_actions.actions):
        assert a_b.action_type == a_s.action_type
        assert a_b.feasible == a_s.feasible
        if a_b.feasible:
            assert a_b.projections_by_scenario is not None
            assert a_s.projections_by_scenario is not None
            for k in ("lo", "mid", "hi"):
                fb = a_b.projections_by_scenario[k]
                fs = a_s.projections_by_scenario[k]
                for field in ("fee_ratio_p10", "fee_ratio_p50", "fee_ratio_p90", "p_hit"):
                    vb = getattr(fb, field)
                    vs = getattr(fs, field)
                    if isinstance(vb, str) or vb is None:
                        assert vs == vb
                    else:
                        assert vs == pytest.approx(vb, rel=1e-9, abs=1e-9)
        else:
            assert a_b.projections_by_scenario is None
            assert a_s.projections_by_scenario is None
