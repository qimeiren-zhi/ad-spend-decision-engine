"""White-box unit tests for src/engine/preprocess.py."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.engine.preprocess import compute_causal_cold_start, preprocess
from src.schemas import (
    CanonicalDailyRow,
    InvalidDecisionDateError,
    RawCanonicalTable,
    StorePolicyConfig,
)


def _policy(**kwargs) -> StorePolicyConfig:
    defaults = dict(
        store_id="S1",
        local_currency="VND",
        ad_currency="USD",
        target_fee_ratio=0.10,
    )
    defaults.update(kwargs)
    return StorePolicyConfig(**defaults)


def test_causal_cold_start_exact_aug_pattern():
    # 08-01..06 = 0, 08-07 > 0 (isolated 1 day), 08-08..11 = 0, 08-12..14 > 0
    start = date(2025, 8, 1)
    dates = [start + timedelta(days=i) for i in range(20)]
    gmvs = []
    for d in dates:
        if d == date(2025, 8, 7) or d >= date(2025, 8, 12):
            gmvs.append(1000.0)
        else:
            gmvs.append(0.0)

    flags = compute_causal_cold_start(dates, gmvs)
    for d, f in zip(dates, flags):
        expected = 1 if d <= date(2025, 8, 11) else 0
        assert f == expected, f"Mismatch on {d}: got {f}, expected {expected}"


def test_causal_cold_start_fewer_than_three_consecutive_positive():
    start = date(2025, 8, 1)
    dates = [start + timedelta(days=i) for i in range(10)]
    gmvs = [0.0, 100.0, 100.0, 0.0, 200.0, 0.0, 300.0, 300.0, 0.0, 50.0]
    assert compute_causal_cold_start(dates, gmvs) == [1] * 10


def test_causal_cold_start_gap_in_calendar_dates():
    # Non-consecutive calendar dates do not count as a 3-day consecutive run
    dates = [date(2025, 8, 1), date(2025, 8, 2), date(2025, 8, 4), date(2025, 8, 5), date(2025, 8, 6)]
    gmvs = [100.0, 100.0, 100.0, 100.0, 100.0]
    assert compute_causal_cold_start(dates, gmvs) == [1, 1, 0, 0, 0]


def test_invalid_decision_date_last_day_of_month():
    rows = [CanonicalDailyRow(date=date(2025, 12, 31), gmv_local=100.0, spend_ad=10.0)]
    table = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=rows)
    with pytest.raises(InvalidDecisionDateError):
        preprocess(table, date(2025, 12, 31), _policy())


def test_deduct_refund_and_multi_channel_spend():
    rows = [
        CanonicalDailyRow(
            date=date(2025, 12, 1),
            gmv_local=100.0,
            refund_local=30.0,
            spend_ad=10.0,
            spend_other_ad=5.0,
        ),
        CanonicalDailyRow(
            date=date(2025, 12, 2),
            gmv_local=50.0,
            refund_local=80.0,
            spend_ad=None,
        ),
    ]
    table = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=rows)

    res_no_deduct = preprocess(table, date(2025, 12, 2), _policy(deduct_refund_in_gmv=False))
    assert res_no_deduct.hist_rows[0].g_eff_local == 100.0
    assert res_no_deduct.hist_rows[0].spend_tot_ad == 15.0
    assert res_no_deduct.hist_rows[1].g_eff_local == 50.0
    assert res_no_deduct.hist_rows[1].spend_tot_ad is None

    res_deduct = preprocess(table, date(2025, 12, 2), _policy(deduct_refund_in_gmv=True))
    assert res_deduct.hist_rows[0].g_eff_local == 70.0
    assert res_deduct.hist_rows[1].g_eff_local == 0.0  # clamped at 0


def test_strict_zero_future_non_promo_leakage():
    # Unsorted input; future rows have extreme values that must NOT appear in hist_rows
    rows = [
        CanonicalDailyRow(date=date(2025, 12, 15), gmv_local=99999999.0, spend_ad=99999.0, is_promo=1),
        CanonicalDailyRow(date=date(2025, 12, 1), gmv_local=100.0, spend_ad=10.0, is_promo=0),
        CanonicalDailyRow(date=date(2025, 12, 2), gmv_local=200.0, spend_ad=20.0, is_promo=0),
        CanonicalDailyRow(date=date(2025, 12, 3), gmv_local=300.0, spend_ad=30.0, is_promo=0),
    ]
    table = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=rows)
    res = preprocess(table, date(2025, 12, 3), _policy())

    assert res.month_total_days == 31
    assert res.remaining_days == 28
    assert len(res.hist_rows) == 3
    assert [r.date for r in res.hist_rows] == [date(2025, 12, 1), date(2025, 12, 2), date(2025, 12, 3)]
    assert res.future_promo_map[date(2025, 12, 15)] == 1
    assert res.future_promo_map[date(2025, 12, 16)] == 0
    assert max(r.date for r in res.hist_rows) == date(2025, 12, 3)
