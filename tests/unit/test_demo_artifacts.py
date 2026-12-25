"""White-box verification tests for anonymized demo artifacts and promo presets."""

from __future__ import annotations

import csv
import json
import math
from datetime import date
from pathlib import Path

from src.adapters import ExcelCsvAdapter
from src.schemas import (
    BacktestReport,
    DecisionSnapshot,
    RawCanonicalTable,
    StorePolicyConfig,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEMO_DIR = REPO_ROOT / "data" / "demo_anonymized"
PRESETS_DIR = REPO_ROOT / "data" / "promo_presets"

EXPECTED_DEMO_FILES = (
    "store_alpha_sea_daily.csv",
    "store_alpha_sea_table.json",
    "store_alpha_sea_policy.json",
    "backtest_report_2025_12.json",
    "offline_snapshots.json",
)

EXPECTED_PRESET_FILES = (
    "vn_sea_promo_preset.csv",
    "th_sea_promo_preset.csv",
    "id_sea_promo_preset.csv",
    "us_promo_preset.csv",
)

EXPECTED_SNAPSHOT_DATES = (
    "2025-12-07",
    "2025-12-10",
    "2025-12-14",
    "2025-12-18",
    "2025-12-20",
    "2025-12-21",
    "2025-12-25",
    "2025-12-28",
)
EXPECTED_SNAPSHOT_RHOS = (0.08, 0.10, 0.12)
EXPECTED_CANONICAL_HEADERS = [
    "date",
    "gmv_local",
    "gr_local",
    "refund_local",
    "spend_ad",
    "spend_other_ad",
    "ad_gr_ad",
    "attr_share",
    "is_promo",
]
EXPECTED_STORE_ALIAS = "Store_Alpha_SEA"
DEC_RAW_WORKBOOK = REPO_ROOT / "源数据" / "月度费比测算表Excel原型_12月历史数据.xlsx"


def _strict_json_loads(path: Path) -> object:
    def _reject_constant(token: str) -> None:
        raise AssertionError(f"Non-standard JSON constant {token!r} found in {path}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constant)


def test_demo_artifacts_exist_and_gitkeep_removed() -> None:
    assert not (DEMO_DIR / ".gitkeep").exists()
    for name in EXPECTED_DEMO_FILES:
        file_path = DEMO_DIR / name
        assert file_path.is_file(), f"Missing demo artifact: {file_path}"
        assert file_path.stat().st_size > 0, f"Empty demo artifact: {file_path}"


def test_store_alpha_sea_table_and_policy_schemas() -> None:
    table = RawCanonicalTable.model_validate(_strict_json_loads(DEMO_DIR / "store_alpha_sea_table.json"))
    assert table.store_id == EXPECTED_STORE_ALIAS
    assert table.local_currency == "VND"
    assert table.ad_currency == "USD"
    assert len(table.rows) == 164
    dates = [row.date for row in table.rows]
    assert len(dates) == len(set(dates))
    assert dates == sorted(dates)
    assert dates[0] == date(2025, 8, 1)
    assert dates[-1] == date(2026, 1, 11)

    policy = StorePolicyConfig.model_validate(
        _strict_json_loads(DEMO_DIR / "store_alpha_sea_policy.json")
    )
    assert policy.store_id == EXPECTED_STORE_ALIAS
    assert policy.local_currency == "VND"
    assert policy.ad_currency == "USD"
    assert policy.target_fee_ratio == 0.10
    assert policy.monthly_budget_quota is None
    assert policy.monthly_budget_quota_ratio is None
    assert policy.remaining_approved_cap is None
    assert policy.target_gmv_ref is not None and policy.target_gmv_ref > 0
    assert policy.target_gmv_currency == "USD"
    assert policy.platform_roi_cap == 20.0
    assert policy.deduct_refund_in_gmv is False


def test_backtest_report_2025_12_schema_and_metrics() -> None:
    report = BacktestReport.model_validate(
        _strict_json_loads(DEMO_DIR / "backtest_report_2025_12.json")
    )
    assert report.is_anonymized_demo is True
    assert report.store_id == EXPECTED_STORE_ALIAS
    assert report.year == 2025
    assert report.month == 12
    assert report.origins == [7, 10, 14, 18, 21, 25]

    expected_n = len(report.evaluated_non_l0_origins)
    assert set(report.summary.keys()) == {"baseline0", "baseline1", "proposed"}
    for model_key, summary in report.summary.items():
        assert summary.n_origins == expected_n, f"n_origins mismatch for {model_key}"
        if expected_n > 0:
            assert summary.mae_pp is not None and math.isfinite(summary.mae_pp)
            assert summary.rmse_pp is not None and math.isfinite(summary.rmse_pp)


def test_offline_snapshots_strict_json_and_schema() -> None:
    raw_obj = _strict_json_loads(DEMO_DIR / "offline_snapshots.json")
    assert isinstance(raw_obj, dict)
    expected_keys = {
        f"{d}|rho={rho:.2f}"
        for d in EXPECTED_SNAPSHOT_DATES
        for rho in EXPECTED_SNAPSHOT_RHOS
    }
    assert set(raw_obj.keys()) == expected_keys
    assert len(raw_obj) == 24

    for key, payload in raw_obj.items():
        snap = DecisionSnapshot.model_validate(payload)
        assert snap.meta.is_anonymized_demo is True, f"Flag missing for {key}"
        assert snap.meta.store_alias == EXPECTED_STORE_ALIAS


def test_daily_csv_row_count_headers_and_privacy() -> None:
    csv_path = DEMO_DIR / "store_alpha_sea_daily.csv"
    csv_text = csv_path.read_text(encoding="utf-8")
    table_text = (DEMO_DIR / "store_alpha_sea_table.json").read_text(encoding="utf-8")

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == EXPECTED_CANONICAL_HEADERS
    data_rows = rows[1:]
    assert len(data_rows) == 164

    anon_by_date = {r[0]: r for r in data_rows}

    # Dynamically verify zero leakage of raw Dec 2025 values without hardcoding any secret factor
    if DEC_RAW_WORKBOOK.exists():
        raw_dec, _ = ExcelCsvAdapter().load_excel(
            DEC_RAW_WORKBOOK,
            store_id="RAW_AUDIT_TEMP",
            local_currency="VND",
            ad_currency="USD",
        )
        raw_by_date = {row.date.isoformat(): row for row in raw_dec.rows}

        for check_date in ("2025-12-01", "2025-12-02"):
            raw_row = raw_by_date[check_date]
            raw_gmv_str = str(int(raw_row.gmv_local)) if raw_row.gmv_local.is_integer() else str(raw_row.gmv_local)
            assert raw_gmv_str not in csv_text, f"Raw GMV leaked for {check_date}"
            assert raw_gmv_str not in table_text, f"Raw GMV leaked in JSON for {check_date}"
            if raw_row.spend_ad is not None and raw_row.spend_ad > 0:
                raw_spend_str = f"{raw_row.spend_ad:.2f}"
                assert raw_spend_str not in csv_text, f"Raw spend leaked for {check_date}"
                assert raw_spend_str not in table_text, f"Raw spend leaked in JSON for {check_date}"

        # Derive scaling factor dynamically from the first positive row and assert constant c != 1.0
        derived_scale: float | None = None
        for date_str, raw_row in raw_by_date.items():
            anon_row = anon_by_date[date_str]
            if raw_row.gmv_local > 0:
                ratio = float(anon_row[1]) / raw_row.gmv_local
                if derived_scale is None:
                    derived_scale = ratio
                    assert derived_scale > 0.0
                    assert not math.isclose(derived_scale, 1.0, rel_tol=1e-6, abs_tol=1e-6)
                else:
                    assert math.isclose(ratio, derived_scale, rel_tol=1e-9, abs_tol=1e-9)
            elif raw_row.gmv_local == 0:
                assert float(anon_row[1]) == 0.0

            if raw_row.spend_ad is not None:
                if raw_row.spend_ad > 0:
                    assert derived_scale is not None
                    assert math.isclose(
                        float(anon_row[4]) / raw_row.spend_ad,
                        derived_scale,
                        rel_tol=1e-9,
                        abs_tol=1e-9,
                    )
                else:
                    assert float(anon_row[4]) == 0.0

        assert derived_scale is not None


def test_promo_presets_exist_and_parse_cleanly() -> None:
    assert not (PRESETS_DIR / ".gitkeep").exists()
    adapter = ExcelCsvAdapter()
    for name in EXPECTED_PRESET_FILES:
        preset_path = PRESETS_DIR / name
        assert preset_path.is_file(), f"Missing promo preset: {preset_path}"
        promo_map = adapter.load_promo_calendar(preset_path)
        assert len(promo_map) > 0, f"Empty promo calendar: {preset_path}"
        assert all(isinstance(k, date) for k in promo_map.keys())
        assert all(v == 1 for v in promo_map.values()), f"Expected all promo=1 in {preset_path}"
