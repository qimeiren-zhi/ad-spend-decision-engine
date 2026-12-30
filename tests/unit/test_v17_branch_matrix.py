"""Layer 1 Golden Branch Matrix (18 pure-synthetic scenarios) for MATH_SPEC v1.7."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from src.engine import evaluate
from src.engine.solver import _pick_gmv_max_l12
from src.engine.estimator import RealInterval
from src.schemas import (
    CanonicalDailyRow,
    EvaluateRequest,
    L0ScenarioPoint,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)


def _scale_table(table: RawCanonicalTable, factor: float) -> RawCanonicalTable:
    return table.model_copy(
        update={
            "rows": [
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
        }
    )


def _make_noisy_l1_table(
    n_days: int = 20,
    g0: float = 400.0,
    slope: float = 4.0,
    noise_std: float = 0.08,
    spend_base: float = 80.0,
    spend_step: float = 15.0,
    seed: int = 17,
    attr_share: float = 0.85,
) -> RawCanonicalTable:
    rng = np.random.default_rng(seed)
    rows: list[CanonicalDailyRow] = []
    for d in range(1, n_days + 1):
        s = spend_base + (d % 5) * spend_step
        g_clean = g0 + slope * s
        noise = float(rng.normal(0.0, noise_std))
        g = max(10.0, g_clean * (1.0 + noise))
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 12, d),
                gmv_local=g,
                gr_local=g,
                spend_ad=s,
                ad_gr_ad=g * attr_share,
                attr_share=attr_share,
                is_promo=0,
            )
        )
    return RawCanonicalTable(
        store_id="SYNTH_V17",
        local_currency="USD",
        ad_currency="USD",
        rows=rows,
    )


def _make_concave_table(
    n_days: int = 22,
    g0: float = 300.0,
    k_val: float = 600.0,
    s0: float = 40.0,
    spend_min: float = 40.0,
    spend_max: float = 180.0,
    noise_std: float = 0.04,
    seed: int = 99,
) -> RawCanonicalTable:
    rng = np.random.default_rng(seed)
    rows: list[CanonicalDailyRow] = []
    for d in range(1, n_days + 1):
        s = spend_min + ((d - 1) % 6) * ((spend_max - spend_min) / 5.0)
        g_clean = g0 + k_val * math.log1p(s / s0)
        g = max(10.0, g_clean * (1.0 + float(rng.normal(0.0, noise_std))))
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 12, d),
                gmv_local=g,
                gr_local=g,
                spend_ad=s,
                ad_gr_ad=g * 0.85,
                attr_share=0.85,
                is_promo=0,
            )
        )
    return RawCanonicalTable(
        store_id="SYNTH_CONCAVE",
        local_currency="USD",
        ad_currency="USD",
        rows=rows,
    )


# ---------------------------------------------------------------------------
# Group 1: Tiers & Verdicts (6 scenarios)
# ---------------------------------------------------------------------------


def test_01_l0_common_feasible() -> None:
    rows = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=1000.0, spend_ad=50.0)
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="T01", local_currency="USD", ad_currency="USD", rows=rows)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 5),
        policy=StorePolicyConfig(
            store_id="T01",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.12,
            monthly_budget_quota=1500.0,
        ),
        overrides=ScenarioOverrides(
            l0_manual_scenarios=[
                L0ScenarioPoint(g0=600.0, m=2.0),
                L0ScenarioPoint(g0=700.0, m=3.0),
                L0ScenarioPoint(g0=800.0, m=4.0),
            ],
            l0_reference_daily_spend=40.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L0"
    assert snap.q2_feasibility.verdict == "FEASIBLE"
    assert snap.q2_feasibility.l0_common_feasible is True
    assert snap.q2_feasibility.l0_feasible_by_scenario == {"lo": True, "mid": True, "hi": True}
    assert snap.audit_trace.spec_version == "1.7"


def test_02_l0_partial_feasible_two_of_three() -> None:
    rows = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=100.0, spend_ad=20.0)
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="T02", local_currency="USD", ad_currency="USD", rows=rows)
    # obs_spend=100, obs_gmv=500, rho*=0.10 -> need extra GMV
    # lo fails (delta0 = 0.10*500 - 100 = -50 < 0, m=0)
    # mid passes (g0=100 -> delta0 = 0.10*(500+2600) - 100 = 210 >= 0)
    # hi passes (g0=150 -> delta0 > 0)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 5),
        policy=StorePolicyConfig(
            store_id="T02",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.10,
            monthly_budget_quota=500.0,
        ),
        overrides=ScenarioOverrides(
            l0_manual_scenarios=[
                L0ScenarioPoint(g0=0.0, m=0.0),
                L0ScenarioPoint(g0=100.0, m=1.0),
                L0ScenarioPoint(g0=150.0, m=2.0),
            ],
            l0_reference_daily_spend=10.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L0"
    assert snap.q2_feasibility.verdict == "BORDERLINE"
    assert snap.q2_feasibility.l0_common_feasible is False
    assert snap.q2_feasibility.l0_feasible_by_scenario == {"lo": False, "mid": True, "hi": True}


def test_03_l0_infeasible_zero_of_three() -> None:
    rows = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=100.0, spend_ad=50.0)
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="T03", local_currency="USD", ad_currency="USD", rows=rows)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 5),
        policy=StorePolicyConfig(
            store_id="T03",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.08,
            monthly_budget_quota=1000.0,
        ),
        overrides=ScenarioOverrides(
            l0_manual_scenarios=[
                L0ScenarioPoint(g0=20.0, m=0.5),
                L0ScenarioPoint(g0=40.0, m=1.0),
                L0ScenarioPoint(g0=60.0, m=1.5),
            ],
            l0_reference_daily_spend=20.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L0"
    assert snap.q2_feasibility.verdict == "INFEASIBLE"
    assert snap.q2_feasibility.l0_common_feasible is False
    assert snap.q2_feasibility.l0_feasible_by_scenario == {"lo": False, "mid": False, "hi": False}


def test_04_l1_10day_no_dow() -> None:
    table = _make_noisy_l1_table(n_days=10, g0=400.0, slope=5.0, noise_std=0.05)
    req = EvaluateRequest(
        decision_date=date(2025, 12, 10),
        policy=StorePolicyConfig(
            store_id="SYNTH_V17",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.14,
            monthly_budget_quota=2500.0,
        ),
    )
    snap = evaluate(table, req)
    assert snap.meta.capability_tier == "L1"
    assert snap.q2_feasibility.l0_feasible_by_scenario is None
    assert snap.audit_trace.spec_version == "1.7"
    assert snap.audit_trace.non_promo_days_used == 10


def test_05_l1_borderline_p_hit_30_to_69() -> None:
    # Find target_fee_ratio where best_p_hit_all lands strictly in [0.30, 0.70)
    table = _make_noisy_l1_table(n_days=20, g0=250.0, slope=3.5, noise_std=0.14, seed=42)
    borderline_snap = None
    for rho_bp in range(80, 200, 1):
        rho = rho_bp / 1000.0
        snap = evaluate(
            table,
            EvaluateRequest(
                decision_date=date(2025, 12, 20),
                policy=StorePolicyConfig(
                    store_id="SYNTH_V17",
                    local_currency="USD",
                    ad_currency="USD",
                    target_fee_ratio=rho,
                    monthly_budget_quota=3000.0,
                ),
            ),
        )
        if snap.q2_feasibility.verdict == "BORDERLINE":
            borderline_snap = snap
            break
    assert borderline_snap is not None
    assert borderline_snap.q2_feasibility.best_p_hit_all is not None
    assert 0.30 <= borderline_snap.q2_feasibility.best_p_hit_all < 0.70
    assert borderline_snap.q2_feasibility.active_threshold_theta == pytest.approx(0.30)


def test_06_l1_infeasible_lt_30_with_scale_hurdles() -> None:
    table = _make_noisy_l1_table(n_days=20, g0=200.0, slope=3.0, noise_std=0.06, spend_base=150.0)
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 20),
            policy=StorePolicyConfig(
                store_id="SYNTH_V17",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.05,
                monthly_budget_quota=5000.0,
            ),
        ),
    )
    assert snap.meta.capability_tier == "L1"
    assert snap.q2_feasibility.verdict == "INFEASIBLE"
    assert snap.q2_feasibility.best_p_hit_all is not None
    assert snap.q2_feasibility.best_p_hit_all < 0.30
    scale_card = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert scale_card.feasible is False
    assert scale_card.friction_flags == []
    assert scale_card.scale_hurdles is not None
    assert [h.pace_multiplier for h in scale_card.scale_hurdles] == [1.2, 1.5]
    for h in scale_card.scale_hurdles:
        assert math.isfinite(h.rem_spend)
        assert math.isfinite(h.daily_spend_avg)
        assert math.isfinite(h.req_plat_roi)


# ---------------------------------------------------------------------------
# Group 2: Max85 & Regimes (5 scenarios)
# ---------------------------------------------------------------------------


def test_07_domain_a_max85_higher_than_midpoint_and_p_hit_ge_85() -> None:
    # Choose rho so status_quo_feasible is False, THROTTLE is feasible,
    # and the Max85 point sits strictly above midpoint of [lo, hi].
    table = _make_noisy_l1_table(
        n_days=20, g0=300.0, slope=3.5, noise_std=0.06, spend_base=120.0, spend_step=20.0, seed=11
    )
    found = None
    for rho_bp in range(85, 220, 2):
        rho = rho_bp / 1000.0
        snap = evaluate(
            table,
            EvaluateRequest(
                decision_date=date(2025, 12, 20),
                policy=StorePolicyConfig(
                    store_id="SYNTH_V17",
                    local_currency="USD",
                    ad_currency="USD",
                    target_fee_ratio=rho,
                    monthly_budget_quota=6000.0,
                ),
            ),
        )
        if snap.q2_feasibility.verdict != "FEASIBLE":
            continue
        if snap.q3_actions.status_quo_feasible:
            continue
        th = next(a for a in snap.q3_actions.actions if a.action_type == "THROTTLE")
        if (
            th.feasible
            and th.rem_spend_lo is not None
            and th.rem_spend_hi is not None
            and th.recommended_rem_spend is not None
            and th.p_hit is not None
            and th.p_hit >= 0.85 - 1e-12
        ):
            midpoint = 0.5 * (th.rem_spend_lo + th.rem_spend_hi)
            if th.recommended_rem_spend > midpoint and th.recommended_rem_spend < th.rem_spend_hi:
                found = (snap, th, midpoint)
                break
    assert found is not None
    snap, th, midpoint = found
    assert snap.q2_feasibility.master_regime_by_scenario["mid"] == "A"
    assert th.p_hit is not None and th.p_hit >= 0.85 - 1e-12
    assert th.recommended_rem_spend is not None
    assert th.rem_spend_hi is not None
    assert midpoint < th.recommended_rem_spend < th.rem_spend_hi


def test_08_max85_fallback_when_interval_max_in_70_to_85() -> None:
    # Direct unit test of _pick_gmv_max_l12 when max p_hit across interval is in [0.70, 0.85)
    # Construct m_b such that at lo p_hit=0.80, at hi p_hit=0.70, and nowhere >= 0.85.
    rng = np.random.default_rng(7)
    m_b = np.linspace(8.0, 14.0, 2000)
    # Add tiny jitter just to be non-degenerate while staying deterministic
    m_b = np.sort(m_b + rng.normal(0.0, 0.0, size=2000))
    # For g0=100, m=0, obs_gmv=0, obs_spend=0, rho*=0.10, H=10:
    # hit iff 0.10 * 100 * m_b >= s <=> m_b >= s / 10
    # At s=92.0 -> m_b >= 9.2 -> p_hit = (14-9.2)/(14-8) = 0.80
    # At s=98.0 -> m_b >= 9.8 -> p_hit = (14-9.8)/(14-8) = 0.70
    iv = [RealInterval(92.0, 98.0, True, True)]
    lo, hi, rec = _pick_gmv_max_l12(
        iv, (100.0, 0.0), 0.0, 0.0, 0.10, 10, m_b, theta=0.70, use_midpoint=False
    )
    assert lo == pytest.approx(92.0)
    assert hi == pytest.approx(98.0)
    assert lo < rec < hi
    # Verify zero 1-ULP drop: p_hit(rec) >= 0.70 strictly
    p_rec = float(np.mean(0.10 * (100.0 * m_b) >= rec))
    assert p_rec >= 0.70 - 1e-12
    assert p_rec < 0.85
    # Verify rec is near hi_safe (GMV-maximizing)
    assert rec == pytest.approx(98.0 * (1.0 - 1e-9), rel=1e-9)

    # Also test boundary with exact hit count on hi so hi_safe passes cleanly
    m_b_step = np.array([1.0] * 600 + [20.0] * 1400, dtype=np.float64)
    # hit at s=100: 0.1*100*m_b >= 100 => m_b >= 10 (1400/2000 == 0.70 exactly)
    # hit at s=200: 0.1*100*m_b >= 200 => m_b >= 20 (1400/2000 == 0.70 exactly)
    iv_step = [RealInterval(100.0, 200.0, True, True)]
    _, _, rec_step = _pick_gmv_max_l12(
        iv_step, (100.0, 0.0), 0.0, 0.0, 0.10, 10, m_b_step, theta=0.70, use_midpoint=False
    )
    p_rec_step = float(np.mean(0.10 * (100.0 * m_b_step) >= rec_step))
    assert p_rec_step >= 0.70 - 1e-12


def test_09_status_quo_feasible_throttle_midpoint_scale_max85() -> None:
    table = _make_noisy_l1_table(n_days=20, g0=400.0, slope=5.0, noise_std=0.05, seed=3)
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 20),
            policy=StorePolicyConfig(
                store_id="SYNTH_V17",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.16,
                remaining_approved_cap=4000.0,
            ),
        ),
    )
    assert snap.q2_feasibility.verdict == "FEASIBLE"
    assert snap.q3_actions.status_quo_feasible is True

    s_rem_sq = snap.q1_status.status_quo.rem_spend_plan
    th = next(a for a in snap.q3_actions.actions if a.action_type == "THROTTLE")
    sc = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")

    assert th.feasible is True
    assert th.rem_spend_lo is not None and th.rem_spend_hi is not None
    assert th.recommended_rem_spend is not None
    # THROTTLE stays strictly at midpoint and < s_rem_sq
    assert th.recommended_rem_spend == pytest.approx(0.5 * (th.rem_spend_lo + th.rem_spend_hi))
    assert th.recommended_rem_spend < s_rem_sq

    assert sc.feasible is True
    assert sc.rem_spend_lo is not None and sc.rem_spend_hi is not None
    assert sc.recommended_rem_spend is not None
    assert sc.recommended_rem_spend > s_rem_sq
    # SCALE uses Max85 (strictly above midpoint when p_hit stays >= 0.85)
    sc_mid = 0.5 * (sc.rem_spend_lo + sc.rem_spend_hi)
    assert sc.recommended_rem_spend >= sc_mid


def test_10_domain_b_and_c1_scale_bounded_by_approved_cap() -> None:
    # Domain C1 (L0 deterministic): delta0 < 0, m_bar > 1/rho*
    rows_c1 = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=100.0, spend_ad=40.0)
        for d in range(1, 6)
    ]
    t_c1 = RawCanonicalTable(store_id="T10_C1", local_currency="USD", ad_currency="USD", rows=rows_c1)
    cap_c1 = 600.0
    # obs_spend=200, obs_gmv=500, rho*=0.10 -> delta0 = 50 - 200 = -150 < 0
    # m = 15 > 1/rho* = 10 -> S_min = 150 / (0.10*15 - 1) = 300 <= 600
    snap_c1 = evaluate(
        t_c1,
        EvaluateRequest(
            decision_date=date(2025, 12, 5),
            policy=StorePolicyConfig(
                store_id="T10_C1",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.10,
                remaining_approved_cap=cap_c1,
                platform_roi_cap=30.0,
            ),
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=15.0)],
                l0_reference_daily_spend=5.0,
            ),
        ),
    )
    assert snap_c1.q2_feasibility.master_regime_by_scenario["mid"] == "C1"
    assert snap_c1.q2_feasibility.verdict == "FEASIBLE"
    sc_c1 = next(a for a in snap_c1.q3_actions.actions if a.action_type == "SCALE")
    assert sc_c1.feasible is True
    assert sc_c1.recommended_rem_spend is not None
    assert math.isfinite(sc_c1.recommended_rem_spend)
    assert sc_c1.recommended_rem_spend <= cap_c1
    assert sc_c1.recommended_rem_spend == pytest.approx(cap_c1)

    # Domain B (L0 deterministic): delta0 >= 0, m_bar >= 1/rho*
    rows_b = [
        CanonicalDailyRow(date=date(2025, 12, d), gmv_local=500.0, spend_ad=20.0)
        for d in range(1, 6)
    ]
    t_b = RawCanonicalTable(store_id="T10_B", local_currency="USD", ad_currency="USD", rows=rows_b)
    cap_b = 800.0
    snap_b = evaluate(
        t_b,
        EvaluateRequest(
            decision_date=date(2025, 12, 5),
            policy=StorePolicyConfig(
                store_id="T10_B",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.10,
                remaining_approved_cap=cap_b,
                platform_roi_cap=30.0,
            ),
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=100.0, m=12.0)],
                l0_reference_daily_spend=10.0,
            ),
        ),
    )
    assert snap_b.q2_feasibility.master_regime_by_scenario["mid"] == "B"
    sc_b = next(a for a in snap_b.q3_actions.actions if a.action_type == "SCALE")
    assert sc_b.feasible is True
    assert sc_b.recommended_rem_spend == pytest.approx(cap_b)


def test_11_proportional_scale_invariance_max85_and_hurdles() -> None:
    base_table = _make_noisy_l1_table(n_days=20, g0=400.0, slope=4.5, noise_std=0.06, seed=21)

    def _run(c: float, rho: float, cap: float):
        return evaluate(
            _scale_table(base_table, c),
            EvaluateRequest(
                decision_date=date(2025, 12, 20),
                policy=StorePolicyConfig(
                    store_id="T11",
                    local_currency="USD",
                    ad_currency="USD",
                    target_fee_ratio=rho,
                    remaining_approved_cap=cap * c,
                ),
            ),
        )

    # Feasible Max85 snapshot across 0.5x, 1.0x, 100.0x
    s_base = _run(1.0, 0.16, 4000.0)
    sc_base = next(a for a in s_base.q3_actions.actions if a.action_type == "SCALE")
    assert sc_base.feasible is True and sc_base.recommended_rem_spend is not None

    for c in (0.5, 100.0):
        s_c = _run(c, 0.16, 4000.0)
        sc_c = next(a for a in s_c.q3_actions.actions if a.action_type == "SCALE")
        assert sc_c.feasible is True and sc_c.recommended_rem_spend is not None
        assert sc_c.recommended_rem_spend / c == pytest.approx(
            sc_base.recommended_rem_spend, rel=1e-9
        )
        assert sc_c.p_hit == pytest.approx(sc_base.p_hit, abs=1e-12)

    # Infeasible scale_hurdles snapshot across 0.5x, 1.0x, 100.0x
    inf_base = _run(1.0, 0.05, 4000.0)
    inf_sc_base = next(a for a in inf_base.q3_actions.actions if a.action_type == "SCALE")
    assert inf_base.q2_feasibility.verdict == "INFEASIBLE"
    assert inf_sc_base.scale_hurdles is not None

    for c in (0.5, 100.0):
        inf_c = _run(c, 0.05, 4000.0)
        inf_sc_c = next(a for a in inf_c.q3_actions.actions if a.action_type == "SCALE")
        assert inf_sc_c.scale_hurdles is not None
        for hb, hc in zip(inf_sc_base.scale_hurdles, inf_sc_c.scale_hurdles):
            assert hc.pace_multiplier == hb.pace_multiplier
            assert hc.rem_spend / c == pytest.approx(hb.rem_spend, rel=1e-9)
            assert hc.daily_spend_avg / c == pytest.approx(hb.daily_spend_avg, rel=1e-9)
            assert hc.req_plat_roi == pytest.approx(hb.req_plat_roi, rel=1e-9)
            assert hc.exceeds_roi_cap == hb.exceeds_roi_cap


# ---------------------------------------------------------------------------
# Group 3: scale_hurdles edge cases (5 scenarios)
# ---------------------------------------------------------------------------


def test_12_scale_hurdles_normal_over_target_within_cap() -> None:
    # Tune obs so required platform ROI at 1.2x/1.5x is around 12x–15x (< cap 20.0)
    rows = [
        CanonicalDailyRow(
            date=date(2025, 12, d),
            gmv_local=1000.0,
            gr_local=1000.0,
            spend_ad=200.0,
            ad_gr_ad=900.0,
            attr_share=0.9,
        )
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="T12", local_currency="USD", ad_currency="USD", rows=rows)
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 5),
            policy=StorePolicyConfig(
                store_id="T12",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.07,
                remaining_approved_cap=1000.0,
                platform_roi_cap=20.0,
            ),
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
                l0_reference_daily_spend=200.0,
            ),
        ),
    )
    assert snap.q2_feasibility.verdict == "INFEASIBLE"
    sc = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert sc.scale_hurdles is not None
    for h in sc.scale_hurdles:
        assert 12.0 <= h.req_plat_roi <= 15.0
        assert h.exceeds_roi_cap is False


def test_13_scale_hurdles_huge_deficit_exceeds_roi_cap() -> None:
    # Late-month huge deficit so req_plat_roi >> 20x
    rows = [
        CanonicalDailyRow(
            date=date(2025, 12, d),
            gmv_local=1000.0,
            gr_local=1000.0,
            spend_ad=250.0,
            ad_gr_ad=800.0,
            attr_share=0.8,
        )
        for d in range(1, 29)
    ]
    table = RawCanonicalTable(store_id="T13", local_currency="USD", ad_currency="USD", rows=rows)
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 28),
            policy=StorePolicyConfig(
                store_id="T13",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.10,
                remaining_approved_cap=1000.0,
                platform_roi_cap=20.0,
            ),
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=100.0, m=1.0)],
                l0_reference_daily_spend=250.0,
            ),
        ),
    )
    assert snap.q2_feasibility.verdict == "INFEASIBLE"
    sc = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert sc.scale_hurdles is not None
    for h in sc.scale_hurdles:
        assert h.req_plat_roi > 20.0
        assert h.exceeds_roi_cap is True


def test_14_scale_hurdles_missing_plat_roi_is_none() -> None:
    rows = [
        CanonicalDailyRow(
            date=date(2025, 12, d),
            gmv_local=500.0,
            spend_ad=100.0,
            ad_gr_ad=None,
        )
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="T14", local_currency="USD", ad_currency="USD", rows=rows)
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 5),
            policy=StorePolicyConfig(
                store_id="T14",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.10,
                remaining_approved_cap=500.0,
            ),
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
                l0_reference_daily_spend=100.0,
            ),
        ),
    )
    assert snap.q1_status.obs_kappa is None
    sc = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert sc.scale_hurdles is None


def test_15_scale_hurdles_sq_rem_zero_safe() -> None:
    rows = [
        CanonicalDailyRow(
            date=date(2025, 12, d),
            gmv_local=500.0,
            gr_local=500.0,
            spend_ad=100.0,
            ad_gr_ad=400.0,
            attr_share=0.8,
        )
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="T15", local_currency="USD", ad_currency="USD", rows=rows)
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 5),
            policy=StorePolicyConfig(
                store_id="T15",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.10,
                remaining_approved_cap=500.0,
            ),
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
                l0_reference_daily_spend=0.0,
            ),
        ),
    )
    assert snap.q1_status.status_quo.rem_spend_plan == 0.0
    sc = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert sc.scale_hurdles is None


def test_16_scale_hurdles_obs_gmv_zero_obs_spend_positive() -> None:
    # Prior month gives valid positive high_spend_kappa, while current month has obs_gmv=0, obs_spend>0
    rows = [
        CanonicalDailyRow(
            date=date(2025, 11, d),
            gmv_local=1000.0,
            gr_local=1000.0,
            spend_ad=100.0,
            ad_gr_ad=800.0,
            attr_share=0.8,
        )
        for d in range(25, 31)
    ] + [
        CanonicalDailyRow(
            date=date(2025, 12, d),
            gmv_local=0.0,
            gr_local=0.0,
            spend_ad=50.0,
            ad_gr_ad=0.0,
            attr_share=0.0,
        )
        for d in range(1, 6)
    ]
    table = RawCanonicalTable(store_id="T16", local_currency="USD", ad_currency="USD", rows=rows)
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 5),
            policy=StorePolicyConfig(
                store_id="T16",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.10,
                remaining_approved_cap=1000.0,
            ),
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
                l0_reference_daily_spend=50.0,
            ),
        ),
    )
    assert snap.q1_status.obs_gmv == 0.0
    assert snap.q1_status.obs_spend == 250.0
    assert snap.q1_status.obs_fee_ratio is None
    assert snap.q2_feasibility.verdict == "INFEASIBLE"
    sc = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert sc.scale_hurdles is not None
    for h in sc.scale_hurdles:
        assert math.isfinite(h.rem_spend)
        assert math.isfinite(h.req_plat_roi)
        assert h.req_plat_roi > 0.0


# ---------------------------------------------------------------------------
# Group 4: Concave diminishing-returns stress sanity (2 scenarios)
# ---------------------------------------------------------------------------


def test_17_concave_dgp_throttle_max85_vs_midpoint() -> None:
    g0, k_val, s0 = 300.0, 600.0, 40.0
    table = _make_concave_table(n_days=22, g0=g0, k_val=k_val, s0=s0, noise_std=0.03)
    tau = date(2025, 12, 22)
    horizon_h = 31 - 22

    chosen = None
    for rho_bp in range(85, 180, 2):
        rho = rho_bp / 1000.0
        snap = evaluate(
            table,
            EvaluateRequest(
                decision_date=tau,
                policy=StorePolicyConfig(
                    store_id="SYNTH_CONCAVE",
                    local_currency="USD",
                    ad_currency="USD",
                    target_fee_ratio=rho,
                    remaining_approved_cap=4000.0,
                ),
            ),
        )
        if snap.q2_feasibility.verdict != "FEASIBLE" or snap.q3_actions.status_quo_feasible:
            continue
        th = next(a for a in snap.q3_actions.actions if a.action_type == "THROTTLE")
        if (
            th.feasible
            and th.rem_spend_lo is not None
            and th.rem_spend_hi is not None
            and th.recommended_rem_spend is not None
        ):
            chosen = (snap, th, rho)
            break

    assert chosen is not None
    snap, th, rho = chosen
    assert th.rem_spend_lo is not None and th.rem_spend_hi is not None
    assert th.recommended_rem_spend is not None
    mid_s = 0.5 * (th.rem_spend_lo + th.rem_spend_hi)
    assert th.recommended_rem_spend >= mid_s

    def _realized_fr(s_rem: float) -> float:
        s_day = s_rem / float(horizon_h)
        g_rem = float(horizon_h) * (g0 + k_val * math.log1p(s_day / s0))
        return (snap.q1_status.obs_spend + s_rem) / (snap.q1_status.obs_gmv + g_rem)

    fr_max85 = _realized_fr(th.recommended_rem_spend)
    fr_mid = _realized_fr(mid_s)
    assert math.isfinite(fr_max85) and math.isfinite(fr_mid)
    # No catastrophic overshoot under concave diminishing returns
    assert fr_max85 <= rho * 1.15


def test_18_concave_dgp_scale_bounded_by_approved_cap() -> None:
    table = _make_concave_table(n_days=22, g0=300.0, k_val=600.0, s0=40.0, noise_std=0.03)
    approved_cap = 1800.0
    snap = evaluate(
        table,
        EvaluateRequest(
            decision_date=date(2025, 12, 22),
            policy=StorePolicyConfig(
                store_id="SYNTH_CONCAVE",
                local_currency="USD",
                ad_currency="USD",
                target_fee_ratio=0.14,
                remaining_approved_cap=approved_cap,
            ),
        ),
    )
    sc = next(a for a in snap.q3_actions.actions if a.action_type == "SCALE")
    assert sc.feasible is True
    assert sc.recommended_rem_spend is not None
    assert math.isfinite(sc.recommended_rem_spend)
    assert snap.q1_status.status_quo.rem_spend_plan < sc.recommended_rem_spend <= approved_cap
