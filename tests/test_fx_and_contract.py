"""
Frozen black-box referee suite: data contract, Tier 3 isolation, causal cold-start,
FX self-calibration, L2 pure-ops history, 3-state budgets, and L0 downgrade/intersection.

Depends ONLY on `src/schemas/` and frozen external ports (`ExcelCsvAdapter`, `solver.evaluate`).
Aligned with DEV_TEST_PROTOCOL.md (v1.0), DATA_CONTRACT.md (v1.4), and MATH_SPEC.md (v1.5).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.adapters.excel_csv_adapter import TIER3_FORBIDDEN_SHEETS, ExcelCsvAdapter
from src.engine.solver import evaluate
from src.schemas import (
    CanonicalDailyRow,
    FxCalibrationError,
    L0ScenarioPoint,
    RawCanonicalTable,
    Tier3SheetForbiddenError,
)
from tests.conftest import (
    assert_finite_json_payload,
    get_action_card,
    make_default_policy,
    make_request,
    make_synthetic_bilateral_month,
    make_synthetic_l2_history,
)


# ---------------------------------------------------------------------------
# 1. Tier 3 Dirty-Sheet Isolation & Adapter Red-Line Enforcement
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sheet_name", sorted(TIER3_FORBIDDEN_SHEETS))
def test_tier3_sheets_explicitly_rejected(raw_data_paths, sheet_name: str) -> None:
    """Explicitly requesting any Tier 3 prototype sheet MUST raise Tier3SheetForbiddenError."""
    adapter = ExcelCsvAdapter()
    with pytest.raises(Tier3SheetForbiddenError):
        adapter.load_excel(raw_data_paths["dec_excel"], sheet_name=sheet_name)


def test_adapter_auto_skips_tier3_and_emits_no_tau_derived_fields(raw_data_paths) -> None:
    """
    Auto-loading Dec prototype workbook:
    1) Loads only '数据源' (31 rows), skips all 4 Tier 3 sheets and records them in IngestAudit.
    2) CanonicalDailyRow forbids tau-dependent fields (is_cold_start / fx_local_per_ad).
    3) Tier 2 tail (Dec 28-31) preserves GMV & spend with optional ad_gr/attr_share as None.
    4) Promo calendar loads 30 dates and ignores empty spend_lo/spend_hi.
    """
    adapter = ExcelCsvAdapter()
    table, audit = adapter.load_excel(raw_data_paths["dec_excel"])

    assert len(table.rows) == 31
    assert set(audit.skipped_tier3_sheets) >= TIER3_FORBIDDEN_SHEETS
    assert table.rows[0].date == date(2025, 12, 1)
    assert table.rows[-1].date == date(2025, 12, 31)

    row_fields = set(CanonicalDailyRow.model_fields.keys())
    assert "is_cold_start" not in row_fields
    assert "fx_local_per_ad" not in row_fields

    tail_rows = [r for r in table.rows if r.date >= date(2025, 12, 28)]
    assert len(tail_rows) == 4
    for r in tail_rows:
        assert r.gmv_local > 0
        assert r.spend_ad is not None and r.spend_ad >= 0
        assert r.ad_gr_ad is None
        assert r.attr_share is None

    promo_map = adapter.load_promo_calendar(raw_data_paths["promo_csv"])
    assert len(promo_map) == 30
    assert promo_map[date(2025, 12, 12)] == 1
    assert promo_map.get(date(2025, 12, 1), 0) == 0


# ---------------------------------------------------------------------------
# 2. Causal Cold-Start Detection (Black-Box via solver.evaluate & audit_trace)
# ---------------------------------------------------------------------------


def test_causal_cold_start_exact_streak_and_no_future_leakage() -> None:
    """
    Mirror the real 2025-08-01..11 cold-start pattern (days 1..6 zero, day 7 isolated 1 order,
    days 8..11 zero, days 12..30 positive) on a bilateral store and verify strictly black-box:
    - At tau = day 12 or 13 (< 3 consecutive positive days): non_promo_days_used == 0, L0.
    - At tau = day 14 (3-day streak completes on 12,13,14): non_promo_days_used == 3 (day 7 stays excluded!).
    - At tau = day 18 (7 active non-cold-start days 12..18): routes to L1 (non_promo_days_used == 7).
    - Rescaling all amounts by 1e-6 yields identical cold-start count (scale-agnostic).
    """
    rows: list[CanonicalDailyRow] = []
    for d in range(1, 31):
        if d <= 6 or (8 <= d <= 11):
            gmv, spend = 0.0, 0.0
        elif d == 7:
            gmv, spend = 5.0, 1.0  # isolated single positive day
        else:
            spend = 50.0 + 10.0 * (d % 5)
            gmv = 200.0 + 6.0 * spend
        rows.append(
            CanonicalDailyRow(
                date=date(2025, 8, d),
                gmv_local=gmv,
                gr_local=gmv,
                refund_local=0.0,
                spend_ad=spend,
                ad_gr_ad=gmv,
                attr_share=1.0 if gmv > 0 else 0.0,
                is_promo=0,
            )
        )
    tbl = RawCanonicalTable(
        store_id="ColdStart_Store", local_currency="USD", ad_currency="USD", rows=rows
    )
    pol = make_default_policy(local_currency="USD", ad_currency="USD", monthly_budget_quota=3000.0)
    l0_pt = [L0ScenarioPoint(g0=100.0, m=5.0)]

    # Before 3rd consecutive positive day (Aug 12 & Aug 13): zero non-cold-start days
    snap12 = evaluate(tbl, make_request(date(2025, 8, 12), pol, l0_manual_scenarios=l0_pt))
    snap13 = evaluate(tbl, make_request(date(2025, 8, 13), pol, l0_manual_scenarios=l0_pt))
    assert snap12.meta.capability_tier == "L0"
    assert snap12.audit_trace.non_promo_days_used == 0
    assert snap13.meta.capability_tier == "L0"
    assert snap13.audit_trace.non_promo_days_used == 0

    # On Aug 14, streak (12, 13, 14) completes -> exactly 3 days (isolated Aug 7 excluded!)
    snap14 = evaluate(tbl, make_request(date(2025, 8, 14), pol, l0_manual_scenarios=l0_pt))
    assert snap14.meta.capability_tier == "L0"
    assert snap14.meta.l0_reason == "INSUFFICIENT_NON_PROMO_DAYS"
    assert snap14.audit_trace.non_promo_days_used == 3

    # On Aug 18, 7 consecutive non-cold-start days (12..18) -> unlocks L1
    snap18 = evaluate(tbl, make_request(date(2025, 8, 18), pol))
    assert snap18.meta.capability_tier == "L1"
    assert snap18.audit_trace.non_promo_days_used == 7

    # Scale invariance: 1e-6 scaling preserves exact cold-start detection
    tiny_rows = [
        r.model_copy(
            update={
                "gmv_local": r.gmv_local * 1e-6,
                "gr_local": r.gr_local * 1e-6,
                "spend_ad": r.spend_ad * 1e-6,
                "ad_gr_ad": r.ad_gr_ad * 1e-6,
            }
        )
        for r in rows
    ]
    tiny_tbl = tbl.model_copy(update={"rows": tiny_rows})
    snap14_tiny = evaluate(tiny_tbl, make_request(date(2025, 8, 14), pol, l0_manual_scenarios=l0_pt))
    assert snap14_tiny.audit_trace.non_promo_days_used == 3


# ---------------------------------------------------------------------------
# 3. Leak-Free FX Self-Calibration & Outlier Protection (Black-Box via evaluate)
# ---------------------------------------------------------------------------


def test_fx_calibration_real_dec_and_jan_outlier_exclusion(raw_data_paths) -> None:
    """
    1) Real Dec 2025 at tau = Dec 27 (27 valid days): median FX ~ 26,347.87 VND/USD.
    2) Real Jan 2026 at tau = Jan 11: 2026-01-01 (attr_share=0.012 < 0.20, raw FX ~ 43,844)
       MUST be excluded -> valid_days_used == 10, median FX ~ 26,281.95 VND/USD.
    """
    adapter = ExcelCsvAdapter()
    dec_tbl, _ = adapter.load_excel(raw_data_paths["dec_excel"])
    jan_tbl, _ = adapter.load_excel(raw_data_paths["jan_excel"])
    promo_map = adapter.load_promo_calendar(raw_data_paths["promo_csv"])
    dec_merged = adapter.merge_tables([dec_tbl], promo_calendar=promo_map)
    jan_merged = adapter.merge_tables([jan_tbl], promo_calendar=promo_map)
    policy = make_default_policy(local_currency="VND", ad_currency="USD", monthly_budget_quota=4500.0)

    snap_dec = evaluate(dec_merged, make_request(date(2025, 12, 27), policy))
    fx_dec = snap_dec.meta.fx_calibration
    assert fx_dec.method == "ROBUST_MEDIAN_NATIVE"
    assert fx_dec.valid_days_used == 27
    assert fx_dec.fallback_warning is False
    assert fx_dec.rate_local_per_ad == pytest.approx(26347.87, abs=2.0)

    snap_jan = evaluate(jan_merged, make_request(date(2026, 1, 11), policy))
    fx_jan = snap_jan.meta.fx_calibration
    assert fx_jan.method == "ROBUST_MEDIAN_NATIVE"
    assert fx_jan.valid_days_used == 10
    assert fx_jan.fallback_warning is False
    assert fx_jan.rate_local_per_ad == pytest.approx(26281.95, abs=2.0)


def test_fx_calibration_fallback_chain_and_error() -> None:
    """
    Verify FX fallback order via solver.evaluate():
    1) Current month < 3 high-confidence days (attr_share < 0.20 excluded) -> FALLBACK_PREV_MONTH.
    2) No previous valid month + user fallback_fx_rate -> FALLBACK_USER_RATE.
    3) Neither available -> raises FxCalibrationError.
    """
    dec_tbl = make_synthetic_bilateral_month(year=2025, month=12, fx_rate=26500.0, seed=701)
    jan_rows = [
        CanonicalDailyRow(
            date=date(2026, 1, 1),
            gmv_local=15_000_000.0,
            gr_local=16_000_000.0,
            spend_ad=0.0,
            ad_gr_ad=8.0,  # implies 100,000 VND/USD!
            attr_share=0.05,
        ),
        CanonicalDailyRow(
            date=date(2026, 1, 2),
            gmv_local=26_000_000.0,
            gr_local=28_000_000.0,
            spend_ad=100.0,
            ad_gr_ad=28_000_000.0 * 0.85 / 26100.0,
            attr_share=0.85,
        ),
        CanonicalDailyRow(
            date=date(2026, 1, 3),
            gmv_local=26_000_000.0,
            gr_local=28_000_000.0,
            spend_ad=110.0,
            ad_gr_ad=28_000_000.0 * 0.88 / 26100.0,
            attr_share=0.88,
        ),
    ]
    tbl_with_prev = RawCanonicalTable(
        store_id="FX_Store", local_currency="VND", ad_currency="USD", rows=dec_tbl.rows + jan_rows
    )
    tbl_jan_only = RawCanonicalTable(
        store_id="FX_Store", local_currency="VND", ad_currency="USD", rows=jan_rows
    )
    l0_pt = [L0ScenarioPoint(g0=500.0, m=6.0)]
    pol_no_fx = make_default_policy(local_currency="VND", ad_currency="USD", monthly_budget_quota=4000.0)

    # Fallback to previous valid month (26500.0)
    snap_prev = evaluate(tbl_with_prev, make_request(date(2026, 1, 3), pol_no_fx, l0_manual_scenarios=l0_pt))
    assert snap_prev.meta.fx_calibration.method == "FALLBACK_PREV_MONTH"
    assert snap_prev.meta.fx_calibration.fallback_warning is True
    assert snap_prev.meta.fx_calibration.rate_local_per_ad == pytest.approx(26500.0, rel=1e-5)

    # Fallback to user rate (25900.0)
    pol_user_fx = make_default_policy(
        local_currency="VND", ad_currency="USD", fallback_fx_rate=25900.0, monthly_budget_quota=4000.0
    )
    snap_user = evaluate(tbl_jan_only, make_request(date(2026, 1, 3), pol_user_fx, l0_manual_scenarios=l0_pt))
    assert snap_user.meta.fx_calibration.method == "FALLBACK_USER_RATE"
    assert snap_user.meta.fx_calibration.fallback_warning is True
    assert snap_user.meta.fx_calibration.rate_local_per_ad == pytest.approx(25900.0, rel=1e-9)

    # Neither available -> FxCalibrationError
    with pytest.raises(FxCalibrationError):
        evaluate(tbl_jan_only, make_request(date(2026, 1, 3), pol_no_fx, l0_manual_scenarios=l0_pt))


# ---------------------------------------------------------------------------
# 4. L2 Pure-Ops History Compatibility & Month FE Exchange-Rate Absorption
# ---------------------------------------------------------------------------


def test_l2_pure_ops_history_zero_nan_and_month_fe_absorption() -> None:
    """
    Pure black-box verification of MATH_SPEC.md §4.1:
    1) Aug-Nov pure-ops local history + Dec bilateral routes to L2 with zero NaNs.
    2) Multiplying a single pure-ops historical month's local GMV by 1.35x MUST be
       exact-absorbed by month fixed effect alpha_m -> entire DecisionSnapshot (including
       L2 DOW psi weights in Q4 daily_allocation_plan) matches within 1e-9!
    3) Over 7 consecutive non-promo days in remaining window, geometric mean of L2 psi == 1.0.
    """
    tbl_base = make_synthetic_l2_history(seed=801, dec_promo_days=(8, 9, 10, 11, 12, 13))
    tbl_shifted = make_synthetic_l2_history(
        seed=801,
        dec_promo_days=(8, 9, 10, 11, 12, 13),
        month_local_scale_overrides={(2025, 10): 1.35},
    )
    dt = date(2025, 12, 20)
    pol = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=4800.0)

    snap_base = evaluate(tbl_base, make_request(dt, pol))
    snap_shifted = evaluate(tbl_shifted, make_request(dt, pol))

    assert_finite_json_payload(snap_base.model_dump(mode="json"))
    assert snap_base.meta.capability_tier == "L2"
    assert snap_shifted.meta.capability_tier == "L2"

    # Month FE absorption: shifting Oct local GMV leaves all Dec L2 estimates & psi identical
    assert snap_shifted.audit_trace.wls_slope_raw == pytest.approx(
        snap_base.audit_trace.wls_slope_raw, abs=1e-9
    )
    assert snap_shifted.audit_trace.promo_multiplier_used == pytest.approx(
        snap_base.audit_trace.promo_multiplier_used, abs=1e-9
    )
    assert snap_shifted.q1_status.status_quo.fee_ratio_p50 == pytest.approx(
        snap_base.q1_status.status_quo.fee_ratio_p50, abs=1e-9
    )
    for a, b in zip(snap_base.q4_pivot.daily_allocation_plan, snap_shifted.q4_pivot.daily_allocation_plan):
        assert b.psi == pytest.approx(a.psi, abs=1e-9)
        assert b.spend == pytest.approx(a.spend, abs=1e-9)

    # Geometric mean of 7 consecutive non-promo days (Dec 21..27) equals 1.0
    seven_psis = [item.psi for item in snap_base.q4_pivot.daily_allocation_plan[:7]]
    assert float(np.exp(np.mean(np.log(seven_psis)))) == pytest.approx(1.0, abs=1e-9)


# ---------------------------------------------------------------------------
# 5. Config Currency Conversion, Quota Precedence & 3-State Budget Boundaries
# ---------------------------------------------------------------------------


def test_config_currency_conversion_and_quota_ratio_rules() -> None:
    """
    1) Supplying B_quota / target_gmv_ref in local_currency vs ad_currency yields identical snapshot.
    2) Auto-computing B_quota via monthly_budget_quota_ratio from pure-ops Nov converts via e_{m,tau}.
    3) Explicit monthly_budget_quota takes precedence over monthly_budget_quota_ratio.
    4) Missing full prior month degrades monthly_budget_quota_ratio to unconfirmed budget.
    """
    fx = 26000.0
    table = make_synthetic_l2_history(fx_rate=fx, seed=802)
    dt = date(2025, 12, 20)

    pol_usd = make_default_policy(
        target_fee_ratio=0.10,
        target_gmv_ref=50000.0,
        target_gmv_currency="USD",
        monthly_budget_quota=4500.0,
        budget_currency="USD",
    )
    pol_vnd = make_default_policy(
        target_fee_ratio=0.10,
        target_gmv_ref=50000.0 * fx,
        target_gmv_currency="VND",
        monthly_budget_quota=4500.0 * fx,
        budget_currency="VND",
    )
    snap_usd = evaluate(table, make_request(dt, pol_usd))
    snap_vnd = evaluate(table, make_request(dt, pol_vnd))

    assert snap_vnd.meta.budget_state.monthly_budget_quota == pytest.approx(
        snap_usd.meta.budget_state.monthly_budget_quota, rel=1e-5
    )
    assert snap_vnd.q4_pivot.target_gmv_progress_mid == pytest.approx(
        snap_usd.q4_pivot.target_gmv_progress_mid, rel=1e-5
    )

    # Auto quota via alpha_quota = 0.10 from pure-ops Nov local GMV
    nov_local_gmv = sum(r.gmv_local for r in table.rows if r.date.year == 2025 and r.date.month == 11)
    pol_auto = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=None, monthly_budget_quota_ratio=0.10
    )
    snap_auto = evaluate(table, make_request(dt, pol_auto))
    expected_quota_usd = 0.10 * nov_local_gmv / snap_auto.meta.fx_calibration.rate_local_per_ad
    assert snap_auto.meta.budget_state.monthly_budget_quota == pytest.approx(expected_quota_usd, rel=1e-5)
    assert snap_auto.meta.budget_state.budget_confirmed is True

    # Precedence: explicit monthly_budget_quota overrides monthly_budget_quota_ratio
    pol_both = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=4200.0, monthly_budget_quota_ratio=0.50
    )
    snap_both = evaluate(table, make_request(dt, pol_both))
    assert snap_both.meta.budget_state.monthly_budget_quota == pytest.approx(4200.0, rel=1e-9)

    # Missing full prior month degrades monthly_budget_quota_ratio to unconfirmed budget
    dec_only = make_synthetic_bilateral_month(year=2025, month=12, seed=802)
    snap_no_prior = evaluate(dec_only, make_request(dt, pol_auto))
    assert snap_no_prior.meta.budget_state.monthly_budget_quota is None
    assert snap_no_prior.meta.budget_state.budget_confirmed is False


def test_three_state_budget_boundaries_and_unconfirmed_lock() -> None:
    """
    Verify all budget configuration states in MATH_SPEC.md §2.1:
    - Unconfirmed (both None): cap = soft = S_rem^sq, SCALE locked, Q4 blocked.
    - S_cap only: soft = cap = S_cap, budget_confirmed = True, Q4 unblocked.
    - Explicit S_cap = 0.0: Q4 blocked with BUDGET_UNCONFIRMED_OR_ZERO.
    """
    table = make_synthetic_bilateral_month(seed=803)
    dt = date(2025, 12, 20)

    pol_unconf = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=None, remaining_approved_cap=None
    )
    snap_unconf = evaluate(table, make_request(dt, pol_unconf))
    s_sq = snap_unconf.q1_status.status_quo.rem_spend_plan
    assert snap_unconf.meta.budget_state.budget_confirmed is False
    assert snap_unconf.meta.budget_state.scale_locked_by_unconfirmed_budget is True
    assert snap_unconf.meta.budget_state.effective_search_cap == pytest.approx(s_sq, rel=1e-9)
    assert snap_unconf.meta.budget_state.remaining_soft_budget == pytest.approx(s_sq, rel=1e-9)
    assert get_action_card(snap_unconf, "SCALE").feasible is False
    assert snap_unconf.q4_pivot.blocked_reason == "BUDGET_UNCONFIRMED_OR_ZERO"
    assert snap_unconf.q4_pivot.daily_allocation_plan == []

    pol_cap_only = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=None, remaining_approved_cap=2500.0
    )
    snap_cap = evaluate(table, make_request(dt, pol_cap_only))
    assert snap_cap.meta.budget_state.budget_confirmed is True
    assert snap_cap.meta.budget_state.scale_locked_by_unconfirmed_budget is False
    assert snap_cap.meta.budget_state.remaining_soft_budget == pytest.approx(2500.0)
    assert snap_cap.meta.budget_state.effective_search_cap == pytest.approx(2500.0)
    assert snap_cap.q4_pivot.blocked_reason is None
    assert len(snap_cap.q4_pivot.daily_allocation_plan) == snap_cap.meta.remaining_days

    pol_zero = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=None, remaining_approved_cap=0.0
    )
    snap_zero = evaluate(table, make_request(dt, pol_zero))
    assert snap_zero.q4_pivot.blocked_reason == "BUDGET_UNCONFIRMED_OR_ZERO"
    assert snap_zero.q4_pivot.daily_allocation_plan == []


# ---------------------------------------------------------------------------
# 6. Synthetic Exact Recovery of b1_hat and Spend-Controlled psi_promo_hat
# ---------------------------------------------------------------------------


def test_synthetic_noiseless_recovery_no_promo_and_confounded_promo() -> None:
    """
    1) Noiseless data with true promo_lift = 1.0 & 1.6x spend boost on promo days ->
       recovers exact b1_hat and promo_multiplier_used == 1.0 (< 1e-6).
    2) Noiseless data with true promo_lift = 1.35 & 1.6x spend boost on promo days ->
       recovers exact b1_hat and promo_multiplier_used == 1.35 (< 1e-6) without double-counting.
    """
    true_b1 = 6.25
    pol = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=5000.0)
    dt = date(2025, 12, 22)

    tbl_null = make_synthetic_bilateral_month(
        g0_usd=450.0,
        slope_b1=true_b1,
        promo_days=(8, 9, 10, 11, 12),
        promo_lift=1.0,
        promo_spend_boost=1.60,
        noise_std_rel=0.0,
        seed=901,
    )
    snap_null = evaluate(tbl_null, make_request(dt, pol))
    assert snap_null.audit_trace.wls_slope_raw == pytest.approx(true_b1, abs=1e-6)
    assert snap_null.audit_trace.promo_multiplier_source == "SPEND_CONTROLLED_WLS"
    assert snap_null.audit_trace.promo_multiplier_used == pytest.approx(1.0, abs=1e-6)

    tbl_lift = make_synthetic_bilateral_month(
        g0_usd=450.0,
        slope_b1=true_b1,
        promo_days=(8, 9, 10, 11, 12),
        promo_lift=1.35,
        promo_spend_boost=1.60,
        noise_std_rel=0.0,
        seed=902,
    )
    snap_lift = evaluate(tbl_lift, make_request(dt, pol))
    assert snap_lift.audit_trace.wls_slope_raw == pytest.approx(true_b1, abs=1e-6)
    assert snap_lift.audit_trace.promo_multiplier_source == "SPEND_CONTROLLED_WLS"
    assert snap_lift.audit_trace.promo_multiplier_used == pytest.approx(1.35, abs=1e-6)


# ---------------------------------------------------------------------------
# 7. Non-Positive Slope Downgrade (b1_hat <= 0) & m=0 Gate (MATH_SPEC R1)
# ---------------------------------------------------------------------------


def test_non_positive_slope_downgrades_to_l0_and_blocks_scale_and_q4() -> None:
    """
    When non-promo WLS estimates b1_hat <= 0:
    - Auto-downgrades to L0 with l0_reason = 'NON_POSITIVE_SLOPE'.
    - l0_slider_reference exposes g_bar_w, s_bar_w, m_range = (0.0, m_max).
    - Default single-point Omega_L0 = {(G_bar_w, 0)} blocks SCALE ('SCALE_BLOCKED_ZERO_SLOPE')
      and blocks Q4 ('ZERO_MARGINAL_RETURN', daily_allocation_plan == []).
    - Supplying manual positive m > 0 unblocks Q4 cleanly.
    """
    tbl_neg = make_synthetic_bilateral_month(
        g0_usd=2000.0,
        slope_b1=-2.5,
        spend_mean_usd=120.0,
        spend_amp_usd=40.0,
        promo_days=(),
        noise_std_rel=0.0,
        seed=903,
    )
    pol = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=5000.0, remaining_approved_cap=2000.0
    )
    dt = date(2025, 12, 20)

    snap_deg = evaluate(tbl_neg, make_request(dt, pol))
    assert_finite_json_payload(snap_deg.model_dump(mode="json"))
    assert snap_deg.meta.capability_tier == "L0"
    assert snap_deg.meta.is_deterministic_l0 is True
    assert snap_deg.meta.l0_reason == "NON_POSITIVE_SLOPE"
    assert snap_deg.meta.l0_slider_reference is not None
    assert snap_deg.meta.l0_slider_reference.g_bar_w > 0
    assert snap_deg.meta.l0_slider_reference.m_range[0] == 0.0
    assert snap_deg.meta.l0_slider_reference.m_range[1] > 0.0

    scale_card = get_action_card(snap_deg, "SCALE")
    assert scale_card.feasible is False
    assert "SCALE_BLOCKED_ZERO_SLOPE" in scale_card.friction_flags
    assert snap_deg.q4_pivot.blocked_reason == "ZERO_MARGINAL_RETURN"
    assert snap_deg.q4_pivot.daily_allocation_plan == []

    g_bar = snap_deg.meta.l0_slider_reference.g_bar_w
    snap_override = evaluate(
        tbl_neg, make_request(dt, pol, l0_manual_scenarios=[L0ScenarioPoint(g0=g_bar * 0.5, m=5.0)])
    )
    assert snap_override.q4_pivot.blocked_reason is None
    assert len(snap_override.q4_pivot.daily_allocation_plan) == snap_override.meta.remaining_days


# ---------------------------------------------------------------------------
# 8. L0 Cross-Scenario Intersection Verdict (MATH_SPEC §5 Q2, D6)
# ---------------------------------------------------------------------------


def test_l0_cross_scenario_intersection_verdict() -> None:
    """
    L0 verdict checks COMMON intersection across Omega_L0:
    - Disjoint individually-feasible intervals -> BORDERLINE (l0_common_feasible == False).
    - Non-empty common intersection -> FEASIBLE (l0_common_feasible == True).
    - All empty -> INFEASIBLE.
    """
    rows = [
        CanonicalDailyRow(
            date=date(2025, 11, d),
            gmv_local=475.0,
            gr_local=475.0,
            refund_local=0.0,
            spend_ad=50.0,
            ad_gr_ad=475.0,
            attr_share=1.0,
            is_promo=1 if d <= 20 else 0,
        )
        for d in range(1, 31)
    ]
    tbl = RawCanonicalTable(
        store_id="L0_Intersection_Store", local_currency="USD", ad_currency="USD", rows=rows
    )
    pol = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.10, monthly_budget_quota=2000.0
    )
    dt = date(2025, 11, 20)

    disjoint = [
        L0ScenarioPoint(g0=200.0, m=5.0),   # [0, 300]
        L0ScenarioPoint(g0=100.0, m=7.0),   # [0, 166.67]
        L0ScenarioPoint(g0=0.0, m=10.8),    # [625, 1000]
    ]
    snap_border = evaluate(
        tbl, make_request(dt, pol, l0_manual_scenarios=disjoint, l0_reference_daily_spend=50.0)
    )
    assert snap_border.meta.is_deterministic_l0 is True
    assert snap_border.q2_feasibility.verdict == "BORDERLINE"
    assert snap_border.q2_feasibility.l0_common_feasible is False
    assert snap_border.q2_feasibility.reason_code == "L0_PARTIAL_SCENARIO_FEASIBLE"

    common = [
        L0ScenarioPoint(g0=200.0, m=5.0),   # [0, 300]
        L0ScenarioPoint(g0=100.0, m=7.0),   # [0, 166.67]
        L0ScenarioPoint(g0=120.0, m=8.0),   # [0, 350]
    ]
    snap_feas = evaluate(
        tbl, make_request(dt, pol, l0_manual_scenarios=common, l0_reference_daily_spend=50.0)
    )
    assert snap_feas.q2_feasibility.verdict == "FEASIBLE"
    assert snap_feas.q2_feasibility.l0_common_feasible is True
    assert snap_feas.q2_feasibility.reason_code == "L0_COMMON_FEASIBLE"
    throt = get_action_card(snap_feas, "THROTTLE")
    assert throt.feasible is True
    assert throt.rem_spend_hi == pytest.approx(50.0 / 0.3, rel=1e-4)

    infeas = [
        L0ScenarioPoint(g0=0.0, m=5.0),
        L0ScenarioPoint(g0=0.0, m=7.0),
        L0ScenarioPoint(g0=0.0, m=9.0),
    ]
    snap_infeas = evaluate(
        tbl, make_request(dt, pol, l0_manual_scenarios=infeas, l0_reference_daily_spend=50.0)
    )
    assert snap_infeas.q2_feasibility.verdict == "INFEASIBLE"
    assert snap_infeas.q2_feasibility.l0_common_feasible is False
    assert snap_infeas.q2_feasibility.reason_code == "L0_INFEASIBLE"


# ---------------------------------------------------------------------------
# 9. Tier 2 Paired Mask P_tau, Multi-Channel Spend & Refund Toggle
# ---------------------------------------------------------------------------


def test_tier2_paired_mask_coverage_and_accounting_identity(raw_data_paths) -> None:
    """
    On real Dec 2025 data:
    - tau = Dec 20: paired_coverage_days == obs_total_days == 20,
      exact identity obs_fee_ratio == 1 / (obs_plat_roi * obs_kappa) (< 1e-12).
    - tau = Dec 30: obs_total_days == 30, paired_coverage_days == 27;
      obs_spend/obs_gmv include Dec 28-30 while obs_plat_roi/obs_kappa match Dec 27 paired sum ratios.
    """
    adapter = ExcelCsvAdapter()
    dec_tbl, _ = adapter.load_excel(raw_data_paths["dec_excel"])
    promo_map = adapter.load_promo_calendar(raw_data_paths["promo_csv"])
    merged = adapter.merge_tables([dec_tbl], promo_calendar=promo_map)
    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=4500.0)

    snap20 = evaluate(merged, make_request(date(2025, 12, 20), policy))
    assert_finite_json_payload(snap20.model_dump(mode="json"))
    assert snap20.q1_status.obs_total_days == 20
    assert snap20.q1_status.paired_coverage_days == 20
    assert snap20.q1_status.obs_fee_ratio == pytest.approx(
        1.0 / (snap20.q1_status.obs_plat_roi * snap20.q1_status.obs_kappa), abs=1e-12
    )

    snap27 = evaluate(merged, make_request(date(2025, 12, 27), policy))
    snap30 = evaluate(merged, make_request(date(2025, 12, 30), policy))
    assert_finite_json_payload(snap30.model_dump(mode="json"))
    assert snap30.q1_status.obs_total_days == 30
    assert snap30.q1_status.paired_coverage_days == 27
    assert snap30.q1_status.obs_spend > snap27.q1_status.obs_spend
    assert snap30.q1_status.obs_gmv > snap27.q1_status.obs_gmv
    assert snap30.q1_status.obs_plat_roi == pytest.approx(snap27.q1_status.obs_plat_roi, rel=1e-9)
    assert snap30.q1_status.obs_kappa == pytest.approx(snap27.q1_status.obs_kappa, rel=1e-9)


def test_multichannel_spend_sum_and_refund_deduction_toggle() -> None:
    """
    1) Splitting spend across spend_ad + spend_other_ad yields identical results to combined spend_ad.
    2) deduct_refund_in_gmv=True lowers obs_gmv and raises obs_fee_ratio.
    """
    tbl_single = make_synthetic_bilateral_month(
        local_currency="USD", ad_currency="USD", fx_rate=1.0, seed=904
    )
    split_rows = [
        r.model_copy(update={"spend_ad": r.spend_ad * 0.8, "spend_other_ad": r.spend_ad * 0.2})
        for r in tbl_single.rows
    ]
    tbl_split = tbl_single.model_copy(update={"rows": split_rows})

    pol = make_default_policy(local_currency="USD", ad_currency="USD", monthly_budget_quota=5000.0)
    dt = date(2025, 12, 20)
    snap_single = evaluate(tbl_single, make_request(dt, pol))
    snap_split = evaluate(tbl_split, make_request(dt, pol))

    assert snap_split.q1_status.obs_spend == pytest.approx(snap_single.q1_status.obs_spend, rel=1e-9)
    assert snap_split.q1_status.obs_fee_ratio == pytest.approx(
        snap_single.q1_status.obs_fee_ratio, abs=1e-9
    )

    pol_deduct = make_default_policy(
        local_currency="USD",
        ad_currency="USD",
        monthly_budget_quota=5000.0,
        deduct_refund_in_gmv=True,
    )
    snap_deduct = evaluate(tbl_single, make_request(dt, pol_deduct))
    assert snap_deduct.q1_status.obs_gmv < snap_single.q1_status.obs_gmv
    assert snap_deduct.q1_status.obs_fee_ratio > snap_single.q1_status.obs_fee_ratio
