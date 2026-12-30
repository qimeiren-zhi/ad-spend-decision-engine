"""White-box unit tests for src/engine/estimator.py."""

from __future__ import annotations

import calendar
import math
from datetime import date, timedelta

import numpy as np
import pytest

from src.engine.estimator import (
    BOOTSTRAP_B,
    compute_dof_scale,
    estimate,
    evaluate_mbb_schedule_gmv,
    evaluate_mbb_uniform,
    fit_l2_dow_factors,
    max_p_hit_over_intervals,
    RealInterval,
)
from src.engine.fx_calibrator import CalibratedRow
from src.engine.router import route
from src.engine.solver import evaluate, fit_conditional_model
from src.schemas import (
    CanonicalDailyRow,
    EvaluateRequest,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)


def _policy() -> StorePolicyConfig:
    return StorePolicyConfig(
        store_id="S1", local_currency="USD", ad_currency="USD", target_fee_ratio=0.10, platform_roi_cap=20.0
    )


def test_l2_dow_geometric_mean_is_one_with_pure_ops_months():
    rows: list[CalibratedRow] = []
    dow_mults = [0.85, 0.90, 0.95, 1.00, 1.10, 1.15, 1.05]
    # Pure-ops months at different scale (absorbing currency shift via alpha_m)
    for (year, month, scale) in [(2025, 9, 25000.0), (2025, 10, 26000.0), (2025, 11, 27000.0)]:
        for d in range(1, calendar.monthrange(year, month)[1] + 1):
            dt = date(year, month, d)
            g = scale * dow_mults[dt.weekday()] * (1.2 if d in (1, 15) else 1.0)
            rows.append(
                CalibratedRow(
                    date=dt,
                    g_eff_local=g,
                    gr_local=None,
                    attr_share=None,
                    is_promo=1 if d in (1, 15) else 0,
                    is_cold_start=0,
                    rate_local_per_ad=None,
                    g_c=None,
                    gr_c=None,
                    s_c=None,
                    y_c=None,
                )
            )
    psi = fit_l2_dow_factors(rows)
    geom_mean = math.prod(psi.values()) ** (1.0 / 7.0)
    assert geom_mean == pytest.approx(1.0, abs=1e-12)
    true_geom = math.prod(dow_mults) ** (1.0 / 7.0)
    for d in range(7):
        assert psi[d] == pytest.approx(dow_mults[d] / true_geom, rel=1e-9)


def test_wls_positive_slope_promo_recovery_and_mbb_centering():
    # Exact synthetic DGP: g_t = psi_promo * (100 + 5 * s_t) with psi_promo = 1.30 on promo days
    rows: list[CalibratedRow] = []
    tau = date(2025, 12, 20)
    for d in range(1, 21):
        dt = date(2025, 12, d)
        is_p = 1 if d in (5, 10, 15) else 0
        s = 20.0 + (d % 5) * 10.0
        g = (1.30 if is_p else 1.0) * (100.0 + 5.0 * s)
        rows.append(
            CalibratedRow(
                date=dt,
                g_eff_local=g,
                gr_local=g,
                attr_share=0.9,
                is_promo=is_p,
                is_cold_start=0,
                rate_local_per_ad=1.0,
                g_c=g,
                gr_c=g,
                s_c=s,
                y_c=g * 0.9,
            )
        )
    routing = route(rows, tau)
    rem_dates = [date(2025, 12, d) for d in range(21, 32)]
    future_promo = {d: 0 for d in rem_dates}
    res = estimate(routing, rows, tau, rem_dates, future_promo, _policy(), ScenarioOverrides())

    assert not res.downgraded_to_l0
    assert res.b1_raw == pytest.approx(5.0, rel=1e-9)
    assert res.b1_clipped == pytest.approx(5.0, rel=1e-9)
    assert res.promo_source == "SPEND_CONTROLLED_WLS"
    assert res.psi_promo == pytest.approx(1.30, rel=1e-9)
    assert res.mbb_residual_mean is not None
    assert abs(res.mbb_residual_mean) < 1e-12

    # Centroid anchor check: all 3 scenarios equal g_bar_w at s_bar_w
    for k in ("lo", "mid", "hi"):
        g0_k, m_k = res.scenarios[k]
        assert g0_k + m_k * res.s_bar_w == pytest.approx(res.g_bar_w, rel=1e-12)


