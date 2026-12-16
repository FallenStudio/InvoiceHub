"""Tests for COST-08 stock-vs-invoicing 4-state reconciliation and COST-05 contract price deviation."""
from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.services.company_costs import CompanyCostService
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.cost_pricing import calculate_price, normalize_rule
from invoice_hub.services.cost_reconciliation import (
    STOCK_INVOICING_FILE,
    CostStockInvoicingService,
)
from test_company_views import _company, _sync
from test_summary_and_costs import _xml_invoice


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
    # Item A (12E): purchased 20, sold 8
    _write_invoice(root, "成本发票", "1", "2026-06-03", "10", "1000", "130", spec="12E")
    _write_invoice(root, "成本发票", "2", "2026-07-02", "10", "2000", "260", spec="12E")
    _write_invoice(root, "开具发票", "3", "2026-06-20", "5", "700", "91", spec="12E")
    _write_invoice(root, "开具发票", "4", "2026-07-20", "3", "800", "104", spec="12E")
    # Item B (14E): purchased 10 in July, no sales yet
    _write_invoice(root, "成本发票", "5", "2026-07-05", "10", "1800", "234", spec="14E")
    for folder in ("成本发票", "开具发票"):
        _sync(app, root / folder)
    base = f"/api/v1/companies/{cid}/cost-analysis/v2"
    return app, client, root, cid, base


def _read_stock(client, base, on="2026-07-31"):
    res = client.get(f"{base}/stock-invoicing", params={"pricing_date": on})
    assert res.status_code == 200, res.text
    return res.json()


