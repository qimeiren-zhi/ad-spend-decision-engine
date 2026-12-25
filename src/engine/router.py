"""Step 3: 90-day paired window, dimensionless scale G_ref & MECE routing (MATH_SPEC.md v1.5 §2.3–§2.4)."""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Optional

import numpy as np

from src.schemas.snapshot import CapabilityTier, L0Reason

from .fx_calibrator import CalibratedRow, YearMonth

WINDOW_DAYS = 90
MIN_NON_PROMO_DAYS = 7
MIN_L2_FULL_MONTHS = 3
MIN_L2_PROMO_DAYS = 6
ZERO_VARIATION_REL_TOL = 1e-12


@dataclass(slots=True)
class RouterResult:
    """Output of Step 3."""

    tier: CapabilityTier
    l0_reason: Optional[L0Reason]
    w_tau: list[CalibratedRow]
    w_np: list[CalibratedRow]
    w_p: list[CalibratedRow]
    g_ref: float
    m_full: int
    n_promo: int


def route(
    rows: list[CalibratedRow],
    decision_date: date,
) -> RouterResult:
    """Build W_tau / W_np / W_p, compute scale G_ref, and apply MECE routing (L0 -> L2 -> L1)."""
    decision_ym: YearMonth = (decision_date.year, decision_date.month)

    w_tau = [
        r
        for r in rows
        if (
            0 <= (decision_date - r.date).days < WINDOW_DAYS
            and r.is_cold_start == 0
            and r.s_c is not None
            and r.g_c is not None
        )
    ]
    w_tau.sort(key=lambda r: r.date)

    w_np = [r for r in w_tau if r.is_promo == 0]
    w_p = [r for r in w_tau if r.is_promo == 1]

    # Reference scale G_ref (positive median, else positive mean, else 1.0)
    pos_g = [r.g_c for r in w_tau if r.g_c is not None and r.g_c > 0.0]
    if pos_g:
        g_ref = float(np.median(pos_g))
    else:
        all_g = [r.g_c for r in w_tau if r.g_c is not None]
        mean_g = float(np.mean(all_g)) if all_g else 0.0
        g_ref = mean_g if mean_g > 0.0 else 1.0

    # Full-history (t <= tau, including pure-ops months) non-cold-start counts
    non_cs_days_by_month: dict[YearMonth, int] = defaultdict(int)
    n_promo = 0
    for r in rows:
        if r.is_cold_start == 0:
            ym = (r.date.year, r.date.month)
            if ym < decision_ym:
                non_cs_days_by_month[ym] += 1
            if r.is_promo == 1:
                n_promo += 1

    m_full = sum(
        1
        for (year, month), cnt in non_cs_days_by_month.items()
        if cnt == calendar.monthrange(year, month)[1]
    )

    # MECE routing: L0 -> L2 -> L1
    n_pair_np = len(w_np)
    n_act_np = sum(1 for r in w_np if r.g_c is not None and r.g_c > 0.0)

    if n_pair_np < MIN_NON_PROMO_DAYS or n_act_np < MIN_NON_PROMO_DAYS:
        tier: CapabilityTier = "L0"
        l0_reason: Optional[L0Reason] = "INSUFFICIENT_NON_PROMO_DAYS"
    else:
        s_np = np.array([r.s_c for r in w_np], dtype=np.float64)
        scale_ref = max(float(np.max(s_np)), g_ref)
        if float(np.ptp(s_np)) <= ZERO_VARIATION_REL_TOL * scale_ref:
            tier = "L0"
            l0_reason = "ZERO_SPEND_VARIATION"
        elif m_full >= MIN_L2_FULL_MONTHS and n_promo >= MIN_L2_PROMO_DAYS:
            tier = "L2"
            l0_reason = None
        else:
            tier = "L1"
            l0_reason = None

    return RouterResult(
        tier=tier,
        l0_reason=l0_reason,
        w_tau=w_tau,
        w_np=w_np,
        w_p=w_p,
        g_ref=g_ref,
        m_full=m_full,
        n_promo=n_promo,
    )