def test_non_positive_slope_downgrades_to_l0():
    tau = date(2025, 12, 12)
    rows: list[CalibratedRow] = []
    for d in range(1, 13):
        s = 10.0 + d * 5.0
        g = 500.0 - 2.0 * s  # negative slope!
        rows.append(
            CalibratedRow(
                date=date(2025, 12, d),
                g_eff_local=g,
                gr_local=g,
                attr_share=0.9,
                is_promo=0,
                is_cold_start=0,
                rate_local_per_ad=1.0,
                g_c=g,
                gr_c=g,
                s_c=s,
                y_c=g * 0.8,
            )
        )
    routing = route(rows, tau)
    rem_dates = [date(2025, 12, d) for d in range(13, 32)]
    res = estimate(routing, rows, tau, rem_dates, {d: 0 for d in rem_dates}, _policy(), ScenarioOverrides())
    assert res.downgraded_to_l0 is True
    assert res.l0_reason == "NON_POSITIVE_SLOPE"
    assert res.b1_raw < 0.0
    assert res.scenarios["mid"] == (pytest.approx(res.g_bar_w), 0.0)


def test_mbb_p_hit_monotonicity_dense_grid():
    tau = date(2025, 12, 20)
    rng = np.random.default_rng(7)
    rows: list[CalibratedRow] = []
    for d in range(1, 21):
        s = 20.0 + (d % 5) * 10.0
        g = max(10.0, 200.0 + 4.0 * s + float(rng.normal(0.0, 40.0)))
        rows.append(
            CalibratedRow(
                date=date(2025, 12, d),
                g_eff_local=g,
                gr_local=g,
                attr_share=0.9,
                is_promo=0,
                is_cold_start=0,
                rate_local_per_ad=1.0,
                g_c=g,
                gr_c=g,
                s_c=s,
                y_c=g * 0.9,
            )
        )
    routing = route(rows, tau)
    rem_dates = [date(2025, 12, d) for d in range(21, 32)]
    res = estimate(routing, rows, tau, rem_dates, {d: 0 for d in rem_dates}, _policy(), ScenarioOverrides())
    assert res.m_b is not None

    g0, m = res.scenarios["mid"]
    grid = np.linspace(0.0, 2000.0, 201)
    p_vals = [
        evaluate_mbb_uniform(float(s), g0, m, 5000.0, 400.0, 0.10, len(rem_dates), res.m_b).p_hit
        for s in grid
    ]
    # Monotone non-increasing (since m_mid < 1/rho* = 10)
    for a, b in zip(p_vals, p_vals[1:]):
        assert b <= a + 1e-12

    exact_max = max_p_hit_over_intervals(
        [RealInterval(0.0, 2000.0, True, True)], g0, m, 5000.0, 400.0, 0.10, len(rem_dates), res.m_b
    )
    assert exact_max >= max(p_vals) - 1e-12


def test_safeguard1_compute_dof_scale_boundaries_and_asymptotics():
    sqrt2 = math.sqrt(2.0)
    for p_dof in (2, 3):
        for n_eff in (1.0, p_dof - 0.5, float(p_dof), p_dof + 1e-6, 1.5 * p_dof, 2.0 * p_dof):
            val = compute_dof_scale(n_eff, p_dof)
            assert math.isfinite(val)
            assert val == pytest.approx(sqrt2, rel=1e-12)

        prev = sqrt2
        for n_eff in (2.0 * p_dof + 0.5, 10.0, 20.0, 50.0, 200.0, 1000.0):
            val = compute_dof_scale(n_eff, p_dof)
            exact = math.sqrt(n_eff / (n_eff - p_dof))
            assert val == pytest.approx(exact, rel=1e-12)
            assert 1.0 < val < prev
            prev = val

        assert compute_dof_scale(1e6, p_dof) == pytest.approx(1.0, abs=1e-5)


