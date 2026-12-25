"""Step 2: Strict t <= tau FX calibration & policy currency conversion (MATH_SPEC.md v1.5 §2.2)."""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Literal, Optional

import numpy as np

from src.schemas.data_contract import StorePolicyConfig
from src.schemas.exceptions import FxCalibrationError
from src.schemas.snapshot import FxCalibrationMeta

from .preprocess import PreprocessedRow, PreprocessResult

YearMonth = tuple[int, int]

ATTR_SHARE_MIN_THRESHOLD = 0.20
MIN_VALID_FX_DAYS = 3


@dataclass(slots=True)
class CalibratedRow:
    """Historical row (t <= tau) with paired rows converted to unified engine currency C."""

    date: date
    g_eff_local: float
    gr_local: Optional[float]
    attr_share: Optional[float]
    is_promo: Literal[0, 1]
    is_cold_start: Literal[0, 1]
    # Paired unified-currency fields (None for pure-ops historical rows)
    rate_local_per_ad: Optional[float]
    g_c: Optional[float]
    gr_c: Optional[float]
    s_c: Optional[float]
    y_c: Optional[float]


@dataclass(slots=True)
class ConvertedPolicyValues:
    """Policy monetary parameters converted to unified engine currency C = ad_currency."""

    target_gmv_ref_c: Optional[float]
    monthly_budget_quota_c: Optional[float]
    remaining_approved_cap_c: Optional[float]


@dataclass(slots=True)
class FxCalibrationResult:
    """Output of Step 2."""

    fx_meta: FxCalibrationMeta
    month_rates: dict[YearMonth, float]
    rows: list[CalibratedRow]
    policy_values: ConvertedPolicyValues


def _prev_year_month(ym: YearMonth) -> YearMonth:
    year, month = ym
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _convert_amount_to_ad(
    value: Optional[float],
    declared_currency: Optional[str],
    policy: StorePolicyConfig,
    rate_local_per_ad: float,
    same_currency: bool,
) -> Optional[float]:
    if value is None:
        return None
    val = float(value)
    if not same_currency and declared_currency == policy.local_currency:
        return val / rate_local_per_ad
    return val


