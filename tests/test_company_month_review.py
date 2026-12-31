"""Synthetic, isolated monthly review and payment evidence."""
from decimal import Decimal

import fitz
import pytest
from openpyxl import Workbook

from invoice_hub.services.company_compare_details import attach_details
from invoice_hub.services.company_month_review import NAME
from invoice_hub.services.company_settlement import build_settlement_check
from invoice_hub.services.source_move import period_folder_check
from test_bank_workpaper import (
    OWN,
    SUPPLIER,
    statement_text,
    write_receipts_pdf,
    write_statement_pdf,
)
from test_company_settlement import SELLER, N, bank, invoice
from test_company_views import _company, _sync, app, client  # noqa: F401
from test_summary_and_costs import _xml_invoice
from test_workspace_p3 import CSV, _save_profile


def _statistics(path, labels):
    with fitz.open() as doc:
        for label in labels:
            page = doc.new_page()
            page.insert_text((32, 50), label, fontname="china-s")
        doc.save(path)


def _command(client, base, **values):  # noqa: F811
    current = client.get(base + "/month-review").json()
    return {"revision": current["revision"], "scope": current["scope"], "confirm": True, **values}


def test_statistics_are_not_deduction_lists(client, tmp_path):  # noqa: F811
    root = tmp_path / "企业"
    folder = root / "进项抵扣"
    folder.mkdir(parents=True)
    title = "抵扣勾选统计表 税款所属期："
    _statistics(folder / "7月.pdf", [title + "202605"])
    _statistics(folder / "两期.pdf", [title + "2026年6月", title + "202607"])
    _statistics(folder / "其他.pdf", ["税款所属期：202605"])
    _statistics(folder / "跨月.pdf", [title + "2026-06-01至2026-07-01"])
    company = _company(client, root)
    base = f"/api/v1/companies/{company}"
    result = period_folder_check(folder, "input_deduction_dir")
    assert {i["file"]: i["target"] for i in result["items"]} == {
        "7月.pdf": "2026-05", "两期.pdf": "", "其他.pdf": "", "跨月.pdf": ""}
    review = client.get(base + "/month-review").json()
    assert review["sources"]["deduction"]["months"] == ["2026-05"]
    assert client.get(base + "/compare?a=cost_invoice_dir&b=input_deduction_dir").json()["state"] == "no_lists"
    preview = client.post(base + "/period-folders/moves", json={"key": "input_deduction_dir",
                          "items": [{"file": "7月.pdf", "target": "2026-05"}]}).json()
    assert (folder / "7月.pdf").is_file()
    (folder / "2026-05").mkdir()
    for target in ("2026-06", str(folder / "2026-05")):
        assert client.post(base + "/period-folders/moves", json={"key": "input_deduction_dir",
                           "items": [{"file": "7月.pdf", "target": target}]}).status_code == 422
    (folder / "2026-05").rmdir()
    assert client.post(base + f"/period-folders/moves/{preview['job_id']}/confirm", json={"confirmed": True}).json()["moved_count"] == 1


def test_statistics_month_requires_the_result_heading_and_one_unambiguous_period(tmp_path):
    folder = tmp_path / "进项抵扣"
    folder.mkdir()
    heading = "抵扣类勾选统计结果\n"
    month = "所属月份：2025年02月"
    examples = {
        "合成统计.pdf": [heading + month + "\n打印日期：2025年03月", month],
        "同名字段.pdf": ["工资明细\n" + month],
        "缺月份.pdf": [heading + "打印日期：2025年02月"],
        "月份冲突.pdf": [heading + month, "所属月份：2025年03月"],
        "标签冲突.pdf": [heading + month, "税款所属期：202503"],
        "跨月.pdf": [heading + month + "至2025年03月"],
        "换行区间.pdf": [heading + month + "\n至2025年03月"],
        "跨页区间.pdf": [heading + month, "～2025年03月"],
        "其他字段.pdf": [heading + "入账" + month],
        "不完整.pdf": [heading + month, "所属月份："],
    }
    for name, labels in examples.items():
        _statistics(folder / name, labels)
    result = period_folder_check(folder, "input_deduction_dir")
    assert {i["file"]: i["target"] for i in result["items"]} == {
        name: "2025-02" if name == "合成统计.pdf" else "" for name in examples
    }


