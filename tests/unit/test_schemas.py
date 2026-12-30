"""White-box unit tests verifying frozen boundary schemas and domain exceptions."""

from __future__ import annotations

import json
import math
from datetime import date

import pytest
from pydantic import ValidationError

from src.schemas import (
    ActionCard,
    ActionScenarioForecast,
    AuditTrace,
    BacktestMetricSummary,
    BacktestReport,
    BudgetStateMeta,
    CanonicalDailyRow,
    DecisionSnapshot,
    EvaluateRequest,
    FxCalibrationError,
    FxCalibrationMeta,
    GuardrailInfo,
    InvalidDecisionDateError,
    L0ScenarioPoint,
    L0SliderReference,
    OriginBacktestResult,
    Q1Status,
    Q2Feasibility,
    Q3Actions,
    Q4Pivot,
    RawCanonicalTable,
    ScenarioOverrides,
    ScenarioProjection,
    SnapshotMeta,
    StatusQuoProjection,
    StorePolicyConfig,
    Tier3SheetForbiddenError,
)


def _make_l2_snapshot(**overrides: object) -> DecisionSnapshot:
    payload = {
        "meta": SnapshotMeta(
            store_alias="Store_Alpha_SEA",
            decision_date=date(2025, 12, 20),
            month_total_days=31,
            remaining_days=11,
            capability_tier="L2",
            is_deterministic_l0=False,
            l0_reason=None,
            display_currency=" usd ",
            local_currency=" vnd ",
            fx_calibration=FxCalibrationMeta(
                rate_local_per_ad=26360.0,
                method="ROBUST_MEDIAN_NATIVE",
                valid_days_used=20,
                fallback_warning=False,
            ),
            budget_state=BudgetStateMeta(
                monthly_budget_quota=4500.0,
                remaining_soft_budget=608.37,
                effective_search_cap=608.37,
                budget_confirmed=True,
                scale_locked_by_unconfirmed_budget=False,
            ),
            l0_slider_reference=None,
            is_anonymized_demo=True,
        ),
        "q1_status": Q1Status(
            obs_spend=3891.63,
            obs_gmv=0.0,
            obs_fee_ratio="INF",
            target_fee_ratio=0.10,
            paired_coverage_days=20,
            obs_total_days=20,
            obs_plat_roi=9.46,
            obs_kappa=0.922,
            recent_subsidy_factor_s=0.898,
            recent_attr_share_a=0.962,
            status_quo=StatusQuoProjection(
                rem_spend_plan=1820.50,
                fee_ratio_p10=0.098,
                fee_ratio_p50=0.106,
                fee_ratio_p90="INF",
                deterministic_fee_ratio_range=None,
                p_hit=0.18,
            ),
        ),
        "q2_feasibility": Q2Feasibility(
            verdict="FEASIBLE",
            active_threshold_theta=0.70,
            active_scenario="mid",
            p_hit_soft_base=0.96,
            p_hit_all_by_scenario={"lo": 0.99, "mid": 0.96, "hi": 0.42},
            best_p_hit_all=0.99,
            l0_common_feasible=None,
            master_regime_by_scenario={"lo": "A", "mid": "A", "hi": "A"},
            stop_headroom_delta0_mid=1124.50,
            guardrail=GuardrailInfo(
                high_spend_kappa=0.922,
                high_spend_plat_roi=9.46,
                roi_guard_cap=20.0,
            ),
            reason_code="FEASIBLE_WITHIN_SOFT_BUDGET",
        ),
        "q3_actions": Q3Actions(
            effective_scenario="mid",
            status_quo_feasible=False,
            actions=[
                ActionCard(
                    action_type="STOP",
                    feasible=True,
                    rem_spend_lo=0.0,
                    rem_spend_hi=0.0,
                    recommended_rem_spend=0.0,
                    daily_spend_avg=0.0,
                    fee_ratio_p10=0.072,
                    fee_ratio_p50=0.079,
                    fee_ratio_p90=0.087,
                    p_hit=0.96,
                    friction_flags=["COLD_START_RISK_GT_5D"],
                ),
                ActionCard(
                    action_type="THROTTLE",
                    feasible=True,
                    rem_spend_lo=0.0,
                    rem_spend_hi=608.37,
                    recommended_rem_spend=304.19,
                    daily_spend_avg=27.65,
                    fee_ratio_p10=0.076,
                    fee_ratio_p50=0.083,
                    fee_ratio_p90=0.091,
                    p_hit=0.94,
                    friction_flags=["LOW_SPEND_NO_ROI_GUARDRAIL"],
                ),
                ActionCard(
                    action_type="SCALE",
                    feasible=False,
                    friction_flags=["EXCEEDS_SEARCH_CAP"],
                ),
            ],
        ),
        "q4_pivot": Q4Pivot(
            triggered=False,
            trigger_mode="OPTIONAL_IF_ABANDON_RATIO",
            blocked_reason=None,
            approved_budget_cap=608.37,
            primary_scenario="mid",
            projections_by_scenario={
                "lo": ScenarioProjection(
                    gmv_p10=48200.0,
                    gmv_p50=51400.0,
                    gmv_p90=54600.0,
                    fee_ratio_p50=0.088,
                ),
                "mid": ScenarioProjection(
                    gmv_p10=47100.0,
                    gmv_p50=50200.0,
                    gmv_p90=53400.0,
                    fee_ratio_p50=0.090,
                ),
                "hi": ScenarioProjection(
                    gmv_p10=45900.0,
                    gmv_p50=49000.0,
                    gmv_p90=52100.0,
                    fee_ratio_p50=0.092,
                ),
            },
            target_gmv_progress_mid=1.004,
            daily_allocation_plan=[],
        ),
        "audit_trace": AuditTrace(
            block_length_L=2,
            mbb_weighting="DECAY_BLOCK_WEIGHTED_CENTERED",
            mbb_residual_mean_after_centering=0.0,
            non_promo_days_used=14,
            promo_days_used=6,
            promo_multiplier_used=1.05,
            promo_multiplier_source="SPEND_CONTROLLED_WLS",
            wls_slope_raw=6.60,
            wls_slope_clipped=6.60,
            slope_max_cap=8.07,
            scenario_multipliers={"lo": 0.6, "mid": 0.8, "hi": 1.0},
        ),
    }
    payload.update(overrides)
    return DecisionSnapshot(**payload)  # type: ignore[arg-type]


