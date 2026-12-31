"""Synthetic wave 1 integration. No real company, portal or template files."""
import base64
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

from invoice_hub.services.cost_ledgers import sales_history
from invoice_hub.services.cost_reconciliation import STOCK_INVOICING_FILE
from invoice_hub.services.invoicing_plans import PROFILE_FILE
from test_company_views import _company, _tree
from test_cost_reconciliation import _read_stock, _save_estimates, _sync, _write_invoice
from test_cost_reconciliation import env as env
from test_invoicing_templates import synthetic_official_batch_template
from test_invoicing_workflow import BUYER, MAPPING, OTHER, approve, stage
from test_invoicing_workflow import flow as flow


def proposal(client, base):
    stock = _read_stock(client, base)
    key = next(r["key"] for r in stock["items"] if r["spec"] == "14E")
    line = {"key": key, "unit_price": "100", "quantity": "2", "tax_code": MAPPING["tax_code"], "tax_rate": "0.13"}
    invoice = {"serial": "A", "buyer_name": "甲公司", "buyer_tax_id": BUYER,
               "invoice_type": "special", "price_mode": "tax_exclusive",
               "available_credit": "5000", "credit_basis": "total_with_tax",
               "lines": [line, {**line, "quantity": "3"}]}
    return {**{k: stock[k] for k in ("revision", "source_revision", "pricing_date")},
            "invoices": [invoice], "limit": "350"}


def preview(client, base, body, status=200):
    response = client.post(base + "/invoicing-package/preview", json=body)
    assert response.status_code == status, response.text
    return response.json()


def command(client, base, body):
    result = preview(client, base, body)
    assert result["can_reserve"], result
    return {"package_hash": result["package_hash"], "request": body, "confirm": True}


def test_signed_weighted_history():
    def row(n, qty, amount, tax):
        return {"发票号码": str(n).zfill(20), "数量": qty, "金额(除税)": amount, "税金": tax, "开票日期": f"2026-07-0{n}"}
    rows = [row(1, "100", "1000", "130"), row(2, "0.1", "100", "13"), row(3, "-0.1", "-1", "-0.13")]
    result = sales_history(rows, Decimal("10"), {})
    assert result["red_invoice_count"] == 1 and result["needs_review"]
    assert result["net_average"] == "10.99"
    assert result["gross_average"] == "12.4187"
    assert result["actual_markup_percent"] == "9.90"
    assert result["ranges"]["net"] == {"min": "10", "max": "1000", "recent": "10"}
    for qty in ("-100", "-101", None):
        data = sales_history([*rows, row(4, qty, "-1000", "-130")], Decimal("10"), {})
        assert data["net_average"] is data["gross_average"] is data["actual_markup_percent"] is None


def test_ledger_views_basis_search_and_alias_isolation(flow, env):
    app, client, root, _, base = env
    send, profile, req, _ = flow
    key = req["lines"][0]["key"]
    before = _tree(root / "成本发票")
    active = app.state.invoice_hub.active_profile.id
    approve(send, {**profile, "items": {key: {**MAPPING, "search_alias": "14#主筋"}}})
    legal = send("draft/plan/preview", req)["plan"]["lines"][0]
    assert legal["item_name"] == "螺纹钢" and "search_alias" not in legal
    assert "14#" not in str(legal)
    url = base + "/ledger"
    for view in ("details", "project", "reference", "checks"):
        response = client.get(url, params={"view": view, "q": "14# 14e", "page_size": 60})
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 1 and str(root) not in response.text
        assert client.get(url, params={"view": view, "page": 2, "page_size": 100}).json()["items"] == []
    assert client.get(url, params={"page_size": 50}).status_code == 422
    assert client.get(url, params={"revision": "stale"}).status_code == 409
    assert app.state.invoice_hub.active_profile.id == active
    assert _tree(root / "成本发票") == before
    assert not (root / STOCK_INVOICING_FILE).exists()
    _save_estimates(client, base, _read_stock(client, base), {key: "1"})
    modes = {m: client.get(url, params={"basis": m}).json() for m in ("smart", "actual_only", "manual_only")}
    assert modes["smart"]["summary"]["source_counts"] == {"sales_invoices": 1, "manual_estimate": 1}
    assert modes["actual_only"]["summary"]["issued_gross"] == "1695.00"
    assert modes["actual_only"]["summary"]["purchase_gross"] == "5424.00"
    assert Decimal(modes["smart"]["summary"]["issued_gross"]) == (
        Decimal("1695") + Decimal(modes["manual_only"]["summary"]["issued_gross"]))
    assert next(i for i in modes["smart"]["items"] if i["spec"] == "12E")["history"]["net_average"] == "187.5"
    approve(send, {**profile, "profile_revision": 1, "items": {key: OTHER}})
    assert send("profile")["items"][key] == {**OTHER, "search_alias": "14#主筋"}
    approve(send, {**profile, "profile_revision": 2, "items": {key: {"search_alias": ""}}})
    assert send("profile")["items"][key] == OTHER


