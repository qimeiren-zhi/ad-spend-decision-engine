"""
Frozen black-box referee suite: zero-future-leakage and conditional rolling-origin backtest fairness.

Depends ONLY on `src/schemas/` and frozen external ports (`ExcelCsvAdapter`, `solver.evaluate`,
`run_conditional_rolling_backtest`). Aligned with DEV_TEST_PROTOCOL.md (v1.0) & MATH_SPEC.md (v1.5).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.adapters.excel_csv_adapter import ExcelCsvAdapter
from src.engine.solver import evaluate
from src.evaluation.rolling_backtest import run_conditional_rolling_backtest
from src.schemas import CanonicalDailyRow, ScenarioOverrides
from tests.conftest import (
    assert_finite_json_payload,
    make_default_policy,
    make_request,
    make_synthetic_bilateral_month,
    make_synthetic_l2_history,
)


# ---------------------------------------------------------------------------
# 1. Strict t <= tau Zero-Future-Leakage Perturbation Gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tau_day", [7, 10, 14, 18, 21, 25])
def test_strict_no_future_leakage_under_future_poisoning(tau_day: int) -> None:
    """
    Wildly poisoning ALL observed monetary/ratio fields for dates > tau (while keeping
    exogenous date & is_promo calendar intact) MUST produce a bit-for-bit identical
    DecisionSnapshot at decision_date = tau.
    """
    clean_table = make_synthetic_l2_history(seed=1001)
    tau_date = date(2025, 12, tau_day)

    poisoned_rows: list[CanonicalDailyRow] = []
    for r in clean_table.rows:
        if r.date > tau_date:
            poisoned_rows.append(
                CanonicalDailyRow(
                    date=r.date,
                    gmv_local=r.gmv_local * 73.0 + 9_999_999.0,
                    gr_local=None if r.gr_local is None else r.gr_local * 120.0 + 1e7,
                    refund_local=0.0,
                    spend_ad=None if r.spend_ad is None else r.spend_ad * 19.0 + 5000.0,
                    spend_other_ad=0.0,
                    ad_gr_ad=None if r.ad_gr_ad is None else 0.01,
                    attr_share=0.95,
                    is_promo=r.is_promo,
                )
            )
        else:
            poisoned_rows.append(r)

    poisoned_table = clean_table.model_copy(update={"rows": poisoned_rows})
    policy = make_default_policy(
        target_fee_ratio=0.10, monthly_budget_quota=4800.0, target_gmv_ref=50000.0
    )
    req = make_request(tau_date, policy)

    snap_clean = evaluate(clean_table, req)
    snap_poisoned = evaluate(poisoned_table, req)
    assert snap_clean.model_dump() == snap_poisoned.model_dump(), (
        f"Future leakage detected at tau={tau_date}!"
    )


def test_no_future_leakage_when_truncating_future_observations() -> None:
    """Truncating rows with date > tau (when no future promo exists) must match full-table output."""
    full_table = make_synthetic_bilateral_month(promo_days=(8, 9, 10, 11, 12), seed=1002)
    tau_date = date(2025, 12, 20)
    truncated_table = full_table.model_copy(
        update={"rows": [r for r in full_table.rows if r.date <= tau_date]}
    )

    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=4500.0)
    req = make_request(tau_date, policy)
    assert evaluate(full_table, req).model_dump() == evaluate(truncated_table, req).model_dump()


# ---------------------------------------------------------------------------
# 2. Same-Condition {S_t^actual}, Exact B0/B1 Formulas & L0 Origin Isolation
# ---------------------------------------------------------------------------


def test_rolling_backtest_same_condition_b0_b1_formulas_and_l0_isolation() -> None:
    """
    Construct a month where early origins (tau=7, 10) trigger L0 due to promo days
    reducing N_pair^np < 7, while later origins (tau=14, 18, 21, 25) run L1.
    Verify purely black-box:
    1) Early L0 origins are isolated in l0_trigger_origins with l0_reason populated and
       proposed_pred_fee_ratio is None.
    2) B0, B1, and Proposed are strictly aggregated on the EXACT SAME non-L0 origin subset.
    3) All 3 models condition on the identical actual_rem_spend_series {S_t^actual}.
    4) B0 and B1 predictions match exact MATH_SPEC.md §6 closed-form formulas from t <= tau stats.
    5) Summary MAE/RMSE (pp) match exact recomputation on non-L0 origins; report metadata is valid.
    """
    table = make_synthetic_bilateral_month(
        local_currency="USD",
        ad_currency="USD",
        fx_rate=1.0,
        promo_days=(2, 3, 4, 5),
        promo_lift=1.20,
        noise_std_rel=0.03,
        seed=1003,
    )
    policy = make_default_policy(
        local_currency="USD", ad_currency="USD", target_fee_ratio=0.10, monthly_budget_quota=5000.0
    )
    origins = [7, 10, 14, 18, 21, 25]

    report = run_conditional_rolling_backtest(
        table, policy, year=2025, month=12, origins=origins
    )
    assert_finite_json_payload(report.model_dump(mode="json"))

    assert report.display_currency == "USD"
    assert report.l0_trigger_origins == [7, 10]
    assert report.evaluated_non_l0_origins == [14, 18, 21, 25]
    assert len(report.origin_results) == len(origins)

    for key in ("baseline0", "baseline1", "proposed"):
        assert report.summary[key].n_origins == 4

    by_day = {r.date.day: r for r in table.rows}
    non_l0_rows = []
    for res in report.origin_results:
        expected_rem_spends = [
            by_day[d].spend_ad + by_day[d].spend_other_ad for d in range(res.tau_day + 1, 32)
        ]
        assert res.actual_rem_spend_series == pytest.approx(expected_rem_spends, rel=1e-9)

        # Independently verify MATH_SPEC §6 B0 & B1 closed-form formulas on USD table
        s_obs = sum(by_day[d].spend_ad + by_day[d].spend_other_ad for d in range(1, res.tau_day + 1))
        g_obs = sum(by_day[d].gmv_local for d in range(1, res.tau_day + 1))
        y_obs = sum(by_day[d].ad_gr_ad for d in range(1, res.tau_day + 1))
        s_rem_actual = sum(expected_rem_spends)
        roi_plat = y_obs / s_obs
        kappa = g_obs / y_obs
        expected_b0 = (s_obs + s_rem_actual) / (g_obs + roi_plat * s_rem_actual)
        expected_b1 = (s_obs + s_rem_actual) / (g_obs + roi_plat * kappa * s_rem_actual)
        assert res.b0_pred_fee_ratio == pytest.approx(expected_b0, rel=1e-9)
        assert res.b1_pred_fee_ratio == pytest.approx(expected_b1, rel=1e-9)

        if res.tau_day in (7, 10):
            assert res.is_l0_trigger is True
            assert res.capability_tier == "L0"
            assert res.l0_reason == "INSUFFICIENT_NON_PROMO_DAYS"
            assert res.proposed_pred_fee_ratio is None
            assert res.proposed_abs_error_pp is None
        else:
            assert res.is_l0_trigger is False
            assert res.l0_reason is None
            assert res.capability_tier in ("L1", "L2")
            assert res.proposed_pred_fee_ratio is not None
            non_l0_rows.append(res)

    for model_key, pred_attr, err_attr in [
        ("baseline0", "b0_pred_fee_ratio", "b0_abs_error_pp"),
        ("baseline1", "b1_pred_fee_ratio", "b1_abs_error_pp"),
        ("proposed", "proposed_pred_fee_ratio", "proposed_abs_error_pp"),
    ]:
        errs = [abs(getattr(r, pred_attr) - r.actual_fee_ratio) * 100.0 for r in non_l0_rows]
        for r, e in zip(non_l0_rows, errs):
            assert getattr(r, err_attr) == pytest.approx(e, abs=1e-9)
        assert report.summary[model_key].mae_pp == pytest.approx(float(np.mean(errs)), abs=1e-9)
        assert report.summary[model_key].rmse_pp == pytest.approx(
            float(np.sqrt(np.mean(np.square(errs)))), abs=1e-9
        )


def test_rolling_backtest_exact_recovery_on_noiseless_linear_month() -> None:
    """
    On noiseless linear data with mid slope multiplier = 1.0, Proposed MUST predict
    actual full-month fee ratio accurately across all non-L0 origins (~0.00 pp error).
    """
    table = make_synthetic_bilateral_month(
        g0_usd=500.0,
        slope_b1=6.5,
        promo_days=(8, 9, 10, 11, 12),
        promo_lift=1.25,
        noise_std_rel=0.0,
        seed=1004,
    )
    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=5000.0)
    report = run_conditional_rolling_backtest(
        table,
        policy,
        year=2025,
        month=12,
        origins=[14, 18, 21, 25],
        overrides=ScenarioOverrides(slope_multipliers={"lo": 0.8, "mid": 1.0, "hi": 1.0}),
    )
    assert report.evaluated_non_l0_origins == [14, 18, 21, 25]
    assert report.summary["proposed"].mae_pp == pytest.approx(0.0, abs=1e-4)
    assert report.summary["proposed"].rmse_pp == pytest.approx(0.0, abs=1e-4)


# ---------------------------------------------------------------------------
# 3. Real Dec 2025 + Aug-Nov 2025 Integration Backtest Contract Check
# ---------------------------------------------------------------------------


def test_real_dec2025_rolling_backtest_contract(raw_data_paths) -> None:
    """
    End-to-end integration contract on the real Tier 1/2 dataset (Aug-Nov + Dec 2025 + Promo):
    - Runs cleanly across all 6 standard origins {7, 10, 14, 18, 21, 25} with zero NaNs.
    - Actual Dec 2025 full-month fee ratio (incl. Tier 2 Dec 28-31 GMV & Spend) matches ~9.50%.
    - All 3 models share identical non-L0 evaluation origin count.
    """
    adapter = ExcelCsvAdapter()
    aug_nov, _ = adapter.load_excel(raw_data_paths["aug_nov_excel"])
    dec_tbl, _ = adapter.load_excel(raw_data_paths["dec_excel"])
    promo_map = adapter.load_promo_calendar(raw_data_paths["promo_csv"])
    merged = adapter.merge_tables([aug_nov, dec_tbl], promo_calendar=promo_map)

    policy = make_default_policy(
        store_id="Real_Store_CleanRoom",
        local_currency="VND",
        ad_currency="USD",
        target_fee_ratio=0.10,
        monthly_budget_quota=4500.0,
    )
    origins = [7, 10, 14, 18, 21, 25]
    report = run_conditional_rolling_backtest(
        merged, policy, year=2025, month=12, origins=origins
    )
    assert_finite_json_payload(report.model_dump(mode="json"))

    assert len(report.origin_results) == 6
    assert set(report.l0_trigger_origins) | set(report.evaluated_non_l0_origins) == set(origins)
    assert set(report.l0_trigger_origins).isdisjoint(set(report.evaluated_non_l0_origins))
    assert len(report.evaluated_non_l0_origins) >= 4

    for res in report.origin_results:
        assert res.actual_fee_ratio == pytest.approx(0.0950, abs=0.002)

    n_eval = len(report.evaluated_non_l0_origins)
    for key in ("baseline0", "baseline1", "proposed"):
        m = report.summary[key]
        assert m.n_origins == n_eval
        assert np.isfinite(m.mae_pp) and m.mae_pp >= 0.0
        assert np.isfinite(m.rmse_pp) and m.rmse_pp >= m.mae_pp - 1e-9

    snap20 = evaluate(merged, make_request(date(2025, 12, 20), policy))
    assert_finite_json_payload(snap20.model_dump(mode="json"))
    assert snap20.meta.capability_tier == "L2"
