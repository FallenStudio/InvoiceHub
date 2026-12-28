"""Company consumers share complete source generations without writing to the share."""

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from test_company_costs import confirm, invoice, proposal, snapshot
from test_company_views import _company, _sync, _tree
from test_server_sources import wait


def _plan(client, sid, company_id, role, *, scope="", revision=None):
    source = client.get(f"/api/v1/sources/{sid}").json()["source"]
    binding = None if company_id is None else {
        "company_id": company_id, "role": role, "scope_parent_id": scope,
        "binding_revision": (source["binding"] or {}).get("binding_revision", 0),
    }
    body = {"revision": source["revision"] if revision is None else revision,
            "cache_budget": source["cache_budget"], "binding": binding}
    preview = client.post(f"/api/v1/sources/{sid}/settings/preview", json=body)
    return body, preview


def _bind(client, service, sid, company_id, role, *, scope=""):
    body, preview = _plan(client, sid, company_id, role, scope=scope)
    assert preview.status_code == 200, preview.text
    res = client.patch(f"/api/v1/sources/{sid}", json={**body, "confirm": True, "preview_hash": preview.json()["preview_hash"]})
    assert res.status_code == 200, res.text
    if company_id is not None:
        service.start(sid, "summary", parent_id=scope)
        assert wait(service, sid)["sync"] == "idle"
    return res.json()["source"]


def _add_share(service, directory, name):
    sid = service.add({"protocol": "mounted", "name": name, "root": str(directory)})["id"]
    service.start(sid, "scan")
    assert wait(service, sid)["connection"] == "online"
    return sid


@pytest.fixture
def bound_env(tmp_path, monkeypatch):
    monkeypatch.setattr("invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics", lambda *a, **kw: None)
    app = create_app(tmp_path / "app")
    service = app.state.server_sources
    with TestClient(app) as client:
        company = tmp_path / "合成公司"
        for folder in ("成本发票", "开具发票"):
            (company / folder).mkdir(parents=True)
        cid = _company(client, company, taxpayer_periods=[{"effective_from": "2020-01", "taxpayer_type": "general"}])
        for item in (
            invoice(company, "成本发票", "1", "2026-06-03", "10", "1000", "130"),
            invoice(company, "开具发票", "2", "2026-07-02", "2", "320", "41.60"),
        ):
            item.rename(item.with_name("合成同名.xml"))
        # Copy only source invoices, before generating any local artifacts.
        share = tmp_path / "合成服务器"
        shutil.copytree(company, share)
        extra = invoice(share, "开具发票", "3", "2026-06-22", "1", "99", "12.87")
        extra.rename(share / extra.name)  # A sibling of both bound scopes.
        for folder in ("成本发票", "开具发票"):
            _sync(app, company / folder)
        one = _add_share(service, share, "合成共享一")
        two = _add_share(service, share, "合成共享二")
        scope = {sid: {entry["name"]: entry["id"] for entry in service.entries(sid)["items"] if entry["kind"] == "directory"}
                 for sid in (one, two)}
        yield app, client, service, company, share, cid, one, two, scope