def test_preview_ref_requires_active_matching_company(env):
    app, client, root, _, base = env

    def history():
        response = client.get(base + "/ledger", params={"pricing_date": "2026-07-31"})
        assert str(root) not in response.text
        return next(i for i in response.json()["items"] if i["spec"] == "12E")["history"]["invoices"]

    assert not any(i["preview_ref"] for i in history())
    app.state.invoice_hub.update_settings({"watch_dir": str(root / "开具发票")})
    ref = history()[0]["preview_ref"]
    assert len(ref) == 64
    url = base + "/ledger/preview-jobs"
    body = {"preview_ref": ref, "pricing_date": "2026-07-31"}
    assert client.post(url, json={**body, "pricing_date": "2026-07-30"}).status_code == 409
    response = client.post(url, json=body)
    assert response.status_code == 200 and str(root) not in response.text
    assert client.post(url, json={**body, "preview_ref": "../fake.xml"}).status_code == 409
    app.state.invoice_hub.update_settings({"watch_dir": str(root / "成本发票")})
    assert client.post(url, json=body).status_code == 409


def test_recommendations_are_ordered_redacted_and_read_only(env):
    app, client, root, cid, base = env
    path = root / "开具发票" / ("3".zfill(20) + ".xml")
    historical = "1060201070000000002"
    xml = path.read_text(encoding="utf-8").replace("</BuyerInformation>", f"<BuyerIdNum>{BUYER}</BuyerIdNum></BuyerInformation>")
    path.write_text(xml.replace("</ItemName>", f"</ItemName><TaxClassificationCode>{historical}</TaxClassificationCode>"), encoding="utf-8")
    _sync(app, path.parent)
    other = root.parent / "合成乙"
    for folder in ("成本发票", "开具发票"):
        (other / folder).mkdir(parents=True)
    other_id = _company(client, other, revision=1, name="合成乙", taxpayer_periods=[
        {"effective_from": "2020-01", "taxpayer_type": "general"}])
    _write_invoice(other, "成本发票", "8", "2026-07-01", "1", "200", "26", spec="12E")
    for folder in ("成本发票", "开具发票"):
        _sync(app, other / folder)
    for company, mapping in ((cid, MAPPING), (other_id, OTHER)):
        url = f"/api/v1/companies/{company}"
        stock = _read_stock(client, url + "/cost-analysis/v2")
        key = next(r["key"] for r in stock["items"] if r["spec"] == "12E")
        patch = {"profile_revision": 0, "pricing_date": stock["pricing_date"], "source_revision": stock["source_revision"],
                 "buyers": {BUYER: "不应泄漏的购方"}, "items": {key: {**mapping, "search_alias": "不应泄漏的别名"}}}
        endpoint = url + "/invoicing/profile"
        p = client.post(endpoint + "/preview", json=patch)
        assert p.status_code == 200, p.text
        assert client.put(endpoint, json={**patch, "confirm": True, "preview_hash": p.json()["preview_hash"]}).status_code == 200
    before = [(p / PROFILE_FILE).read_bytes() for p in (root, other)]
    prefix = f"/api/v1/companies/{cid}/invoicing/"
    result = client.get(prefix + "tax-code-recommendations", params={"key": key})
    assert result.status_code == 200, result.text
    entries = result.json()["recommendations"]
    assert [r["source_tier"] for r in entries] == [1, 2, 3]
    assert entries[1]["tax_code"] == historical
    assert entries[2] == {**OTHER, "source_tier": 3}
    assert all(value not in result.text for value in ("不应泄漏", "合成乙", other_id, BUYER, str(root)))
    buyers = client.get(prefix + "buyers").json()["buyers"]
    assert any(b["buyer_tax_id"] == BUYER for b in buyers)
    assert before == [(p / PROFILE_FILE).read_bytes() for p in (root, other)]


