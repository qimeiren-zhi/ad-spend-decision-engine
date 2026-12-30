"""Clean-room Excel/CSV adapter enforcing strict Tier 3 sheet isolation."""

from __future__ import annotations

import csv
import io
import math
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Optional

import openpyxl

from src.schemas import (
    CanonicalDailyRow,
    IngestAudit,
    RawCanonicalTable,
    Tier3SheetForbiddenError,
)

TIER3_FORBIDDEN_SHEETS: frozenset[str] = frozenset(
    {"计算宽表", "输入 基础设置", "输出", "附录公司统计原表"}
)

_DOCUMENTATION_SHEETS: frozenset[str] = frozenset({"数据字典", "口径说明"})
_PREFERRED_SHEETS: tuple[str, ...] = ("数据源", "数据集日表")

_OPTIONAL_CANONICAL_COLUMNS: tuple[str, ...] = (
    "gr_local",
    "refund_local",
    "spend_ad",
    "spend_other_ad",
    "ad_gr_ad",
    "attr_share",
    "is_promo",
)

_MISSING_TOKENS: frozenset[str] = frozenset(
    {"", "-", "n/a", "na", "null", "none", "nan"}
)

_EXCEL_ERROR_TOKENS: frozenset[str] = frozenset(
    {"#div/0!", "#value!", "#n/a", "#ref!", "#name?", "#num!", "#null!"}
)

_CURRENCY_SYMBOL_RE = re.compile(
    r"(?:us\$|s\$|rp|rm|[\$₫฿₱¥￥€£])",
    re.IGNORECASE,
)

_EXACT_HEADER_MAP: dict[str, str] = {
    "日期": "date",
    "date": "date",
    "经营日数据.单日gmv (vnd)": "gmv_local",
    "单日gmv": "gmv_local",
    "gmv": "gmv_local",
    "gmv_local": "gmv_local",
    "经营日数据.refunds (vnd)": "refund_local",
    "refund": "refund_local",
    "refunds": "refund_local",
    "refund_local": "refund_local",
    "经营日数据.gross revenue (vnd)": "gr_local",
    "gross revenue": "gr_local",
    "gr_local": "gr_local",
    "gmvmax.单日广告支出 (usd)": "spend_ad",
    "spend_ad": "spend_ad",
    "spend": "spend_ad",
    "广告支出": "spend_ad",
    "单日广告支出": "spend_ad",
    "spend_other_ad": "spend_other_ad",
    "aatm": "spend_other_ad",
    "gmvmax.gross revenue (usd)": "ad_gr_ad",
    "ad_gr_ad": "ad_gr_ad",
    "gmvmax.归因于gmvmax的gross revenue占比": "attr_share",
    "attr_share": "attr_share",
    "归因占比": "attr_share",
    "is_promo": "is_promo",
}

_DATE_SLASH_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")


def _normalize_spaces(raw: str) -> str:
    """Replace full-width spaces (\\u3000) and NBSP (\\xa0) with ASCII space and strip."""
    return raw.replace("\u3000", " ").replace("\xa0", " ").strip()


def _normalize_header(raw: object) -> str:
    if raw is None:
        return ""
    return re.sub(r"\s+", " ", _normalize_spaces(str(raw))).lower()


def _fallback_match_field(norm_header: str) -> str | None:
    if norm_header in ("日期", "date"):
        return "date"
    if (
        ("单日gmv" in norm_header or "gmv" in norm_header)
        and "gmvmax" not in norm_header
        and "gross revenue" not in norm_header
        and "refund" not in norm_header
    ):
        return "gmv_local"
    if "refund" in norm_header and "gmvmax" not in norm_header:
        return "refund_local"
    if "gross revenue" in norm_header and "gmvmax" not in norm_header:
        return "gr_local"
    if (
        ("广告支出" in norm_header or "spend" in norm_header)
        and "other" not in norm_header
        and "aatm" not in norm_header
    ):
        return "spend_ad"
    if "spend_other_ad" in norm_header or "aatm" in norm_header:
        return "spend_other_ad"
    if "gmvmax" in norm_header and "gross revenue" in norm_header:
        return "ad_gr_ad"
    if "归因" in norm_header or "attr_share" in norm_header:
        return "attr_share"
    if "is_promo" in norm_header:
        return "is_promo"
    return None