def _make_l0_snapshot(**overrides: object) -> DecisionSnapshot:
    payload = {
        "meta": SnapshotMeta(
            store_alias="Store_Alpha_SEA",
            decision_date=date(2025, 12, 10),
            month_total_days=31,
            remaining_days=21,
            capability_tier="L0",
            is_deterministic_l0=True,
            l0_reason="NON_POSITIVE_SLOPE",
            display_currency="USD",
            local_currency="VND",
            fx_calibration=FxCalibrationMeta(
                rate_local_per_ad=26000.0,
                method="ROBUST_MEDIAN_NATIVE",
                valid_days_used=10,
                fallback_warning=False,
            ),
            budget_state=BudgetStateMeta(
                monthly_budget_quota=None,
                remaining_soft_budget=500.0,
                effective_search_cap=500.0,
                budget_confirmed=False,
                scale_locked_by_unconfirmed_budget=True,
            ),
            l0_slider_reference=L0SliderReference(
                g_bar_w=1200.0,
                s_bar_w=100.0,
                m_range=(0.0, 12.0),
            ),
        ),
        "q1_status": Q1Status(
            obs_spend=1000.0,
            obs_gmv=12000.0,
            obs_fee_ratio=1000.0 / 12000.0,
            target_fee_ratio=0.10,
            paired_coverage_days=10,
            obs_total_days=10,
            status_quo=StatusQuoProjection(
                rem_spend_plan=2100.0,
                deterministic_fee_ratio_range=(0.08, "INF"),
            ),
        ),
        "q2_feasibility": Q2Feasibility(
            verdict="BORDERLINE",
            l0_common_feasible=False,
            master_regime_by_scenario={"lo": "B", "mid": "B", "hi": "B"},
            stop_headroom_delta0_mid=200.0,
            guardrail=GuardrailInfo(),
            reason_code="L0_PARTIAL_SCENARIO_FEASIBLE",
        ),
        "q3_actions": Q3Actions(
            effective_scenario="mid",
            status_quo_feasible=False,
            actions=[
                ActionCard(
                    action_type="STOP",
                    feasible=True,
                    rem_spend_lo=0.0,
                    rem_spend_hi=0.0,
                    recommended_rem_spend=0.0,
                    daily_spend_avg=0.0,
                    deterministic_fee_ratio=0.083,
                ),
                ActionCard(
                    action_type="SCALE",
                    feasible=False,
                    friction_flags=[
                        "SCALE_BLOCKED_ZERO_SLOPE",
                        "SCALE_LOCKED_UNCONFIRMED_BUDGET",
                    ],
                ),
            ],
        ),
        "q4_pivot": Q4Pivot(
            triggered=False,
            trigger_mode="NOT_TRIGGERED",
            blocked_reason="ZERO_MARGINAL_RETURN",
            approved_budget_cap=0.0,
            projections_by_scenario={
                "lo": ScenarioProjection(
                    gmv_deterministic=30000.0,
                    fee_ratio_deterministic=0.09,
                ),
                "mid": ScenarioProjection(
                    gmv_deterministic=30000.0,
                    fee_ratio_deterministic=0.09,
                ),
                "hi": ScenarioProjection(
                    gmv_deterministic=30000.0,
                    fee_ratio_deterministic=0.09,
                ),
            },
        ),
        "audit_trace": AuditTrace(
            non_promo_days_used=5,
            promo_days_used=0,
            promo_multiplier_used=1.0,
            promo_multiplier_source="DEFAULT_CONFIG",
            wls_slope_raw=-1.2,
            wls_slope_clipped=0.0,
        ),
    }
    payload.update(overrides)
    return DecisionSnapshot(**payload)  # type: ignore[arg-type]