def test_scoped_generation_matches_local_ledger_cost_inventory_and_projects(bound_env, monkeypatch):
    app, client, service, company, share, cid, one, two, scopes = bound_env
    base = f"/api/v1/companies/{cid}"
    url = base + "/cost-analysis/v2"
    ledgers = {period: client.get(base + "/ledger", params={"granularity": period}).json()
               for period in ("month", "quarter", "year")}
    projects = client.get(base + "/projects").json()
    comparison = {"a": "cost_invoice_dir", "b": "issued_invoice_dir"}
    compared = client.get(base + "/compare", params=comparison).json()
    costs = snapshot(client, url)
    source_files, company_files = _tree(share), _tree(company)
    active = app.state.invoice_hub.active_profile.id

    # A complete unbound source must not affect any total.
    service.start(one, "summary")
    assert wait(service, one)["sync"] == "idle"
    assert client.get(base + "/ledger").json()["totals"] == ledgers["month"]["totals"]
    left = _bind(client, service, one, cid, "cost_invoice_dir", scope=scopes[one]["成本发票"])
    right = _bind(client, service, two, cid, "issued_invoice_dir", scope=scopes[two]["开具发票"])
    assert left["modules"]["company_costs_v2"] and right["modules"]["company_inventory"]
    assert not left["modules"]["export"] and not right["modules"]["bookkeeping"]
    listed = client.get("/api/v1/companies").json()["companies"]
    assert next(item for item in listed if item["id"] == cid)["bound_source_roles"] == ["cost_invoice_dir", "issued_invoice_dir"]
    assert scopes[one]["成本发票"] != scopes[two]["成本发票"]
    left_id = service.entries(one, scopes[one]["成本发票"])["items"][0]["id"]
    right_id = service.entries(two, scopes[two]["成本发票"])["items"][0]["id"]
    assert left_id != right_id

    def reject_scan(*_args, **_kwargs):
        pytest.fail("bound company reads must not scan the corresponding local folders")

    monkeypatch.setattr("invoice_hub.services.company_views._scan_signatures", reject_scan)
    for period, local in ledgers.items():
        remote = client.get(base + "/ledger", params={"granularity": period}).json()
        assert {k: v for k, v in remote.items() if k not in {"sources", "warnings"}} == (
            {k: v for k, v in local.items() if k not in {"sources", "warnings"}}
        )
        assert remote["sources"]["input"]["source_id"] == one
        assert remote["sources"]["output"]["source_id"] == two

    for view in ("details", "reference", "checks", "project"):
        response = client.get(url + "/ledger", params={"view": view, "pricing_date": "2026-07-31"})
        assert response.status_code == 200 and response.json()["remote"]
        assert str(share) not in response.text and str(company) not in response.text
        for row in response.json()["items"]:
            assert not row.get("preview_ref") and not row.get("preview_refs")
            assert not any(i["preview_ref"] for i in row.get("history", {}).get("invoices", []))
    for endpoint in (url + "/pending-batches", base + "/invoicing/buyers",
                     base + "/invoicing/tax-code-recommendations?key=test"):
        assert client.get(endpoint).status_code == 409
    req = {"pricing_date": "2026-07-31", "invoices": []}
    confirmation = {"package_hash": "0" * 64, "confirm": True}
    for endpoint, body in (
        ("/invoicing-package/preview", req),
        ("/invoicing-package/export-template", {"request": req}),
        ("/pending-batches", {**confirmation, "request": req}),
        ("/pending-batches/cancel", {**confirmation, "revision": 0, "source_revision": "stale"}),
    ):
        assert client.post(url + endpoint, json=body).status_code == 409
    assert _tree(share) == source_files and _tree(company) == company_files
    assert app.state.invoice_hub.active_profile.id == active
    remote_costs = snapshot(client, url)
    assert {k: v for k, v in remote_costs.items() if k not in {"sources", "revision"}} == (
        {k: v for k, v in costs.items() if k not in {"sources", "revision"}}
    )
    remote_compare = client.get(base + "/compare", params=comparison).json()
    assert {k: v for k, v in remote_compare.items() if k != "sources"} == {k: v for k, v in compared.items() if k != "sources"}
    remote_projects = client.get(base + "/projects").json()
    assert remote_projects["projects"] == projects["projects"]
    assert all(not item["assignable"] for item in remote_projects["invoices"])

    endpoint = base + "/directories/cost_invoice_dir/invoices"
    directory = client.get(endpoint).json()
    metadata = directory["directory"]
    assert metadata["source_kind"] == "server_source" and metadata["read_only"] and not metadata["path"]
    assert metadata["generation"] == remote_costs["sources"]["input"]["generation"] == directory["snapshot"]["revision"]
    assert metadata["last_verified_at"] and metadata["binding_revision"] == left["binding"]["binding_revision"]
    assert [item["source_path"] for item in directory["items"]] == [left_id]
    assert all(not item["detail_url"] for item in directory["items"])
    assert "objects" not in str(directory)
    assert app.state.invoice_hub.active_profile.id == active and _tree(share) == source_files and _tree(company) == company_files

    service.cancel(one, disconnect=True)
    offline = client.get(base + "/ledger").json()
    assert offline["totals"] == ledgers["month"]["totals"]
    assert offline["sources"]["input"]["generation"] == metadata["generation"]
    assert offline["sources"]["input"]["snapshot_state"] == "stale"
    assert offline["sources"]["input"]["connection"] == "offline"
    assert any(warning["code"] == "source_stale" for warning in offline["warnings"])
    view = service.root / one / "summary-generations" / metadata["generation"] / "view.json"
    view.write_text("{", encoding="utf-8")
    damaged = client.get(base + "/ledger").json()
    assert damaged["sources"]["input"]["coverage"]["reason"] == "cache_damaged"
    assert damaged["totals"]["input"]["total"] is None and view.read_text(encoding="utf-8") == "{"


