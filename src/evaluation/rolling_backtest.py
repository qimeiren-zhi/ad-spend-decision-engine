"""Leak-free conditional rolling-origin backtest (MATH_SPEC.md v1.5 §6)."""

from __future__ import annotations

import calendar
import math
from collections.abc import Sequence
from datetime import date
from typing import Optional

import numpy as np

from src.engine.estimator import format_fee_ratio
from src.engine.fx_calibrator import calibrate_fx
from src.engine.preprocess import PreprocessedRow, PreprocessResult, compute_causal_cold_start
from src.engine.solver import fit_conditional_model
from src.schemas.backtest import (
    BacktestMetricSummary,
    BacktestReport,
    ModelKey,
    OriginBacktestResult,
)
from src.schemas.data_contract import (
    CanonicalDailyRow,
    EvaluateRequest,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)
from src.schemas.exceptions import InvalidDecisionDateError
from src.schemas.snapshot import FeeRatioValue

from .baselines import predict_baseline0_fee_ratio, predict_baseline1_fee_ratio


def _is_finite_number(val: Optional[FeeRatioValue]) -> bool:
    return (
        isinstance(val, (int, float))
        and not isinstance(val, bool)
        and math.isfinite(float(val))
    )


def _abs_error_pp(
    pred: Optional[FeeRatioValue],
    actual: Optional[FeeRatioValue],
) -> Optional[float]:
    if _is_finite_number(pred) and _is_finite_number(actual):
        return abs(float(pred) - float(actual)) * 100.0  # type: ignore[arg-type]
    return None


def _summarize_errors(errors_pp: list[float]) -> BacktestMetricSummary:
    if not errors_pp:
        return BacktestMetricSummary(n_origins=0, mae_pp=None, rmse_pp=None)
    arr = np.asarray(errors_pp, dtype=np.float64)
    return BacktestMetricSummary(
        n_origins=int(arr.size),
        mae_pp=float(np.mean(arr)),
        rmse_pp=float(np.sqrt(np.mean(arr * arr))),
    )


def _build_full_month_preprocess(
    table: RawCanonicalTable,
    month_end: date,
    policy: StorePolicyConfig,
) -> PreprocessResult:
    """Build causal PreprocessResult strictly through month_end (H = 0 allowed for ground truth)."""
    month_total_days = calendar.monthrange(month_end.year, month_end.month)[1]
    raw_hist = sorted((r for r in table.rows if r.date <= month_end), key=lambda r: r.date)
    hist_dates = [r.date for r in raw_hist]
    hist_gmv_local = [float(r.gmv_local) for r in raw_hist]
    cs_flags = compute_causal_cold_start(hist_dates, hist_gmv_local)

    deduct_refund = policy.deduct_refund_in_gmv
    hist_rows: list[PreprocessedRow] = []
    for row, cs_flag in zip(raw_hist, cs_flags):
        gmv_val = float(row.gmv_local)
        refund_val = float(row.refund_local) if row.refund_local is not None else None
        if deduct_refund:
            g_eff_local = max(0.0, gmv_val - (refund_val if refund_val is not None else 0.0))
        else:
            g_eff_local = gmv_val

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

    return PreprocessResult(
        store_id=table.store_id,
        decision_date=month_end,
        month_total_days=month_total_days,
        remaining_days=0,
        remaining_dates=[],
        future_promo_map={},
        hist_rows=hist_rows,
    )


