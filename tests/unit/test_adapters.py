"""White-box unit tests for src/adapters/ (Excel/CSV adapter, protocol, anonymizer)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pytest

from src.adapters import (
    TIER3_FORBIDDEN_SHEETS,
    DataSourceAdapter,
    ExcelCsvAdapter,
    Tier3SheetForbiddenError,
    TikTokApiAdapter,
    anonymize_overrides,
    anonymize_policy,
    anonymize_table,
)
from src.schemas import (
    CanonicalDailyRow,
    L0ScenarioPoint,
    RawCanonicalTable,
    ScenarioOverrides,
    StorePolicyConfig,
)

RAW_DIR = Path(__file__).resolve().parents[2] / "源数据"
SKIP_NO_RAW = pytest.mark.skipif(
    not RAW_DIR.exists(), reason="Local raw data directory not present"
)
DEC_PROTO_PATH = RAW_DIR / "月度费比测算表Excel原型_12月历史数据.xlsx"
JAN_PATH = RAW_DIR / "1月历史数据_部分.xlsx"
AUG_NOV_PATH = RAW_DIR / "8月-11月GMV侧汇总数据.xlsx"
PROMO_CSV_PATH = RAW_DIR / "大促日历.csv"


def _make_workbook(path: Path, sheets: dict[str, list[list[object]]]) -> Path:
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=name)
        ws.title = name
        first = False
        for r in rows:
            ws.append(r)
    wb.save(path)
    wb.close()
    return path


class TestProtocolAndStub:
    def test_protocol_conformance(self) -> None:
        assert isinstance(ExcelCsvAdapter(), DataSourceAdapter)
        assert isinstance(TikTokApiAdapter(), DataSourceAdapter)

    def test_tiktok_api_stub_not_implemented(self) -> None:
        stub = TikTokApiAdapter(api_base_url="https://example.invalid")
        with pytest.raises(NotImplementedError):
            stub.load()


class TestTier3Isolation:
    @pytest.mark.parametrize("sheet_name", sorted(TIER3_FORBIDDEN_SHEETS))
    def test_explicit_tier3_sheet_rejected_before_open(self, sheet_name: str) -> None:
        adapter = ExcelCsvAdapter()
        with patch("src.adapters.excel_csv_adapter.openpyxl.load_workbook") as mock_open:
            with pytest.raises(Tier3SheetForbiddenError):
                adapter.load_excel(DEC_PROTO_PATH, sheet_name=f"  {sheet_name}  ")
            mock_open.assert_not_called()

    @SKIP_NO_RAW
    def test_auto_select_skips_and_audits_all_tier3_sheets(self) -> None:
        adapter = ExcelCsvAdapter()
        table, audit = adapter.load_excel(DEC_PROTO_PATH, store_id="Store_Dec")

        assert set(audit.skipped_tier3_sheets) == set(TIER3_FORBIDDEN_SHEETS)
        assert audit.rows_loaded == 31
        assert len(table.rows) == 31
        assert audit.source_files == [str(DEC_PROTO_PATH)]
        assert table.rows[0].date == date(2025, 12, 1)
        assert table.rows[-1].date == date(2025, 12, 31)

    @SKIP_NO_RAW
    def test_nonexistent_sheet_raises(self) -> None:
        adapter = ExcelCsvAdapter()
        with pytest.raises(ValueError, match="not found"):
            adapter.load_excel(JAN_PATH, sheet_name="不存在的表")

    def test_only_tier3_and_doc_sheets_raises(self, tmp_path: Path) -> None:
        fp = _make_workbook(
            tmp_path / "only_forbidden.xlsx",
            {"计算宽表": [["a", "b"]], "数据字典": [["k", "v"]]},
        )
        adapter = ExcelCsvAdapter()
        with pytest.raises(ValueError, match="No authorized"):
            adapter.load_excel(fp)


@SKIP_NO_RAW
class TestRealRawDataIngestionAndMerge:
    def test_load_dec_preserves_tier2_tail_and_skips_blank_rows(self) -> None:
        adapter = ExcelCsvAdapter()
        dec, audit = adapter.load_excel(DEC_PROTO_PATH, store_id="Store_Real")

        assert len(dec.rows) == 31
        assert audit.rows_loaded == 31
        # First 27 rows complete
        for r in dec.rows[:27]:
            assert r.gr_local is not None
            assert r.refund_local is not None
            assert r.spend_ad is not None
            assert r.ad_gr_ad is not None
            assert r.attr_share is not None
            assert r.gr_local + 1e-6 >= r.gmv_local
        # Last 4 rows (12-28..12-31) Tier 2 partial tail preserved
        tail = dec.rows[27:]
        assert [r.date for r in tail] == [date(2025, 12, d) for d in range(28, 32)]
        for r in tail:
            assert r.gmv_local > 0
            assert r.spend_ad is not None
            assert r.refund_local is None
            assert r.gr_local is None
            assert r.ad_gr_ad is None
            assert r.attr_share is None

    def test_load_jan_preserves_outlier_row(self) -> None:
        adapter = ExcelCsvAdapter()
        jan, audit = adapter.load_excel(JAN_PATH, store_id="Store_Real")

        assert len(jan.rows) == 11
        assert audit.rows_loaded == 11
        jan1 = jan.rows[0]
        assert jan1.date == date(2026, 1, 1)
        assert jan1.spend_ad == 0.0
        assert jan1.ad_gr_ad is not None and jan1.ad_gr_ad > 0.0
        assert jan1.attr_share == pytest.approx(0.012)

    def test_load_aug_nov_missing_optional_columns_audited(self) -> None:
        adapter = ExcelCsvAdapter()
        aug_nov, audit = adapter.load_excel(AUG_NOV_PATH, store_id="Store_Real")

        assert len(aug_nov.rows) == 122
        assert aug_nov.rows[0].date == date(2025, 8, 1)
        assert aug_nov.rows[-1].date == date(2025, 11, 30)
        assert set(audit.missing_optional_columns) == {
            "spend_ad",
            "spend_other_ad",
            "ad_gr_ad",
            "attr_share",
            "is_promo",
        }
        assert all(r.spend_ad is None for r in aug_nov.rows)
        assert all(r.spend_other_ad == 0.0 for r in aug_nov.rows)
        assert all(r.gr_local is not None and r.gr_local + 1e-6 >= r.gmv_local for r in aug_nov.rows)

    def test_load_promo_calendar_utf8_no_mojibake(self) -> None:
        adapter = ExcelCsvAdapter()
        promo = adapter.load_promo_calendar(PROMO_CSV_PATH)

        assert len(promo) == 30
        assert all(v == 1 for v in promo.values())
        assert date(2025, 8, 7) in promo
        assert date(2026, 1, 31) in promo

    def test_merge_real_4_sources_unsorted_input(self) -> None:
        adapter = ExcelCsvAdapter()
        dec, _ = adapter.load_excel(DEC_PROTO_PATH, store_id="Store_Real")
        jan, _ = adapter.load_excel(JAN_PATH, store_id="Store_Real")
        aug_nov, _ = adapter.load_excel(AUG_NOV_PATH, store_id="Store_Real")
        promo = adapter.load_promo_calendar(PROMO_CSV_PATH)

        # Pass tables deliberately out of chronological order
        merged = adapter.merge_tables([jan, aug_nov, dec], promo_calendar=promo)

        assert merged.store_id == "Store_Real"
        assert len(merged.rows) == 164
        dates = [r.date for r in merged.rows]
        assert dates == sorted(dates)
        assert len(dates) == len(set(dates))
        assert dates[0] == date(2025, 8, 1)
        assert dates[-1] == date(2026, 1, 11)
        for r in merged.rows:
            if r.gr_local is not None:
                assert r.gr_local + 1e-6 >= r.gmv_local
            expected_promo = promo.get(r.date, 0)
            assert r.is_promo == expected_promo


class TestEdgeCasesAndParsing:
    def test_percent_attr_share_missing_tokens_and_slash_dates(self, tmp_path: Path) -> None:
        fp = _make_workbook(
            tmp_path / "synthetic.xlsx",
            {
                "数据源": [
                    [
                        "date",
                        "gmv_local",
                        "gr_local",
                        "refund_local",
                        "spend_ad",
                        "spend_other_ad",
                        "ad_gr_ad",
                        "attr_share",
                        "is_promo",
                        None,
                    ],
                    ["2026/1/2", "1,000.5", "1,100.0", "-", "50", "N/A", "null", "94.1%", 1, "ignored"],
                    ["2026-01-01", 500, "NaN", "", None, 5.0, "NaN", 0.5, None, None],
                    [None, None, None, None, None, None, None, None, None, None],
                ]
            },
        )
        adapter = ExcelCsvAdapter()
        tbl, audit = adapter.load_excel(fp, local_currency="thb", ad_currency="usd")

        assert tbl.local_currency == "THB"
        assert tbl.ad_currency == "USD"
        assert audit.rows_loaded == 2
        assert audit.missing_optional_columns == []
        # Sorted ascending by date
        r1, r2 = tbl.rows
        assert r1.date == date(2026, 1, 1)
        assert r1.gr_local is None
        assert r1.refund_local is None
        assert r1.spend_ad is None
        assert r1.spend_other_ad == 5.0
        assert r1.ad_gr_ad is None
        assert r1.attr_share == pytest.approx(0.5)
        assert r1.is_promo == 0

        assert r2.date == date(2026, 1, 2)
        assert r2.gmv_local == pytest.approx(1000.5)
        assert r2.gr_local == pytest.approx(1100.0)
        assert r2.refund_local is None
        assert r2.spend_ad == pytest.approx(50.0)
        assert r2.spend_other_ad == 0.0
        assert r2.ad_gr_ad is None
        assert r2.attr_share == pytest.approx(0.941)
        assert r2.is_promo == 1

    def test_promo_calendar_gbk_fallback_and_ignores_spend_bounds(self, tmp_path: Path) -> None:
        csv_path = tmp_path / "promo_gbk.csv"
        content = (
            "date,day_type,spend_lo,spend_hi\n"
            "2026-02-01,大促,100,500\n"
            "2026-02-02,Promo,,\n"
            "2026-02-03,,,\n"
            "2026-02-04,1,,\n"
            "2026-02-05,normal,,\n"
        )
        csv_path.write_bytes(content.encode("gbk"))
        adapter = ExcelCsvAdapter()
        promo = adapter.load_promo_calendar(csv_path)

        assert promo == {
            date(2026, 2, 1): 1,
            date(2026, 2, 2): 1,
            date(2026, 2, 3): 1,
            date(2026, 2, 4): 1,
            date(2026, 2, 5): 0,
        }

    def test_merge_tables_currency_mismatch_and_empty(self) -> None:
        adapter = ExcelCsvAdapter()
        with pytest.raises(ValueError, match="empty"):
            adapter.merge_tables([])

        t1 = RawCanonicalTable(
            store_id="S1",
            local_currency="VND",
            ad_currency="USD",
            rows=[CanonicalDailyRow(date=date(2026, 1, 1), gmv_local=100.0)],
        )
        t2 = RawCanonicalTable(
            store_id="S1",
            local_currency="THB",
            ad_currency="USD",
            rows=[CanonicalDailyRow(date=date(2026, 1, 2), gmv_local=200.0)],
        )
        with pytest.raises(ValueError, match="Currency mismatch"):
            adapter.merge_tables([t1, t2])

    def test_merge_tables_overlap_precedence(self) -> None:
        adapter = ExcelCsvAdapter()
        t1 = RawCanonicalTable(
            store_id="S1",
            local_currency="VND",
            ad_currency="USD",
            rows=[
                CanonicalDailyRow(
                    date=date(2026, 1, 1),
                    gmv_local=100.0,
                    gr_local=120.0,
                    spend_ad=10.0,
                    spend_other_ad=3.0,
                    attr_share=0.8,
                    is_promo=1,
                )
            ],
        )
        t2 = RawCanonicalTable(
            store_id="S1",
            local_currency="VND",
            ad_currency="USD",
            rows=[
                CanonicalDailyRow(
                    date=date(2026, 1, 1),
                    gmv_local=105.0,
                    gr_local=None,
                    spend_ad=12.0,
                    spend_other_ad=0.0,
                    attr_share=None,
                    is_promo=0,
                )
            ],
        )
        merged = adapter.merge_tables([t1, t2])
        r = merged.rows[0]
        assert r.gmv_local == 105.0
        assert r.gr_local == 120.0
        assert r.spend_ad == 12.0
        assert r.spend_other_ad == 3.0
        assert r.attr_share == 0.8
        assert r.is_promo == 1


class TestAnonymizer:
    def test_anonymize_table_scales_only_monetary_fields(self) -> None:
        tbl = RawCanonicalTable(
            store_id="RealStore",
            local_currency="VND",
            ad_currency="USD",
            rows=[
                CanonicalDailyRow(
                    date=date(2025, 12, 1),
                    gmv_local=1000.0,
                    gr_local=1200.0,
                    refund_local=50.0,
                    spend_ad=100.0,
                    spend_other_ad=20.0,
                    ad_gr_ad=80.0,
                    attr_share=0.941,
                    is_promo=1,
                ),
                CanonicalDailyRow(
                    date=date(2025, 12, 2),
                    gmv_local=500.0,
                    gr_local=None,
                    refund_local=None,
                    spend_ad=None,
                    spend_other_ad=0.0,
                    ad_gr_ad=None,
                    attr_share=None,
                    is_promo=0,
                ),
            ],
        )
        c = 0.25
        anon = anonymize_table(tbl, scale_factor=c, store_alias="Store_Alpha")

        assert anon.store_id == "Store_Alpha"
        assert anon.local_currency == "VND"
        assert anon.ad_currency == "USD"
        r0, r1 = anon.rows
        assert r0.date == date(2025, 12, 1)
        assert r0.gmv_local == pytest.approx(250.0)
        assert r0.gr_local == pytest.approx(300.0)
        assert r0.refund_local == pytest.approx(12.5)
        assert r0.spend_ad == pytest.approx(25.0)
        assert r0.spend_other_ad == pytest.approx(5.0)
        assert r0.ad_gr_ad == pytest.approx(20.0)
        assert r0.attr_share == pytest.approx(0.941)
        assert r0.is_promo == 1
        # Ratios strictly invariant
        assert (r0.spend_ad / r0.gmv_local) == pytest.approx(0.1)
        assert (r0.gr_local / r0.gmv_local) == pytest.approx(1.2)

        assert r1.gmv_local == pytest.approx(125.0)
        assert r1.gr_local is None
        assert r1.refund_local is None
        assert r1.spend_ad is None
        assert r1.ad_gr_ad is None
        assert r1.attr_share is None
        assert r1.is_promo == 0

    def test_anonymize_policy_never_scales_ratios_or_rates(self) -> None:
        policy = StorePolicyConfig(
            store_id="RealStore",
            local_currency="VND",
            ad_currency="USD",
            target_fee_ratio=0.12,
            target_gmv_ref=10000.0,
            target_gmv_currency="USD",
            monthly_budget_quota=1500.0,
            monthly_budget_quota_ratio=0.15,
            remaining_approved_cap=800.0,
            budget_currency="USD",
            fallback_fx_rate=26300.0,
            platform_roi_cap=25.0,
            deduct_refund_in_gmv=True,
        )
        anon = anonymize_policy(policy, scale_factor=2.0, store_alias="Store_Beta")

        assert anon.store_id == "Store_Beta"
        assert anon.target_gmv_ref == pytest.approx(20000.0)
        assert anon.monthly_budget_quota == pytest.approx(3000.0)
        assert anon.remaining_approved_cap == pytest.approx(1600.0)
        # Dimensionless ratios / rates untouched
        assert anon.target_fee_ratio == pytest.approx(0.12)
        assert anon.monthly_budget_quota_ratio == pytest.approx(0.15)
        assert anon.platform_roi_cap == pytest.approx(25.0)
        assert anon.fallback_fx_rate == pytest.approx(26300.0)
        assert anon.target_gmv_currency == "USD"
        assert anon.budget_currency == "USD"
        assert anon.deduct_refund_in_gmv is True

    def test_anonymize_overrides_scales_g0_and_ref_spend_only(self) -> None:
        ov = ScenarioOverrides(
            promo_multiplier=1.35,
            slope_multipliers={"lo": 0.4, "mid": 0.7, "hi": 1.0},
            l0_manual_scenarios=[L0ScenarioPoint(g0=100.0, m=4.5)],
            l0_reference_daily_spend=25.0,
        )
        anon = anonymize_overrides(ov, scale_factor=0.5)

        assert anon.promo_multiplier == pytest.approx(1.35)
        assert anon.slope_multipliers == {"lo": 0.4, "mid": 0.7, "hi": 1.0}
        assert anon.l0_manual_scenarios == [L0ScenarioPoint(g0=50.0, m=4.5)]
        assert anon.l0_reference_daily_spend == pytest.approx(12.5)

    @pytest.mark.parametrize("bad_factor", [0.0, -1.0, float("nan"), float("inf"), float("-inf"), True])
    def test_invalid_scale_factor_rejected(self, bad_factor: float) -> None:
        tbl = RawCanonicalTable(
            store_id="S1",
            local_currency="VND",
            ad_currency="USD",
            rows=[CanonicalDailyRow(date=date(2026, 1, 1), gmv_local=10.0)],
        )
        policy = StorePolicyConfig(
            store_id="S1",
            local_currency="VND",
            ad_currency="USD",
            target_fee_ratio=0.1,
        )
        with pytest.raises(ValueError, match="scale_factor"):
            anonymize_table(tbl, bad_factor)
        with pytest.raises(ValueError, match="scale_factor"):
            anonymize_policy(policy, bad_factor)
        with pytest.raises(ValueError, match="scale_factor"):
            anonymize_overrides(ScenarioOverrides(), bad_factor)


class TestPreCleaningF14ToF16AndLoadCsv:
    def test_f14_currency_symbols_stripped_and_negative_rejected(self, tmp_path: Path) -> None:
        fp = _make_workbook(
            tmp_path / "f14_currency.xlsx",
            {
                "数据源": [
                    [
                        "date",
                        "gmv_local",
                        "gr_local",
                        "refund_local",
                        "spend_ad",
                        "spend_other_ad",
                        "ad_gr_ad",
                        "attr_share",
                    ],
                    [
                        "2026-01-01",
                        "1,200,000 ₫",
                        "1,350,000₫",
                        "฿ 5,000",
                        "US$ 45.50",
                        "S$ 2.50",
                        "$ 400.25",
                        "92.5%",
                    ],
                    [
                        "2026-01-02",
                        "Rp 500,000",
                        "RM 600,000",
                        "₱ 10",
                        "¥ 120",
                        "￥ 5",
                        "€ 300",
                        "£ 0.5",
                    ],
                ]
            },
        )
        adapter = ExcelCsvAdapter()
        tbl, audit = adapter.load_excel(fp)

        assert audit.rows_loaded == 2
        r0, r1 = tbl.rows
        assert r0.gmv_local == pytest.approx(1200000.0)
        assert r0.gr_local == pytest.approx(1350000.0)
        assert r0.refund_local == pytest.approx(5000.0)
        assert r0.spend_ad == pytest.approx(45.50)
        assert r0.spend_other_ad == pytest.approx(2.50)
        assert r0.ad_gr_ad == pytest.approx(400.25)
        assert r0.attr_share == pytest.approx(0.925)
        assert r1.gmv_local == pytest.approx(500000.0)
        assert r1.gr_local == pytest.approx(600000.0)
        assert r1.spend_ad == pytest.approx(120.0)
        assert r1.spend_other_ad == pytest.approx(5.0)
        assert r1.ad_gr_ad == pytest.approx(300.0)
        assert r1.attr_share == pytest.approx(0.5)

        neg_fp = tmp_path / "f14_negative.csv"
        neg_fp.write_text("date,gmv_local,spend_ad\n2026-01-01,100,-$12.50\n", encoding="utf-8")
        with pytest.raises(ValueError):
            adapter.load_csv(neg_fp)

        neg_gmv_fp = tmp_path / "f14_negative_gmv.csv"
        neg_gmv_fp.write_text("date,gmv_local,spend_ad\n2026-01-01,- US$ 100,10\n", encoding="utf-8")
        with pytest.raises(ValueError):
            adapter.load_csv(neg_gmv_fp)

    def test_f15_excel_error_tokens_optional_vs_required(self, tmp_path: Path) -> None:
        fp = tmp_path / "f15_optional.csv"
        fp.write_text(
            "date,gmv_local,gr_local,refund_local,spend_ad,spend_other_ad,ad_gr_ad,attr_share,is_promo\n"
            "2026-01-01,1000,#DIV/0!,#VALUE!,#n/a,#REF!,#NAME?,#NUM!,#NULL!\n",
            encoding="utf-8",
        )
        adapter = ExcelCsvAdapter()
        tbl, audit = adapter.load_csv(fp)

        assert audit.rows_loaded == 1
        r0 = tbl.rows[0]
        assert r0.gmv_local == pytest.approx(1000.0)
        assert r0.gr_local is None
        assert r0.refund_local is None
        assert r0.spend_ad is None
        assert r0.spend_other_ad == 0.0
        assert r0.ad_gr_ad is None
        assert r0.attr_share is None
        assert r0.is_promo == 0

        req_date_fp = tmp_path / "f15_bad_date.csv"
        req_date_fp.write_text("date,gmv_local\n#N/A,100\n", encoding="utf-8")
        with pytest.raises(ValueError, match=r"Row 2.*date"):
            adapter.load_csv(req_date_fp)

        req_gmv_fp = tmp_path / "f15_bad_gmv.csv"
        req_gmv_fp.write_text("date,gmv_local\n2026-01-01,#DIV/0!\n", encoding="utf-8")
        with pytest.raises(ValueError, match=r"Row 2.*gmv_local"):
            adapter.load_csv(req_gmv_fp)

    def test_f16_full_width_spaces_nbsp_and_explicit_date_format(self, tmp_path: Path) -> None:
        fp = _make_workbook(
            tmp_path / "f16_dirty.xlsx",
            {
                "数据源": [
                    ["\u3000date\xa0", "\u3000gmv_local\u3000", "\xa0spend_ad\u3000", "\u3000attr_share"],
                    ["\u300001/15/2026\xa0", "\u30001,500\u3000", "$\xa025.0\u3000", "\u300080.0%\xa0"],
                ]
            },
        )
        adapter = ExcelCsvAdapter()

        # Without explicit date_format, ambiguous MM/DD/YYYY must fail
        with pytest.raises(ValueError, match="Cannot parse date value"):
            adapter.load_excel(fp)

        tbl, audit = adapter.load_excel(fp, date_format="%m/%d/%Y")
        assert audit.rows_loaded == 1
        r0 = tbl.rows[0]
        assert r0.date == date(2026, 1, 15)
        assert r0.gmv_local == pytest.approx(1500.0)
        assert r0.spend_ad == pytest.approx(25.0)
        assert r0.attr_share == pytest.approx(0.8)

    def test_load_csv_utf8_sig_and_gbk(self, tmp_path: Path) -> None:
        adapter = ExcelCsvAdapter()

        utf8_fp = tmp_path / "daily_utf8_bom.csv"
        utf8_content = (
            "日期,单日GMV,广告支出,is_promo\n"
            "2026-03-02,200,20,大促\n"
            "2026-03-01,100,10,日常\n"
        )
        utf8_fp.write_bytes(utf8_content.encode("utf-8-sig"))
        tbl_u, audit_u = adapter.load_csv(utf8_fp, store_id="CSV_UTF8")
        assert tbl_u.store_id == "CSV_UTF8"
        assert audit_u.rows_loaded == 2
        assert [r.date for r in tbl_u.rows] == [date(2026, 3, 1), date(2026, 3, 2)]
        assert tbl_u.rows[0].is_promo == 0
        assert tbl_u.rows[1].is_promo == 1

        gbk_fp = tmp_path / "daily_gbk.csv"
        gbk_content = (
            "日期,单日GMV,广告支出,is_promo\n"
            "2026-03-01,300,30,大促\n"
        )
        gbk_fp.write_bytes(gbk_content.encode("gbk"))
        tbl_g, audit_g = adapter.load_csv(gbk_fp, store_id="CSV_GBK", local_currency="thb")
        assert tbl_g.store_id == "CSV_GBK"
        assert tbl_g.local_currency == "THB"
        assert audit_g.rows_loaded == 1
        assert tbl_g.rows[0].gmv_local == pytest.approx(300.0)
        assert tbl_g.rows[0].spend_ad == pytest.approx(30.0)
        assert tbl_g.rows[0].is_promo == 1

