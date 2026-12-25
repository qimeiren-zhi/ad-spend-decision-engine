"""
Zero-future-leakage and conditional rolling-origin backtest fairness tests.

Directly enforces MATH_SPEC.md (v1.5) §2.2, §2.4, §4.1, §6 (including R4)
and ARCHITECTURE.md (v2.0) §1, §6.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.adapters.excel_csv_adapter import ExcelCsvAdapter
from src.engine.solver import evaluate
from src.evaluation.baselines import (
    predict_baseline0_fee_ratio,
    predict_baseline1_fee_ratio,
)
from src.evaluation.rolling_backtest import run_conditional_rolling_backtest
from src.schemas.data_contract import CanonicalDailyRow, RawCanonicalTable
from tests.conftest import (
    assert_no_nan_in_payload,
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
    the exogenous date & is_promo calendar intact) MUST produce a bit-for-bit identical
    DecisionSnapshot at decision_date = tau.

    This single invariant simultaneously guards against future leakage in:
    - causal cold-start masking
    - FX self-calibration
    - L2 local-currency DOW regression
    - non-promo WLS & weighted centroid
    - spend-controlled promo multiplier
    - weighted centered MBB residual pool
    - Q1-Q4 solver outputs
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
                    ad_gr_ad=None if r.ad_gr_ad is None else 0.01,  # insane implied FX!
                    attr_share=0.95,
                    is_promo=r.is_promo,  # exogenous calendar stays identical
                )
            )
        else:
            poisoned_rows.append(r)

    poisoned_table = clean_table.model_copy(update={"rows": poisoned_rows})
    policy = make_default_policy(
        target_fee_ratio=0.10,
        monthly_budget_quota=4800.0,
        target_gmv_ref=50000.0,
    )
    req = make_request(tau_date, policy)

    snap_clean = evaluate(clean_table, req)
    snap_poisoned = evaluate(poisoned_table, req)

    assert snap_clean.model_dump() == snap_poisoned.model_dump(), (
        f"Future leakage detected at tau={tau_date}!"
    )


def test_no_future_leakage_when_truncating_future_observations() -> None:
    """
    Keeping only rows with date <= tau (plus exogenous future promo dates with no obs,
    or evaluating directly on truncated data when no future promo exists) must match
    the full-table evaluation at tau.
    """
    full_table = make_synthetic_bilateral_month(promo_days=(8, 9, 10, 11, 12), seed=1002)
    tau_date = date(2025, 12, 20)
    truncated_rows = [r for r in full_table.rows if r.date <= tau_date]
    truncated_table = full_table.model_copy(update={"rows": truncated_rows})

    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=4500.0)
    req = make_request(tau_date, policy)

    snap_full = evaluate(full_table, req)
    snap_trunc = evaluate(truncated_table, req)
    assert snap_full.model_dump() == snap_trunc.model_dump()


# ---------------------------------------------------------------------------
# 2. Baseline 0 & Baseline 1 Exact Conditional Formulas (MATH_SPEC.md §6)
# ---------------------------------------------------------------------------


def test_baseline0_and_baseline1_exact_conditional_formulas() -> None:
    """
    Verify exact conditional response definitions under identical actual_rem_spend:
    - B0: G_rem^B0 = ROI_{P_tau}^plat * S_rem^actual
    - B1: G_rem^B1 = ROI_{P_tau}^plat * kappa_{P_tau} * S_rem^actual
    """
    s_obs = 2000.0
    g_obs = 18000.0
    roi_plat = 10.0
    kappa = 0.90
    s_rem_actual = 1500.0

    # B0: G_rem = 10 * 1500 = 15000 -> rho = 3500 / 33000
    b0 = predict_baseline0_fee_ratio(s_obs, g_obs, roi_plat, s_rem_actual)
    assert b0 == pytest.approx(3500.0 / 33000.0, rel=1e-12)

    # B1: G_rem = 10 * 0.90 * 1500 = 13500 -> rho = 3500 / 31500
    b1 = predict_baseline1_fee_ratio(s_obs, g_obs, roi_plat, kappa, s_rem_actual)
    assert b1 == pytest.approx(3500.0 / 31500.0, rel=1e-12)

    # Guard against missing paired metrics (None) or zero denominator
    assert predict_baseline0_fee_ratio(s_obs, g_obs, None, s_rem_actual) is None
    assert predict_baseline1_fee_ratio(s_obs, g_obs, roi_plat, None, s_rem_actual) is None
    assert predict_baseline0_fee_ratio(0.0, 0.0, 10.0, 0.0) is None


# ---------------------------------------------------------------------------
# 3. Same-Condition {S_t^actual} & Common Non-L0 Evaluation Set (MATH_SPEC R4)
# ---------------------------------------------------------------------------


def test_rolling_backtest_same_condition_and_l0_origin_isolation() -> None:
    """
    Construct a month where early origins (tau=7, 10) trigger L0 due to promo days
    reducing N_pair^np < 7, while later origins (tau=14, 18, 21, 25) run L1.
    Verify:
    1) Early L0 origins are flagged in l0_trigger_origins with proposed_pred_fee_ratio is None.
    2) B0, B1, and Proposed are strictly evaluated on the EXACT SAME non-L0 origin subset.
    3) All three models condition on the identical actual_rem_spend_series {S_t^actual}.
    4) Summary MAE/RMSE (in percentage points, pp) match exact recomputation on non-L0 origins.
    """
    # Promo on days 2, 3, 4, 5 -> by tau=7 only 3 non-promo days (L0!); by tau=10 only 6 non-promo days (L0!);
    # by tau=14 there are 10 non-promo days (L1!)
    table = make_synthetic_bilateral_month(
        promo_days=(2, 3, 4, 5),
        promo_lift=1.20,
        noise_std_rel=0.03,
        seed=1003,
    )
    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=5000.0)
    origins = [7, 10, 14, 18, 21, 25]

    report = run_conditional_rolling_backtest(
        table, policy, year=2025, month=12, origins=origins
    )

    assert report.l0_trigger_origins == [7, 10]
    assert report.evaluated_non_l0_origins == [14, 18, 21, 25]
    assert len(report.origin_results) == len(origins)

    # All 3 models MUST report identical n_origins == len(evaluated_non_l0_origins)
    for key in ("baseline0", "baseline1", "proposed"):
        assert report.summary[key].n_origins == 4

    # Verify per-origin actual spend conditioning and exact error aggregation
    by_day = {r.date.day: r for r in table.rows}
    non_l0_rows = []
    for res in report.origin_results:
        expected_rem_spends = [
            by_day[d].spend_ad + by_day[d].spend_other_ad for d in range(res.tau_day + 1, 32)
        ]
        assert res.actual_rem_spend_series == pytest.approx(expected_rem_spends, rel=1e-9)

        if res.tau_day in (7, 10):
            assert res.is_l0_trigger is True
            assert res.capability_tier == "L0"
            assert res.proposed_pred_fee_ratio is None
            assert res.proposed_abs_error_pp is None
        else:
            assert res.is_l0_trigger is False
            assert res.capability_tier in ("L1", "L2")
            assert res.proposed_pred_fee_ratio is not None
            assert res.b0_pred_fee_ratio is not None
            assert res.b1_pred_fee_ratio is not None
            non_l0_rows.append(res)

    # Recompute MAE & RMSE in pp on exact non-L0 subset
    for model_key, pred_attr, err_attr in [
        ("baseline0", "b0_pred_fee_ratio", "b0_abs_error_pp"),
        ("baseline1", "b1_pred_fee_ratio", "b1_abs_error_pp"),
        ("proposed", "proposed_pred_fee_ratio", "proposed_abs_error_pp"),
    ]:
        errs = [abs(getattr(r, pred_attr) - r.actual_fee_ratio) * 100.0 for r in non_l0_rows]
        for r, e in zip(non_l0_rows, errs):
            assert getattr(r, err_attr) == pytest.approx(e, abs=1e-9)
        expected_mae = float(np.mean(errs))
        expected_rmse = float(np.sqrt(np.mean(np.square(errs))))
        assert report.summary[model_key].mae_pp == pytest.approx(expected_mae, abs=1e-9)
        assert report.summary[model_key].rmse_pp == pytest.approx(expected_rmse, abs=1e-9)


def test_rolling_backtest_matches_direct_zero_leakage_evaluate() -> None:
    """
    Backtest's Proposed prediction at each non-L0 origin tau MUST match evaluating
    strictly on data truncated to t <= tau and plugging in {S_t^actual} under the
    'mid' scenario (zero look-ahead in backtest loop).
    """
    table = make_synthetic_bilateral_month(
        g0_usd=500.0,
        slope_b1=6.5,
        promo_days=(8, 9, 10, 11, 12),
        promo_lift=1.25,
        noise_std_rel=0.0,
        seed=1004,
    )
    # Use eta_mid = 1.0 on noiseless linear data -> Proposed should predict actual_fee_ratio EXACTLY!
    policy = make_default_policy(target_fee_ratio=0.10, monthly_budget_quota=5000.0)
    from src.schemas.data_contract import ScenarioOverrides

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
# 4. Real Dec 2025 + Aug-Nov 2025 Integration Backtest Contract Check
# ---------------------------------------------------------------------------


def test_real_dec2025_rolling_backtest_contract(raw_data_paths) -> None:
    """
    End-to-end integration contract on the real Tier 1/2 dataset (Aug-Nov + Dec 2025 + Promo):
    - Runs cleanly across all 6 standard origins {7, 10, 14, 18, 21, 25} with zero NaNs.
    - Actual Dec 2025 full-month fee ratio (using Tier 2 Dec 28-31 GMV & Spend) matches ~9.50%.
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

    assert len(report.origin_results) == 6
    assert set(report.l0_trigger_origins) | set(report.evaluated_non_l0_origins) == set(origins)
    assert set(report.l0_trigger_origins).isdisjoint(set(report.evaluated_non_l0_origins))
    assert len(report.evaluated_non_l0_origins) >= 4

    # Real Dec 2025 actual fee ratio across all 31 days is ~9.50% (EDA audit Table 2)
    for res in report.origin_results:
        assert res.actual_fee_ratio == pytest.approx(0.0950, abs=0.002)

    # All 3 models evaluated on the exact same non-L0 origins, finite metrics
    n_eval = len(report.evaluated_non_l0_origins)
    for key in ("baseline0", "baseline1", "proposed"):
        m = report.summary[key]
        assert m.n_origins == n_eval
        assert np.isfinite(m.mae_pp) and m.mae_pp >= 0.0
        assert np.isfinite(m.rmse_pp) and m.rmse_pp >= m.mae_pp - 1e-9

    # Also verify direct snapshot at tau=2025-12-20 routes to L2 with zero NaNs
    snap20 = evaluate(merged, make_request(date(2025, 12, 20), policy))
    assert_no_nan_in_payload(snap20.model_dump())
    assert snap20.meta.capability_tier == "L2"
