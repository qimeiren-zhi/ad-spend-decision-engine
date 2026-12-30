"""Read-only Layer-1 month-end settlement summarizer (H = 0, zero stochastic solver).

Strictly reuses existing deterministic causal primitives:
- preprocess.compute_causal_cold_start
- fx_calibrator.calibrate_fx
- accounting.compute_accounting_metrics

Does NOT alter evaluate(), SnapshotMeta, or any H >= 1 solver contract.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Optional

from src.schemas.data_contract import CurrencyCode, RawCanonicalTable, StorePolicyConfig
from src.schemas.exceptions import InvalidDecisionDateError
from src.schemas.snapshot import FeeRatioValue, FxCalibrationMeta

from .accounting import compute_accounting_metrics
from .fx_calibrator import calibrate_fx
from .preprocess import PreprocessedRow, PreprocessResult, compute_causal_cold_start

WINDOW_DAYS = 90


@dataclass(slots=True)
class MonthEndSummaryResult:
    """Deterministic month-end settlement facts for the final calendar day of a month."""

    store_alias: str
    decision_date: date
    month_total_days: int
    display_currency: CurrencyCode
    local_currency: CurrencyCode
    obs_spend: float
    obs_gmv: float
    obs_fee_ratio: Optional[FeeRatioValue]
    target_fee_ratio: float
    achieved: Optional[bool]
    fee_ratio_gap_pp: Optional[float]
    daily_spend_avg: float
    monthly_budget_quota: Optional[float]
    target_gmv_ref: Optional[float]
    target_gmv_progress: Optional[float]
    paired_coverage_days: int
    obs_total_days: int
    obs_plat_roi: Optional[float]
    obs_kappa: Optional[float]
    recent_subsidy_factor_s: Optional[float]
    recent_attr_share_a: Optional[float]
    fx_calibration: FxCalibrationMeta


def summarize_month_end(
    table: RawCanonicalTable,
    decision_date: date,
    policy: StorePolicyConfig,
) -> MonthEndSummaryResult:
    """Compute exact deterministic settlement metrics strictly on month-end (H = 0)."""
    month_total_days = calendar.monthrange(decision_date.year, decision_date.month)[1]
    if decision_date.day != month_total_days:
        raise InvalidDecisionDateError(
            f"month-end summary requires the last day of the month "
            f"(got {decision_date}, expected day {month_total_days})."
        )

    sorted_rows = sorted(table.rows, key=lambda r: r.date)
    raw_hist = [row for row in sorted_rows if row.date <= decision_date]

    hist_dates = [r.date for r in raw_hist]
    hist_gmv_local = [float(r.gmv_local) for r in raw_hist]
    cold_start_flags = compute_causal_cold_start(hist_dates, hist_gmv_local)

    deduct_refund = policy.deduct_refund_in_gmv
    hist_rows: list[PreprocessedRow] = []
    for row, cs_flag in zip(raw_hist, cold_start_flags):
        gmv_val = float(row.gmv_local)
        refund_val = float(row.refund_local) if row.refund_local is not None else None
        g_eff_local = (
            max(0.0, gmv_val - (refund_val if refund_val is not None else 0.0))
            if deduct_refund
            else gmv_val
        )
        spend_ad_val = float(row.spend_ad) if row.spend_ad is not None else None
        spend_other_val = float(row.spend_other_ad)
        spend_tot_ad = (spend_ad_val + spend_other_val) if spend_ad_val is not None else None

        hist_rows.append(
            PreprocessedRow(
                date=row.date,
                gmv_local=gmv_val,
                g_eff_local=g_eff_local,
                gr_local=float(row.gr_local) if row.gr_local is not None else None,
                refund_local=refund_val,
                spend_ad=spend_ad_val,
                spend_other_ad=spend_other_val,
                spend_tot_ad=spend_tot_ad,
                ad_gr_ad=float(row.ad_gr_ad) if row.ad_gr_ad is not None else None,
                attr_share=float(row.attr_share) if row.attr_share is not None else None,
                is_promo=row.is_promo,
                is_cold_start=cs_flag,
            )
        )

    prep = PreprocessResult(
        store_id=table.store_id,
        decision_date=decision_date,
        month_total_days=month_total_days,
        remaining_days=0,
        remaining_dates=[],
        future_promo_map={},
        hist_rows=hist_rows,
    )

    fx = calibrate_fx(prep, policy)

    w_tau = [
        r
        for r in fx.rows
        if (
            0 <= (decision_date - r.date).days < WINDOW_DAYS
            and r.is_cold_start == 0
            and r.s_c is not None
            and r.g_c is not None
        )
    ]
    w_tau.sort(key=lambda r: r.date)

    acct = compute_accounting_metrics(
        fx.rows,
        w_tau,
        decision_date,
        fx.fx_meta.rate_local_per_ad,
    )

    obs_spend = float(acct.obs_spend)
    obs_gmv = float(acct.obs_gmv)
    if obs_gmv <= 0.0:
        obs_fee_ratio: Optional[FeeRatioValue] = "INF" if obs_spend > 0.0 else None
    else:
        obs_fee_ratio = float(obs_spend / obs_gmv)

    target_rho = float(policy.target_fee_ratio)
    if obs_fee_ratio is None:
        achieved: Optional[bool] = None
        gap_pp: Optional[float] = None
    elif obs_fee_ratio == "INF":
        achieved = False
        gap_pp = None
    else:
        achieved = bool(obs_fee_ratio <= target_rho + 1e-12)
        gap_pp = float((obs_fee_ratio - target_rho) * 100.0)

    quota_c = fx.policy_values.monthly_budget_quota_c
    target_gmv_c = fx.policy_values.target_gmv_ref_c
    target_gmv_progress = (
        float(obs_gmv / target_gmv_c)
        if target_gmv_c is not None and target_gmv_c > 0.0
        else None
    )

    return MonthEndSummaryResult(
        store_alias=table.store_id,
        decision_date=decision_date,
        month_total_days=month_total_days,
        display_currency=policy.ad_currency,
        local_currency=policy.local_currency,
        obs_spend=obs_spend,
        obs_gmv=obs_gmv,
        obs_fee_ratio=obs_fee_ratio,
        target_fee_ratio=target_rho,
        achieved=achieved,
        fee_ratio_gap_pp=gap_pp,
        daily_spend_avg=float(obs_spend / float(month_total_days)),
        monthly_budget_quota=float(quota_c) if quota_c is not None else None,
        target_gmv_ref=float(target_gmv_c) if target_gmv_c is not None else None,
        target_gmv_progress=target_gmv_progress,
        paired_coverage_days=acct.paired_coverage_days,
        obs_total_days=acct.obs_total_days,
        obs_plat_roi=acct.obs_plat_roi,
        obs_kappa=acct.obs_kappa,
        recent_subsidy_factor_s=acct.recent_subsidy_factor_s,
        recent_attr_share_a=acct.recent_attr_share_a,
        fx_calibration=fx.fx_meta,
    )
