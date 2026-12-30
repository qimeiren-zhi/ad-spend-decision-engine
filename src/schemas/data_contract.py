"""
Input & policy boundary schemas (1:1 with DATA_CONTRACT.md v1.4 & ARCHITECTURE.md v2.1).

Pure data contract only — contains ZERO modeling or tau-dependent logic.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


def _normalize_currency(v: object) -> object:
    if isinstance(v, str):
        return v.strip().upper()
    return v


CurrencyCode = Annotated[
    str,
    BeforeValidator(_normalize_currency),
    Field(min_length=3, max_length=8),
]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
NonNegFiniteFloat = Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
PosFiniteFloat = Annotated[float, Field(gt=0.0, allow_inf_nan=False)]
UnitIntervalFloat = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]

ScenarioKey = Literal["lo", "mid", "hi"]


class CanonicalDailyRow(BaseModel):
    """Single-day raw canonical observation. Must NOT hold tau-derived fields."""

    model_config = ConfigDict(extra="forbid")

    date: date
    gmv_local: NonNegFiniteFloat
    gr_local: Optional[NonNegFiniteFloat] = None
    refund_local: Optional[NonNegFiniteFloat] = None
    spend_ad: Optional[NonNegFiniteFloat] = None
    spend_other_ad: NonNegFiniteFloat = 0.0
    ad_gr_ad: Optional[NonNegFiniteFloat] = None
    attr_share: Optional[UnitIntervalFloat] = None
    is_promo: Literal[0, 1] = 0

    @model_validator(mode="after")
    def _check_gr_ge_gmv(self) -> "CanonicalDailyRow":
        if self.gr_local is not None and self.gr_local + 1e-6 < self.gmv_local:
            raise ValueError(
                f"gr_local ({self.gr_local}) must be >= gmv_local ({self.gmv_local}) on {self.date}"
            )
        return self


class RawCanonicalTable(BaseModel):
    """Normalized multi-source table emitted by DataSourceAdapter (tau-free).

    Unsorted row order is permitted at the boundary and is sorted internally by adapters/engine.
    """

    model_config = ConfigDict(extra="forbid")

    store_id: str = Field(min_length=1)
    local_currency: CurrencyCode
    ad_currency: CurrencyCode
    rows: list[CanonicalDailyRow]

    @model_validator(mode="after")
    def _check_unique_dates(self) -> "RawCanonicalTable":
        dates = [r.date for r in self.rows]
        if len(dates) != len(set(dates)):
            raise ValueError("RawCanonicalTable contains duplicate dates")
        return self


class IngestAudit(BaseModel):
    """Audit record returned alongside RawCanonicalTable by adapters."""

    model_config = ConfigDict(extra="forbid")

    source_files: list[str] = Field(default_factory=list)
    rows_loaded: int = Field(ge=0)
    skipped_tier3_sheets: list[str] = Field(default_factory=list)
    missing_optional_columns: list[str] = Field(default_factory=list)


class StorePolicyConfig(BaseModel):
    """Store-level accounting rules, targets, and budget policy.

    Rules for ``monthly_budget_quota_ratio`` (alpha_quota in MATH_SPEC.md v1.5 §2.1):
    1. An explicit ``monthly_budget_quota`` takes precedence over ``monthly_budget_quota_ratio``.
    2. If a full prior month of data is unavailable, fall back to unconfigured ``B_quota``.
    3. ``anonymize_policy`` MUST NOT scale ``monthly_budget_quota_ratio`` (dimensionless ratio).
    """

    model_config = ConfigDict(extra="forbid")

    store_id: str = Field(min_length=1)
    local_currency: CurrencyCode
    ad_currency: CurrencyCode
    target_fee_ratio: PosFiniteFloat
    target_gmv_ref: Optional[PosFiniteFloat] = None
    target_gmv_currency: Optional[CurrencyCode] = None
    monthly_budget_quota: Optional[NonNegFiniteFloat] = None
    monthly_budget_quota_ratio: Optional[PosFiniteFloat] = None
    remaining_approved_cap: Optional[NonNegFiniteFloat] = None
    budget_currency: Optional[CurrencyCode] = None
    fallback_fx_rate: Optional[PosFiniteFloat] = None
    platform_roi_cap: PosFiniteFloat = 20.0
    deduct_refund_in_gmv: bool = False

    @model_validator(mode="after")
    def _check_policy_currencies(self) -> "StorePolicyConfig":
        allowed = {self.local_currency, self.ad_currency}
        if self.target_gmv_currency is not None and self.target_gmv_currency not in allowed:
            raise ValueError(
                f"target_gmv_currency ({self.target_gmv_currency}) must be in {sorted(allowed)}"
            )
        if self.budget_currency is not None and self.budget_currency not in allowed:
            raise ValueError(
                f"budget_currency ({self.budget_currency}) must be in {sorted(allowed)}"
            )
        return self


class L0ScenarioPoint(BaseModel):
    """Single deterministic (g0, m) operating point for L0 slider simulation.

    ``g0`` is denominated in the unified engine currency (``ad_currency``, scaled during
    anonymization). ``m`` is a dimensionless marginal return slope (unscaled).
    """

    model_config = ConfigDict(extra="forbid")

    g0: NonNegFiniteFloat
    m: NonNegFiniteFloat


class ScenarioOverrides(BaseModel):
    """Optional operator slider overrides for what-if recalculation.

    ``l0_reference_daily_spend`` is denominated in ``ad_currency`` and scaled during
    anonymization.
    """

    model_config = ConfigDict(extra="forbid")

    promo_multiplier: Optional[PosFiniteFloat] = None
    slope_multipliers: Optional[dict[ScenarioKey, PosFiniteFloat]] = None
    l0_manual_scenarios: Optional[list[L0ScenarioPoint]] = None
    l0_reference_daily_spend: Optional[NonNegFiniteFloat] = None
    promo_dates_override: Optional[list[date]] = None

    @model_validator(mode="after")
    def _check_overrides(self) -> "ScenarioOverrides":
        if self.promo_dates_override is not None:
            self.promo_dates_override = sorted(set(self.promo_dates_override))
        if self.l0_manual_scenarios is not None and len(self.l0_manual_scenarios) not in (1, 3):
            raise ValueError(
                "l0_manual_scenarios must contain 1 (single point) or 3 (lo/mid/hi) points"
            )
        if self.slope_multipliers is not None:
            required_keys = {"lo", "mid", "hi"}
            if set(self.slope_multipliers.keys()) != required_keys:
                raise ValueError(
                    "slope_multipliers must contain exactly keys {'lo', 'mid', 'hi'}"
                )
            lo = self.slope_multipliers["lo"]
            mid = self.slope_multipliers["mid"]
            hi = self.slope_multipliers["hi"]
            if not (0.0 < lo <= mid <= hi <= 1.0):
                raise ValueError(
                    "slope_multipliers must satisfy 0.0 < lo <= mid <= hi <= 1.0 "
                    f"(got lo={lo}, mid={mid}, hi={hi})"
                )
        return self


class EvaluateRequest(BaseModel):
    """Atomic evaluation request sent to engine/solver and /evaluate API."""

    model_config = ConfigDict(extra="forbid")

    decision_date: date
    policy: StorePolicyConfig
    overrides: ScenarioOverrides = Field(default_factory=ScenarioOverrides)
