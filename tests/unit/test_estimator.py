"""White-box unit tests for src/engine/estimator.py."""

from __future__ import annotations

import calendar
import math
from datetime import date

import numpy as np
import pytest

from src.engine.estimator import (
    estimate,
    evaluate_mbb_uniform,
    fit_l2_dow_factors,
    max_p_hit_over_intervals,
    RealInterval,
)
from src.engine.fx_calibrator import CalibratedRow
from src.engine.router import route
from src.schemas import ScenarioOverrides, StorePolicyConfig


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