def _build_column_map(header_row: tuple[Any, ...]) -> dict[str, int]:
    """Map canonical field names to 0-based column indices from a header row."""
    col_map: dict[str, int] = {}
    unmatched: list[tuple[int, str]] = []

    # Pass 1: exact normalized header matches
    for idx, cell in enumerate(header_row):
        norm = _normalize_header(cell)
        if not norm:
            continue
        field = _EXACT_HEADER_MAP.get(norm)
        if field is not None and field not in col_map:
            col_map[field] = idx
        elif field is None:
            unmatched.append((idx, norm))

    # Pass 2: safe fallback matching (avoids confusing gmvmax columns with local GMV/GR)
    for idx, norm in unmatched:
        field = _fallback_match_field(norm)
        if field is not None and field not in col_map:
            col_map[field] = idx

    return col_map


def _is_excel_error(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return _normalize_spaces(value).lower() in _EXCEL_ERROR_TOKENS


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return _normalize_spaces(value).lower() in _MISSING_TOKENS
    if isinstance(value, float) and math.isnan(value):
        return True
    return False


def _is_blank_row(row: tuple[Any, ...]) -> bool:
    return all(
        cell is None or (isinstance(cell, str) and _normalize_spaces(cell) == "")
        for cell in row
    )


def _parse_date(value: object, date_format: Optional[str] = None) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = _normalize_spaces(value)
        if date_format is not None:
            try:
                return datetime.strptime(text, date_format).date()
            except ValueError as exc:
                raise ValueError(
                    f"Cannot parse date value {value!r} with explicit date_format {date_format!r}"
                ) from exc
        if "T" in text:
            text = text.split("T", 1)[0]
        elif " " in text:
            text = text.split(" ", 1)[0]
        try:
            return date.fromisoformat(text)
        except ValueError:
            m = _DATE_SLASH_RE.match(text)
            if m:
                year, month, day = (int(g) for g in m.groups())
                return date(year, month, day)
    raise ValueError(f"Cannot parse date value: {value!r}")


def _strip_currency_and_formatting(text: str) -> str:
    """Strip currency symbols/prefixes/suffixes, commas, and spaces while preserving leading '-'."""
    cleaned = _normalize_spaces(text)
    cleaned = _CURRENCY_SYMBOL_RE.sub("", cleaned)
    cleaned = cleaned.replace(",", "")
    cleaned = re.sub(r"\s+", "", cleaned)
    return cleaned


def _parse_float(value: object, field_name: str) -> float | None:
    if _is_missing(value) or _is_excel_error(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"Invalid boolean value for numeric field {field_name}: {value!r}")
    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        cleaned = _strip_currency_and_formatting(value)
        if cleaned.lower() in _MISSING_TOKENS:
            return None
        num = float(cleaned)
    else:
        raise ValueError(f"Cannot parse numeric field {field_name}: {value!r}")
    if not math.isfinite(num):
        raise ValueError(f"Non-finite value for field {field_name}: {value!r}")
    return num


def _parse_attr_share(value: object) -> float | None:
    if _is_missing(value) or _is_excel_error(value):
        return None
    if isinstance(value, str):
        text = _normalize_spaces(value)
        if text.endswith("%"):
            pct = _parse_float(text[:-1], "attr_share")
            return None if pct is None else pct / 100.0
    return _parse_float(value, "attr_share")


def _parse_is_promo(value: object) -> int:
    if _is_missing(value) or _is_excel_error(value):
        return 0
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        if value in (0, 0.0):
            return 0
        if value in (1, 1.0):
            return 1
        raise ValueError(f"is_promo must be 0 or 1, got {value!r}")
    if isinstance(value, str):
        norm = _normalize_spaces(value).lower()
        if norm in ("1", "true", "yes", "promo", "大促"):
            return 1
        if norm in ("0", "false", "no", "normal", "日常", "非大促"):
            return 0
    raise ValueError(f"Cannot parse is_promo value: {value!r}")


def _cell_at(row: tuple[Any, ...], idx: int | None) -> Any:
    if idx is None or idx >= len(row):
        return None
    return row[idx]


def _select_authorized_sheet(sheetnames: list[str]) -> str:
    for preferred in _PREFERRED_SHEETS:
        for name in sheetnames:
            norm = _normalize_spaces(name)
            if norm == preferred and norm not in TIER3_FORBIDDEN_SHEETS:
                return name
    for name in sheetnames:
        stripped = _normalize_spaces(name)
        if stripped not in TIER3_FORBIDDEN_SHEETS and stripped not in _DOCUMENTATION_SHEETS:
            return name
    raise ValueError(
        f"No authorized Tier 1/2 sheet found in workbook sheets: {sheetnames!r}"
    )


def _decode_csv_bytes(raw_bytes: bytes) -> str:
    """Decode CSV strictly as utf-8-sig first, falling back to gbk only on UnicodeDecodeError."""
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw_bytes.decode("gbk")


def _parse_canonical_rows(
    header_row: tuple[Any, ...],
    row_iter: Iterable[tuple[Any, ...]],
    source_label: str,
    date_format: Optional[str] = None,
    start_row_num: int = 2,
) -> tuple[list[CanonicalDailyRow], list[str]]:
    """Shared header-mapping and F14-F16 row parsing for Excel and CSV tables."""
    col_map = _build_column_map(header_row)
    if "date" not in col_map:
        raise ValueError(
            f"Required 'date' column not found in {source_label} headers: {header_row!r}"
        )
    if "gmv_local" not in col_map:
        raise ValueError(
            f"Required 'gmv_local' column not found in {source_label} headers: {header_row!r}"
        )

    missing_optional_columns = [
        col for col in _OPTIONAL_CANONICAL_COLUMNS if col not in col_map
    ]

    rows: list[CanonicalDailyRow] = []
    for row_num, raw_row in enumerate(row_iter, start=start_row_num):
        if _is_blank_row(raw_row):
            continue

        raw_date = _cell_at(raw_row, col_map["date"])
        if _is_excel_error(raw_date):
            raise ValueError(
                f"Row {row_num} column 'date' contains Excel error token {raw_date!r} "
                f"in {source_label}"
            )
        if _is_missing(raw_date):
            if all(_is_missing(_cell_at(raw_row, idx)) for idx in col_map.values()):
                continue
            raise ValueError(
                f"Row {row_num} column 'date' is missing on non-blank row in {source_label}: {raw_row!r}"
            )

        try:
            parsed_date = _parse_date(raw_date, date_format=date_format)
        except ValueError as exc:
            raise ValueError(
                f"Row {row_num} column 'date' invalid in {source_label}: {exc}"
            ) from exc

        raw_gmv = _cell_at(raw_row, col_map["gmv_local"])
        if _is_excel_error(raw_gmv):
            raise ValueError(
                f"Row {row_num} column 'gmv_local' contains Excel error token {raw_gmv!r} "
                f"on {parsed_date} in {source_label}"
            )
        gmv_local = _parse_float(raw_gmv, "gmv_local")
        if gmv_local is None:
            raise ValueError(
                f"Row {row_num} column 'gmv_local' missing required value on {parsed_date} "
                f"in {source_label}"
            )

        spend_other_raw = _parse_float(
            _cell_at(raw_row, col_map.get("spend_other_ad")), "spend_other_ad"
        )
        row_obj = CanonicalDailyRow(
            date=parsed_date,
            gmv_local=gmv_local,
            gr_local=_parse_float(_cell_at(raw_row, col_map.get("gr_local")), "gr_local"),
            refund_local=_parse_float(
                _cell_at(raw_row, col_map.get("refund_local")), "refund_local"
            ),
            spend_ad=_parse_float(_cell_at(raw_row, col_map.get("spend_ad")), "spend_ad"),
            spend_other_ad=0.0 if spend_other_raw is None else spend_other_raw,
            ad_gr_ad=_parse_float(_cell_at(raw_row, col_map.get("ad_gr_ad")), "ad_gr_ad"),
            attr_share=_parse_attr_share(_cell_at(raw_row, col_map.get("attr_share"))),
            is_promo=_parse_is_promo(_cell_at(raw_row, col_map.get("is_promo"))),
        )
        rows.append(row_obj)

    return rows, missing_optional_columns


class ExcelCsvAdapter:
    """Adapter for authorized Excel daily tables and CSV promo calendars."""

    def load(
        self,
        file_path: str | Path,
        sheet_name: str | None = None,
        store_id: str = "Store_Raw",
        local_currency: str = "VND",
        ad_currency: str = "USD",
        date_format: Optional[str] = None,
    ) -> tuple[RawCanonicalTable, IngestAudit]:
        """Protocol entrypoint delegating to :meth:`load_excel`."""
        return self.load_excel(
            file_path=file_path,
            sheet_name=sheet_name,
            store_id=store_id,
            local_currency=local_currency,
            ad_currency=ad_currency,
            date_format=date_format,
        )

    def load_excel(
        self,
        file_path: str | Path,
        sheet_name: str | None = None,
        store_id: str = "Store_Raw",
        local_currency: str = "VND",
        ad_currency: str = "USD",
        date_format: Optional[str] = None,
    ) -> tuple[RawCanonicalTable, IngestAudit]:
        """Load an authorized Tier 1/2 Excel sheet into a tau-free ``RawCanonicalTable``.

        Raises ``Tier3SheetForbiddenError`` BEFORE opening or reading any cell if
        ``sheet_name`` targets a forbidden Tier 3 sheet.
        """
        if sheet_name is not None and _normalize_spaces(sheet_name) in TIER3_FORBIDDEN_SHEETS:
            raise Tier3SheetForbiddenError(
                f"Access to Tier 3 forbidden sheet {sheet_name!r} is strictly prohibited."
            )

        path = Path(file_path)
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            skipped_tier3_sheets = [
                name for name in wb.sheetnames if _normalize_spaces(name) in TIER3_FORBIDDEN_SHEETS
            ]

            if sheet_name is None:
                target_name = _select_authorized_sheet(list(wb.sheetnames))
            else:
                if sheet_name not in wb.sheetnames:
                    raise ValueError(
                        f"Sheet {sheet_name!r} not found in {path}. "
                        f"Available sheets: {wb.sheetnames!r}"
                    )
                target_name = sheet_name

            if _normalize_spaces(target_name) in TIER3_FORBIDDEN_SHEETS:
                raise Tier3SheetForbiddenError(
                    f"Access to Tier 3 forbidden sheet {target_name!r} is strictly prohibited."
                )

            ws = wb[target_name]
            row_iter = ws.iter_rows(values_only=True)
            header_row = next(row_iter, None)
            if header_row is None:
                raise ValueError(f"Sheet {target_name!r} in {path} is empty.")

            rows, missing_optional_columns = _parse_canonical_rows(
                header_row=header_row,
                row_iter=row_iter,
                source_label=f"sheet {target_name!r} in {path}",
                date_format=date_format,
                start_row_num=2,
            )
        finally:
            wb.close()

        rows.sort(key=lambda r: r.date)
        table = RawCanonicalTable(
            store_id=store_id,
            local_currency=local_currency,
            ad_currency=ad_currency,
            rows=rows,
        )
        audit = IngestAudit(
            source_files=[str(file_path)],
            rows_loaded=len(rows),
            skipped_tier3_sheets=skipped_tier3_sheets,
            missing_optional_columns=missing_optional_columns,
        )
        return table, audit

    def load_csv(
        self,
        file_path: str | Path,
        store_id: str = "Store_Raw",
        local_currency: str = "VND",
        ad_currency: str = "USD",
        date_format: Optional[str] = None,
    ) -> tuple[RawCanonicalTable, IngestAudit]:
        """Load a CSV daily table using the same header-mapping and F14-F16 rules as Excel.

        Decodes strictly with ``utf-8-sig`` first and falls back to ``gbk`` only on
        ``UnicodeDecodeError``.
        """
        path = Path(file_path)
        text = _decode_csv_bytes(path.read_bytes())
        reader = csv.reader(io.StringIO(text))
        first_row = next(reader, None)
        if first_row is None:
            raise ValueError(f"CSV file {path} is empty.")

        rows, missing_optional_columns = _parse_canonical_rows(
            header_row=tuple(first_row),
            row_iter=(tuple(r) for r in reader),
            source_label=str(path),
            date_format=date_format,
            start_row_num=2,
        )
        rows.sort(key=lambda r: r.date)
        table = RawCanonicalTable(
            store_id=store_id,
            local_currency=local_currency,
            ad_currency=ad_currency,
            rows=rows,
        )
        audit = IngestAudit(
            source_files=[str(file_path)],
            rows_loaded=len(rows),
            skipped_tier3_sheets=[],
            missing_optional_columns=missing_optional_columns,
        )
        return table, audit

    def load_promo_calendar(self, csv_path: str | Path) -> dict[date, int]:
        """Load an exogenous promo calendar from ``.csv``, ``.xlsx``, or ``.xlsm``.

        For CSV files, decodes strictly with ``utf-8-sig`` first and falls back to
        ``gbk`` only on ``UnicodeDecodeError`` so UTF-8 Chinese labels (e.g. ``'大促'``)
        are never mojibaked. Recognizes ``date`` / ``日期`` (required), optional
        ``is_promo`` / ``是否大促``, and optional ``day_type`` / ``类型``; ignores
        descriptive columns such as ``event_name`` / ``活动名称``, ``spend_lo``, and
        ``spend_hi``.
        """
        path = Path(csv_path)
        ext = path.suffix.lower()

        if ext in (".xlsx", ".xlsm"):
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            try:
                if not wb.sheetnames:
                    return {}
                ws = wb[wb.sheetnames[0]]
                row_iter = ws.iter_rows(values_only=True)
                header_row = next(row_iter, None)
                if header_row is None:
                    return {}
                headers = [str(cell) if cell is not None else "" for cell in header_row]
                raw_rows: list[tuple[Any, ...]] = list(row_iter)
            finally:
                wb.close()
        else:
            text = _decode_csv_bytes(path.read_bytes())
            reader = csv.reader(io.StringIO(text))
            first_row = next(reader, None)
            if first_row is None:
                return {}
            headers = list(first_row)
            raw_rows = [tuple(r) for r in reader]

        norm_fields = {_normalize_header(h): idx for idx, h in enumerate(headers) if _normalize_header(h)}
        date_idx = norm_fields.get("date")
        if date_idx is None:
            date_idx = norm_fields.get("日期")
        if date_idx is None:
            raise ValueError(
                f"Promo calendar {csv_path} missing required 'date' column. "
                f"Headers: {headers!r}"
            )
        is_promo_idx = norm_fields.get("is_promo")
        if is_promo_idx is None:
            is_promo_idx = norm_fields.get("是否大促")
        day_type_idx = norm_fields.get("day_type")
        if day_type_idx is None:
            day_type_idx = norm_fields.get("类型")

        promo_map: dict[date, int] = {}
        for row_num, raw_row in enumerate(raw_rows, start=2):
            if _is_blank_row(raw_row):
                continue
            raw_date = _cell_at(raw_row, date_idx)
            if _is_missing(raw_date):
                continue
            try:
                d = _parse_date(raw_date)
            except ValueError as exc:
                raise ValueError(
                    f"Promo calendar {csv_path} row {row_num} has invalid date: {exc}"
                ) from exc

            flag = 1
            raw_is_promo = _cell_at(raw_row, is_promo_idx)
            if is_promo_idx is not None and not _is_missing(raw_is_promo):
                flag = _parse_is_promo(raw_is_promo)
            elif day_type_idx is not None:
                raw_type = _cell_at(raw_row, day_type_idx)
                if raw_type is None:
                    norm_type = ""
                elif isinstance(raw_type, bool):
                    norm_type = "1" if raw_type else "0"
                else:
                    norm_type = _normalize_spaces(str(raw_type)).lower()
                if norm_type in ("", "promo", "大促", "1", "true", "yes"):
                    flag = 1
                else:
                    flag = 0

            if d in promo_map:
                promo_map[d] = max(promo_map[d], flag)
            else:
                promo_map[d] = flag

        return promo_map

    def merge_tables(
        self,
        tables: list[RawCanonicalTable],
        promo_calendar: dict[date, int] | None = None,
    ) -> RawCanonicalTable:
        """Merge multiple canonical tables chronologically and apply an optional promo calendar."""
        if not tables:
            raise ValueError("Cannot merge an empty list of RawCanonicalTable objects.")

        base = tables[0]
        local_currency = base.local_currency
        ad_currency = base.ad_currency

        for t in tables[1:]:
            if t.local_currency != local_currency or t.ad_currency != ad_currency:
                raise ValueError(
                    "Currency mismatch while merging tables: "
                    f"expected ({local_currency}, {ad_currency}), "
                    f"got ({t.local_currency}, {t.ad_currency}) for store {t.store_id!r}"
                )

        merged: dict[date, dict[str, Any]] = {}
        optional_override_fields = (
            "gr_local",
            "refund_local",
            "spend_ad",
            "ad_gr_ad",
            "attr_share",
        )

        for t in tables:
            for row in t.rows:
                if row.date not in merged:
                    merged[row.date] = row.model_dump()
                    continue

                cur = merged[row.date]
                cur["gmv_local"] = row.gmv_local
                for field in optional_override_fields:
                    val = getattr(row, field)
                    if val is not None:
                        cur[field] = val
                if row.spend_other_ad != 0.0:
                    cur["spend_other_ad"] = row.spend_other_ad
                cur["is_promo"] = max(cur["is_promo"], row.is_promo)

        if promo_calendar is not None:
            for d, data in merged.items():
                if d in promo_calendar:
                    data["is_promo"] = 1 if promo_calendar[d] else 0

        sorted_rows = [CanonicalDailyRow(**merged[d]) for d in sorted(merged.keys())]
        return RawCanonicalTable(
            store_id=base.store_id,
            local_currency=local_currency,
            ad_currency=ad_currency,
            rows=sorted_rows,
        )


__all__ = [
    "TIER3_FORBIDDEN_SHEETS",
    "Tier3SheetForbiddenError",
    "ExcelCsvAdapter",
]