def test_exceptions_are_value_errors() -> None:
    for exc_cls in (
        Tier3SheetForbiddenError,
        FxCalibrationError,
        InvalidDecisionDateError,
    ):
        assert issubclass(exc_cls, ValueError)
        err = exc_cls("boom")
        assert isinstance(err, ValueError)
        assert str(err) == "boom"


class TestCanonicalDailyRow:
    def test_rejects_tau_derived_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            CanonicalDailyRow(
                date=date(2025, 12, 1),
                gmv_local=100.0,
                is_cold_start=0,  # type: ignore[call-arg]
            )
        with pytest.raises(ValidationError):
            CanonicalDailyRow(
                date=date(2025, 12, 1),
                gmv_local=100.0,
                fx_local_per_ad=26000.0,  # type: ignore[call-arg]
            )

    def test_gr_ge_gmv_tolerance(self) -> None:
        row = CanonicalDailyRow(
            date=date(2025, 12, 1),
            gmv_local=100.0,
            gr_local=100.0 - 5e-7,
        )
        assert row.gr_local is not None
        with pytest.raises(ValidationError):
            CanonicalDailyRow(
                date=date(2025, 12, 1),
                gmv_local=100.0,
                gr_local=100.0 - 2e-6,
            )

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_rejects_non_finite_floats(self, bad: float) -> None:
        with pytest.raises(ValidationError):
            CanonicalDailyRow(date=date(2025, 12, 1), gmv_local=bad)
        with pytest.raises(ValidationError):
            CanonicalDailyRow(date=date(2025, 12, 1), gmv_local=10.0, spend_ad=bad)
        with pytest.raises(ValidationError):
            CanonicalDailyRow(date=date(2025, 12, 1), gmv_local=10.0, attr_share=bad)

    def test_accepts_pure_ops_and_tier2_tail_rows(self) -> None:
        pure_ops = CanonicalDailyRow(
            date=date(2025, 8, 5),
            gmv_local=500000.0,
            gr_local=550000.0,
            spend_ad=None,
            ad_gr_ad=None,
            attr_share=None,
        )
        assert pure_ops.spend_ad is None
        tier2_tail = CanonicalDailyRow(
            date=date(2025, 12, 30),
            gmv_local=1000.0,
            spend_ad=100.0,
            ad_gr_ad=None,
            attr_share=None,
        )
        assert tier2_tail.ad_gr_ad is None


class TestRawCanonicalTable:
    def test_accepts_unsorted_and_normalizes_currency(self) -> None:
        table = RawCanonicalTable(
            store_id="demo_store",
            local_currency=" vnd ",
            ad_currency=" usd ",
            rows=[
                CanonicalDailyRow(date=date(2025, 12, 3), gmv_local=10.0),
                CanonicalDailyRow(date=date(2025, 12, 1), gmv_local=20.0),
            ],
        )
        assert table.local_currency == "VND"
        assert table.ad_currency == "USD"
        assert [r.date for r in table.rows] == [date(2025, 12, 3), date(2025, 12, 1)]

    def test_rejects_duplicate_dates(self) -> None:
        with pytest.raises(ValidationError):
            RawCanonicalTable(
                store_id="demo_store",
                local_currency="VND",
                ad_currency="USD",
                rows=[
                    CanonicalDailyRow(date=date(2025, 12, 1), gmv_local=10.0),
                    CanonicalDailyRow(date=date(2025, 12, 1), gmv_local=20.0),
                ],
            )


