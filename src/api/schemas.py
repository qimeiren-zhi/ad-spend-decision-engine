"""Request and response schemas for the thin FastAPI service layer."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from src.schemas import (
    BacktestReport,
    CurrencyCode,
    DecisionSnapshot,
    EvaluateRequest,
    FeeRatioValue,
    FiniteFloat,
    FxCalibrationMeta,
    IngestAudit,
    NonNegFiniteFloat,
    PosFiniteFloat,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
    UnitIntervalFloat,
)


class EvaluateApiRequest(BaseModel):
    """Request body for POST /evaluate."""

    model_config = ConfigDict(extra="forbid")

    table: RawCanonicalTable
    request: EvaluateRequest


class BacktestApiRequest(BaseModel):
    """Request body for POST /backtest."""

    model_config = ConfigDict(extra="forbid")

    table: RawCanonicalTable
    policy: StorePolicyConfig
    year: int
    month: int = Field(ge=1, le=12)
    origins: list[int] = Field(default_factory=lambda: [7, 10, 14, 18, 21, 25])
    overrides: Optional[ScenarioOverrides] = None


class ValidateApiResponse(BaseModel):
    """Response body for POST /validate."""

    model_config = ConfigDict(extra="forbid")

    table: RawCanonicalTable
    audit: IngestAudit
    date_min: Optional[date]
    date_max: Optional[date]
    available_decision_dates: list[date]
    promo_days_count: int
    promo_dates: list[date] = Field(default_factory=list)


class PromoCalendarParseResponse(BaseModel):
    """Response body for POST /parse-promo-calendar."""

    model_config = ConfigDict(extra="forbid")

    dates: list[date]
    months_covered: list[str]
    total_rows_read: int


class PromoPresetResponse(BaseModel):
    """Response body for GET /promo-presets/{preset_name}."""

    model_config = ConfigDict(extra="forbid")

    preset: str
    dates: list[date]


class DemoBundleResponse(BaseModel):
    """Response body for GET /demo."""

    model_config = ConfigDict(extra="forbid")

    table: RawCanonicalTable
    policy: StorePolicyConfig
    default_decision_date: date
    available_decision_dates: list[date]
    snapshot: DecisionSnapshot
    backtest: BacktestReport
    promo_presets: list[str]
    promo_dates: list[date] = Field(default_factory=list)


class MonthEndSummaryApiRequest(BaseModel):
    """Request body for POST /month-end-summary (read-only H = 0 settlement)."""

    model_config = ConfigDict(extra="forbid")

    table: RawCanonicalTable
    decision_date: date
    policy: StorePolicyConfig


class MonthEndSummaryResponse(BaseModel):
    """Deterministic month-end settlement summary (zero stochastic solver)."""

    model_config = ConfigDict(extra="forbid")

    store_alias: str = Field(min_length=1)
    decision_date: date
    month_total_days: int = Field(ge=28, le=31)
    display_currency: CurrencyCode
    local_currency: CurrencyCode
    obs_spend: NonNegFiniteFloat
    obs_gmv: NonNegFiniteFloat
    obs_fee_ratio: Optional[FeeRatioValue] = None
    target_fee_ratio: PosFiniteFloat
    achieved: Optional[bool] = None
    fee_ratio_gap_pp: Optional[FiniteFloat] = None
    daily_spend_avg: NonNegFiniteFloat
    monthly_budget_quota: Optional[NonNegFiniteFloat] = None
    target_gmv_ref: Optional[PosFiniteFloat] = None
    target_gmv_progress: Optional[NonNegFiniteFloat] = None
    paired_coverage_days: int = Field(ge=0)
    obs_total_days: int = Field(ge=0)
    obs_plat_roi: Optional[NonNegFiniteFloat] = None
    obs_kappa: Optional[NonNegFiniteFloat] = None
    recent_subsidy_factor_s: Optional[NonNegFiniteFloat] = None
    recent_attr_share_a: Optional[UnitIntervalFloat] = None
    fx_calibration: FxCalibrationMeta
