"""Dimension-preserving anonymization and scaling utilities for anonymized demo exports."""

from __future__ import annotations

import math

from src.schemas import (
    CanonicalDailyRow,
    L0ScenarioPoint,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)


def _validate_scale_factor(scale_factor: float) -> float:
    if isinstance(scale_factor, bool) or not isinstance(scale_factor, (int, float)):
        raise ValueError(f"scale_factor must be a positive finite number, got {scale_factor!r}")
    factor = float(scale_factor)
    if not math.isfinite(factor) or factor <= 0.0:
        raise ValueError(f"scale_factor must be finite and > 0.0, got {scale_factor!r}")
    return factor


def _scale_opt(value: float | None, factor: float) -> float | None:
    return None if value is None else value * factor


def anonymize_table(
    table: RawCanonicalTable,
    scale_factor: float,
    store_alias: str = "Store_Alpha",
) -> RawCanonicalTable:
    """Scale monetary fields of a ``RawCanonicalTable`` by ``scale_factor`` and alias the store.

    Preserves ``date``, ``attr_share``, ``is_promo``, ``local_currency``, and ``ad_currency``.
    """
    factor = _validate_scale_factor(scale_factor)
    scaled_rows = [
        CanonicalDailyRow(
            date=row.date,
            gmv_local=row.gmv_local * factor,
            gr_local=_scale_opt(row.gr_local, factor),
            refund_local=_scale_opt(row.refund_local, factor),
            spend_ad=_scale_opt(row.spend_ad, factor),
            spend_other_ad=row.spend_other_ad * factor,
            ad_gr_ad=_scale_opt(row.ad_gr_ad, factor),
            attr_share=row.attr_share,
            is_promo=row.is_promo,
        )
        for row in table.rows
    ]
    return RawCanonicalTable(
        store_id=store_alias,
        local_currency=table.local_currency,
        ad_currency=table.ad_currency,
        rows=scaled_rows,
    )


def anonymize_policy(
    policy: StorePolicyConfig,
    scale_factor: float,
    store_alias: str = "Store_Alpha",
) -> StorePolicyConfig:
    """Scale monetary fields of a ``StorePolicyConfig`` by ``scale_factor`` and alias the store.

    Dimensionless ratios and rates (``target_fee_ratio``, ``monthly_budget_quota_ratio``,
    ``platform_roi_cap``, ``fallback_fx_rate``) are NEVER scaled.
    """
    factor = _validate_scale_factor(scale_factor)
    return StorePolicyConfig(
        store_id=store_alias,
        local_currency=policy.local_currency,
        ad_currency=policy.ad_currency,
        target_fee_ratio=policy.target_fee_ratio,
        target_gmv_ref=_scale_opt(policy.target_gmv_ref, factor),
        target_gmv_currency=policy.target_gmv_currency,
        monthly_budget_quota=_scale_opt(policy.monthly_budget_quota, factor),
        monthly_budget_quota_ratio=policy.monthly_budget_quota_ratio,
        remaining_approved_cap=_scale_opt(policy.remaining_approved_cap, factor),
        budget_currency=policy.budget_currency,
        fallback_fx_rate=policy.fallback_fx_rate,
        platform_roi_cap=policy.platform_roi_cap,
        deduct_refund_in_gmv=policy.deduct_refund_in_gmv,
    )


def anonymize_overrides(
    overrides: ScenarioOverrides,
    scale_factor: float,
) -> ScenarioOverrides:
    """Scale monetary fields inside ``ScenarioOverrides`` while preserving dimensionless parameters.

    Scales ``L0ScenarioPoint.g0`` and ``l0_reference_daily_spend``; leaves ``m``,
    ``promo_multiplier``, and ``slope_multipliers`` untouched.
    """
    factor = _validate_scale_factor(scale_factor)
    scaled_scenarios = (
        [
            L0ScenarioPoint(g0=pt.g0 * factor, m=pt.m)
            for pt in overrides.l0_manual_scenarios
        ]
        if overrides.l0_manual_scenarios is not None
        else None
    )
    return ScenarioOverrides(
        promo_multiplier=overrides.promo_multiplier,
        slope_multipliers=overrides.slope_multipliers,
        l0_manual_scenarios=scaled_scenarios,
        l0_reference_daily_spend=_scale_opt(overrides.l0_reference_daily_spend, factor),
    )
