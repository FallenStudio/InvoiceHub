from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from invoice_hub.api import create_app
from invoice_hub.services.company_projects import (
    ProjectAssignmentStore,
    validate_rename_history,
)
from test_company_views import _company, _sync
from test_summary_and_costs import _xml_invoice


def _setup_workspace(tmp_path: Path, monkeypatch) -> tuple[TestClient, str, Path]:
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda *args, **kwargs: None,
    )
    app = create_app(tmp_path)
    client = TestClient(app)

    company_root = tmp_path / "company"
    cost_dir = company_root / "成本发票"
    issued_dir = company_root / "开具发票"
    cost_dir.mkdir(parents=True, exist_ok=True)
    issued_dir.mkdir(parents=True, exist_ok=True)

    (cost_dir / "inv1.xml").write_text(
        _xml_invoice(
            "12345678901234567890",
            "甲供",
            "测试公司",
            [("12E", "1", "100.00", "13.00", "测试品")],
        ).replace(
            "</EInvoiceData>",
            "<BasicInformation><Remark>项目名称：旧项目</Remark></BasicInformation></EInvoiceData>",
        ),
        encoding="utf-8",
    )
    (cost_dir / "inv2.xml").write_text(
        _xml_invoice(
            "22345678901234567890",
            "乙供",
            "测试公司",
            [("S", "1", "200.00", "0.00", "测试品B")],
        ),
        encoding="utf-8",
    )

    company_id = _company(client, company_root)
    switch_res = client.put("/api/v1/settings", json={"watch_dir": str(cost_dir)})
    assert switch_res.status_code == 200
    _sync(app, cost_dir)
    return client, company_id, company_root


def test_project_rename_history_and_alias_removal(tmp_path: Path, monkeypatch) -> None:
    client, company_id, company_root = _setup_workspace(tmp_path, monkeypatch)

    # Legacy file without rename_history must load cleanly.
    store_path = ProjectAssignmentStore.path(company_root)
    store_path.write_text(
        json.dumps({"version": 1, "revision": 2, "invoices": {}, "aliases": {"历史旧": "历史新"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    loaded = ProjectAssignmentStore().load(company_root)
    assert loaded["rename_history"] == []
    assert loaded["aliases"] == {"历史旧": "历史新"}

    # Reset cleanly and run rename flow through API.
    store_path.unlink()
    proj = client.get(f"/api/v1/companies/{company_id}/projects").json()
    rev = proj["assignments_revision"]
    preview = client.post(
        f"/api/v1/companies/{company_id}/projects/rename/preview",
        json={"revision": rev, "from_name": "旧项目", "to_name": "新项目", "sync_service_costs": True},
    ).json()
    assert preview["ok"] is True

    renamed = client.post(
        f"/api/v1/companies/{company_id}/projects/rename",
        json={
            "revision": preview["revision"],
            "from_name": "旧项目",
            "to_name": "新项目",
            "sync_service_costs": True,
            "service_costs_revision": preview["service_costs_revision"],
            "preview_hash": preview["preview_hash"],
            "confirm": True,
        },
    ).json()
    assert renamed["ok"] is True
    assert renamed["aliases"] == {"旧项目": "新项目"}
    assert len(renamed["rename_history"]) == 1
    assert renamed["rename_history"][0]["action"] == "rename"
    assert renamed["rename_history"][0]["remark_count"] == 1

    # Stale revision on alias removal must return 409 conflict without mutating file.
    conflict = client.post(
        f"/api/v1/companies/{company_id}/projects/aliases/remove",
        json={"revision": 0, "from_name": "旧项目"},
    )
    assert conflict.status_code == 409

    # Valid alias removal retires alias and appends remove_alias history.
    removed = client.post(
        f"/api/v1/companies/{company_id}/projects/aliases/remove",
        json={"revision": renamed["assignments_revision"], "from_name": "旧项目"},
    ).json()
    assert removed["ok"] is True
    assert removed["aliases"] == {}
    assert len(removed["rename_history"]) == 2
    assert removed["rename_history"][1]["action"] == "remove_alias"
    assert removed["rename_history"][1]["from_name"] == "旧项目"
    assert removed["rename_history"][1]["to_name"] == "新项目"

    # Malformed rename_history is rejected safely.
    try:
        validate_rename_history([{"id": "x", "action": "bad"}])
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError on invalid rename_history")


def test_classic_index_invoices_tag_metadata_and_filtering(tmp_path: Path, monkeypatch) -> None:
    client, company_id, _company_root = _setup_workspace(tmp_path, monkeypatch)

    # Create one global tag definition and mark invoice 12345678901234567890.
    tags_resp = client.put(
        "/api/v1/invoice-tags",
        json={"revision": 0, "tags": [{"name": "待核实", "color": "#2f9d83", "meaning": "需要复核"}]},
    )
    assert tags_resp.status_code == 200
    tag_id = tags_resp.json()["tags"][0]["id"]
    mark_resp = client.put(
        f"/api/v1/companies/{company_id}/invoice-tags",
        json={"revision": 0, "changes": {"12345678901234567890": [tag_id]}},
    )
    assert mark_resp.status_code == 200

    # Unfiltered listing returns active_company metadata, tag_definitions, and per-row tags.
    listed = client.get("/api/v1/invoices?page=1&page_size=1").json()
    assert listed["active_company"]["id"] == company_id
    assert listed["active_company"]["tags_revision"] == 1
    assert listed["tag_definitions"][0]["id"] == tag_id
    assert listed["count"] == 2
    assert len(listed["items"]) == 1

    # Filtered by specific tag before paging.
    by_tag = client.get(f"/api/v1/invoices?page=1&page_size=10&tag={tag_id}").json()
    assert by_tag["count"] == 1
    assert by_tag["items"][0]["invoice_number"] == "12345678901234567890"
    assert by_tag["items"][0]["tags"] == [tag_id]

    # Filtered by __untagged__ before paging.
    untagged = client.get("/api/v1/invoices?page=1&page_size=10&tag=__untagged__").json()
    assert untagged["count"] == 1
    assert untagged["items"][0]["invoice_number"] == "22345678901234567890"
    assert untagged["items"][0]["tags"] == []