def run_conditional_rolling_backtest(
    table: RawCanonicalTable,
    policy: StorePolicyConfig,
    year: int,
    month: int,
    origins: Sequence[int] = (7, 10, 14, 18, 21, 25),
    overrides: Optional[ScenarioOverrides] = None,
) -> BacktestReport:
    """Run strictly leak-free conditional rolling-origin backtest over a full calendar month."""
    if isinstance(month, bool) or not isinstance(month, int) or not (1 <= month <= 12):
        raise ValueError(f"month must be an integer in [1, 12], got {month!r}")

    month_total_days = calendar.monthrange(year, month)[1]
    origin_list = list(origins)
    for tau_day in origin_list:
        if (
            isinstance(tau_day, bool)
            or not isinstance(tau_day, int)
            or not (1 <= tau_day < month_total_days)
        ):
            raise InvalidDecisionDateError(
                f"Origin day {tau_day!r} is invalid for {year}-{month:02d} "
                f"(month_total_days={month_total_days}); requires 1 <= tau_day < {month_total_days}."
            )

    # Verify full calendar month ground-truth completeness with paired spend_ad
    row_by_date: dict[date, CanonicalDailyRow] = {r.date: r for r in table.rows}
    month_dates = [date(year, month, d) for d in range(1, month_total_days + 1)]
    missing_or_unpaired = [
        d for d in month_dates if (d not in row_by_date or row_by_date[d].spend_ad is None)
    ]
    if missing_or_unpaired:
        raise ValueError(
            f"Backtest month {year}-{month:02d} requires complete daily rows with non-null spend_ad; "
            f"missing or unpaired dates: {[d.isoformat() for d in missing_or_unpaired]}"
        )

    # Ground-truth full-month FX calibration & unified-currency actuals (t <= month_end)
    month_end = date(year, month, month_total_days)
    prep_full = _build_full_month_preprocess(table, month_end, policy)
    fx_full = calibrate_fx(prep_full, policy)

    month_cal_by_date = {
        r.date: r for r in fx_full.rows if r.date.year == year and r.date.month == month
    }
    spend_tot_by_date: dict[date, float] = {}
    total_spend_month = 0.0
    total_gmv_month = 0.0
    for d in month_dates:
        cal_r = month_cal_by_date[d]
        assert cal_r.s_c is not None and cal_r.g_c is not None
        spend_tot_by_date[d] = float(cal_r.s_c)
        total_spend_month += float(cal_r.s_c)
        total_gmv_month += float(cal_r.g_c)

    actual_fee_ratio = format_fee_ratio(total_spend_month, total_gmv_month)
    effective_overrides = overrides if overrides is not None else ScenarioOverrides()

    origin_results: list[OriginBacktestResult] = []
    l0_trigger_origins: list[int] = []
    evaluated_non_l0_origins: list[int] = []
    errs_by_model: dict[ModelKey, list[float]] = {
        "baseline0": [],
        "baseline1": [],
        "proposed": [],
    }

    for tau_day in origin_list:
        decision_date = date(year, month, tau_day)

        # Defense-in-depth zero future leakage: retain only t <= tau rows intact,
        # plus dummy exogenous-promo-only placeholders for tau+1..month_total_days.
        truncated_rows = [r for r in table.rows if r.date <= decision_date]
        for d_num in range(tau_day + 1, month_total_days + 1):
            fut_date = date(year, month, d_num)
            truncated_rows.append(
                CanonicalDailyRow(
                    date=fut_date,
                    gmv_local=0.0,
                    gr_local=None,
                    refund_local=None,
                    spend_ad=None,
                    spend_other_ad=0.0,
                    ad_gr_ad=None,
                    attr_share=None,
                    is_promo=row_by_date[fut_date].is_promo,
                )
            )

        truncated_table = RawCanonicalTable(
            store_id=table.store_id,
            local_currency=table.local_currency,
            ad_currency=table.ad_currency,
            rows=truncated_rows,
        )

        fit = fit_conditional_model(
            truncated_table,
            EvaluateRequest(
                decision_date=decision_date,
                policy=policy,
                overrides=effective_overrides,
            ),
        )

        actual_rem_spend_series = [
            spend_tot_by_date[date(year, month, d_num)]
            for d_num in range(tau_day + 1, month_total_days + 1)
        ]
        actual_rem_spend_total = float(sum(actual_rem_spend_series))

        b0_pred = predict_baseline0_fee_ratio(
            fit.obs_spend, fit.obs_gmv, fit.obs_plat_roi, actual_rem_spend_total
        )
        b1_pred = predict_baseline1_fee_ratio(
            fit.obs_spend, fit.obs_gmv, fit.obs_plat_roi, fit.obs_kappa, actual_rem_spend_total
        )
        b0_err = _abs_error_pp(b0_pred, actual_fee_ratio)
        b1_err = _abs_error_pp(b1_pred, actual_fee_ratio)

        if fit.is_deterministic_l0:
            is_l0_trigger = True
            l0_reason = fit.l0_reason
            prop_pred: Optional[FeeRatioValue] = None
            prop_err: Optional[float] = None
            l0_trigger_origins.append(tau_day)
        else:
            assert fit.g0_mid is not None and fit.m_mid is not None
            is_l0_trigger = False
            l0_reason = None
            g_rem_prop = sum(
                float(fit.psi_rem[i]) * (fit.g0_mid + fit.m_mid * actual_rem_spend_series[i])
                for i in range(len(actual_rem_spend_series))
            )
            prop_pred = format_fee_ratio(
                fit.obs_spend + actual_rem_spend_total,
                fit.obs_gmv + g_rem_prop,
            )
            prop_err = _abs_error_pp(prop_pred, actual_fee_ratio)

        res = OriginBacktestResult(
            tau_day=tau_day,
            decision_date=decision_date,
            capability_tier=fit.capability_tier,
            is_l0_trigger=is_l0_trigger,
            l0_reason=l0_reason,
            actual_rem_spend_series=actual_rem_spend_series,
            actual_fee_ratio=actual_fee_ratio,
            b0_pred_fee_ratio=b0_pred,
            b1_pred_fee_ratio=b1_pred,
            proposed_pred_fee_ratio=prop_pred,
            b0_abs_error_pp=b0_err,
            b1_abs_error_pp=b1_err,
            proposed_abs_error_pp=prop_err,
        )
        origin_results.append(res)

        if (
            not res.is_l0_trigger
            and _is_finite_number(res.actual_fee_ratio)
            and res.b0_abs_error_pp is not None
            and res.b1_abs_error_pp is not None
            and res.proposed_abs_error_pp is not None
        ):
            evaluated_non_l0_origins.append(res.tau_day)
            errs_by_model["baseline0"].append(res.b0_abs_error_pp)
            errs_by_model["baseline1"].append(res.b1_abs_error_pp)
            errs_by_model["proposed"].append(res.proposed_abs_error_pp)

    summary: dict[ModelKey, BacktestMetricSummary] = {
        "baseline0": _summarize_errors(errs_by_model["baseline0"]),
        "baseline1": _summarize_errors(errs_by_model["baseline1"]),
        "proposed": _summarize_errors(errs_by_model["proposed"]),
    }

    return BacktestReport(
        store_id=table.store_id,
        year=year,
        month=month,
        display_currency=policy.ad_currency,
        is_anonymized_demo=False,
        origins=origin_list,
        l0_trigger_origins=l0_trigger_origins,
        evaluated_non_l0_origins=evaluated_non_l0_origins,
        origin_results=origin_results,
        summary=summary,
    )
