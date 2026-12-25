"""White-box unit tests for src/engine/router.py."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from src.engine.fx_calibrator import CalibratedRow
from src.engine.router import route


def _cal_row(
    d: date,
    g_c: float | None = 100.0,
    s_c: float | None = 10.0,
    is_promo: int = 0,
    is_cold_start: int = 0,
) -> CalibratedRow:
    return CalibratedRow(
        date=d,
        g_eff_local=g_c if g_c is not None else 100.0,
        gr_local=None,
        attr_share=None,
        is_promo=is_promo,  # type: ignore[arg-type]
        is_cold_start=is_cold_start,  # type: ignore[arg-type]
        rate_local_per_ad=1.0 if s_c is not None else None,
        g_c=g_c,
        gr_c=None,
        s_c=s_c,
        y_c=None,
    )


def _full_month_ops(year: int, month: int, promo_days: int = 0) -> list[CalibratedRow]:
    n = calendar.monthrange(year, month)[1]
    return [
        _cal_row(date(year, month, d), g_c=None, s_c=None, is_promo=1 if d <= promo_days else 0)
        for d in range(1, n + 1)
    ]


def test_l0_non_promo_day_threshold_6_vs_7():
    tau = date(2025, 12, 10)
    rows6 = [_cal_row(date(2025, 12, i), g_c=100.0, s_c=10.0 + i) for i in range(1, 7)]
    r6 = route(rows6, tau)
    assert r6.tier == "L0"
    assert r6.l0_reason == "INSUFFICIENT_NON_PROMO_DAYS"

    rows7 = [_cal_row(date(2025, 12, i), g_c=100.0, s_c=10.0 + i) for i in range(1, 8)]
    r7 = route(rows7, tau)
    assert r7.tier == "L1"
    assert r7.l0_reason is None


def test_l0_zero_spend_variation():
    tau = date(2025, 12, 10)
    rows = [_cal_row(date(2025, 12, i), g_c=100.0 + i, s_c=20.0) for i in range(1, 10)]
    res = route(rows, tau)
    assert res.tier == "L0"
    assert res.l0_reason == "ZERO_SPEND_VARIATION"


def test_l2_thresholds_2_vs_3_months_and_5_vs_6_promo_days():
    tau = date(2025, 12, 15)
    dec = [_cal_row(date(2025, 12, i), g_c=100.0, s_c=10.0 + i) for i in range(1, 10)]

    # 2 full pure-ops months + 6 promo days -> L1
    rows_2m = _full_month_ops(2025, 10, promo_days=3) + _full_month_ops(2025, 11, promo_days=3) + dec
    assert route(rows_2m, tau).tier == "L1"
    assert route(rows_2m, tau).m_full == 2
    assert route(rows_2m, tau).n_promo == 6

    # 3 full pure-ops months + 5 promo days -> L1
    rows_5p = (
        _full_month_ops(2025, 9, promo_days=2)
        + _full_month_ops(2025, 10, promo_days=2)
        + _full_month_ops(2025, 11, promo_days=1)
        + dec
    )
    assert route(rows_5p, tau).tier == "L1"
    assert route(rows_5p, tau).m_full == 3
    assert route(rows_5p, tau).n_promo == 5

    # 3 full pure-ops months + 6 promo days -> L2
    rows_l2 = (
        _full_month_ops(2025, 9, promo_days=2)
        + _full_month_ops(2025, 10, promo_days=2)
        + _full_month_ops(2025, 11, promo_days=2)
        + dec
    )
    res_l2 = route(rows_l2, tau)
    assert res_l2.tier == "L2"
    assert res_l2.l0_reason is None
    assert res_l2.m_full == 3
    assert res_l2.n_promo == 6
    # Pure-ops months are NOT included in paired window W_tau
    assert len(res_l2.w_tau) == 9
