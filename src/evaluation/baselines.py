"""Baseline conditional response predictors for rolling-origin backtesting (MATH_SPEC.md v1.5 §6)."""

from __future__ import annotations

from typing import Optional

from src.engine.estimator import format_fee_ratio
from src.schemas.snapshot import FeeRatioValue


def predict_baseline0_fee_ratio(
    obs_spend: float,
    obs_gmv: float,
    obs_plat_roi: Optional[float],
    actual_rem_spend: float,
) -> Optional[FeeRatioValue]:
    """Baseline 0: naive inverse platform ROI response (G_rem = ROI_plat * S_rem_actual)."""
    if obs_plat_roi is None:
        return None
    g_rem_b0 = float(obs_plat_roi) * float(actual_rem_spend)
    return format_fee_ratio(float(obs_spend) + float(actual_rem_spend), float(obs_gmv) + g_rem_b0)


def predict_baseline1_fee_ratio(
    obs_spend: float,
    obs_gmv: float,
    obs_plat_roi: Optional[float],
    obs_kappa: Optional[float],
    actual_rem_spend: float,
) -> Optional[FeeRatioValue]:
    """Baseline 1: static constant kappa response (G_rem = ROI_plat * kappa * S_rem_actual)."""
    if obs_plat_roi is None or obs_kappa is None:
        return None
    g_rem_b1 = float(obs_plat_roi) * float(obs_kappa) * float(actual_rem_spend)
    return format_fee_ratio(float(obs_spend) + float(actual_rem_spend), float(obs_gmv) + g_rem_b1)
