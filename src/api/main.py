"""Thin FastAPI service exposing the SSOT decision engine and backtest pipeline."""

from __future__ import annotations

import calendar
import json
import os
import re
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from openpyxl.utils.exceptions import InvalidFileException

from src.adapters import ExcelCsvAdapter
from src.engine import evaluate, summarize_month_end
from src.evaluation import run_conditional_rolling_backtest
from src.schemas import (
    BacktestReport,
    DecisionSnapshot,
    EvaluateRequest,
    FxCalibrationError,
    InvalidDecisionDateError,
    RawCanonicalTable,
    StorePolicyConfig,
    Tier3SheetForbiddenError,
)

from .schemas import (
    BacktestApiRequest,
    DemoBundleResponse,
    EvaluateApiRequest,
    MonthEndSummaryApiRequest,
    MonthEndSummaryResponse,
    PromoCalendarParseResponse,
    PromoPresetResponse,
    ValidateApiResponse,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = PROJECT_ROOT / "data" / "demo_anonymized"
PROMO_PRESETS_DIR = PROJECT_ROOT / "data" / "promo_presets"

_PRESET_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_DEFAULT_CORS_ORIGINS: list[str] = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:5175",
    "http://127.0.0.1:5175",
]
_EXCEL_EXTENSIONS: frozenset[str] = frozenset({".xlsx", ".xlsm"})
_CSV_EXTENSIONS: frozenset[str] = frozenset({".csv"})
_DEMO_DEFAULT_DECISION_DATE = date(2025, 12, 20)


def _get_cors_origins() -> list[str]:
    origins = list(_DEFAULT_CORS_ORIGINS)
    extra = os.environ.get("CORS_ORIGINS", "")
    for item in extra.split(","):
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned not in origins:
            origins.append(cleaned)
    return origins


def _available_decision_dates(table: RawCanonicalTable) -> list[date]:
    """Return sorted dates with paired spend_ad and at least 1 remaining day in the month (H >= 1)."""
    dates: list[date] = []
    for row in table.rows:
        if row.spend_ad is None:
            continue
        month_total_days = calendar.monthrange(row.date.year, row.date.month)[1]
        if row.date.day < month_total_days:
            dates.append(row.date)
    return sorted(dates)


def _validate_preset_name(preset_name: str) -> str:
    if not _PRESET_NAME_RE.fullmatch(preset_name):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid promo preset name: {preset_name!r}",
        )
    return preset_name


def _resolve_preset_path(preset_name: str) -> Path:
    safe_name = _validate_preset_name(preset_name)
    base_dir = PROMO_PRESETS_DIR.resolve()
    preset_path = (base_dir / f"{safe_name}.csv").resolve()
    if preset_path.parent != base_dir:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid promo preset path: {preset_name!r}",
        )
    if not preset_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Promo preset {safe_name!r} not found",
        )
    return preset_path


