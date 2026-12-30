"""
Atomic DecisionSnapshot schema — single source of truth (SSOT) between engine, API, and frontend.

Directly aligned with ARCHITECTURE.md v2.3 §3.2 and MATH_SPEC.md v1.7.
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .data_contract import (
    CurrencyCode,
    FiniteFloat,
    NonNegFiniteFloat,
    PosFiniteFloat,
    ScenarioKey,
    UnitIntervalFloat,
)

CapabilityTier = Literal["L0", "L1", "L2"]
VerdictType = Literal["FEASIBLE", "BORDERLINE", "INFEASIBLE"]
MasterRegime = Literal["A", "B", "C1", "C2"]
ActionType = Literal["STOP", "THROTTLE", "SCALE"]
FxMethod = Literal[
    "SAME_CURRENCY",
    "ROBUST_MEDIAN_NATIVE",
    "FALLBACK_PREV_MONTH",
    "FALLBACK_USER_RATE",
]
L0Reason = Literal[
    "INSUFFICIENT_NON_PROMO_DAYS",
    "ZERO_SPEND_VARIATION",
    "NON_POSITIVE_SLOPE",
]
Q4BlockedReason = Literal["BUDGET_UNCONFIRMED_OR_ZERO", "ZERO_MARGINAL_RETURN"]
PromoSource = Literal["SPEND_CONTROLLED_WLS", "DEFAULT_CONFIG", "USER_OVERRIDE"]
FrictionFlag = Literal[
    "COLD_START_RISK_GT_5D",
    "LOW_SPEND_NO_ROI_GUARDRAIL",
    "SCALE_BLOCKED_ZERO_SLOPE",
    "SCALE_LOCKED_UNCONFIRMED_BUDGET",
    "EXCEEDS_SEARCH_CAP",
    "EXCEEDS_SOFT_BUDGET_APPROVAL_REQUIRED",
    "ROI_JUMP_GT_20PCT_RISK",
]
Q2ReasonCode = Literal[
    "FEASIBLE_WITHIN_SOFT_BUDGET",
    "BORDERLINE_SENSITIVE_OR_APPROVAL_NEEDED",
    "INFEASIBLE_ALL_SCENARIOS",
    "L0_COMMON_FEASIBLE",
    "L0_PARTIAL_SCENARIO_FEASIBLE",
    "L0_INFEASIBLE",
]
Q4TriggerMode = Literal[
    "AUTO_INFEASIBLE",
    "OPTIONAL_IF_ABANDON_RATIO",
    "NOT_TRIGGERED",
]
FeeRatioValue = Union[NonNegFiniteFloat, Literal["INF"]]


class FxCalibrationMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rate_local_per_ad: PosFiniteFloat
    method: FxMethod
    valid_days_used: int = Field(ge=0)
    fallback_warning: bool


class BudgetStateMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monthly_budget_quota: Optional[NonNegFiniteFloat] = None
    remaining_soft_budget: NonNegFiniteFloat
    effective_search_cap: NonNegFiniteFloat
    budget_confirmed: bool
    scale_locked_by_unconfirmed_budget: bool


class L0SliderReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    g_bar_w: NonNegFiniteFloat
    s_bar_w: NonNegFiniteFloat
    m_range: tuple[NonNegFiniteFloat, NonNegFiniteFloat]

    @model_validator(mode="after")
    def _check_m_range(self) -> "L0SliderReference":
        if self.m_range[0] > self.m_range[1]:
            raise ValueError(
                f"m_range[0] ({self.m_range[0]}) must be <= m_range[1] ({self.m_range[1]})"
            )
        return self


class SnapshotMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store_alias: str = Field(min_length=1)
    decision_date: date
    month_total_days: int = Field(ge=28, le=31)
    remaining_days: int = Field(ge=1)
    capability_tier: CapabilityTier
    is_deterministic_l0: bool
    l0_reason: Optional[L0Reason] = None
    display_currency: CurrencyCode
    local_currency: CurrencyCode
    fx_calibration: FxCalibrationMeta
    budget_state: BudgetStateMeta
    l0_slider_reference: Optional[L0SliderReference] = None
    is_anonymized_demo: bool = False

    @model_validator(mode="after")
    def _check_l0_flag_matches_tier(self) -> "SnapshotMeta":
        if (self.capability_tier == "L0") != self.is_deterministic_l0:
            raise ValueError(
                f"capability_tier ({self.capability_tier}) is inconsistent with "
                f"is_deterministic_l0 ({self.is_deterministic_l0})"
            )
        return self


class StatusQuoProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rem_spend_plan: NonNegFiniteFloat
    fee_ratio_p10: Optional[FeeRatioValue] = None
    fee_ratio_p50: Optional[FeeRatioValue] = None
    fee_ratio_p90: Optional[FeeRatioValue] = None
    deterministic_fee_ratio_range: Optional[
        tuple[Optional[FeeRatioValue], Optional[FeeRatioValue]]
    ] = None
    p_hit: Optional[UnitIntervalFloat] = None


class Q1Status(BaseModel):
    model_config = ConfigDict(extra="forbid")

    obs_spend: NonNegFiniteFloat
    obs_gmv: NonNegFiniteFloat
    obs_fee_ratio: Optional[FeeRatioValue] = None
    target_fee_ratio: PosFiniteFloat
    paired_coverage_days: int = Field(ge=0)
    obs_total_days: int = Field(ge=0)
    obs_plat_roi: Optional[NonNegFiniteFloat] = None
    obs_kappa: Optional[NonNegFiniteFloat] = None
    recent_subsidy_factor_s: Optional[NonNegFiniteFloat] = None
    recent_attr_share_a: Optional[UnitIntervalFloat] = None
    status_quo: StatusQuoProjection


class GuardrailInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    high_spend_kappa: Optional[NonNegFiniteFloat] = None
    high_spend_plat_roi: Optional[NonNegFiniteFloat] = None
    roi_guard_cap: Optional[PosFiniteFloat] = None


class Q2Feasibility(BaseModel):
    """Q2 feasibility verdict.

    For single-point L0 evaluation, ``master_regime_by_scenario`` expands to identical
    entries for ``lo``, ``mid``, and ``hi``.
    """

    model_config = ConfigDict(extra="forbid")

    verdict: VerdictType
    active_threshold_theta: Optional[UnitIntervalFloat] = None
    active_scenario: Optional[ScenarioKey] = None
    p_hit_soft_base: Optional[UnitIntervalFloat] = None
    p_hit_all_by_scenario: Optional[dict[ScenarioKey, UnitIntervalFloat]] = None
    best_p_hit_all: Optional[UnitIntervalFloat] = None
    l0_common_feasible: Optional[bool] = None
    l0_feasible_by_scenario: Optional[dict[ScenarioKey, bool]] = None
    master_regime_by_scenario: dict[ScenarioKey, MasterRegime]
    stop_headroom_delta0_mid: FiniteFloat
    guardrail: GuardrailInfo
    reason_code: Q2ReasonCode


class ActionScenarioForecast(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fee_ratio_p10: Optional[FeeRatioValue] = None
    fee_ratio_p50: Optional[FeeRatioValue] = None
    fee_ratio_p90: Optional[FeeRatioValue] = None
    deterministic_fee_ratio: Optional[FeeRatioValue] = None
    p_hit: Optional[UnitIntervalFloat] = None


class ScaleHurdle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pace_multiplier: PosFiniteFloat
    rem_spend: NonNegFiniteFloat
    daily_spend_avg: NonNegFiniteFloat
    req_plat_roi: NonNegFiniteFloat
    exceeds_roi_cap: bool


class ActionCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: ActionType
    feasible: bool
    rem_spend_lo: Optional[NonNegFiniteFloat] = None
    rem_spend_hi: Optional[NonNegFiniteFloat] = None
    recommended_rem_spend: Optional[NonNegFiniteFloat] = None
    daily_spend_avg: Optional[NonNegFiniteFloat] = None
    req_plat_roi: Optional[NonNegFiniteFloat] = None
    fee_ratio_p10: Optional[FeeRatioValue] = None
    fee_ratio_p50: Optional[FeeRatioValue] = None
    fee_ratio_p90: Optional[FeeRatioValue] = None
    deterministic_fee_ratio: Optional[FeeRatioValue] = None
    p_hit: Optional[UnitIntervalFloat] = None
    projections_by_scenario: Optional[dict[ScenarioKey, ActionScenarioForecast]] = None
    scale_hurdles: Optional[list[ScaleHurdle]] = None
    friction_flags: list[FrictionFlag] = Field(default_factory=list)


class Q3Actions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_scenario: Optional[ScenarioKey] = None
    status_quo_feasible: bool
    actions: list[ActionCard]


class ScenarioProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gmv_p10: Optional[NonNegFiniteFloat] = None
    gmv_p50: Optional[NonNegFiniteFloat] = None
    gmv_p90: Optional[NonNegFiniteFloat] = None
    fee_ratio_p50: Optional[FeeRatioValue] = None
    gmv_deterministic: Optional[NonNegFiniteFloat] = None
    fee_ratio_deterministic: Optional[FeeRatioValue] = None


class DailyAllocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    psi: PosFiniteFloat
    spend: NonNegFiniteFloat


class Q4Pivot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    triggered: bool
    trigger_mode: Q4TriggerMode
    blocked_reason: Optional[Q4BlockedReason] = None
    approved_budget_cap: NonNegFiniteFloat
    primary_scenario: ScenarioKey = "mid"
    projections_by_scenario: Optional[dict[ScenarioKey, ScenarioProjection]] = None
    target_gmv_progress_mid: Optional[NonNegFiniteFloat] = None
    daily_allocation_plan: list[DailyAllocation] = Field(default_factory=list)


class AuditTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spec_version: str = "1.7"
    bootstrap_seed: int = 42
    bootstrap_B: int = Field(default=2000, gt=0)
    block_length_L: Optional[int] = Field(default=None, ge=1)
    wls_half_life_days: int = Field(default=14, gt=0)
    mbb_weighting: Optional[str] = None
    mbb_residual_mean_after_centering: Optional[FiniteFloat] = None
    mbb_n_eff: Optional[PosFiniteFloat] = None
    mbb_n_eff_np: Optional[PosFiniteFloat] = None
    mbb_dof_scale: Optional[PosFiniteFloat] = None
    mbb_hist_level_length: Optional[int] = Field(default=None, ge=1)
    non_promo_days_used: int = Field(ge=0)
    promo_days_used: int = Field(ge=0)
    promo_multiplier_used: PosFiniteFloat
    promo_multiplier_source: PromoSource
    wls_slope_raw: Optional[FiniteFloat] = None
    wls_slope_clipped: Optional[NonNegFiniteFloat] = None
    slope_max_cap: Optional[NonNegFiniteFloat] = None
    scenario_multipliers: Optional[dict[ScenarioKey, PosFiniteFloat]] = None


class DecisionSnapshot(BaseModel):
    """Single atomic snapshot driving Q1-Q4 UI, API, and black-box acceptance tests."""

    model_config = ConfigDict(extra="forbid")

    meta: SnapshotMeta
    q1_status: Q1Status
    q2_feasibility: Q2Feasibility
    q3_actions: Q3Actions
    q4_pivot: Q4Pivot
    audit_trace: AuditTrace

    @model_validator(mode="after")
    def _check_l0_zero_probabilities(self) -> "DecisionSnapshot":
        if not self.meta.is_deterministic_l0:
            return self

        sq = self.q1_status.status_quo
        for field_name in ("fee_ratio_p10", "fee_ratio_p50", "fee_ratio_p90", "p_hit"):
            if getattr(sq, field_name) is not None:
                raise ValueError(
                    f"L0 deterministic snapshot requires q1_status.status_quo.{field_name} to be None"
                )

        q2 = self.q2_feasibility
        for field_name in (
            "active_threshold_theta",
            "p_hit_soft_base",
            "p_hit_all_by_scenario",
            "best_p_hit_all",
        ):
            if getattr(q2, field_name) is not None:
                raise ValueError(
                    f"L0 deterministic snapshot requires q2_feasibility.{field_name} to be None"
                )

        for idx, action in enumerate(self.q3_actions.actions):
            for field_name in ("fee_ratio_p10", "fee_ratio_p50", "fee_ratio_p90", "p_hit"):
                if getattr(action, field_name) is not None:
                    raise ValueError(
                        "L0 deterministic snapshot requires "
                        f"q3_actions.actions[{idx}].{field_name} to be None"
                    )
            if action.projections_by_scenario is not None:
                for key, forecast in action.projections_by_scenario.items():
                    for field_name in ("fee_ratio_p10", "fee_ratio_p50", "fee_ratio_p90", "p_hit"):
                        if getattr(forecast, field_name) is not None:
                            raise ValueError(
                                "L0 deterministic snapshot requires "
                                f"q3_actions.actions[{idx}].projections_by_scenario[{key!r}].{field_name} to be None"
                            )

        if self.q4_pivot.projections_by_scenario is not None:
            for key, proj in self.q4_pivot.projections_by_scenario.items():
                for field_name in ("gmv_p10", "gmv_p50", "gmv_p90", "fee_ratio_p50"):
                    if getattr(proj, field_name) is not None:
                        raise ValueError(
                            "L0 deterministic snapshot requires "
                            f"q4_pivot.projections_by_scenario[{key!r}].{field_name} to be None"
                        )

        return self
