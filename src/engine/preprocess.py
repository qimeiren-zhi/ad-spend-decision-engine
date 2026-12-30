"""Step 1: Causal preprocess & strict future cutoff (DATA_CONTRACT.md v1.4 §3.1)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, Optional

from src.schemas.data_contract import RawCanonicalTable, StorePolicyConfig
from src.schemas.exceptions import InvalidDecisionDateError


@dataclass(slots=True)
class PreprocessedRow:
    """Single historical day (t <= tau) with causal cold-start flag and effective GMV/spend."""

    date: date
    gmv_local: float
    g_eff_local: float
    gr_local: Optional[float]
    refund_local: Optional[float]
    spend_ad: Optional[float]
    spend_other_ad: float
    spend_tot_ad: Optional[float]
    ad_gr_ad: Optional[float]
    attr_share: Optional[float]
    is_promo: Literal[0, 1]
    is_cold_start: Literal[0, 1]


@dataclass(slots=True)
class PreprocessResult:
    """Causal preprocessing output for downstream DAG steps."""

    store_id: str
    decision_date: date
    month_total_days: int
    remaining_days: int
    remaining_dates: list[date]
    future_promo_map: dict[date, Literal[0, 1]]
    hist_rows: list[PreprocessedRow]


def compute_causal_cold_start(
    hist_dates: list[date],
    hist_gmv_local: list[float],
) -> list[Literal[0, 1]]:
    """Mark every date before the first 3 consecutive calendar days with gmv_local > 0 as 1.

    Operates strictly on historical observations (t <= tau) with zero future leakage
    and zero currency/amount thresholds. If no 3-day consecutive positive GMV run
    exists by tau, marks all rows as 1.
    """
    if not hist_dates:
        return []

    pos_gmv_dates = {d for d, g in zip(hist_dates, hist_gmv_local) if g > 0.0}
    one_day = timedelta(days=1)
    two_days = timedelta(days=2)

    mature_start: Optional[date] = None
    for d in hist_dates:
        if d in pos_gmv_dates and (d + one_day) in pos_gmv_dates and (d + two_days) in pos_gmv_dates:
            mature_start = d
            break

    if mature_start is None:
        return [1] * len(hist_dates)
    return [1 if d < mature_start else 0 for d in hist_dates]


def preprocess(
    table: RawCanonicalTable,
    decision_date: date,
    policy: StorePolicyConfig,
    promo_dates_override: Optional[list[date]] = None,
) -> PreprocessResult:
    """Execute Step 1: validate decision date, discard non-exogenous future data, compute causal fields."""
    month_total_days = calendar.monthrange(decision_date.year, decision_date.month)[1]
    remaining_days = month_total_days - decision_date.day
    if remaining_days < 1:
        raise InvalidDecisionDateError(
            f"decision_date {decision_date} leaves {remaining_days} remaining days in month "
            f"(month_total_days={month_total_days}); requires H >= 1."
        )

    remaining_dates = [
        date(decision_date.year, decision_date.month, day_num)
        for day_num in range(decision_date.day + 1, month_total_days + 1)
    ]
    remaining_date_set = set(remaining_dates)
    override_set: Optional[set[date]] = (
        set(promo_dates_override) if promo_dates_override is not None else None
    )

    sorted_rows = sorted(table.rows, key=lambda r: r.date)

    # STRICT ZERO LEAKAGE: only extract exogenous is_promo for remaining future dates.
    # All other future fields (gmv_local, gr_local, refund_local, spend_ad, etc.) are discarded.
    if override_set is not None:
        future_promo_map: dict[date, Literal[0, 1]] = {
            d: (1 if d in override_set else 0) for d in remaining_dates
        }
    else:
        future_promo_map = {d: 0 for d in remaining_dates}
    raw_hist = []
    for row in sorted_rows:
        if row.date <= decision_date:
            raw_hist.append(row)
        elif override_set is None and row.date in remaining_date_set:
            future_promo_map[row.date] = row.is_promo

    hist_dates = [r.date for r in raw_hist]
    hist_gmv_local = [float(r.gmv_local) for r in raw_hist]
    cold_start_flags = compute_causal_cold_start(hist_dates, hist_gmv_local)

    deduct_refund = policy.deduct_refund_in_gmv
    hist_rows: list[PreprocessedRow] = []
    for row, cs_flag in zip(raw_hist, cold_start_flags):
        gmv_val = float(row.gmv_local)
        refund_val = float(row.refund_local) if row.refund_local is not None else None
        if deduct_refund:
            g_eff_local = max(0.0, gmv_val - (refund_val if refund_val is not None else 0.0))
        else:
            g_eff_local = gmv_val

        spend_ad_val = float(row.spend_ad) if row.spend_ad is not None else None
        spend_other_val = float(row.spend_other_ad)
        spend_tot_ad = (spend_ad_val + spend_other_val) if spend_ad_val is not None else None
        is_promo_val: Literal[0, 1] = (
            (1 if row.date in override_set else 0)
            if override_set is not None
            else row.is_promo
        )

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
                is_promo=is_promo_val,
                is_cold_start=cs_flag,
            )
        )

    return PreprocessResult(
        store_id=table.store_id,
        decision_date=decision_date,
        month_total_days=month_total_days,
        remaining_days=remaining_days,
        remaining_dates=remaining_dates,
        future_promo_map=future_promo_map,
        hist_rows=hist_rows,
    )