def _clean_optional_form(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _error_response(status_code: int, error_code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error_code": error_code, "detail": detail},
    )


app = FastAPI(
    title="Fee Ratio Decision Engine API",
    version="1.7",
    description="Thin stateless API wrapping the SSOT decision engine and leak-free backtest.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Tier3SheetForbiddenError)
async def _handle_tier3_forbidden(
    request: Request, exc: Tier3SheetForbiddenError
) -> JSONResponse:
    return _error_response(422, "TIER3_SHEET_FORBIDDEN", str(exc))


@app.exception_handler(FxCalibrationError)
async def _handle_fx_calibration(
    request: Request, exc: FxCalibrationError
) -> JSONResponse:
    return _error_response(422, "FX_CALIBRATION_FAILED", str(exc))


@app.exception_handler(InvalidDecisionDateError)
async def _handle_invalid_decision_date(
    request: Request, exc: InvalidDecisionDateError
) -> JSONResponse:
    return _error_response(422, "INVALID_DECISION_DATE", str(exc))


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness endpoint reporting active MATH_SPEC version."""
    return {"status": "ok", "spec_version": "1.7"}


@app.get("/demo", response_model=DemoBundleResponse)
def get_demo() -> DemoBundleResponse:
    """Return anonymized demo dataset, policy, default snapshot, backtest, and preset names."""
    table = RawCanonicalTable.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_table.json").read_text(encoding="utf-8")
    )
    policy = StorePolicyConfig.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_policy.json").read_text(encoding="utf-8")
    )
    backtest = BacktestReport.model_validate_json(
        (DEMO_DIR / "backtest_report_2025_12.json").read_text(encoding="utf-8")
    )

    snapshot = evaluate(
        table,
        EvaluateRequest(
            decision_date=_DEMO_DEFAULT_DECISION_DATE,
            policy=policy,
        ),
    )
    snapshot = snapshot.model_copy(
        update={"meta": snapshot.meta.model_copy(update={"is_anonymized_demo": True})}
    )

    promo_presets = (
        sorted(p.stem for p in PROMO_PRESETS_DIR.glob("*.csv") if p.is_file())
        if PROMO_PRESETS_DIR.is_dir()
        else []
    )
    promo_dates_path = DEMO_DIR / "store_alpha_sea_promo_dates.json"
    if promo_dates_path.is_file():
        promo_dates = sorted(
            date.fromisoformat(s)
            for s in json.loads(promo_dates_path.read_text(encoding="utf-8"))
        )
    else:
        promo_dates = sorted(r.date for r in table.rows if r.is_promo == 1)

    return DemoBundleResponse(
        table=table,
        policy=policy,
        default_decision_date=_DEMO_DEFAULT_DECISION_DATE,
        available_decision_dates=_available_decision_dates(table),
        snapshot=snapshot,
        backtest=backtest,
        promo_presets=promo_presets,
        promo_dates=promo_dates,
    )


@app.post("/parse-promo-calendar", response_model=PromoCalendarParseResponse)
async def parse_promo_calendar_endpoint(
    file: UploadFile = File(...),
) -> PromoCalendarParseResponse:
    """Parse an uploaded .csv, .xlsx, or .xlsm exogenous promo calendar."""
    filename = file.filename or ""
    ext = Path(filename).suffix.lower()
    if ext not in _CSV_EXTENSIONS and ext not in _EXCEL_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported promo calendar extension {ext!r}; expected .csv, .xlsx, or .xlsm.",
        )

    tmp_path: Optional[Path] = None
    adapter = ExcelCsvAdapter()
    try:
        raw_bytes = await file.read()
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp_file:
            tmp_file.write(raw_bytes)
            tmp_path = Path(tmp_file.name)

        try:
            promo_cal = adapter.load_promo_calendar(tmp_path)
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile, InvalidFileException) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Failed to parse promo calendar: {exc}",
            ) from exc
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    active_dates = sorted(d for d, flag in promo_cal.items() if flag == 1)
    months_covered = sorted({d.strftime("%Y-%m") for d in promo_cal.keys()})
    return PromoCalendarParseResponse(
        dates=active_dates,
        months_covered=months_covered,
        total_rows_read=len(promo_cal),
    )


@app.get("/promo-presets/{preset_name:path}", response_model=PromoPresetResponse)
def get_promo_preset(preset_name: str) -> PromoPresetResponse:
    """Load an exogenous promo preset calendar CSV by validated stem name."""
    preset_path = _resolve_preset_path(preset_name)
    adapter = ExcelCsvAdapter()
    cal = adapter.load_promo_calendar(preset_path)
    return PromoPresetResponse(preset=preset_name, dates=sorted(cal.keys()))


@app.post("/validate", response_model=ValidateApiResponse)
async def validate_upload(
    file: UploadFile = File(...),
    promo_file: Optional[UploadFile] = File(None),
    promo_preset: Optional[str] = Form(None),
    sheet_name: Optional[str] = Form(None),
    store_id: str = Form("Store_Uploaded"),
    local_currency: str = Form("VND"),
    ad_currency: str = Form("USD"),
    date_format: Optional[str] = Form(None),
) -> ValidateApiResponse | JSONResponse:
    """Validate and normalize an uploaded Excel/CSV daily table with optional promo calendar."""
    filename = file.filename or ""
    ext = Path(filename).suffix.lower()
    if ext not in _EXCEL_EXTENSIONS and ext not in _CSV_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension {ext!r}; expected .xlsx, .xlsm, or .csv.",
        )

    cleaned_sheet = _clean_optional_form(sheet_name)
    cleaned_preset = _clean_optional_form(promo_preset)
    cleaned_date_fmt = _clean_optional_form(date_format)

    has_promo_file = promo_file is not None and bool(promo_file.filename)
    promo_ext = ""
    if has_promo_file and promo_file is not None:
        promo_ext = Path(promo_file.filename or "").suffix.lower()
        if promo_ext not in _CSV_EXTENSIONS and promo_ext not in _EXCEL_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported promo file extension {promo_ext!r}; expected .csv, .xlsx, or .xlsm.",
            )

    preset_path: Optional[Path] = None
    if not has_promo_file and cleaned_preset is not None:
        preset_path = _resolve_preset_path(cleaned_preset)

    temp_paths: list[Path] = []
    adapter = ExcelCsvAdapter()
    promo_cal: Optional[dict[date, int]] = None
    try:
        data_bytes = await file.read()
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp_data:
            tmp_data.write(data_bytes)
            data_tmp_path = Path(tmp_data.name)
            temp_paths.append(data_tmp_path)

        promo_tmp_path: Optional[Path] = None
        if has_promo_file and promo_file is not None:
            promo_bytes = await promo_file.read()
            with tempfile.NamedTemporaryFile(delete=False, suffix=promo_ext) as tmp_promo:
                tmp_promo.write(promo_bytes)
                promo_tmp_path = Path(tmp_promo.name)
                temp_paths.append(promo_tmp_path)

        try:
            if ext in _EXCEL_EXTENSIONS:
                table, audit = adapter.load_excel(
                    data_tmp_path,
                    sheet_name=cleaned_sheet,
                    store_id=store_id,
                    local_currency=local_currency,
                    ad_currency=ad_currency,
                    date_format=cleaned_date_fmt,
                )
            else:
                table, audit = adapter.load_csv(
                    data_tmp_path,
                    store_id=store_id,
                    local_currency=local_currency,
                    ad_currency=ad_currency,
                    date_format=cleaned_date_fmt,
                )

            if promo_tmp_path is not None:
                promo_cal = adapter.load_promo_calendar(promo_tmp_path)
                table = adapter.merge_tables([table], promo_calendar=promo_cal)
            elif preset_path is not None:
                promo_cal = adapter.load_promo_calendar(preset_path)
                table = adapter.merge_tables([table], promo_calendar=promo_cal)
        except (
            Tier3SheetForbiddenError,
            FxCalibrationError,
            InvalidDecisionDateError,
        ):
            raise
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile, InvalidFileException) as exc:
            return _error_response(422, "UPLOAD_VALIDATION_FAILED", str(exc))
    finally:
        for path in temp_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    dates = [r.date for r in table.rows]
    promo_date_set = {r.date for r in table.rows if r.is_promo == 1}
    if promo_cal is not None:
        promo_date_set.update(d for d, flag in promo_cal.items() if flag == 1)
    promo_dates = sorted(promo_date_set)
    return ValidateApiResponse(
        table=table,
        audit=audit,
        date_min=min(dates) if dates else None,
        date_max=max(dates) if dates else None,
        available_decision_dates=_available_decision_dates(table),
        promo_days_count=sum(1 for r in table.rows if r.is_promo == 1),
        promo_dates=promo_dates,
    )


@app.post("/evaluate", response_model=DecisionSnapshot)
def evaluate_endpoint(payload: EvaluateApiRequest) -> DecisionSnapshot:
    """Delegate directly to the SSOT decision engine without recomputing any metric."""
    return evaluate(payload.table, payload.request)


@app.post("/month-end-summary", response_model=MonthEndSummaryResponse)
def month_end_summary_endpoint(
    payload: MonthEndSummaryApiRequest,
) -> MonthEndSummaryResponse:
    """Read-only deterministic settlement summary for the last calendar day of a month (H = 0)."""
    res = summarize_month_end(payload.table, payload.decision_date, payload.policy)
    return MonthEndSummaryResponse(
        store_alias=res.store_alias,
        decision_date=res.decision_date,
        month_total_days=res.month_total_days,
        display_currency=res.display_currency,
        local_currency=res.local_currency,
        obs_spend=res.obs_spend,
        obs_gmv=res.obs_gmv,
        obs_fee_ratio=res.obs_fee_ratio,
        target_fee_ratio=res.target_fee_ratio,
        achieved=res.achieved,
        fee_ratio_gap_pp=res.fee_ratio_gap_pp,
        daily_spend_avg=res.daily_spend_avg,
        monthly_budget_quota=res.monthly_budget_quota,
        target_gmv_ref=res.target_gmv_ref,
        target_gmv_progress=res.target_gmv_progress,
        paired_coverage_days=res.paired_coverage_days,
        obs_total_days=res.obs_total_days,
        obs_plat_roi=res.obs_plat_roi,
        obs_kappa=res.obs_kappa,
        recent_subsidy_factor_s=res.recent_subsidy_factor_s,
        recent_attr_share_a=res.recent_attr_share_a,
        fx_calibration=res.fx_calibration,
    )


@app.post("/backtest", response_model=BacktestReport)
def backtest_endpoint(payload: BacktestApiRequest) -> BacktestReport | JSONResponse:
    """Delegate directly to the leak-free conditional rolling-origin backtest."""
    try:
        return run_conditional_rolling_backtest(
            table=payload.table,
            policy=payload.policy,
            year=payload.year,
            month=payload.month,
            origins=payload.origins,
            overrides=payload.overrides,
        )
    except (
        Tier3SheetForbiddenError,
        FxCalibrationError,
        InvalidDecisionDateError,
    ):
        raise
    except ValueError as exc:
        return _error_response(422, "BACKTEST_VALIDATION_FAILED", str(exc))