def test_binding_preview_rechecks_role_scope_and_local_writes(bound_env):
    _app, client, service, company, share, cid, one, two, scopes = bound_env
    base = f"/api/v1/companies/{cid}"
    url = base + "/cost-analysis/v2"
    service.start(one, "summary")
    assert wait(service, one)["sync"] == "idle"
    old_settings = service.registry.read_bytes()
    body, preview = _plan(client, one, cid, "cost_invoice_dir", scope=scopes[one]["成本发票"])
    assert preview.status_code == 200 and service.registry.read_bytes() == old_settings
    assert client.post(f"/api/v1/sources/{one}/settings/preview", json=body, headers={"Origin": "https://example.invalid"}).status_code == 403
    assert client.patch(f"/api/v1/sources/{one}", json=body).status_code == 409
    saved = {**body, "confirm": True, "preview_hash": preview.json()["preview_hash"]}
    assert client.patch(f"/api/v1/sources/{one}", json=saved).status_code == 200
    assert client.patch(f"/api/v1/sources/{one}", json=saved).status_code == 409
    pending = client.get(base + "/ledger").json()
    assert pending["totals"]["input"]["total"] is None and pending["totals"]["face_difference_tax"] is None
    assert pending["sources"]["input"]["coverage"]["reason"] == "summary_required"
    _, conflict = _plan(client, two, cid, "cost_invoice_dir", scope=scopes[two]["成本发票"])
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "binding_conflict"
    _, wrong_scope = _plan(client, two, cid, "issued_invoice_dir", scope=scopes[one]["开具发票"])
    assert wrong_scope.status_code == 404
    service.start(one, "summary", parent_id=scopes[one]["成本发票"])
    assert wait(service, one)["sync"] == "idle"
    _bind(client, service, two, cid, "issued_invoice_dir", scope=scopes[two]["开具发票"])

    assert client.get(base + "/month-review/closing?month=2026-07").status_code == 409
    directories = base + "/directories/cost_invoice_dir"
    for path, data in [(base + "/refresh-data", {"keys": ["cost_invoice_dir"]}),
                       (directories + "/files/trash/preview", {}),
                       (base + "/folders/cost_invoice_dir/trash/preview", {}),
                       (base + "/voucher-drafts", {"confirm": True}),
                       (base + "/voucher-recovery", {"confirm": True, "plan_hash": "synthetic"}),
                       (base + "/invoicing/profile/preview", {}),
                       (base + "/invoicing/draft/plan/preview", {}),
                       (url + "/migration/export", {})]:
        response = client.post(path, json=data)
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "read_only_remote_unsupported"
    response = client.post(base + "/invoicing/draft/preview", json={
        "revision": 0, "source_revision": "sample", "pricing_date": "2026-07-31", "selections": [],
    })
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "read_only_remote_unsupported"
    response = client.get(base + "/voucher-archive")
    assert response.status_code == 409 and response.json()["error"]["code"] == "read_only_remote_unsupported"
    response = client.get(base + "/voucher-recovery")
    assert response.status_code == 409 and response.json()["error"]["code"] == "read_only_remote_unsupported"
    response = client.get(base + "/invoicing/draft/plans")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "read_only_remote_unsupported"
    before = _tree(share)
    costs = snapshot(client, url)
    rules = confirm(client, url, proposal(costs))
    stock_url = url + "/stock-invoicing"
    stock = client.get(stock_url, params={"pricing_date": "2026-07-31"}).json()
    estimate = {"revision": stock["revision"], "source_revision": stock["source_revision"],
                "pricing_date": "2026-07-31", "estimates": {costs["items"][0]["key"]: "2"}}
    p = client.post(stock_url + "/preview", json=estimate)
    assert p.status_code == 200, p.text
    assert _tree(share) == before and not (company / "成本开票预估.json").exists()
    applied = client.put(stock_url, json={**estimate, "confirm": True, "preview_hash": p.json()["preview_hash"]})
    assert applied.status_code == 200, applied.text
    result = client.put(url + "/rules", json=rules)
    assert result.status_code == 200, result.text
    rules_path, stock_path = company / "成本定价规则.json", company / "成本开票预估.json"
    rules_raw, stock_raw = rules_path.read_bytes(), stock_path.read_bytes()
    scope_key, = json.loads(stock_raw)["source_bindings"]
    assert scope_key in json.loads(rules_raw)["source_bindings"]
    assert not (company / "成本发票" / rules_path.name).exists()

    stale_rules = confirm(client, url, proposal(snapshot(client, url), rules={}))
    _bind(client, service, one, None, "cost_invoice_dir")
    _bind(client, service, one, cid, "cost_invoice_dir", scope=scopes[one]["成本发票"])
    assert client.put(url + "/rules", json=stale_rules).status_code == 409
    assert client.put(stock_url, json={**estimate, "confirm": True, "preview_hash": p.json()["preview_hash"]}).status_code == 409
    assert snapshot(client, url)["rules"] == {}
    assert client.get(stock_url, params={"pricing_date": "2026-07-31"}).json()["estimates"] == {}
    assert rules_path.read_bytes() == rules_raw and stock_path.read_bytes() == stock_raw and _tree(share) == before