@pytest.mark.parametrize("mode,basis,expected", [
    ("tax_exclusive", "total_with_tax", ("500.00", "65.00", "565.00")),
    ("tax_inclusive", "amount_without_tax", ("442.48", "57.52", "500.00")),
])
def test_split_export_and_readback(env, mode, basis, expected):
    _, client, root, _, base = env
    body = proposal(client, base)
    body["limit_basis"] = basis
    body["invoices"][0]["price_mode"] = mode
    before = _tree(root)
    result = preview(client, base, body)
    assert result["schema"] == "invoicehub.invoicing_task_package/2"
    assert not result["blocked"] and [i["serial"] for i in result["invoices"]] == ["A-1", "A-2"]
    assert all(i["lines"][0]["below_latest"] and i["lines"][0]["below_cost"] for i in result["invoices"])
    assert list(result["reservation_preview"].values()) == [{"base": "0", "increment": "5", "target": "5"}]
    assert tuple(result["totals"][k] for k in ("amount_without_tax", "tax", "total_with_tax")) == expected
    for inv in result["invoices"]:
        totals = inv["totals"]
        assert Decimal(totals["amount_without_tax"]) + Decimal(totals["tax"]) == Decimal(totals["total_with_tax"])
        assert Decimal(totals[basis]) <= Decimal("350")
    url = base + "/invoicing-package/export-template"
    export = {"request": body, "package_hash": result["package_hash"], "confirm": True,
              "template_base64": base64.b64encode(synthetic_official_batch_template()).decode()}
    response = client.post(url, json=export)
    assert response.status_code == 200
    wb = load_workbook(BytesIO(response.content))
    for sheet in ("1-发票基本信息", "2-发票明细信息"):
        assert [wb[sheet][f"A{n}"].value for n in (4, 5)] == ["A-1", "A-2"]
    assert [wb["2-发票明细信息"][f"H{n}"].value for n in (4, 5)] == ["200.00", "300.00"]
    assert client.post(url, json={**export, "package_hash": "0" * 64}).status_code == 409
    assert _tree(root) == before


def test_batch_guardrails_and_cross_unit(env):
    _, client, root, _, base = env
    body = proposal(client, base)
    preview(client, base, {**body, "limit": "300"}, 422)
    invoice = body["invoices"][0]
    line = invoice["lines"][0]
    for bad in ("100.001", "1e10", 1.25, None):
        line["unit_price"] = bad
        preview(client, base, body, 422)
    line.update(unit_price="100", unit="米", tax_rate="0.06")
    body["invoices"].append({**invoice, "serial": "B", "invoice_type": "ordinary"})
    result = preview(client, base, body)
    assert not result["can_reserve"]
    for word in ("跨单位", "税率", "专票"):
        assert word in str(result["warnings"])
    assert client.post(base + "/pending-batches", json={
        "confirm": True, "request": body, "package_hash": result["package_hash"]}).status_code == 409
    assert not (root / STOCK_INVOICING_FILE).exists()
    for inv in body["invoices"]:
        inv["available_credit"] = "600"
    assert preview(client, base, body)["blocked"]


