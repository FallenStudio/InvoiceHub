"""Tests for AUTO-05 Cost Analysis -> Invoicing task package preview & official template export."""
from __future__ import annotations

import base64
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from invoice_hub.api.app import create_app
from test_company_views import _company, _sync
from test_invoicing_templates import (
    synthetic_official_batch_template,
    synthetic_official_detail_template,
)
from test_summary_and_costs import _xml_invoice

CODE_GOODS = "1060201070000000000"


def _write_invoice(root, folder, number, day, qty, amount, tax, spec="12E", name="螺纹钢"):
    number = number.zfill(20)
    text = _xml_invoice(
        number,
        "甲公司" if folder == "开具发票" else "合成供应方",
        "甲公司",
        [(spec, qty, amount, tax, name)],
    )
    path = root / folder / f"{number}.xml"
    path.write_text(text.replace("2026-06-30", day), encoding="utf-8")
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda *a, **kw: None,
    )
    app = create_app(tmp_path)
    client = TestClient(app)
    root = tmp_path / "合成公司"
    for folder in ("成本发票", "开具发票"):
        (root / folder).mkdir(parents=True)
    cid = _company(client, root, taxpayer_periods=[{"effective_from": "2020-01", "taxpayer_type": "general"}])
    # 12E: purchased 20, sold 8 -> remaining 12
    _write_invoice(root, "成本发票", "1", "2026-06-03", "10", "1000", "130", spec="12E")
    _write_invoice(root, "成本发票", "2", "2026-07-02", "10", "2000", "260", spec="12E")
    _write_invoice(root, "开具发票", "3", "2026-06-20", "8", "1500", "195", spec="12E")
    # 14E: purchased 10, sold 0 -> remaining 10
    _write_invoice(root, "成本发票", "4", "2026-07-05", "10", "1800", "234", spec="14E")
    for folder in ("成本发票", "开具发票"):
        _sync(app, root / folder)
    base = f"/api/v1/companies/{cid}/cost-analysis/v2"
    stock = client.get(f"{base}/stock-invoicing", params={"pricing_date": "2026-07-31"}).json()
    by_spec = {row["spec"]: row for row in stock["items"]}
    return app, client, root, cid, base, by_spec


def _valid_payload(by_spec, **extra):
    base = {
        "pricing_date": "2026-07-31",
        "invoice_type": "special",
        "price_mode": "tax_exclusive",
        "serial": "INV20260731001",
        "buyer_name": "合成买方有限公司",
        "buyer_tax_id": "91320000000000001X",
        "available_credit": "50000.00",
        "credit_basis": "total_with_tax",
        "taxpayer_status": "general",
        "remark": "合成桥接备注",
        "lines": [
            {
                "key": by_spec["12E"]["key"],
                "quantity": "5",
                "unit_price": "200.00",
                "tax_code": CODE_GOODS,
                "rate_kind": "taxable",
                "tax_rate": "0.13",
                "discount_amount": "50.00",
            },
        ],
    }
    base.update(extra)
    return base


def test_preview_invoicing_package_computes_decimal_totals_and_warns_on_oversell(env):
    _, client, root, _, base, by_spec = env
    before_files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))

    res = client.post(f"{base}/invoicing-package/preview", json=_valid_payload(by_spec))
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["schema"] == "invoicehub.invoicing_task_package/1"
    assert data["blocked"] is False
    assert data["recommended_channel"] == "official_batch_template"
    assert data["skill_ref"].endswith("etax-batch-invoice-template/SKILL.md")
    # 5 * 200 - 50 discount = 950.00 net, 123.50 tax, 1073.50 gross
    assert data["totals"] == {"total_with_tax": "1073.50", "tax": "123.50", "amount_without_tax": "950.00"}
    assert data["stock_warnings"] == []
    assert "严禁自动点击" in data["safety_boundary"]

    # Overselling remaining stock (remaining is 12, requesting 15) emits explicit stock warning without mutating input
    over = client.post(
        f"{base}/invoicing-package/preview",
        json=_valid_payload(by_spec, lines=[{
            "key": by_spec["12E"]["key"], "quantity": "15", "unit_price": "200.00",
            "tax_code": CODE_GOODS, "rate_kind": "taxable", "tax_rate": "0.13",
        }]),
    )
    assert over.status_code == 200
    assert len(over.json()["stock_warnings"]) == 1
    assert "超过当前剩余未开库存 12" in over.json()["stock_warnings"][0]["message"]

    # Strictly read-only against company files
    after_files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    assert after_files == before_files


