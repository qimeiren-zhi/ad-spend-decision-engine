"""Unit and API tests for exogenous promo calendar override and bulk CSV/XLSX parsing."""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from src.adapters import ExcelCsvAdapter
from src.api import app
from src.engine import evaluate
from src.engine.preprocess import preprocess
from src.schemas import EvaluateRequest, RawCanonicalTable, ScenarioOverrides, StorePolicyConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = REPO_ROOT / "data" / "demo_anonymized"
TEMPLATE_CSV_PATH = REPO_ROOT / "web" / "public" / "templates" / "promo_calendar_template.csv"


def _load_demo_inputs() -> tuple[RawCanonicalTable, StorePolicyConfig]:
    table = RawCanonicalTable.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_table.json").read_text(encoding="utf-8")
    )
    policy = StorePolicyConfig.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_policy.json").read_text(encoding="utf-8")
    )
    return table, policy


def _build_xlsx_bytes(rows: list[list[object]], sheet_name: str = "Sheet1") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


class TestScenarioOverridesNormalization:
    def test_promo_dates_override_sorted_and_deduplicated(self) -> None:
        overrides = ScenarioOverrides(
            promo_dates_override=[
                date(2026, 1, 25),
                date(2026, 1, 14),
                date(2026, 1, 25),
                date(2026, 1, 15),
            ]
        )
        assert overrides.promo_dates_override == [
            date(2026, 1, 14),
            date(2026, 1, 15),
            date(2026, 1, 25),
        ]

    def test_promo_dates_override_none_matches_baseline_identically(self) -> None:
        table, policy = _load_demo_inputs()
        base = evaluate(
            table,
            EvaluateRequest(decision_date=date(2025, 12, 20), policy=policy),
        )
        explicit_none = evaluate(
            table,
            EvaluateRequest(
                decision_date=date(2025, 12, 20),
                policy=policy,
                overrides=ScenarioOverrides(promo_dates_override=None),
            ),
        )
        assert explicit_none.model_dump(mode="json") == base.model_dump(mode="json")


class TestEnginePromoOverride:
    def test_future_promo_dates_beyond_table_weight_q4_daily_plan(self) -> None:
        table, base_policy = _load_demo_inputs()
        policy = base_policy.model_copy(update={"remaining_approved_cap": 2000.0})
        tau = date(2026, 1, 9)

        # Strip promo dates inside Jan 2026 to verify injection strictly via override
        hist_promos = [r.date for r in table.rows if r.date <= tau and r.is_promo == 1]
        future_promos = [date(2026, 1, 14), date(2026, 1, 15)] + [
            date(2026, 1, day) for day in range(24, 32)
        ]

        snap_no_future = evaluate(
            table,
            EvaluateRequest(
                decision_date=tau,
                policy=policy,
                overrides=ScenarioOverrides(promo_dates_override=hist_promos),
            ),
        )
        snap_with_future = evaluate(
            table,
            EvaluateRequest(
                decision_date=tau,
                policy=policy,
                overrides=ScenarioOverrides(promo_dates_override=hist_promos + future_promos),
            ),
        )

        # Ensure table itself stops before the injected late-January promo dates
        assert max(r.date for r in table.rows) < date(2026, 1, 14)

        base_plan = {item.date: item for item in snap_no_future.q4_pivot.daily_allocation_plan}
        over_plan = {item.date: item for item in snap_with_future.q4_pivot.daily_allocation_plan}
        assert len(over_plan) == 31 - 9
        assert sum(item.spend for item in over_plan.values()) == pytest.approx(2000.0, rel=1e-9)

        psi_mult = snap_with_future.audit_trace.promo_multiplier_used
        assert psi_mult > 0.0
        future_promo_set = set(future_promos)
        for d, item in over_plan.items():
            ratio = item.psi / base_plan[d].psi
            if d in future_promo_set:
                assert ratio == pytest.approx(psi_mult, rel=1e-9)
            else:
                assert ratio == pytest.approx(1.0, rel=1e-9)

        # If multiplier > 1, promo days must receive strictly higher spend than baseline
        if psi_mult > 1.0:
            for d in future_promos:
                assert over_plan[d].spend > base_plan[d].spend

    def test_unchecking_historical_promo_dates_updates_audit_counts(self) -> None:
        table, policy = _load_demo_inputs()
        tau = date(2025, 12, 20)

        snap_base = evaluate(table, EvaluateRequest(decision_date=tau, policy=policy))
        base_promo_days = snap_base.audit_trace.promo_days_used
        base_non_promo_days = snap_base.audit_trace.non_promo_days_used
        assert base_promo_days > 0

        # Uncheck all historical promo dates
        snap_cleared = evaluate(
            table,
            EvaluateRequest(
                decision_date=tau,
                policy=policy,
                overrides=ScenarioOverrides(promo_dates_override=[]),
            ),
        )
        assert snap_cleared.audit_trace.promo_days_used == 0
        assert snap_cleared.audit_trace.non_promo_days_used == base_non_promo_days + base_promo_days

        # Verify preprocess reflects historical override directly
        prep_cleared = preprocess(table, tau, policy, promo_dates_override=[])
        assert all(r.is_promo == 0 for r in prep_cleared.hist_rows)
        assert all(v == 0 for v in prep_cleared.future_promo_map.values())