def test_partial_reconciliation_cancel_cas_and_idempotency(flow, env):
    app, client, root, _, base = env
    send, profile, req, _ = flow
    approve(send, profile)
    body = proposal(client, base)
    key = body["invoices"][0]["lines"][0]["key"]
    request = command(client, base, body)
    url = base + "/pending-batches"
    before = _tree(root / "成本发票")
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: client.post(url, json=request).json(), range(2)))
    assert sorted(r["changed"] for r in responses) == [False, True]
    saved = client.get(url).json()
    assert saved["batches"][0]["serials"] == ["A-1", "A-2"]
    assert saved["batches"][0]["status"] == "pending"
    assert _tree(root / "成本发票") == before
    stock = _read_stock(client, base)
    assert stock["estimates"] == {key: "5"}
    send("draft/plan/preview", {**req, "revision": stock["revision"]}, 422)
    edit = {k: stock[k] for k in ("revision", "source_revision", "pricing_date")}
    assert client.post(base + "/stock-invoicing/preview", json={**edit, "estimates": {}}).status_code == 409
    assert preview(client, base, proposal(client, base))["blocked"]
    cancel = {"package_hash": request["package_hash"], "revision": saved["revision"],
              "source_revision": saved["source_revision"], "confirm": True}
    _write_invoice(root, "开具发票", "9", "2026-08-01", "2", "200", "26", spec="14E")
    _sync(app, root / "开具发票")
    assert client.post(url + "/cancel", json=cancel).status_code == 409
    partial = client.get(url).json()
    batch = partial["batches"][0]
    assert batch["status"] == "partial"
    assert batch["items"][key]["reconciled_quantity"] == "2"
    assert batch["items"][key]["pending_quantity"] == "3"
    cancel["source_revision"] = partial["source_revision"]
    assert client.post(url + "/cancel", json={**cancel, "revision": 0}).status_code == 409
    result = client.post(url + "/cancel", json=cancel).json()
    assert result["batches"][0]["items"][key]["cancelled_quantity"] == "3"
    assert result["batches"][0]["status"] == "cancelled"
    assert not client.post(url, json=request).json()["changed"]
    after = _read_stock(client, base, "2026-08-01")
    assert after["estimates"] == {key: "2"}
    assert next(r for r in after["items"] if r["key"] == key)["state"] == "auto_reconciled"


def test_single_receipt_excludes_reservation_until_real_invoice(flow, env):
    app, client, root, _, base = env
    send = flow[0]
    confirmed = send("draft/confirm", stage(flow))
    body = proposal(client, base)
    assert preview(client, base, body)["blocked"]
    number = confirmed["receipt"]["invoice_number"]
    _write_invoice(root, "开具发票", number, "2026-07-31", "2.5", "500", "65", spec="14E")
    _sync(app, root / "开具发票")
    request = command(client, base, proposal(client, base))
    url = base + "/pending-batches"
    assert client.post(url, json=request).status_code == 200
    assert list(_read_stock(client, base)["estimates"].values()) == ["7.5"]
    _write_invoice(root, "开具发票", "99", "2026-07-31", "5", "500", "65", spec="14E")
    _sync(app, root / "开具发票")
    assert client.get(url).json()["batches"][0]["status"] == "reconciled"
    assert send("draft/plans/" + confirmed["plan_hash"])["receipt"] == confirmed["receipt"]
    file = root / STOCK_INVOICING_FILE
    broken = json.loads(file.read_bytes())
    broken["stock_invoicing"]["pending_batches"][request["package_hash"]]["cancelled"] = True
    file.write_text(json.dumps(broken), encoding="utf-8")
    before = file.read_bytes()
    assert client.post(url, json=request).status_code == 422 and file.read_bytes() == before


