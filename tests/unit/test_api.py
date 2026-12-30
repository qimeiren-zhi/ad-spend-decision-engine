"""Unit and contract tests for the thin FastAPI service layer (src/api/)."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from src.api import app
from src.engine import evaluate
from src.evaluation import run_conditional_rolling_backtest
from src.schemas import (
    CanonicalDailyRow,
    DecisionSnapshot,
    EvaluateRequest,
    L0ScenarioPoint,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)

DEMO_DIR = Path(__file__).resolve().parents[2] / "data" / "demo_anonymized"


def _strict_json_loads(raw_text: str) -> object:
    def _reject_constant(token: str) -> None:
        raise AssertionError(f"Non-standard JSON constant emitted: {token}")

    return json.loads(raw_text, parse_constant=_reject_constant)


def _load_demo_inputs() -> tuple[RawCanonicalTable, StorePolicyConfig]:
    table = RawCanonicalTable.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_table.json").read_text(encoding="utf-8")
    )
    policy = StorePolicyConfig.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_policy.json").read_text(encoding="utf-8")
    )
    return table, policy


def _build_xlsx_bytes(sheets: dict[str, list[list[object]]]) -> bytes:
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=name)
        ws.title = name
        first = False
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


class TestHealthAndDemo:
    def test_cors_origins_strips_whitespace_and_trailing_slashes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.api.main import _get_cors_origins

        monkeypatch.setenv(
            "CORS_ORIGINS",
            " https://example.vercel.app/ , https://preview.example.app/// , ",
        )
        origins = _get_cors_origins()
        assert "https://example.vercel.app" in origins
        assert "https://preview.example.app" in origins
        assert "https://example.vercel.app/" not in origins
        assert "" not in origins

    def test_health(self, client: TestClient) -> None:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok", "spec_version": "1.7"}

    def test_demo_strict_json_and_ssot_metadata(self, client: TestClient) -> None:
        resp = client.get("/demo")
        assert resp.status_code == 200

        payload = _strict_json_loads(resp.text)
        assert isinstance(payload, dict)
        assert payload["default_decision_date"] == "2025-12-20"
        assert payload["snapshot"]["meta"]["is_anonymized_demo"] is True
        assert payload["snapshot"]["audit_trace"]["spec_version"] == "1.7"
        assert "vn_sea_promo_preset" in payload["promo_presets"]
        assert len(payload["available_decision_dates"]) > 0
        # No end-of-month dates with H = 0
        assert "2025-12-31" not in payload["available_decision_dates"]


class TestPromoPresets:
    def test_get_valid_preset(self, client: TestClient) -> None:
        resp = client.get("/promo-presets/vn_sea_promo_preset")
        assert resp.status_code == 200
        data = resp.json()
        assert data["preset"] == "vn_sea_promo_preset"
        assert len(data["dates"]) > 0
        assert data["dates"] == sorted(data["dates"])

    def test_unknown_preset_returns_404(self, client: TestClient) -> None:
        resp = client.get("/promo-presets/does_not_exist_preset")
        assert resp.status_code == 404

    def test_path_traversal_returns_400(self, client: TestClient) -> None:
        resp = client.get("/promo-presets/..%2Fsecret")
        assert resp.status_code == 400


class TestValidateUpload:
    def test_validate_dirty_csv_f14_to_f16_and_promo_preset(self, client: TestClient) -> None:
        dirty_csv = (
            "\u3000date\xa0,\u3000gmv_local\u3000,gr_local,spend_ad,attr_share\n"
            "\u300001/01/2026\xa0,\"1,000\u3000₫\",#DIV/0!,\"US$ 20.0\",95.0%\n"
            "01/02/2026,\"2,000 ₫\",#N/A,\"$ 30.0\",#VALUE!\n"
        ).encode("utf-8-sig")

        resp = client.post(
            "/validate",
            files={"file": ("dirty.csv", dirty_csv, "text/csv")},
            data={
                "store_id": "Uploaded_Alpha",
                "local_currency": "vnd",
                "ad_currency": "usd",
                "date_format": "%m/%d/%Y",
                "promo_preset": "vn_sea_promo_preset",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["audit"]["rows_loaded"] == 2
        assert body["date_min"] == "2026-01-01"
        assert body["date_max"] == "2026-01-02"
        assert body["available_decision_dates"] == ["2026-01-01", "2026-01-02"]
        # 2026-01-01 is a promo day in vn_sea_promo_preset.csv
        assert body["promo_days_count"] == 1
        rows = body["table"]["rows"]
        assert rows[0]["gmv_local"] == pytest.approx(1000.0)
        assert rows[0]["gr_local"] is None
        assert rows[0]["spend_ad"] == pytest.approx(20.0)
        assert rows[0]["attr_share"] == pytest.approx(0.95)
        assert rows[0]["is_promo"] == 1
        assert rows[1]["gmv_local"] == pytest.approx(2000.0)
        assert rows[1]["gr_local"] is None
        assert rows[1]["attr_share"] is None
        assert rows[1]["is_promo"] == 0

    def test_validate_excel_and_tier3_rejection(self, client: TestClient) -> None:
        xlsx_bytes = _build_xlsx_bytes(
            {
                "数据源": [
                    ["date", "gmv_local", "spend_ad"],
                    ["2026-01-01", 100.0, 10.0],
                    ["2026-01-02", 200.0, 15.0],
                ],
                "计算宽表": [["forbidden", "data"]],
            }
        )

        ok_resp = client.post(
            "/validate",
            files={
                "file": (
                    "sample.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"store_id": "Xlsx_Store"},
        )
        assert ok_resp.status_code == 200
        ok_body = ok_resp.json()
        assert ok_body["audit"]["rows_loaded"] == 2
        assert ok_body["audit"]["skipped_tier3_sheets"] == ["计算宽表"]

        bad_resp = client.post(
            "/validate",
            files={
                "file": (
                    "sample.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"sheet_name": "计算宽表"},
        )
        assert bad_resp.status_code == 422
        assert bad_resp.json()["error_code"] == "TIER3_SHEET_FORBIDDEN"

    def test_validate_bad_extension_and_parse_error(self, client: TestClient) -> None:
        ext_resp = client.post(
            "/validate",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert ext_resp.status_code == 400

        err_csv = b"date,gmv_local\n2026-01-01,#DIV/0!\n"
        parse_resp = client.post(
            "/validate",
            files={"file": ("bad.csv", err_csv, "text/csv")},
        )
        assert parse_resp.status_code == 422
        assert parse_resp.json()["error_code"] == "UPLOAD_VALIDATION_FAILED"


class TestEvaluateAndBacktest:
    def test_evaluate_matches_engine_verbatim(self, client: TestClient) -> None:
        table, policy = _load_demo_inputs()
        req = EvaluateRequest(decision_date=date(2025, 12, 20), policy=policy)
        expected = evaluate(table, req)

        resp = client.post(
            "/evaluate",
            json={
                "table": table.model_dump(mode="json"),
                "request": req.model_dump(mode="json"),
            },
        )
        assert resp.status_code == 200
        strict_data = _strict_json_loads(resp.text)
        actual = DecisionSnapshot.model_validate(strict_data)
        assert actual == expected

    def test_evaluate_zero_gmv_positive_spend_serializes_inf(self, client: TestClient) -> None:
        table = RawCanonicalTable(
            store_id="Zero_GMV_Store",
            local_currency="USD",
            ad_currency="USD",
            rows=[
                CanonicalDailyRow(
                    date=date(2026, 1, d),
                    gmv_local=0.0,
                    spend_ad=10.0,
                )
                for d in range(1, 5)
            ],
        )
        policy = StorePolicyConfig(
            store_id="Zero_GMV_Store",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.10,
            monthly_budget_quota=500.0,
        )
        req = EvaluateRequest(
            decision_date=date(2026, 1, 4),
            policy=policy,
            overrides=ScenarioOverrides(
                l0_manual_scenarios=[L0ScenarioPoint(g0=0.0, m=0.0)],
                l0_reference_daily_spend=10.0,
            ),
        )
        resp = client.post(
            "/evaluate",
            json={
                "table": table.model_dump(mode="json"),
                "request": req.model_dump(mode="json"),
            },
        )
        assert resp.status_code == 200
        data = _strict_json_loads(resp.text)
        assert isinstance(data, dict)
        assert data["q1_status"]["obs_gmv"] == 0.0
        assert data["q1_status"]["obs_spend"] == 40.0
        assert data["q1_status"]["status_quo"]["deterministic_fee_ratio_range"] == ["INF", "INF"]
        assert data["q2_feasibility"]["verdict"] == "INFEASIBLE"

    def test_evaluate_domain_errors_return_422_error_codes(self, client: TestClient) -> None:
        table, policy = _load_demo_inputs()

        # Invalid decision date: H = 0 (last day of month)
        bad_date_req = EvaluateRequest(decision_date=date(2025, 12, 31), policy=policy)
        resp_date = client.post(
            "/evaluate",
            json={
                "table": table.model_dump(mode="json"),
                "request": bad_date_req.model_dump(mode="json"),
            },
        )
        assert resp_date.status_code == 422
        assert resp_date.json()["error_code"] == "INVALID_DECISION_DATE"

        # FX calibration error: mismatched currencies with no usable ad_gr_ad and no fallback_fx_rate
        fx_table = RawCanonicalTable(
            store_id="No_FX_Store",
            local_currency="VND",
            ad_currency="USD",
            rows=[
                CanonicalDailyRow(
                    date=date(2026, 1, 1),
                    gmv_local=100.0,
                    spend_ad=10.0,
                    ad_gr_ad=None,
                    attr_share=None,
                )
            ],
        )
        fx_policy = StorePolicyConfig(
            store_id="No_FX_Store",
            local_currency="VND",
            ad_currency="USD",
            target_fee_ratio=0.10,
            fallback_fx_rate=None,
        )
        fx_req = EvaluateRequest(decision_date=date(2026, 1, 1), policy=fx_policy)
        resp_fx = client.post(
            "/evaluate",
            json={
                "table": fx_table.model_dump(mode="json"),
                "request": fx_req.model_dump(mode="json"),
            },
        )
        assert resp_fx.status_code == 422
        assert resp_fx.json()["error_code"] == "FX_CALIBRATION_FAILED"

    def test_backtest_matches_evaluation_verbatim_and_missing_month_422(
        self, client: TestClient
    ) -> None:
        table, policy = _load_demo_inputs()
        expected = run_conditional_rolling_backtest(
            table=table,
            policy=policy,
            year=2025,
            month=12,
            origins=[7, 14, 21],
        )

        resp = client.post(
            "/backtest",
            json={
                "table": table.model_dump(mode="json"),
                "policy": policy.model_dump(mode="json"),
                "year": 2025,
                "month": 12,
                "origins": [7, 14, 21],
            },
        )
        assert resp.status_code == 200
        data = _strict_json_loads(resp.text)
        assert data == expected.model_dump(mode="json")

        missing_resp = client.post(
            "/backtest",
            json={
                "table": table.model_dump(mode="json"),
                "policy": policy.model_dump(mode="json"),
                "year": 2026,
                "month": 1,
                "origins": [5],
            },
        )
        assert missing_resp.status_code == 422
        assert missing_resp.json()["error_code"] == "BACKTEST_VALIDATION_FAILED"
