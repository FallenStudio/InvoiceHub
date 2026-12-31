# ruff: noqa: F811
"""Workspace vouchers, real projections, isolated local business data."""
import os
import shutil

import pytest

from test_bank_vouchers import OWN, PURCHASE, SALE, _company
from test_company_deduction import row, write_list
from test_company_views import _sync, app, client  # noqa: F401
from test_summary_and_costs import _xml_invoice

JUL = "2026-07"
AUG = "2026-08"
BODY = {"from": JUL, "to": JUL, "confirm": True}


def build(app, client, tmp_path, taxpayer="general"):
    root = _company(tmp_path, invoices=[])
    cid = client.post("/api/v1/companies", json={"revision": 0, "root_dir": str(root), "name": OWN,
        "taxpayer_periods": [{"effective_from": "2026-01", "taxpayer_type": taxpayer}]}).json()["company"]["id"]
    for directory, inv, qty, net, tax in [("成本发票", PURCHASE, "10", "1000", "130"), ("开具发票", SALE, "5", "800", "104")]:
        folder = root / directory
        folder.mkdir(exist_ok=True)
        (folder / "合成.xml").write_text(_xml_invoice(inv["发票号码"], inv["销售方"], inv["购买方"],
            [("10", qty, net, tax, "三级抗震盘螺")]).replace("2026-06-30", "2026-07-02"), encoding="utf-8")
        _sync(app, folder)
    return root, f"/api/v1/companies/{cid}/voucher-drafts"


def generate(client, url, **kwargs):
    res = client.post(url, json={**BODY, **kwargs})
    assert res.status_code == 200, res.text
    path = url + "/" + res.json()["name"]
    draft = client.get(path).json()
    assert not draft["source_error"], draft
    return path, draft


@pytest.mark.parametrize("taxpayer,total", [("general", "1000.00"), ("small_scale", "1130.00")])
def test_split_and_review(app, client, tmp_path, taxpayer, total):
    root, url = build(app, client, tmp_path, taxpayer)
    path, d = generate(client, url)
    by_source = {v["source"].split()[0]: v for v in d["vouchers"]}
    purchase = by_source["进项发票"]
    assert purchase["evidence"][0]["items"][0]["qty"] == 10
    assert purchase["lines"][0]["debit"] == total
    assert by_source["销项发票"]["credit_total"] == "904.00"
    assert any(v["debit_total"] == ("500.00" if taxpayer == "general" else "565.00") for v in d["vouchers"])
    bank = next(v for v in d["vouchers"] if v["debit_total"] == "50000.00")
    assert [r["kind"] for r in bank["evidence"]] == ["银行流水", "银行回单"]
    change = {"month": JUL, "number": bank["number"], "approval": "通过", "lines": [
        {"row": line["row"], "debit" if line["debit"] else "credit": "12345"} for line in bank["lines"]]}
    assert "来源金额" in client.put(path, json={"revision": d["revision"], "vouchers": [change]}).text
    good = {"month": JUL, "number": purchase["number"], "approval": "通过"}
    res = client.put(path, json={"revision": d["revision"], "vouchers": [good]})
    assert res.status_code == 200, res.text
    body = {"revision": res.json()["revision"], "month": JUL, "preparer": "合成", "dry_run": True, "format": "generic"}
    assert client.post(path + "/export", json={**body, "after": {AUG: 0}}).status_code == 422
    assert client.post(path + "/export", json=body).json()["plan"][0]["total"] == "1130.00"
    source = root / "成本发票" / "合成.xml"
    source.write_text(source.read_text(encoding="utf-8").replace("<Quantity>10<", "<Quantity>5<"), encoding="utf-8")
    assert client.post(path + "/export", json=body).status_code == 409
    assert client.post(url, json=BODY).status_code == 422
    _sync(app, source.parent)
    assert client.post(path + "/export", json=body).status_code == 409
    assert client.post(url, json=BODY).json()["carried"]["review_again"]


