"""
Frozen black-box referee suite: mathematical invariants & SSOT consistency.

Depends ONLY on `src/schemas/` and frozen external ports (`anonymizer`, `solver.evaluate`).
Aligned with DEV_TEST_PROTOCOL.md (v1.0) & MATH_SPEC.md (v1.5).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.adapters.anonymizer import anonymize_policy, anonymize_table
from src.engine.solver import evaluate
from src.schemas import (
    CanonicalDailyRow,
    InvalidDecisionDateError,
    L0ScenarioPoint,
    RawCanonicalTable,
)
from tests.conftest import (
    assert_finite_json_payload,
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
    - Dimensionless policy ratio `monthly_budget_quota_ratio` unscaled by `anonymize_policy`.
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
        monthly_budget_quota_ratio=0.10,
    )
    base_snap = evaluate(base_table, make_request(decision_dt, base_policy, l0_manual_scenarios=l0_scenarios))
    assert base_snap.meta.capability_tier == tier_mode

    scaled_table = anonymize_table(base_table, scale_factor=scale_c, store_alias="Anon_Store")
    scaled_policy = anonymize_policy(base_policy, scale_factor=scale_c, store_alias="Anon_Store")
    assert scaled_policy.monthly_budget_quota_ratio == pytest.approx(0.10, abs=1e-12)

    scaled_l0 = (
        [L0ScenarioPoint(g0=p.g0 * scale_c, m=p.m) for p in l0_scenarios]
        if l0_scenarios is not None
        else None
    )
    scaled_snap = evaluate(scaled_table, make_request(decision_dt, scaled_policy, l0_manual_scenarios=scaled_l0))
    assert_finite_json_payload(scaled_snap.model_dump(mode="json"))

    assert scaled_snap.meta.capability_tier == base_snap.meta.capability_tier
    assert scaled_snap.meta.is_deterministic_l0 == base_snap.meta.is_deterministic_l0
    assert scaled_snap.meta.fx_calibration.rate_local_per_ad == pytest.approx(
        base_snap.meta.fx_calibration.rate_local_per_ad, rel=1e-9, abs=1e-9
    )
    assert scaled_snap.q2_feasibility.verdict == base_snap.q2_feasibility.verdict
    assert scaled_snap.q2_feasibility.reason_code == base_snap.q2_feasibility.reason_code
    assert scaled_snap.q2_feasibility.master_regime_by_scenario == base_snap.q2_feasibility.master_regime_by_scenario
    assert scaled_snap.q3_actions.status_quo_feasible == base_snap.q3_actions.status_quo_feasible
    assert scaled_snap.q4_pivot.triggered == base_snap.q4_pivot.triggered
    assert scaled_snap.q4_pivot.blocked_reason == base_snap.q4_pivot.blocked_reason

    assert scaled_snap.q1_status.obs_fee_ratio == pytest.approx(base_snap.q1_status.obs_fee_ratio, abs=1e-9)
    assert scaled_snap.q1_status.obs_plat_roi == pytest.approx(base_snap.q1_status.obs_plat_roi, abs=1e-9)
    assert scaled_snap.q1_status.obs_kappa == pytest.approx(base_snap.q1_status.obs_kappa, abs=1e-9)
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

    assert scaled_snap.q1_status.obs_spend == pytest.approx(base_snap.q1_status.obs_spend * scale_c, rel=1e-9)
    assert scaled_snap.q1_status.obs_gmv == pytest.approx(base_snap.q1_status.obs_gmv * scale_c, rel=1e-9)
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
    """Identical underlying USD economics expressed in VND/THB/IDR/USD MUST yield identical snapshots."""
    base_fx = 26350.0
    vnd_table = make_synthetic_bilateral_month(
        local_currency="VND", ad_currency="USD", fx_rate=base_fx, seed=202
    )
    decision_dt = date(2025, 12, 20)

    currencies = [("VND", 26350.0), ("THB", 34.5), ("IDR", 16200.0), ("USD", 1.0)]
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
        assert snap.q1_status.status_quo.p_hit == pytest.approx(ref.q1_status.status_quo.p_hit, abs=1e-6)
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
# 3. Promo-Day Centroid Strict Anchoring & Directional Ordering (Black-Box)
# ---------------------------------------------------------------------------


def test_promo_day_centroid_anchoring_and_directional_ordering() -> None:
    """
    Pure black-box metamorphic verification of MATH_SPEC.md §4.2:
    1) With promo days in the remaining window and psi_promo != 1.0, rotating slope_multipliers
       MUST leave status-quo projection (rem_spend_plan, P10/P50/P90, p_hit) strictly invariant
       (< 1e-12), proving exact anchoring at G_bar_w * psi_t on both normal and promo days.
    2) When search cap is restricted strictly below S_rem^sq (S_cap = 0.0 / low spend),
       low-slope ('lo', higher organic) satisfies P_all(lo) >= P_all(mid) >= P_all(hi).
    3) When Delta_0 < 0 and scaling above S_rem^sq is required,
       high-slope ('hi', higher marginal ROI) satisfies P_all(hi) >= P_all(mid) >= P_all(lo).
    """
    table = make_synthetic_bilateral_month(
        promo_days=(8, 9, 10, 11, 12, 25, 26, 27),
        promo_lift=1.35,
        noise_std_rel=0.04,
        seed=303,
    )
    dt = date(2025, 12, 20)
    pol = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=6000.0)

    snap_a = evaluate(
        table, make_request(dt, pol, slope_multipliers={"lo": 0.6, "mid": 0.8, "hi": 1.0})
    )
    snap_b = evaluate(
        table, make_request(dt, pol, slope_multipliers={"lo": 0.25, "mid": 0.50, "hi": 0.90})
    )
    assert snap_a.meta.capability_tier == "L1"
    assert abs(snap_a.audit_trace.promo_multiplier_used - 1.0) > 0.05

    # Exact centroid anchoring: status-quo distribution is invariant to slope_multipliers
    assert snap_b.q1_status.status_quo.rem_spend_plan == pytest.approx(
        snap_a.q1_status.status_quo.rem_spend_plan, abs=1e-12
    )
    assert snap_b.q1_status.status_quo.fee_ratio_p10 == pytest.approx(
        snap_a.q1_status.status_quo.fee_ratio_p10, abs=1e-12
    )
    assert snap_b.q1_status.status_quo.fee_ratio_p50 == pytest.approx(
        snap_a.q1_status.status_quo.fee_ratio_p50, abs=1e-12
    )
    assert snap_b.q1_status.status_quo.fee_ratio_p90 == pytest.approx(
        snap_a.q1_status.status_quo.fee_ratio_p90, abs=1e-12
    )
    assert snap_b.q1_status.status_quo.p_hit == pytest.approx(
        snap_a.q1_status.status_quo.p_hit, abs=1e-12
    )

    # Below S_rem^sq (S_cap = 0 -> pure STOP): lo >= mid >= hi
    pol_stop_only = make_default_policy(
        target_fee_ratio=0.075, monthly_budget_quota=None, remaining_approved_cap=0.0
    )
    snap_low = evaluate(table, make_request(dt, pol_stop_only))
    p_low = snap_low.q2_feasibility.p_hit_all_by_scenario
    assert p_low["lo"] >= p_low["mid"] - 1e-12
    assert p_low["mid"] >= p_low["hi"] - 1e-12

    # High-slope scaling regime (Delta_0 < 0, large S_cap > S_rem^sq): hi >= mid >= lo
    tbl_scale = make_synthetic_bilateral_month(
        g0_usd=20.0,
        slope_b1=12.0,
        spend_mean_usd=150.0,
        spend_amp_usd=40.0,
        promo_days=(),
        noise_std_rel=0.06,
        seed=304,
    )
    pol_scale = make_default_policy(
        target_fee_ratio=0.088, monthly_budget_quota=None, remaining_approved_cap=8000.0
    )
    snap_high = evaluate(tbl_scale, make_request(dt, pol_scale))
    p_high = snap_high.q2_feasibility.p_hit_all_by_scenario
    assert p_high["hi"] >= p_high["mid"] - 1e-12
    assert p_high["mid"] >= p_high["lo"] - 1e-12


# ---------------------------------------------------------------------------
# 4. Weighted Centered MBB Zero-Mean & Black-Box Monotonicity
# ---------------------------------------------------------------------------


def test_weighted_centered_mbb_zero_mean_and_cap_monotonicity() -> None:
    """
    1) Weighted block-resampling residual mean after centering MUST satisfy |E_MBB[r_tilde]| < 1e-12.
    2) Expanding search cap S_cap monotonically MUST yield non-decreasing max P_hit across [0, S_cap].
    3) In a Domain A store (decreasing P_hit(S)), STOP p_hit >= THROTTLE p_hit >= Status Quo p_hit.
    """
    table = make_synthetic_bilateral_month(noise_std_rel=0.12, seed=404)
    dt = date(2025, 12, 20)

    caps = [0.0, 200.0, 800.0, 2000.0, 5000.0]
    p_by_cap = {"lo": [], "mid": [], "hi": []}
    for cap in caps:
        pol = make_default_policy(
            target_fee_ratio=0.10, monthly_budget_quota=None, remaining_approved_cap=cap
        )
        snap = evaluate(table, make_request(dt, pol))
        assert snap.audit_trace.mbb_weighting == "DECAY_BLOCK_WEIGHTED_CENTERED"
        assert abs(snap.audit_trace.mbb_residual_mean_after_centering) < 1e-12
        assert snap.audit_trace.bootstrap_B == 2000
        assert snap.audit_trace.block_length_L >= 2
        for k in ("lo", "mid", "hi"):
            p_by_cap[k].append(snap.q2_feasibility.p_hit_all_by_scenario[k])

    for k in ("lo", "mid", "hi"):
        vals = p_by_cap[k]
        assert all(vals[i] <= vals[i + 1] + 1e-12 for i in range(len(vals) - 1)), (
            f"max P_hit over [0, S_cap] must be non-decreasing in S_cap for {k}: {vals}"
        )

    # Domain A check: STOP p_hit >= THROTTLE p_hit >= Status Quo p_hit
    pol_a = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=5000.0)
    snap_a = evaluate(table, make_request(dt, pol_a))
    if snap_a.q2_feasibility.master_regime_by_scenario["mid"] == "A":
        stop_c = get_action_card(snap_a, "STOP")
        throt_c = get_action_card(snap_a, "THROTTLE")
        if stop_c.feasible and throt_c.feasible:
            assert stop_c.p_hit >= throt_c.p_hit - 1e-12
            assert throt_c.p_hit >= snap_a.q1_status.status_quo.p_hit - 1e-12


# ---------------------------------------------------------------------------
# 5. Master Inequality 4 Regimes (A / B / C1 / C2) via Black-Box L0 Evaluation
# ---------------------------------------------------------------------------


def test_master_inequality_all_four_regimes_black_box() -> None:
    """
    Verify all 4 algebraic regimes (A, B, C1 feasible, C1 cap-blocked, C2) end-to-end
    through solver.evaluate() in deterministic single-point L0 mode (lo == mid == hi).
    """
    # 20 observed days (all promo -> N_pair^np == 0 -> L0); H = 10 (Nov 21..30, non-promo)
    # S_obs = 1000 (50/day), G_obs = 10000 (500/day), kappa = 1.0, S_rem^sq = 500
    rows = [
        CanonicalDailyRow(
            date=date(2025, 11, d),
            gmv_local=500.0,
            gr_local=500.0,
            refund_local=0.0,
            spend_ad=50.0,
            ad_gr_ad=500.0,
            attr_share=1.0,
            is_promo=1 if d <= 20 else 0,
        )
        for d in range(1, 31)
    ]
    tbl = RawCanonicalTable(
        store_id="Regime_Store", local_currency="USD", ad_currency="USD", rows=rows
    )
    dt = date(2025, 11, 20)

    # Domain A: Delta_0 = 0.10*(10000 + 2000) - 1000 = +200 >= 0, m = 5 < 10 -> [0, 400]
    pol_a = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.10, monthly_budget_quota=2000.0
    )
    snap_a = evaluate(
        tbl, make_request(dt, pol_a, l0_manual_scenarios=[L0ScenarioPoint(g0=200.0, m=5.0)])
    )
    assert snap_a.q2_feasibility.master_regime_by_scenario == {"lo": "A", "mid": "A", "hi": "A"}
    assert snap_a.q2_feasibility.stop_headroom_delta0_mid == pytest.approx(200.0, abs=1e-6)
    assert snap_a.q2_feasibility.verdict == "FEASIBLE"
    throt_a = get_action_card(snap_a, "THROTTLE")
    assert throt_a.feasible is True
    assert throt_a.rem_spend_hi == pytest.approx(400.0, rel=1e-6)

    # Domain B: Delta_0 = 0.10*(10000 + 1000) - 1000 = +100 >= 0, m = 12 >= 10 -> [0, S_cap=800]
    pol_b = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.10, monthly_budget_quota=1800.0
    )
    snap_b = evaluate(
        tbl, make_request(dt, pol_b, l0_manual_scenarios=[L0ScenarioPoint(g0=100.0, m=12.0)])
    )
    assert snap_b.q2_feasibility.master_regime_by_scenario == {"lo": "B", "mid": "B", "hi": "B"}
    assert snap_b.q2_feasibility.verdict == "FEASIBLE"
    scale_b = get_action_card(snap_b, "SCALE")
    assert scale_b.feasible is True
    assert scale_b.rem_spend_hi == pytest.approx(800.0, rel=1e-6)

    # Domain C1 feasible: rho*=0.08 -> Delta_0 = 0.08*(10000 + 500) - 1000 = -160 < 0
    # m = 15.0 > 1/0.08 = 12.5 -> S_rem^min = 160 / (0.08*15 - 1) = 800 <= S_cap=1000 -> [800, 1000]
    pol_c1 = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.08, monthly_budget_quota=2000.0
    )
    snap_c1 = evaluate(
        tbl, make_request(dt, pol_c1, l0_manual_scenarios=[L0ScenarioPoint(g0=50.0, m=15.0)])
    )
    assert snap_c1.q2_feasibility.master_regime_by_scenario == {"lo": "C1", "mid": "C1", "hi": "C1"}
    assert snap_c1.q2_feasibility.verdict == "FEASIBLE"
    assert get_action_card(snap_c1, "STOP").feasible is False
    scale_c1 = get_action_card(snap_c1, "SCALE")
    assert scale_c1.feasible is True
    assert scale_c1.rem_spend_lo == pytest.approx(800.0, rel=1e-5)
    assert scale_c1.rem_spend_hi == pytest.approx(1000.0, rel=1e-5)

    # Domain C1 exceeding S_cap (S_cap = 500 < S_rem^min = 800) -> INFEASIBLE
    pol_c1_cap = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.08, monthly_budget_quota=1500.0
    )
    snap_c1_cap = evaluate(
        tbl, make_request(dt, pol_c1_cap, l0_manual_scenarios=[L0ScenarioPoint(g0=50.0, m=15.0)])
    )
    assert snap_c1_cap.q2_feasibility.master_regime_by_scenario == {"lo": "C1", "mid": "C1", "hi": "C1"}
    assert snap_c1_cap.q2_feasibility.verdict == "INFEASIBLE"

    # Domain C2: Delta_0 < 0, m = 12.5 <= 1/0.08 -> INFEASIBLE regardless of cap
    pol_c2 = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.08, monthly_budget_quota=9000.0
    )
    snap_c2 = evaluate(
        tbl, make_request(dt, pol_c2, l0_manual_scenarios=[L0ScenarioPoint(g0=50.0, m=12.5)])
    )
    assert snap_c2.q2_feasibility.master_regime_by_scenario == {"lo": "C2", "mid": "C2", "hi": "C2"}
    assert snap_c2.q2_feasibility.verdict == "INFEASIBLE"


# ---------------------------------------------------------------------------
# 6. Zero Total GMV Safety & Layer 1 / Layer 2 Consistency (MATH_SPEC.md R3)
# ---------------------------------------------------------------------------


def test_zero_total_gmv_no_nan_and_zero_denominator_exclusion() -> None:
    """
    When G_obs + G_rem == 0:
    - Zero raw NaN/Inf floats; 0/0 -> None, (>0)/0 -> 'INF'; both strictly NOT hitting target.
    - When G_obs=0, S_obs=0, g0=0, m >= 1/rho*, S_rem=0 is excluded (STOP infeasible)
      while S_rem > 0 (SCALE) IS feasible.
    """
    rows_00 = [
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
        store_id="Zero_Store", local_currency="USD", ad_currency="USD", rows=rows_00
    )
    pol = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.10, monthly_budget_quota=500.0
    )

    # Case A: 0/0 with g0=0, m=0 -> INFEASIBLE, STOP infeasible, obs_fee_ratio is None
    snap_a = evaluate(
        tbl_00,
        make_request(
            date(2025, 12, 5),
            pol,
            l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
            l0_reference_daily_spend=0.0,
        ),
    )
    assert_finite_json_payload(snap_a.model_dump(mode="json"))
    assert snap_a.q1_status.obs_fee_ratio is None
    assert snap_a.q2_feasibility.verdict == "INFEASIBLE"
    assert get_action_card(snap_a, "STOP").feasible is False

    # Case B: (>0)/0 with S_obs > 0, G_obs = 0, g0 = 0, m = 0 -> 'INF', INFEASIBLE
    rows_pos = [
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
        store_id="Zero_GMV_Pos_Spend", local_currency="USD", ad_currency="USD", rows=rows_pos
    )
    snap_b = evaluate(
        tbl_pos,
        make_request(date(2025, 12, 5), pol, l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)]),
    )
    assert_finite_json_payload(snap_b.model_dump(mode="json"))
    assert snap_b.q1_status.obs_fee_ratio is None
    assert snap_b.q2_feasibility.verdict == "INFEASIBLE"
    sq_range = snap_b.q1_status.status_quo.deterministic_fee_ratio_range
    assert sq_range is not None and all(v == "INF" for v in sq_range)

    # Case C: G_obs=0, S_obs=0, g0=0, m=15.0 >= 1/0.10 -> STOP excluded, SCALE feasible
    snap_c = evaluate(
        tbl_00,
        make_request(
            date(2025, 12, 5),
            pol,
            l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=15.0)],
            l0_reference_daily_spend=0.0,
        ),
    )
    assert_finite_json_payload(snap_c.model_dump(mode="json"))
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
    - Q2 verdict in {FEASIBLE, BORDERLINE, INFEASIBLE}.
    - FEASIBLE / BORDERLINE -> at least one of {STOP, THROTTLE, SCALE, status_quo} is feasible.
    - INFEASIBLE -> ALL actions infeasible AND Q4 triggered (AUTO_INFEASIBLE).
    - STOP & THROTTLE NEVER expose req_plat_roi (strictly None).
    - Feasible recommended_rem_spend lies in [lo, hi] and matches daily_spend_avg * H.
    """
    table = make_synthetic_bilateral_month(seed=505)
    policy = make_default_policy(
        target_fee_ratio=target_rho, monthly_budget_quota=5000.0, target_gmv_ref=50000.0
    )
    snap = evaluate(table, make_request(date(2025, 12, 20), policy))
    assert_finite_json_payload(snap.model_dump(mode="json"))

    verdict = snap.q2_feasibility.verdict
    assert verdict in {"FEASIBLE", "BORDERLINE", "INFEASIBLE"}
    assert snap.q1_status.target_fee_ratio == pytest.approx(target_rho)

    stop_c = get_action_card(snap, "STOP")
    throt_c = get_action_card(snap, "THROTTLE")
    scale_c = get_action_card(snap, "SCALE")

    assert stop_c.req_plat_roi is None
    assert throt_c.req_plat_roi is None

    any_ok = (
        stop_c.feasible or throt_c.feasible or scale_c.feasible or snap.q3_actions.status_quo_feasible
    )
    if verdict in {"FEASIBLE", "BORDERLINE"}:
        assert any_ok, f"Verdict {verdict} must produce at least one feasible Q3 action"
        assert snap.q4_pivot.triggered is False
    else:
        assert not any_ok, "INFEASIBLE verdict must have zero feasible Q3 actions"
        assert snap.q4_pivot.triggered is True
        assert snap.q4_pivot.trigger_mode == "AUTO_INFEASIBLE"

    h = snap.meta.remaining_days
    s_sq = snap.q1_status.status_quo.rem_spend_plan
    for card in (stop_c, throt_c, scale_c):
        if card.feasible:
            assert card.rem_spend_lo is not None and card.rem_spend_hi is not None
            assert card.recommended_rem_spend is not None
            assert card.rem_spend_lo - 1e-9 <= card.recommended_rem_spend <= card.rem_spend_hi + 1e-9
            assert card.daily_spend_avg == pytest.approx(
                card.recommended_rem_spend / h, rel=1e-9, abs=1e-9
            )
    if throt_c.feasible:
        assert throt_c.recommended_rem_spend < s_sq + 1e-9
        assert "LOW_SPEND_NO_ROI_GUARDRAIL" in throt_c.friction_flags
    if scale_c.feasible:
        assert scale_c.recommended_rem_spend > s_sq - 1e-9
        assert scale_c.req_plat_roi is not None and scale_c.req_plat_roi >= 0.0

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
    Observed high-spend platform ROI = 25.0 > platform_roi_cap = 20.0 -> ROI_guard = 25.0.
    1) Scale requiring req_plat_roi in (20.0, 25.0] MUST NOT be falsely killed.
    2) Scale requiring req_plat_roi > 25.0 MUST be blocked by guardrail.
    """
    rows: list[CanonicalDailyRow] = []
    for d in range(1, 31):
        s, y, g = (100.0, 1800.0, 2250.0) if d <= 10 else (120.0, 3000.0, 3750.0)
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 11, d),
                gmv_local=g,
                gr_local=g / 0.90,
                refund_local=0.0,
                spend_ad=s,
                ad_gr_ad=y,
                attr_share=0.72,  # kappa = 0.90 / 0.72 = 1.25
                is_promo=1 if d <= 14 else 0,  # N_pair^np = 6 < 7 -> deterministic L0
            )
        )
    table = RawCanonicalTable(
        store_id="Strong_Organic_Store", local_currency="USD", ad_currency="USD", rows=rows
    )

    pol_pass = make_default_policy(
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.035,
        monthly_budget_quota=5200.0,
        platform_roi_cap=20.0,
    )
    snap_pass = evaluate(
        table,
        make_request(
            date(2025, 11, 20),
            pol_pass,
            l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=30.0)],
            l0_reference_daily_spend=110.0,
        ),
    )
    assert snap_pass.meta.is_deterministic_l0 is True
    assert snap_pass.q2_feasibility.guardrail.high_spend_plat_roi == pytest.approx(25.0, rel=1e-6)
    assert snap_pass.q2_feasibility.guardrail.roi_guard_cap == pytest.approx(25.0, rel=1e-6)
    assert snap_pass.q2_feasibility.verdict == "FEASIBLE"
    scale_card = get_action_card(snap_pass, "SCALE")
    assert scale_card.feasible is True
    assert 20.0 < scale_card.req_plat_roi <= 25.0

    pol_block = make_default_policy(
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.030,
        monthly_budget_quota=5200.0,
        platform_roi_cap=20.0,
    )
    snap_block = evaluate(
        table,
        make_request(
            date(2025, 11, 20),
            pol_block,
            l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=40.0)],
            l0_reference_daily_spend=110.0,
        ),
    )
    assert snap_block.q2_feasibility.verdict == "INFEASIBLE"
    assert get_action_card(snap_block, "SCALE").feasible is False


# ---------------------------------------------------------------------------
# 9. Reproducibility, Row-Order Invariance, Invalid Decision Date & Q3/Q4 Semantics
# ---------------------------------------------------------------------------


def test_reproducibility_unsorted_input_and_invalid_decision_date() -> None:
    """
    1) Repeated evaluate() calls return bit-for-bit identical DecisionSnapshot.
    2) Shuffling RawCanonicalTable.rows produces bit-for-bit identical DecisionSnapshot.
    3) decision_date on last day of month (H = T - tau = 0) raises InvalidDecisionDateError.
    4) STOP sets COLD_START_RISK_GT_5D iff remaining_days > 5; Q4 weights follow psi_t.
    """
    table = make_synthetic_bilateral_month(
        promo_days=(8, 9, 10, 11, 12, 24, 25), promo_lift=1.40, seed=606
    )
    policy = make_default_policy(
        target_fee_ratio=0.12, monthly_budget_quota=5000.0, target_gmv_ref=50000.0
    )
    req_h11 = make_request(date(2025, 12, 20), policy)
    snap1 = evaluate(table, req_h11)
    snap2 = evaluate(table, req_h11)
    assert snap1.model_dump() == snap2.model_dump()

    # Unsorted rows invariance (DEV_TEST_PROTOCOL.md §5 resolution #2)
    shuffled_table = table.model_copy(update={"rows": list(reversed(table.rows))})
    snap_shuffled = evaluate(shuffled_table, req_h11)
    assert snap_shuffled.model_dump() == snap1.model_dump()

    # H = 0 (last day of month) MUST raise InvalidDecisionDateError
    with pytest.raises(InvalidDecisionDateError):
        evaluate(table, make_request(date(2025, 12, 31), policy))

    stop_h11 = get_action_card(snap1, "STOP")
    if stop_h11.feasible:
        assert "COLD_START_RISK_GT_5D" in stop_h11.friction_flags

    snap_h4 = evaluate(table, make_request(date(2025, 12, 27), policy))
    assert "COLD_START_RISK_GT_5D" not in get_action_card(snap_h4, "STOP").friction_flags

    alloc = {item.date: item for item in snap1.q4_pivot.daily_allocation_plan}
    assert alloc[date(2025, 12, 24)].psi > alloc[date(2025, 12, 21)].psi
    assert alloc[date(2025, 12, 24)].spend > alloc[date(2025, 12, 21)].spend
    total_psi = sum(item.psi for item in snap1.q4_pivot.daily_allocation_plan)
    for item in snap1.q4_pivot.daily_allocation_plan:
        expected_spend = snap1.q4_pivot.approved_budget_cap * (item.psi / total_psi)
        assert item.spend == pytest.approx(expected_spend, rel=1e-6, abs=1e-6)
