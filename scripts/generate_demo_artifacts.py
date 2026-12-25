"""Deterministic generator for anonymized demo artifacts and offline snapshots.

Usage:
    .venv\\Scripts\\python.exe scripts/generate_demo_artifacts.py --scale-factor <float>

Reads only authorized Tier 1/2 sheets via ``ExcelCsvAdapter``, applies strict
dimension-preserving anonymization (``store_alias="Store_Alpha_SEA"``, scale factor
provided via ``--scale-factor`` or ``DEMO_SCALE_FACTOR`` env var),
and writes all demo artifacts under ``data/demo_anonymized/``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.adapters import ExcelCsvAdapter, anonymize_policy, anonymize_table
from src.engine import evaluate
from src.engine.fx_calibrator import calibrate_fx
from src.engine.preprocess import preprocess
from src.evaluation import run_conditional_rolling_backtest
from src.schemas import EvaluateRequest, RawCanonicalTable, StorePolicyConfig

STORE_ALIAS: str = "Store_Alpha_SEA"
LOCAL_CURRENCY: str = "VND"
AD_CURRENCY: str = "USD"

RAW_EXCEL_SOURCES: tuple[Path, ...] = (
    REPO_ROOT / "源数据" / "8月-11月GMV侧汇总数据.xlsx",
    REPO_ROOT / "源数据" / "月度费比测算表Excel原型_12月历史数据.xlsx",
    REPO_ROOT / "源数据" / "1月历史数据_部分.xlsx",
)
RAW_PROMO_CALENDAR: Path = REPO_ROOT / "源数据" / "大促日历.csv"

OUTPUT_DIR: Path = REPO_ROOT / "data" / "demo_anonymized"

CANONICAL_CSV_HEADERS: tuple[str, ...] = (
    "date",
    "gmv_local",
    "gr_local",
    "refund_local",
    "spend_ad",
    "spend_other_ad",
    "ad_gr_ad",
    "attr_share",
    "is_promo",
)

BACKTEST_YEAR: int = 2025
BACKTEST_MONTH: int = 12
BACKTEST_ORIGINS: list[int] = [7, 10, 14, 18, 21, 25]

SNAPSHOT_DATES: list[str] = [
    "2025-12-07",
    "2025-12-10",
    "2025-12-14",
    "2025-12-18",
    "2025-12-20",
    "2025-12-21",
    "2025-12-25",
    "2025-12-28",
]
SNAPSHOT_RHOS: list[float] = [0.08, 0.10, 0.12]


def _fmt_opt_float(val: float | None) -> str:
    """Format optional float losslessly so exact invariants (e.g. gr >= gmv) hold."""
    return "" if val is None else repr(float(val))


def _write_canonical_csv(table: RawCanonicalTable, out_path: Path) -> None:
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(CANONICAL_CSV_HEADERS)
        for row in table.rows:
            writer.writerow(
                [
                    row.date.isoformat(),
                    repr(float(row.gmv_local)),
                    _fmt_opt_float(row.gr_local),
                    _fmt_opt_float(row.refund_local),
                    _fmt_opt_float(row.spend_ad),
                    repr(float(row.spend_other_ad)),
                    _fmt_opt_float(row.ad_gr_ad),
                    _fmt_opt_float(row.attr_share),
                    str(row.is_promo),
                ]
            )


def _write_json_strict(payload: object, out_path: Path) -> None:
    text = json.dumps(payload, allow_nan=False, indent=2, ensure_ascii=False)
    out_path.write_text(text + "\n", encoding="utf-8", newline="\n")


def _fmt_metric(val: float | None) -> str:
    return "N/A" if val is None else f"{val:.4f}"


def _resolve_scale_factor(cli_value: float | None) -> float:
    raw: float | str | None = cli_value
    if raw is None:
        env_val = os.environ.get("DEMO_SCALE_FACTOR", "").strip()
        if not env_val:
            raise SystemExit(
                "Missing scale factor: pass --scale-factor or set DEMO_SCALE_FACTOR env var."
            )
        raw = env_val
    try:
        factor = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid scale factor: must be a positive finite number.") from exc
    if not math.isfinite(factor) or factor <= 0.0:
        raise ValueError("Invalid scale factor: must be finite and > 0.")
    return factor


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate anonymized demo artifacts and offline snapshots."
    )
    parser.add_argument(
        "--scale-factor",
        type=float,
        default=None,
        help="Positive finite scaling factor (falls back to DEMO_SCALE_FACTOR env var).",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = _parse_args()
    scale_factor = _resolve_scale_factor(args.scale_factor)
    adapter = ExcelCsvAdapter()

    loaded_tables: list[RawCanonicalTable] = []
    for source_path in RAW_EXCEL_SOURCES:
        table, audit = adapter.load_excel(
            file_path=source_path,
            store_id="RAW_INGEST_TEMP",
            local_currency=LOCAL_CURRENCY,
            ad_currency=AD_CURRENCY,
        )
        if audit.skipped_tier3_sheets:
            print(
                f"[ingest] {source_path.name}: {audit.rows_loaded} rows "
                f"(skipped Tier 3 sheets: {audit.skipped_tier3_sheets})"
            )
        else:
            print(f"[ingest] {source_path.name}: {audit.rows_loaded} rows")
        loaded_tables.append(table)

    promo_calendar = adapter.load_promo_calendar(RAW_PROMO_CALENDAR)
    merged_raw = adapter.merge_tables(loaded_tables, promo_calendar=promo_calendar)

    # Strict dimension-preserving anonymization
    anon_table = anonymize_table(
        merged_raw,
        scale_factor=scale_factor,
        store_alias=STORE_ALIAS,
    )

    # Keep target_gmv_ref=None before anonymization to prevent scale-factor inversion
    base_policy_ref = StorePolicyConfig(
        store_id="RAW_POLICY_TEMP",
        local_currency=LOCAL_CURRENCY,
        ad_currency=AD_CURRENCY,
        target_fee_ratio=0.10,
        target_gmv_ref=None,
        target_gmv_currency=AD_CURRENCY,
        monthly_budget_quota=None,
        monthly_budget_quota_ratio=None,
        remaining_approved_cap=None,
        platform_roi_cap=20.0,
        deduct_refund_in_gmv=False,
    )
    anon_policy = anonymize_policy(
        base_policy_ref,
        scale_factor=scale_factor,
        store_alias=STORE_ALIAS,
    )

    # Compute a post-anonymization rounded display reference from Dec 2025 anonymized GMV
    prep_dec = preprocess(anon_table, date(BACKTEST_YEAR, BACKTEST_MONTH, 30), anon_policy)
    dec_fx_rate = calibrate_fx(prep_dec, anon_policy).fx_meta.rate_local_per_ad
    dec_anon_gmv_usd = (
        sum(
            row.gmv_local
            for row in anon_table.rows
            if row.date.year == BACKTEST_YEAR and row.date.month == BACKTEST_MONTH
        )
        / dec_fx_rate
    )
    rounded_target_gmv_ref = max(1000.0, round(dec_anon_gmv_usd * 1.08 / 1000.0) * 1000.0)
    anon_policy = anon_policy.model_copy(
        update={
            "target_gmv_ref": rounded_target_gmv_ref,
            "target_gmv_currency": AD_CURRENCY,
        }
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    gitkeep_path = OUTPUT_DIR / ".gitkeep"
    if gitkeep_path.exists():
        gitkeep_path.unlink()

    # 1. Anonymized daily CSV
    daily_csv_path = OUTPUT_DIR / "store_alpha_sea_daily.csv"
    _write_canonical_csv(anon_table, daily_csv_path)

    # 2. Anonymized RawCanonicalTable JSON
    table_json_path = OUTPUT_DIR / "store_alpha_sea_table.json"
    _write_json_strict(anon_table.model_dump(mode="json"), table_json_path)

    # 3. Anonymized StorePolicyConfig JSON
    policy_json_path = OUTPUT_DIR / "store_alpha_sea_policy.json"
    _write_json_strict(anon_policy.model_dump(mode="json"), policy_json_path)

    # 3b. Active exogenous promo calendar dates (public dates only, zero money/PII)
    promo_dates_list = sorted(d.isoformat() for d, flag in promo_calendar.items() if flag == 1)
    promo_dates_json_path = OUTPUT_DIR / "store_alpha_sea_promo_dates.json"
    _write_json_strict(promo_dates_list, promo_dates_json_path)

    # 4. Leak-free conditional rolling backtest (Dec 2025)
    bt_report = run_conditional_rolling_backtest(
        anon_table,
        anon_policy,
        year=BACKTEST_YEAR,
        month=BACKTEST_MONTH,
        origins=BACKTEST_ORIGINS,
    ).model_copy(update={"is_anonymized_demo": True})

    bt_json_path = OUTPUT_DIR / "backtest_report_2025_12.json"
    _write_json_strict(bt_report.model_dump(mode="json"), bt_json_path)

    # 5. Offline DecisionSnapshots across (decision_date, target_fee_ratio) grid
    snapshots_payload: dict[str, dict[str, object]] = {}
    for date_str in SNAPSHOT_DATES:
        decision_dt = date.fromisoformat(date_str)
        for rho in SNAPSHOT_RHOS:
            policy_for_rho = anon_policy.model_copy(update={"target_fee_ratio": rho})
            snap = evaluate(
                anon_table,
                EvaluateRequest(decision_date=decision_dt, policy=policy_for_rho),
            )
            snap = snap.model_copy(
                update={
                    "meta": snap.meta.model_copy(
                        update={
                            "is_anonymized_demo": True,
                            "store_alias": STORE_ALIAS,
                        }
                    )
                }
            )
            key = f"{date_str}|rho={rho:.2f}"
            snapshots_payload[key] = snap.model_dump(mode="json")

    snapshots_json_path = OUTPUT_DIR / "offline_snapshots.json"
    _write_json_strict(snapshots_payload, snapshots_json_path)

    # Concise summary (anonymized metadata & dimensionless metrics only)
    print("\n=== Generated Demo Artifacts ===")
    print(f"Store alias       : {STORE_ALIAS} (anonymized, scale factor redacted)")
    print(
        f"Daily rows        : {len(anon_table.rows)} "
        f"({anon_table.rows[0].date} .. {anon_table.rows[-1].date})"
    )
    print(f"Offline snapshots : {len(snapshots_payload)}")
    print(f"Files written     : {OUTPUT_DIR}")
    for p in sorted(OUTPUT_DIR.iterdir()):
        print(f"  - {p.name} ({p.stat().st_size:,} bytes)")

    print("\n=== Conditional Rolling Backtest (2025-12) ===")
    print(f"All origins       : {bt_report.origins}")
    print(f"L0 trigger origins: {bt_report.l0_trigger_origins}")
    print(f"Non-L0 evaluated  : {bt_report.evaluated_non_l0_origins}")
    for model_key in ("baseline0", "baseline1", "proposed"):
        m = bt_report.summary[model_key]
        print(
            f"  {model_key:<10}: n={m.n_origins}, "
            f"MAE={_fmt_metric(m.mae_pp)} pp, RMSE={_fmt_metric(m.rmse_pp)} pp"
        )

    print("\n=== Per-Origin Details ===")
    for r in bt_report.origin_results:
        status = f"L0({r.l0_reason})" if r.is_l0_trigger else r.capability_tier
        print(
            f"  tau={r.tau_day:02d} ({r.decision_date}) [{status}] | "
            f"actual={r.actual_fee_ratio} | "
            f"b0_err={_fmt_metric(r.b0_abs_error_pp)} pp | "
            f"b1_err={_fmt_metric(r.b1_abs_error_pp)} pp | "
            f"prop_err={_fmt_metric(r.proposed_abs_error_pp)} pp"
        )


if __name__ == "__main__":
    main()