def test_batch_customer_and_date_scope_and_actual_floor(env):
    app, client, root, _, base = env
    body = proposal(client, base)
    key = body["invoices"][0]["lines"][0]["key"]
    url = base + "/pending-batches"
    before = client.get(base).json()
    request = command(client, base, body)
    assert client.post(url, json=request).status_code == 200
    assert client.get(base).json() == before
    changed = {**body, "limit": "900"}
    assert client.post(url, json={**request, "request": changed}).status_code == 409
    _write_invoice(root, "开具发票", "11", "2026-07-29", "1", "100", "13", spec="14E")
    path = _write_invoice(root, "开具发票", "12", "2026-08-01", "2", "200", "26", spec="14E")
    path.write_text(path.read_text(encoding="utf-8").replace("<BuyerName>甲公司", "<BuyerName>合成乙"), encoding="utf-8")
    _sync(app, root / "开具发票")
    current = client.get(url).json()
    assert current["batches"][0]["items"][key]["pending_quantity"] == "5"
    cancel = {**{k: current[k] for k in ("revision", "source_revision")},
              "package_hash": request["package_hash"], "confirm": True}
    assert client.post(url + "/cancel", json=cancel).status_code == 200
    assert _read_stock(client, base, "2026-08-01")["estimates"][key] == "3"