def test_approved_bank_tables_use_content_and_recheck_mapping(client, tmp_path):  # noqa: F811
    root = tmp_path / "企业"
    folder = root / "银行流水"
    folder.mkdir(parents=True)
    (folder / "7月.csv").write_text(CSV, encoding="utf-8")
    company = _company(client, root)
    base = f"/api/v1/companies/{company}/period-folders"
    assert client.get(base + "?key=bank_flow_dir").json()["items"][0]["status"] == "unknown"
    _save_profile(client, company)
    workbook = Workbook()
    for row in CSV.strip().splitlines():
        workbook.active.append(row.split(","))
    workbook.save(folder / "另一个.xlsx")
    (folder / "跨月.csv").write_text(CSV.replace("06-03", "07-03"), encoding="utf-8")
    result = client.get(base + "?key=bank_flow_dir").json()
    assert {r["file"]: r["content_period"] for r in result["items"]} == {
        "7月.csv": "2026-06", "另一个.xlsx": "2026-06", "跨月.csv": ""}
    plan = client.post(base + "/moves", json={"key": "bank_flow_dir", "items": [{"file": "7月.csv", "target": "2026-06"}]}).json()
    (root / "银行版式.json").rename(root / "old.json")
    assert client.post(base + f"/moves/{plan['job_id']}/confirm", json={"confirmed": True}).status_code == 409
    assert (folder / "7月.csv").is_file()


def test_empty_confirmation_is_explicit_scoped_and_reversible(app, client, tmp_path):  # noqa: F811
    root = tmp_path / "企业"
    folder = root / "成本发票"
    folder.mkdir(parents=True)
    company = _company(client, root)
    base = f"/api/v1/companies/{company}"
    url = base + "/month-review"
    current = client.get(url).json()
    source = current["sources"]["input"]
    assert current["empty"] == {} and not (root / NAME).exists()
    command = _command(client, base, action="empty", kind="input", month="2026-06", identity=source["identity"], enabled=True)
    for patch in ({"month": "2099-01"}, {"month": "2026-13"}, {"kind": "bank"}, {"confirm": False}, {"identity": ""}):
        assert client.put(url, json={**command, **patch}).status_code in (409, 422)
    assert client.put(url, json=command).status_code == 200
    assert client.put(url, json=command).status_code == 409
    (folder / "a.xml").write_text(_xml_invoice(N[1], SELLER, OWN, [("12E", "1", "100", "13", "材料")]), encoding="utf-8")
    assert client.get(url).json()["sources"]["input"]["reason"]
    _sync(app, folder)
    result = client.get(url).json()
    assert result["empty"] == {"input/2026-06": source["identity"]}
    month = result["sources"]["input"]["months"][0]
    revoke = _command(client, base, action="empty", kind="input", month="2026-06", enabled=False)
    assert client.put(url, json=revoke).status_code == 200
    assert client.put(url, json=_command(client, base, action="empty", kind="input", month=month,
                                        identity=source["identity"], enabled=True)).status_code == 422
    (root / NAME).write_text('{"version":2}', encoding="utf-8")
    assert client.get(url).status_code == 409
    assert client.put(url, json=command).status_code == 409 and (root / NAME).read_text(encoding="utf-8") == '{"version":2}'
    app.state.invoice_hub.company_views.bound_source_roles = lambda _: {"issued_invoice_dir"}
    assert client.get(url).status_code == 409
    assert client.put(url, json=command).status_code == 409


def test_expense_confirmation_conflicts_on_new_attachments_and_duplicate_keys(app, client, tmp_path):  # noqa: F811
    root = tmp_path / "企业"
    expense = root / "费用报销"
    expense.mkdir(parents=True)
    cid = _company(client, root)
    base = f"/api/v1/companies/{cid}"
    url = base + "/month-review"
    identity = client.get(url).json()["sources"]["expense"]["identity"]
    command = _command(client, base, action="empty", kind="expense", month="2026-06", identity=identity, enabled=True)
    assert client.put(url, content=b'{"lines":{"x":1,"x":2}}', headers={"content-type": "application/json"}).status_code == 422
    assert client.put(url, json=command).status_code == 200
    (expense / "附件.png").write_bytes(b"synthetic")
    assert client.get(url).json()["sources"]["expense"]["reason"]
    assert client.put(url, json=_command(client, base, action="empty", kind="expense", month="2026-05",
                                        identity=identity, enabled=True)).status_code == 422
    (expense / "报销.xml").write_text(_xml_invoice(N[1], SELLER, OWN, [("12E", "1", "100", "13", "材料")]), encoding="utf-8")
    _sync(app, expense)
    evidence = client.get(url).json()["sources"]["expense"]
    assert evidence["months"] and evidence["reason"]
    state = root / NAME
    state.write_text(state.read_text(encoding="utf-8").replace('"revision":', '"revision": 2, "revision":'), encoding="utf-8")
    assert client.get(url).status_code == 409


