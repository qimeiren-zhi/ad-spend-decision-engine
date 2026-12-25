"""White-box unit tests for src/engine/fx_calibrator.py."""

from __future__ import annotations

import calendar
from datetime import date

import pytest

from src.engine.fx_calibrator import calibrate_fx
from src.engine.preprocess import preprocess
from src.schemas import (
    CanonicalDailyRow,
    FxCalibrationError,
    RawCanonicalTable,
    StorePolicyConfig,
)


def _row(d: date, gmv: float, gr: float | None = None, spend: float | None = None, ad_gr: float | None = None, attr: float | None = None) -> CanonicalDailyRow:
    return CanonicalDailyRow(
        date=d,
        gmv_local=gmv,
        gr_local=gr,
        spend_ad=spend,
        ad_gr_ad=ad_gr,
        attr_share=attr,
    )


def test_same_currency_identity():
    rows = [_row(date(2025, 12, i), 100.0, 120.0, 10.0, 100.0, 0.9) for i in range(1, 5)]
    table = RawCanonicalTable(store_id="S1", local_currency="USD", ad_currency="USD", rows=rows)
    policy = StorePolicyConfig(
        store_id="S1", local_currency="USD", ad_currency="USD", target_fee_ratio=0.10
    )
    prep = preprocess(table, date(2025, 12, 4), policy)
    fx = calibrate_fx(prep, policy)
    assert fx.fx_meta.method == "SAME_CURRENCY"
    assert fx.fx_meta.rate_local_per_ad == 1.0
    assert fx.fx_meta.fallback_warning is False
    assert fx.rows[0].g_c == 100.0


def test_outlier_with_low_attr_share_is_ignored():
    # Rate is 25000 VND/USD, except day 1 has attr_share=0.012 with huge distorted implied rate
    rows = [
        _row(date(2025, 12, 1), 1000.0, 100000.0, 0.0, 0.01, 0.012),
        _row(date(2025, 12, 2), 250000.0, 250000.0, 10.0, 9.0, 0.90),
        _row(date(2025, 12, 3), 250000.0, 250000.0, 10.0, 9.0, 0.90),
        _row(date(2025, 12, 4), 250000.0, 250000.0, 10.0, 9.0, 0.90),
    ]
    table = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=rows)
    policy = StorePolicyConfig(
        store_id="S1", local_currency="VND", ad_currency="USD", target_fee_ratio=0.10
    )
    prep = preprocess(table, date(2025, 12, 4), policy)
    fx = calibrate_fx(prep, policy)
    assert fx.fx_meta.method == "ROBUST_MEDIAN_NATIVE"
    assert fx.fx_meta.valid_days_used == 3
    assert fx.fx_meta.fallback_warning is False
    assert fx.fx_meta.rate_local_per_ad == pytest.approx(25000.0)


def test_fallback_chain_prev_month_then_user_then_error():
    # Valid Nov (3 days @ 26000), only 2 valid days in Dec -> FALLBACK_PREV_MONTH
    nov = [_row(date(2025, 11, i), 260000.0, 260000.0, 10.0, 9.0, 0.90) for i in range(1, 4)]
    dec = [_row(date(2025, 12, i), 250000.0, 250000.0, 10.0, 9.0, 0.90) for i in range(1, 3)]
    table_prev = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=nov + dec)
    policy = StorePolicyConfig(
        store_id="S1", local_currency="VND", ad_currency="USD", target_fee_ratio=0.10
    )
    fx_prev = calibrate_fx(preprocess(table_prev, date(2025, 12, 2), policy), policy)
    assert fx_prev.fx_meta.method == "FALLBACK_PREV_MONTH"
    assert fx_prev.fx_meta.fallback_warning is True
    assert fx_prev.fx_meta.rate_local_per_ad == pytest.approx(26000.0)

    # No valid prior month, with fallback_fx_rate -> FALLBACK_USER_RATE
    table_only_dec = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=dec)
    policy_user = StorePolicyConfig(
        store_id="S1",
        local_currency="VND",
        ad_currency="USD",
        target_fee_ratio=0.10,
        fallback_fx_rate=25500.0,
    )
    fx_user = calibrate_fx(preprocess(table_only_dec, date(2025, 12, 2), policy_user), policy_user)
    assert fx_user.fx_meta.method == "FALLBACK_USER_RATE"
    assert fx_user.fx_meta.fallback_warning is True
    assert fx_user.fx_meta.rate_local_per_ad == pytest.approx(25500.0)

    # Neither -> FxCalibrationError
    with pytest.raises(FxCalibrationError):
        calibrate_fx(preprocess(table_only_dec, date(2025, 12, 2), policy), policy)


def test_monthly_budget_quota_ratio_and_precedence():
    # Complete November (30 days pure-ops @ 250000 VND/day) + 3 valid Dec days @ 25000 VND/USD
    nov = [_row(date(2025, 11, i), 250000.0) for i in range(1, calendar.monthrange(2025, 11)[1] + 1)]
    dec = [_row(date(2025, 12, i), 250000.0, 250000.0, 10.0, 9.0, 0.90) for i in range(1, 4)]
    table = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=nov + dec)

    # Ratio mode (complete prev month): 30 * 250000 / 25000 * 0.15 = 45.0
    p_ratio = StorePolicyConfig(
        store_id="S1",
        local_currency="VND",
        ad_currency="USD",
        target_fee_ratio=0.10,
        monthly_budget_quota_ratio=0.15,
    )
    fx_ratio = calibrate_fx(preprocess(table, date(2025, 12, 3), p_ratio), p_ratio)
    assert fx_ratio.policy_values.monthly_budget_quota_c == pytest.approx(45.0)
    # Pure-ops Nov rows remain unconverted (g_c is None)
    assert fx_ratio.rows[0].g_c is None

    # Explicit quota takes precedence over ratio
    p_explicit = StorePolicyConfig(
        store_id="S1",
        local_currency="VND",
        ad_currency="USD",
        target_fee_ratio=0.10,
        monthly_budget_quota=100.0,
        monthly_budget_quota_ratio=0.15,
        budget_currency="USD",
    )
    fx_exp = calibrate_fx(preprocess(table, date(2025, 12, 3), p_explicit), p_explicit)
    assert fx_exp.policy_values.monthly_budget_quota_c == pytest.approx(100.0)

    # Incomplete prev month -> None
    table_inc = RawCanonicalTable(store_id="S1", local_currency="VND", ad_currency="USD", rows=nov[:-1] + dec)
    fx_inc = calibrate_fx(preprocess(table_inc, date(2025, 12, 3), p_ratio), p_ratio)
    assert fx_inc.policy_values.monthly_budget_quota_c is None