def calibrate_fx(
    prep: PreprocessResult,
    policy: StorePolicyConfig,
) -> FxCalibrationResult:
    """Calibrate FX strictly on historical rows (t <= tau) and convert paired rows & policy values."""
    decision_ym: YearMonth = (prep.decision_date.year, prep.decision_date.month)
    same_currency = policy.local_currency == policy.ad_currency

    rows_by_month: dict[YearMonth, list[PreprocessedRow]] = defaultdict(list)
    for row in prep.hist_rows:
        rows_by_month[(row.date.year, row.date.month)].append(row)

    native_month_rates: dict[YearMonth, float] = {}
    native_valid_counts: dict[YearMonth, int] = {}

    if same_currency:
        month_rates = {ym: 1.0 for ym in rows_by_month}
        fx_meta = FxCalibrationMeta(
            rate_local_per_ad=1.0,
            method="SAME_CURRENCY",
            valid_days_used=len(rows_by_month.get(decision_ym, [])),
            fallback_warning=False,
        )
    else:
        for ym, m_rows in rows_by_month.items():
            implied_rates = [
                (r.gr_local * r.attr_share) / r.ad_gr_ad
                for r in m_rows
                if (
                    r.attr_share is not None
                    and r.attr_share >= ATTR_SHARE_MIN_THRESHOLD
                    and r.ad_gr_ad is not None
                    and r.ad_gr_ad > 0.0
                    and r.gr_local is not None
                    and r.gr_local > 0.0
                )
            ]
            if len(implied_rates) >= MIN_VALID_FX_DAYS:
                native_month_rates[ym] = float(np.median(implied_rates))
                native_valid_counts[ym] = len(implied_rates)

        # Decision-month rate with strict fallback chain
        if decision_ym in native_month_rates:
            rate_tau = native_month_rates[decision_ym]
            fx_meta = FxCalibrationMeta(
                rate_local_per_ad=rate_tau,
                method="ROBUST_MEDIAN_NATIVE",
                valid_days_used=native_valid_counts[decision_ym],
                fallback_warning=False,
            )
        else:
            prev_valid_months = sorted(ym for ym in native_month_rates if ym < decision_ym)
            if prev_valid_months:
                pm = prev_valid_months[-1]
                rate_tau = native_month_rates[pm]
                fx_meta = FxCalibrationMeta(
                    rate_local_per_ad=rate_tau,
                    method="FALLBACK_PREV_MONTH",
                    valid_days_used=native_valid_counts[pm],
                    fallback_warning=True,
                )
            elif policy.fallback_fx_rate is not None:
                rate_tau = float(policy.fallback_fx_rate)
                fx_meta = FxCalibrationMeta(
                    rate_local_per_ad=rate_tau,
                    method="FALLBACK_USER_RATE",
                    valid_days_used=0,
                    fallback_warning=True,
                )
            else:
                raise FxCalibrationError(
                    f"Cannot calibrate FX rate for {policy.local_currency}/{policy.ad_currency} "
                    f"at decision_date={prep.decision_date}: fewer than {MIN_VALID_FX_DAYS} valid days, "
                    "no valid prior month, and no fallback_fx_rate configured."
                )

        # Per-month effective rate for paired rows (strictly t <= tau)
        month_rates = {}
        sorted_native = sorted(native_month_rates.keys())
        for ym in rows_by_month:
            if ym in native_month_rates:
                month_rates[ym] = native_month_rates[ym]
            else:
                earlier = [m for m in sorted_native if m < ym]
                if earlier:
                    month_rates[ym] = native_month_rates[earlier[-1]]
                else:
                    month_rates[ym] = rate_tau

    # Map historical rows: paired rows converted to C; pure-ops rows stay untouched in local currency
    calibrated_rows: list[CalibratedRow] = []
    for r in prep.hist_rows:
        ym = (r.date.year, r.date.month)
        if r.spend_tot_ad is not None:
            rate_m = month_rates[ym]
            g_c: Optional[float] = r.g_eff_local / rate_m
            gr_c: Optional[float] = (r.gr_local / rate_m) if r.gr_local is not None else None
            s_c: Optional[float] = r.spend_tot_ad
            y_c: Optional[float] = r.ad_gr_ad
        else:
            rate_m = None
            g_c = None
            gr_c = None
            s_c = None
            y_c = None

        calibrated_rows.append(
            CalibratedRow(
                date=r.date,
                g_eff_local=r.g_eff_local,
                gr_local=r.gr_local,
                attr_share=r.attr_share,
                is_promo=r.is_promo,
                is_cold_start=r.is_cold_start,
                rate_local_per_ad=rate_m,
                g_c=g_c,
                gr_c=gr_c,
                s_c=s_c,
                y_c=y_c,
            )
        )

    # Policy monetary conversion to unified currency C = ad_currency
    rate_tau = fx_meta.rate_local_per_ad
    target_gmv_ref_c = _convert_amount_to_ad(
        policy.target_gmv_ref, policy.target_gmv_currency, policy, rate_tau, same_currency
    )
    remaining_approved_cap_c = _convert_amount_to_ad(
        policy.remaining_approved_cap, policy.budget_currency, policy, rate_tau, same_currency
    )

    if policy.monthly_budget_quota is not None:
        monthly_budget_quota_c = _convert_amount_to_ad(
            policy.monthly_budget_quota, policy.budget_currency, policy, rate_tau, same_currency
        )
    elif policy.monthly_budget_quota_ratio is not None:
        prev_ym = _prev_year_month(decision_ym)
        prev_days_expected = calendar.monthrange(prev_ym[0], prev_ym[1])[1]
        prev_rows = rows_by_month.get(prev_ym, [])
        if len(prev_rows) == prev_days_expected:
            prev_rate = month_rates.get(prev_ym, rate_tau)
            prev_gmv_c = sum(r.g_eff_local for r in prev_rows) / prev_rate
            monthly_budget_quota_c = prev_gmv_c * float(policy.monthly_budget_quota_ratio)
        else:
            monthly_budget_quota_c = None
    else:
        monthly_budget_quota_c = None

    return FxCalibrationResult(
        fx_meta=fx_meta,
        month_rates=month_rates,
        rows=calibrated_rows,
        policy_values=ConvertedPolicyValues(
            target_gmv_ref_c=target_gmv_ref_c,
            monthly_budget_quota_c=monthly_budget_quota_c,
            remaining_approved_cap_c=remaining_approved_cap_c,
        ),
    )
