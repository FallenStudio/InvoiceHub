"""合成公司工作区实际写出 XLSX，序时账按独立预期构造，不连接外部软件。"""
import json

import pytest
from openpyxl import load_workbook
from scripts.dev import voucher_import_check as check

from invoice_hub.bank.vouchers import load_booked
from test_company_views import app, client  # noqa: F401
from test_voucher_pipeline import BODY, JUL, PURCHASE, build, generate

BASE = [
    "2026-07-01\t记-001\t手续费\t560303\t手续费\t\t\t16.00\t",
    "2026-07-01\t记-001\t手续费\t100201\t银行\t\t\t\t16.00",
]
BUY = [
    "2026-07-31\t记-002\t购钢材-丙丁\t220201\t应付\t\t\t\t1,130.00\t丙丁建材有限公司",
    "2026-07-31\t记-002\t购钢材-丙丁\t140501\t盘螺\t10 吨\t\t1,000.00\t\t",
    "2026-07-31\t记-002\t购钢材-丙丁\t22210101\t进项税额\t\t\t130.00\t\t",
]
SALE = [
    "2026-07-31\t记-003\t销售钢材-戊己\t112201\t应收\t\t\t904.00\t\t",
    "2026-07-31\t记-003\t销售钢材-戊己\t5001\t收入\t\t\t\t800.00\t",
    "2026-07-31\t记-003\t销售钢材-戊己\t22210107\t销项税额\t\t\t\t104.00\t",
]
OLD = [r + "\t" for r in BASE]


def write_journal(path, rows, auxiliary=True):
    if auxiliary:
        text = "\n".join([check.JOURNAL + "\t供应商", *rows])
    else:
        text = "\n".join(r.rsplit("\t", 1)[0] for r in rows)
    path.write_text(text, encoding="utf-8-sig" if auxiliary else "utf-8")


def export_file(app, client, tmp_path, numbers=("001",), last=1, *, with_number=False):  # noqa: F811
    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    edits = [{"month": JUL, "number": n, "approval": "通过"} for n in numbers]
    if with_number:
        tax = next(r for r in draft["vouchers"][0]["lines"] if r["code"] == "22210101")
        edits[0]["lines"] = [{"row": tax["row"], "summary": "购钢材-丙丁 " + PURCHASE["发票号码"]}]
    approved = client.put(path, json={"revision": draft["revision"], "vouchers": edits})
    assert approved.status_code == 200, approved.text
    body = {"revision": approved.json()["revision"], "month": JUL, "format": "jierui",
            "preparer": "合成", "after": {JUL: last}}
    folder = root / "做账草稿"
    preview = client.post(path + "/export", json={**body, "dry_run": True}).json()
    assert preview["plan"][0]["numbers"] == list(numbers)
    assert preview["plan"][0]["first"] == last + 1
    assert not (folder / "已导出凭证.json").exists()
    result = client.post(path + "/export", json={**body, "confirm": True}).json()
    assert result["exported"] == len(numbers) and len(result["files"]) == 1
    # 改接号再次提交也不能写出第二份相同业务。
    again = client.post(path + "/export", json={**body, "confirm": True, "after": {JUL: last + 5}}).json()
    assert len(again["duplicates"]) == len(numbers) and again["files"] == []
    return folder / result["files"][0], url


@pytest.fixture
def case(app, client, tmp_path):  # noqa: F811
    export, _ = export_file(app, client, tmp_path)
    before, after = tmp_path / "before.txt", tmp_path / "after.txt"
    write_journal(before, OLD)
    write_journal(after, OLD + BUY)
    return dict(month=JUL, export=export, before=before, before_count=1, before_max=1, after=after, after_count=2)