class TestStorePolicyConfig:
    def test_accepts_quota_ratio_and_normalizes_currencies(self) -> None:
        policy = StorePolicyConfig(
            store_id="store_1",
            local_currency=" vnd ",
            ad_currency="usd",
            target_fee_ratio=0.1,
            target_gmv_ref=10000.0,
            target_gmv_currency=" vnd ",
            monthly_budget_quota_ratio=0.12,
            budget_currency=" usd ",
        )
        assert policy.local_currency == "VND"
        assert policy.target_gmv_currency == "VND"
        assert policy.budget_currency == "USD"
        assert policy.monthly_budget_quota_ratio == 0.12

    def test_rejects_currencies_outside_pair(self) -> None:
        with pytest.raises(ValidationError):
            StorePolicyConfig(
                store_id="store_1",
                local_currency="VND",
                ad_currency="USD",
                target_fee_ratio=0.1,
                target_gmv_currency="THB",
            )
        with pytest.raises(ValidationError):
            StorePolicyConfig(
                store_id="store_1",
                local_currency="VND",
                ad_currency="USD",
                target_fee_ratio=0.1,
                budget_currency="EUR",
            )

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_rejects_non_finite_floats(self, bad: float) -> None:
        with pytest.raises(ValidationError):
            StorePolicyConfig(
                store_id="store_1",
                local_currency="VND",
                ad_currency="USD",
                target_fee_ratio=bad,
            )
        with pytest.raises(ValidationError):
            StorePolicyConfig(
                store_id="store_1",
                local_currency="VND",
                ad_currency="USD",
                target_fee_ratio=0.1,
                monthly_budget_quota_ratio=bad,
            )


class TestScenarioOverridesAndRequest:
    @pytest.mark.parametrize("length", [0, 2, 4])
    def test_rejects_invalid_l0_scenario_lengths(self, length: int) -> None:
        pts = [L0ScenarioPoint(g0=100.0, m=1.0) for _ in range(length)]
        with pytest.raises(ValidationError):
            ScenarioOverrides(l0_manual_scenarios=pts)

    def test_accepts_l0_scenario_lengths_1_and_3(self) -> None:
        assert len(ScenarioOverrides(l0_manual_scenarios=[L0ScenarioPoint(g0=10.0, m=0.0)]).l0_manual_scenarios or []) == 1
        pts3 = [L0ScenarioPoint(g0=10.0, m=m) for m in (0.0, 1.0, 2.0)]
        assert len(ScenarioOverrides(l0_manual_scenarios=pts3).l0_manual_scenarios or []) == 3

    def test_validates_slope_multipliers_keys_and_ordering(self) -> None:
        ok = ScenarioOverrides(slope_multipliers={"lo": 0.6, "mid": 0.8, "hi": 1.0})
        assert ok.slope_multipliers is not None
        ok_eq = ScenarioOverrides(slope_multipliers={"lo": 0.5, "mid": 0.5, "hi": 0.5})
        assert ok_eq.slope_multipliers is not None

        with pytest.raises(ValidationError):
            ScenarioOverrides(slope_multipliers={"lo": 0.6, "mid": 0.8})  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            ScenarioOverrides(slope_multipliers={"lo": 0.9, "mid": 0.8, "hi": 1.0})
        with pytest.raises(ValidationError):
            ScenarioOverrides(slope_multipliers={"lo": 0.6, "mid": 0.8, "hi": 1.1})
        with pytest.raises(ValidationError):
            ScenarioOverrides(slope_multipliers={"lo": 0.0, "mid": 0.5, "hi": 1.0})

    def test_evaluate_request_forbids_extra(self) -> None:
        req = EvaluateRequest(
            decision_date=date(2025, 12, 20),
            policy=StorePolicyConfig(
                store_id="s1",
                local_currency="VND",
                ad_currency="USD",
                target_fee_ratio=0.1,
            ),
        )
        assert req.overrides.promo_multiplier is None
        with pytest.raises(ValidationError):
            EvaluateRequest(
                decision_date=date(2025, 12, 20),
                policy=req.policy,
                extra_field=123,  # type: ignore[call-arg]
            )


