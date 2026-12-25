"""
Mathematical invariants, single-source-of-truth (SSOT), and numerical stability tests.

Directly enforces MATH_SPEC.md (v1.5) §1, §3, §4.2, §4.3, §5, §6
and ARCHITECTURE.md (v2.0) §3.2, §6.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.adapters.anonymizer import anonymize_policy, anonymize_table
from src.engine.accounting import solve_master_inequality
from src.engine.estimator import evaluate_mbb_p_hit_curve
from src.engine.solver import evaluate
from src.schemas.data_contract import (
    CanonicalDailyRow,
    L0ScenarioPoint,
    RawCanonicalTable,
)
from tests.conftest import (
    assert_no_nan_in_payload,
    convert_table_currency,
    get_action_card,
    make_default_policy,
    make_request,
    make_synthetic_bilateral_month,
    make_synthetic_l2_history,
)


# ---------------------------------------------------------------------------
# 1. Exact Proportional Scale Invariance (Anonymization Invariance)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scale_c", [0.01, 3.7, 1000.0])
@pytest.mark.parametrize("tier_mode", ["L0", "L1", "L2"])
def test_proportional_scale_invariance(scale_c: float, tier_mode: str) -> None:
    """
    Scaling all monetary columns and monetary policy configs by c > 0 MUST leave:
    - All ratios, probabilities, verdicts, regimes, friction flags strictly invariant (< 1e-9).
    - All monetary outputs scaled by exact factor c (rel err < 1e-9).
    """
    if tier_mode == "L2":
        base_table = make_synthetic_l2_history(seed=101)
        decision_dt = date(2025, 12, 20)
        l0_scenarios = None
    elif tier_mode == "L1":
        base_table = make_synthetic_bilateral_month(seed=102)
        decision_dt = date(2025, 12, 20)
        l0_scenarios = None
    else:
        # L0 triggered by < 7 non-promo days (decision_date = Dec 5)
        base_table = make_synthetic_bilateral_month(seed=103, promo_days=())
        decision_dt = date(2025, 12, 5)
        l0_scenarios = [
            L0ScenarioPoint(g0=400.0, m=5.0),
            L0ScenarioPoint(g0=500.0, m=6.5),
            L0ScenarioPoint(g0=600.0, m=8.0),
        ]

    base_policy = make_default_policy(
        store_id="Orig_Store",
        local_currency="VND",
        ad_currency="USD",
        target_fee_ratio=0.10,
        target_gmv_ref=48000.0,
        monthly_budget_quota=4600.0,
    )
    base_req = make_request(decision_dt, base_policy, l0_manual_scenarios=l0_scenarios)
    base_snap = evaluate(base_table, base_req)
    assert base_snap.meta.capability_tier == tier_mode

    scaled_table = anonymize_table(base_table, scale_factor=scale_c, store_alias="Anon_Store")
    scaled_policy = anonymize_policy(base_policy, scale_factor=scale_c, store_alias="Anon_Store")
    scaled_l0 = (
        [L0ScenarioPoint(g0=p.g0 * scale_c, m=p.m) for p in l0_scenarios]
        if l0_scenarios is not None
        else None
    )
    scaled_req = make_request(decision_dt, scaled_policy, l0_manual_scenarios=scaled_l0)
    scaled_snap = evaluate(scaled_table, scaled_req)

    assert_no_nan_in_payload(scaled_snap.model_dump())

    # Exact discrete invariants
    assert scaled_snap.meta.capability_tier == base_snap.meta.capability_tier
    assert scaled_snap.meta.is_deterministic_l0 == base_snap.meta.is_deterministic_l0
    assert scaled_snap.meta.fx_calibration.rate_local_per_ad == pytest.approx(
        base_snap.meta.fx_calibration.rate_local_per_ad, rel=1e-9, abs=1e-9
    )
    assert scaled_snap.q2_feasibility.verdict == base_snap.q2_feasibility.verdict
    assert scaled_snap.q2_feasibility.reason_code == base_snap.q2_feasibility.reason_code
    assert (
        scaled_snap.q2_feasibility.master_regime_by_scenario
        == base_snap.q2_feasibility.master_regime_by_scenario
    )
    assert scaled_snap.q3_actions.status_quo_feasible == base_snap.q3_actions.status_quo_feasible
    assert scaled_snap.q4_pivot.triggered == base_snap.q4_pivot.triggered
    assert scaled_snap.q4_pivot.blocked_reason == base_snap.q4_pivot.blocked_reason

    # Ratio invariants (< 1e-9)
    assert scaled_snap.q1_status.obs_fee_ratio == pytest.approx(
        base_snap.q1_status.obs_fee_ratio, abs=1e-9
    )
    assert scaled_snap.q1_status.obs_plat_roi == pytest.approx(
        base_snap.q1_status.obs_plat_roi, abs=1e-9
    )
    assert scaled_snap.q1_status.obs_kappa == pytest.approx(
        base_snap.q1_status.obs_kappa, abs=1e-9
    )
    assert scaled_snap.audit_trace.promo_multiplier_used == pytest.approx(
        base_snap.audit_trace.promo_multiplier_used, abs=1e-9
    )

    if not base_snap.meta.is_deterministic_l0:
        assert scaled_snap.q1_status.status_quo.fee_ratio_p50 == pytest.approx(
            base_snap.q1_status.status_quo.fee_ratio_p50, abs=1e-9
        )
        assert scaled_snap.q1_status.status_quo.p_hit == pytest.approx(
            base_snap.q1_status.status_quo.p_hit, abs=1e-9
        )
        assert scaled_snap.q2_feasibility.p_hit_soft_base == pytest.approx(
            base_snap.q2_feasibility.p_hit_soft_base, abs=1e-9
        )
        for k in ("lo", "mid", "hi"):
            assert scaled_snap.q2_feasibility.p_hit_all_by_scenario[k] == pytest.approx(
                base_snap.q2_feasibility.p_hit_all_by_scenario[k], abs=1e-9
            )
        assert scaled_snap.audit_trace.wls_slope_raw == pytest.approx(
            base_snap.audit_trace.wls_slope_raw, abs=1e-9
        )

    # Monetary quantities scale strictly by c
    assert scaled_snap.q1_status.obs_spend == pytest.approx(
        base_snap.q1_status.obs_spend * scale_c, rel=1e-9
    )
    assert scaled_snap.q1_status.obs_gmv == pytest.approx(
        base_snap.q1_status.obs_gmv * scale_c, rel=1e-9
    )
    assert scaled_snap.q1_status.status_quo.rem_spend_plan == pytest.approx(
        base_snap.q1_status.status_quo.rem_spend_plan * scale_c, rel=1e-9
    )

    for action_type in ("STOP", "THROTTLE", "SCALE"):
        b_card = get_action_card(base_snap, action_type)
        s_card = get_action_card(scaled_snap, action_type)
        assert s_card.feasible == b_card.feasible
        assert s_card.friction_flags == b_card.friction_flags
        if b_card.recommended_rem_spend is not None:
            assert s_card.recommended_rem_spend == pytest.approx(
                b_card.recommended_rem_spend * scale_c, rel=1e-9, abs=1e-9
            )
        if b_card.req_plat_roi is not None:
            assert s_card.req_plat_roi == pytest.approx(b_card.req_plat_roi, abs=1e-9)


# ---------------------------------------------------------------------------
# 2. Multi-Currency Equivalence (VND / THB / IDR / USD)
# ---------------------------------------------------------------------------


def test_multi_currency_equivalence() -> None:
    """
    Identical underlying USD economics expressed in VND (26,350), THB (34.5),
    IDR (16,200), and USD (1.0) MUST yield identical USD-denominated snapshots.
    """
    base_fx = 26350.0
    vnd_table = make_synthetic_bilateral_month(
        local_currency="VND", ad_currency="USD", fx_rate=base_fx, seed=202
    )
    decision_dt = date(2025, 12, 20)

    currencies = [
        ("VND", 26350.0),
        ("THB", 34.5),
        ("IDR", 16200.0),
        ("USD", 1.0),
    ]
    snapshots = {}
    for curr, fx in currencies:
        tbl = convert_table_currency(
            vnd_table, new_local_currency=curr, new_fx_rate=fx, old_fx_rate=base_fx
        )
        pol = make_default_policy(
            local_currency=curr,
            ad_currency="USD",
            target_fee_ratio=0.10,
            monthly_budget_quota=4500.0,
            target_gmv_ref=48000.0,
        )
        snapshots[curr] = evaluate(tbl, make_request(decision_dt, pol))

    ref = snapshots["USD"]
    assert ref.meta.fx_calibration.rate_local_per_ad == pytest.approx(1.0, abs=1e-12)
    assert ref.meta.fx_calibration.method == "SAME_CURRENCY"

    for curr, fx in currencies:
        snap = snapshots[curr]
        assert snap.meta.fx_calibration.rate_local_per_ad == pytest.approx(fx, rel=1e-5)
        assert snap.meta.capability_tier == ref.meta.capability_tier
        assert snap.q2_feasibility.verdict == ref.q2_feasibility.verdict
        assert snap.q1_status.obs_gmv == pytest.approx(ref.q1_status.obs_gmv, rel=1e-5)
        assert snap.q1_status.obs_fee_ratio == pytest.approx(ref.q1_status.obs_fee_ratio, abs=1e-6)
        assert snap.q1_status.status_quo.p_hit == pytest.approx(
            ref.q1_status.status_quo.p_hit, abs=1e-6
        )
        assert snap.q2_feasibility.p_hit_soft_base == pytest.approx(
            ref.q2_feasibility.p_hit_soft_base, abs=1e-6
        )
        assert snap.audit_trace.wls_slope_clipped == pytest.approx(
            ref.audit_trace.wls_slope_clipped, rel=1e-5
        )
        assert snap.audit_trace.promo_multiplier_used == pytest.approx(
            ref.audit_trace.promo_multiplier_used, rel=1e-5
        )


# ---------------------------------------------------------------------------
# 3. Promo-Day Centroid Strict Anchoring (MATH_SPEC.md §4.2)
# ---------------------------------------------------------------------------


def test_promo_day_centroid_anchoring_and_directional_ordering() -> None:
    """
    When remaining window contains promo days (psi_promo != 1.0):
    1) At status-quo spend S_rem = S_rem^sq, all 3 slope scenarios (lo/mid/hi)
       MUST yield identical P_hit (strictly anchored at G_bar_w * psi_t).
    2) Below status-quo spend (S < S_rem^sq), low-slope ('lo', higher organic)
       has P_hit(lo) >= P_hit(mid) >= P_hit(hi).
    3) Above status-quo spend (S > S_rem^sq), high-slope ('hi', higher marginal ROI)
       has P_hit(hi) >= P_hit(mid) >= P_hit(lo).
    """
    # Include promo days both in historical window (8..12) and remaining window (25..27)
    table = make_synthetic_bilateral_month(
        promo_days=(8, 9, 10, 11, 12, 25, 26, 27),
        promo_lift=1.35,
        noise_std_rel=0.04,
        seed=303,
    )
    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=6000.0)
    req = make_request(date(2025, 12, 20), policy)
    snap = evaluate(table, req)

    assert snap.meta.capability_tier == "L1"
    assert abs(snap.audit_trace.promo_multiplier_used - 1.0) > 0.05

    s_sq = snap.q1_status.status_quo.rem_spend_plan
    assert s_sq > 0.0
    spend_grid = [0.0, 0.25 * s_sq, 0.5 * s_sq, s_sq, 1.5 * s_sq, 2.5 * s_sq]
    curves = evaluate_mbb_p_hit_curve(table, req, spend_grid)

    # Index 3 is exact S_rem^sq: strict anchoring across lo / mid / hi
    idx_sq = 3
    assert curves["lo"][idx_sq] == pytest.approx(curves["mid"][idx_sq], abs=1e-12)
    assert curves["hi"][idx_sq] == pytest.approx(curves["mid"][idx_sq], abs=1e-12)
    assert curves["mid"][idx_sq] == pytest.approx(snap.q1_status.status_quo.p_hit, abs=1e-12)

    # Below S_rem^sq: lo >= mid >= hi
    for idx in (0, 1, 2):
        assert curves["lo"][idx] >= curves["mid"][idx] - 1e-12
        assert curves["mid"][idx] >= curves["hi"][idx] - 1e-12

    # Above S_rem^sq: hi >= mid >= lo
    for idx in (4, 5):
        assert curves["hi"][idx] >= curves["mid"][idx] - 1e-12
        assert curves["mid"][idx] >= curves["lo"][idx] - 1e-12


# ---------------------------------------------------------------------------
# 4. Weighted Centered MBB Zero Mean & Global Monotonicity (MATH_SPEC.md §4.3)
# ---------------------------------------------------------------------------


def test_weighted_centered_mbb_zero_mean_and_global_monotonicity() -> None:
    """
    1) Weighted block-resampling residual mean after centering MUST satisfy |E_MBB[r_tilde]| < 1e-12.
    2) For every scenario k in {lo, mid, hi}, P_hit(S_rem; k) MUST be globally monotone
       (either non-increasing or non-decreasing) across [0, S_cap].
    """
    table = make_synthetic_bilateral_month(noise_std_rel=0.12, seed=404)
    policy = make_default_policy(
        target_fee_ratio=0.10,
        monthly_budget_quota=8000.0,
        remaining_approved_cap=6000.0,
    )
    req = make_request(date(2025, 12, 20), policy)
    snap = evaluate(table, req)

    assert snap.audit_trace.mbb_weighting == "DECAY_BLOCK_WEIGHTED_CENTERED"
    assert abs(snap.audit_trace.mbb_residual_mean_after_centering) < 1e-12
    assert snap.audit_trace.bootstrap_B == 2000
    assert snap.audit_trace.block_length_L >= 2

    spend_grid = [0.0, 1e-6] + [float(x) for x in np.linspace(10.0, 6000.0, 60)]
    curves = evaluate_mbb_p_hit_curve(table, req, spend_grid)

    for k in ("lo", "mid", "hi"):
        vals = curves[k]
        assert all(0.0 <= v <= 1.0 for v in vals)
        non_decreasing = all(vals[i] <= vals[i + 1] + 1e-12 for i in range(len(vals) - 1))
        non_increasing = all(vals[i] >= vals[i + 1] - 1e-12 for i in range(len(vals) - 1))
        assert non_decreasing or non_increasing, (
            f"P_hit curve for scenario '{k}' violated global monotonicity: {vals[:10]}"
        )


# ---------------------------------------------------------------------------
# 5. Master Inequality 4 Regimes & Zero-Denominator Exclusion (MATH_SPEC.md §3.2)
# ---------------------------------------------------------------------------


def test_master_inequality_all_four_regimes_and_zero_denominator() -> None:
    """Directly verify Domains A, B, C1, C2 and the zero-denominator S_rem=0 exclusion rule."""
    # Domain A: Delta_0 >= 0, m_bar < 1/rho*  (rho*=0.10 -> 1/rho*=10)
    res_a = solve_master_inequality(
        obs_spend=1000.0,
        obs_gmv=10000.0,
        g_org_rem=2000.0,
        m_bar=5.0,
        target_fee_ratio=0.10,
        search_cap=1000.0,
    )
    assert res_a.regime == "A"
    assert res_a.delta0 == pytest.approx(200.0)
    # S_rem^max = 200 / (1 - 0.5) = 400
    assert res_a.feasible_interval == pytest.approx((0.0, 400.0))
    assert res_a.exclude_zero is False

    # Domain B: Delta_0 >= 0, m_bar >= 1/rho*
    res_b = solve_master_inequality(
        obs_spend=1000.0,
        obs_gmv=10000.0,
        g_org_rem=1000.0,
        m_bar=12.0,
        target_fee_ratio=0.10,
        search_cap=800.0,
    )
    assert res_b.regime == "B"
    assert res_b.feasible_interval == pytest.approx((0.0, 800.0))

    # Domain C1 feasible: Delta_0 < 0, m_bar > 1/rho*, S_rem^min <= S_cap
    res_c1 = solve_master_inequality(
        obs_spend=1200.0,
        obs_gmv=10000.0,
        g_org_rem=500.0,
        m_bar=12.0,
        target_fee_ratio=0.10,
        search_cap=1000.0,
    )
    assert res_c1.regime == "C1"
    # Delta_0 = 1050 - 1200 = -150; S_rem^min = 150 / (1.2 - 1) = 750
    assert res_c1.feasible_interval == pytest.approx((750.0, 1000.0))

    # Domain C1 exceeding S_cap -> empty
    res_c1_empty = solve_master_inequality(
        obs_spend=1200.0,
        obs_gmv=10000.0,
        g_org_rem=500.0,
        m_bar=12.0,
        target_fee_ratio=0.10,
        search_cap=500.0,
    )
    assert res_c1_empty.regime == "C1"
    assert res_c1_empty.feasible_interval is None

    # Domain C2: Delta_0 < 0, m_bar <= 1/rho* -> strictly empty
    res_c2 = solve_master_inequality(
        obs_spend=1200.0,
        obs_gmv=10000.0,
        g_org_rem=500.0,
        m_bar=10.0,
        target_fee_ratio=0.10,
        search_cap=5000.0,
    )
    assert res_c2.regime == "C2"
    assert res_c2.feasible_interval is None

    # Zero-denominator rule: G_obs + G_org_rem == 0 excludes S_rem = 0
    res_zero_m0 = solve_master_inequality(
        obs_spend=0.0,
        obs_gmv=0.0,
        g_org_rem=0.0,
        m_bar=0.0,
        target_fee_ratio=0.10,
        search_cap=500.0,
    )
    assert res_zero_m0.exclude_zero is True
    assert res_zero_m0.feasible_interval is None

    res_zero_m_pos = solve_master_inequality(
        obs_spend=0.0,
        obs_gmv=0.0,
        g_org_rem=0.0,
        m_bar=15.0,
        target_fee_ratio=0.10,
        search_cap=500.0,
    )
    assert res_zero_m_pos.exclude_zero is True
    assert res_zero_m_pos.feasible_interval == pytest.approx((0.0, 500.0))


# ---------------------------------------------------------------------------
# 6. Zero Total GMV Safety & Layer 1 / Layer 2 Consistency (MATH_SPEC.md R3)
# ---------------------------------------------------------------------------


def test_zero_total_gmv_no_nan_and_layer1_layer2_consistency() -> None:
    """
    When G_obs + G_rem == 0:
    - No ZeroDivisionError and no NaN anywhere in DecisionSnapshot.
    - 0/0 yields fee_ratio = None; (>0)/0 yields 'INF'; both are strictly NOT hitting target.
    - When G_obs=0, S_obs=0, g0=0, m >= 1/rho*, S_rem=0 is excluded (STOP infeasible)
      while S_rem > 0 is feasible.
    """
    # Build 5-day zero-GMV table (routes to L0)
    rows_zero_zero = [
        CanonicalDailyRow(
            date=date(2025, 12, d),
            gmv_local=0.0,
            gr_local=0.0,
            refund_local=0.0,
            spend_ad=0.0,
            ad_gr_ad=0.0,
            attr_share=0.0,
            is_promo=0,
        )
        for d in range(1, 6)
    ]
    tbl_00 = RawCanonicalTable(
        store_id="Zero_Store", local_currency="USD", ad_currency="USD", rows=rows_zero_zero
    )
    pol = make_default_policy(
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.10,
        monthly_budget_quota=500.0,
    )

    # Case A: 0/0 with g0=0, m=0 -> INFEASIBLE, STOP infeasible, obs_fee_ratio is None
    req_a = make_request(
        date(2025, 12, 5),
        pol,
        l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
        l0_reference_daily_spend=0.0,
    )
    snap_a = evaluate(tbl_00, req_a)
    assert_no_nan_in_payload(snap_a.model_dump())
    assert snap_a.q1_status.obs_fee_ratio is None
    assert snap_a.q2_feasibility.verdict == "INFEASIBLE"
    assert get_action_card(snap_a, "STOP").feasible is False

    # Case B: (>0)/0 with S_obs > 0, G_obs = 0, g0 = 0, m = 0 -> 'INF', INFEASIBLE
    rows_pos_spend = [
        CanonicalDailyRow(
            date=date(2025, 12, d),
            gmv_local=0.0,
            gr_local=0.0,
            refund_local=0.0,
            spend_ad=20.0,
            ad_gr_ad=0.0,
            attr_share=0.0,
            is_promo=0,
        )
        for d in range(1, 6)
    ]
    tbl_pos = RawCanonicalTable(
        store_id="Zero_GMV_Pos_Spend", local_currency="USD", ad_currency="USD", rows=rows_pos_spend
    )
    req_b = make_request(
        date(2025, 12, 5),
        pol,
        l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
    )
    snap_b = evaluate(tbl_pos, req_b)
    assert_no_nan_in_payload(snap_b.model_dump())
    assert snap_b.q1_status.obs_fee_ratio is None
    assert snap_b.q2_feasibility.verdict == "INFEASIBLE"
    sq_range = snap_b.q1_status.status_quo.deterministic_fee_ratio_range
    assert sq_range is not None and all(v == "INF" for v in sq_range)

    # Case C: G_obs=0, S_obs=0, g0=0, m=15.0 >= 1/0.10 -> STOP is INFEASIBLE (S=0 excluded),
    # positive spend (SCALE) IS feasible!
    req_c = make_request(
        date(2025, 12, 5),
        pol,
        l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=15.0)],
        l0_reference_daily_spend=0.0,
    )
    snap_c = evaluate(tbl_00, req_c)
    assert_no_nan_in_payload(snap_c.model_dump())
    assert snap_c.q2_feasibility.verdict == "FEASIBLE"
    assert get_action_card(snap_c, "STOP").feasible is False
    assert get_action_card(snap_c, "SCALE").feasible is True


# ---------------------------------------------------------------------------
# 7. Q2 MECE & Q2-Q3 Non-Empty Consistency + SSOT Cross-Section Checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("target_rho", [0.02, 0.06, 0.08, 0.10, 0.12, 0.25])
def test_q2_mece_and_q2_q3_nonempty_consistency(target_rho: float) -> None:
    """
    Across extreme to lax targets:
    - Q2 verdict is strictly in {FEASIBLE, BORDERLINE, INFEASIBLE}.
    - If FEASIBLE or BORDERLINE -> at least one of {STOP, THROTTLE, SCALE, status_quo} is feasible.
    - If INFEASIBLE -> ALL actions are infeasible AND Q4 is triggered.
    - STOP and THROTTLE NEVER expose req_plat_roi (must be None).
    - Every feasible card's recommended_rem_spend lies within [lo, hi] and matches daily_spend_avg * H.
    """
    table = make_synthetic_bilateral_month(seed=505)
    policy = make_default_policy(
        target_fee_ratio=target_rho,
        monthly_budget_quota=5000.0,
        target_gmv_ref=50000.0,
    )
    snap = evaluate(table, make_request(date(2025, 12, 20), policy))
    assert_no_nan_in_payload(snap.model_dump())

    verdict = snap.q2_feasibility.verdict
    assert verdict in {"FEASIBLE", "BORDERLINE", "INFEASIBLE"}
    assert snap.q1_status.target_fee_ratio == pytest.approx(target_rho)

    stop_c = get_action_card(snap, "STOP")
    throt_c = get_action_card(snap, "THROTTLE")
    scale_c = get_action_card(snap, "SCALE")

    # Low-spend segment NEVER carries platform ROI requirement
    assert stop_c.req_plat_roi is None
    assert throt_c.req_plat_roi is None

    any_action_ok = (
        stop_c.feasible
        or throt_c.feasible
        or scale_c.feasible
        or snap.q3_actions.status_quo_feasible
    )
    if verdict in {"FEASIBLE", "BORDERLINE"}:
        assert any_action_ok, f"Verdict {verdict} must produce at least one feasible Q3 action"
        assert snap.q4_pivot.triggered is False
    else:
        assert not any_action_ok, "INFEASIBLE verdict must have zero feasible Q3 actions"
        assert snap.q4_pivot.triggered is True

    h = snap.meta.remaining_days
    s_sq = snap.q1_status.status_quo.rem_spend_plan
    for card in (stop_c, throt_c, scale_c):
        if card.feasible:
            assert card.rem_spend_lo is not None and card.rem_spend_hi is not None
            assert card.recommended_rem_spend is not None
            assert card.rem_spend_lo - 1e-9 <= card.recommended_rem_spend <= card.rem_spend_hi + 1e-9
            assert card.daily_spend_avg == pytest.approx(card.recommended_rem_spend / h, rel=1e-9, abs=1e-9)
    if throt_c.feasible:
        assert throt_c.recommended_rem_spend < s_sq + 1e-9
        assert "LOW_SPEND_NO_ROI_GUARDRAIL" in throt_c.friction_flags
    if scale_c.feasible:
        assert scale_c.recommended_rem_spend > s_sq - 1e-9
        assert scale_c.req_plat_roi is not None and scale_c.req_plat_roi >= 0.0

    # Q4 allocation sum == approved_budget_cap when unblocked
    if snap.q4_pivot.blocked_reason is None:
        alloc_sum = sum(item.spend for item in snap.q4_pivot.daily_allocation_plan)
        assert len(snap.q4_pivot.daily_allocation_plan) == h
        assert alloc_sum == pytest.approx(snap.q4_pivot.approved_budget_cap, rel=1e-6, abs=1e-6)
        assert snap.q4_pivot.primary_scenario == "mid"
        assert set(snap.q4_pivot.projections_by_scenario.keys()) == {"lo", "mid", "hi"}


# ---------------------------------------------------------------------------
# 8. Strong-Organic Store Scale Guardrail Non-False-Kill (MATH_SPEC.md §3.3, D7)
# ---------------------------------------------------------------------------


def test_strong_organic_store_guardrail_does_not_false_kill() -> None:
    """
    A strong-organic store has observed high-spend platform ROI = 25.0 > platform_roi_cap = 20.0.
    MATH_SPEC §3.3 sets ROI_guard = max(20.0, 25.0) = 25.0.
    1) A scaling plan needing req_plat_roi in (20.0, 25.0] MUST NOT be falsely killed.
    2) A scaling plan needing req_plat_roi > 25.0 MUST be blocked by the guardrail.
    """
    # 20-day observed history:
    # Days 1..10: S=100, Y=1800, G=2250 (kappa=1.25, ROI_plat=18.0)
    # Days 11..20 (high spend >= S_ref=110): S=120, Y=3000, G=3750 (kappa=1.25, ROI_plat=25.0)
    # Totals: S_obs=2200, G_obs=60000
    rows: list[CanonicalDailyRow] = []
    for d in range(1, 31):
        if d <= 10:
            s, y, g = 100.0, 1800.0, 2250.0
        else:
            s, y, g = 120.0, 3000.0, 3750.0
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 11, d),
                gmv_local=g,
                gr_local=g / 0.90,
                refund_local=0.0,
                spend_ad=s,
                ad_gr_ad=y,
                attr_share=0.72,  # 0.90 / 0.72 = 1.25 == kappa
                is_promo=0,
            )
        )
    # Force L0 via decision_date=Nov 20 with identical daily spend? No, use explicit L0 with
    # Nov 1..10 vs Nov 11..20 having only 2 values or test directly in L0 by making first 14 days
    # promo so N_pair^np < 7 (exact deterministic L0 test with zero MBB noise!).
    for i in range(14):
        rows[i] = rows[i].model_copy(update={"is_promo": 1})

    table = RawCanonicalTable(
        store_id="Strong_Organic_Store", local_currency="USD", ad_currency="USD", rows=rows
    )

    # Case 1: target_fee_ratio = 0.035 -> Delta_0 = 2100 - 2200 = -100 < 0
    # L0 scenario g0=0, m=30.0 -> S_rem^min = 2000, S_cap = 3000, S_rem^sq = 1100
    # Over [2000, 3000], req_plat_roi in [23.62, 24.0] -> strictly in (20.0, 25.0]!
    pol_pass = make_default_policy(
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.035,
        monthly_budget_quota=5200.0,  # B_rem^soft = 3000
        platform_roi_cap=20.0,
    )
    req_pass = make_request(
        date(2025, 11, 20),
        pol_pass,
        l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=30.0)],
        l0_reference_daily_spend=110.0,
    )
    snap_pass = evaluate(table, req_pass)

    assert snap_pass.meta.is_deterministic_l0 is True
    assert snap_pass.q2_feasibility.guardrail.high_spend_plat_roi == pytest.approx(25.0, rel=1e-6)
    assert snap_pass.q2_feasibility.guardrail.roi_guard_cap == pytest.approx(25.0, rel=1e-6)
    assert snap_pass.q2_feasibility.verdict == "FEASIBLE"
    scale_card = get_action_card(snap_pass, "SCALE")
    assert scale_card.feasible is True
    assert 20.0 < scale_card.req_plat_roi <= 25.0

    # Case 2: Tighten target_fee_ratio = 0.030 -> 1 / (0.030 * 1.25) = 26.67 > 25.0
    # Even with m = 40.0 (algebraically feasible), req_plat_roi > 25.0 everywhere -> MUST be blocked!
    pol_block = make_default_policy(
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.030,
        monthly_budget_quota=5200.0,
        platform_roi_cap=20.0,
    )
    req_block = make_request(
        date(2025, 11, 20),
        pol_block,
        l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=40.0)],
        l0_reference_daily_spend=110.0,
    )
    snap_block = evaluate(table, req_block)
    assert snap_block.q2_feasibility.verdict == "INFEASIBLE"
    assert get_action_card(snap_block, "SCALE").feasible is False


# ---------------------------------------------------------------------------
# 9. Deterministic Reproducibility & Q3/Q4 Friction / Allocation Checks
# ---------------------------------------------------------------------------


def test_deterministic_reproducibility_and_q3_q4_semantics() -> None:
    """
    1) Repeated evaluate() calls return bit-for-bit identical DecisionSnapshot.
    2) STOP card sets COLD_START_RISK_GT_5D iff remaining_days > 5.
    3) Q4 daily allocation weights strictly follow psi_t (promo days receive higher spend).
    """
    table = make_synthetic_bilateral_month(
        promo_days=(8, 9, 10, 11, 12, 24, 25),
        promo_lift=1.40,
        seed=606,
    )
    policy = make_default_policy(
        target_fee_ratio=0.12,
        monthly_budget_quota=5000.0,
        target_gmv_ref=50000.0,
    )
    req_h11 = make_request(date(2025, 12, 20), policy)  # H = 11 > 5
    snap1 = evaluate(table, req_h11)
    snap2 = evaluate(table, req_h11)
    assert snap1.model_dump() == snap2.model_dump()

    stop_h11 = get_action_card(snap1, "STOP")
    if stop_h11.feasible:
        assert "COLD_START_RISK_GT_5D" in stop_h11.friction_flags

    # H = 4 <= 5: COLD_START_RISK_GT_5D must NOT be present
    req_h4 = make_request(date(2025, 12, 27), policy)
    snap_h4 = evaluate(table, req_h4)
    stop_h4 = get_action_card(snap_h4, "STOP")
    assert "COLD_START_RISK_GT_5D" not in stop_h4.friction_flags

    # Q4 allocation on H=11 (Dec 21..31) has promo days Dec 24, 25 -> strictly larger spend
    alloc = {item.date: item for item in snap1.q4_pivot.daily_allocation_plan}
    assert alloc[date(2025, 12, 24)].psi > alloc[date(2025, 12, 21)].psi
    assert alloc[date(2025, 12, 24)].spend > alloc[date(2025, 12, 21)].spend
    total_psi = sum(item.psi for item in snap1.q4_pivot.daily_allocation_plan)
    for item in snap1.q4_pivot.daily_allocation_plan:
        expected_spend = snap1.q4_pivot.approved_budget_cap * (item.psi / total_psi)
        assert item.spend == pytest.approx(expected_spend, rel=1e-6, abs=1e-6)
