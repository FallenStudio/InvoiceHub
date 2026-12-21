# ruff: noqa: F811
"""Workspace vouchers, real projections, isolated local business data."""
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
            [("10", qty, net, tax, "三级抗震盘螺")]).replace("2026-06-30", "2026-07-02"))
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
    source.write_text(source.read_text().replace("<Quantity>10<", "<Quantity>5<"))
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


def test_no_bank_requires_current_confirmation(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    (root / "银行流水").rename(tmp_path / "隔离流水")
    (root / "银行流水").mkdir()
    assert client.post(url, json=BODY).status_code == 422
    review = url.removesuffix("/voucher-drafts") + "/month-review"
    state = client.get(review).json()
    result = client.put(review, json={"revision": state["revision"], "scope": state["scope"], "confirm": True,
        "action": "empty", "kind": "bank", "month": JUL, "enabled": True, "identity": state["sources"]["bank"]["identity"]})
    assert result.status_code == 200, result.text
    _, draft = generate(client, url)
    assert any(v["source"].startswith("销项") for v in draft["vouchers"])


def test_export_selected_period_and_correction(app, client, tmp_path):
    from invoice_hub.bank.export_profiles import read_generic_entries

    root, url = build(app, client, tmp_path)
    sale = root / "开具发票/合成.xml"
    sale.write_text(sale.read_text().replace("2026-07-02", "2026-08-02"))
    _sync(app, sale.parent)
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
    source.write_text(source.read_text().replace("<Quantity>10<", "<Quantity>5<"))
    _sync(app, source.parent)
    _, changed = generate(client, url, to=AUG)
    assert _purchase(changed)["review"]["exported"]["changed"]
    assert "另行办理更正" in client.post(path + "/export", json=approve(changed)).text


def test_readback_never_consumes_another_month_tax(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    book = root / "做账草稿/账套读回/序时账_2026-07.txt"
    book.parent.mkdir(parents=True, exist_ok=True)
    book.write_text("2026-06-30\t记-004\t另一笔购入\t22210101\t进项税额\t\t\t130\t\n"
                    "2026-07-31\t记-001\t手续费\t6603\t财务费用\t\t\t10\t\n")
    _, d = generate(client, url, booked=[book.name])
    assert any(v["source"].startswith("进项发票") for v in d["vouchers"])
    book.write_text(book.read_text().replace("2026-06-30", "2026-07-30"))
    assert "同税额候选" in client.post(url, json={**BODY, "booked": [book.name]}).text


def test_missing_opening_and_red_credit(app, client, tmp_path):
    root, url = build(app, client, tmp_path)
    _, d = generate(client, url, **{"from": AUG, "to": AUG})
    assert not any(v["source"] == "库存更正" for v in d["vouchers"])
    credit = root / "成本发票/冲销.xml"
    credit.write_text(_xml_invoice("29999999999999999999", PURCHASE["销售方"], OWN,
        [("10", "-10", "-1000", "-130", "三级抗震盘螺")]).replace("2026-06-30", "2026-07-02"))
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
    source.write_text(source.read_text().replace("<Quantity>10<", "<Quantity>5<"))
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
    source.write_text(source.read_text().replace("<Quantity>10<", "<Quantity>5<"))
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
    source.write_text(source.read_text().replace("<Quantity>10<", "<Quantity>5<"))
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
    log.write_text(json.dumps(legacy))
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