class TestAdapterLoadPromoCalendar:
    def test_load_utf8_bom_template_csv(self) -> None:
        raw = TEMPLATE_CSV_PATH.read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf")

        parsed = ExcelCsvAdapter().load_promo_calendar(TEMPLATE_CSV_PATH)
        assert parsed == {
            date(2026, 1, 15): 1,
            date(2026, 2, 2): 1,
            date(2026, 3, 3): 1,
            date(2026, 3, 15): 0,
        }

    def test_load_xlsx_with_is_promo_and_ignored_columns(self, tmp_path: Path) -> None:
        xlsx_path = tmp_path / "promo_cal.xlsx"
        xlsx_path.write_bytes(
            _build_xlsx_bytes(
                [
                    ["日期", "是否大促", "活动名称"],
                    ["2026-01-15", 1, "Payday"],
                    ["2026-01-20", 0, "Regular"],
                    [date(2026, 2, 2), "大促", "2.2"],
                    [date(2026, 2, 10), "日常", "Non-promo"],
                ]
            )
        )
        parsed = ExcelCsvAdapter().load_promo_calendar(xlsx_path)
        assert parsed == {
            date(2026, 1, 15): 1,
            date(2026, 1, 20): 0,
            date(2026, 2, 2): 1,
            date(2026, 2, 10): 0,
        }

    def test_load_xlsx_with_day_type_column(self, tmp_path: Path) -> None:
        xlsx_path = tmp_path / "promo_day_type.xlsx"
        xlsx_path.write_bytes(
            _build_xlsx_bytes(
                [
                    ["date", "day_type", "event_name"],
                    ["2026-03-03", "promo", "3.3 Double Day"],
                    ["2026-03-04", "normal", "Regular"],
                    ["2026-03-05", "大促", "Encore"],
                ]
            )
        )
        parsed = ExcelCsvAdapter().load_promo_calendar(xlsx_path)
        assert parsed == {
            date(2026, 3, 3): 1,
            date(2026, 3, 4): 0,
            date(2026, 3, 5): 1,
        }


