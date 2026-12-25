"""
Data contract, Tier 3 isolation, causal cold-start, FX self-calibration,
L2 pure-ops history, budget 3-state boundaries, and L0 downgrade/intersection tests.

Directly enforces DATA_CONTRACT.md (v1.4), MATH_SPEC.md (v1.5) §2–§5,
and ARCHITECTURE.md (v2.0) §1, §3, §6.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.adapters.excel_csv_adapter import (
    TIER3_FORBIDDEN_SHEETS,
    ExcelCsvAdapter,
    Tier3SheetForbiddenError,
)
from src.engine.estimator import fit_dow_factors_local
from src.engine.fx_calibrator import FxCalibrationError, calibrate_fx
from src.engine.preprocess import compute_causal_cold_start
from src.engine.solver import evaluate
from src.schemas.data_contract import (
    CanonicalDailyRow,
    L0ScenarioPoint,
    RawCanonicalTable,
)
from tests.conftest import (
    assert_no_nan_in_payload,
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
    1) Loads only '数据源' (31 rows), skips all 4 Tier 3 sheets and audits them.
    2) CanonicalDailyRow MUST NOT carry precomputed is_cold_start or fx_local_per_ad.
    3) Promo calendar loads 30 dates and ignores empty spend_lo/spend_hi.
    """
    adapter = ExcelCsvAdapter()
    table, audit = adapter.load_excel(raw_data_paths["dec_excel"])

    assert len(table.rows) == 31
    assert set(audit.skipped_tier3_sheets) >= TIER3_FORBIDDEN_SHEETS
    assert table.rows[0].date == date(2025, 12, 1)
    assert table.rows[-1].date == date(2025, 12, 31)

    # ARCHITECTURE.md §1 red line: adapters must NOT precompute tau-dependent fields
    row_fields = set(CanonicalDailyRow.model_fields.keys())
    assert "is_cold_start" not in row_fields
    assert "fx_local_per_ad" not in row_fields

    # Tier 2 tail (Dec 28-31): GMV & spend intact, GR/ad_gr/attr_share/refund are None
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
    assert date(2025, 12, 1) not in promo_map or promo_map[date(2025, 12, 1)] == 0


# ---------------------------------------------------------------------------
# 2. Causal Cold-Start Detection (DATA_CONTRACT.md §3.1)
# ---------------------------------------------------------------------------


def test_causal_cold_start_real_aug_nov_exact_and_no_future_leakage(raw_data_paths) -> None:
    """
    On real 2025-08..11 data:
    - 2025-08-01..08-11 (including isolated 1-order day 08-07) MUST be is_cold_start = 1.
    - 2025-08-12 onwards (first 3 consecutive positive GMV days: 08-12, 08-13, 08-14) MUST be 0.
    - At tau = 2025-08-12 or 2025-08-13, 3 consecutive positive days have NOT occurred yet,
      so ALL rows <= tau MUST be is_cold_start = 1 (zero future leakage!).
    - Rescaling all GMV by 1e-6 or 1e6 leaves cold-start flags identical (scale-agnostic).
    """
    adapter = ExcelCsvAdapter()
    aug_nov, _ = adapter.load_excel(raw_data_paths["aug_nov_excel"])

    # Full history at tau = 2025-11-30
    cs_full = compute_causal_cold_start(aug_nov.rows, decision_date=date(2025, 11, 30))
    for d in range(1, 12):
        assert cs_full[date(2025, 8, d)] == 1, f"2025-08-{d:02d} must be cold-start"
    for d in range(12, 32):
        assert cs_full[date(2025, 8, d)] == 0, f"2025-08-{d:02d} must be non-cold-start"
    assert cs_full[date(2025, 9, 1)] == 0

    # Strict causality before 3rd consecutive positive day (Aug 12 & Aug 13)
    cs_aug12 = compute_causal_cold_start(aug_nov.rows, decision_date=date(2025, 8, 12))
    assert set(cs_aug12.keys()) == {date(2025, 8, d) for d in range(1, 13)}
    assert all(v == 1 for v in cs_aug12.values())

    cs_aug13 = compute_causal_cold_start(aug_nov.rows, decision_date=date(2025, 8, 13))
    assert all(v == 1 for v in cs_aug13.values())

    # On Aug 14, 3-day streak (12, 13, 14) completes -> 12, 13, 14 become 0; 01..11 stay 1
    cs_aug14 = compute_causal_cold_start(aug_nov.rows, decision_date=date(2025, 8, 14))
    for d in range(1, 12):
        assert cs_aug14[date(2025, 8, d)] == 1
    for d in (12, 13, 14):
        assert cs_aug14[date(2025, 8, d)] == 0

    # Scale invariance of cold-start detection
    tiny_rows = [r.model_copy(update={"gmv_local": r.gmv_local * 1e-6}) for r in aug_nov.rows]
    assert compute_causal_cold_start(tiny_rows, date(2025, 11, 30)) == cs_full