def test_safeguard1_sparse_window_end_to_end():
    """Sparse decay-weighted window with N_eff <= 2*p saturates cleanly at sqrt(2)."""
    tau = date(2025, 12, 20)
    # 5 older non-promo days far back (~60 days ago) + 3 recent non-promo days => N_pair^np=8 (>=7), N_eff < 4
    sparse_days = [
        (date(2025, 10, 20), 60.0, 520.0),
        (date(2025, 10, 21), 80.0, 620.0),
        (date(2025, 10, 22), 100.0, 720.0),
        (date(2025, 10, 23), 120.0, 820.0),
        (date(2025, 10, 24), 140.0, 920.0),
        (date(2025, 12, 18), 70.0, 570.0),
        (date(2025, 12, 19), 110.0, 770.0),
        (date(2025, 12, 20), 150.0, 970.0),
    ]
    rows = [
        CanonicalDailyRow(
            date=dt,
            gmv_local=g,
            gr_local=g,
            spend_ad=s,
            ad_gr_ad=g * 0.85,
            attr_share=0.85,
            is_promo=0,
        )
        for dt, s, g in sparse_days
    ]
    table = RawCanonicalTable(
        store_id="S_SPARSE",
        local_currency="USD",
        ad_currency="USD",
        rows=rows,
    )
    policy = StorePolicyConfig(
        store_id="S_SPARSE",
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.15,
        platform_roi_cap=20.0,
    )
    snap = evaluate(table, EvaluateRequest(decision_date=tau, policy=policy))

    assert snap.meta.capability_tier == "L1"
    assert snap.audit_trace.spec_version == "1.7"
    assert snap.audit_trace.mbb_n_eff is not None
    assert snap.audit_trace.mbb_n_eff <= 4.0  # <= 2 * p (p=2)
    assert snap.audit_trace.mbb_dof_scale is not None
    assert 1.0 <= snap.audit_trace.mbb_dof_scale <= math.sqrt(2.0) + 1e-12
    assert snap.audit_trace.mbb_dof_scale == pytest.approx(math.sqrt(2.0), rel=1e-12)
    assert snap.audit_trace.mbb_hist_level_length is not None
    assert snap.audit_trace.mbb_hist_level_length >= 1
    assert snap.audit_trace.mbb_residual_mean_after_centering is not None
    assert abs(snap.audit_trace.mbb_residual_mean_after_centering) < 1e-12


def test_safeguard2_rounding_reuse_and_multiplicative_composition():
    tau = date(2025, 12, 20)
    rng = np.random.default_rng(123)
    rows: list[CalibratedRow] = []
    for d in range(1, 21):
        is_p = 1 if d in (6, 12, 18) else 0
        s = 80.0 + (d % 6) * 20.0
        g_true = (1.20 if is_p else 1.0) * (500.0 + 6.0 * s)
        g = max(10.0, g_true * (1.0 + float(rng.normal(0.0, 0.12))))
        rows.append(
            CalibratedRow(
                date=date(2025, 12, d),
                g_eff_local=g,
                gr_local=g,
                attr_share=0.9,
                is_promo=is_p,
                is_cold_start=0,
                rate_local_per_ad=1.0,
                g_c=g,
                gr_c=g,
                s_c=s,
                y_c=g * 0.9,
            )
        )
    routing = route(rows, tau)
    rem_dates = [date(2025, 12, d) for d in range(21, 32)]
    future_promo = {d: (1 if d.day == 25 else 0) for d in rem_dates}
    res = estimate(routing, rows, tau, rem_dates, future_promo, _policy(), ScenarioOverrides())

    assert not res.downgraded_to_l0
    assert res.n_eff is not None
    assert res.n_eff_np is not None
    assert res.dof_scale is not None
    assert res.hist_level_length is not None
    assert res.level_mult is not None
    assert res.r_tilde_paths is not None
    assert res.m_b is not None
    assert res.mbb_residual_mean is not None

    expected_m_hist = max(1, math.floor(res.n_eff_np + 0.5))
    assert res.hist_level_length == expected_m_hist
    assert res.level_mult.shape == (BOOTSTRAP_B,)
    assert np.all(res.level_mult >= 0.0)
    assert res.r_tilde_paths.shape == (BOOTSTRAP_B, len(rem_dates))
    assert abs(res.mbb_residual_mean) < 1e-12

    # Uniform spend multiplicative composition check
    expected_m_b = res.level_mult * np.sum(
        res.psi_rem[None, :] * np.maximum(0.0, 1.0 + res.r_tilde_paths), axis=1
    )
    assert np.allclose(res.m_b, expected_m_b, rtol=1e-12, atol=1e-12)

    # Non-uniform Q4 schedule multiplicative composition check
    s_push = np.linspace(50.0, 250.0, len(rem_dates))
    g0_mid, m_mid = res.scenarios["mid"]
    g_hat_t = res.psi_rem * (g0_mid + m_mid * s_push)
    sched_gmv = evaluate_mbb_schedule_gmv(g_hat_t, res.r_tilde_paths, res.level_mult)
    manual_daily_sum = np.sum(np.maximum(0.0, g_hat_t[None, :] * (1.0 + res.r_tilde_paths)), axis=1)
    assert np.allclose(sched_gmv, res.level_mult * manual_daily_sum, rtol=1e-12, atol=1e-12)