class TestDecisionSnapshot:
    def test_l2_and_l0_serialize_cleanly_with_inf_and_no_nan(self) -> None:
        for snap in (_make_l2_snapshot(), _make_l0_snapshot()):
            dumped = snap.model_dump()
            assert isinstance(dumped, dict)
            raw_json = snap.model_dump_json()
            assert '"INF"' in raw_json
            assert "NaN" not in raw_json
            assert "Infinity" not in raw_json
            parsed = json.loads(raw_json, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
            assert parsed["meta"]["display_currency"] == "USD"
            assert parsed["meta"]["local_currency"] == "VND"

    @pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan")])
    def test_rejects_raw_inf_and_nan_in_fee_ratio_and_metrics(self, bad: float) -> None:
        with pytest.raises(ValidationError):
            StatusQuoProjection(rem_spend_plan=10.0, fee_ratio_p50=bad)
        with pytest.raises(ValidationError):
            ActionCard(action_type="STOP", feasible=True, deterministic_fee_ratio=bad)
        with pytest.raises(ValidationError):
            Q1Status(
                obs_spend=1.0,
                obs_gmv=1.0,
                obs_fee_ratio=bad,
                target_fee_ratio=0.1,
                paired_coverage_days=1,
                obs_total_days=1,
                status_quo=StatusQuoProjection(rem_spend_plan=1.0),
            )

    def test_rejects_remaining_days_zero_and_bad_m_range(self) -> None:
        with pytest.raises(ValidationError):
            SnapshotMeta(
                store_alias="s",
                decision_date=date(2025, 12, 31),
                month_total_days=31,
                remaining_days=0,
                capability_tier="L2",
                is_deterministic_l0=False,
                display_currency="USD",
                local_currency="VND",
                fx_calibration=FxCalibrationMeta(
                    rate_local_per_ad=26000.0,
                    method="ROBUST_MEDIAN_NATIVE",
                    valid_days_used=10,
                    fallback_warning=False,
                ),
                budget_state=BudgetStateMeta(
                    remaining_soft_budget=0.0,
                    effective_search_cap=0.0,
                    budget_confirmed=False,
                    scale_locked_by_unconfirmed_budget=True,
                ),
            )
        with pytest.raises(ValidationError):
            L0SliderReference(g_bar_w=10.0, s_bar_w=1.0, m_range=(5.0, 2.0))

    def test_rejects_tier_and_is_deterministic_l0_mismatch(self) -> None:
        with pytest.raises(ValidationError):
            SnapshotMeta(
                store_alias="s",
                decision_date=date(2025, 12, 10),
                month_total_days=31,
                remaining_days=21,
                capability_tier="L0",
                is_deterministic_l0=False,
                display_currency="USD",
                local_currency="VND",
                fx_calibration=FxCalibrationMeta(
                    rate_local_per_ad=26000.0,
                    method="ROBUST_MEDIAN_NATIVE",
                    valid_days_used=10,
                    fallback_warning=False,
                ),
                budget_state=BudgetStateMeta(
                    remaining_soft_budget=0.0,
                    effective_search_cap=0.0,
                    budget_confirmed=False,
                    scale_locked_by_unconfirmed_budget=True,
                ),
            )
        with pytest.raises(ValidationError):
            SnapshotMeta(
                store_alias="s",
                decision_date=date(2025, 12, 10),
                month_total_days=31,
                remaining_days=21,
                capability_tier="L1",
                is_deterministic_l0=True,
                display_currency="USD",
                local_currency="VND",
                fx_calibration=FxCalibrationMeta(
                    rate_local_per_ad=26000.0,
                    method="ROBUST_MEDIAN_NATIVE",
                    valid_days_used=10,
                    fallback_warning=False,
                ),
                budget_state=BudgetStateMeta(
                    remaining_soft_budget=0.0,
                    effective_search_cap=0.0,
                    budget_confirmed=False,
                    scale_locked_by_unconfirmed_budget=True,
                ),
            )

    def test_l0_invariant_rejects_any_probability_or_quantile(self) -> None:
        base = _make_l0_snapshot()

        # Q1 status_quo p_hit / fee_ratio_p10/p50/p90
        for field_name, val in (
            ("p_hit", 0.5),
            ("fee_ratio_p10", 0.1),
            ("fee_ratio_p50", 0.1),
            ("fee_ratio_p90", "INF"),
        ):
            bad_q1 = base.q1_status.model_copy(
                update={"status_quo": base.q1_status.status_quo.model_copy(update={field_name: val})}
            )
            with pytest.raises(ValidationError):
                _make_l0_snapshot(q1_status=bad_q1)

        # Q2 probability / threshold fields
        for field_name, val in (
            ("active_threshold_theta", 0.7),
            ("p_hit_soft_base", 0.5),
            ("p_hit_all_by_scenario", {"lo": 0.5, "mid": 0.5, "hi": 0.5}),
            ("best_p_hit_all", 0.5),
        ):
            bad_q2 = base.q2_feasibility.model_copy(update={field_name: val})
            with pytest.raises(ValidationError):
                _make_l0_snapshot(q2_feasibility=bad_q2)

        # Q3 action card p_hit / fee_ratio_p10/p50/p90
        for field_name, val in (
            ("p_hit", 0.2),
            ("fee_ratio_p10", 0.05),
            ("fee_ratio_p50", 0.08),
            ("fee_ratio_p90", 0.12),
        ):
            bad_action = base.q3_actions.actions[0].model_copy(update={field_name: val})
            bad_q3 = base.q3_actions.model_copy(update={"actions": [bad_action]})
            with pytest.raises(ValidationError):
                _make_l0_snapshot(q3_actions=bad_q3)

        # Q3 action card projections_by_scenario p_hit / fee_ratio_p10/p50/p90
        for field_name, val in (
            ("p_hit", 0.2),
            ("fee_ratio_p10", 0.05),
            ("fee_ratio_p50", 0.08),
            ("fee_ratio_p90", "INF"),
        ):
            ok_forecast = ActionScenarioForecast(deterministic_fee_ratio=0.083)
            bad_forecast = ok_forecast.model_copy(update={field_name: val})
            bad_action = base.q3_actions.actions[0].model_copy(
                update={
                    "projections_by_scenario": {
                        "lo": ok_forecast,
                        "mid": bad_forecast,
                        "hi": ok_forecast,
                    }
                }
            )
            bad_q3 = base.q3_actions.model_copy(update={"actions": [bad_action]})
            with pytest.raises(ValidationError):
                _make_l0_snapshot(q3_actions=bad_q3)

        # Valid L0 deterministic forecasts inside projections_by_scenario pass
        det_forecast = ActionScenarioForecast(deterministic_fee_ratio=0.083)
        ok_action = base.q3_actions.actions[0].model_copy(
            update={
                "projections_by_scenario": {
                    "lo": det_forecast,
                    "mid": det_forecast,
                    "hi": det_forecast,
                }
            }
        )
        ok_snap = _make_l0_snapshot(
            q3_actions=base.q3_actions.model_copy(update={"actions": [ok_action]})
        )
        assert ok_snap.q3_actions.actions[0].projections_by_scenario is not None

        # Q4 scenario projection quantiles
        for field_name, val in (
            ("gmv_p10", 100.0),
            ("gmv_p50", 200.0),
            ("gmv_p90", 300.0),
            ("fee_ratio_p50", 0.1),
        ):
            projs = dict(base.q4_pivot.projections_by_scenario or {})
            projs["mid"] = projs["mid"].model_copy(update={field_name: val})
            bad_q4 = base.q4_pivot.model_copy(update={"projections_by_scenario": projs})
            with pytest.raises(ValidationError):
                _make_l0_snapshot(q4_pivot=bad_q4)

    def test_action_scenario_forecast_validation(self) -> None:
        ok = ActionScenarioForecast(
            fee_ratio_p10=0.07,
            fee_ratio_p50=0.08,
            fee_ratio_p90="INF",
            deterministic_fee_ratio=None,
            p_hit=0.85,
        )
        assert ok.fee_ratio_p90 == "INF"
        assert ok.p_hit == 0.85

        # Extra fields forbidden
        with pytest.raises(ValidationError):
            ActionScenarioForecast(unexpected=1.0)  # type: ignore[call-arg]

        # Raw non-finite floats rejected
        for bad in (float("nan"), float("inf"), float("-inf")):
            with pytest.raises(ValidationError):
                ActionScenarioForecast(fee_ratio_p10=bad)
            with pytest.raises(ValidationError):
                ActionScenarioForecast(fee_ratio_p50=bad)
            with pytest.raises(ValidationError):
                ActionScenarioForecast(fee_ratio_p90=bad)
            with pytest.raises(ValidationError):
                ActionScenarioForecast(deterministic_fee_ratio=bad)
            with pytest.raises(ValidationError):
                ActionScenarioForecast(p_hit=bad)

        # p_hit must be in [0, 1]
        for out_of_range in (-0.01, 1.01):
            with pytest.raises(ValidationError):
                ActionScenarioForecast(p_hit=out_of_range)

        # ActionCard defaults projections_by_scenario to None (backward compatible)
        card = ActionCard(action_type="STOP", feasible=False)
        assert card.projections_by_scenario is None

    def test_strict_enums_for_friction_q2_reason_and_q4_trigger(self) -> None:
        with pytest.raises(ValidationError):
            ActionCard(
                action_type="STOP",
                feasible=True,
                friction_flags=["UNKNOWN_FLAG"],  # type: ignore[list-item]
            )
        with pytest.raises(ValidationError):
            Q2Feasibility(
                verdict="FEASIBLE",
                master_regime_by_scenario={"lo": "A", "mid": "A", "hi": "A"},
                stop_headroom_delta0_mid=0.0,
                guardrail=GuardrailInfo(),
                reason_code="NOT_A_VALID_REASON",  # type: ignore[arg-type]
            )
        with pytest.raises(ValidationError):
            Q4Pivot(
                triggered=False,
                trigger_mode="MAYBE",  # type: ignore[arg-type]
                approved_budget_cap=0.0,
            )


class TestBacktestReport:
    def test_supports_inf_and_validates_new_fields(self) -> None:
        report = BacktestReport(
            store_id="Store_Alpha_SEA",
            year=2025,
            month=12,
            display_currency=" usd ",
            is_anonymized_demo=True,
            origins=[7, 14],
            l0_trigger_origins=[7],
            evaluated_non_l0_origins=[14],
            origin_results=[
                OriginBacktestResult(
                    tau_day=7,
                    decision_date=date(2025, 12, 7),
                    capability_tier="L0",
                    is_l0_trigger=True,
                    l0_reason="INSUFFICIENT_NON_PROMO_DAYS",
                    actual_rem_spend_series=[10.0, 20.0],
                    actual_fee_ratio="INF",
                    b0_pred_fee_ratio="INF",
                    b1_pred_fee_ratio=0.12,
                    proposed_pred_fee_ratio=None,
                ),
                OriginBacktestResult(
                    tau_day=14,
                    decision_date=date(2025, 12, 14),
                    capability_tier="L2",
                    is_l0_trigger=False,
                    l0_reason=None,
                    actual_rem_spend_series=[15.0],
                    actual_fee_ratio=0.10,
                    b0_pred_fee_ratio=0.12,
                    b1_pred_fee_ratio=0.11,
                    proposed_pred_fee_ratio=0.105,
                    b0_abs_error_pp=2.0,
                    b1_abs_error_pp=1.0,
                    proposed_abs_error_pp=0.5,
                ),
            ],
            summary={
                "baseline0": BacktestMetricSummary(n_origins=1, mae_pp=2.0, rmse_pp=2.0),
                "baseline1": BacktestMetricSummary(n_origins=1, mae_pp=1.0, rmse_pp=1.0),
                "proposed": BacktestMetricSummary(n_origins=1, mae_pp=0.5, rmse_pp=0.5),
            },
        )
        assert report.display_currency == "USD"
        assert report.is_anonymized_demo is True
        raw_json = report.model_dump_json()
        assert '"INF"' in raw_json
        assert "NaN" not in raw_json
        assert "Infinity" not in raw_json
        assert math.isfinite(report.summary["proposed"].mae_pp or 0.0)

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_rejects_nan_and_raw_inf(self, bad: float) -> None:
        with pytest.raises(ValidationError):
            OriginBacktestResult(
                tau_day=14,
                decision_date=date(2025, 12, 14),
                capability_tier="L2",
                is_l0_trigger=False,
                actual_rem_spend_series=[10.0],
                actual_fee_ratio=bad,
            )
        with pytest.raises(ValidationError):
            BacktestMetricSummary(n_origins=1, mae_pp=bad, rmse_pp=1.0)
