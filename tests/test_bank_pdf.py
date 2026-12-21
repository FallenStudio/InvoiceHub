"""Synthetic text-layer documents only. No local bank files or production profiles."""
import json
from dataclasses import replace

import fitz
import pytest

from invoice_hub.bank.checks import check_statement
from invoice_hub.bank.layouts import evaluate, guess_mapping, read_table, statement
from invoice_hub.bank.matching import match_receipts
from invoice_hub.bank.workpaper import discover
from invoice_hub.services.company_bank_layouts import company_profiles
from test_workspace_p2 import env as env


def put(page, x, y, text):
    page.insert_text((x, y), text, fontname="china-s", fontsize=10)


def monthly(path, *, grid=False, month="06", last="30", opening="100.00", closing="90.05",
            count="2", credit="10.10", header="交易后余额", end_page=2, account="000123", reverse=False, issuer="合成银行"):
    with fitz.open() as doc:
        rows = [[f"2026{month}02", "", "10.10", "110.10", "ABC-01", "合成甲"],
                [f"2026{month}18", "20.05", "", "90.05", "ABC-02", "合成乙"]]
        for n, row in enumerate(rows[::-1] if reverse else rows, 1):
            page = doc.new_page(width=800, height=400)
            put(page, 30, 30, issuer + "账户明细")
            put(page, 30, 60, f"本方账号：{account}")
            put(page, 260, 60, f"查询期间：2026-{month}-01至2026-{month}-{last}")
            put(page, 30, 85, f"期初余额：{opening}")
            put(page, 260, 85, f"期末余额：{closing}")
            put(page, 510, 85, f"交易笔数：{count}")
            if grid:
                for i in range(7):
                    page.draw_line((20+120*i, 100), (20+120*i, 160))
                for y in (100, 130, 160):
                    page.draw_line((20, y), (740, y))
            for i, title in enumerate(["入账日期", "借方金额", "贷方金额", header, "银行流水号", "对方户名"]):
                put(page, 30+120*i, 120, title)
                if row[i]:
                    put(page, 30+120*i, 150, row[i])
            put(page, 30, 200, f"贷方合计：{credit}")
            put(page, 260, 200, "借方合计：20.05")
            put(page, 530, 200, f"第{n}页/共{end_page}页")
        doc.save(path)


def slips(path, *, payee="收款方账号"):
    with fitz.open() as doc:
        page = doc.new_page(width=720, height=820)
        for i, (day, amount, a, b) in enumerate([("02", "10.10", "999", "000123"), ("18", "20.05", "000123", "998")]):
            y = 50+i*330
            put(page, 35, y, "合成银行电子回单")
            put(page, 35, y+25, f"交易日期：2026年06月{day}日")
            put(page, 35, y+50, f"付款人账号：{a}")
            put(page, 360, y+50, f"{payee}：{b}")
            put(page, 35, y+75, "付款方户名：合成甲")
            put(page, 360, y+75, "收款人户名：合成乙")
            put(page, 35, y+110, f"小写金额：CNY{amount}")
            put(page, 35, y+140, f"银行流水号：ABC-0{i+1}")
            put(page, 35, y+165, f"回单编号：test{i}")
        doc.save(path)