def _save_estimates(client, base, view, estimates):
    body = {
        "revision": view["revision"],
        "source_revision": view["source_revision"],
        "pricing_date": view["pricing_date"],
        "estimates": estimates,
    }
    prev = client.post(f"{base}/stock-invoicing/preview", json=body)
    assert prev.status_code == 200, prev.text
    saved = client.put(
        f"{base}/stock-invoicing",
        json={**body, "preview_hash": prev.json()["preview_hash"], "confirm": True},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def test_four_state_reconciliation_alert_ack_and_auto_recovery(env):
    app, client, root, _cid, base = env
    view = _read_stock(client, base)
    by_spec = {row["spec"]: row for row in view["items"]}
    key_a, key_b = by_spec["12E"]["key"], by_spec["14E"]["key"]

    # Initial states: 12E has sales <= purchases and no manual estimate (actual_only, no alert);
    # 14E has neither manual estimate nor sales (unissued).
    assert by_spec["12E"]["state"] == "actual_only"
    assert by_spec["12E"]["effective_issued_quantity"] == "8"
    assert by_spec["12E"]["remaining_quantity"] == "12"
    assert by_spec["12E"]["highlight_danger"] is False
    assert by_spec["14E"]["state"] == "unissued"
    assert by_spec["14E"]["effective_issued_quantity"] == "0"
    assert by_spec["14E"]["remaining_quantity"] == "10"
    assert view["unacknowledged_alerts"] == []
    assert not (root / STOCK_INVOICING_FILE).exists()

    # 1. State 1 (estimate_only): pre-invoice manual estimate on 14E = 6 -> remaining = 4, no alert.
    saved = _save_estimates(client, base, view, {key_b: "6"})
    row_b = {row["spec"]: row for row in saved["items"]}["14E"]
    assert row_b["state"] == "estimate_only" and row_b["state_label"] == "手填预估"
    assert row_b["effective_issued_quantity"] == "6" and row_b["effective_source"] == "manual_estimate"
    assert row_b["remaining_quantity"] == "4"
    assert row_b["highlight_danger"] is False
    assert saved["unacknowledged_alerts"] == []

    # 2. State 3a (mismatch: manual_more): 4 tons of 14E invoiced -> est(6) != out(4) -> alert!
    _write_invoice(root, "开具发票", "6", "2026-07-22", "4", "900", "117", spec="14E")
    _sync(app, root / "开具发票")
    mismatch_view = _read_stock(client, base)
    row_b = {row["spec"]: row for row in mismatch_view["items"]}["14E"]
    assert row_b["state"] == "mismatch" and row_b["mismatch_reason"] == "manual_more"
    assert row_b["quantity_difference"] == "-2"
    assert row_b["highlight_danger"] is True and row_b["alert_pending"] is True
    assert len(mismatch_view["unacknowledged_alerts"]) == 1
    fp1 = mismatch_view["unacknowledged_alerts"][0]["diff_fingerprint"]

    # User acknowledges the discrepancy: popup silenced on reload, but red highlight stays!
    ack = client.post(
        f"{base}/stock-invoicing/acknowledge",
        json={
            "revision": mismatch_view["revision"],
            "source_revision": mismatch_view["source_revision"],
            "pricing_date": mismatch_view["pricing_date"],
            "fingerprints": {key_b: fp1},
            "confirm": True,
        },
    )
    assert ack.status_code == 200, ack.text
    acked_view = _read_stock(client, base)
    row_b = {row["spec"]: row for row in acked_view["items"]}["14E"]
    assert acked_view["unacknowledged_alerts"] == []
    assert row_b["alert_acknowledged"] is True and row_b["alert_pending"] is False
    assert row_b["highlight_danger"] is True

    # 3. Discrepancy changes (3 more tons invoiced -> out=7 > est=6, sales_more): new fingerprint alerts again!
    _write_invoice(root, "开具发票", "7", "2026-07-24", "3", "680", "88.40", spec="14E")
    _sync(app, root / "开具发票")
    sales_more_view = _read_stock(client, base)
    row_b = {row["spec"]: row for row in sales_more_view["items"]}["14E"]
    assert row_b["state"] == "mismatch" and row_b["mismatch_reason"] == "sales_more"
    assert row_b["quantity_difference"] == "1"
    assert len(sales_more_view["unacknowledged_alerts"]) == 1
    assert sales_more_view["unacknowledged_alerts"][0]["diff_fingerprint"] != fp1

    # 4. State 2 (auto_reconciled): user updates manual estimate to 9, acknowledges, then 2-ton invoice arrives -> 9 == 9 <= 10!
    est9 = _save_estimates(client, base, sales_more_view, {key_b: "9"})
    fp_est9 = est9["unacknowledged_alerts"][0]["diff_fingerprint"]
    assert client.post(
        f"{base}/stock-invoicing/acknowledge",
        json={
            "revision": est9["revision"],
            "source_revision": est9["source_revision"],
            "pricing_date": est9["pricing_date"],
            "fingerprints": {key_b: fp_est9},
            "confirm": True,
        },
    ).status_code == 200
    _write_invoice(root, "开具发票", "8", "2026-07-26", "2", "450", "58.50", spec="14E")
    _sync(app, root / "开具发票")
    reconciled_view = _read_stock(client, base)
    row_b = {row["spec"]: row for row in reconciled_view["items"]}["14E"]
    assert row_b["state"] == "auto_reconciled" and row_b["state_label"] == "销项已核对"
    assert row_b["effective_issued_quantity"] == "9" and row_b["effective_source"] == "sales_invoices"
    assert row_b["remaining_quantity"] == "1"
    assert row_b["highlight_danger"] is False and row_b["alert_pending"] is False
    assert reconciled_view["unacknowledged_alerts"] == []

    # 5. Rule 4 oversold without manual estimate on 12E (out jumps from 8 to 23 > in=20) & recovery on new purchase.
    _write_invoice(root, "开具发票", "9", "2026-07-27", "15", "3500", "455", spec="12E")
    _sync(app, root / "开具发票")
    oversold_view = _read_stock(client, base)
    row_a = {row["spec"]: row for row in oversold_view["items"]}["12E"]
    assert row_a["estimated_quantity"] is None
    assert row_a["state"] == "oversold" and row_a["state_label"] == "销项卖超"
    assert row_a["remaining_quantity"] == "-3"
    assert row_a["highlight_danger"] is True and row_a["alert_pending"] is True
    assert any(a["key"] == key_a for a in oversold_view["unacknowledged_alerts"])

    # Supplementary purchase invoice arrives (in becomes 25 >= out=23) -> auto recovers to actual_only!
    _write_invoice(root, "成本发票", "10", "2026-07-28", "5", "950", "123.50", spec="12E")
    _sync(app, root / "成本发票")
    recovered_view = _read_stock(client, base)
    row_a = {row["spec"]: row for row in recovered_view["items"]}["12E"]
    assert row_a["state"] == "actual_only" and row_a["remaining_quantity"] == "2"
    assert row_a["highlight_danger"] is False and recovered_view["unacknowledged_alerts"] == []


def test_estimates_strictly_isolated_from_margin_book_vouchers_and_v1_snapshots(env):
    app, client, root, cid, base = env
    app.state.invoice_hub.update_settings({"watch_dir": str(root / "成本发票")})
    v1_initial = client.get("/api/v1/cost-analysis").json()
    key_a = v1_initial["invoice_reference"][0]["key"]
    assert client.post(
        "/api/v1/cost-analysis/reference-status",
        json={"items": [{"key": key_a, "invoiced_quantity": "2", "reference_markup_rate_percent": "12"}]},
    ).status_code == 200

    v1_before = client.get("/api/v1/cost-analysis").json()
    v1_xlsx_sha = hashlib.sha256((root / "成本发票" / "成本发票汇总.xlsx").read_bytes()).hexdigest()
    v1_json_bytes = (root / "成本发票" / "成本开票状态.json").read_bytes()
    v2_before = client.get(base, params={"pricing_date": "2026-07-31"}).json()
    margin_before = client.get(f"{base}/analysis", params={"start": "2026-06", "end": "2026-07"}).json()

    # Save wildly different manual estimates (including mismatch against 12E's actual 8).
    stock_view = _read_stock(client, base)
    by_spec = {row["spec"]: row for row in stock_view["items"]}
    saved = _save_estimates(client, base, stock_view, {by_spec["12E"]["key"]: "19", by_spec["14E"]["key"]: "7.5"})
    assert saved["changed"] is True
    assert len(saved["unacknowledged_alerts"]) == 1

    # Verify zero change to v1 snapshot, v1 files, V2 snapshot/book reconciliation, and V2 margin analysis.
    assert (root / "成本发票" / "成本开票状态.json").read_bytes() == v1_json_bytes
    assert hashlib.sha256((root / "成本发票" / "成本发票汇总.xlsx").read_bytes()).hexdigest() == v1_xlsx_sha
    assert client.get("/api/v1/cost-analysis").json()["invoice_reference"] == v1_before["invoice_reference"]
    v2_after = client.get(base, params={"pricing_date": "2026-07-31"}).json()
    assert v2_after["revision"] == v2_before["revision"]
    assert v2_after["book_reconciliation"] == v2_before["book_reconciliation"]
    assert v2_after["inventory"] == v2_before["inventory"]
    assert client.get(f"{base}/analysis", params={"start": "2026-06", "end": "2026-07"}).json() == margin_before


def test_concurrency_cas_cutoff_preservation_and_corrupt_state_protection(env):
    app, client, root, cid, base = env
    view_july = _read_stock(client, base, "2026-07-31")
    by_spec = {row["spec"]: row for row in view_july["items"]}
    key_a, key_b = by_spec["12E"]["key"], by_spec["14E"]["key"]

    # Save estimate on July-only item 14E, then edit 12E at June cutoff -> 14E estimate must remain intact!
    _save_estimates(client, base, view_july, {key_b: "6"})
    view_june = _read_stock(client, base, "2026-06-15")
    assert [r["spec"] for r in view_june["items"]] == ["12E"]
    _save_estimates(client, base, view_june, {key_a: "4"})
    reread_july = _read_stock(client, base, "2026-07-31")
    assert reread_july["estimates"] == dict(sorted({key_a: "4", key_b: "6"}.items()))

    # Competing saves: exactly one winner, loser gets 409.
    body = {
        "revision": reread_july["revision"],
        "source_revision": reread_july["source_revision"],
        "pricing_date": "2026-07-31",
        "estimates": {key_a: "5", key_b: "6"},
    }
    prev = client.post(f"{base}/stock-invoicing/preview", json=body).json()
    put_body = {**body, "preview_hash": prev["preview_hash"], "confirm": True}
    assert client.put(f"{base}/stock-invoicing", json={**put_body, "preview_hash": "0" * 64}).status_code == 409
    assert client.put(f"{base}/stock-invoicing", json={**put_body, "confirm": False}).status_code == 422

    service = CostStockInvoicingService(CompanyCostService(app.state.invoice_hub.company_views))

    def attempt():
        try:
            return service.save(cid, put_body)["revision"]
        except CompanyRegistryError as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: attempt(), range(2))) == [3, 409]

    # Corrupt file fails closed without replacement.
    state_file = root / STOCK_INVOICING_FILE
    broken = '{"version":1,"revision":1,"company_id":"wrong","stock_invoicing":{}}'
    state_file.write_text(broken, encoding="utf-8")
    assert client.get(f"{base}/stock-invoicing").status_code == 422
    assert state_file.read_text(encoding="utf-8") == broken