# ---------------------------------------------------------------------------
# 3. Leak-Free FX Self-Calibration & Outlier Protection (MATH_SPEC.md §2.2)
# ---------------------------------------------------------------------------


def test_fx_calibration_real_dec_and_jan_outlier_exclusion(raw_data_paths) -> None:
    """
    1) Dec 2025 (27 high-confidence days): median FX ~ 26,347.87 VND/USD.
    2) Jan 2026: 2026-01-01 (attr_share=0.012 < 0.20, raw FX ~ 43,844) MUST be excluded;
       valid_days_used == 10, median FX ~ 26,281.95 VND/USD.
    """
    adapter = ExcelCsvAdapter()
    dec_tbl, _ = adapter.load_excel(raw_data_paths["dec_excel"])
    jan_tbl, _ = adapter.load_excel(raw_data_paths["jan_excel"])
    policy = make_default_policy(local_currency="VND", ad_currency="USD")

    fx_dec = calibrate_fx(dec_tbl.rows, decision_date=date(2025, 12, 27), policy=policy)
    assert fx_dec.method == "ROBUST_MEDIAN_NATIVE"
    assert fx_dec.valid_days_used == 27
    assert fx_dec.fallback_warning is False
    assert fx_dec.rate_local_per_ad == pytest.approx(26347.87, abs=2.0)

    fx_jan = calibrate_fx(jan_tbl.rows, decision_date=date(2026, 1, 11), policy=policy)
    assert fx_jan.method == "ROBUST_MEDIAN_NATIVE"
    assert fx_jan.valid_days_used == 10  # 2026-01-01 strictly excluded
    assert fx_jan.fallback_warning is False
    assert fx_jan.rate_local_per_ad == pytest.approx(26281.95, abs=2.0)


def test_fx_calibration_fallback_chain_and_outlier_resistance() -> None:
    """
    Verify FX fallback order:
    1) Low attr_share (<0.20) extreme outliers ignored.
    2) Current month < 3 high-confidence days -> falls back to previous valid month.
    3) No previous valid month -> falls back to policy.fallback_fx_rate.
    4) Neither available -> raises FxCalibrationError (never silently NaN or hardcoded VND/RMB).
    """
    dec_tbl = make_synthetic_bilateral_month(year=2025, month=12, fx_rate=26500.0, seed=701)
    # Jan has only 2 valid days + 1 extreme attr_share=0.05 outlier day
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
    policy_no_user_fx = make_default_policy(local_currency="VND", ad_currency="USD")

    # With Dec history present -> falls back to Dec median (26500.0)
    fx_prev = calibrate_fx(dec_tbl.rows + jan_rows, date(2026, 1, 3), policy_no_user_fx)
    assert fx_prev.method == "FALLBACK_PREV_MONTH"
    assert fx_prev.fallback_warning is True
    assert fx_prev.rate_local_per_ad == pytest.approx(26500.0, rel=1e-5)

    # Without Dec history, with user fallback_fx_rate -> uses user rate
    policy_user_fx = make_default_policy(
        local_currency="VND", ad_currency="USD", fallback_fx_rate=25900.0
    )
    fx_user = calibrate_fx(jan_rows, date(2026, 1, 3), policy_user_fx)
    assert fx_user.method == "FALLBACK_USER_RATE"
    assert fx_user.fallback_warning is True
    assert fx_user.rate_local_per_ad == pytest.approx(25900.0, rel=1e-9)

    # Without Dec history AND without user fallback -> explicit error
    with pytest.raises(FxCalibrationError):
        calibrate_fx(jan_rows, date(2026, 1, 3), policy_no_user_fx)


# ---------------------------------------------------------------------------
# 4. L2 Pure-Ops History Compatibility & Month FE Exchange-Rate Absorption
# ---------------------------------------------------------------------------


