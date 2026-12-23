"""只读汇总当月异常。只用本公司已保存的资料和所选现行表，不产生结账结论。"""
from __future__ import annotations

import re
from decimal import Decimal

from invoice_hub.bank import jierui
from invoice_hub.services import company_month_review as monthly
from invoice_hub.services import company_vouchers as drafts
from invoice_hub.services.company_registry import CompanyRegistryError

LABELS = {"input": "进项发票", "output": "销项发票", "bank": "银行流水", "receipt": "银行回单",
          "deduction": "抵扣清单", "payroll": "社保", "expense": "费用报销"}
PERIOD = re.compile(r"凭证草稿_(\d{4}-\d{2})_(\d{4}-\d{2})\.xlsx")


def _coverage(overview, month, add):
    for kind, label in LABELS.items():
        source = overview["sources"][kind]
        mark = overview["empty"].get(f"{kind}/{month}")
        seen = month in source.get("months", [])
        if mark:
            if seen or source["reason"] or source.get("identity") != mark:
                add("difference", "mark", label + "无发生待复核", source["reason"] or "资料或目录已变化，请核实后撤回原确认。", kind)
        elif source["reason"]:
            add("missing", "unavailable", label + "待核对", source["reason"], kind)
        elif not seen and kind != "receipt":
            add("missing", "unconfirmed", label + "未见记录", "请补齐资料，确无发生时可到月度核对确认。", kind)


def _settlements(views, cid, month, sources, add):
    flows, receipts, linked = {}, {}, set()
    complete = True
    if not sources["bank"].get("identity"):
        return
    for kind in ("input", "output"):
        if not sources[kind].get("identity"):
            continue
        try:
            book = views.compare(cid, monthly.ROLES[kind], monthly.ROLES["bank"])
        except (CompanyRegistryError, OSError, ValueError):
            complete = False
            add("missing", "settlement", LABELS[kind] + "往来未能核对", "请核对发票和银行流水目录。", kind)
            continue
        if "records" not in book or any(w["code"] == "receipts_unavailable" for w in book.get("warnings", [])):
            complete = False
        for check in book.get("checks", []):
            if not check["ok"] and check["code"] != "statement_checks":
                add("difference", "balance", book["side_label"] + "全期勾稽异常", check["message"], "bank")
        for row in book.get("stale_allocations", []):
            if row["date"][:7] == month:
                add("difference", "allocation", book["side_label"] + "分摊已暂停",
                    f'{row["date"]} · {row["amount"]} 元，请核对来源后处理失效分摊。', "bank")
        candidates = [r for party in book.get("parties", []) for r in party["unallocated"] if r.get("combination_candidates")]
        for row in candidates + book.get("ambiguous_flows", []):
            if row["month"] == month and row["primary"]:
                add("difference", "ambiguous", "往来单位或发票组合不唯一",
                    f'{row["date"]} · {row["counterparty"]} · {row["amount"]} 元', "bank", row["counterparty"])
        for row in book.get("excluded_invoices", []):
            if row["month"] == month:
                add("difference", "excluded", LABELS[kind] + "无法参与往来核对",
                    row["invoice_number"] + " · 请核对日期、金额和往来单位。", kind, row["invoice_number"])
        # 应收和应付两侧都列出银行流水，用同一次核对中的流水标识合并，不能将反向金额重复计数。
        for row in book.get("records", {}).get("b", []):
            if row["invoice_date"][:7] == month:
                flows.setdefault(row["id"], row)
        for row in book.get("receipts", []):
            receipts[row["id"]] = row
            linked.update(row["detail"]["record_ids"]["b"])
    if not complete:
        add("missing", "receipt_read", "回单匹配未完成", "请检查银行资料后重新核验。", "receipt")
        return
    for key, row in flows.items():
        if key not in linked:
            add("missing", "receipt", "流水待查回单",
                f'{row["invoice_date"]} · {row["counterpart"]} · {abs(Decimal(row["amount"]))} 元',
                "receipt", row["counterpart"])
    for row in receipts.values():
        if row["invoice_date"][:7] == month and not row["detail"]["record_ids"]["b"]:
            add("difference", "orphan", "回单未匹配流水", f'{row["source_file"]} · {row["counterpart"]}', "receipt")