def test_contract_price_deviation_percentage_and_quote_archive_compatibility(env):
    _app, client, _root, _cid, base = env
    # Direct unit verification: net & gross contract comparison without altering quoted amounts.
    base_quote = calculate_price(Decimal("100"), "2", "13", normalize_rule({"scope": "company", "kind": "markup", "value": "8"}))
    assert "contract_reference" not in base_quote

    with_net = calculate_price(
        Decimal("100"),
        "2",
        "13",
        normalize_rule({"scope": "company", "kind": "markup", "value": "8"}),
        contract_reference={"unit_price": "100", "price_basis": "net"},
    )
    assert with_net["net_unit_price"] == "108.00" and with_net["gross_amount"] == base_quote["gross_amount"]
    assert with_net["contract_reference"] == {
        "unit_price": "100.00",
        "price_basis": "net",
        "compared_unit_price": "108.00",
        "difference_unit_price": "8.00",
        "deviation_percent": "8.00",
    }
    assert any("+8.00%" in step for step in with_net["steps"])

    # API quote + archive compatibility with gross contract reference.
    snap = client.get(base, params={"pricing_date": "2026-07-31"}).json()
    key_a = next(row["key"] for row in snap["items"] if row["spec"] == "12E")
    req = {
        "revision": snap["revision"],
        "pricing_date": "2026-07-31",
        "customer": "甲公司",
        "lines": [{"key": key_a, "quantity": "2", "contract_reference": {"unit_price": "200", "price_basis": "gross"}}],
    }
    quoted = client.post(f"{base}/quote", json=req)
    assert quoted.status_code == 200, quoted.text
    q_row = quoted.json()["items"][0]
    assert q_row["contract_reference"]["price_basis"] == "gross"
    assert q_row["contract_reference"]["deviation_percent"] == "4.96"  # 209.91 vs 200.00 -> +4.96%

    # Archive & XLSX export succeed with contract_reference included.
    rec_prev = client.post(
        f"{base}/records/preview",
        json={"kind": "quote", "records_revision": 0, "request": req},
    )
    assert rec_prev.status_code == 200, rec_prev.text
    rec_put = client.put(
        f"{base}/records/q-contract-1",
        json={
            "kind": "quote",
            "request": req,
            "records_revision": 0,
            "preview_hash": rec_prev.json()["preview_hash"],
            "confirm": True,
        },
    )
    assert rec_put.status_code == 200, rec_put.text
    rec_doc = client.get(f"{base}/records/q-contract-1").json()["record"]
    exported = client.post(
        f"{base}/records/q-contract-1/export",
        json={"confirm": True, "content_hash": rec_doc["content_hash"]},
    )
    assert exported.status_code == 200 and len(exported.content) > 1000

    # Zero or negative contract price rejected cleanly.
    bad = {**req, "lines": [{"key": key_a, "quantity": "2", "contract_reference": {"unit_price": "0", "price_basis": "net"}}]}
    assert client.post(f"{base}/quote", json=bad).status_code == 422