@pytest.mark.parametrize("grid", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_month_controls_and_real_pages(tmp_path, grid, reverse):
    path = tmp_path / "wrong-199901.pdf"
    monthly(path, grid=grid, reverse=reverse)
    table = read_table(path)
    mapping = guess_mapping(table.columns)
    result = evaluate(table, mapping)
    assert result["ok"] and result["baseline"]["verified"]
    st = statement(table, mapping, result["direction"], source_file="")
    assert [r.page for r in st.rows] == ([2, 1] if reverse else [1, 2])
    assert st.period_start.day == 1 and st.period_end.day == 30 and st.account_no == "000123"
    assert not check_statement(st)
    with pytest.raises(ValueError):
        statement(table, mapping, result["direction"], source_file="", account_fixed="000124")


@pytest.mark.parametrize("change", [{"opening": "99.99"}, {"closing": "91"}, {"count": "3"},
                                    {"credit": "10"}, {"last": "17"}, {"end_page": 3}])
def test_independent_controls_block_conflicts(tmp_path, change):
    path = tmp_path / "bad.pdf"
    monthly(path, **change)
    with pytest.raises(ValueError):
        table = read_table(path)
        mapping = guess_mapping(table.columns)
        statement(table, mapping, {"sign": 1, "reverse": False}, source_file="")


def test_partial_period_is_explicit(tmp_path):
    path = tmp_path / "partial.pdf"
    monthly(path, last="28")
    table = read_table(path)
    result = evaluate(table, guess_mapping(table.columns))
    assert result["ok"] and result["baseline"]["missing"] == ["完整自然月起止日期"]
    mapping = guess_mapping(table.columns)
    del mapping["opening"]
    with pytest.raises(ValueError):
        evaluate(table, mapping)


def test_manual_profiles_shared_by_company_cli_and_receipts(env):
    app, client, company, root, folder = env
    monthly(folder/"a.pdf", header="结存数")
    slips(folder/"b.pdf", payee="转入卡号")
    base = f"/api/v1/companies/{company}/bank-layouts"
    refs = client.get(base+"?files=1").json()["files"]
    for ref, field, index in zip(refs, ["balance", "payee_account"], [3, 2], strict=True):
        body = {"file_ref": ref["file_ref"]}
        proposal = client.post(base+"/preview", json=body).json()
        assert not proposal["balance_chain"]["ok"]
        mapping = {**proposal["guessed_mapping"], field: index}
        preview = client.post(base+"/preview", json={**body, "mapping": mapping}).json()
        assert preview["balance_chain"]["ok"] and not preview["save_blockers"]
        assert client.post(base, json=dict(mapping=mapping, layout_hash=preview["layout_hash"], revision=preview["revision"])).status_code == 200
    profiles = company_profiles(root)
    assert "000123" not in json.dumps(profiles) and "ABC-01" not in json.dumps(profiles)
    monthly(folder/"next.pdf", month="07", last="31", header="结存数")
    data = discover([folder], profiles=profiles)
    assert not data.issues and len(data.statements) == 2 and len(data.receipts) == 2
    views = app.state.invoice_hub.company_views
    assert views._bank_reader.read(folder).data.statements == data.statements
    records = views.receipts.catalog(company)["records"]
    assert len(records) == 2 and all(r["flow_ids"] for r in records)
    r = data.receipts[0]
    row = data.statements[0].rows[0]
    assert r.flow_key == row.flow_no == "ABC-01"
    for bad in (replace(r, flow_no="ABC-99"), replace(r, direction="支出"), replace(r, payee=replace(r.payee, account="123"))):
        assert not match_receipts([row], [bad]).row_to_receipt
    result = match_receipts([row, replace(row, row_id="other")], [r])
    assert not result.row_to_receipt and len(result.ambiguous_rows) == 2
    monthly(folder/"broken.pdf", header="结存数", opening="99.99")
    bad_data = discover([folder/"broken.pdf"], profiles=profiles)
    assert bad_data.issues and not bad_data.statements


def test_unknown_columns_and_unpunctuated_month(tmp_path):
    path = tmp_path / "one.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        for i, text in enumerate(["账期 2024年02月", "本方账号 00123", "期初余额 20", "期末余额 10",
                                  "收入合计 0", "支出合计 10", "交易笔数 1"]):
            put(page, 20, 32+22*i, text)
        for i, (header, value) in enumerate([("过账时点", "20240229"), ("变动值", "-10.00"), ("存量", "10.00")]):
            put(page, 20+150*i, 220, header)
            put(page, 20+150*i, 255, value)
        doc.save(path)
    table = read_table(path)
    mapping = dict(guess_mapping(table.columns), date=0, amount=1, balance=2)
    result = evaluate(table, mapping)
    assert result["baseline"]["verified"] and result["baseline"]["end"] == "2024-02-29"


def test_scanned_page_and_ambiguous_receipt_are_not_silently_accepted(tmp_path):
    path = tmp_path / "blank.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.save(path)
    with pytest.raises(ValueError, match="文字层"):
        read_table(path)
    assert discover([path]).issues
    path = tmp_path / "receipt.pdf"
    slips(path)
    table = read_table(path)
    from invoice_hub.bank.layouts import receipt_records
    mapping = guess_mapping(table.columns, kind="receipt")
    receipts = receipt_records(table, mapping, source_file="", accounts={"000123"})
    assert [r.direction for r in receipts] == ["收入", "支出"]
    mapping.pop("flow_no")
    with pytest.raises(ValueError, match="流水号"):
        receipt_records(table, mapping, source_file="", accounts={"000123"})


def test_same_labels_at_another_bank_cannot_borrow_a_profile(tmp_path):
    keys = []
    for i, issuer in enumerate(["合成银行", "另一家银行", "合成银行"]):
        path = tmp_path / f"{i}.pdf"
        monthly(path, issuer=issuer, account=f"000{i}")
        keys.append(read_table(path).key)
    assert keys[0] != keys[1] and keys[0] == keys[2]