def test_duplicate_and_failed_rebook(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    file = root / "银行流水/对账单/7月.pdf"
    shutil.copyfile(file, file.with_name("重复.pdf"))
    assert "来源自检失败" in client.post(url, json=BODY).text
    (root / "凭证/科目表.json").rename(root / "缺科目表")
    assert client.post(path + "/rebook", json={"number": PURCHASE["发票号码"], "month": AUG, "revision": 0}).status_code == 422
    assert not (root / "做账草稿/记入期调整.json").exists()
    assert client.get(path).json()["revision"] == d["revision"]


def test_deduction_month(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    write_list(root / "进项抵扣/合成清单.xlsx", [row(PURCHASE["发票号码"], 1000, 130, date="2026-07-02")], period="202608")
    _, d = generate(client, url, to=AUG)
    v = next(v for v in d["vouchers"] if v["source"] == "待认证进项转出")
    assert v["month"] == AUG and v["evidence"][1]["date"] == AUG


def _confirm_empty_bank(client, url, month):
    review = url.removesuffix("/voucher-drafts") + "/month-review"
    state = client.get(review).json()
    result = client.put(review, json={"revision": state["revision"], "scope": state["scope"], "confirm": True,
        "action": "empty", "kind": "bank", "month": month, "enabled": True, "identity": state["sources"]["bank"]["identity"]})
    assert result.status_code == 200, result.text


def test_no_bank_requires_current_confirmation(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    (root / "银行流水").rename(tmp_path / "隔离流水")
    (root / "银行流水").mkdir()
    assert client.post(url, json=BODY).status_code == 422
    _confirm_empty_bank(client, url, JUL)
    _, draft = generate(client, url)
    assert any(v["source"].startswith("销项") for v in draft["vouchers"])


def test_export_selected_period_and_correction(app, client, tmp_path):
    from invoice_hub.bank.export_profiles import read_generic_entries

    root, url = build(app, client, tmp_path)
    sale = root / "开具发票/合成.xml"
    sale.write_text(sale.read_text(encoding="utf-8").replace("2026-07-02", "2026-08-02"), encoding="utf-8")
    _sync(app, sale.parent)
    _confirm_empty_bank(client, url, AUG)
    path, draft = generate(client, url, to=AUG)

    def approve(d):
        changes = [{"month": v["month"], "number": v["number"], "approval": "通过"}
                   for v in d["vouchers"] if v["source"].startswith(("进项发票", "销项发票"))]
        result = client.put(path, json={"revision": d["revision"], "vouchers": changes})
        assert result.status_code == 200, result.text
        return {"revision": result.json()["revision"], "preparer": "合成", "format": "generic", "dry_run": True}

    body = approve(draft)
    for after in ({JUL: 0, AUG: 3}, {AUG: 3, JUL: 0}):
        plan = client.post(path + "/export", json={**body, "after": after}).json()["plan"]
        assert [(v["month"], v["first"]) for v in plan] == [(JUL, 1), (AUG, 4)]
    selected = {**body, "month": JUL, "after": {JUL: 5}}
    result = client.post(path + "/export", json={**selected, "dry_run": False, "confirm": True}).json()
    assert result["exported"] == 1 and len(result["files"]) == 1
    lines = read_generic_entries(root / "做账草稿" / result["files"][0])
    assert lines and all(line.voucher_date.month == 7 and int(line.number) == 6 for line in lines)
    assert client.post(path + "/export", json=selected).json()["duplicates"]
    # 在不包含原发票的草稿发起，也不能用全公司改期绕过原业务的更正流程。
    other, august = generate(client, url, **{"from": AUG, "to": AUG})
    assert all(not v["source"].startswith("进项发票") for v in august["vouchers"])
    attempted = client.post(other + "/rebook", json={"number": PURCHASE["发票号码"], "month": AUG, "revision": 0})
    assert attempted.status_code == 422 and "不能直接改期" in attempted.text
    source = root / "成本发票/合成.xml"
    source.write_text(source.read_text(encoding="utf-8").replace("<Quantity>10<", "<Quantity>5<"), encoding="utf-8")
    _sync(app, source.parent)
    _, changed = generate(client, url, to=AUG)
    assert _purchase(changed)["review"]["exported"]["changed"]
    assert "另行办理更正" in client.post(path + "/export", json=approve(changed)).text


def test_readback_never_consumes_another_month_tax(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    book = root / "做账草稿/账套读回/序时账_2026-07.txt"
    book.parent.mkdir(parents=True, exist_ok=True)
    book.write_text("2026-06-30\t记-004\t另一笔购入\t22210101\t进项税额\t\t\t130\t\n"
                    "2026-07-31\t记-001\t手续费\t6603\t财务费用\t\t\t10\t\n", encoding="utf-8")
    _, d = generate(client, url, booked=[book.name])
    assert any(v["source"].startswith("进项发票") for v in d["vouchers"])
    book.write_text(book.read_text(encoding="utf-8").replace("2026-06-30", "2026-07-30"), encoding="utf-8")
    assert "同税额候选" in client.post(url, json={**BODY, "booked": [book.name]}).text


def test_missing_opening_and_red_credit(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    _, d = generate(client, url, **{"from": AUG, "to": AUG})
    assert not any(v["source"] == "库存更正" for v in d["vouchers"])
    credit = root / "成本发票/冲销.xml"
    credit.write_text(_xml_invoice("29999999999999999999", PURCHASE["销售方"], OWN,
        [("10", "-10", "-1000", "-130", "三级抗震盘螺")]).replace("2026-06-30", "2026-07-02"), encoding="utf-8")
    _sync(app, credit.parent)
    res = client.post(url, json=BODY)
    assert res.status_code == 422 and "红字" in res.text


def test_failed_replacement_restores_original(app, client, tmp_path, monkeypatch):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    folder = root / "做账草稿"
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    original = type(folder).replace

    def replace(self, target):
        if target == folder / d["name"]:
            raise PermissionError()
        return original(self, target)

    monkeypatch.setattr(type(folder), "replace", replace)
    result = client.post(path + "/rebook", json={"number": PURCHASE["发票号码"], "month": AUG, "revision": 0})
    assert result.status_code == 422 and "已保留" in result.text
    assert before == {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def _purchase(d):
    return next(v for v in d["vouchers"] if v["source"].startswith("进项发票"))


def _save(client, path, draft, status=200, **change):
    item = _purchase(draft)
    response = client.put(path, json={"revision": draft["revision"], "vouchers": [
        {"month": item["month"], "number": item["number"], **change}]})
    assert response.status_code == status, response.text
    return response.json()


def test_flag_persists_until_explicit_resolution(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    approved = _save(client, path, d, approval="通过")
    _save(client, path, approved, status=422, action="flag", category="其他", note="  ")
    flagged = _save(client, path, approved, action="flag", category="原始资料", note="=核对数量")
    assert not _purchase(flagged)["approval"]
    _save(client, path, flagged, approval="通过", status=422)
    _save(client, path, approved, action="note", note="过期", status=409)
    _, again = generate(client, url)
    review = _purchase(again)["review"]
    assert review["flag"] == "原始资料" and review["reason"] == "=核对数量"
    assert len(review["events"]) == 2
    fixed = _save(client, path, again, action="resolve", note="确认原票为十吨")
    assert not _purchase(fixed)["review"]["flag"] and not _purchase(fixed)["approval"]
    _save(client, path, fixed, approval="通过")


def test_legacy_summary_and_note_survive_same_signature(tmp_path):
    from invoice_hub.services.company_vouchers import (
        generate_draft,
        read_draft,
        save_draft,
    )

    root = _company(tmp_path, invoices=[PURCHASE])
    name = generate_draft(root, BODY)["name"]
    draft = read_draft(root, name)
    item = _purchase(draft)
    save_draft(root, name, {"revision": draft["revision"], "vouchers": [{
        "month": JUL, "number": item["number"], "approval": "通过", "note": "附核对说明",
        "lines": [{"row": item["lines"][0]["row"], "summary": "手工已核对"}]}]})
    assert generate_draft(root, BODY)["carried"]["summaries_kept"] == 1
    again = _purchase(read_draft(root, name))
    assert again["approval"] == "通过" and again["lines"][0]["summary"] == "手工已核对"
    assert again["review"]["events"][0]["note"] == "附核对说明"


def test_first_flag_after_source_change_survives_regeneration(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    source = root / "成本发票/合成.xml"
    source.write_text(source.read_text(encoding="utf-8").replace("<Quantity>10<", "<Quantity>5<"), encoding="utf-8")
    _sync(app, source.parent)
    _save(client, path, d, action="flag", category="原始资料", note="请查新数量")
    _, changed = generate(client, url)
    item = _purchase(changed)
    assert item["review"]["reason"] == "请查新数量"
    assert item["lines"][0]["qty"] == "5"
    _save(client, path, changed, status=422, approval="通过")


def test_undo_restore_and_regenerate_manual_rows(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    original = _purchase(d)["lines"]
    edited = _save(client, path, d, lines=[{"row": original[0]["row"], "summary": "按批次核对", "code": "9999"}],
                   date="2026-07-05", note="检查分类")
    assert _purchase(edited)["errors"] and _purchase(edited)["review"]["auto_changes"]
    _, again = generate(client, url)
    item = _purchase(again)
    assert item["lines"][0]["code"] == "9999" and item["date"] == "2026-07-05"
    assert item["review"]["events"][-1]["note"] == "检查分类"
    undo = _save(client, path, again, action="undo")
    assert not _purchase(undo)["errors"] and not _purchase(undo)["review"]["can_undo"]
    assert not _purchase(undo)["review"]["auto_changes"]
    changed = _save(client, path, undo, delete_rows=[_purchase(undo)["lines"][0]["row"]],
                    add_lines=[{"row": -1, "code": "9999", "summary": "补充", "debit": 1000}])
    assert _purchase(changed)["source_errors"]
    restored = _save(client, path, changed, action="reset")
    assert _purchase(restored)["lines"] == original
    assert not restored["source_error"] and not _purchase(restored)["approval"]
    assert len(_purchase(restored)["review"]["events"]) == 4
    source = root / "成本发票/合成.xml"
    source.write_text(source.read_text(encoding="utf-8").replace("<Quantity>10<", "<Quantity>5<"), encoding="utf-8")
    _save(client, path, restored, action="undo", status=422)
    _sync(app, source.parent)
    _, updated = generate(client, url)
    assert not _purchase(updated)["review"]["can_undo"]
    assert _purchase(updated)["review"]["events"][-1]["action"] == "重新生成"
    assert _purchase(updated)["lines"][0]["qty"] == "5"


def test_export_correction_has_separate_lifecycle(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    approved = _save(client, path, d, approval="通过")
    result = client.post(path + "/export", json={"revision": approved["revision"], "month": JUL,
        "preparer": "合成", "format": "generic", "confirm": True, "after": {JUL: 7}}).json()
    folder = root / "做账草稿"
    original = {p: p.read_bytes() for p in [folder / result["files"][0], folder / "已导出凭证.json"]}
    reread = client.get(path).json()
    assert _purchase(reread)["review"]["exported"]["number"] == "008"
    fields = [{"row": _purchase(reread)["lines"][0]["row"], "summary": "核对后更新摘要"}]
    _save(client, path, reread, status=422, lines=fields)
    for action in ("reset", "undo"):
        assert "先登记更正" in str(_save(client, path, reread, status=422, action=action))
    moved = client.post(path + "/rebook", json={"number": PURCHASE["发票号码"], "month": AUG, "revision": 0})
    assert moved.status_code == 422 and "不能直接改期" in moved.text
    assert not (folder / "记入期调整.json").exists()
    opened = _save(client, path, reread, action="correct", note="摘要有误")
    modified = _save(client, path, opened, lines=fields)
    assert _purchase(modified)["review"]["exported"]["changes"][0]["after"] == "核对后更新摘要"
    _save(client, path, modified, status=422, approval="通过")
    closed = _save(client, path, modified, action="finish", note="已人工核对并登记处理结果")
    _save(client, path, closed, status=422, approval="通过")
    _, again = generate(client, url)
    assert _purchase(again)["approval"] == "不导入"
    assert _purchase(again)["review"]["correction"] == "closed"
    assert all(p.read_bytes() == content for p, content in original.items())


def test_flag_survives_first_row_removal_and_broken_history_blocks_write(app, client, tmp_path):
    from openpyxl import load_workbook

    from invoice_hub.bank.jierui import REVIEW_SHEET
    from invoice_hub.bank.review_record import PREFIX

    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    flag = _save(client, path, d, action="flag", category="其他", note="核对记录")
    item = _purchase(flag)
    moved = _save(client, path, flag, delete_rows=[item["lines"][0]["row"]])
    assert _purchase(moved)["review"]["reason"] == "核对记录"
    assert sum(bool(v["review"]["flag"]) for v in moved["vouchers"]) == 1
    restored = _save(client, path, moved, action="reset")
    assert _purchase(restored)["review"]["flag"] == "其他"
    _save(client, path, restored, status=422, approval="通过")
    book_path = root / "做账草稿" / restored["name"]
    wb = load_workbook(book_path)
    sheet = wb[REVIEW_SHEET]
    col = next(c.column for c in sheet[1] if str(c.value).startswith(PREFIX))
    sheet.cell(_purchase(restored)["lines"][0]["row"], col).value = "IH:{"
    wb.save(book_path)
    before = book_path.read_bytes()
    assert client.get(path).status_code == 422
    assert client.post(url, json=BODY).status_code == 422
    assert book_path.read_bytes() == before


def test_generation_date_change_invalidates_review(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    assert _purchase(d)["date"] == "2026-07-31"
    approved = _save(client, path, d, approval="通过")
    _save(client, path, approved, move_month=AUG, status=422)
    _, fresh = generate(client, url, month_end=False)
    item = _purchase(fresh)
    assert item["date"] == "2026-07-02" and not item["approval"]
    assert item["review"]["modified"]
    assert any(delta["field"] == "日期" for delta in item["review"]["events"][-1]["changes"])


def test_long_review_and_external_approval_cannot_export(app, client, tmp_path):
    from openpyxl import load_workbook

    from invoice_hub.bank.jierui import REVIEW_SHEET

    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    d = _save(client, path, d, action="flag", category="金额或税额", note="=请复核")
    for i in range(8):
        d = _save(client, path, d, action="note", note=f"{i}" + "票" * 499)
    latest = client.get(path).json()
    assert len(_purchase(latest)["review"]["events"][-1]["note"]) == 500
    book_path = root / "做账草稿" / d["name"]
    wb = load_workbook(book_path)
    wb[REVIEW_SHEET].cell(_purchase(d)["lines"][0]["row"], 1).value = "通过"
    wb.save(book_path)
    reread = client.get(path).json()
    preview = client.post(path + "/export", json={"revision": reread["revision"], "month": JUL,
                          "preparer": "合成", "format": "generic", "dry_run": True}).json()
    assert not preview["plan"] and "人工标记" in preview["months"][0]["blocked_reason"]


def _versions(client, path, draft, **kwargs):
    item = _purchase(draft)
    return client.get(path + "/versions", params={"revision": draft["revision"], "month": item["month"],
                                                  "number": item["number"], **kwargs})


def _selection(info, history=False):
    return {"action": "restore", "note": "对照后恢复", "version": {
        "file": info["file"], "revision": info["revision"], "history": history, "confirm": True}}


def test_version_restore_is_explicit_reversible_and_scoped(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    other, peer = generate(client, url, to=AUG)
    peer = _save(client, other, peer, lines=[{"row": _purchase(peer)["lines"][0]["row"], "summary": "另一张表已修订"}],
                 note="跨月核对", approval="通过")
    folder = root / "做账草稿"
    original = (folder / d["name"]).read_bytes()
    source = (folder / peer["name"]).read_bytes()
    info, = _versions(client, path, d).json()["items"]
    assert not info["restriction"] and info["recent"][0]["note"] == "跨月核对"
    assert info["approval"] == "通过" and info["changes"][0]["before"] == "另一张表已修订"
    index = client.get(url).json()["drafts"]
    key = f"{JUL}#{_purchase(d)['number']}"
    assert index[0]["version_revision"] == d["revision"]
    assert set(index[0]["version_issues"][key]) == {"分录", "审核"}
    for invalid in [{"file": "../" + info["file"]}, {"confirm": False}, {"history": True}, {"revision": "old"}]:
        attempted = _selection(info)
        attempted["version"].update(invalid)
        _save(client, path, d, status=422, **attempted)
    assert not (folder / "历史").exists()
    assert (folder / d["name"]).read_bytes() == original
    restored = _save(client, path, d, **_selection(info))
    assert (folder / "历史" / restored["restore_backup"]).read_bytes() == original
    assert (folder / peer["name"]).read_bytes() == source
    assert client.get(url).json()["drafts"][0]["version_issues"][key] == ["审核"]
    item = _purchase(restored)
    assert not item["approval"] and item["lines"][0]["summary"] == "另一张表已修订"
    assert info["file"] in item["review"]["events"][-1]["action"]
    assert item["review"]["can_undo"]
    assert _versions(client, path, d).status_code == 409
    backup, = _versions(client, path, restored, history=True).json()["items"]
    assert not backup["restriction"]
    flagged = _save(client, path, restored, action="flag", note="保留当前问题", category="其他")
    reverted = _save(client, path, flagged, **_selection(backup, True))
    assert _purchase(reverted)["lines"] == _purchase(d)["lines"]
    assert _purchase(reverted)["review"]["reason"] == "保留当前问题"
    assert len(_purchase(reverted)["review"]["events"]) == 3
    assert len(list((folder / "历史").glob("*.xlsx"))) == 2
    assert [v["lines"] for v in reverted["vouchers"]] == [v["lines"] for v in d["vouchers"]]


def test_versions_recheck_source_flags_and_unsafe_history(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    other, peer = generate(client, url, to=AUG)
    peer = _save(client, other, peer, lines=[{"row": _purchase(peer)["lines"][0]["row"], "summary": "跨期摘要"}])
    info, = _versions(client, path, d).json()["items"]
    peer = _save(client, other, peer, action="flag", category="其他", note="需要查证")
    _save(client, path, d, status=422, **_selection(info))
    flagged, = _versions(client, path, d).json()["items"]
    assert flagged["restriction"] and flagged["reason"] == "需要查证"
    _save(client, path, d, status=422, **_selection(flagged))
    folder = root / "做账草稿"
    (folder / "历史").symlink_to(root, target_is_directory=True)
    assert _versions(client, path, d, history=True).status_code == 422
    _save(client, other, peer, action="resolve", note="已核对")
    fresh, = _versions(client, path, d).json()["items"]
    assert not fresh["restriction"]
    _save(client, path, d, status=422, **_selection(fresh))
    assert client.post(url, json=BODY).status_code == 422
    assert not list(root.glob("凭证草稿_*.xlsx"))
    assert client.get(path).json()["revision"] == d["revision"]
    (folder / "历史").unlink()
    target = folder / d["name"]
    destination = root / "外部审核表.xlsx"
    target.rename(destination)
    target.symlink_to(destination)
    assert client.post(url, json=BODY).status_code == 422
    assert target.is_symlink() and destination.is_file()


def test_history_pages_cannot_restore_different_evidence(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    for i in range(25):
        d = _save(client, path, d, action="note", note=str(i) + "核" * 490)
    source = root / "成本发票/合成.xml"
    source.write_text(source.read_text(encoding="utf-8").replace("<Quantity>10<", "<Quantity>5<"), encoding="utf-8")
    _sync(app, source.parent)
    _, fresh = generate(client, url)
    folder = root / "做账草稿/历史"
    saved = next(folder.glob("*.xlsx"))
    for i in range(8):
        shutil.copyfile(saved, folder / f"凭证草稿_2026-07_2026-07_20261221_123456_00000{i}.xlsx")
    (folder / "凭证草稿_坏表_20261221_123456_000009.xlsx").write_bytes(b"broken")
    (folder / "凭证草稿_链接_20261221_123456_000010.xlsx").symlink_to(saved)
    one, two = [_versions(client, path, fresh, history=True, page=n).json() for n in [1, 2]]
    assert one["total"] == 10 and one["more"] and not two["more"]
    assert len(one["warnings"] + two["warnings"]) == 1
    candidate = two["items"][-1]
    assert candidate["count"] == 25 and len(candidate["recent"]) == 5
    assert candidate["restriction"] and candidate["changes"]
    _save(client, path, fresh, status=422, **_selection(candidate, True))
    assert client.get(path).json()["revision"] == fresh["revision"]


def test_exported_target_and_legacy_log_only_allow_comparison(app, client, tmp_path):
    import json

    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    other, peer = generate(client, url, to=AUG)
    _save(client, other, peer, lines=[{"row": _purchase(peer)["lines"][0]["row"], "summary": "手改版本"}])
    info, = _versions(client, path, d).json()["items"]
    assert not info["restriction"]
    approved = _save(client, path, d, approval="通过")
    result = client.post(path + "/export", json={"revision": approved["revision"], "month": JUL,
        "preparer": "合成", "format": "generic", "confirm": True}).json()
    folder = root / "做账草稿"
    log = folder / "已导出凭证.json"
    original = log.read_bytes()
    _save(client, path, approved, status=422, **_selection(info))
    assert log.read_bytes() == original
    legacy = json.loads(original)
    for value in legacy["vouchers"].values():
        for key in ("snapshot", "number", "origin", "proof"):
            value.pop(key)
    log.write_text(json.dumps(legacy), encoding="utf-8")
    recorded = _purchase(client.get(path).json())["review"]["exported"]
    assert recorded["available"] and recorded["file"] == result["files"][0]
    assert "changes" not in recorded and not recorded["number"]
    (folder / recorded["file"]).rename(folder / "另行归档.xlsx")
    assert not _purchase(client.get(path).json())["review"]["exported"]["available"]
    row, = _versions(client, path, approved).json()["items"]
    assert "已导出" in row["restriction"]


def test_overflow_leaves_workbook_intact_and_history_recoverable(app, client, tmp_path, monkeypatch):
    from invoice_hub.bank import review_record

    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    changed = _save(client, path, d, lines=[{"row": _purchase(d)["lines"][0]["row"], "summary": "备份的摘要"}])
    _, fresh = generate(client, url)
    original = _save(client, path, fresh, action="reset")
    before = (root / "做账草稿" / d["name"]).read_bytes()
    with monkeypatch.context() as patch:
        # 只缩小写入容量，读取既有记录仍按实际协议校验。
        write = review_record.write

        def small_capacity(sheet, rows):
            with monkeypatch.context() as limits:
                limits.setattr(review_record, "SIZE", 8)
                write(sheet, rows)

        patch.setattr(review_record, "write", small_capacity)
        assert "容量" in str(_save(client, path, original, action="note", note="核" * 500, status=422))
    assert (root / "做账草稿" / d["name"]).read_bytes() == before
    item, = _versions(client, path, original, history=True).json()["items"]
    restored = _save(client, path, original, **_selection(item, True))
    assert _purchase(restored)["lines"] == _purchase(changed)["lines"]


def test_thousand_notes_and_hundred_backups(app, client, tmp_path):
    from openpyxl import load_workbook

    from invoice_hub.bank import jierui, review_record

    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    folder = root / "做账草稿"
    file = folder / d["name"]
    rows = jierui.read_review_xlsx(file)
    purchase = next(v for v in rows if v.source.startswith("进项发票"))
    events = [{"action": "补充备注", "note": f"{n:04}" + "核对事项" * 124, "time": "2026-07-20T12:00:00",
               "changes": []} for n in range(1000)]
    purchase.review["events"] = events
    book = load_workbook(file)
    review_record.write(book[jierui.REVIEW_SHEET], rows)
    book.save(file)
    book.close()
    d = client.get(path).json()
    assert _purchase(d)["review"]["events"] == events
    history = folder / "历史"
    history.mkdir()
    for i in range(100):
        shutil.copyfile(file, history / f"{file.stem}_20261221_151500_{i:06d}.xlsx")
    changed = _save(client, path, d, lines=[{"row": _purchase(d)["lines"][0]["row"], "summary": "新摘要"}])
    first = _versions(client, path, changed, history=True).json()
    last = _versions(client, path, changed, history=True, page=13).json()
    assert first["total"] == 100 and len(first["items"]) == 8 and first["more"]
    assert len(last["items"]) == 4 and not last["more"]
    version = last["items"][-1]
    assert version["count"] == 1000 and len(version["recent"]) == 5
    restored = _save(client, path, changed, **_selection(version, True))
    assert _purchase(restored)["lines"] == _purchase(d)["lines"]
    assert _purchase(restored)["review"]["events"][:-2] == events
    assert len(list(history.glob("*.xlsx"))) == 101


def test_compact_history_and_revision_bound_pages(app, client, tmp_path):
    from openpyxl import load_workbook

    from invoice_hub.bank import jierui, review_record

    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    file = root / "做账草稿" / d["name"]
    rows = jierui.read_review_xlsx(file)
    book = load_workbook(file)
    for voucher in rows:
        voucher.review["events"] = [{"action": "备注", "note": f"{voucher.number}-{n}", "time": "", "changes": []}
                                for n in range(43)]
    review_record.write(book[jierui.REVIEW_SHEET], rows)
    book.save(file)
    book.close()
    compact = client.get(path, params={"compact": True}).json()
    assert len(compact["vouchers"]) > 1
    assert all(v["review"]["event_count"] == 43 and not v["review"]["events"] for v in compact["vouchers"])
    key = {"month": JUL, "number": _purchase(d)["number"]}
    params = {**key, "revision": compact["revision"]}
    events = path + "/events"
    pages = [client.get(events, params={**params, "page": n}).json() for n in [1, 2, 3]]
    assert [p["more"] for p in pages] == [True, True, False]
    assert [len(p["items"]) for p in pages] == [20, 20, 3]
    assert [e["note"] for p in pages for e in p["items"]] == [f"{key['number']}-{n}" for n in reversed(range(43))]
    assert client.get(events, params={**params, "month": AUG}).status_code == 404
    assert client.get(events, params={**params, "page": 0}).status_code == 422
    changed = _save(client, path + "?compact=true", compact, action="note", note="最新")
    assert _purchase(changed)["review"]["event_count"] == 44 and not _purchase(changed)["review"]["events"]
    assert client.get(events, params=params).status_code == 409
    full = _purchase(client.get(path).json())["review"]["events"]
    assert len(full) == 44 and full[-1]["note"] == "最新"
    with pytest.raises(ValueError, match="只读历史"):
        review_record.write(book[jierui.REVIEW_SHEET], jierui.read_review_xlsx(file, event_slice=slice(0)))


def test_damaged_current_readonly_backup_inspection(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, d = generate(client, url)
    d = _save(client, path, d, action="flag", category="原始资料", note="请核对原票")
    file = root / "做账草稿" / d["name"]
    history = file.parent / "历史"
    api = path + "/backups"
    assert client.get(api).json()["total"] == 0 and not history.exists()
    history.mkdir()
    legacy = history / (file.stem + "_20261120_103010.xlsx")
    shutil.copyfile(file, legacy)
    other = history / (file.stem + "_其他_20261120_103010_001122.xlsx")
    shutil.copyfile(file, other)
    link = history / (file.stem + "_20261120_103010_003344.xlsx")
    link.symlink_to(other)
    bad = history / (file.stem + "_20261120_103010_004455.xlsx")
    bad.write_bytes(b"broken archive")
    file.write_bytes(b"broken workbook")
    original = {p: p.read_bytes() for p in (file, legacy, bad)}
    assert client.get(url).json()["index_errors"][0]["name"] == file.name
    assert client.get(path + "?compact=true").status_code == 422
    assert client.post(url, json=BODY).status_code == 422
    listed = client.get(api).json()["items"]
    assert {i["file"] for i in listed} == {legacy.name, bad.name}
    revisions = {i["file"]: i["revision"] for i in listed}
    params = {"backup": legacy.name, "revision": revisions[legacy.name]}
    for invalid in ("../" + legacy.name, other.name, link.name, str(legacy)):
        assert client.get(api, params={**params, "backup": invalid}).status_code == 404
    assert client.get(api, params={"backup": bad.name, "revision": revisions[bad.name]}).status_code == 422
    detail = client.get(api, params={**params, "keyword": "进项发票"}).json()
    item, = detail["items"]
    assert item["flag"] == "原始资料" and item["lines"][0]["debit"] == "1000.00"
    assert item["event_count"] == 1
    event_key = {**params, "month": JUL, "number": item["number"]}
    assert client.get(path + "/events", params=event_key).json()["items"][0]["note"] == "请核对原票"
    assert all(p.read_bytes() == data for p, data in original.items())
    shutil.copyfile(bad, legacy)
    assert client.get(api, params=params).status_code == 409
    assert client.get(path + "/events", params=event_key).status_code == 409
    assert file.read_bytes() == original[file]


def test_many_long_histories_are_bounded_per_request(tmp_path):
    import gc
    import json
    import tracemalloc

    from openpyxl import Workbook, load_workbook

    from invoice_hub.bank import jierui, review_record
    from invoice_hub.services import company_vouchers as service

    folder = tmp_path / "做账草稿"
    folder.mkdir()
    file = folder / "凭证草稿_容量测试.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = jierui.REVIEW_SHEET
    sheet.append(jierui.REVIEW_COLUMNS)
    for i in range(16):
        sheet.append(["", JUL, str(i + 1), "2026-07-03", "合成测试", "1002", "", "100.00", None])
        sheet.append(["", JUL, str(i + 1), "2026-07-03", "合成测试", "2002", "", None, "100.00"])
    book.save(file)
    book = load_workbook(file)
    for v in jierui.read_review_xlsx(file):
        v.review["events"] = [{"action": "备注", "note": f"{v.number}-{n:03}-" + "核对事项" * 123,
                               "time": "2026-07-03T15:00:00", "changes": []} for n in range(300)]
        review_record.write(book[jierui.REVIEW_SHEET], [v])
    book.save(file)
    book.close()

    def measure(load):
        gc.collect()
        active = tracemalloc.is_tracing()
        if not active:
            tracemalloc.start()
        try:
            data = load()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            if not active:
                tracemalloc.stop()
        return data, peak, len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())

    full, full_peak, full_bytes = measure(lambda: service.read_draft(tmp_path, file.name))
    small, small_peak, small_bytes = measure(lambda: service.read_draft(tmp_path, file.name, compact=True))
    selected, page_peak, page_bytes = measure(lambda: service.draft_history(
        tmp_path, file.name, revision=small["revision"], page=15, key=(JUL, "016")))
    print("history metrics (Python peak bytes, JSON bytes)", (full_peak, full_bytes),
          (small_peak, small_bytes), (page_peak, page_bytes))
    assert len(full["vouchers"]) == 16 and len(full["vouchers"][0]["review"]["events"]) == 300
    assert all(v["review"]["event_count"] == 300 and not v["review"]["events"] for v in small["vouchers"])
    assert selected["items"][-1]["note"].startswith("016-000-") and not selected["more"]
    assert len(selected["items"]) == 20 and small_bytes < full_bytes // 50 and page_bytes < full_bytes // 50
    if not tracemalloc.is_tracing():
        assert max(small_peak, page_peak) < full_peak

    archive = folder / "历史"
    archive.mkdir()
    backup = archive / (file.stem + "_20261221_121000_123456.xlsx")
    shutil.copyfile(file, backup)
    last = service.draft_history(tmp_path, file.name, backup=backup.name, revision=small["revision"], page=2)
    assert len(last["items"]) == 8 and not last["more"] and last["items"][-1]["number"] == "016"


def test_streamed_review_ignores_stale_dimensions_and_checks_unselected_history(tmp_path):
    import re
    from zipfile import ZipFile

    from openpyxl import Workbook

    from invoice_hub.bank import jierui, review_record
    from invoice_hub.services import company_vouchers as service

    folder = tmp_path / "做账草稿"
    folder.mkdir()
    file = folder / "凭证草稿_行范围.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = jierui.REVIEW_SHEET
    sheet.append([*jierui.REVIEW_COLUMNS, review_record.PREFIX + "1"])
    sheet.append(["", JUL, "001", "2026-07-03", "合成", "1002", "", 8])
    sheet.append(["", JUL, "002", "2026-07-04", "合成", "1002", "", 8])
    book.save(file)
    with ZipFile(file) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    xml = "xl/worksheets/sheet1.xml"
    parts[xml] = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:H2"', parts[xml])
    with ZipFile(file, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    assert len(service.read_draft(tmp_path, file.name, compact=True)["vouchers"]) == 2
    sheet.cell(3, len(jierui.REVIEW_COLUMNS) + 1).value = "IH:{"
    book.save(file)
    with pytest.raises(service.VoucherDraftError, match="复核记录损坏"):
        service.draft_history(tmp_path, file.name, page=1, revision=service._revision(file), key=(JUL, "001"))


def test_history_rechecks_revision_after_reading(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_vouchers as service

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    original = service.read_review_xlsx

    def concurrent_edit(file, **kwargs):
        data = original(file, **kwargs)
        file.write_bytes(b"changed by another editor")
        return data

    monkeypatch.setattr(service, "read_review_xlsx", concurrent_edit)
    res = client.get(path + "/events", params={"revision": draft["revision"], "month": JUL,
                                               "number": _purchase(draft)["number"]})
    assert res.status_code == 409
    assert (root / "做账草稿" / draft["name"]).read_bytes() == b"changed by another editor"


@pytest.mark.parametrize("operation", ["save", "regenerate", "rebook"])
def test_late_external_edit_wins_without_partial_changes(app, client, tmp_path, monkeypatch, operation):
    from openpyxl import Workbook, load_workbook

    from invoice_hub.services import company_vouchers as service

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    folder = root / "做账草稿"
    file = folder / draft["name"]
    external = tmp_path / "另存.xlsx"
    book = load_workbook(file)
    book["凭证审核"].cell(2, 5).value = "其他编辑器刚保存的内容"
    book.save(external)
    book.close()
    before = {p.name: p.read_bytes() for p in folder.glob("*.json")}
    original = file.read_bytes()
    if operation == "save":
        save = Workbook.save

        def concurrent_save(self, target):
            save(self, target)
            if str(target).endswith(".tmp"):
                shutil.copyfile(external, file)

        monkeypatch.setattr(Workbook, "save", concurrent_save)
        error = _save(client, path, draft, status=409, action="note", note="不能覆盖外部改动")
        assert "VOUCHER_DRAFT_CONFLICT" in str(error)
    else:
        save_generation = service._save_generation

        def publish(*args):
            save_generation(*args)
            shutil.copyfile(external, file)

        monkeypatch.setattr(service, "_save_generation", publish)
        if operation == "regenerate":
            response = client.post(url, json={**BODY, "month_end": False})
        else:
            response = client.post(path + "/rebook", json={"number": PURCHASE["发票号码"], "month": AUG, "revision": 0})
        assert response.status_code == 409 and "VOUCHER_DRAFT_CONFLICT" in response.text
        backup, = (folder / "历史").glob("*.xlsx")
        assert backup.read_bytes() == original
    assert file.read_bytes() == external.read_bytes()
    assert before == {p.name: p.read_bytes() for p in folder.glob("*.json")}
    assert not list(folder.glob("*.tmp"))


@pytest.mark.parametrize("damage", ["missing", "orphan", "zero"])
def test_unselected_history_damage_blocks_read_save_and_regeneration(app, client, tmp_path, damage):
    from openpyxl import load_workbook

    from invoice_hub.bank import jierui, review_record
    from invoice_hub.services.company_voucher_versions import digest

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    file = root / "做账草稿" / draft["name"]
    other = next(v for v in jierui.read_review_xlsx(file) if not v.source.startswith("进项发票"))
    book = load_workbook(file)
    ws = book[jierui.REVIEW_SHEET]
    other.review["events"] = [{"action": "备注", "note": "a" * 500, "time": "", "changes": []} for _ in range(100)]
    review_record.write(ws, [other])
    columns = [cell.column for cell in ws[1] if str(cell.value).startswith(review_record.PREFIX)]
    assert len(columns) >= 3
    if damage == "orphan":
        for col in columns:
            ws.cell(1, col).value = "已改名"
    else:
        ws.cell(other.first_row, columns[1]).value = None if damage == "missing" else 0
    book.save(file)
    book.close()
    before = file.read_bytes()
    assert client.get(path + "?compact=true").status_code == 422
    _save(client, path, {**draft, "revision": digest(file)}, status=422, action="note", note="另一张凭证")
    assert client.post(url, json=BODY).status_code == 422
    assert before == file.read_bytes()


def test_long_records_survive_reordering_rows_and_external_string_escapes(app, client, tmp_path):
    from openpyxl import load_workbook

    from invoice_hub.bank import jierui, review_record
    from invoice_hub.services.company_voucher_review import _baseline

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    file = root / "做账草稿" / draft["name"]
    rows = jierui.read_review_xlsx(file)
    book = load_workbook(file)
    sheet = book[jierui.REVIEW_SHEET]
    events = {}
    for v in rows:
        notes = [{"action": "备注", "time": "", "changes": [], "note": f"=x005F_🔎{v.number}-{n}" + "复核" * 210}
                 for n in range(30)]
        events[v.proof] = notes
        v.review = {"events": notes, "baseline": _baseline(review_record.snapshot(v))}
    review_record.write(sheet, rows)
    assert not any("x005F_" in str(cell.value) for row in sheet for cell in row)
    book.save(file)
    book.close()
    with pytest.raises(ValueError, match="只读历史"):
        jierui.read_review_xlsx(file, event_slice=slice(0), for_update=True)
    draft = client.get(path).json()
    edited = _save(client, path, draft, add_lines=[{"row": -1, "summary": "人工新增", "code": "100201", "debit": "1"}])
    assert _purchase(edited)["review"]["can_undo"]
    # 人工新增 1 元必须保留，同时不能消除与原票不符的错误。
    assert client.post(url, json=BODY).status_code == 200
    fresh = client.get(path).json()
    assert "来源金额" in _purchase(fresh)["source_errors"][0]
    assert _purchase(fresh)["lines"][-1]["summary"] == "人工新增"
    restored = _save(client, path, fresh, action="undo")
    assert _purchase(restored)["lines"] == _purchase(draft)["lines"]
    saved = jierui.read_review_xlsx(file)
    assert len(saved) == len(rows)
    for before, after in zip(rows, saved, strict=True):
        assert before.proof == after.proof
        assert review_record.snapshot(before) == review_record.snapshot(after)
        assert after.review["events"][:30] == events[after.proof]
        assert len(after.review["events"]) == (32 if after.source.startswith("进项发票") else 30)


def test_incomplete_streamed_backup_never_replaces_draft(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_voucher_versions as versions

    root, url = build(app, client, tmp_path)
    _, draft = generate(client, url)
    folder = root / "做账草稿"
    file = folder / draft["name"]
    previous = file.read_bytes()
    archive = folder / "历史"
    archive.mkdir()
    older = archive / f"{file.stem}_20261220_142400.xlsx"
    older.write_bytes(previous)

    def incomplete(source, destination, length):
        destination.write(source.read(500))

    monkeypatch.setattr(versions.shutil, "copyfileobj", incomplete)
    result = client.post(url, json=BODY)
    assert result.status_code == 422 and "备份" in result.text
    assert file.read_bytes() == older.read_bytes() == previous
    assert list(archive.iterdir()) == [older]


def test_check_sheet_ignores_external_dimensions_and_preserves_trailing_blanks(tmp_path):
    import re
    from zipfile import ZipFile

    from openpyxl import Workbook

    from invoice_hub.bank import jierui
    from invoice_hub.services import company_vouchers as service

    folder = tmp_path / "做账草稿"
    folder.mkdir()
    file = folder / "凭证草稿_另存.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = jierui.REVIEW_SHEET
    sheet.append(jierui.REVIEW_COLUMNS)
    sheet.append(["", JUL, "001", "2026-07-03", "合成", "1002", "", 8])
    recon = book.create_sheet("银行对账")
    recon.append(["月份", "金额", "备注"])
    recon.append([JUL, 8])
    recon.append([AUG, 9, "另存后仍要读取"])
    book.save(file)
    with ZipFile(file) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    xml = "xl/worksheets/sheet2.xml"
    parts[xml] = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:B2"', parts[xml])
    with ZipFile(file, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    check, = service.read_draft(tmp_path, file.name, compact=True)["sheets"]
    assert check["rows"] == [[JUL, 8, ""], [AUG, 9, "另存后仍要读取"]]
    sheet.cell(1, sheet.max_column + 1).value = "来源"
    book.save(file)
    with pytest.raises(service.VoucherDraftError, match="重复列"):
        service.read_draft(tmp_path, file.name, compact=True)


def _seed_timelines(root, draft):
    from openpyxl import load_workbook

    from invoice_hub.bank import jierui, review_record

    file = root / "做账草稿" / draft["name"]
    rows = jierui.read_review_xlsx(file)
    for v in rows:
        v.review["events"] = [{"action": "备注", "time": "", "changes": [], "note": f"{v.number}-{n}"}
                              for n in range(51)]
    book = load_workbook(file)
    review_record.write(book[jierui.REVIEW_SHEET], rows)
    book.save(file)
    book.close()
    return file


def test_verified_timeline_reuse_and_invalidation(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_vouchers as service

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    file = _seed_timelines(root, draft)
    params = {"revision": service._revision(file), "month": JUL, "number": "001"}
    calls = []
    original = service.read_review_xlsx

    def counted(source, **opts):
        calls.append(source)
        return original(source, **opts)

    monkeypatch.setattr(service, "read_review_xlsx", counted)

    def page(n, **extra):
        return client.get(path + "/events", params={**params, "page": n, **extra})

    assert [item["note"] for n in (1, 2, 3) for item in page(n).json()["items"]] == [
        f"001-{i}" for i in reversed(range(51))]
    assert not page(4).json()["items"] and len(calls) == 1
    assert page(1, number="002").json()["items"][0]["note"] == "002-50"
    assert len(calls) == 2
    backup = file.parent / "历史" / f"{file.stem}_20261221_125500.xlsx"
    backup.parent.mkdir()
    shutil.copyfile(file, backup)
    assert page(1, backup=backup.name).status_code == page(2, backup=backup.name).status_code == 200
    assert len(calls) == 3
    backup.unlink()
    assert page(2, backup=backup.name).status_code == 404
    assert page(1).status_code == 200 and len(calls) == 4
    stat = file.stat()
    file.write_bytes(b"!" * stat.st_size)
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert page(2).status_code == 409
    assert page(2, revision=service._revision(file)).status_code == 422


def test_timeline_cache_is_scoped_bounded_and_does_not_feed_writes(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_vouchers as service

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    file = _seed_timelines(root, draft)
    cache = service.versions.HistoryCache()
    rev = service._revision(file)
    calls = []
    original = service.read_review_xlsx

    def counted(source, **opts):
        calls.append(opts)
        return original(source, **opts)

    monkeypatch.setattr(service, "read_review_xlsx", counted)

    def read(cid):
        return service.draft_history(root, file.name, company_id=cid, cache=cache, key=(JUL, "001"), revision=rev, page=1)

    read("a")["items"][0]["note"] = "本地变动"
    assert read("a")["items"][0]["note"] == "001-50" and len(calls) == 1
    read("b")
    assert len(calls) == 2
    cache.LIFETIME = 0
    read("c")
    read("c")
    assert len(calls) == 4
    cache.LIFETIME = 120
    cache.MAX_BYTES = 1
    read("d")
    read("d")
    assert len(calls) == 6
    params = {"revision": rev, "month": JUL, "number": "001"}
    assert client.get(path + "/events", params=params).status_code == 200
    new = client.put(path + "?compact=true", json={"revision": rev, "vouchers": [
        {"month": JUL, "number": "001", "action": "note", "note": "新事件"}]})
    assert new.status_code == 200
    assert client.get(path + "/events", params=params).status_code == 409
    assert any(opts.get("for_update") for opts in calls)
    events = original(file)[0].review["events"]
    assert [item["note"] for item in events] == [f"001-{i}" for i in range(51)] + ["新事件"]


@pytest.mark.parametrize("outcome", ["locked", "lost_ack", "unknown", "full_disk", "readback"])
def test_save_failure_does_not_replay_or_misreport(app, client, tmp_path, monkeypatch, outcome):
    import errno
    from pathlib import Path

    from invoice_hub.bank import jierui
    from invoice_hub.services import company_vouchers as service

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    file = root / "做账草稿" / draft["name"]
    previous = file.read_bytes()
    replace = os.replace
    calls = []

    def interrupt(source, target):
        if Path(target) != file:
            return replace(source, target)
        calls.append(target)
        if outcome == "locked":
            raise PermissionError(errno.EACCES, "busy")
        if outcome == "unknown":
            file.write_bytes(b"external")
            raise OSError(errno.EIO, "lost")
        replace(source, target)
        if outcome == "lost_ack":
            raise OSError(errno.EIO, "lost")

    def disk_full(*args, **kw):
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(os, "replace", interrupt)
    if outcome == "full_disk":
        monkeypatch.setattr(service, "_candidate_digest", disk_full)
    if outcome == "readback":
        monkeypatch.setattr(service, "read_draft", disk_full)
    result = _save(client, path, draft, action="note", note="只记一次",
                   status={"lost_ack": 200, "unknown": 503, "readback": 503}.get(outcome, 422))
    assert len(calls) == int(outcome != "full_disk")
    if outcome in ("unknown", "readback"):
        assert result["error"]["code"] == "VOUCHER_DRAFT_WRITE_UNKNOWN"
    if outcome in ("lost_ack", "readback"):
        v = next(v for v in jierui.read_review_xlsx(file) if v.source.startswith("进项发票"))
        assert [e["note"] for e in v.review["events"]] == ["只记一次"]
    else:
        assert file.read_bytes() == (b"external" if outcome == "unknown" else previous)
    assert not list(file.parent.glob("*.tmp"))


@pytest.mark.skipif(os.name != "nt", reason="requires Windows file sharing semantics")
def test_windows_open_handle_prevents_draft_replacement(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    file = root / "做账草稿" / draft["name"]

    def snapshot():
        return {p.name: p.read_bytes() for p in file.parent.iterdir() if p.is_file()}

    previous = snapshot()
    change = {"number": PURCHASE["发票号码"], "month": AUG, "revision": 0}
    # Windows 普通读句柄不共享删除权限。三条路径都必须保留完整的原表与配套文件。
    with file.open("rb"):
        _save(client, path, draft, action="note", note="占用时", status=422)
        assert client.post(url, json={**BODY, "month_end": False}).status_code == 422
        assert client.post(path + "/rebook", json=change).status_code == 422
        assert snapshot() == previous
    with (file.parent / "草稿生成参数.json").open("rb"):
        assert client.post(url, json={**BODY, "month_end": False}).status_code == 422
        assert snapshot() == previous
    current = client.get(path).json()
    assert current["revision"] == draft["revision"] and current["periods_revision"] == 0
    _save(client, path, current, action="note", note="释放后")
    assert file.read_bytes() != previous[file.name]
    assert client.post(path + "/rebook", json=change).status_code == 200
    assert client.get(path).json()["periods_revision"] == 1


def test_rebook_lost_ack_keeps_new_metadata_and_does_not_replay(app, client, tmp_path, monkeypatch):
    import json

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    folder = root / "做账草稿"
    original = type(folder).replace
    calls = []

    def lost_ack(self, target):
        result = original(self, target)
        if target == folder / draft["name"]:
            calls.append(target)
            raise OSError("connection lost after replace")
        return result

    monkeypatch.setattr(type(folder), "replace", lost_ack)
    result = client.post(path + "/rebook", json={"number": PURCHASE["发票号码"], "month": AUG, "revision": 0})
    assert result.status_code == 200, result.text
    assert len(calls) == 1
    assert json.loads((folder / "记入期调整.json").read_text(encoding="utf-8"))["revision"] == 1
    assert client.get(path).json()["periods_revision"] == 1


def test_two_writers_same_revision_only_one_event(app, client, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    _, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    barrier = Barrier(2)

    def post(note):
        body = {"revision": draft["revision"], "vouchers": [
            {"month": JUL, "number": _purchase(draft)["number"], "action": "note", "note": note}]}
        barrier.wait(timeout=10)
        return client.put(path, json=body).status_code

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(post, ["第一份", "第二份"]))
    assert sorted(outcomes) == [200, 409]
    events = _purchase(client.get(path).json())["review"]["events"]
    assert [e["note"] for e in events] == [["第一份", "第二份"][outcomes.index(200)]]


def test_changed_while_serving_cached_page_is_conflict(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_voucher_versions as versions

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    file = _seed_timelines(root, draft)
    params = {"month": JUL, "number": "001", "revision": versions.digest(file)}
    assert client.get(path + "/events", params=params).status_code == 200
    get = versions.HistoryCache.get

    def changed(self, identity, page):
        data = get(self, identity, page)
        assert data is not None
        file.write_bytes(b"concurrent change")
        return data

    monkeypatch.setattr(versions.HistoryCache, "get", changed)
    assert client.get(path + "/events", params={**params, "page": 2}).status_code == 409


@pytest.mark.parametrize("phase", ["before_replace", "after_replace", "rollback_failed", "external"])
def test_reconnect_checks_whole_publication(app, client, tmp_path, monkeypatch, phase):
    from fastapi.testclient import TestClient

    from invoice_hub.api.app import create_app
    from invoice_hub.services import company_voucher_publication as publication
    from invoice_hub.services import company_vouchers as service

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    folder = root / "做账草稿"
    workbook = folder / draft["name"]
    marker = folder / publication.MARKER
    periods = folder / "记入期调整.json"
    old = workbook.read_bytes()
    change = {"number": PURCHASE["发票号码"], "month": AUG, "revision": 0}
    original = type(folder).replace
    attempts = []

    def disconnect(source, target):
        if target != workbook:
            return original(source, target)
        attempts.append(target)
        if phase == "after_replace":
            original(source, target)
        if phase == "external":
            periods.write_bytes(b'{"revision":42,"invoices":{}}')
        raise OSError("share unavailable")

    def unavailable(*args):
        raise service._write_unknown()

    with monkeypatch.context() as m:
        m.setattr(type(folder), "replace", disconnect)
        if phase in {"before_replace", "after_replace"}:
            m.setattr(service, "_published", unavailable)
        if phase == "rollback_failed":
            unlink = type(folder).unlink

            def deny_period_rollback(file, *args, **kwargs):
                if file == periods:
                    raise OSError("share unavailable")
                return unlink(file, *args, **kwargs)

            m.setattr(type(folder), "unlink", deny_period_rollback)
        response = client.post(path + "/rebook", json=change)
        assert response.status_code == 503 and "VOUCHER_DRAFT_WRITE_UNKNOWN" in response.text
    assert attempts == [workbook]
    assert marker.is_file() and PURCHASE["发票号码"] not in marker.read_text(encoding="utf-8")
    if phase == "external":
        assert periods.read_bytes() == b'{"revision":42,"invoices":{}}'

    def snapshot():
        return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    before = snapshot()
    # 新服务实例无旧页面的锁定状态，也没有上一次请求的内存对象。
    with TestClient(create_app(tmp_path)) as fresh:
        if phase == "after_replace":
            current = fresh.get(path).json()
            assert current["periods_revision"] == 1 and workbook.read_bytes() != old
            assert fresh.post(path + "/rebook", json=change).status_code == 409
            assert before == snapshot()
            return
        assert workbook.read_bytes() == old
        assert fresh.get(url).json()["index_errors"]
        result = fresh.get(path)
        assert result.status_code == 503 and "记入期调整" in result.text
        assert "写入前" in result.text
        assert ("其他版本" if phase == "external" else "写入后") in result.text
        assert fresh.post(url, json=BODY).status_code == 503
        assert fresh.post(path + "/rebook", json=change).status_code == 503
        _save(fresh, path, draft, status=503, action="note", note="不能重放")
        export = {"revision": draft["revision"], "month": JUL, "preparer": "合成", "dry_run": True}
        assert fresh.post(path + "/export", json=export).status_code == 503
        item, = fresh.get(path + "/backups").json()["items"]
        assert item["revision"] == draft["revision"]
        params = {"backup": item["file"], "revision": item["revision"], "keyword": "进项发票"}
        assert fresh.get(path + "/backups", params=params).json()["items"]
        assert before == snapshot()
        if phase == "before_replace":
            recovery = url.replace("voucher-drafts", "voucher-recovery")
            plan = fresh.get(recovery).json()
            assert "尾号" in plan["files"][1]["current"] and AUG in plan["files"][1]["current"]
            assert PURCHASE["发票号码"] not in str(plan) and "无人工调整" in plan["files"][1]["target"]
            assert fresh.post(recovery, json={"confirm": True, "plan_hash": plan["plan_hash"]}).status_code == 200
            assert not periods.exists() and workbook.read_bytes() == old
            assert fresh.get(path).json()["periods_revision"] == 0
            return
        # 仅测试夹具模拟恢复到旧文件组。GET 不能改写现场，下一次明确保存才清除已核对的记录。
        periods.unlink()
        current = fresh.get(path).json()
        assert current["periods_revision"] == 0 and marker.is_file()
        _save(fresh, path, current, action="note", note="核对后")
        assert not marker.exists()


def test_generation_parameters_interrupted_and_invalid_marker(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_voucher_publication as publication

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    folder = root / "做账草稿"
    workbook = folder / draft["name"]
    old = workbook.read_bytes()
    params = folder / publication.GENERATION_FILE
    original = params.read_bytes()
    marker = folder / publication.MARKER
    replace = type(folder).replace

    def interrupt(source, target):
        if target == workbook:
            raise RuntimeError("unexpected termination")
        return replace(source, target)

    with monkeypatch.context() as m:
        m.setattr(type(folder), "replace", interrupt)
        with pytest.raises(RuntimeError, match="unexpected termination"):
            client.post(url, json={**BODY, "month_end": False})
    assert old == workbook.read_bytes() and params.read_bytes() != original
    assert client.get(path).status_code == 503
    params.write_bytes(original)
    assert client.get(path).status_code == 200
    for invalid in (b"{", b'{"version":1,"name":"../x.xlsx"}', b"x" * 2049):
        marker.write_bytes(invalid)
        assert client.get(path).status_code == 503
        assert client.post(url, json=BODY).status_code == 503
        assert marker.read_bytes() == invalid
    assert old == workbook.read_bytes()


def test_interrupted_first_generation_never_looks_empty(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_voucher_publication as publication

    root, url = build(app, client, tmp_path)
    folder = root / "做账草稿"
    replace = type(folder).replace

    def interrupt(source, target):
        if target.parent == folder and target.name.startswith("凭证草稿_"):
            raise RuntimeError("first generation interrupted")
        return replace(source, target)

    with monkeypatch.context() as m:
        m.setattr(type(folder), "replace", interrupt)
        with pytest.raises(RuntimeError, match="first generation interrupted"):
            client.post(url, json=BODY)
    assert not list(folder.glob("凭证草稿_*.xlsx"))
    result = client.get(url)
    assert result.status_code == 503 and publication.GENERATION_FILE in result.text
    assert client.post(url, json=BODY).status_code == 503


@pytest.mark.parametrize("stage", ["archive", "marker"])
def test_marker_flush_failure_keeps_original(app, client, tmp_path, monkeypatch, stage):
    from invoice_hub.services import company_voucher_publication as publication

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    folder = root / "做账草稿"
    original = publication.Publication.begin
    flush = os.fsync

    def fail_flush(fd):
        if stage == "archive" or (folder / publication.MARKER).exists():
            raise OSError("disk full")
        flush(fd)

    def interrupt(transaction):
        with monkeypatch.context() as m:
            m.setattr(os, "fsync", fail_flush)
            original(transaction)

    monkeypatch.setattr(publication.Publication, "begin", interrupt)
    before = publication.snapshot(folder)
    assert client.post(url, json={**BODY, "month_end": False}).status_code == 422
    assert not (folder / publication.MARKER).exists()
    assert publication.snapshot(folder) == before
    assert client.get(path).json()["revision"] == draft["revision"]


def _interrupted_metadata(app, client, tmp_path, monkeypatch, *, first=False):
    from invoice_hub.services import company_voucher_publication as publication

    root, url = build(app, client, tmp_path)
    folder = root / "做账草稿"
    if not first:
        generate(client, url)
    before = publication.snapshot(folder)
    replace = type(folder).replace

    def interrupt(source, target):
        if target.parent == folder and target.name.startswith("凭证草稿_"):
            raise RuntimeError("synthetic interruption")
        return replace(source, target)

    with monkeypatch.context() as m:
        m.setattr(type(folder), "replace", interrupt)
        with pytest.raises(RuntimeError, match="synthetic interruption"):
            client.post(url, json={**BODY, "month_end": False})
    return folder, url, url.replace("voucher-drafts", "voucher-recovery"), before


@pytest.mark.parametrize("first", [True, False])
def test_confirm_metadata_recovery(app, client, tmp_path, monkeypatch, first):
    from fastapi.testclient import TestClient

    from invoice_hub.api.app import create_app
    from invoice_hub.services import company_voucher_publication as publication

    folder, url, recovery, before = _interrupted_metadata(app, client, tmp_path, monkeypatch, first=first)
    files = {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}
    with TestClient(create_app(tmp_path)) as fresh:
        plan = fresh.get(recovery).json()
        assert plan.get("status") == "ready", plan
        assert plan["absent"] is first and plan["side"] == "before"
        assert plan["files"][0]["action"] == ("撤下" if first else "替换")
        assert "按业务日期" in plan["files"][0]["current"]
        assert str(root := folder.parent) not in str(plan)
        command = {"plan_hash": plan["plan_hash"], "confirm": True}
        for invalid in ({}, {**command, "confirm": 1}, {**command, "path": str(root)}, {**command, "side": "after"}):
            assert fresh.post(recovery, json=invalid).status_code == 422
        assert fresh.post(recovery, json={**command, "plan_hash": "bad"}).status_code == 409
        assert files == {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}
        assert fresh.post(recovery, json=command).json()["status"] == "restored"
        assert fresh.post(recovery, json=command).status_code == 409
        assert fresh.get(recovery, params={"batch": plan["batch"]}).json()["status"] == "consistent"
        assert fresh.get(recovery).json()["status"] == "none"
        assert publication.snapshot(folder) == before
        for file, raw in files.items():
            if file not in (folder / publication.MARKER, folder / publication.GENERATION_FILE):
                assert file.read_bytes() == raw
        assert fresh.get(url).status_code == 200
        if first:
            assert not list(folder.glob("*.xlsx"))
            generate(fresh, url)
        else:
            assert fresh.get(url + "/" + plan["name"]).status_code == 200


@pytest.mark.parametrize("damage", ["backup", "link", "other", "workbook", "replaced", "legacy", "company"])
def test_metadata_recovery_refuses_stale_or_foreign(app, client, tmp_path, monkeypatch, damage):
    import json

    from invoice_hub.services import company_voucher_publication as publication

    folder, url, recovery, _ = _interrupted_metadata(app, client, tmp_path, monkeypatch)
    plan = client.get(recovery).json()
    backup = folder / publication.ARCHIVE / plan["batch"] / ("before_" + publication.GENERATION_FILE)
    marker = folder / publication.MARKER
    params = folder / publication.GENERATION_FILE
    if damage == "backup":
        backup.write_bytes(b"{}")
    elif damage == "link":
        outside = tmp_path / "outside"
        backup.rename(outside)
        backup.symlink_to(outside)
    elif damage == "other":
        params.write_bytes(b'{"third":{}}')
    elif damage == "workbook":
        (folder / plan["name"]).write_bytes(b"external edit")
    elif damage == "replaced":
        same = folder / "same"
        same.write_bytes(params.read_bytes())
        same.replace(params)
    elif damage == "legacy":
        data = json.loads(marker.read_bytes())
        marker.write_text(json.dumps({k: data[k] for k in ("name", "before", "after")} | {"version": 1}), encoding="utf-8")
    else:
        other = tmp_path / "another"
        folder = shutil.copytree(folder, other / folder.name)
        company = client.post("/api/v1/companies", json={"revision": 1, "root_dir": str(other), "name": "合成乙"})
        cid = company.json()["company"]["id"]
        recovery = f"/api/v1/companies/{cid}/voucher-recovery"
    files = {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}
    view = client.get(recovery).json()
    if damage == "replaced":
        assert view["plan_hash"] != plan["plan_hash"]
    else:
        assert view["status"] == "blocked" and "plan_hash" not in view
    assert client.post(recovery, json={"plan_hash": plan["plan_hash"], "confirm": True}).status_code == 409
    assert files == {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}


@pytest.mark.parametrize("direction", ["before", "after"])
def test_recovery_interrupted_again(app, client, tmp_path, monkeypatch, direction):
    from invoice_hub.services import company_voucher_publication as publication

    folder, url, recovery, before = _interrupted_metadata(app, client, tmp_path, monkeypatch)
    plan = client.get(recovery).json()
    workbook = folder / plan["name"]
    original = workbook.read_bytes()
    marker = folder / publication.MARKER
    marker.unlink()
    after = publication.snapshot(folder)
    periods = publication.PERIOD_OVERRIDES_FILE
    after[periods] = b'{"version":1,"revision":1,"invoices":{}}'
    cid = url.split("/")[-2]
    old, new = publication.digest(workbook), "f" * 64
    if direction == "after":
        old, new = new, old
    publication.Publication(workbook, old, new, before, after, company_id=cid).begin()
    if direction == "before":
        (folder / periods).write_bytes(after[periods])
    else:
        (folder / publication.GENERATION_FILE).write_bytes(before[publication.GENERATION_FILE])
    interrupted = client.get(recovery).json()
    assert interrupted["side"] == direction
    assert all(row["action"] != "保留" for row in interrupted["files"])
    command = {"confirm": True, "plan_hash": interrupted["plan_hash"]}
    guard = publication.Recovery._guard

    def disconnect(instance):
        guard(instance)
        if instance.current[publication.GENERATION_FILE] == instance.target[publication.GENERATION_FILE]:
            raise OSError("simulated disconnection")

    with monkeypatch.context() as m:
        m.setattr(publication.Recovery, "_guard", disconnect)
        response = client.post(recovery, json=command)
        assert response.status_code == 503 and "VOUCHER_DRAFT_WRITE_UNKNOWN" in response.text
    assert marker.exists() and client.get(url + "/" + workbook.name).status_code == 503
    assert client.post(recovery, json=command).status_code == 409
    remaining = client.get(recovery, params={"batch": interrupted["batch"]}).json()
    assert remaining["files"][0]["action"] == "保留"
    assert remaining["files"][1]["action"] == ("撤下" if direction == "before" else "补回")
    result = client.post(recovery, json={"confirm": True, "plan_hash": remaining["plan_hash"]})
    assert result.status_code == 200 and workbook.read_bytes() == original
    assert publication.snapshot(folder) == (before if direction == "before" else after)
    assert client.get(url + "/" + workbook.name).status_code == 200


def test_recovery_late_edit_during_flush(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_voucher_publication as publication

    folder, url, recovery, _ = _interrupted_metadata(app, client, tmp_path, monkeypatch)
    plan = client.get(recovery).json()
    params = folder / publication.GENERATION_FILE
    original = os.fsync

    def external_edit(fd):
        original(fd)
        params.write_bytes(b'{"external":{}}')

    with monkeypatch.context() as m:
        m.setattr(os, "fsync", external_edit)
        assert client.post(recovery, json={"confirm": True, "plan_hash": plan["plan_hash"]}).status_code == 503
    assert params.read_bytes() == b'{"external":{}}'
    assert client.get(recovery).json()["status"] == "blocked"
    assert client.get(url + "/" + plan["name"]).status_code == 503


@pytest.mark.parametrize("first", [True, False])
def test_archive_active_read_only(app, client, tmp_path, monkeypatch, first):
    from invoice_hub.services import company_voucher_publication as pub

    folder, url, recovery, _ = _interrupted_metadata(app, client, tmp_path, monkeypatch, first=first)
    api = url.replace("voucher-drafts", "voucher-archive")
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    result = client.get(api).json()
    assert result["active"] and not result["partial"] and not result["warnings"]
    batch = client.get(recovery).json()["batch"]
    assert batch not in str(result) and str(folder) not in str(result)
    assert result["items"][0]["active"] and not result["items"][0]["problem"]
    assert result["metadata"]["bytes"] == sum(len(b) for p, b in before.items() if pub.ARCHIVE in p.parts)
    assert client.get(api + "?kind=../").status_code == 422
    assert client.get(api + "?page=0").status_code == 422
    assert client.post(api, json={"confirm": True}).status_code == 405
    assert before == {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    path = folder / pub.ARCHIVE / batch
    file = path / ("after_" + pub.GENERATION_FILE)
    file.write_bytes(b"x" * file.stat().st_size)
    assert "内容" in client.get(api).json()["items"][0]["problem"]
    file.unlink()
    assert "缺少配套" in client.get(api).json()["items"][0]["problem"]
    (path / pub.MARKER).unlink()
    assert "缺少备份清单" in client.get(api).json()["items"][0]["problem"]
    shutil.rmtree(path)
    assert "未找到" in str(client.get(api).json()["warnings"])


def test_archive_inventory_bounds_and_isolation(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_voucher_archive as archive
    from invoice_hub.services import company_voucher_publication as pub

    root, url = build(app, client, tmp_path)
    api = url.replace("voucher-drafts", "voucher-archive")
    folder = root / "做账草稿"
    assert not client.get(api).json()["items"]
    assert not (folder / pub.ARCHIVE).exists()
    generate(client, url)
    generate(client, url, month_end=False)
    books = client.get(api + "?kind=workbooks").json()
    assert books["workbooks"]["count"] == 1
    assert books["workbooks"]["bytes"] == sum(p.stat().st_size for p in (folder / "历史").iterdir())
    assert books["items"][0]["workbook"].endswith(".xlsx")
    foreign = archive.inventory(folder, "unrelated", "metadata", 1)
    assert all(not i["workbook"] and "不符" in i["problem"] for i in foreign["items"])
    directory = folder / pub.ARCHIVE
    for n in range(250):
        (directory / f"{n:064x}").mkdir()
    page = client.get(api + "?page=2").json()
    assert page["page"] == 2 and page["more"] and len(page["items"]) == archive.PAGE
    assert page["metadata"]["count"] == 252 and "缺少" in page["items"][0]["problem"]
    monkeypatch.setattr(archive, "MAX_ENTRIES", 10)
    assert client.get(api).json()["partial"]
    original = archive.os.scandir

    def blocked(path):
        if path == directory:
            raise PermissionError("sensitive-path")
        return original(path)

    monkeypatch.setattr(archive.os, "scandir", blocked)
    result = client.get(api).json()
    assert result["partial"] and result["warnings"] and "sensitive-path" not in str(result)
    assert result["workbooks"] == books["workbooks"]


def test_archive_skips_links(app, client, tmp_path):
    from invoice_hub.services import company_voucher_publication as pub

    root, url = build(app, client, tmp_path)
    generate(client, url)
    api = url.replace("voucher-drafts", "voucher-archive")
    folder = root / "做账草稿"
    directory = folder / pub.ARCHIVE
    batch = next(directory.iterdir())
    external = tmp_path / "unrelated"
    external.mkdir()
    file = external / "private"
    file.write_bytes(b"not part of the backup" * 1000)
    link = batch / ("before_" + pub.GENERATION_FILE)
    os.link(file, link)
    assert client.get(api).json()["partial"]
    link.unlink()
    try:
        link.symlink_to(file)
        (directory / ("f" * 64)).symlink_to(external, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    result = client.get(api).json()
    assert result["partial"] and result["metadata"]["bytes"] < file.stat().st_size
    assert all(row["problem"] for row in result["items"])
    assert str(external) not in str(result)
    directory.rename(folder / "aside")
    directory.symlink_to(external, target_is_directory=True)
    assert client.get(api).json()["partial"]


def test_archive_many_batches_check_only_page_and_preserve_active(tmp_path, monkeypatch):
    import time

    from invoice_hub.services import company_voucher_archive as archive
    from invoice_hub.services import company_voucher_publication as pub

    folder = tmp_path / "做账草稿"
    path = folder / "凭证草稿_2026-07_2026-07.xlsx"
    before = dict.fromkeys(pub.FILES)
    after = {**before, pub.GENERATION_FILE: b"{}"}
    total = 0
    for i in range(1000):
        raw = pub.Publication(path, None, "a" * 64, before, after, company_id="here").record
        group = folder / pub.ARCHIVE / pub._sha(raw)
        group.mkdir(parents=True)
        (group / pub.MARKER).write_bytes(raw)
        (group / ("after_" + pub.GENERATION_FILE)).write_bytes(b"{}")
        total += len(raw) + 2
        if not i:
            (folder / pub.MARKER).write_bytes(raw)
    read = pub._read
    calls = []

    def observe(file):
        if file.name != pub.MARKER:
            calls.append(file)
        return read(file)

    monkeypatch.setattr(pub, "_read", observe)
    start = time.perf_counter()
    view = archive.inventory(folder, "here", "metadata", 1)
    print(f"1000 batches: {time.perf_counter() - start:.3f}s, {len(calls)} metadata reads")
    assert len(calls) == archive.PAGE and view["items"][0]["active"]
    assert view["metadata"] == {"count": 1000, "bytes": total}
    assert view["pages"] == 125 and view["structure_issues"] == 0
    assert not view["warnings"] and not view["partial"]
    monkeypatch.setattr(archive, "MAX_ENTRIES", 0)
    limited = archive.inventory(folder, "here", "metadata", 2)
    assert limited["partial"] and limited["items"][0]["active"] and limited["page"] == 1


def test_archive_read_rejects_marker_change(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_voucher_archive as archive
    from invoice_hub.services import company_voucher_publication as pub

    folder, url, _, _ = _interrupted_metadata(app, client, tmp_path, monkeypatch)
    original = archive.Entry.view

    def interrupt(entry):
        (folder / pub.MARKER).write_bytes(b"invalid")
        return original(entry)

    monkeypatch.setattr(archive.Entry, "view", interrupt)
    result = client.get(url.replace("voucher-drafts", "voucher-archive"))
    assert result.status_code == 503 and "重新统计" in result.text


def test_same_entries_different_origins_in_reverse_batches(app, client, tmp_path):
    import json

    root, url = build(app, client, tmp_path)
    ticket = root / "成本发票/合成.xml"
    ticket.with_name("第二张.xml").write_text(ticket.read_text(encoding="utf-8").replace(PURCHASE["发票号码"], "00000000000000000003"), encoding="utf-8")
    _sync(app, ticket.parent)
    path, draft = generate(client, url)
    first, second = [v for v in draft["vouchers"] if v["source"].startswith("进项发票")]
    for index, v in enumerate((second, first)):
        saved = client.put(path, json={"revision": draft["revision"], "vouchers": [
            {"month": JUL, "number": v["number"], "approval": "通过"}]})
        assert saved.status_code == 200, saved.text
        body = {"revision": saved.json()["revision"], "month": JUL, "preparer": "合成",
                "format": "generic", "after": {JUL: index}}
        assert client.get(path).json()["months"][0]["exported"] == index
        preview = client.post(path + "/export", json={**body, "dry_run": True}).json()
        assert preview["plan"][0]["numbers"] == [v["number"]], preview
        assert len(preview["duplicates"]) == index
        assert client.post(path + "/export", json={**body, "confirm": True}).json()["exported"] == 1
        draft = client.get(path).json()
    history = json.loads((root / "做账草稿/已导出凭证.json").read_bytes())["vouchers"]
    assert len(history) == len({e["origin"] for e in history.values()}) == 2
    assert {e["number"] for e in history.values()} == {"001", "002"}
    assert draft["months"][0]["exported"] == 2
    again = client.post(path + "/export", json={**body, "dry_run": True}).json()
    assert not again["plan"] and len(again["duplicates"]) == 2


def test_readback_invoice_number_with_wrong_tax_never_becomes_new(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    book = root / "做账草稿/账套读回/序时账_七月.txt"
    book.parent.mkdir(parents=True)
    book.write_text(f"2026-07-31\t记-004\t购入 {PURCHASE['发票号码']}\t22210101\t进项税额\t\t\t129\t\n", encoding="utf-8")
    response = client.post(url, json={**BODY, "booked": [book.name]})
    assert response.status_code == 422 and "同票号" in response.text
    assert not list(book.parent.parent.glob("凭证草稿_*.xlsx"))


@pytest.mark.parametrize("codes", [("140501", "560206"), ("560206", "140501"), ("999999",)])
def test_conflicting_or_disabled_goods_mapping_needs_review(app, client, tmp_path, codes):
    import json

    root, url = build(app, client, tmp_path)
    (root / "凭证/科目映射.json").write_text(json.dumps({"rules": [
        {"match_seller": PURCHASE["销售方"], "match_internal_project": "盘螺", "debit_account_code": code}
        for code in codes]}), encoding="utf-8")
    path, draft = generate(client, url)
    purchase = _purchase(draft)
    assert purchase["lines"][0]["todo"] and any("缺科目" in e for e in purchase["errors"])
    assert any(not line["code"] and line["debit"] == "1000.00" for line in purchase["lines"])
    _save(client, path, draft, status=422, approval="通过")


def test_missing_bank_is_scoped_to_month_in_review_and_export(app, client, tmp_path):
    from openpyxl import load_workbook

    root, url = build(app, client, tmp_path)
    sale = root / "开具发票/合成.xml"
    sale.write_text(sale.read_text(encoding="utf-8").replace("2026-07-02", "2026-08-02"), encoding="utf-8")
    _sync(app, sale.parent)
    path, draft = generate(client, url, to=AUG)
    item = next(v for v in draft["vouchers"] if v["source"].startswith("销项发票"))
    assert "缺银行对账单" in item["errors"][0] and not _purchase(draft)["errors"]
    refused = client.put(path, json={"revision": draft["revision"], "vouchers": [
        {"month": AUG, "number": item["number"], "approval": "通过"}]})
    assert refused.status_code == 422 and "缺银行对账单" in refused.text
    book = root / "做账草稿" / draft["name"]
    wb = load_workbook(book)
    for v in (item, _purchase(draft)):
        wb["凭证审核"].cell(v["lines"][0]["row"], 1).value = "通过"
    wb.save(book)
    body = {"revision": client.get(path).json()["revision"], "preparer": "合成", "format": "generic"}
    preview = client.post(path + "/export", json={**body, "dry_run": True}).json()
    assert [m["month"] for m in preview["plan"]] == [JUL]
    assert "缺银行对账单" in preview["months"][1]["blocked_reason"]
    result = client.post(path + "/export", json={**body, "confirm": True}).json()
    assert result["exported"] == 1 and result["blocked_months"] == [AUG]
    _confirm_empty_bank(client, url, AUG)
    assert client.post(path + "/export", json={**body, "dry_run": True}).json()["plan"][0]["month"] == AUG


def test_explains_readback_and_moved_invoices_and_missing_cost(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    book = root / "做账草稿/账套读回/序时账_七月.txt"
    book.parent.mkdir(parents=True)
    book.write_text(f"2026-07-31\t记-004\t购入 {PURCHASE['发票号码']}\t22210101\t进项税额\t\t\t130\t\n", encoding="utf-8")
    path, draft = generate(client, url, booked=[book.name])
    excluded, = draft["excluded_invoices"]
    assert excluded["number"] == PURCHASE["发票号码"] and "序时账" in excluded["reason"]
    path, draft = generate(client, url)
    assert not draft["excluded_invoices"]
    result = client.post(path + "/rebook", json={"number": PURCHASE["发票号码"], "month": AUG, "revision": 0,
                                                  "draft_revision": draft["revision"], "reason": "次月到票"})
    assert result.status_code == 200, result.text
    moved = client.get(path).json()
    excluded, = moved["excluded_invoices"]
    assert excluded["amount"] == "1130.00" and AUG in excluded["reason"]
    sale = next(v for v in moved["vouchers"] if v["source"].startswith("销项发票"))
    assert "销售成本未完整结转" in sale["lines"][0]["todo"]
    assert sale["lines"][0]["confidence"] == "低"


@pytest.mark.parametrize("key,value", [("invoice_date", "2026-08-01"), ("seller", "另一家合成公司")])
def test_header_identity_cannot_disagree_with_details(key, value):
    from invoice_hub.services.company_voucher_sources import _invoices

    header = {"invoice_number": PURCHASE["发票号码"], "invoice_date": PURCHASE["开票日期"],
              "seller": PURCHASE["销售方"], "buyer": OWN, "amount": PURCHASE["价税合计"],
              "pretax_amount": PURCHASE["金额(除税)"], "tax_amount": PURCHASE["税金"]}
    rows = [{**PURCHASE, "源文件": "合成.xml"}]
    assert len(list(_invoices(rows, [header]))) == 1
    with pytest.raises(ValueError, match="开票月或购销方"):
        list(_invoices(rows, [{**header, key: value}]))


def test_identical_mapping_and_learned_code_keep_source_valid(app, client, tmp_path):
    import json

    root, url = build(app, client, tmp_path)
    rule = {"match_seller": PURCHASE["销售方"], "match_internal_project": "盘螺", "debit_account_code": "140501"}
    (root / "凭证/科目映射.json").write_text(json.dumps({"rules": [rule, rule]}), encoding="utf-8")
    path, draft = generate(client, url)
    approved = _save(client, path, draft, approval="通过")
    result = client.post(path + "/export", json={"revision": approved["revision"], "month": JUL,
        "preparer": "合成", "format": "generic", "confirm": True}).json()
    assert result["exported"] == 1
    loaded = client.get(path).json()
    assert not loaded["source_error"] and _purchase(loaded)["review"]["exported"]["number"] == "001"


def _voucher_settings(root, **settings):
    import json

    path = root / "做账草稿/申报数据.json"
    path.parent.mkdir(exist_ok=True)
    data = json.loads(path.read_bytes()) if path.exists() else {"月度增值税": {}, "季度税费": {}}
    path.write_text(json.dumps({**data, **settings}, ensure_ascii=False), encoding="utf-8")


def _credit(app, root, invoice, number, qty, net, tax, month=JUL):
    folder = root / ("成本发票" if invoice == PURCHASE else "开具发票")
    (folder / f"{number}.xml").write_text(_xml_invoice(number, invoice["销售方"], invoice["购买方"],
        [("10", f"-{qty}", f"-{net}", f"-{tax}", "三级抗震盘螺")]).replace("2026-06-30", f"{month}-05"), encoding="utf-8")
    _sync(app, folder)


def test_credit_partial_and_excess(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    original, red, second = PURCHASE["发票号码"], "29999999999999999998", "29999999999999999997"
    _credit(app, root, PURCHASE, red, 2, 200, 26)
    _voucher_settings(root, 红字原票={red: original})
    path, draft = generate(client, url)
    credit = next(v for v in draft["vouchers"] if v["source"].endswith(red))
    assert [doc["number"] for doc in credit["evidence"]][:2] == [red, original]
    assert credit["debit_total"] == "226.00" and credit["lines"][0]["confidence"] == "低"
    assert any(line["credit"] == "200.00" and line["code"] == "140501" for line in credit["lines"])
    assert any(line["debit"] == "226.00" and line["code"] == "220201" for line in credit["lines"])

    def approve(v):
        return {"month": JUL, "number": v["number"], "approval": "通过"}

    saved = client.put(path, json={"revision": draft["revision"], "vouchers": [approve(credit)]})
    assert saved.status_code == 200, saved.text
    preview = {"revision": saved.json()["revision"], "dry_run": True, "preparer": "合成", "format": "generic"}
    result = client.post(path + "/export", json=preview)
    assert not result.json()["plan"] and "蓝票" in result.text
    approved = client.put(path, json={"revision": preview["revision"], "vouchers": [approve(_purchase(draft))]})
    body = {**preview, "revision": approved.json()["revision"]}
    assert client.post(path + "/export", json=body).json()["plan"][0]["count"] == 2
    assert client.post(path + "/export", json={**body, "dry_run": False, "confirm": True}).json()["exported"] == 2
    assert not client.post(path + "/export", json=body).json()["plan"]
    _credit(app, root, PURCHASE, second, 9, 900, 117)
    _voucher_settings(root, 红字原票={red: original, second: original})
    assert "超出" in client.post(url, json=BODY).text


def test_sale_return_uses_original_cost(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    red = "28888888888888888888"
    _credit(app, root, SALE, red, 2, 320, 41.60, AUG)
    _voucher_settings(root, 红字原票={red: SALE["发票号码"]})
    _confirm_empty_bank(client, url, AUG)
    _, d = generate(client, url, to=AUG)
    v = next(v for v in d["vouchers"] if v["source"] == "销售退回成本")
    assert v["month"] == AUG and v["debit_total"] == "200.00"
    assert any(line["code"] == "140501" and line["debit"] == "200.00" for line in v["lines"])
    assert {SALE["发票号码"], red} <= {doc.get("number") for doc in v["evidence"]}


def test_prior_pending_input_readback_once(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    _confirm_empty_bank(client, url, AUG)
    number = PURCHASE["发票号码"]
    write_list(root / "进项抵扣/合成清单.xlsx", [row(number, 1000, 130, date="2026-07-02")], period="202608")
    book = root / "做账草稿/账套读回/序时账_2026-07.txt"
    book.parent.mkdir(parents=True, exist_ok=True)
    book.write_text(f"2026-07-31\t记-001\t购入 {number}\t222105\t待认证进项税额\t\t\t130\t\n", encoding="utf-8")
    args = {"from": AUG, "to": AUG, "booked": [book.name]}
    _, draft = generate(client, url, **args)
    assert not any(v["source"].startswith("进项发票") for v in draft["vouchers"])
    transfer, = [v for v in draft["vouchers"] if v["source"] == "待认证进项转出"]
    assert transfer["debit_total"] == "130.00"
    assert any(e["kind"] == "序时账" and e["number"] == "记-001" for e in transfer["evidence"])
    book.write_text(book.read_text(encoding="utf-8").replace("222105", "22210101"), encoding="utf-8")
    assert "待认证" in client.post(url, json={**BODY, **args}).text


def test_full_credit_and_changed_link_prevents_export(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    red = "27777777777777777777"
    _credit(app, root, SALE, red, 5, 800, 104)
    _voucher_settings(root, 红字原票={red: SALE["发票号码"]})
    path, draft = generate(client, url)
    sales = [v for v in draft["vouchers"] if v["source"].startswith("销项发票")]
    assert len(sales) == 2
    assert not any(v["source"] == "月末结转" for v in draft["vouchers"])
    assert {v["credit_total"] for v in sales} == {"904.00"}
    saved = client.put(path, json={"revision": draft["revision"], "vouchers": [
        {"month": JUL, "number": v["number"], "approval": "通过"} for v in sales]})
    assert saved.status_code == 200, saved.text
    _voucher_settings(root, 红字原票={red: PURCHASE["发票号码"]})
    res = client.post(path + "/export", json={"confirm": True, "revision": saved.json()["revision"], "preparer": "合成"})
    assert res.status_code == 409 and "蓝票" in res.text
    assert not (root / "做账草稿/已导出凭证.json").exists()


def test_multi_account_month_gap_and_receipt_trace(app, client, tmp_path):
    import json

    from tests.test_bank_workpaper import (
        OWN_ACCOUNT,
        ROWS_JULY,
        statement_text,
        write_statement_pdf,
    )

    root, url = build(app, client, tmp_path)
    path = root / "凭证/科目表.json"
    chart = json.loads(path.read_bytes())
    chart["accounts"].append({"code": "100202", "name": "第二户"})
    path.write_text(json.dumps(chart), encoding="utf-8")
    other = "000011112222"
    write_statement_pdf(root / "银行流水/对账单/第二户.pdf",
                        statement_text([ROWS_JULY[1]], opening="110,000.00").replace(OWN_ACCOUNT, other))
    august_fee = list(ROWS_JULY[1])
    august_fee[1], august_fee[7] = "260802", "78,868.00"
    write_statement_pdf(root / "银行流水/对账单/8月.pdf",
                        statement_text([august_fee], start="20260801", end="20260831", opening="78,884.00"))
    _voucher_settings(root, 银行科目={OWN_ACCOUNT: "100201", other: "100202"})
    path, draft = generate(client, url, to=AUG)
    fees = [v for v in draft["vouchers"] if v["source"] == "银行流水汇总"]
    assert len(fees) == 3
    assert all(not v["errors"] for v in fees if v["month"] == JUL)
    assert "部分账户缺" in str(next(v for v in fees if v["month"] == AUG)["errors"])
    taxes = [e for v in draft["vouchers"] for e in v["evidence"] if e["kind"] == "缴款明细"]
    assert len(taxes) == 4 and {e["note"] for e in taxes} == {"增值税", "城市维护建设税", "教育费附加", "地方教育附加"}
    _voucher_settings(root, 银行科目={OWN_ACCOUNT: "100201", other: "100201"})
    assert "银行科目" in client.get(path).json()["source_error"]


def test_previously_exported_fee_not_reissued_for_new_account(app, client, tmp_path):
    import json

    from tests.test_bank_workpaper import (
        OWN_ACCOUNT,
        ROWS_JULY,
        statement_text,
        write_statement_pdf,
    )

    from invoice_hub.services.company_voucher_sources import _digest

    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    fee = next(v for v in draft["vouchers"] if v["source"] == "银行流水汇总")
    updated = client.put(path, json={"revision": draft["revision"], "vouchers": [
        {"month": JUL, "number": fee["number"], "approval": "通过"}]})
    body = {"preparer": "合成", "format": "generic", "month": JUL}
    assert client.post(path + "/export", json={**body, "revision": updated.json()["revision"],
                                               "confirm": True}).json()["exported"] == 1
    # 还原只有月份、没有账号的旧版手续费导出身份。
    history = root / "做账草稿/已导出凭证.json"
    data = json.loads(history.read_bytes())
    entry, = data["vouchers"].values()
    entry["origin"] = _digest(url.split("/")[-2], 6, (JUL, "银行流水汇总"))
    history.write_text(json.dumps(data), encoding="utf-8")
    chart = root / "凭证/科目表.json"
    settings = json.loads(chart.read_bytes())
    settings["accounts"].append({"code": "100202", "name": "新户"})
    chart.write_text(json.dumps(settings), encoding="utf-8")
    other = "000000001234"
    write_statement_pdf(root / "银行流水/对账单/新户.pdf",
                        statement_text([ROWS_JULY[1]], opening="110,000.00").replace(OWN_ACCOUNT, other))
    _voucher_settings(root, 银行科目={OWN_ACCOUNT: "100201", other: "100202"})
    _, result = generate(client, url)
    fees = {v["lines"][-1]["code"]: v for v in result["vouchers"] if v["source"] == "银行流水汇总"}
    assert fees["100201"]["review"]["exported"]["changed"]
    assert not fees["100202"]["review"].get("exported")


def _repeat_purchases(app, root, count=3):
    ticket = root / "成本发票/合成.xml"
    for n in range(count-1):
        ticket.with_name(f"采购{n}.xml").write_text(ticket.read_text(encoding="utf-8").replace(PURCHASE["发票号码"], f"{n+30:020}"), encoding="utf-8")
    _sync(app, ticket.parent)


def _purchase_rows(draft):
    return [v for v in draft["vouchers"] if v["source"].startswith("进项发票")]


def _review_account(client, path, draft, index, code):
    v = _purchase_rows(draft)[index]
    line = v["lines"][-1]
    change = {"month": JUL, "number": v["number"], "approval": "通过", "note": "核对合同约定的结算方式",
              "lines": [{"row": line["row"], "code": code, "supplier": ""}]}
    response = client.put(path, json={"revision": draft["revision"], "vouchers": [change]})
    assert response.status_code == 200, response.text
    return response.json()


def _export_accounts(client, path, draft, *, dry=False):
    result = client.post(path + "/export", json={"revision": draft["revision"], "month": JUL, "format": "generic",
                                                  "preparer": "合成", "dry_run": dry, "confirm": not dry})
    assert result.status_code == 200, result.text
    return result.json()


def test_manual_account_advice_only_after_export(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    _repeat_purchases(app, root)
    path, draft = generate(client, url)
    original = _purchase(draft)["lines"][-1]["code"]
    reviewed = _review_account(client, path, draft, 0, "1123")
    folder = root / "做账草稿"
    _export_accounts(client, path, reviewed, dry=True)
    assert not (folder / "已导出凭证.json").exists() and not (folder / "做账习惯.json").exists()
    assert not _purchase_rows(client.get(path).json())[1]["lines"][-1].get("advice")
    assert _export_accounts(client, path, reviewed)["learned"] == 1
    assert not (folder / "做账习惯.json").exists()
    after = client.get(path).json()
    assert not after["source_error"] and _export_accounts(client, path, after)["learned"] == 0
    first, next_v, _ = _purchase_rows(after)
    assert not first["review"]["exported"]["changed"]
    line = next_v["lines"][-1]
    assert not next_v["approval"] and line["code"] == original and line["supplier"] == PURCHASE["销售方"]
    suggestion = line["advice"]
    assert suggestion["status"] == "suggested" and suggestion["options"][0]["code"] == "1123"
    assert suggestion["options"][0]["count"] == 1 and suggestion["options"][0]["month"] == JUL
    assert suggestion["options"][0]["note"] == "核对合同约定的结算方式"
    assert "inv-ap:" not in str(suggestion)
    _, regenerated = generate(client, url)
    assert _purchase_rows(regenerated)[1]["lines"][-1]["advice"] == suggestion
    assert not _purchase_rows(regenerated)[1]["approval"]


def test_conflicting_account_choices_keep_all_examples(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    _repeat_purchases(app, root, 4)
    path, draft = generate(client, url)
    for n, code in enumerate(("1123", "224101", "1123")):
        draft = _review_account(client, path, draft, n, code)
    assert _export_accounts(client, path, draft)["learned"] == 3
    last = _purchase_rows(client.get(path).json())[-1]
    advice = last["lines"][-1]["advice"]
    assert advice["status"] == "conflict"
    assert {item["code"]: item["count"] for item in advice["options"]} == {"1123": 2, "224101": 1}
    assert last["lines"][-1]["code"] == "220201" and not last["approval"]
    assert not (root / "凭证/科目映射.json").exists()


def test_partial_history_never_turns_a_conflict_into_a_suggestion(app, client, tmp_path):
    import json

    root, url = build(app, client, tmp_path)
    _repeat_purchases(app, root)
    path, draft = generate(client, url)
    for n, code in enumerate(("1123", "224101")):
        draft = _review_account(client, path, draft, n, code)
    assert _export_accounts(client, path, draft)["learned"] == 2
    history = root / "做账草稿/已导出凭证.json"
    data = json.loads(history.read_bytes())
    entry = next(iter(data["vouchers"].values()))
    entry["review_file"] = "../" + entry["review_file"]
    history.write_text(json.dumps(data), encoding="utf-8")
    third = _purchase_rows(client.get(path).json())[-1]
    advice = third["lines"][-1]["advice"]
    assert advice["status"] == "conflict" and len(advice["options"]) == 1
    assert "未能核对" in advice["reason"] and not third["approval"]


def test_default_and_summary_only_do_not_teach(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    edited = _save(client, path, draft, approval="通过", lines=[{"row": _purchase(draft)["lines"][0]["row"], "summary": "只改摘要"}])
    result = _export_accounts(client, path, edited)
    assert result["exported"] == 1 and result["learned"] == 0
    assert not (root / "做账草稿/做账习惯.json").exists()


def test_account_advice_previous_month_respects_correction(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    ticket = root / "成本发票/合成.xml"
    ticket.with_name("次月.xml").write_text(ticket.read_text(encoding="utf-8").replace(
        PURCHASE["发票号码"], "00000000000000000003").replace("2026-07-02", "2026-08-02"), encoding="utf-8")
    _sync(app, ticket.parent)
    _confirm_empty_bank(client, url, AUG)
    path, draft = generate(client, url)
    saved = _review_account(client, path, draft, 0, "1123")
    assert _export_accounts(client, path, saved)["learned"] == 1
    later, august = generate(client, url, **{"from": AUG, "to": AUG})
    advice = _purchase(august)["lines"][-1]["advice"]
    assert advice["options"][0]["month"] == JUL
    original = root / "做账草稿" / saved["name"]
    backup = original.rename(original.with_suffix(".bak"))
    missing = _purchase(client.get(later).json())["lines"][-1]["advice"]
    assert missing["status"] == "conflict" and missing["options"] == []
    backup.rename(original)
    _save(client, path, saved, action="correct", note="原预付处理待确认")
    refreshed = client.get(later).json()
    assert not refreshed["source_error"] and not _purchase(refreshed)["lines"][-1].get("advice")


def test_account_advice_rejects_disabled_candidate_and_unrelated_party(app, client, tmp_path):
    import json

    root, url = build(app, client, tmp_path)
    _repeat_purchases(app, root)
    other = root / "成本发票/采购1.xml"
    other.write_text(other.read_text(encoding="utf-8").replace(PURCHASE["销售方"], "另一家合成供应商"), encoding="utf-8")
    _sync(app, other.parent)
    path, draft = generate(client, url)
    saved = _review_account(client, path, draft, 0, "1123")
    _export_accounts(client, path, saved)
    chart = root / "凭证/科目表.json"
    data = json.loads(chart.read_bytes())
    next(row for row in data["accounts"] if row["code"] == "1123")["enabled"] = False
    chart.write_text(json.dumps(data), encoding="utf-8")
    refreshed = client.get(path).json()
    second, third = _purchase_rows(refreshed)[1:]
    assert second["lines"][-1]["advice"]["status"] == "conflict"
    assert not third["lines"][-1].get("advice")
    assert not second["approval"] and second["lines"][-1]["code"] == "220201"


def test_account_advice_does_not_override_goods_mapping(app, client, tmp_path):
    import json

    root, url = build(app, client, tmp_path)
    _repeat_purchases(app, root)
    mapping = root / "凭证/科目映射.json"
    mapping.write_text(json.dumps({"rules": [{"match_seller": PURCHASE["销售方"], "match_internal_project": "盘螺",
                                              "debit_account_code": "140501"}]}), encoding="utf-8")
    original = mapping.read_bytes()
    path, draft = generate(client, url)
    saved = _save(client, path, draft, approval="通过", lines=[{"row": _purchase(draft)["lines"][0]["row"], "code":"560206"}])
    assert _export_accounts(client, path, saved)["learned"] == 1
    refreshed = client.get(path).json()
    line = _purchase_rows(refreshed)[1]["lines"][0]
    assert line["code"] == "140501" and line["advice"]["status"] == "conflict"
    assert mapping.read_bytes() == original and not refreshed["source_error"]


def test_account_advice_reset_discards_manual_evidence(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    _repeat_purchases(app, root)
    path, draft = generate(client, url)
    saved = _review_account(client, path, draft, 0, "1123")
    reset = _save(client, path, saved, action="reset")
    approved = _save(client, path, reset, approval="通过")
    assert _export_accounts(client, path, approved)["learned"] == 0
    assert not _purchase_rows(client.get(path).json())[1]["lines"][-1].get("advice")


def _close(client, url, month=JUL, name="", status=200):
    response = client.get(url.removesuffix("/voucher-drafts") + "/month-review/closing",
                          params={"month": month, "draft": name})
    assert response.status_code == status, response.text
    return response.json()


def test_month_close_uses_saved_state_and_only_reads(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    assert "no_draft" in {i["code"] for i in _close(client, url)["items"]}
    path, draft = generate(client, url)
    flagged = _save(client, path, draft, action="flag", category="原始资料", note="查合同")
    files = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    check = _close(client, url, name=draft["name"])
    assert check["revision"] == flagged["revision"] and check["month"] == JUL
    assert check["voucher_count"] == len(draft["vouchers"])
    assert check["counts"]["missing"] and sum(check["counts"].values()) == len(check["items"])
    number = _purchase(draft)["number"]
    item, = [i for i in check["items"] if i.get("number") == number]
    assert item["code"] == "flag" and "查合同" in item["detail"]
    assert files == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    _save(client, path, flagged, action="resolve", note="合同已核对")
    refreshed = _close(client, url)
    assert refreshed["revision"] != check["revision"]
    assert any(i["code"] == "pending" and i["number"] == number for i in refreshed["items"])
    assert not any(i["code"] == "flag" for i in refreshed["items"])


def test_month_close_correction_and_export_evidence(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    approved = _save(client, path, draft, approval="通过")
    result = _export_accounts(client, path, approved)
    original = root / "做账草稿" / result["files"][0]
    saved = client.get(path).json()
    opened = _save(client, path, saved, action="correct", note="需核对原导出")
    report = _close(client, url)
    assert report["counts"]["correction"] == 1
    assert any(i["code"] == "correcting" and "需核对原导出" in i["detail"] for i in report["items"])
    _save(client, path, opened, action="finish", note="原导出已核对")
    finished = _close(client, url)
    assert finished["counts"]["correction"] == 0 and finished["closed_corrections"] == 1
    original.rename(original.with_suffix(".bak"))
    assert "export_missing" in {i["code"] for i in _close(client, url)["items"]}


def test_month_close_month_and_table_isolation(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    first, draft = generate(client, url)
    _save(client, first, draft, action="flag", category="其他", note="只在第一份表")
    _, longer = generate(client, url, to=AUG)
    ambiguous = _close(client, url)
    assert not ambiguous["draft"] and "choose_draft" in {i["code"] for i in ambiguous["items"]}
    july = _close(client, url, name=longer["name"])
    assert not any(i["code"] == "flag" for i in july["items"])
    assert any(i["code"] == "versions" for i in july["items"])
    assert not any(i["code"] == "bank_gap" for i in july["items"])
    august = _close(client, url, AUG, longer["name"])
    assert "bank_gap" in {i["code"] for i in august["items"]}
    assert "只在第一份表" not in str(august)
    _confirm_empty_bank(client, url, AUG)
    assert "bank_gap" not in {i["code"] for i in _close(client, url, AUG, longer["name"])["items"]}
    _close(client, url, "2026-13", status=422)
    _close(client, url, name="../" + draft["name"], status=422)


def test_month_close_missing_ticket_and_source_change(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    _, draft = generate(client, url)
    missing = "00000000000000000088"
    write_list(root / "进项抵扣/合成清单.xlsx", [row(missing, 1000, 130, date="2026-07-02")], period="202607")
    items = _close(client, url)["items"]
    assert any(i["code"] == "ticket" and i["keyword"] == missing and i["kind"] == "deduction" for i in items)
    assert not any(i["code"] == "ticket" for i in _close(client, url, AUG)["items"])
    sale = root / "开具发票/合成.xml"
    sale.write_text(sale.read_text(encoding="utf-8").replace("<Quantity>5<", "<Quantity>7<"), encoding="utf-8")
    assert "stale" in {i["code"] for i in _close(client, url)["items"]}
    (root / "做账草稿" / draft["name"]).write_bytes(b"damaged")
    broken = _close(client, url, name=draft["name"])
    assert "unreadable" in {i["code"] for i in broken["items"]} and not broken["revision"]


def test_month_close_does_not_hide_correction_in_other_current_book(app, client, tmp_path):
    _, url = build(app, client, tmp_path)
    path, draft = generate(client, url)
    _, longer = generate(client, url, to=AUG)
    approved = _save(client, path, draft, approval="通过")
    _export_accounts(client, path, approved)
    opened = _save(client, path, client.get(path).json(), action="correct", note="需核对采购数量")
    other = _close(client, url, name=longer["name"])
    notice, = [i for i in other["items"] if i["code"] == "other_correction"]
    assert notice["related"] == draft["name"] and not notice["number"]
    assert other["voucher_count"] == sum(v["month"] == JUL for v in longer["vouchers"])
    _save(client, path, opened, action="finish", note="处理完成")
    assert not any(i["code"] == "other_correction" for i in _close(client, url, name=longer["name"])["items"])


def test_month_close_receipts_and_vat_are_month_specific(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    (root / "银行流水/回单/7月回单.pdf").rename(tmp_path / "已移走.pdf")
    _voucher_settings(root, 月度增值税={JUL: {"状态": "已申报", "应纳增值税": "999.00"}})
    _, draft = generate(client, url)
    july = _close(client, url)
    receipts = [item["detail"] for item in july["items"] if item["code"] == "receipt"]
    assert receipts and len(receipts) == len(set(receipts))
    assert any(i["code"] == "vat" and draft["month_checks"][JUL]["vat"] in i["detail"] for i in july["items"])
    assert not any(i["code"] in ("receipt", "vat") for i in _close(client, url, AUG)["items"])


def test_month_close_rejects_concurrent_workbook_change(app, client, tmp_path, monkeypatch):
    from invoice_hub.services import company_month_close

    root, url = build(app, client, tmp_path)
    _, draft = generate(client, url)
    original = company_month_close._vouchers

    def concurrent(*args):
        original(*args)
        with (root / "做账草稿" / draft["name"]).open("ab") as stream:
            stream.write(b"changed")

    monkeypatch.setattr(company_month_close, "_vouchers", concurrent)
    assert _close(client, url, status=409)["error"]["code"] == "MONTH_REVIEW_CHANGED"