def test_draft_preview_binds_real_stock_and_never_mutates_company(env):
    app, client, root, cid, base = env
    view = _read_stock(client, base)
    url = f"/api/v1/companies/{cid}/invoicing/draft/preview"
    rows = {row["spec"]: row for row in view["items"]}
    key = rows["14E"]["key"]
    body = {k: view[k] for k in ("revision", "source_revision", "pricing_date")}
    body["selections"] = [{"key": key, "quantity": "2.500"}]

    def files():
        return {p: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).digest())
                for p in root.rglob("*") if p.is_file()}

    before = files()
    response = client.post(url, json=body, headers={"Origin": "http://testserver"})
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    result = response.json()
    assert result["stage"] == "selection_preview"
    assert result["missing_fields"] == ["buyer", "tax_code", "official_short_cat"]
    assert result["company_id"] == cid
    assert all(result[k] == body[k] for k in ("revision", "source_revision", "pricing_date"))
    assert result["lines"] == [{
        "source_key": key, "item_name": rows["14E"]["name"], "spec": "14E",
        "unit": rows["14E"]["unit"], "quantity": "2.500", "available_quantity": "10",
    }]
    assert client.post(url, json=body).json() == result
    assert client.post(url, json=body, headers={"Origin": "https://foreign.invalid"}).status_code == 403
    assert client.post(url, json=body, headers={"Origin": "https://testserver"}).status_code == 403
    duplicate = json.dumps(body).replace('"quantity":', '"quantity": "1", "quantity":')
    headers = {"Content-Type": "application/json; charset=utf-8"}
    assert client.post(url, content=json.dumps(body)).status_code == 415
    assert client.post(url, json=body, headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post(url, content=json.dumps(body), headers=headers).json() == result
    assert client.post(url, content=duplicate, headers=headers).status_code == 422
    assert client.post(url, content=b" " * (2 * 1024 * 1024 + 1), headers=headers).status_code == 413
    for patch in ({"buyer": "伪造"}, {"revision": True}, {"source_revision": ""},
                  {"pricing_date": ""}, {"pricing_date": "2026-02-30"},
                  {"selections": [{"key": rows["12E"]["key"], "quantity": 1}]},
                  {"selections": [{"key": key, "quantity": 1, "tax_code": "伪造"}]}):
        assert client.post(url, json={**body, **patch}).status_code == 422
    assert files() == before

    # Both epochs must be re-read independently, even when the selection key survives.
    _save_estimates(client, base, view, {key: "8"})
    conflict = client.post(url, json=body)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "COST_V2_CONFLICT"
    updated = _read_stock(client, base)
    body["revision"] = updated["revision"]
    assert client.post(url, json=body).json()["lines"][0]["available_quantity"] == "10"
    _write_invoice(root, "成本发票", "6", "2026-07-06", "2", "360", "46.8", spec="14E")
    _sync(app, root / "成本发票")
    assert client.post(url, json=body).status_code == 409