def _deduction(views, cid, month, add):
    book = views.compare(cid, monthly.ROLES["input"], monthly.ROLES["deduction"])
    if month not in book.get("list_periods", []):
        add("missing", "list", "未读到当月逐票抵扣清单", "统计表不能代替逐票清单，请检查所属期。", "deduction")
    for row in book.get("list_only", []):
        if row["period"] == month:
            number = row["invoice_number"]
            add("missing", "ticket", "抵扣清单待查原票", number, "deduction", number)
    for row in book.get("matched", []):
        if row["period"] == month and (not row["tax_ok"] or row["timing"] in ("unknown", "after_period")):
            number = row["invoice_number"]
            add("difference", "deduction", "抵扣税额或开票期待核对", number, "deduction", number)
    for row in book.get("duplicates", []):
        if month in row["periods"]:
            number = row["invoice_number"]
            add("difference", "duplicate", "同一发票重复勾选", number, "deduction", number)


def _vouchers(report, draft, versions, add):
    month = report["month"]
    checks = draft["month_checks"].get(month)
    if draft["source_error"]:
        add("difference", "stale", "审核表来源待复核", draft["source_error"])
    elif not checks:
        add("missing", "unbound", "缺少本月制单依据", "请核实审核表所属期，旧表请按原始资料重新生成。")
    for field in ("books_error", "periods_error"):
        if draft[field]:
            add("difference", field, "制单资料待核对", draft[field])
    if checks:
        if checks["bank"]:
            add("difference", "bank_gap", "银行月度核对未通过", checks["bank"], "bank")
        if Decimal(checks["vat"]):
            add("difference", "vat", "申报与发票存在差异", f'申报应纳减发票测算为 {checks["vat"]} 元，请核对原表。', "deduction")
        for detail in checks["stock"]:
            add("difference", "stock", "销售成本待核对", detail, "input")
        for detail in checks["unmatched"]:
            add("difference", "bank_record", "流水与凭证未对应", detail, "bank")
    for v in draft["vouchers"]:
        if v["month"] != month:
            continue
        report["voucher_count"] += 1
        review, number = v["review"], v["number"]
        exported = review.get("exported")
        fields = versions.get(f"{month}#{number}")
        if fields:
            add("difference", "versions", "跨表差异", "、".join(fields), number=number)
        if exported and not exported["available"]:
            add("missing", "export_missing", "原导出文件未找到", exported["file"] or "请核对原导出记录。", number=number)
        if review["correction"] == "closed":
            report["closed_corrections"] += 1
            continue
        if review["correction"] == "open":
            add("correction", "correcting", "更正中", review["reason"], number=number)
            continue
        if exported and exported["changed"]:
            add("correction", "changed", "导出后内容变化", "请对照原导出文件，核实是否需要登记更正。", number=number)
            continue
        # 全表和当月共有的错误只提示一次，逐张保留独立校验与人工问题。
        errors = [e for e in v["errors"] if e and e not in (draft["books_error"], draft["source_error"],
                                                           (checks or {}).get("bank"))]
        if errors:
            add("difference", "invalid", "分录待核对", " · ".join([v["source"], *errors]), number=number)
        if review["flag"]:
            add("difference", "flag", review["flag"], review["reason"], number=number)
        elif not exported and not errors:
            if v["approval"] == jierui.APPROVE:
                add("review", "approved", "已通过，待导出", v["source"], number=number)
            elif not v["approval"]:
                reasons = [*v["warnings"], *(line["todo"] for line in v["lines"] if line["todo"])]
                conflict = any(line.get("advice", {}).get("status") == "conflict" for line in v["lines"])
                add("difference" if conflict else "review", "account" if conflict else "pending",
                    "科目分歧" if conflict else "待复核" if review["modified"] else "待审核",
                    " · ".join(dict.fromkeys([v["source"], *reasons])), number=number)


def _covers(item, month):
    dates = PERIOD.fullmatch(item["name"])
    return any(m["month"] == month for m in item["months"]) or bool(dates and dates[1] <= month <= dates[2])