class TestPromoApiEndpoints:
    def test_parse_promo_calendar_csv_template(self, client: TestClient) -> None:
        resp = client.post(
            "/parse-promo-calendar",
            files={"file": ("promo.csv", TEMPLATE_CSV_PATH.read_bytes(), "text/csv")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["dates"] == ["2026-01-15", "2026-02-02", "2026-03-03"]
        assert body["months_covered"] == ["2026-01", "2026-02", "2026-03"]
        assert body["total_rows_read"] == 4

    def test_parse_promo_calendar_xlsx(self, client: TestClient) -> None:
        xlsx_bytes = _build_xlsx_bytes(
            [
                ["date", "is_promo", "event_name"],
                ["2026-04-04", 1, "4.4 Sale"],
                ["2026-04-10", 0, "Regular"],
                ["2026-05-05", 1, "5.5 Sale"],
            ]
        )
        resp = client.post(
            "/parse-promo-calendar",
            files={
                "file": (
                    "promo.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["dates"] == ["2026-04-04", "2026-05-05"]
        assert body["months_covered"] == ["2026-04", "2026-05"]
        assert body["total_rows_read"] == 3

    def test_parse_promo_calendar_rejects_bad_extension_and_missing_date(
        self, client: TestClient
    ) -> None:
        bad_ext = client.post(
            "/parse-promo-calendar",
            files={"file": ("promo.txt", b"date\n2026-01-01\n", "text/plain")},
        )
        assert bad_ext.status_code == 400

        missing_col = client.post(
            "/parse-promo-calendar",
            files={"file": ("promo.csv", b"event_name,is_promo\nSale,1\n", "text/csv")},
        )
        assert missing_col.status_code == 400

        bad_date = client.post(
            "/parse-promo-calendar",
            files={"file": ("promo.csv", b"date,is_promo\nnot-a-date,1\n", "text/csv")},
        )
        assert bad_date.status_code == 400

    def test_demo_returns_promo_dates_including_jan_2026_future_dates(
        self, client: TestClient
    ) -> None:
        resp = client.get("/demo")
        assert resp.status_code == 200
        promo_dates = resp.json()["promo_dates"]
        expected_jan_future = ["2026-01-14", "2026-01-15"] + [
            f"2026-01-{day:02d}" for day in range(24, 32)
        ]
        for d in expected_jan_future:
            assert d in promo_dates
        assert promo_dates == sorted(set(promo_dates))

    def test_validate_with_xlsx_promo_file_preserves_future_dates(
        self, client: TestClient
    ) -> None:
        daily_csv = (
            "date,gmv_local,spend_ad,is_promo\n"
            "2026-01-01,1000,100,1\n"
            "2026-01-02,1200,110,0\n"
            "2026-01-03,1100,105,0\n"
            "2026-01-04,1300,120,0\n"
        ).encode("utf-8")
        promo_xlsx = _build_xlsx_bytes(
            [
                ["date", "is_promo", "event_name"],
                ["2026-01-01", 0, "Override historical off"],
                ["2026-01-02", 1, "Override historical on"],
                ["2026-01-15", 1, "Future Payday"],
                ["2026-02-02", 1, "Future 2.2"],
                ["2026-02-10", 0, "Future Regular"],
            ]
        )
        resp = client.post(
            "/validate",
            files={
                "file": ("daily.csv", daily_csv, "text/csv"),
                "promo_file": (
                    "promo.xlsx",
                    promo_xlsx,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            data={"local_currency": "VND", "ad_currency": "USD"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["promo_dates"] == ["2026-01-02", "2026-01-15", "2026-02-02"]
        assert body["promo_days_count"] == 1


class TestLocalInTimePromoCounterfactual:
    def test_cross_month_regime_jump_recovers_true_promo_lift(self) -> None:
        from datetime import timedelta
        from src.schemas import CanonicalDailyRow

        rows: list[CanonicalDailyRow] = []
        start = date(2025, 12, 1)
        # Dec: baseline g0=500, slope=4.0, promo days Dec 10-14 with true lift=1.35x
        for i in range(31):
            d = start + timedelta(days=i)
            is_promo = 1 if 10 <= d.day <= 14 else 0
            spend = 100.0 + (i % 5) * 15.0 + (60.0 if is_promo else 0.0)
            gmv = (500.0 + 4.0 * spend) * (1.35 if is_promo else 1.0)
            rows.append(
                CanonicalDailyRow(
                    date=d, gmv_local=gmv, spend_ad=spend, is_promo=is_promo
                )
            )
        # Jan 1-10: abrupt +40% baseline jump and higher slope=6.0, no promo days
        for day in range(1, 11):
            d = date(2026, 1, day)
            spend = 90.0 + (day % 4) * 20.0
            gmv = 700.0 + 6.0 * spend
            rows.append(
                CanonicalDailyRow(date=d, gmv_local=gmv, spend_ad=spend, is_promo=0)
            )

        table = RawCanonicalTable(
            store_id="Synthetic_RegimeJump",
            local_currency="USD",
            ad_currency="USD",
            rows=rows,
        )
        policy = StorePolicyConfig(
            store_id="Synthetic_RegimeJump",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.10,
            remaining_approved_cap=2000.0,
        )
        snap = evaluate(
            table, EvaluateRequest(decision_date=date(2026, 1, 10), policy=policy)
        )
        assert snap.audit_trace.promo_multiplier_source == "SPEND_CONTROLLED_WLS"
        assert snap.audit_trace.promo_multiplier_used >= 1.25

    def test_noisy_promo_dip_clamps_auto_to_one_but_keeps_user_override(self) -> None:
        from datetime import timedelta
        from src.schemas import CanonicalDailyRow

        rows: list[CanonicalDailyRow] = []
        start = date(2026, 1, 1)
        for i in range(20):
            d = start + timedelta(days=i)
            is_promo = 1 if 10 <= d.day <= 13 else 0
            spend = 100.0 + (i % 5) * 20.0
            # Deliberately depressed promo GMV (0.85x)
            gmv = (500.0 + 3.0 * spend) * (0.85 if is_promo else 1.0)
            rows.append(
                CanonicalDailyRow(
                    date=d, gmv_local=gmv, spend_ad=spend, is_promo=is_promo
                )
            )
        table = RawCanonicalTable(
            store_id="Synthetic_PromoDip",
            local_currency="USD",
            ad_currency="USD",
            rows=rows,
        )
        policy = StorePolicyConfig(
            store_id="Synthetic_PromoDip",
            local_currency="USD",
            ad_currency="USD",
            target_fee_ratio=0.12,
        )

        snap_auto = evaluate(
            table, EvaluateRequest(decision_date=date(2026, 1, 20), policy=policy)
        )
        assert snap_auto.audit_trace.promo_multiplier_source == "SPEND_CONTROLLED_WLS"
        assert snap_auto.audit_trace.promo_multiplier_used == pytest.approx(1.0, abs=1e-12)

        snap_user = evaluate(
            table,
            EvaluateRequest(
                decision_date=date(2026, 1, 20),
                policy=policy,
                overrides=ScenarioOverrides(promo_multiplier=0.85),
            ),
        )
        assert snap_user.audit_trace.promo_multiplier_source == "USER_OVERRIDE"
        assert snap_user.audit_trace.promo_multiplier_used == pytest.approx(0.85, abs=1e-12)

    def test_demo_jan09_promo_friday_exceeds_regular_friday(self) -> None:
        table, base_policy = _load_demo_inputs()
        policy = base_policy.model_copy(update={"remaining_approved_cap": 2000.0})
        promo_dates = [
            date.fromisoformat(s)
            for s in __import__("json").loads(
                (DEMO_DIR / "store_alpha_sea_promo_dates.json").read_text(encoding="utf-8")
            )
        ]
        snap = evaluate(
            table,
            EvaluateRequest(
                decision_date=date(2026, 1, 9),
                policy=policy,
                overrides=ScenarioOverrides(promo_dates_override=promo_dates),
            ),
        )
        assert snap.audit_trace.promo_multiplier_source == "SPEND_CONTROLLED_WLS"
        assert snap.audit_trace.promo_multiplier_used == pytest.approx(1.1322, abs=0.01)

        plan_map = {item.date: item for item in snap.q4_pivot.daily_allocation_plan}
        fri_reg = plan_map[date(2026, 1, 23)]
        fri_promo = plan_map[date(2026, 1, 30)]
        assert fri_promo.spend > fri_reg.spend
        assert (fri_promo.spend / fri_reg.spend) == pytest.approx(
            snap.audit_trace.promo_multiplier_used, rel=1e-6
        )