@pytest.mark.parametrize("side", ["payable", "receivable"])
def test_manual_many_to_many_preserves_balances_without_double_matching(side):
    rows = [invoice(N[n], "2026-06-01", amount, side=side) for n, amount in [(1, "300"), (2, "100")]]
    flows = bank(*[(day, SELLER, amount if side == "payable" else "", amount if side == "receivable" else "")
                   for day, amount in [("2026-07-02", "200"), ("2026-07-03", "180")]])
    first = build_settlement_check(rows, flows, side=side)
    a, b = [i["allocation"]["key"] for i in first["records"]["a"]]
    f, g = [i["allocation"]["key"] for i in first["records"]["b"]]
    splits = {f: {"side": side, "date": "2026-07-02", "lines": {a: "150.00", b: "50.00"}},
              g: {"side": side, "date": "2026-07-03", "lines": {a: "150.00", b: "20.00"}}}
    result = build_settlement_check(rows, flows, side=side, splits=splits)
    attach_details(result)
    assert result["totals"] == first["totals"] and result["checks_ok"]
    assert [r["flow_match"] for r in result["records"]["a"]] == ["matched", "partial"]
    assert result["parties"][0]["unpaid"][0]["remaining"] == "30.00"
    assert result["parties"][0]["unallocated"][0]["remaining"] == "10.00"
    assert len(result["records"]["a"][0]["detail"]["record_ids"]["b"]) == 2
    assert sum(Decimal(link["amount"]) for link in result["allocations"]) == Decimal("370")
    prior = build_settlement_check(rows, flows, side=side, splits=splits, end="2026-06")
    assert not prior["allocations"] and not prior["stale_allocations"]
    rebound = build_settlement_check(rows, flows, side=side, splits=splits, binding="rebound")
    assert not rebound["allocations"] and len(rebound["stale_allocations"]) == 2
    assert all(row["flow_match"] is None for row in rebound["records"]["a"])
    flows.statements[0].source_sha256 = "replacement"
    changed = build_settlement_check(rows, flows, side=side, splits=splits)
    assert not changed["allocations"] and len(changed["stale_allocations"]) == 2


def test_split_api_rejects_invalid_amounts_party_dates_and_changed_sources(app, client, tmp_path):  # noqa: F811
    root = tmp_path / "企业"
    folder = root / "成本发票"
    folder.mkdir(parents=True)
    bank_dir = root / "银行流水"
    bank_dir.mkdir()
    for n in (1, 2, 3, 4):
        xml = _xml_invoice(N[n], SUPPLIER if n != 3 else "其他供应商", OWN, [("12E", "10", "30000", "3900", "钢筋")])
        if n == 4:
            import re
            xml = re.sub("<IssueDate>.*?</IssueDate>", "<IssueDate>2026-07-10</IssueDate>", xml)
        (folder / f"{n}.xml").write_text(xml, encoding="utf-8")
    write_statement_pdf(bank_dir / "7月.pdf", statement_text())
    write_receipts_pdf(bank_dir / "receipt.pdf")
    cid = _company(client, root)
    _sync(app, folder)
    base = f"/api/v1/companies/{cid}"
    url = base + "/month-review"
    query = base + "/compare?a=cost_invoice_dir&b=bank_flow_dir"
    book = client.get(query).json()
    keys = {r["invoice_number"]: r["allocation"]["key"] for r in book["records"]["a"]}
    flow = next(r["allocation"]["key"] for r in book["records"]["b"] if r["amount"] == "50000.00")
    command = _command(client, base, action="allocate", flow=flow, side="payable", token=book["allocation_token"])
    for lines in ({keys[N[1]]: v} for v in ["0", "-0.01", "1.001", 1, "NaN", "33900.01"]):
        assert client.put(url, json={**command, "lines": lines}).status_code == 422
    for lines in [{keys[N[3]]: "1"}, {keys[N[4]]: "1"}, {keys[N[1]]: "33900", keys[N[2]]: "20000"}]:
        assert client.put(url, json={**command, "lines": lines}).status_code == 422
    request = {**command, "lines": {keys[N[1]]: "33900", keys[N[2]]: "16100"}}
    assert client.put(url, json=request).status_code == 200
    assert client.put(url, json=request).status_code == 409
    updated = client.get(query).json()
    assert updated["checks_ok"] and len(updated["allocations"]) == 2
    assert len(next(r for r in updated["receipts"] if r["amount"] == "50000.00")["detail"]["record_ids"]["a"]) == 2
    (folder / "2.xml").touch()
    suspended = client.get(query).json()
    assert not suspended["allocations"] and suspended["stale_allocations"][0]["key"] == flow
    closing = url + "/closing?month=" + suspended["stale_allocations"][0]["date"][:7]
    assert any(i["code"] == "allocation" for i in client.get(closing).json()["items"])
    revoke = _command(client, base, action="allocate", flow=flow, side="payable", lines={})
    assert client.put(url, json=revoke).status_code == 200
    assert not client.get(query).json()["allocations"]
    assert not any(i["code"] == "allocation" for i in client.get(closing).json()["items"])


