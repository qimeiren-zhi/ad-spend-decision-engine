"""White-box unit tests for src/evaluation (baselines & leak-free rolling backtest)."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from src.adapters.anonymizer import anonymize_policy, anonymize_table
from src.engine.solver import evaluate, fit_conditional_model
from src.evaluation import (
    predict_baseline0_fee_ratio,
    predict_baseline1_fee_ratio,
    run_conditional_rolling_backtest,
)
from src.schemas.data_contract import (
    CanonicalDailyRow,
    EvaluateRequest,
    RawCanonicalTable,
    StorePolicyConfig,
)
from src.schemas.exceptions import InvalidDecisionDateError


def _make_synthetic_l2_table_and_policy(
    *,
    cross_currency: bool = False,
    fx_rate: float = 5.0,
) -> tuple[RawCanonicalTable, StorePolicyConfig]:
    """Build 3 full pure-ops prior months + full 31-day paired December 2026 (L2 tier)."""
    rows: list[CanonicalDailyRow] = []
    # Sept, Oct, Nov 2026: pure-ops history with promo days (>= 6 promo days total -> L2)
    cur = date(2026, 9, 1)
    end_hist = date(2026, 11, 30)
    idx = 0
    while cur <= end_hist:
        is_promo = 1 if (cur.day in (11, 12, 25)) else 0
        dow_mult = 1.0 + 0.08 * math.sin(cur.weekday() * 0.9)
        base_gmv_ad = 1000.0 * dow_mult * (1.20 if is_promo else 1.0)
        gmv_local = base_gmv_ad * (fx_rate if cross_currency else 1.0)
        gr_local = gmv_local * 1.08
        rows.append(
            CanonicalDailyRow(
                date=cur,
                gmv_local=gmv_local,
                gr_local=gr_local,
                refund_local=gmv_local * 0.04,
                spend_ad=None,
                spend_other_ad=0.0,
                ad_gr_ad=None,
                attr_share=None,
                is_promo=is_promo,
            )
        )
        cur += timedelta(days=1)
        idx += 1

    # Dec 2026: complete 31 paired days with positive slope and slight noise
    for day_num in range(1, 32):
        d = date(2026, 12, day_num)
        is_promo = 1 if day_num in (12, 24) else 0
        dow_mult = 1.0 + 0.08 * math.sin(d.weekday() * 0.9)
        spend_ad = 80.0 + 30.0 * math.sin(day_num * 0.7) + 15.0 * (day_num % 3)
        gmv_ad = dow_mult * (1.18 if is_promo else 1.0) * (600.0 + 4.0 * spend_ad)
        gmv_local = gmv_ad * (fx_rate if cross_currency else 1.0)
        gr_local = gmv_local * 1.10
        attr_share = 0.45
        ad_gr_ad = (gr_local * attr_share) / (fx_rate if cross_currency else 1.0)
        rows.append(
            CanonicalDailyRow(
                date=d,
                gmv_local=gmv_local,
                gr_local=gr_local,
                refund_local=gmv_local * 0.03,
                spend_ad=spend_ad,
                spend_other_ad=0.0,
                ad_gr_ad=ad_gr_ad,
                attr_share=attr_share,
                is_promo=is_promo,
            )
        )

    local_curr = "THB" if cross_currency else "USD"
    table = RawCanonicalTable(
        store_id="store_l2_test",
        local_currency=local_curr,
        ad_currency="USD",
        rows=rows,
    )
    policy = StorePolicyConfig(
        store_id="store_l2_test",
        local_currency=local_curr,
        ad_currency="USD",
        target_fee_ratio=0.12,
        monthly_budget_quota=5000.0,
        budget_currency="USD",
        fallback_fx_rate=fx_rate if cross_currency else None,
        platform_roi_cap=20.0,
    )
    return table, policy


def _make_early_l0_table_and_policy() -> tuple[RawCanonicalTable, StorePolicyConfig]:
    """December 2026 only with promo on day 1-2 so tau=7 has < 7 non-promo paired days (L0)."""
    rows: list[CanonicalDailyRow] = []
    for day_num in range(1, 32):
        d = date(2026, 12, day_num)
        # Days 1-3 are promo, so at tau=7 only 4 non-promo paired days -> L0!
        is_promo = 1 if day_num in (1, 2, 3) else 0
        spend_ad = 100.0 + 25.0 * math.sin(day_num * 0.8) + 10.0 * (day_num % 4)
        gmv_ad = (1.15 if is_promo else 1.0) * (500.0 + 3.5 * spend_ad)
        rows.append(
            CanonicalDailyRow(
                date=d,
                gmv_local=gmv_ad,
                gr_local=gmv_ad * 1.05,
                refund_local=0.0,
                spend_ad=spend_ad,
                spend_other_ad=0.0,
                ad_gr_ad=gmv_ad * 0.4,
                attr_share=0.4,
                is_promo=is_promo,
            )
        )

    table = RawCanonicalTable(
        store_id="store_early_l0",
        local_currency="USD",
        ad_currency="USD",
        rows=rows,
    )
    policy = StorePolicyConfig(
        store_id="store_early_l0",
        local_currency="USD",
        ad_currency="USD",
        target_fee_ratio=0.15,
        monthly_budget_quota=6000.0,
        budget_currency="USD",
    )
    return table, policy


class TestBaselines:
    def test_normal_predictions(self) -> None:
        # B0: g_rem = 5.0 * 200 = 1000; fr = (100+200)/(500+1000) = 0.2
        b0 = predict_baseline0_fee_ratio(100.0, 500.0, 5.0, 200.0)
        assert b0 == pytest.approx(0.2)

        # B1: g_rem = 5.0 * 0.8 * 200 = 800; fr = 300/1300
        b1 = predict_baseline1_fee_ratio(100.0, 500.0, 5.0, 0.8, 200.0)
        assert b1 == pytest.approx(300.0 / 1300.0)

    def test_missing_roi_or_kappa_returns_none(self) -> None:
        assert predict_baseline0_fee_ratio(100.0, 500.0, None, 200.0) is None
        assert predict_baseline1_fee_ratio(100.0, 500.0, None, 0.8, 200.0) is None
        assert predict_baseline1_fee_ratio(100.0, 500.0, 5.0, None, 200.0) is None

    def test_zero_denominator_rules(self) -> None:
        assert predict_baseline0_fee_ratio(0.0, 0.0, 5.0, 0.0) is None
        assert predict_baseline1_fee_ratio(0.0, 0.0, 5.0, 1.0, 0.0) is None
        assert predict_baseline0_fee_ratio(50.0, 0.0, 0.0, 100.0) == "INF"
        assert predict_baseline1_fee_ratio(50.0, 0.0, 5.0, 0.0, 100.0) == "INF"


class TestRollingBacktest:
    def test_l2_month_metrics_and_ssot(self) -> None:
        table, policy = _make_synthetic_l2_table_and_policy(cross_currency=False)
        origins = [7, 10, 14, 18, 21, 25]
        report = run_conditional_rolling_backtest(table, policy, 2026, 12, origins=origins)

        assert report.store_id == table.store_id
        assert report.year == 2026
        assert report.month == 12
        assert report.display_currency == "USD"
        assert report.is_anonymized_demo is False
        assert report.origins == origins
        assert report.l0_trigger_origins == []
        assert report.evaluated_non_l0_origins == origins

        for key in ("baseline0", "baseline1", "proposed"):
            assert report.summary[key].n_origins == len(origins)

        # Verify exact MAE / RMSE in percentage points
        for model_key, attr in (
            ("baseline0", "b0_abs_error_pp"),
            ("baseline1", "b1_abs_error_pp"),
            ("proposed", "proposed_abs_error_pp"),
        ):
            errs = np.array([getattr(r, attr) for r in report.origin_results], dtype=np.float64)
            assert report.summary[model_key].mae_pp == pytest.approx(float(np.mean(errs)))
            assert report.summary[model_key].rmse_pp == pytest.approx(
                float(np.sqrt(np.mean(errs ** 2)))
            )

        # Confirm SSOT consistency with fit_conditional_model and evaluate()
        r14 = next(r for r in report.origin_results if r.tau_day == 14)
        assert r14.capability_tier == "L2"
        req14 = EvaluateRequest(decision_date=date(2026, 12, 14), policy=policy)
        fit14 = fit_conditional_model(table, req14)
        snap14 = evaluate(table, req14)
        assert snap14.meta.capability_tier == r14.capability_tier
        assert snap14.q1_status.obs_spend == pytest.approx(fit14.obs_spend)
        assert snap14.q1_status.obs_gmv == pytest.approx(fit14.obs_gmv)
        assert fit14.g0_mid is not None and fit14.m_mid is not None
        g_rem_expected = sum(
            float(fit14.psi_rem[i]) * (fit14.g0_mid + fit14.m_mid * r14.actual_rem_spend_series[i])
            for i in range(len(r14.actual_rem_spend_series))
        )
        expected_prop = (fit14.obs_spend + sum(r14.actual_rem_spend_series)) / (
            fit14.obs_gmv + g_rem_expected
        )
        assert r14.proposed_pred_fee_ratio == pytest.approx(expected_prop)

    def test_l0_isolation_and_common_eval_set(self) -> None:
        table, policy = _make_early_l0_table_and_policy()
        report = run_conditional_rolling_backtest(table, policy, 2026, 12, origins=[7, 14, 21])

        assert 7 in report.l0_trigger_origins
        assert 7 not in report.evaluated_non_l0_origins
        assert report.evaluated_non_l0_origins == [14, 21]

        r7 = next(r for r in report.origin_results if r.tau_day == 7)
        assert r7.is_l0_trigger is True
        assert r7.capability_tier == "L0"
        assert r7.l0_reason is not None
        assert r7.proposed_pred_fee_ratio is None
        assert r7.proposed_abs_error_pp is None
        # B0/B1 still compute per-origin predictions from t <= tau
        assert r7.b0_pred_fee_ratio is not None
        assert r7.b1_pred_fee_ratio is not None

        # All 3 models evaluated on the exact same non-L0 subset
        assert report.summary["baseline0"].n_origins == 2
        assert report.summary["baseline1"].n_origins == 2
        assert report.summary["proposed"].n_origins == 2

    @pytest.mark.parametrize("scale", [0.01, 3.7, 1000.0])
    def test_scaling_invariance(self, scale: float) -> None:
        table, policy = _make_synthetic_l2_table_and_policy(cross_currency=True, fx_rate=5.0)
        base_report = run_conditional_rolling_backtest(
            table, policy, 2026, 12, origins=[10, 18, 25]
        )
        scaled_table = anonymize_table(table, scale, store_alias="scaled")
        scaled_policy = anonymize_policy(policy, scale, store_alias="scaled")
        scaled_report = run_conditional_rolling_backtest(
            scaled_table, scaled_policy, 2026, 12, origins=[10, 18, 25]
        )

        assert scaled_report.evaluated_non_l0_origins == base_report.evaluated_non_l0_origins
        for br, sr in zip(base_report.origin_results, scaled_report.origin_results):
            assert sr.actual_fee_ratio == pytest.approx(br.actual_fee_ratio, rel=1e-9, abs=1e-12)
            assert sr.b0_pred_fee_ratio == pytest.approx(br.b0_pred_fee_ratio, rel=1e-9, abs=1e-12)
            assert sr.b1_pred_fee_ratio == pytest.approx(br.b1_pred_fee_ratio, rel=1e-9, abs=1e-12)
            assert sr.proposed_pred_fee_ratio == pytest.approx(
                br.proposed_pred_fee_ratio, rel=1e-9, abs=1e-12
            )
            assert sr.proposed_abs_error_pp == pytest.approx(
                br.proposed_abs_error_pp, rel=1e-9, abs=1e-12
            )
        for key in ("baseline0", "baseline1", "proposed"):
            assert scaled_report.summary[key].mae_pp == pytest.approx(
                base_report.summary[key].mae_pp, rel=1e-9, abs=1e-12
            )
            assert scaled_report.summary[key].rmse_pp == pytest.approx(
                base_report.summary[key].rmse_pp, rel=1e-9, abs=1e-12
            )

    @pytest.mark.parametrize("cross_currency", [False, True])
    def test_zero_future_leakage(self, cross_currency: bool) -> None:
        table, policy = _make_synthetic_l2_table_and_policy(
            cross_currency=cross_currency, fx_rate=5.0
        )
        tau_day = 14
        cutoff = date(2026, 12, tau_day)

        base_report = run_conditional_rolling_backtest(
            table, policy, 2026, 12, origins=[tau_day]
        )

        # Mutate ALL non-spend future observations while keeping {S_t_actual} constant
        mutated_rows: list[CanonicalDailyRow] = []
        for r in table.rows:
            if r.date > cutoff:
                new_gmv = r.gmv_local * 5.0 + 99999.0
                new_gr = new_gmv * 1.25
                mutated_rows.append(
                    CanonicalDailyRow(
                        date=r.date,
                        gmv_local=new_gmv,
                        gr_local=new_gr,
                        refund_local=new_gmv * 0.1,
                        spend_ad=r.spend_ad,
                        spend_other_ad=r.spend_other_ad,
                        ad_gr_ad=new_gr * 0.8 * (0.2 if cross_currency else 1.0),
                        attr_share=0.95,
                        is_promo=r.is_promo,
                    )
                )
            else:
                mutated_rows.append(r)

        mutated_table = RawCanonicalTable(
            store_id=table.store_id,
            local_currency=table.local_currency,
            ad_currency=table.ad_currency,
            rows=mutated_rows,
        )
        mutated_report = run_conditional_rolling_backtest(
            mutated_table, policy, 2026, 12, origins=[tau_day]
        )

        b_res = base_report.origin_results[0]
        m_res = mutated_report.origin_results[0]
        assert m_res.b0_pred_fee_ratio == b_res.b0_pred_fee_ratio
        assert m_res.b1_pred_fee_ratio == b_res.b1_pred_fee_ratio
        assert m_res.proposed_pred_fee_ratio == b_res.proposed_pred_fee_ratio
        assert m_res.capability_tier == b_res.capability_tier
        assert m_res.actual_rem_spend_series == b_res.actual_rem_spend_series
        # Ground-truth actual fee ratio DID change
        assert m_res.actual_fee_ratio != b_res.actual_fee_ratio

    @pytest.mark.parametrize("bad_origin", [0, -1, 31, 32, True])
    def test_invalid_origin_raises(self, bad_origin: object) -> None:
        table, policy = _make_synthetic_l2_table_and_policy()
        with pytest.raises(InvalidDecisionDateError):
            run_conditional_rolling_backtest(
                table, policy, 2026, 12, origins=[bad_origin]  # type: ignore[list-item]
            )

    def test_invalid_month_and_incomplete_month_raise(self) -> None:
        table, policy = _make_synthetic_l2_table_and_policy()
        with pytest.raises(ValueError):
            run_conditional_rolling_backtest(table, policy, 2026, 13, origins=[7])

        # Drop last day of December
        short_rows = [r for r in table.rows if r.date != date(2026, 12, 31)]
        short_table = RawCanonicalTable(
            store_id=table.store_id,
            local_currency=table.local_currency,
            ad_currency=table.ad_currency,
            rows=short_rows,
        )
        with pytest.raises(ValueError):
            run_conditional_rolling_backtest(short_table, policy, 2026, 12, origins=[7])

        # Pure-ops month (spend_ad=None) cannot be backtested
        with pytest.raises(ValueError):
            run_conditional_rolling_backtest(table, policy, 2026, 11, origins=[7])
