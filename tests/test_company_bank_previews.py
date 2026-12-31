"""M2 backend tests: controlled read-only bank statement PDF preview jobs & security boundaries."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.test_bank_workpaper import (
    statement_text,
    write_receipts_pdf,
    write_statement_pdf,
)
from tests.test_company_views import _company

from invoice_hub.api.app import create_app


@pytest.fixture
def preview_setup(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda *a, **k: None,
    )
    app = create_app(tmp_path / "app")
    client = TestClient(app)
    root = tmp_path / "bank-preview-company"
    bank = root / "银行流水"
    bank.mkdir(parents=True)
    write_statement_pdf(bank / "2026-07.pdf", statement_text())
    write_receipts_pdf(bank / "receipts.pdf")
    company_id = _company(client, root)
    return client, company_id, bank, app.state.invoice_hub.company_views.bank_previews


def _stmt_url(company_id: str) -> str:
    return f"/api/v1/companies/{company_id}/bank/statement-preview-jobs"


def test_statement_preview_renders_png_text_layer_and_keep_alive(preview_setup):
    client, company_id, bank, _service = preview_setup
    before = {p: p.stat().st_mtime_ns for p in bank.rglob("*")}

    tx = client.get(f"/api/v1/companies/{company_id}/bank/transactions").json()
    preview_ref = tx["rows"][0]["preview"]
    assert preview_ref["kind"] == "bank_statement" and preview_ref["page"] == 1

    created = client.post(_stmt_url(company_id), json=preview_ref)
    assert created.status_code == 200, created.text
    job = created.json()
    assert job["initial_page"] == 1
    assert "no-store" in created.headers["cache-control"]

    page_url = job["files"][0]["page_url_template"].replace("{page_number}", "1")
    png = client.get(page_url)
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
    assert "no-store" in png.headers["cache-control"]

    layer = client.get(page_url + "/layer")
    assert layer.status_code == 200
    assert client.post(job["keep_alive_url"]).status_code == 200
    assert {p: p.stat().st_mtime_ns for p in bank.rglob("*")} == before


@pytest.mark.parametrize(
    "tamper",
    [
        {"token": "forged"},
        {"kind": "receipt"},
        {"company_id": "other"},
        {"dir_key": "cost_invoice_dir"},
        {"source_ref": "src_other"},
        {"snapshot_id": "bad"},
        {"page": True},
        {"page": 0},
        {"page": 99},
        {"path": "/etc/passwd"},
    ],
)
def test_statement_preview_rejects_tampered_capabilities_and_cross_origin(preview_setup, tamper):
    client, company_id, _bank, _service = preview_setup
    tx = client.get(f"/api/v1/companies/{company_id}/bank/transactions").json()
    preview_ref = tx["rows"][0]["preview"]

    assert client.post(_stmt_url(company_id), json={**preview_ref, **tamper}).status_code == 409
    assert (
        client.post(_stmt_url(company_id), json=preview_ref, headers={"Origin": "http://evil.example"}).status_code
        in (400, 403)
    )


def test_equal_size_replacement_with_restored_mtime_and_cross_company_access_are_blocked(preview_setup, tmp_path: Path):
    client, company_id, bank, service = preview_setup
    tx = client.get(f"/api/v1/companies/{company_id}/bank/transactions").json()
    preview_ref = tx["rows"][0]["preview"]
    job = client.post(_stmt_url(company_id), json=preview_ref).json()

    other_root = tmp_path / "other-company"
    other_root.mkdir()
    other_id = _company(client, other_root, revision=1, name="乙公司")
    assert client.post(f"{_stmt_url(other_id)}/{job['job_id']}/keep-alive").status_code == 410

    source = bank / "2026-07.pdf"
    stat = source.stat()
    raw = source.read_bytes()
    replaced = raw.replace(b"/Producer", b"/ProdUcer")
    assert replaced != raw and len(replaced) == len(raw)
    source.write_bytes(replaced)
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    assert client.post(_stmt_url(company_id), json=preview_ref).status_code == 409
    assert client.post(job["keep_alive_url"]).status_code == 409

    # Cleared job returns 410.
    service._jobs.clear()
    assert client.post(job["keep_alive_url"]).status_code == 410


def test_ambiguous_duplicate_pdf_gets_no_preview_and_receipt_5_field_contract_stays_intact(preview_setup):
    client, company_id, bank, _service = preview_setup
    # Standard receipt 5-field preview endpoint still works unchanged.
    tx = client.get(f"/api/v1/companies/{company_id}/bank/transactions").json()
    receipt_ref = tx["receipts"][0]["preview"]
    assert set(receipt_ref) == {"kind", "company_id", "receipt_id", "token", "page"}
    rc_job = client.post(f"/api/v1/companies/{company_id}/receipt-preview-jobs", json=receipt_ref)
    assert rc_job.status_code == 200

    # Duplicating the statement PDF under a subfolder creates ambiguous basename+sha256 -> preview must be None.
    nested = bank / "dup"
    nested.mkdir()
    shutil.copy(bank / "2026-07.pdf", nested / "2026-07.pdf")
    tx_after = client.get(f"/api/v1/companies/{company_id}/bank/transactions").json()
    assert all(r["preview"] is None for r in tx_after["rows"])