def test_voucher_trace_rechecks_recon_and_does_not_edit_draft(app, client, tmp_path):  # noqa: F811
    from test_company_vouchers import NAME as draft
    from test_company_vouchers import REVIEW_COLUMNS, REVIEW_SHEET, _row

    root = tmp_path / "企业"
    cost, bank_dir, drafts = (root / k for k in ("成本发票", "银行流水", "做账草稿"))
    for path in (cost, bank_dir, drafts):
        path.mkdir(parents=True)
    (cost / "a.xml").write_text(_xml_invoice(N[1], SUPPLIER, OWN, [("1", "1", "44247.79", "5752.21", "钢筋")]), encoding="utf-8")
    write_statement_pdf(bank_dir / "7月.pdf", statement_text())
    write_receipts_pdf(bank_dir / "receipt.pdf")
    cid = _company(client, root)
    _sync(app, cost)
    base = f"/api/v1/companies/{cid}/compare?a=cost_invoice_dir&b=bank_flow_dir"
    row_id = client.get(base).json()["matches"][0]["flow"]["row_id"]
    wb = Workbook()
    sheet = wb.active
    sheet.title = REVIEW_SHEET
    sheet.append(REVIEW_COLUMNS)
    for number, source in [("001", "进项发票 " + N[1]), ("002", "银行流水 " + row_id)]:
        line = _row(number, "合成", "140501", 50000, None)
        line[REVIEW_COLUMNS.index("来源")] = source
        credit = _row(number, "合成", "2202", None, 50000)
        for part in (line, credit):
            part[REVIEW_COLUMNS.index("月份")] = "2026-07"
            part[REVIEW_COLUMNS.index("日期")] = "2026-07-31"
            sheet.append(part)
    recon = wb.create_sheet("银行对账")
    recon.append(["月份", "日期", "收/支", "金额", "对方", "凭证号"])
    recon.append(["2026-07", "2026-07-03", "支出", 50000, SUPPLIER, "002"])
    path = drafts / draft
    wb.save(path)
    raw = path.read_bytes()
    linked = client.get(base + "&draft=" + draft).json()
    rows = linked["records"]
    assert rows["a"][0]["voucher"]["number"] == "001"
    steps = " ".join(rows["a"][0]["detail"]["steps"])
    assert "关联草稿 · 2026-07 · 凭证 002" in steps and "关联回单" in steps and "审核表第 2 行" in steps
    receipt = next(r for r in linked["receipts"] if r["amount"] == "50000.00")
    assert "凭证 001" in " ".join(receipt["detail"]["steps"])
    assert next(r for r in rows["b"] if r["id"] == "flow:" + row_id)["voucher"]["number"] == "002"
    assert path.read_bytes() == raw
    recon["E2"] = "同额的其他单位"
    wb.save(path)
    rows = client.get(base + "&draft=" + draft).json()["records"]
    assert any(r.get("voucher_issue") for r in rows["b"])
    assert not any("voucher" in r for r in rows["b"])
    sheet.cell(3, REVIEW_COLUMNS.index("来源")+1).value = "进项发票 " + N[2]
    wb.save(path)
    assert client.get(base + "&draft=" + draft).status_code == 409
    assert client.get(base + "&draft=../" + draft).status_code == 422
    (drafts / "凭证草稿_链接.xlsx").symlink_to(path)
    assert client.get(base + "&draft=凭证草稿_链接.xlsx").status_code == 409
