"""Request and response schemas for the thin FastAPI service layer."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from src.schemas import (
    BacktestReport,
    DecisionSnapshot,
    EvaluateRequest,
    IngestAudit,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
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
