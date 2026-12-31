"""M2 backend tests: read-only per-transaction bank workspace API & snapshot integrity."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.test_bank_workpaper import (
    ROWS_JULY,
    statement_text,
    write_receipts_pdf,
    write_statement_pdf,
)
from tests.test_company_bank import (
    ROWS_AUGUST,
    ROWS_SEPTEMBER,
    ROWS_SEPTEMBER_AFTER_GAP,
)
from tests.test_company_views import _company

from invoice_hub.api.app import create_app


@pytest.fixture
def bank_client(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda *a, **k: None,
    )
    app = create_app(tmp_path / "app")
    client = TestClient(app)
    # Company has ONLY 银行流水 — zero invoice folders.
    root = tmp_path / "bank-only-company"
    bank = root / "银行流水"
    bank.mkdir(parents=True)
    write_statement_pdf(bank / "2026-07.pdf", statement_text())
    write_receipts_pdf(bank / "receipts.pdf")
    company_id = _company(client, root)
    return client, company_id, root, bank


def test_bank_transactions_works_without_invoices_and_preserves_enterprise_signs(bank_client):
    client, company_id, _root, bank = bank_client
    before = {p: p.stat().st_mtime_ns for p in bank.rglob("*")}

    resp = client.get(f"/api/v1/companies/{company_id}/bank/transactions")
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["ok"] is True
    assert body["state"] == "ok"
    assert body["dir_key"] == "bank_flow_dir"
    assert body["snapshot_id"]
    assert body["scope"]["balance_chain_ok"] is True
    assert body["scope"]["period_coverage_ok"] is True
    assert body["scope"]["source_conflict"] is False
    assert body["scope"]["latest_month"] == "2026-07"

    assert len(body["accounts"]) == 1
    assert body["accounts"][0]["account_tail"] == "2222"
    assert body["summary"]["scope_totals"]["opening"] == "10000.00"
    assert body["summary"]["scope_totals"]["inflow"] == "120000.00"
    assert body["summary"]["scope_totals"]["outflow"] == "51116.00"
    assert body["summary"]["scope_totals"]["closing"] == "78884.00"
    assert body["summary"]["scope_totals"]["trusted"] is True

    assert body["coverage"]["total_flows"] == 5
    assert body["coverage"]["matched"] == 5
    assert body["coverage"]["unmatched"] == 0
    assert body["coverage"]["ambiguous"] == 0
    assert body["pagination"]["total"] == 5
    assert len(body["rows"]) == 5

    # Enterprise perspective: inflow rows have positive inflow & 0.00 outflow; outflow rows have 0.00 inflow & positive outflow.
    inflows = [r for r in body["rows"] if r["direction"] == "in"]
    outflows = [r for r in body["rows"] if r["direction"] == "out"]
    assert len(inflows) == 2 and all(r["outflow"] == "0.00" and r["inflow"] != "0.00" for r in inflows)
    assert len(outflows) == 3 and all(r["inflow"] == "0.00" and r["outflow"] != "0.00" for r in outflows)
    assert all(r["match"]["status"] == "matched" and r["match"]["receipt_ref"] for r in body["rows"])
    assert all(r["preview"] and r["preview"]["kind"] == "bank_statement" and r["page"] == 1 for r in body["rows"])
    # Matching receipts are returned for the drawer with preserved 5-field receipt capability.
    assert len(body["receipts"]) == 5
    assert all(rc["preview"]["kind"] == "receipt" for rc in body["receipts"])

    # Pure read-only: no disk writes.
    assert {p: p.stat().st_mtime_ns for p in bank.rglob("*")} == before


def test_snapshot_header_pins_queries_and_returns_409_when_sources_change(bank_client):
    client, company_id, _root, bank = bank_client
    first = client.get(f"/api/v1/companies/{company_id}/bank/transactions").json()
    snap_id = first["snapshot_id"]

    # Filtered query with matching snapshot succeeds and separates scope_totals from filtered_totals.
    filtered = client.get(
        f"/api/v1/companies/{company_id}/bank/transactions",
        params={"direction": "in", "page_size": 2, "sort": "amount_desc"},
        headers={"X-InvoiceHub-Bank-Snapshot": snap_id},
    )
    assert filtered.status_code == 200
    fbody = filtered.json()
    assert fbody["summary"]["scope_totals"]["row_count"] == 5
    assert fbody["summary"]["scope_totals"]["outflow"] == "51116.00"
    assert fbody["summary"]["filtered_totals"]["row_count"] == 2
    assert fbody["summary"]["filtered_totals"]["inflow"] == "120000.00"
    assert fbody["summary"]["filtered_totals"]["outflow"] == "0.00"

    # Adding an August statement changes the snapshot -> stale snapshot header must fail with 409.
    write_statement_pdf(
        bank / "2026-08.pdf",
        statement_text(ROWS_AUGUST, start="20260801", end="20260831", opening="78,884.00"),
    )
    stale = client.get(
        f"/api/v1/companies/{company_id}/bank/transactions",
        headers={"X-InvoiceHub-Bank-Snapshot": snap_id},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "BANK_SNAPSHOT_STALE"

    # Fresh request without stale header sees the new 2-month snapshot.
    fresh = client.get(f"/api/v1/companies/{company_id}/bank/transactions")
    assert fresh.status_code == 200
    assert fresh.json()["snapshot_id"] != snap_id
    assert fresh.json()["summary"]["scope_totals"]["row_count"] == 7


def _august_statement(*, mismatch: bool, through_september: bool = False) -> str:
    rows = ROWS_AUGUST + ROWS_SEPTEMBER if through_september else ROWS_AUGUST
    text = statement_text(rows, start="20260801", end="20260930" if through_september else "20260831", opening="78,884.00")
    if not mismatch:
        return text
    # Shift all balances together so each row and the footer still reconcile.
    return (
        text.replace("78,884.00", "78,984.00")
        .replace("83,884.00", "83,984.00")
        .replace("83,000.00", "83,100.00")
        .replace("80,000.00", "80,100.00")
    )


@pytest.mark.parametrize("mismatch", [False, True])
def test_opening_continuity_follows_the_later_month_and_scoped_totals(bank_client, mismatch):
    client, company_id, _root, bank = bank_client
    text = _august_statement(mismatch=mismatch)
    write_statement_pdf(bank / "august.pdf", text)
    url = f"/api/v1/companies/{company_id}/bank/transactions"
    response = client.get(url, params={"view": "months"})
    assert response.status_code == 200
    body = response.json()
    (account,) = body["accounts"]
    july, august = body["periods"]
    errors = [issue for issue in body["issues"] if issue["level"] == "错误"]
    assert [issue["code"] for issue in errors] == (["OPENING_MISMATCH"] if mismatch else [])
    if mismatch:
        assert errors[0]["account_ref"] == account["account_ref"]
        assert errors[0]["source_ref"]
    assert body["state"] == ("partial" if mismatch else "ok")
    assert body["scope"]["period_coverage_ok"] and not body["scope"]["source_conflict"]
    assert body["scope"]["complete"] is (not mismatch)
    assert body["scope"]["balance_chain_ok"] is (not mismatch)
    assert july["ok"] and july["balance_chain_ok"] and july["closing"] == "78884.00"
    assert august["opening"] == ("78984.00" if mismatch else "78884.00")
    for entry in (account, august):
        assert entry["ok"] is (not mismatch)
        assert entry["balance_chain_ok"] is (not mismatch)
    for params, expected in [
        ({}, not mismatch),
        ({"end": "2026-07"}, True),
        ({"start": "2026-08", "direction": "in"}, not mismatch),
    ]:
        totals = client.get(url, params=params).json()["summary"]["scope_totals"]
        assert totals["trusted"] is expected
        assert totals["complete"] is expected


def test_opening_mismatch_does_not_taint_other_months_or_accounts(bank_client):
    client, company_id, _root, bank = bank_client
    text = _august_statement(mismatch=True, through_september=True)
    write_statement_pdf(bank / "aug-sep.pdf", text)
    # Another bank with the same account number must not join this chain.
    other = _august_statement(mismatch=False)
    write_statement_pdf(bank / "other.pdf", other.replace("中国银行测试支行", "中国银行乙支行"))
    url = f"/api/v1/companies/{company_id}/bank/transactions"
    body = client.get(url, params={"view": "months"}).json()
    other_account = next(a for a in body["accounts"] if a["bank_name"] == "中国银行乙支行")
    assert other_account["ok"]
    assert not body["scope"]["source_conflict"]
    assert [p["month"] for p in body["periods"] if not p["ok"]] == ["2026-08"]
    for params in ({"account_ref": other_account["account_ref"]}, {"start": "2026-09"}):
        totals = client.get(url, params=params).json()["summary"]["scope_totals"]
        assert totals["trusted"] and totals["complete"]


def test_missing_month_and_overlap_conflict_never_fabricate_zeros_or_trusted_totals(bank_client):
    client, company_id, _root, bank = bank_client
    write_statement_pdf(
        bank / "2026-09.pdf",
        statement_text(ROWS_SEPTEMBER_AFTER_GAP, start="20260901", end="20260930", opening="78,884.00"),
    )
    resp = client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "months"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["scope"]["period_coverage_ok"] is False
    assert body["summary"]["scope_totals"]["trusted"] is False
    assert body["summary"]["scope_totals"]["opening"] is None
    assert body["summary"]["scope_totals"]["closing"] is None
    august = next(p for p in body["periods"] if p["month"] == "2026-08")
    assert august["missing"] is True
    assert august["opening"] is None and august["closing"] is None

    # Now add an overlapping July statement -> triggers source_conflict & null balances for July.
    write_statement_pdf(bank / "2026-07-dup.pdf", statement_text(ROWS_JULY))
    conflict_body = client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "months"}).json()
    assert conflict_body["scope"]["source_conflict"] is True
    july = next(p for p in conflict_body["periods"] if p["month"] == "2026-07")
    assert july["source_conflict"] is True
    assert july["opening"] is None and july["closing"] is None


def test_multi_currency_and_same_tail_accounts_stay_separated(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda *a, **k: None,
    )
    app = create_app(tmp_path / "app")
    client = TestClient(app)
    root = tmp_path / "multi-acct-company"
    bank = root / "银行流水"
    bank.mkdir(parents=True)
    # Two distinct accounts sharing the exact same tail "2222", with different currencies.
    cny_text = statement_text().replace("中国银行测试支行", "中国银行甲支行")
    usd_text = (
        statement_text()
        .replace("600011112222", "900099992222")
        .replace("中国银行测试支行", "中国银行乙支行")
        .replace("人民币(CNY)", "美元(USD)")
    )
    write_statement_pdf(bank / "cny.pdf", cny_text)
    write_statement_pdf(bank / "usd.pdf", usd_text)
    company_id = _company(client, root)

    body = client.get(f"/api/v1/companies/{company_id}/bank/transactions").json()
    assert len(body["accounts"]) == 2
    assert len({a["account_ref"] for a in body["accounts"]}) == 2
    assert len({a["label"] for a in body["accounts"]}) == 2
    assert body["summary"]["scope_totals"]["multi_currency"] is True
    assert body["summary"]["scope_totals"]["inflow"] is None
    assert body["summary"]["scope_totals"]["opening"] is None

    # Filtering to one account restores exact single-currency totals.
    cny_ref = next(a["account_ref"] for a in body["accounts"] if a["bank_name"] == "中国银行甲支行")
    single = client.get(
        f"/api/v1/companies/{company_id}/bank/transactions",
        params={"account_ref": cny_ref},
    ).json()
    assert single["summary"]["scope_totals"]["multi_currency"] is False
    assert single["summary"]["scope_totals"]["inflow"] == "120000.00"
    assert single["summary"]["scope_totals"]["closing"] == "78884.00"


def test_validation_rejects_invalid_params_and_non_bank_dir_key(bank_client):
    client, company_id, _root, _bank = bank_client
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"start": "2026-09", "end": "2026-07"}).status_code == 422
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"start": "bad"}).status_code == 422
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"dir_key": "cost_invoice_dir"}).status_code == 422
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"account_ref": "acct_nonexistent"}).status_code == 422
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"page_size": 500}).status_code == 422
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "flows", "match_status": "standalone"}).status_code == 422
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "flows", "match_status": "undated"}).status_code == 422
    assert client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "receipts", "match_status": "ambiguous"}).status_code == 422


def test_receipts_pagination_over_200_server_filters_and_monthly_counts(bank_client, monkeypatch):
    from datetime import date
    from decimal import Decimal

    from invoice_hub.bank.models import BankReceipt, Counterparty
    from invoice_hub.services.company_bank_layouts import BankLayoutService

    client, company_id, _root, _bank = bank_client
    orig_discover = BankLayoutService.discover_for_root

    def discover_with_220_receipts(self, root, paths, *, parse_receipts=True):
        data = orig_discover(self, root, paths, parse_receipts=parse_receipts)
        extra = []
        # 210 dated standalone receipts in 2026-07 (tests >100 and >200 pagination/counts)
        for idx in range(210):
            extra.append(
                BankReceipt(
                    receipt_id=f"SA-{idx:03d}",
                    adapter="synthetic",
                    source_file="receipts.pdf",
                    source_sha256="sha-sa",
                    page=idx + 1,
                    title="电子回单",
                    txn_date=date(2026, 7, 15),
                    amount=Decimal("10.00") + Decimal(idx),
                    direction="收入",
                    payer=Counterparty(name=f"示例付款方{idx}", account="90001111"),
                    payee=Counterparty(name="示例企业", account="600011112222"),
                    business_type="汇款",
                    business_no="",
                    voucher_no="",
                    purpose=f"独立回单 {idx}",
                    remark="",
                    fee_name="",
                    flow_no=f"SAFN{idx:04d}",
                    receipt_no=f"SARC{idx:04d}",
                    verify_code="",
                    customer_no="",
                    taxpayer_id="",
                    tax_ticket_no="",
                )
            )
        # 5 undated standalone receipts
        for idx in range(5):
            extra.append(
                BankReceipt(
                    receipt_id=f"UD-{idx:02d}",
                    adapter="synthetic",
                    source_file="receipts.pdf",
                    source_sha256="sha-ud",
                    page=300 + idx,
                    title="电子回单",
                    txn_date=None,
                    amount=Decimal("99.00"),
                    direction="未知",
                    payer=Counterparty(name="示例未知方", account=""),
                    payee=Counterparty(name="示例企业", account=""),
                    business_type="回单",
                    business_no="",
                    voucher_no="",
                    purpose=f"无日期回单 {idx}",
                    remark="",
                    fee_name="",
                    flow_no="",
                    receipt_no=f"UDRC{idx:02d}",
                    verify_code="",
                    customer_no="",
                    taxpayer_id="",
                    tax_ticket_no="",
                )
            )
        data.receipts.extend(extra)
        return data

    monkeypatch.setattr(BankLayoutService, "discover_for_root", discover_with_220_receipts)

    # Exact per-month standalone count exceeds 200 without truncation.
    months = client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "months"}).json()
    assert months["standalone_receipts_by_month"] == {"2026-07": 210}
    assert months["receipt_counts"] == {"all": 220, "matched": 5, "standalone": 210, "undated": 5}

    # Server pagination across 3 pages for all 220 receipts.
    p1 = client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "receipts", "page": 1, "page_size": 100}).json()
    assert len(p1["receipts"]) == 100
    assert p1["pagination"] == {"page": 1, "page_size": 100, "total": 220, "has_next": True}
    assert p1["receipt_counts"] == {"all": 220, "matched": 5, "standalone": 210, "undated": 5}

    p3 = client.get(f"/api/v1/companies/{company_id}/bank/transactions", params={"view": "receipts", "page": 3, "page_size": 100}).json()
    assert len(p3["receipts"]) == 20
    assert p3["pagination"] == {"page": 3, "page_size": 100, "total": 220, "has_next": False}

    # Standalone filter excludes undated receipts and paginates past 100.
    sa_p2 = client.get(
        f"/api/v1/companies/{company_id}/bank/transactions",
        params={"view": "receipts", "match_status": "standalone", "page": 2, "page_size": 100},
    ).json()
    assert len(sa_p2["receipts"]) == 100
    assert sa_p2["pagination"]["total"] == 210
    assert sa_p2["pagination"]["has_next"] is True
    assert all(r["txn_date"] is not None and r["match_status"] == "standalone" for r in sa_p2["receipts"])
    assert sa_p2["receipt_counts"] == {"all": 220, "matched": 5, "standalone": 210, "undated": 5}

    # Undated filter retrieves all 5 undated receipts directly on page 1 (never stranded past page 1).
    ud = client.get(
        f"/api/v1/companies/{company_id}/bank/transactions",
        params={"view": "receipts", "match_status": "undated", "page": 1, "page_size": 100},
    ).json()
    assert len(ud["receipts"]) == 5
    assert ud["pagination"]["total"] == 5
    assert all(r["txn_date"] is None for r in ud["receipts"])
