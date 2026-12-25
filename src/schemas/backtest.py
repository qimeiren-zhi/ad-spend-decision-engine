"""
Conditional rolling-origin backtest report schemas (MATH_SPEC.md v1.5 §6).

Designed to be directly serializable for /backtest API and the frontend Evidence Drawer.
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .data_contract import CurrencyCode, NonNegFiniteFloat
from .snapshot import CapabilityTier, FeeRatioValue, L0Reason

ModelKey = Literal["baseline0", "baseline1", "proposed"]


class OriginBacktestResult(BaseModel):
    """Per-origin conditional backtest result under identical actual remaining spend."""

    model_config = ConfigDict(extra="forbid")

    tau_day: int = Field(ge=1, le=30)
    decision_date: date
    capability_tier: CapabilityTier
    is_l0_trigger: bool
    l0_reason: Optional[L0Reason] = None
    actual_rem_spend_series: list[NonNegFiniteFloat]
    actual_fee_ratio: Optional[FeeRatioValue] = None
    b0_pred_fee_ratio: Optional[FeeRatioValue] = None
    b1_pred_fee_ratio: Optional[FeeRatioValue] = None
    proposed_pred_fee_ratio: Optional[FeeRatioValue] = None
    b0_abs_error_pp: Optional[NonNegFiniteFloat] = None
    b1_abs_error_pp: Optional[NonNegFiniteFloat] = None
    proposed_abs_error_pp: Optional[NonNegFiniteFloat] = None


class BacktestMetricSummary(BaseModel):
    """Aggregated error metrics (percentage points) over the common non-L0 origin set."""

    model_config = ConfigDict(extra="forbid")

    n_origins: int = Field(ge=0)
    mae_pp: Optional[NonNegFiniteFloat] = None
    rmse_pp: Optional[NonNegFiniteFloat] = None


class BacktestReport(BaseModel):
    """Full conditional rolling-origin backtest report with L0 origin isolation."""

    model_config = ConfigDict(extra="forbid")

    store_id: str = Field(min_length=1)
    year: int
    month: int = Field(ge=1, le=12)
    display_currency: CurrencyCode
    is_anonymized_demo: bool = False
    origins: list[int]
    l0_trigger_origins: list[int]
    evaluated_non_l0_origins: list[int]
    origin_results: list[OriginBacktestResult]
    summary: dict[ModelKey, BacktestMetricSummary]
