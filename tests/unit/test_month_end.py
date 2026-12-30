"""Unit and API tests for read-only month-end settlement summary (H = 0)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.engine import summarize_month_end
from src.schemas import (
    InvalidDecisionDateError,
    RawCanonicalTable,
    StorePolicyConfig,
)

DEMO_DIR = Path(__file__).resolve().parents[2] / "data" / "demo_anonymized"


def _load_demo() -> tuple[RawCanonicalTable, StorePolicyConfig]:
    table = RawCanonicalTable.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_table.json").read_text(encoding="utf-8")
    )
    policy = StorePolicyConfig.model_validate_json(
        (DEMO_DIR / "store_alpha_sea_policy.json").read_text(encoding="utf-8")
    )
    return table, policy


def test_summarize_month_end_dec31() -> None:
    table, policy = _load_demo()
    res = summarize_month_end(table, date(2025, 12, 31), policy)

    assert res.decision_date == date(2025, 12, 31)
    assert res.month_total_days == 31
    assert res.obs_total_days == 31
    assert res.obs_spend > 0.0
    assert res.obs_gmv > 0.0
    assert isinstance(res.obs_fee_ratio, float)
    assert res.obs_fee_ratio == pytest.approx(res.obs_spend / res.obs_gmv, rel=1e-9)
    assert res.daily_spend_avg == pytest.approx(res.obs_spend / 31.0, rel=1e-9)
    assert res.achieved == (res.obs_fee_ratio <= policy.target_fee_ratio)
    assert res.fee_ratio_gap_pp == pytest.approx(
        (res.obs_fee_ratio - policy.target_fee_ratio) * 100.0, rel=1e-9
    )


def test_summarize_month_end_rejects_mid_month() -> None:
    table, policy = _load_demo()
    with pytest.raises(InvalidDecisionDateError):
        summarize_month_end(table, date(2025, 12, 30), policy)


def test_api_month_end_summary_and_evaluate_boundary() -> None:
    table, policy = _load_demo()
    client = TestClient(app)

    # POST /month-end-summary succeeds on 2025-12-31
    r_ok = client.post(
        "/month-end-summary",
        json={
            "table": table.model_dump(mode="json"),
            "decision_date": "2025-12-31",
            "policy": policy.model_dump(mode="json"),
        },
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["decision_date"] == "2025-12-31"
    assert body["month_total_days"] == 31
    assert body["obs_fee_ratio"] is not None
    assert body["achieved"] is not None

    # POST /month-end-summary rejects non-month-end date
    r_bad = client.post(
        "/month-end-summary",
        json={
            "table": table.model_dump(mode="json"),
            "decision_date": "2025-12-30",
            "policy": policy.model_dump(mode="json"),
        },
    )
    assert r_bad.status_code == 422
    assert r_bad.json()["error_code"] == "INVALID_DECISION_DATE"

    # Existing POST /evaluate contract MUST remain strict (422 on H = 0)
    r_eval = client.post(
        "/evaluate",
        json={
            "table": table.model_dump(mode="json"),
            "request": {
                "decision_date": "2025-12-31",
                "policy": policy.model_dump(mode="json"),
            },
        },
    )
    assert r_eval.status_code == 422
    assert r_eval.json()["error_code"] == "INVALID_DECISION_DATE"