def test_first_voucher_readback_and_preflight(case, capsys):
    args = ["--month", JUL, "--export", str(case["export"]), "--before", str(case["before"]),
            "--before-max", "1", "--before-count", "1"]
    paths = [case["before"], case["after"], *case["export"].parent.iterdir()]
    original = {p: p.read_bytes() for p in paths if p.is_file()}
    assert check.main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "precheck_only"
    assert check.main([*args, "--after", str(case["after"]), "--after-count", "2"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "files_match" and report["total"] == "1130.00"
    assert report["first"] == report["last"] == 2 and report["lines"] == 3 and report["supplier_lines"] == 1
    assert original == {p: p.read_bytes() for p in original}
    assert set(case["export"].parent.iterdir()) <= set(paths)


def test_multi_and_empty_baseline(app, client, tmp_path):  # noqa: F811
    export, _ = export_file(app, client, tmp_path, numbers=("001", "002"), last=0)
    before, after = tmp_path / "before.txt", tmp_path / "after.txt"
    before.write_bytes(b"")
    write_journal(after, [r.replace("记-002", "记-001").replace("记-003", "记-002") for r in BUY + SALE])
    report = check.compare(JUL, export, before, 0, 0, after, 2)
    assert report["status"] == "files_match" and report["total"] == "2034.00" and report["lines"] == 6
    write_journal(after, [r.replace("记-002", "记-001") for r in BUY])
    partial = check.compare(JUL, export, before, 0, 0, after, 1)
    assert partial["status"] == "review" and "缺少第 2 号" in partial["issues"]


def test_standard_nine_columns_no_guessed_supplier(case):
    write_journal(case["before"], OLD, False)
    write_journal(case["after"], OLD + BUY, False)
    assert len(load_booked([case["after"]])) == 5
    result = check.compare(**case)
    assert result["status"] == "review" and result["issues"] == ["第 2 号缺少供应商读回证据"]


def test_standard_nine_columns_without_aux(app, client, tmp_path):  # noqa: F811
    export, _ = export_file(app, client, tmp_path, numbers=("002",), last=0)
    before, after = tmp_path / "before.txt", tmp_path / "after.txt"
    before.write_bytes(b"")
    write_journal(after, [r.replace("记-003", "记-001") for r in SALE], False)
    report = check.compare(JUL, export, before, 0, 0, after, 1)
    assert report["first"] == 1 and report["status"] == "files_match"


@pytest.mark.parametrize(("old", "new", "reason"), [
    ("丙丁建材有限公司", "另一个供应商", "供应商不符"),
    ("10 吨", "10 千克", "数量单位"), ("10 吨", "11 吨", "数量单位"),
    ("140501", "140502", "科目"), ("购钢材-丙丁", "其他采购", "摘要"),
    ("07-31", "07-30", "日期"), ("记-002", "记-003", "缺少第 2 号"),
    ("手续费", "其他费用", "原第 1 号"),
])
def test_balanced_but_different(case, old, new, reason):
    write_journal(case["after"], [r.replace(old, new) for r in OLD + BUY])
    result = check.compare(**case)
    assert result["status"] == "review" and reason in str(result["issues"])


def test_repeated_lines_and_new_number(case):
    write_journal(case["after"], OLD + BUY + BUY)
    assert check.compare(**case)["status"] == "review"
    write_journal(case["after"], OLD + BUY + [r.replace("记-002", "记-003") for r in BUY])
    result = check.compare(**{**case, "after_count": 3})
    assert result["status"] == "review" and "重复导入" in str(result["issues"])
    copy = [r.replace("记-002", "记-001") for r in BUY]
    write_journal(case["before"], copy)
    write_journal(case["after"], copy + BUY)
    assert "排除重复" in str(check.compare(**case)["issues"])


@pytest.mark.parametrize(("old", "new"), [
    ("07-31", "08-01"), ("130.00\t\t", "130.01\t\t"), ("1,000.00", "10,00.00"),
    ("1,000.00", "1000.001"), ("1,000.00", "NaN"), ("记-002", "转-002"),
])
def test_invalid_journal(case, old, new):
    write_journal(case["after"], [r.replace(old, new) for r in OLD + BUY])
    with pytest.raises(check.Issue):
        check.compare(**case)


@pytest.mark.parametrize(("cell", "value"), [
    ("B2", "2"), ("K4", ""), ("E2", "被替换"), ("E2", "=1+2"), ("U2", ""), ("B4", "003"), ("K1", "摘要"),
])
def test_export_changed(case, cell, value):
    book = load_workbook(case["export"])
    book.active[cell] = value
    book.save(case["export"])
    with pytest.raises(check.Issue):
        check.compare(**case)


def test_incomplete_inputs_and_private_error(case, capsys):
    for changes in ({"month": "2026-08"}, {"before_max": 0}, {"before_count": 2}, {"after_count": None}):
        with pytest.raises(check.Issue):
            check.compare(**{**case, **changes})
    case["export"].with_name("已导出凭证.json").write_text('{"vouchers":{},"vouchers":{}}', encoding="utf-8")
    with pytest.raises(check.Issue, match="重复键"):
        check.compare(**case)
    case["export"].with_name("已导出凭证.json").write_text("仅测试错误隐私", encoding="utf-8")
    assert check.main(["--month", JUL, "--export", str(case["export"]), "--before", str(case["before"]),
                       "--before-max", "1", "--before-count", "1"]) == 2
    output = capsys.readouterr().out
    assert "仅测试" not in output and "测试公司" not in output and "invalid" in output


@pytest.mark.parametrize("with_number", [False, True])
def test_regenerate_from_standard_journal(app, client, tmp_path, with_number):  # noqa: F811
    export, url = export_file(app, client, tmp_path, with_number=with_number)
    original = export.read_bytes()
    journal = export.parent / "账套读回" / "序时账_七月.txt"
    journal.parent.mkdir(exist_ok=True)
    rows = OLD + BUY
    if with_number:
        rows[-1] = rows[-1].replace("购钢材-丙丁", "购钢材-丙丁 " + PURCHASE["发票号码"])
    write_journal(journal, rows, auxiliary=False)
    # 即使离线分录与导出一致，工作区也需要完整票号才能排除这张进项。
    if with_number:
        _, result = generate(client, url, booked=[journal.name])
        excluded, = result["excluded_invoices"]
        assert excluded["number"] == PURCHASE["发票号码"] and "序时账" in excluded["reason"]
        assert not any(v["source"].startswith("进项发票") for v in result["vouchers"])
    else:
        response = client.post(url, json={**BODY, "booked": [journal.name]})
        assert response.status_code == 422 and "同税额候选" in response.text
    assert export.read_bytes() == original


def test_balanced_one_cent_shift_and_mixed_number(case):
    rows = [r.replace("1,000.00", "999.99").replace("130.00\t\t", "130.01\t\t") for r in OLD + BUY]
    write_journal(case["after"], rows)
    assert check.compare(**case)["status"] == "review"
    rows[-1] = rows[-1].replace("记-002", "记-2")
    write_journal(case["after"], rows)
    with pytest.raises(check.Issue, match="同号"):
        check.compare(**case)


def test_separate_supplier_evidence(case, tmp_path):
    write_journal(case["before"], OLD, False)
    write_journal(case["after"], OLD + BUY, False)
    path = tmp_path / "supplier.tsv"
    detail = "2026-07-31\t220201\t记-002\t购钢材-丙丁\t\t1130.00\t丙丁建材有限公司"

    def run(row):
        path.write_text(check.SUPPLIER_HEADER + "\n" + row, encoding="utf-8")
        return check.compare(**case, suppliers=path)

    assert run(detail)["status"] == "files_match"
    assert run(detail.replace("丙丁建材", "另一家"))["status"] == "review"
    for bad in (detail + "\n" + detail, detail.replace("07-31", "08-01"), detail.replace("002", "001"),
                detail.replace("220201", "220202"), detail.rsplit("\t", 1)[0]):
        with pytest.raises(check.Issue):
            run(bad)
    write_journal(case["after"], OLD + BUY + BUY, False)
    with pytest.raises(check.Issue, match="唯一"):
        run(detail)
    write_journal(case["after"], OLD + BUY)
    with pytest.raises(check.Issue, match="覆盖"):
        run(detail)


def test_same_tax_distinct_full_numbers(app, client, tmp_path):  # noqa: F811
    from test_company_views import _sync

    root, url = build(app, client, tmp_path)
    ticket = root / "成本发票/合成.xml"
    first, second = PURCHASE["发票号码"], "00000000000000000003"
    ticket.with_name("第二张.xml").write_text(ticket.read_text(encoding="utf-8").replace(first, second), encoding="utf-8")
    _sync(app, ticket.parent)
    journal = root / "做账草稿/账套读回/序时账_七月.txt"
    journal.parent.mkdir(parents=True)
    rows = [row.replace("记-002", label).replace("购钢材-丙丁", "购钢材-丙丁 " + number)
            for label, number in [("记-001", second), ("记-002", first)] for row in BUY]
    write_journal(journal, rows, False)
    _, draft = generate(client, url, booked=[journal.name])
    assert {item["number"] for item in draft["excluded_invoices"]} == {first, second}
    write_journal(journal, [r.replace(second, "") for r in rows], False)
    assert "同税额候选" in client.post(url, json={**BODY, "booked": [journal.name]}).text