def _check(views, cid, month, name):
    if not monthly.MONTH.fullmatch(month) or (name and not drafts.DRAFT_NAME.fullmatch(name)):
        raise monthly._invalid("请选择有效月份和本公司的审核表。")
    _, root, _, _, scope = monthly._context(views, cid)
    overview = monthly.overview(views, cid)
    if name and name not in overview["drafts"]:
        raise monthly._invalid("审核表不在本公司当前列表，请重新选择。")
    files = drafts.list_drafts(root)
    history = root / drafts.DRAFT_DIR / jierui.EXPORTED_FILE

    def stamp():
        try:
            info = history.lstat()
        except FileNotFoundError:
            return None
        return info.st_ino, info.st_size, info.st_mtime_ns

    before = stamp()
    index = drafts.draft_index(root)
    choices = [item for item in index["drafts"] if _covers(item, month)]
    if not name and len(choices) == 1:
        name = choices[0]["name"]
    report = {"company_id": cid, "month": month, "draft": name, "revision": "", "drafts": overview["drafts"],
              "voucher_count": 0, "closed_corrections": 0, "items": [],
              "counts": {"missing": 0, "difference": 0, "correction": 0, "review": 0}}

    def add(group, code, title, detail, kind="", keyword="", *, number="", related=""):
        report["items"].append(dict(group=group, code=code, title=title, detail=detail, kind=kind,
                                    keyword=keyword, number=number, related=related))
        report["counts"][group] += 1

    if month > overview["today"]:
        add("difference", "future", "所选月份尚未开始", "未来月份只能预查，不能据此确认无发生。")
    _coverage(overview, month, add)
    _settlements(views, cid, month, overview["sources"], add)
    if month in overview["sources"]["deduction"].get("months", []):
        try:
            _deduction(views, cid, month, add)
        except (CompanyRegistryError, ValueError, OSError):
            add("missing", "list", "抵扣清单未能核对", "请检查原始资料。", "deduction")
    if month in overview["sources"]["payroll"].get("months", []):
        try:
            if month not in views.payroll(cid, ocr_reader=None)["confirmed"]:
                add("review", "social", "社保待确认", "请核对单位及个人部分。", "payroll")
        except (CompanyRegistryError, ValueError, OSError):
            add("missing", "social", "社保资料未能核对", "请检查原始资料。", "payroll")
    broken = {err["name"] for err in index["index_errors"]}
    for item in index["drafts"]:
        if item["name"] != name:
            for number in item.get("open_corrections", {}).get(month, []):
                add("correction", "other_correction", "其他审核表有未办结更正",
                    f'{item["name"]} · 记-{number}', related=item["name"])
        if item["name"] in broken and (item["name"] == name or _covers(item, month) or not PERIOD.fullmatch(item["name"])):
            add("missing", "unreadable", "审核表无法核对", item["name"] + " · 请检查文件或备份。")
    if not name:
        if choices:
            add("review", "choose_draft", "多份审核表覆盖本月", "请指定一份审核表，避免同一业务重复统计。")
        else:
            add("missing", "no_draft", "未找到本月审核表", "请核实是否需要生成草稿或选择其他审核表。")
    elif name not in broken:
        current = next((item for item in index["drafts"] if item["name"] == name), None)
        if not current:
            raise monthly._conflict()
        draft = views.voucher_draft(cid, name, compact=True)
        report["revision"] = draft["revision"]
        if current.get("version_revision", draft["revision"]) != draft["revision"]:
            raise monthly._conflict()
        _vouchers(report, draft, current.get("version_issues", {}), add)

    # 跨越多次只读查询。公司、核对记录、现行表或导出历史变更时，整批放弃，不能混用旧索引。
    if (scope != overview["scope"] or monthly._context(views, cid)[-1] != scope
            or overview["drafts"] != [item["name"] for item in files]
            or files != drafts.list_drafts(root) or stamp() != before):
        raise monthly._conflict()
    drafts.check_publication(root / drafts.DRAFT_DIR)
    return report


def check(views, cid, month, name=""):
    try:
        return _check(views, cid, month, name)
    except OSError as exc:
        raise monthly._conflict() from exc
