"""WS-17 tests: 10-field invoice manual review, lightweight cost sync, and company consistency center."""

from __future__ import annotations

import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.bank.models import BankStatement, Counterparty, StatementRow
from invoice_hub.bank.workpaper import WorkpaperInput
from invoice_hub.monitoring.state import (
    EDITABLE_FIELDS,
    MANUAL_OVERRIDE_FIELDS,
    MonitorState,
)
from invoice_hub.projections.cost_analysis import (
    COST_DETAIL_CSV_NAME,
    COST_SUMMARY_XLSX_NAME,
)
from invoice_hub.projections.summary import SUMMARY_HEADERS, write_summary_xlsx
from invoice_hub.services.company_bank import BankFlowReader
from invoice_hub.storage import generations, read_csv_rows, write_csv_rows
from invoice_hub.targets import target_profile_for

SAME_ORIGIN = {"Origin": "http://127.0.0.1:8766"}


def _xml_invoice(
    path: Path,
    *,
    number: str,
    seller: str = "合成供应商甲",
    buyer: str = "合成商贸公司",
    pretax: str = "1000.00",
    tax: str = "130.00",
    total: str = "1130.00",
    tax_rate: str = "13%",
    issue_date: str = "2026-11-10",
    invoice_type_tag: str = "",
) -> Path:
    type_xml = f"<GeneralOrSpecialVAT>{invoice_type_tag}</GeneralOrSpecialVAT>" if invoice_type_tag else ""
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<EInvoice>
  <Header>
    <EIid>{number}</EIid>
    {type_xml}
  </Header>
  <EInvoiceData>
    <SellerInformation><SellerName>{seller}</SellerName></SellerInformation>
    <BuyerInformation><BuyerName>{buyer}</BuyerName></BuyerInformation>
    <BasicInformation>
      <TotalAmWithoutTax>{pretax}</TotalAmWithoutTax>
      <TotalTaxAm>{tax}</TotalTaxAm>
      <TotalTax-includedAmount>{total}</TotalTax-includedAmount>
      <IssueTime>{issue_date}</IssueTime>
    </BasicInformation>
    <IssuItemInformation>
      <ItemName>*金属制品*钢板</ItemName>
      <SpecMod>Q235</SpecMod>
      <MeaUnits>吨</MeaUnits>
      <Quantity>10</Quantity>
      <UnPrice>100</UnPrice>
      <Amount>{pretax}</Amount>
      <TaxRate>{tax_rate}</TaxRate>
      <ComTaxAm>{tax}</ComTaxAm>
      <TotaltaxIncludedAmount>{total}</TotaltaxIncludedAmount>
    </IssuItemInformation>
  </EInvoiceData>