def test_synthetic_200_month_iid_calibration_coverage():
    """200-month pure synthetic i.i.d. linear DGP calibration gate at tau=15 and tau=20."""
    n_months = 200
    days_in_month = 31
    g0_true = 500.0
    b1_true = 6.5
    sigma = 0.15
    policy = StorePolicyConfig(
        store_id="SYNTH_CAL",
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.10,
        platform_roi_cap=20.0,
    )
    dgp_rng = np.random.default_rng(20261227)

    coverages: dict[int, list[int]] = {15: [], 20: []}
    start_dt = date(2025, 12, 1)

    for _ in range(n_months):
        spends = dgp_rng.uniform(80.0, 200.0, size=days_in_month)
        eps = dgp_rng.normal(0.0, sigma, size=days_in_month)
        gmvs = np.maximum(1.0, (g0_true + b1_true * spends) * (1.0 + eps))

        full_rows = [
            CanonicalDailyRow(
                date=start_dt + timedelta(days=i),
                gmv_local=float(gmvs[i]),
                gr_local=float(gmvs[i]),
                spend_ad=float(spends[i]),
                ad_gr_ad=float(gmvs[i] * 0.85),
                attr_share=0.85,
                is_promo=0,
            )
            for i in range(days_in_month)
        ]
        full_table = RawCanonicalTable(
            store_id="SYNTH_CAL",
            local_currency="USD",
            ad_currency="USD",
            rows=full_rows,
        )
        actual_tot_spend = float(np.sum(spends))
        actual_tot_gmv = float(np.sum(gmvs))
        actual_fee_ratio = actual_tot_spend / actual_tot_gmv

        for tau_day in (15, 20):
            tau_dt = date(2025, 12, tau_day)
            fit = fit_conditional_model(
                full_table, EvaluateRequest(decision_date=tau_dt, policy=policy)
            )
            if fit.is_deterministic_l0:
                continue
            assert fit.est_res is not None
            assert fit.est_res.r_tilde_paths is not None
            assert fit.est_res.level_mult is not None
            assert fit.g0_mid is not None and fit.m_mid is not None

            s_actual_rem = spends[tau_day:]
            g_hat_t = fit.psi_rem * (fit.g0_mid + fit.m_mid * s_actual_rem)
            g_rem_b = evaluate_mbb_schedule_gmv(
                g_hat_t, fit.est_res.r_tilde_paths, fit.est_res.level_mult
            )
            g_tot_b = fit.obs_gmv + g_rem_b
            fr_b = actual_tot_spend / np.maximum(g_tot_b, 1e-12)
            p10, p90 = np.quantile(fr_b, [0.10, 0.90])
            coverages[tau_day].append(1 if p10 <= actual_fee_ratio <= p90 else 0)

    for tau_day in (15, 20):
        cov = float(np.mean(coverages[tau_day]))
        assert len(coverages[tau_day]) >= 180
        assert 0.72 <= cov <= 0.88, f"tau={tau_day} coverage={cov:.4f} outside [0.72, 0.88]"