def test_separate_buyers_and_strict_package_inputs(env):
    _, client, root, _, base = env
    body = proposal(client, base)
    first = body["invoices"][0]
    first["lines"] = first["lines"][:1]
    second = {**first, "serial": "B", "buyer_name": "合成乙", "buyer_tax_id": "91310000123456789X"}
    body["invoices"].append(second)
    result = preview(client, base, body)
    assert [i["buyer_name"] for i in result["invoices"]] == ["甲公司", "合成乙"]
    assert result["can_reserve"] and list(result["reservation_preview"].values())[0]["target"] == "4"
    url = base + "/invoicing-package/preview"
    assert client.post(url, json=body, headers={"Origin": "https://other.invalid"}).status_code == 403
    assert client.post(url, content=json.dumps(body), headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.get(base + "/ledger").headers["cache-control"] == "private, no-store"
    second["serial"] = "A"
    preview(client, base, body, 422)
    assert not (root / STOCK_INVOICING_FILE).exists()


def test_source_exclusion_keeps_project_and_details(env):
    app, client, root, _, base = env
    app.state.invoice_hub.update_settings({"watch_dir": str(root / "成本发票")})
    number = "5".zfill(20)
    saved = client.post("/api/v1/cost-analysis/reference-status", json={
        "items": [], "reference_exclusions": {"keys": [], "invoices": ["invoice:" + number]}})
    assert saved.status_code == 200, saved.text
    url = base + "/ledger"
    before = _tree(root)
    details = client.get(url, params={"view": "details", "q": "14E"}).json()["items"]
    assert details[0]["excluded"] and details[0]["发票号码"] == number
    assert "源文件" not in details[0] and details[0]["preview_ref"]
    project = client.get(url, params={"view": "project", "q": "14E"}).json()["items"][0]
    assert project["invoice_numbers"] == [number] and project["net_average"] == "180"
    assert project["gross_average"] == project["purchase_reference_gross"] == "203.4"
    reference = client.get(url, params={"view": "reference"}).json()
    assert reference["total"] == 1 and reference["summary"]["purchase_gross"] == "3390.00"
    assert _tree(root) == before


@pytest.mark.parametrize("basis", ["smart", "actual_only", "manual_only"])
def test_reference_gross_uses_only_the_displayed_source(env, basis):
    app, client, root, _, base = env
    stock = _read_stock(client, base)
    keys = {row["spec"]: row["key"] for row in stock["items"]}
    _save_estimates(client, base, stock, {keys["14E"]: "2"})

    def read():
        response = client.get(base + "/ledger", params={"basis": basis, "view": "reference", "pricing_date": "2026-07-31"})
        assert response.status_code == 200, response.text
        data = response.json()
        summary = data["summary"]
        assert Decimal(summary["issued_actual_gross"]) + Decimal(summary["issued_estimated_gross"]) == Decimal(summary["issued_gross"])
        return {item["spec"]: item for item in data["items"]}, summary

    rows, summary = read()
    assert rows["12E"]["actual_gross"] == "1695.00"
    assert rows["12E"]["estimated_gross"] is rows["12E"]["estimated_gross_unit_price"] is None
    assert rows["14E"]["actual_gross"] is None
    estimate = rows["14E"]["estimated_gross"]
    assert isinstance(estimate, str) and Decimal(estimate) == 2 * Decimal(rows["14E"]["estimated_gross_unit_price"])
    assert summary["issued_actual_gross"] == ("0.00" if basis == "manual_only" else "1695.00")
    assert summary["issued_estimated_gross"] == ("0.00" if basis == "actual_only" else estimate)

    _write_invoice(root, "开具发票", "6", "2026-07-25", "2", "500", "65", spec="14E")
    _sync(app, root / "开具发票")
    rows, summary = read()
    item = rows["14E"]
    assert item["state"] == "auto_reconciled"
    assert item["actual_gross"] == "565.00" and item["estimated_gross"] == estimate
    assert item["display_remaining_quantity"] == "8"
    manual = basis == "manual_only"
    assert item["issued_gross"] == (estimate if manual else "565.00")
    assert summary["issued_actual_gross"] == ("0.00" if manual else "2260.00")
    assert summary["issued_estimated_gross"] == (estimate if manual else "0.00")


@pytest.mark.parametrize("basis", ["smart", "actual_only", "manual_only"])
def test_reference_unpriced_estimate_is_unknown_only_when_selected(env, monkeypatch, basis):
    _, client, _, _, base = env
    stock = _read_stock(client, base)
    key = next(row["key"] for row in stock["items"] if row["spec"] == "14E")
    _save_estimates(client, base, stock, {key: "3"})
    monkeypatch.setattr("invoice_hub.services.cost_ledgers.select_rule", lambda *a, **kw: ({"tax_method": "special"}, []))
    result = client.get(base + "/ledger", params={"basis": basis, "pricing_date": "2026-07-31"}).json()
    item = next(row for row in result["items"] if row["key"] == key)
    assert item["estimated_gross_unit_price"] is item["estimated_gross"] is None
    summary = result["summary"]
    assert summary["issued_actual_gross"] == ("0.00" if basis == "manual_only" else "1695.00")
    assert summary["issued_estimated_gross"] == ("0.00" if basis == "actual_only" else None)
    assert summary["issued_gross"] == ("1695.00" if basis == "actual_only" else None)


def test_estimate_uses_its_own_quantity_tier_even_after_sales_take_over(env, monkeypatch):
    from invoice_hub.services.cost_pricing import normalize_rule

    _, client, _, _, base = env
    stock = _read_stock(client, base)
    key = next(row["key"] for row in stock["items"] if row["spec"] == "12E")
    _save_estimates(client, base, stock, {key: "8"})
    rule = normalize_rule({"scope": "company", "kind": "tiered", "tiers": [
        {"from": "0", "kind": "fixed_price", "price_basis": "gross", "value": "203.40"},
        {"from": "10", "kind": "fixed_price", "price_basis": "gross", "value": "190.00"},
    ]})
    monkeypatch.setattr("invoice_hub.services.cost_ledgers.select_rule", lambda *a, **kw: (rule, []))
    result = client.get(base + "/ledger", params={"basis": "smart", "pricing_date": "2026-07-31"}).json()
    row = next(item for item in result["items"] if item["key"] == key)
    assert row["display_remaining_quantity"] == "12"
    assert row["reference_gross_price"] == "190.00"
    assert row["estimated_gross"] == "1627.20" and row["estimated_gross_unit_price"] == "203.40"
    assert row["issued_gross"] == row["actual_gross"] == "1695.00"
    assert result["summary"]["issued_estimated_gross"] == "0.00"