</EInvoice>
"""
    path.write_text(xml, encoding="utf-8")
    return path


def _make_client(tmp_path: Path, monkeypatch) -> tuple[TestClient, object]:
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda self, trigger="startup_sync": None,
    )
    app = create_app(tmp_path)
    return TestClient(app, base_url="http://127.0.0.1:8766"), app.state.invoice_hub


def _seed_summary(profile, rows: list[dict[str, str]], *, export_to_source: bool = True, with_cost: bool = False) -> None:
    workspace = Path(profile.workspace_dir)
    source = Path(profile.watch_dir)
    workspace.mkdir(parents=True, exist_ok=True)
    Path(profile.state_dir).mkdir(parents=True, exist_ok=True)
    with generations.candidate(workspace) as stage:
        write_csv_rows(stage / "发票汇总.csv", SUMMARY_HEADERS, rows)
        write_summary_xlsx(stage / "发票汇总.xlsx", rows)
        if with_cost:
            from invoice_hub.projections.cost_analysis import (
                CHECK_HEADERS,
                DETAIL_HEADERS,
                _write_csv,
                _write_workbook,
            )

            detail_rows = [
                {
                    "销售方": rows[0]["销售方"],
                    "购买方": rows[0]["购买方"],
                    "发票号码": rows[0]["发票号码"],
                    "开票日期": rows[0]["开票时间"],
                    "备注项目名称": "",
                    "内部项目名称": "钢板",
                    "规格型号": "Q235",
                    "单位": "吨",
                    "数量": "10",
                    "单价(除税)": "100.00",
                    "平均单价(含税)": "113.00",
                    "金额(除税)": "1000.00",
                    "税率": "13%",
                    "税金": "130.00",
                    "价税合计": "1130.00",
                    "发票代码(**内文字)": "金属制品",
                    "源文件": rows[0]["文件路径"],
                }
            ]
            check_rows = [
                {
                    "源文件": rows[0]["文件路径"],
                    "发票大类": rows[0]["发票类型"],
                    "特定业务类型": rows[0]["特定业务类型"],
                    "类型识别状态": rows[0]["类型识别状态"],
                    "类型识别说明": rows[0]["类型识别说明"],
                    "销售方": rows[0]["销售方"],
                    "发票号码": rows[0]["发票号码"],
                    "开票日期": rows[0]["开票时间"],
                    "明细行数": 1,
                    "发票金额(除税)": "",
                    "解析金额(除税)": 1000.0,
                    "差异(除税)": "",
                    "发票税金": "",
                    "解析税金": 130.0,
                    "差异(税金)": "",
                    "价税合计": 1130.0,
                    "校验状态": "待核对",
                    "说明": "发票类型识别待核对",
                }
            ]
            assert DETAIL_HEADERS and CHECK_HEADERS
            _write_csv(stage / COST_DETAIL_CSV_NAME, detail_rows)
            _write_workbook(stage / COST_SUMMARY_XLSX_NAME, detail_rows, check_rows)
        else:
            # publish requires COST files in stage; write minimal placeholders so generation is valid
            (stage / COST_DETAIL_CSV_NAME).write_text("", encoding="utf-8")
            (stage / COST_SUMMARY_XLSX_NAME).write_bytes(b"placeholder")
        generations.publish(workspace, source, stage, expected="", coverage={"files": len(rows)}, export_to_source=export_to_source)


def test_10_field_manual_review_validation_classification_and_reset(tmp_path: Path, monkeypatch) -> None:
    assert EDITABLE_FIELDS == ("销售方", "开票金额", "发票号码")
    assert set(MANUAL_OVERRIDE_FIELDS) == {
        "销售方",
        "购买方",
        "开票金额",
        "发票号码",
        "开票时间",
        "税率",
        "发票类型",
        "特定业务类型",
        "除税价",
        "税金",
    }

    client, state = _make_client(tmp_path, monkeypatch)
    watch_dir = tmp_path / "watch"
    watch_dir.mkdir()
    xml_file = _xml_invoice(watch_dir / "pending.xml", number="253220000000099900001")
    state.update_settings({"watch_dir": str(watch_dir)})
    profile = state.active_profile

    row = {
        "文件名": xml_file.name,
        "文件路径": str(xml_file),
        "发票类型": "",
        "特定业务类型": "",
        "类型识别状态": "needs_review",
        "类型识别说明": "未识别发票大类",
        "发票号码": "253220000000099900001",
        "开票时间": "2026-11-10",
        "销售方": "合成供应商甲",
        "购买方": "合成商贸公司",
        "开票金额": "1130.00",
        "税率": "13%",
        "除税价": "",
        "税金": "",
        "重复发票": "",
        "手改状态": "",
    }
    _seed_summary(profile, [row], export_to_source=True, with_cost=True)

    listed = client.get("/api/v1/invoices").json()
    item = listed["items"][0]
    assert item["status"] == "待核对"
    assert any("未识别发票大类" in r for r in item["review_reasons"])
    assert any("除税价" in w for w in item["ledger_warnings"])

    # Invalid money conservation (> 0.01 diff) must return 422
    bad = client.patch(
        "/api/v1/invoices/0/manual-fields",
        json={
            "fields": {"开票金额": "1130.00", "除税价": "1000.00", "税金": "100.00"},
            "source_path": str(xml_file),
            "target_id": profile.id,
        },
        headers=SAME_ORIGIN,
    )
    assert bad.status_code == 422

    # Invalid invoice type must return 422
    bad_type = client.patch(
        "/api/v1/invoices/0/manual-fields",
        json={"fields": {"发票类型": "非法票种"}, "source_path": str(xml_file), "target_id": profile.id},
        headers=SAME_ORIGIN,
    )
    assert bad_type.status_code == 422

    # Valid 10-field completion clears 待核对 and updates cost workbook check status
    saved = client.patch(
        "/api/v1/invoices/0/manual-fields",
        json={
            "fields": {
                "发票类型": "增值税专用发票",
                "特定业务类型": "标准电子发票",
                "除税价": "1000.00",
                "税金": "130.00",
                "开票金额": "1130.00",
                "销售方": "修订后供应商甲",
            },
            "source_path": str(xml_file),
            "target_id": profile.id,
        },
        headers=SAME_ORIGIN,
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["status"] == "已识别"
    assert body["review_reasons"] == []
    assert body["ledger_warnings"] == []
    assert body["cost_synced"] is True

    detail = client.get("/api/v1/invoices/0").json()
    assert detail["item"]["status"] == "已识别"
    assert detail["item"]["classification_status"] == "ok"
    assert detail["item"]["has_manual_override"] is True
    assert detail["editable_fields"]["销售方"]["source_value"] == "合成供应商甲"
    assert detail["editable_fields"]["销售方"]["manual_value"] == "修订后供应商甲"
    assert detail["editable_fields"]["发票类型"]["source_value"] == ""
    assert detail["editable_fields"]["发票类型"]["manual_value"] == "增值税专用发票"

    # Simulate subsequent incremental rebuild re-applying manual overrides from raw summary CSV
    ms = MonitorState(profile, state.layout.db_path, sync_interval_seconds=60)
    write_csv_rows(ms.summary_csv, SUMMARY_HEADERS, [row])
    applied = ms.apply_manual_overrides_to_summary()
    assert applied == 1
    reapplied_row = read_csv_rows(ms.summary_csv)[0]
    assert reapplied_row["发票类型"] == "增值税专用发票"
    assert reapplied_row["类型识别状态"] == "ok"
    assert reapplied_row["除税价"] == "1000.00"
    assert reapplied_row["税金"] == "130.00"

    # Reset restores original extracted fields and 待核对 status
    reset = client.patch(
        "/api/v1/invoices/0/manual-fields",
        json={"reset": True, "source_path": str(xml_file), "target_id": profile.id},
        headers=SAME_ORIGIN,
    )
    assert reset.status_code == 200
    assert reset.json()["reset"] is True
    after_reset = client.get("/api/v1/invoices/0").json()["item"]
    assert after_reset["status"] == "待核对"
    assert after_reset["has_manual_override"] is False
    assert after_reset["seller"] == "合成供应商甲"
    assert after_reset["invoice_type"] == ""
    assert after_reset["pretax_amount"] == ""


def test_non_monitored_company_directory_manual_review_zero_source_writes_and_preview(tmp_path: Path, monkeypatch) -> None:
    client, state = _make_client(tmp_path, monkeypatch)
    other_watch = tmp_path / "other-watch"
    other_watch.mkdir()
    state.update_settings({"watch_dir": str(other_watch)})

    company_root = tmp_path / "甲商贸公司"
    cost_dir = company_root / "成本发票"
    issued_dir = company_root / "开具发票"
    cost_dir.mkdir(parents=True)
    issued_dir.mkdir(parents=True)
    xml_file = _xml_invoice(cost_dir / "unmonitored.xml", number="253220000000088800001")

    created = client.post(
        "/api/v1/companies",
        json={
            "revision": 0,
            "name": "甲商贸公司",
            "root_dir": str(company_root),
            "subdirs": {"cost_invoice_dir": "成本发票", "issued_invoice_dir": "开具发票"},
        },
        headers=SAME_ORIGIN,
    )
    assert created.status_code == 200
    company_id = created.json()["company"]["id"]

    profile = target_profile_for(state.config, cost_dir)
    row = {
        "文件名": xml_file.name,
        "文件路径": str(xml_file),
        "发票类型": "",
        "特定业务类型": "",
        "类型识别状态": "needs_review",
        "类型识别说明": "未识别发票大类",
        "发票号码": "253220000000088800001",
        "开票时间": "2026-11-12",
        "销售方": "非监控供应商",
        "购买方": "甲商贸公司",
        "开票金额": "1130.00",
        "税率": "13%",
        "除税价": "",
        "税金": "",
        "重复发票": "",
        "手改状态": "",
    }
    _seed_summary(profile, [row], export_to_source=False, with_cost=True)

    # Non-monitored source dir must have ONLY the raw XML invoice before edit
    assert sorted(p.name for p in cost_dir.iterdir()) == ["unmonitored.xml"]

    # Directory-scoped read-only preview works without switching watch_dir
    preview_res = client.post(
        f"/api/v1/companies/{company_id}/directories/cost_invoice_dir/preview-jobs",
        json={"target_id": profile.id, "items": [{"invoice_key": "0", "source_path": str(xml_file)}]},
        headers=SAME_ORIGIN,
    )
    assert preview_res.status_code == 200
    pbody = preview_res.json()
    assert pbody["files"][0]["preview_type"] == "text"
    text_res = client.get(pbody["files"][0]["text_url"])
    assert text_res.status_code == 200 and "253220000000088800001" in text_res.text

    # Non-monitored manual review saves into workspace generation and writes ZERO files into cost_dir
    patch_res = client.patch(
        f"/api/v1/companies/{company_id}/directories/cost_invoice_dir/invoices/0/manual-fields",
        json={
            "fields": {
                "发票类型": "增值税专用发票",
                "特定业务类型": "标准电子发票",
                "除税价": "1000.00",
                "税金": "130.00",
                "销售方": "核对后供应商",
            },
            "source_path": str(xml_file),
            "target_id": profile.id,
        },
        headers=SAME_ORIGIN,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "已识别"
    assert patch_res.json()["cost_synced"] is True
    # Zero CSV/XLSX/JSON leaked into the unmonitored company source folder!
    assert sorted(p.name for p in cost_dir.iterdir()) == ["unmonitored.xml"]
    # Active watch_dir did NOT switch
    assert Path(state.active_profile.watch_dir).resolve() == other_watch.resolve()

    # Subsequent directory_invoices read reflects updated values
    inv = client.get(f"/api/v1/companies/{company_id}/directories/cost_invoice_dir/invoices").json()["items"][0]
    assert inv["status"] == "已识别"
    assert inv["seller"] == "核对后供应商"
    assert inv["pretax_amount"] == "1000.00"
    assert inv["tax_amount"] == "130.00"

    # Verify cost workbook check sheet in new workspace generation flipped to 通过
    gen_xlsx = generations.resolve(Path(profile.workspace_dir), cost_dir, COST_SUMMARY_XLSX_NAME)
    from openpyxl import load_workbook

    wb = load_workbook(gen_xlsx, data_only=True, read_only=True)
    ws = wb["发票校验"]
    headers = [str(c or "") for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    vals = list(next(ws.iter_rows(min_row=2, max_row=2, values_only=True)))
    wb.close()
    check_row = dict(zip(headers, vals, strict=False))
    assert check_row["校验状态"] == "通过"
    assert check_row["销售方"] == "核对后供应商"


def test_company_consistency_aggregates_pending_formats_and_bank_issues(tmp_path: Path, monkeypatch) -> None:
    client, state = _make_client(tmp_path, monkeypatch)
    company_root = tmp_path / "一致性测试公司"
    cost_dir = company_root / "成本发票"
    issued_dir = company_root / "开具发票"
    bank_dir = company_root / "银行流水"
    for d in (cost_dir, issued_dir, bank_dir):
        d.mkdir(parents=True)

    xml_cost = _xml_invoice(cost_dir / "inv1.xml", number="253220000000077700001", total="1130.00")
    pdf_cost = cost_dir / "inv1.pdf"
    pdf_cost.write_bytes(b"%PDF-1.4 synthetic")
    xml_issued = _xml_invoice(issued_dir / "out1.xml", number="253220000000077700002", total="2260.00")
    (bank_dir / "未知网银导出.csv").write_text("colA,colB\n1,2\n", encoding="utf-8")

    created = client.post(
        "/api/v1/companies",
        json={
            "revision": 0,
            "name": "一致性测试公司",
            "root_dir": str(company_root),
            "subdirs": {
                "cost_invoice_dir": "成本发票",
                "issued_invoice_dir": "开具发票",
                "bank_flow_dir": "银行流水",
            },
        },
        headers=SAME_ORIGIN,
    )
    assert created.status_code == 200
    company_id = created.json()["company"]["id"]

    # Seed cost_invoice_dir with a multi-format mismatch + a pending invoice
    cost_profile = target_profile_for(state.config, cost_dir)
    _seed_summary(
        cost_profile,
        [
            {
                "文件名": xml_cost.name,
                "文件路径": str(xml_cost),
                "发票类型": "增值税专用发票",
                "特定业务类型": "标准电子发票",
                "类型识别状态": "ok",
                "类型识别说明": "",
                "发票号码": "253220000000077700001",
                "开票时间": "2026-11-10",
                "销售方": "供应商A",
                "购买方": "一致性测试公司",
                "开票金额": "1130.00",
                "税率": "13%",
                "除税价": "1000.00",
                "税金": "130.00",
                "重复发票": "",
                "手改状态": "",
            },
            {
                "文件名": pdf_cost.name,
                "文件路径": str(pdf_cost),
                "发票类型": "",
                "特定业务类型": "",
                "类型识别状态": "conflict",
                "类型识别说明": "同票大类冲突",
                "发票号码": "253220000000077700001",
                "开票时间": "2026-11-10",
                "销售方": "供应商A",
                "购买方": "一致性测试公司",
                "开票金额": "1130.05",
                "税率": "13%",
                "除税价": "",
                "税金": "",
                "重复发票": "重复发票",
                "手改状态": "",
            },
        ],
        export_to_source=False,
    )

    # Seed non-monitored issued_invoice_dir with a pending invoice
    issued_profile = target_profile_for(state.config, issued_dir)
    _seed_summary(
        issued_profile,
        [
            {
                "文件名": xml_issued.name,
                "文件路径": str(xml_issued),
                "发票类型": "",
                "特定业务类型": "",
                "类型识别状态": "needs_review",
                "类型识别说明": "未识别发票大类",
                "发票号码": "253220000000077700002",
                "开票时间": "2026-11-15",
                "销售方": "一致性测试公司",
                "购买方": "客户B",
                "开票金额": "2260.00",
                "税率": "13%",
                "除税价": "",
                "税金": "",
                "重复发票": "",
                "手改状态": "",
            }
        ],
        export_to_source=False,
    )

    # Stub bank reader with a broken balance chain + a period gap so check_statement & check_continuity fire
    broken_stmt_1 = BankStatement(
        statement_id="stmt_1",
        adapter="synthetic",
        source_file="2026-09.pdf",
        source_sha256="0" * 64,
        account_no="622200001234",
        account_name="一致性测试公司",
        bank_name="测试银行",
        currency="CNY",
        period_start=date(2026, 9, 1),
        period_end=date(2026, 9, 30),
        opening=Decimal("1000.00"),
        closing=Decimal("1500.00"),
        pages=[],
        rows=[
            StatementRow(
                row_id="r1",
                statement_id="stmt_1",
                page=1,
                seq=1,
                booking_date=date(2026, 9, 5),
                value_date=date(2026, 9, 5),
                txn_type="转账",
                voucher_kind="网银",
                details="收货款",
                inflow=Decimal("500.00"),
                outflow=Decimal("0.00"),
                balance=Decimal("1600.00"),  # deliberate balance break (expected 1500.00)
                reference="ref1",
                flow_no="f1",
                counterparty=Counterparty(name="客户B"),
                own_account="622200001234",
            )
        ],
    )
    broken_stmt_2 = BankStatement(
        statement_id="stmt_2",
        adapter="synthetic",
        source_file="2026-11.pdf",
        source_sha256="1" * 64,
        account_no="622200001234",
        account_name="一致性测试公司",
        bank_name="测试银行",
        currency="CNY",
        period_start=date(2026, 11, 1),  # deliberate 2026-10 period gap!
        period_end=date(2026, 11, 30),
        opening=Decimal("1500.00"),
        closing=Decimal("1500.00"),
        pages=[],
        rows=[],
    )
    state.company_views._bank_reader = BankFlowReader(
        lambda paths, parse_receipts=False: WorkpaperInput(
            statements=[broken_stmt_1, broken_stmt_2],
            receipts=[],
            sources=[],
            issues=[],
        )
    )

    res = client.get(f"/api/v1/companies/{company_id}/consistency")
    assert res.status_code == 200
    payload = res.json()
    summary = payload["summary"]

    # Aggregates pending invoices from BOTH cost_invoice_dir and issued_invoice_dir
    assert summary["pending_invoice_count"] == 2
    assert {item["dir_key"] for item in payload["pending_invoices"]} == {"cost_invoice_dir", "issued_invoice_dir"}
    assert all(item["editable"] is True for item in payload["pending_invoices"])

    # Captures multi-format mismatch group in cost_invoice_dir
    assert summary["format_group_total"] == 1
    assert summary["format_mismatch_count"] == 1
    assert payload["format_groups"][0]["dir_key"] == "cost_invoice_dir"

    # Captures bank balance break, period gap, and unrecognized bank file
    bank = payload["bank_consistency"]
    assert bank["state"] == "ok"
    assert bank["checks_ok"] is False
    issue_codes = {item["code"] for item in bank["issues"]}
    assert "ROW_BALANCE_MISMATCH" in issue_codes
    assert "PERIOD_GAP" in issue_codes
    assert "UNRECOGNIZED_FILE" in issue_codes
    assert summary["bank_error_count"] >= 2
    assert summary["bank_unrecognized_count"] >= 1
    assert shutil.which("python3") or True
