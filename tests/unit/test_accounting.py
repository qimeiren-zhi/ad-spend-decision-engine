"""White-box unit tests for src/engine/accounting.py."""

from __future__ import annotations

from datetime import date

import pytest

from src.engine.accounting import (
    compute_accounting_metrics,
    compute_budget_state,
    compute_guardrail_domains,
    intervals_contain,
    solve_master_inequality,
)
from src.engine.fx_calibrator import CalibratedRow, ConvertedPolicyValues
from src.schemas import StorePolicyConfig


def _row(d: date, g: float, gr: float | None, s: float | None, y: float | None, attr: float | None) -> CalibratedRow:
    return CalibratedRow(
        date=d,
        g_eff_local=g,
        gr_local=gr,
        attr_share=attr,
        is_promo=0,
        is_cold_start=0,
        rate_local_per_ad=1.0 if s is not None else None,
        g_c=g if s is not None else None,
        gr_c=gr if (s is not None and gr is not None) else None,
        s_c=s,
        y_c=y,
    )


def test_paired_mask_p_tau_ignores_partial_rows():
    rows = [
        _row(date(2025, 12, 1), 1000.0, 1100.0, 100.0, 900.0, 0.8),
        _row(date(2025, 12, 2), 1000.0, 1100.0, 100.0, 900.0, 0.8),
        # Tier 2 row: ad_gr/gr/attr missing
        _row(date(2025, 12, 3), 500.0, None, 50.0, None, None),
    ]
    m = compute_accounting_metrics(rows, rows, date(2025, 12, 3), 1.0)
    assert m.obs_total_days == 3
    assert m.paired_coverage_days == 2
    assert m.obs_spend == pytest.approx(250.0)
    assert m.obs_gmv == pytest.approx(2500.0)
    assert m.obs_fee_ratio == pytest.approx(0.10)
    assert m.obs_plat_roi == pytest.approx(1800.0 / 200.0)
    assert m.obs_kappa == pytest.approx(2000.0 / 1800.0)


def test_master_inequality_four_regimes_and_zero_denominator():
    # Regime A: delta0 >= 0, m_bar < 1/rho*
    ra = solve_master_inequality(obs_spend=50.0, obs_gmv=1000.0, g_org_rem=0.0, m_bar=5.0, target_fee_ratio=0.10, search_cap=500.0)
    assert ra.regime == "A"
    assert ra.delta0 == pytest.approx(50.0)
    assert ra.interval is not None
    assert ra.interval.lo == 0.0 and ra.interval.hi == pytest.approx(100.0)

    # Regime B: delta0 >= 0, m_bar >= 1/rho*
    rb = solve_master_inequality(obs_spend=50.0, obs_gmv=1000.0, g_org_rem=0.0, m_bar=12.0, target_fee_ratio=0.10, search_cap=500.0)
    assert rb.regime == "B"
    assert rb.interval is not None and rb.interval.hi == 500.0

    # Regime C1: delta0 < 0, m_bar > 1/rho*
    rc1 = solve_master_inequality(obs_spend=150.0, obs_gmv=1000.0, g_org_rem=0.0, m_bar=15.0, target_fee_ratio=0.10, search_cap=500.0)
    assert rc1.regime == "C1"
    assert rc1.interval is not None
    assert rc1.interval.lo == pytest.approx(100.0) and rc1.interval.hi == 500.0

    # Regime C2: delta0 < 0, m_bar <= 1/rho*
    rc2 = solve_master_inequality(obs_spend=150.0, obs_gmv=1000.0, g_org_rem=0.0, m_bar=8.0, target_fee_ratio=0.10, search_cap=500.0)
    assert rc2.regime == "C2"
    assert rc2.interval is None

    # Zero-denominator: G_obs + G_org_rem == 0 excludes S_rem = 0
    rz_empty = solve_master_inequality(obs_spend=0.0, obs_gmv=0.0, g_org_rem=0.0, m_bar=5.0, target_fee_ratio=0.10, search_cap=100.0)
    assert rz_empty.interval is None

    rz_open = solve_master_inequality(obs_spend=0.0, obs_gmv=0.0, g_org_rem=0.0, m_bar=12.0, target_fee_ratio=0.10, search_cap=100.0)
    assert rz_open.interval is not None
    assert rz_open.interval.lo == 0.0 and rz_open.interval.lo_closed is False
    assert not rz_open.interval.contains(0.0)
    assert rz_open.interval.contains(50.0)


def test_three_state_budget_bounds():
    b1 = compute_budget_state(ConvertedPolicyValues(None, 1000.0, None), obs_spend=400.0, s_rem_sq=300.0)
    assert b1.budget_confirmed is True
    assert b1.scale_locked_by_unconfirmed_budget is False
    assert b1.remaining_soft_budget == 600.0
    assert b1.effective_search_cap == 600.0

    b2 = compute_budget_state(ConvertedPolicyValues(None, None, 800.0), obs_spend=400.0, s_rem_sq=300.0)
    assert b2.budget_confirmed is True
    assert b2.remaining_soft_budget == 800.0
    assert b2.effective_search_cap == 800.0

    b3 = compute_budget_state(ConvertedPolicyValues(None, None, None), obs_spend=400.0, s_rem_sq=300.0)
    assert b3.budget_confirmed is False
    assert b3.scale_locked_by_unconfirmed_budget is True
    assert b3.remaining_soft_budget == 300.0
    assert b3.effective_search_cap == 300.0


def test_strong_organic_store_guardrail_does_not_falsely_block():
    # Realized platform ROI = 25.0 > configured cap 20.0 -> roi_guard_cap must lift to 25.0
    rows = [_row(date(2025, 12, i), 2500.0, 2500.0, 100.0, 2500.0, 0.9) for i in range(1, 6)]
    policy = StorePolicyConfig(
        store_id="S1", local_currency="USD", ad_currency="USD", target_fee_ratio=0.10, platform_roi_cap=20.0
    )
    bstate = compute_budget_state(ConvertedPolicyValues(None, None, 2000.0), obs_spend=500.0, s_rem_sq=500.0)
    gr = compute_guardrail_domains(rows, rows, 100.0, 500.0, 500.0, 12500.0, 0.10, bstate, policy)

    assert gr.info.high_spend_plat_roi == pytest.approx(25.0)
    assert gr.info.roi_guard_cap == pytest.approx(25.0)
    # Entire expansion segment up to 2000 remains open
    assert intervals_contain(gr.c_all, 1500.0)
    assert intervals_contain(gr.c_all, 2000.0)


def test_obs_fee_ratio_is_none_when_obs_gmv_zero():
    # Per MATH_SPEC.md v1.5 §3.1 Item 1: obs_fee_ratio is None when obs_gmv == 0 even if obs_spend > 0
    rows_pos_spend = [_row(date(2025, 12, 1), 0.0, 0.0, 50.0, 0.0, 0.0)]
    m_pos = compute_accounting_metrics(rows_pos_spend, rows_pos_spend, date(2025, 12, 1), 1.0)
    assert m_pos.obs_gmv == 0.0
    assert m_pos.obs_spend == 50.0
    assert m_pos.obs_fee_ratio is None

    rows_zero_both = [_row(date(2025, 12, 1), 0.0, 0.0, 0.0, 0.0, 0.0)]
    m_zero = compute_accounting_metrics(rows_zero_both, rows_zero_both, date(2025, 12, 1), 1.0)
    assert m_zero.obs_gmv == 0.0
    assert m_zero.obs_spend == 0.0
    assert m_zero.obs_fee_ratio is None