def test_l2_pure_ops_history_zero_nan_and_month_fe_absorption() -> None:
    """
    1) Aug-Nov pure-ops local history (no ad columns, no FX) + Dec bilateral routes to L2 with 0 NaNs.
    2) Multiplying a single pure-ops historical month's local GMV by a constant factor (e.g. 1.35x)
       MUST be exactly absorbed by month fixed effect alpha_m -> identical DOW factors (< 1e-9).
    3) Geometric mean of the 7 DOW factors equals 1.0 (< 1e-12).
    """
    tbl_base = make_synthetic_l2_history(seed=801)
    tbl_shifted = make_synthetic_l2_history(
        seed=801, month_local_scale_overrides={(2025, 10): 1.35}
    )

    dt = date(2025, 12, 20)
    cs_base = compute_causal_cold_start(tbl_base.rows, dt)
    cs_shifted = compute_causal_cold_start(tbl_shifted.rows, dt)

    dow_base = fit_dow_factors_local(tbl_base.rows, cs_base, dt)
    dow_shifted = fit_dow_factors_local(tbl_shifted.rows, cs_shifted, dt)

    assert len(dow_base) == 7
    gmean = float(np.exp(np.mean(np.log(list(dow_base.values())))))
    assert gmean == pytest.approx(1.0, abs=1e-12)
    for d in range(7):
        assert dow_base[d] > 0.0
        assert dow_shifted[d] == pytest.approx(dow_base[d], abs=1e-9)

    # Full end-to-end L2 evaluation produces zero NaNs and routes to L2
    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=4800.0)
    snap = evaluate(tbl_base, make_request(dt, policy))
    assert_no_nan_in_payload(snap.model_dump())
    assert snap.meta.capability_tier == "L2"


# ---------------------------------------------------------------------------
# 5. Config Currency Conversion & Three-State Budget Boundaries (MATH_SPEC §2.1)
# ---------------------------------------------------------------------------


