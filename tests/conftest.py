"""
Shared fixtures and deterministic synthetic dataset factories for pre-modeling TDD tests.

All synthetic datasets and assertions are derived strictly from the frozen specifications:
- DATA_CONTRACT.md (v1.4)
- MATH_SPEC.md (v1.5)
- ARCHITECTURE.md (v2.0)

No implementation details from any prior prototype are referenced or assumed.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

import numpy as np
import pytest

from src.schemas.data_contract import (
    CanonicalDailyRow,
    EvaluateRequest,
    L0ScenarioPoint,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)

# ---------------------------------------------------------------------------
# Workspace raw-data paths (read-only fixtures)
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = REPO_ROOT / "源数据"

DEC_EXCEL_PATH = RAW_DATA_DIR / "月度费比测算表Excel原型_12月历史数据.xlsx"
JAN_EXCEL_PATH = RAW_DATA_DIR / "1月历史数据_部分.xlsx"
AUG_NOV_EXCEL_PATH = RAW_DATA_DIR / "8月-11月GMV侧汇总数据.xlsx"
PROMO_CALENDAR_PATH = RAW_DATA_DIR / "大促日历.csv"


@pytest.fixture(scope="session")
def raw_data_paths() -> dict[str, Path]:
    paths = {
        "dec_excel": DEC_EXCEL_PATH,
        "jan_excel": JAN_EXCEL_PATH,
        "aug_nov_excel": AUG_NOV_EXCEL_PATH,
        "promo_csv": PROMO_CALENDAR_PATH,
    }
    missing = [k for k, p in paths.items() if not p.exists()]
    if missing:
        pytest.skip(f"Raw data files not present in workspace: {missing}")
    return paths


# ---------------------------------------------------------------------------
# Deterministic synthetic data generators
# ---------------------------------------------------------------------------


def _daterange(start: date, end: date) -> list[date]:
    days = (end - start).days + 1
    return [start + timedelta(days=i) for i in range(days)]


def make_synthetic_bilateral_month(
    *,
    year: int = 2025,
    month: int = 12,
    store_id: str = "Synth_L1_Store",
    local_currency: str = "VND",
    ad_currency: str = "USD",
    fx_rate: float = 26000.0,
    g0_usd: float = 500.0,
    slope_b1: float = 6.5,
    spend_mean_usd: float = 140.0,
    spend_amp_usd: float = 45.0,
    subsidy_factor: float = 0.90,
    attr_share_base: float = 0.90,
    promo_days: Iterable[int] = (8, 9, 10, 11, 12, 13),
    promo_lift: float = 1.25,
    promo_spend_boost: float = 1.40,
    dow_multipliers: dict[int, float] | None = None,
    noise_std_rel: float = 0.05,
    seed: int = 123,
    missing_tail_days: int = 0,
) -> RawCanonicalTable:
    """
    Generate a clean, deterministic single-month bilateral dataset obeying:
        G_usd(t) = psi_t * (g0_usd + slope_b1 * S_usd(t)) * (1 + eps_t)
        GR_local(t) = G_local(t) / subsidy_factor
        Y_usd(t) = GR_local(t) * attr_share(t) / fx_rate
    so implied FX = GR_local * attr_share / Y_usd == fx_rate exactly.
    """
    rng = np.random.default_rng(seed)
    n_days = calendar.monthrange(year, month)[1]
    promo_set = set(promo_days)
    dow_map = dow_multipliers or {d: 1.0 for d in range(7)}

    rows: list[CanonicalDailyRow] = []
    for day in range(1, n_days + 1):
        d = date(year, month, day)
        is_promo = 1 if day in promo_set else 0

        # Deterministic varied spend so WLS has solid X variance
        wave = np.sin(2.0 * np.pi * (day - 1) / 7.0) + 0.35 * np.cos(day * 0.7)
        spend = max(10.0, spend_mean_usd + spend_amp_usd * wave)
        if is_promo:
            spend *= promo_spend_boost

        psi_t = dow_map[d.weekday()] * (promo_lift if is_promo else 1.0)
        eps = float(rng.normal(0.0, noise_std_rel)) if noise_std_rel > 0.0 else 0.0
        gmv_usd = max(0.0, psi_t * (g0_usd + slope_b1 * spend) * (1.0 + eps))
        gmv_local = gmv_usd * fx_rate
        gr_local = gmv_local / subsidy_factor
        refund_local = gmv_local * 0.04

        # Attribution share increases mildly with spend, staying in [0.55, 0.98]
        attr_share = float(np.clip(attr_share_base + 0.03 * np.tanh((spend - spend_mean_usd) / 50.0), 0.55, 0.98))
        ad_gr_ad = (gr_local * attr_share) / fx_rate

        is_missing_tail = missing_tail_days > 0 and day > (n_days - missing_tail_days)
        rows.append(
            CanonicalDailyRow(
                date=d,
                gmv_local=round(gmv_local, 6),
                gr_local=None if is_missing_tail else round(gr_local, 6),
                refund_local=None if is_missing_tail else round(refund_local, 6),
                spend_ad=round(spend, 6),
                spend_other_ad=0.0,
                ad_gr_ad=None if is_missing_tail else round(ad_gr_ad, 6),
                attr_share=None if is_missing_tail else round(attr_share, 6),
                is_promo=is_promo,
            )
        )

    return RawCanonicalTable(
        store_id=store_id,
        local_currency=local_currency,
        ad_currency=ad_currency,
        rows=rows,
    )


def make_synthetic_l2_history(
    *,
    store_id: str = "Synth_L2_Store",
    local_currency: str = "VND",
    ad_currency: str = "USD",
    fx_rate: float = 26000.0,
    dow_multipliers: dict[int, float] | None = None,
    promo_lift: float = 1.25,
    noise_std_rel: float = 0.04,
    seed: int = 321,
    include_cold_start_aug: bool = True,
    month_local_scale_overrides: dict[tuple[int, int], float] | None = None,
) -> RawCanonicalTable:
    """
    Generate a 5-month dataset (2025-08..2025-11 pure-ops local-only history + 2025-12 bilateral)
    that naturally satisfies L2 eligibility (M_full >= 3 full non-cold-start months, N_promo >= 6).
    """
    rng = np.random.default_rng(seed)
    # Geometric-mean normalized DOW factors
    if dow_multipliers is None:
        raw_dow = {0: 0.92, 1: 0.96, 2: 1.00, 3: 1.02, 4: 1.08, 5: 1.12, 6: 0.91}
        gmean = float(np.exp(np.mean(np.log(list(raw_dow.values())))))
        dow_map = {k: v / gmean for k, v in raw_dow.items()}
    else:
        dow_map = dow_multipliers

    month_scales = month_local_scale_overrides or {}
    pure_ops_months = [
        (2025, 8, {7, 8, 9}, 18_000_000.0),
        (2025, 9, {7, 8, 9, 10}, 24_000_000.0),
        (2025, 10, {8, 9, 10}, 28_000_000.0),
        (2025, 11, {8, 9, 10, 11}, 32_000_000.0),
    ]

    rows: list[CanonicalDailyRow] = []
    for y, m, promo_set, base_gmv_local in pure_ops_months:
        m_scale = month_scales.get((y, m), 1.0)
        n_days = calendar.monthrange(y, m)[1]
        for day in range(1, n_days + 1):
            d = date(y, m, day)
            is_promo = 1 if day in promo_set else 0

            # Mimic real Aug cold-start: 08/01-08/06 zero, 08/07 isolated order, 08/08-08/11 zero
            if include_cold_start_aug and y == 2025 and m == 8:
                if day <= 6 or (8 <= day <= 11):
                    rows.append(
                        CanonicalDailyRow(
                            date=d,
                            gmv_local=0.0,
                            gr_local=0.0,
                            refund_local=0.0,
                            spend_ad=None,
                            spend_other_ad=0.0,
                            ad_gr_ad=None,
                            attr_share=None,
                            is_promo=is_promo,
                        )
                    )
                    continue
                if day == 7:
                    rows.append(
                        CanonicalDailyRow(
                            date=d,
                            gmv_local=49300.0,
                            gr_local=49300.0,
                            refund_local=0.0,
                            spend_ad=None,
                            spend_other_ad=0.0,
                            ad_gr_ad=None,
                            attr_share=None,
                            is_promo=is_promo,
                        )
                    )
                    continue

            eps = float(rng.normal(0.0, noise_std_rel)) if noise_std_rel > 0.0 else 0.0
            psi_t = dow_map[d.weekday()] * (promo_lift if is_promo else 1.0)
            gmv_local = max(1.0, base_gmv_local * m_scale * psi_t * (1.0 + eps))
            rows.append(
                CanonicalDailyRow(
                    date=d,
                    gmv_local=round(gmv_local, 6),
                    gr_local=round(gmv_local / 0.91, 6),
                    refund_local=round(gmv_local * 0.03, 6),
                    spend_ad=None,
                    spend_other_ad=0.0,
                    ad_gr_ad=None,
                    attr_share=None,
                    is_promo=is_promo,
                )
            )

    dec_table = make_synthetic_bilateral_month(
        year=2025,
        month=12,
        store_id=store_id,
        local_currency=local_currency,
        ad_currency=ad_currency,
        fx_rate=fx_rate,
        dow_multipliers=dow_map,
        promo_lift=promo_lift,
        noise_std_rel=noise_std_rel,
        seed=seed + 1,
    )
    rows.extend(dec_table.rows)
    return RawCanonicalTable(
        store_id=store_id,
        local_currency=local_currency,
        ad_currency=ad_currency,
        rows=rows,
    )


def convert_table_currency(
    table: RawCanonicalTable,
    *,
    new_local_currency: str,
    new_fx_rate: float,
    old_fx_rate: float,
) -> RawCanonicalTable:
    """
    Re-express a table's local-currency columns under a new currency and FX rate
    while keeping all USD / ad-currency economic quantities strictly invariant.
    """
    ratio = new_fx_rate / old_fx_rate
    new_rows = [
        CanonicalDailyRow(
            date=r.date,
            gmv_local=r.gmv_local * ratio,
            gr_local=None if r.gr_local is None else r.gr_local * ratio,
            refund_local=None if r.refund_local is None else r.refund_local * ratio,
            spend_ad=r.spend_ad,
            spend_other_ad=r.spend_other_ad,
            ad_gr_ad=r.ad_gr_ad,
            attr_share=r.attr_share,
            is_promo=r.is_promo,
        )
        for r in table.rows
    ]
    return RawCanonicalTable(
        store_id=table.store_id,
        local_currency=new_local_currency,
        ad_currency=table.ad_currency,
        rows=new_rows,
    )


def make_default_policy(
    *,
    store_id: str = "Synth_Store",
    local_currency: str = "VND",
    ad_currency: str = "USD",
    target_fee_ratio: float = 0.10,
    target_gmv_ref: float | None = 50000.0,
    target_gmv_currency: str | None = None,
    monthly_budget_quota: float | None = 4500.0,
    monthly_budget_quota_ratio: float | None = None,
    remaining_approved_cap: float | None = None,
    budget_currency: str | None = None,
    fallback_fx_rate: float | None = None,
    platform_roi_cap: float = 20.0,
    deduct_refund_in_gmv: bool = False,
) -> StorePolicyConfig:
    return StorePolicyConfig(
        store_id=store_id,
        local_currency=local_currency,
        ad_currency=ad_currency,
        target_fee_ratio=target_fee_ratio,
        target_gmv_ref=target_gmv_ref,
        target_gmv_currency=target_gmv_currency or ad_currency,
        monthly_budget_quota=monthly_budget_quota,
        monthly_budget_quota_ratio=monthly_budget_quota_ratio,
        remaining_approved_cap=remaining_approved_cap,
        budget_currency=budget_currency or ad_currency,
        fallback_fx_rate=fallback_fx_rate,
        platform_roi_cap=platform_roi_cap,
        deduct_refund_in_gmv=deduct_refund_in_gmv,
    )


def make_request(
    decision_date: date,
    policy: StorePolicyConfig,
    *,
    promo_multiplier: float | None = None,
    slope_multipliers: dict[str, float] | None = None,
    l0_manual_scenarios: list[L0ScenarioPoint] | None = None,
    l0_reference_daily_spend: float | None = None,
) -> EvaluateRequest:
    return EvaluateRequest(
        decision_date=decision_date,
        policy=policy,
        overrides=ScenarioOverrides(
            promo_multiplier=promo_multiplier,
            slope_multipliers=slope_multipliers,
            l0_manual_scenarios=l0_manual_scenarios,
            l0_reference_daily_spend=l0_reference_daily_spend,
        ),
    )


def get_action_card(snapshot, action_type: str):
    """Retrieve the STOP / THROTTLE / SCALE action card from a DecisionSnapshot."""
    matches = [a for a in snapshot.q3_actions.actions if a.action_type == action_type]
    assert len(matches) == 1, f"Expected exactly 1 {action_type} card, found {len(matches)}"
    return matches[0]


def assert_no_nan_in_payload(obj, path: str = "root") -> None:
    """Recursively verify that no float NaN exists anywhere in a serialized DecisionSnapshot."""
    if isinstance(obj, float):
        assert not np.isnan(obj), f"NaN found at {path}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            assert_no_nan_in_payload(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            assert_no_nan_in_payload(v, f"{path}[{i}]")