def test_preview_blocks_special_exempt_and_bad_code_with_three_layer_explanations(env):
    _, client, _, _, base, by_spec = env
    bad = _valid_payload(
        by_spec,
        available_credit="",
        lines=[{
            "key": by_spec["14E"]["key"], "quantity": "2", "unit_price": "100.00",
            "tax_code": "12345", "rate_kind": "exempt", "preferential_policy": "免税",
        }],
    )
    res = client.post(f"{base}/invoicing-package/preview", json=bad)
    assert res.status_code == 200
    data = res.json()
    assert data["blocked"] is True
    codes = {f["code"] for f in data["gate"]["findings"] if f["severity"] == "block"}
    assert {"INV-B01", "INV-B02", "INV-B03"} <= codes
    assert all(f["explanation"]["beginner"] and f["explanation"]["intermediate"] for f in data["gate"]["findings"])


def test_export_template_fills_official_pt20260401_and_mx20250501_and_refuses_blocked(env):
    _, client, _, _, base, by_spec = env
    payload = _valid_payload(by_spec)

    # 1. pt:20260401 batch template auto-detected & filled
    batch_b64 = base64.b64encode(synthetic_official_batch_template()).decode("ascii")
    res_batch = client.post(
        f"{base}/invoicing-package/export-template",
        json={**payload, "template_mode": "auto", "template_base64": batch_b64},
    )
    assert res_batch.status_code == 200, res_batch.text
    assert res_batch.headers["x-invoicehub-template-version"] == "pt:20260401"
    assert res_batch.headers["x-invoicehub-template-kind"] == "batch_issue"
    wb_b = load_workbook(io.BytesIO(res_batch.content))
    assert wb_b["1-发票基本信息"]["A4"].value == "INV20260731001"
    assert wb_b["1-发票基本信息"]["D4"].value == "否"
    assert wb_b["2-发票明细信息"]["H4"].value == "1000.00"
    assert wb_b["2-发票明细信息"]["J4"].value == "50.00"
    assert wb_b["2-发票明细信息"]["J4"].number_format == "@"

    # 2. mx;20250501 detail template auto-detected, strips *short*, folds discount
    detail_b64 = base64.b64encode(synthetic_official_detail_template()).decode("ascii")
    res_det = client.post(
        f"{base}/invoicing-package/export-template",
        json={
            **payload,
            "lines": [{**payload["lines"][0], "item_name": "*黑色金属*螺纹钢"}],
            "template_mode": "auto",
            "template_base64": detail_b64,
        },
    )
    assert res_det.status_code == 200, res_det.text
    assert res_det.headers["x-invoicehub-template-version"] == "mx;20250501"
    assert res_det.headers["x-invoicehub-template-kind"] == "blue_detail"
    wb_d = load_workbook(io.BytesIO(res_det.content))
    assert wb_d["1-明细模板"]["A4"].value == "螺纹钢"
    assert wb_d["1-明细模板"]["I4"].value == "50.00"

    # 3. Blocked draft must refuse with 422 and never return an xlsx
    blocked_res = client.post(
        f"{base}/invoicing-package/export-template",
        json={**payload, "available_credit": "10.00", "template_mode": "auto", "template_base64": batch_b64},
    )
    assert blocked_res.status_code == 422
    assert blocked_res.json()["error"]["code"] == "INVOICING_TEMPLATE_REFUSED"
    assert any(f["code"] == "INV-B03" for f in blocked_res.json()["findings"])

    # 4. Cross-origin request must be rejected by _require_same_origin_write
    cross = client.post(
        f"{base}/invoicing-package/preview",
        json=payload,
        headers={"Origin": "https://evil.example"},
    )
    assert cross.status_code == 403