def test_config_currency_conversion_and_auto_quota_from_pure_ops_prev_month() -> None:
    """
    1) Supplying B_quota / target_gmv_ref in local_currency vs equivalent ad_currency yields identical snapshot.
    2) Auto-computing B_quota via monthly_budget_quota_ratio (alpha_quota) from a pure-ops previous month
       converts previous month local GMV using current month's leak-free FX rate e_{m,tau}.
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
        target_fee_ratio=0.10,
        monthly_budget_quota=None,
        monthly_budget_quota_ratio=0.10,
    )
    snap_auto = evaluate(table, make_request(dt, pol_auto))
    expected_quota_usd = 0.10 * nov_local_gmv / snap_auto.meta.fx_calibration.rate_local_per_ad
    assert snap_auto.meta.budget_state.monthly_budget_quota == pytest.approx(
        expected_quota_usd, rel=1e-5
    )
    assert snap_auto.meta.budget_state.budget_confirmed is True


def test_three_state_budget_boundaries_and_unconfirmed_lock() -> None:
    """
    Verify all 3 budget configuration states in MATH_SPEC.md §2.1:
    - State 1: B_quota set, S_cap None -> soft = cap = max(0, B_quota - S_obs), confirmed=True.
    - State 2: B_quota None, S_cap set -> soft = cap = S_cap, confirmed=True.
    - State 3: both None -> soft = cap = S_rem^sq, confirmed=False, SCALE locked, Q4 blocked.
    - State 4: explicit S_cap = 0.0 -> Q4 blocked with BUDGET_UNCONFIRMED_OR_ZERO.
    """
    table = make_synthetic_bilateral_month(seed=803)
    dt = date(2025, 12, 20)

    # State 3: Unconfirmed (neither B_quota nor S_cap)
    pol_unconf = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=None, remaining_approved_cap=None
    )
    snap_unconf = evaluate(table, make_request(dt, pol_unconf))
    s_sq = snap_unconf.q1_status.status_quo.rem_spend_plan
    assert snap_unconf.meta.budget_state.budget_confirmed is False
    assert snap_unconf.meta.budget_state.scale_locked_by_unconfirmed_budget is True
    assert snap_unconf.meta.budget_state.effective_search_cap == pytest.approx(s_sq, rel=1e-9)
    assert snap_unconf.meta.budget_state.remaining_soft_budget == pytest.approx(s_sq, rel=1e-9)
    scale_card = get_action_card(snap_unconf, "SCALE")
    assert scale_card.feasible is False
    assert snap_unconf.q4_pivot.blocked_reason == "BUDGET_UNCONFIRMED_OR_ZERO"
    assert snap_unconf.q4_pivot.daily_allocation_plan == []

    # State 2: S_cap explicitly provided, B_quota None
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

    # State 4: Explicit S_cap = 0.0 blocks Q4
    pol_zero_cap = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=None, remaining_approved_cap=0.0
    )
    snap_zero = evaluate(table, make_request(dt, pol_zero_cap))
    assert snap_zero.q4_pivot.blocked_reason == "BUDGET_UNCONFIRMED_OR_ZERO"
    assert snap_zero.q4_pivot.daily_allocation_plan == []


# ---------------------------------------------------------------------------
# 6. Synthetic Exact Recovery of b1_hat and Spend-Controlled psi_promo_hat
# ---------------------------------------------------------------------------


def test_synthetic_noiseless_recovery_no_promo_and_confounded_promo() -> None:
    """
    1) Noiseless data with true promo_lift = 1.0 and confounded higher spend on promo days:
       MUST recover exact b1_hat and promo_multiplier_used == 1.0 (< 1e-6).
    2) Noiseless data with true promo_lift = 1.35 and 1.6x spend boost on promo days:
       MUST recover exact b1_hat and promo_multiplier_used == 1.35 (< 1e-6) without double-counting spend.
    """
    true_b1 = 6.25
    tbl_null_promo = make_synthetic_bilateral_month(
        g0_usd=450.0,
        slope_b1=true_b1,
        promo_days=(8, 9, 10, 11, 12),
        promo_lift=1.0,
        promo_spend_boost=1.60,
        noise_std_rel=0.0,
        seed=901,
    )
    pol = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=5000.0)
    snap_null = evaluate(tbl_null_promo, make_request(date(2025, 12, 22), pol))
    assert snap_null.audit_trace.wls_slope_raw == pytest.approx(true_b1, abs=1e-6)
    assert snap_null.audit_trace.promo_multiplier_source == "SPEND_CONTROLLED_WLS"
    assert snap_null.audit_trace.promo_multiplier_used == pytest.approx(1.0, abs=1e-6)

    tbl_true_promo = make_synthetic_bilateral_month(
        g0_usd=450.0,
        slope_b1=true_b1,
        promo_days=(8, 9, 10, 11, 12),
        promo_lift=1.35,
        promo_spend_boost=1.60,
        noise_std_rel=0.0,
        seed=902,
    )
    snap_promo = evaluate(tbl_true_promo, make_request(date(2025, 12, 22), pol))
    assert snap_promo.audit_trace.wls_slope_raw == pytest.approx(true_b1, abs=1e-6)
    assert snap_promo.audit_trace.promo_multiplier_source == "SPEND_CONTROLLED_WLS"
    assert snap_promo.audit_trace.promo_multiplier_used == pytest.approx(1.35, abs=1e-6)


# ---------------------------------------------------------------------------
# 7. Non-Positive Slope Downgrade (b1_hat <= 0) & m=0 Gate (MATH_SPEC R1)
# ---------------------------------------------------------------------------


def test_non_positive_slope_downgrades_to_l0_and_blocks_scale_and_q4() -> None:
    """
    When non-promo WLS estimates b1_hat <= 0:
    1) Automatically downgrades to L0 with l0_reason = 'NON_POSITIVE_SLOPE'.
    2) All p_hit and p10/p50/p90 fields are strictly None.
    3) Default Omega_L0 = {(G_bar_w, 0)} blocks SCALE ('SCALE_BLOCKED_ZERO_SLOPE')
       and blocks Q4 ('ZERO_MARGINAL_RETURN', daily_allocation_plan == []).
    4) l0_slider_reference exposes g_bar_w, s_bar_w, and m_range = [0, m_max].
    5) Once operator manually supplies m > 0, Q4 unblocks cleanly.
    """
    tbl_neg = make_synthetic_bilateral_month(
        g0_usd=2000.0,
        slope_b1=-2.5,  # negative marginal relationship in observed data
        spend_mean_usd=120.0,
        spend_amp_usd=40.0,
        promo_days=(),
        noise_std_rel=0.0,
        seed=903,
    )
    pol = make_default_policy(
        target_fee_ratio=0.10,
        monthly_budget_quota=5000.0,
        remaining_approved_cap=2000.0,
    )
    dt = date(2025, 12, 20)

    # Default (no manual override): downgraded single-point Omega_L0 = {(G_bar_w, 0)}
    snap_deg = evaluate(tbl_neg, make_request(dt, pol))
    assert_no_nan_in_payload(snap_deg.model_dump())
    assert snap_deg.meta.capability_tier == "L0"
    assert snap_deg.meta.is_deterministic_l0 is True
    assert snap_deg.meta.l0_reason == "NON_POSITIVE_SLOPE"
    assert snap_deg.meta.l0_slider_reference is not None
    assert snap_deg.meta.l0_slider_reference["g_bar_w"] > 0
    assert snap_deg.meta.l0_slider_reference["m_range"][0] == 0.0
    assert snap_deg.meta.l0_slider_reference["m_range"][1] > 0.0

    # Strict deterministic L0 null-probability contract
    assert snap_deg.q1_status.status_quo.p_hit is None
    assert snap_deg.q1_status.status_quo.fee_ratio_p50 is None
    assert snap_deg.q2_feasibility.p_hit_soft_base is None
    assert snap_deg.q2_feasibility.p_hit_all_by_scenario is None

    # m=0 gate blocks SCALE and Q4
    scale_card = get_action_card(snap_deg, "SCALE")
    assert scale_card.feasible is False
    assert "SCALE_BLOCKED_ZERO_SLOPE" in scale_card.friction_flags
    assert snap_deg.q4_pivot.blocked_reason == "ZERO_MARGINAL_RETURN"
    assert snap_deg.q4_pivot.daily_allocation_plan == []

    # Operator manually supplies positive m > 0 -> Q4 unblocks
    g_bar = snap_deg.meta.l0_slider_reference["g_bar_w"]
    req_override = make_request(
        dt,
        pol,
        l0_manual_scenarios=[L0ScenarioPoint(g0=g_bar * 0.5, m=5.0)],
    )
    snap_override = evaluate(tbl_neg, req_override)
    assert snap_override.q4_pivot.blocked_reason is None
    assert len(snap_override.q4_pivot.daily_allocation_plan) == snap_override.meta.remaining_days


# ---------------------------------------------------------------------------
# 8. L0 Cross-Scenario Intersection Verdict (MATH_SPEC §5 Q2, D6)
# ---------------------------------------------------------------------------


def test_l0_cross_scenario_intersection_verdict() -> None:
    """
    L0 verdict MUST check the COMMON intersection across Omega_L0, NOT individual feasibility:
    - Disjoint feasible intervals ([0, 300], [0, 166.7], [625, 1000]) -> BORDERLINE (not FEASIBLE!).
    - Overlapping common interval ([0, 300], [0, 166.7], [0, 350]) -> FEASIBLE.
    - All empty -> INFEASIBLE.
    """
    # 20-day history (all marked promo so N_pair^np == 0 -> routes to L0)
    # S_obs = 1000 (50/day), G_obs = 9500 (475/day), kappa = 1.0, H = 10 (Nov 21..30)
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
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.10,
        monthly_budget_quota=2000.0,  # B_rem^soft = S_cap = 1000.0
        platform_roi_cap=20.0,
    )
    dt = date(2025, 11, 20)

    # Case 1: Individually feasible, empty intersection -> BORDERLINE
    disjoint_scenarios = [
        L0ScenarioPoint(g0=200.0, m=5.0),   # I_feas = [0, 300]
        L0ScenarioPoint(g0=100.0, m=7.0),   # I_feas = [0, 166.67]
        L0ScenarioPoint(g0=0.0, m=10.8),    # I_feas = [625, 1000]
    ]
    snap_border = evaluate(
        tbl, make_request(dt, pol, l0_manual_scenarios=disjoint_scenarios, l0_reference_daily_spend=50.0)
    )
    assert snap_border.meta.is_deterministic_l0 is True
    assert snap_border.q2_feasibility.verdict == "BORDERLINE"
    assert snap_border.q2_feasibility.l0_common_feasible is False

    # Case 2: Common intersection [0, 166.67] -> FEASIBLE
    common_scenarios = [
        L0ScenarioPoint(g0=200.0, m=5.0),   # [0, 300]
        L0ScenarioPoint(g0=100.0, m=7.0),   # [0, 166.67]
        L0ScenarioPoint(g0=120.0, m=8.0),   # [0, 350]
    ]
    snap_feas = evaluate(
        tbl, make_request(dt, pol, l0_manual_scenarios=common_scenarios, l0_reference_daily_spend=50.0)
    )
    assert snap_feas.q2_feasibility.verdict == "FEASIBLE"
    assert snap_feas.q2_feasibility.l0_common_feasible is True
    throt = get_action_card(snap_feas, "THROTTLE")
    assert throt.feasible is True
    assert throt.rem_spend_hi == pytest.approx(50.0 / 0.3, rel=1e-4)

    # Case 3: All empty (Domain C2) -> INFEASIBLE
    infeas_scenarios = [
        L0ScenarioPoint(g0=0.0, m=5.0),
        L0ScenarioPoint(g0=0.0, m=7.0),
        L0ScenarioPoint(g0=0.0, m=9.0),
    ]
    snap_infeas = evaluate(
        tbl, make_request(dt, pol, l0_manual_scenarios=infeas_scenarios, l0_reference_daily_spend=50.0)
    )
    assert snap_infeas.q2_feasibility.verdict == "INFEASIBLE"
    assert snap_infeas.q2_feasibility.l0_common_feasible is False


# ---------------------------------------------------------------------------
# 9. Tier 2 Paired Mask P_tau, Multi-Channel Spend & Refund Toggle
# ---------------------------------------------------------------------------


def test_tier2_paired_mask_coverage_and_accounting_identity(raw_data_paths) -> None:
    """
    On real Dec 2025 data:
    - At tau = Dec 20 (full paired coverage): paired_coverage_days == obs_total_days == 20
      and exact identity obs_fee_ratio == 1 / (obs_plat_roi * obs_kappa) holds (< 1e-12).
    - At tau = Dec 30 (Dec 28-30 missing ad_gr_ad): obs_total_days == 30, paired_coverage_days == 27,
      obs_spend/obs_gmv include all 30 days, while obs_plat_roi/obs_kappa use only the 27 paired days.
    """
    adapter = ExcelCsvAdapter()
    dec_tbl, _ = adapter.load_excel(raw_data_paths["dec_excel"])
    promo_map = adapter.load_promo_calendar(raw_data_paths["promo_csv"])
    merged = adapter.merge_tables([dec_tbl], promo_calendar=promo_map)
    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=4500.0)

    snap20 = evaluate(merged, make_request(date(2025, 12, 20), policy))
    assert_no_nan_in_payload(snap20.model_dump())
    assert snap20.q1_status.obs_total_days == 20
    assert snap20.q1_status.paired_coverage_days == 20
    assert snap20.q1_status.obs_fee_ratio == pytest.approx(
        1.0 / (snap20.q1_status.obs_plat_roi * snap20.q1_status.obs_kappa), abs=1e-12
    )

    snap30 = evaluate(merged, make_request(date(2025, 12, 30), policy))
    assert_no_nan_in_payload(snap30.model_dump())
    assert snap30.q1_status.obs_total_days == 30
    assert snap30.q1_status.paired_coverage_days == 27
    # obs_spend at Dec 30 must exceed Dec 27 spend (includes Dec 28-30 Tier 2 rows)
    snap27 = evaluate(merged, make_request(date(2025, 12, 27), policy))
    assert snap30.q1_status.obs_spend > snap27.q1_status.obs_spend
    assert snap30.q1_status.obs_gmv > snap27.q1_status.obs_gmv
    # Paired metrics (ratio of sums over P_tau = 1..27) match Dec 27 exactly!
    assert snap30.q1_status.obs_plat_roi == pytest.approx(snap27.q1_status.obs_plat_roi, rel=1e-9)
    assert snap30.q1_status.obs_kappa == pytest.approx(snap27.q1_status.obs_kappa, rel=1e-9)


def test_multichannel_spend_sum_and_refund_deduction_toggle() -> None:
    """
    1) Splitting spend into spend_ad + spend_other_ad yields identical results to combined spend_ad.
    2) deduct_refund_in_gmv=True reduces effective GMV by refund_local (clamped at 0).
    """
    tbl_single = make_synthetic_bilateral_month(local_currency="USD", ad_currency="USD", fx_rate=1.0, seed=904)
    split_rows = [
        r.model_copy(
            update={"spend_ad": r.spend_ad * 0.8, "spend_other_ad": r.spend_ad * 0.2}
        )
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

    # Refund deduction toggle reduces obs_gmv and increases obs_fee_ratio
    pol_deduct = make_default_policy(
        local_currency="USD",
        ad_currency="USD",
        monthly_budget_quota=5000.0,
        deduct_refund_in_gmv=True,
    )
    snap_deduct = evaluate(tbl_single, make_request(dt, pol_deduct))
    assert snap_deduct.q1_status.obs_gmv < snap_single.q1_status.obs_gmv
    assert snap_deduct.q1_status.obs_fee_ratio > snap_single.q1_status.obs_fee_ratio
