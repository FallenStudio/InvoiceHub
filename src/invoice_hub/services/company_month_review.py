"""Local review annotations. Neither ledger movements nor approvals are written here."""
from __future__ import annotations

import re
import threading
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from invoice_hub.bank.stock_mapping import unique_object
from invoice_hub.services.company_bank import list_files
from invoice_hub.services.company_deduction import statistics_pdfs
from invoice_hub.services.company_directory_guard import directory_entry
from invoice_hub.services.company_files import check_revision, read_state, write_state
from invoice_hub.services.company_ledger import invoice_month
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.company_settlement import evidence_key, statement_errors
from invoice_hub.services.company_vouchers import DRAFT_DIR, list_drafts

NAME = "月度核对.json"
LOCK = threading.Lock()
ROLES = {"input": "cost_invoice_dir", "output": "issued_invoice_dir", "bank": "bank_flow_dir",
         "receipt": "bank_flow_dir", "payroll": "payroll_social_dir", "deduction": "input_deduction_dir",
         "expense": "expense_reimbursement_dir"}
SIDES = {"payable": ROLES["input"], "receivable": ROLES["output"]}
MONTH = re.compile(r"20[0-9]{2}-(?:0[1-9]|1[0-2])")
HASH = re.compile("[0-9a-f]{64}")


def _invalid(message="月度核对请求无效。"):
    return CompanyRegistryError("MONTH_REVIEW_INVALID", message)


def _conflict():
    return CompanyRegistryError("MONTH_REVIEW_CHANGED", "资料或核对记录已变化，请重新读取。", status_code=409)


def _hash(value):
    return isinstance(value, str) and HASH.fullmatch(value)


def _amount(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,15})(?:\.[0-9]{1,2})?", value) or Decimal(value) <= 0:
        raise ValueError("分摊金额须为正数，最多两位小数。")
    return Decimal(value)


def _validate_lines(lines):
    if not isinstance(lines, dict) or not 1 <= len(lines) <= 500 or not all(_hash(key) for key in lines):
        raise ValueError("请选择 1 至 500 张发票。")
    return {key: _amount(value) for key, value in lines.items()}


def read_review(root: Path, cid: str) -> dict:
    try:
        data = read_state(root, NAME, "review", object_pairs_hook=unique_object)
        review = data["review"]
        if not data["revision"] and not review and not (root / NAME).exists():
            data["review"] = {"company_id": cid, "empty": {}, "splits": {}}
            return data
        if (set(review) != {"company_id", "empty", "splits"} or review["company_id"] != cid
                or not isinstance(review["empty"], dict) or not isinstance(review["splits"], dict)):
            raise ValueError
        for key, token in review["empty"].items():
            kind, _, month = key.partition("/")
            if kind not in ROLES or not MONTH.fullmatch(month) or not _hash(token):
                raise ValueError
        for key, split in review["splits"].items():
            if (not _hash(key) or not isinstance(split, dict) or set(split) != {"date", "side", "lines"}
                    or split["side"] not in SIDES or date.fromisoformat(split["date"]).isoformat() != split["date"]):
                raise ValueError
            _validate_lines(split["lines"])
        return data
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        raise CompanyRegistryError("MONTH_REVIEW_UNREADABLE", "月度核对记录异常或公司不符，已保留原文件。", status_code=409) from exc


def _folder(company, role):
    return next(row for row in company["subdirs"] if row["key"] == role)


def _identity(company, role):
    folder = _folder(company, role)
    return evidence_key(company["id"], role, folder["path"], directory_entry(Path(folder["path"])), folder.get("hidden"))


def binding_key(company, side):
    return evidence_key(_identity(company, SIDES[side]), _identity(company, ROLES["bank"]))


def comparison_token(company, result, revision):
    side = result["side"]
    # Only semantic row facts enter the token. Preview capabilities and cache hits vary by request.
    facts = [[(r["id"], r["invoice_number"], r["invoice_date"], r["counterpart"], r["amount"],
               r["source_file"], r.get("allocation"), r.get("project")) for r in rows]
             for rows in result["records"].values()]
    return evidence_key(revision, binding_key(company, side), side, facts)


def _observation(views, company, kind):
    from invoice_hub.services.company_views import SUPPORTED_EXTS, directory_freshness

    key = ROLES[kind]
    folder = _folder(company, key)
    if folder.get("hidden") or folder["status"] != "present":
        return {"reason": "请先接入资料目录。"}
    path = Path(folder["path"])
    identity = _identity(company, key)
    observed = set()
    unknown = False
    statistics = []
    if kind in ("input", "output", "expense"):
        view, profile, _ = views._invoice_source(company, key, views.active_profile.id, {}, check_freshness=False)
        fresh = directory_freshness(path, profile)
        rows = views._projection_items(view, profile, None)
        unknown = fresh["state"] != "fresh" and not (
            fresh["state"] == "never_built" and fresh["complete"] and fresh.get("source_file_count") == 0)
        observed = {invoice_month(row.get("invoice_date")) for row in rows}
        unknown |= None in observed or (bool(fresh.get("source_file_count")) and not rows)
        if kind == "expense":
            # A dated invoice is evidence for its month, not for an unclassified
            # attachment in the same folder. Unknown files keep absence unconfirmed.
            files, complete = list_files(path, None)
            unknown |= not complete or any(Path(name).suffix.lower() not in SUPPORTED_EXTS
                                           and Path(name).name not in {"成本发票明细.csv", "成本发票汇总.xlsx", "成本开票状态.json"}
                                           for name in files)
    elif kind in ("bank", "receipt"):
        read = views.receipts.reader.read(path) if kind == "receipt" else views._bank_reader.read(path)
        if not read.data:
            return {"reason": "流水或回单读取不完整。"}
        data = read.data
        observed = {row.booking_date.strftime("%Y-%m") for st in data.statements for row in st.rows}
        unknown = bool(statement_errors(data))
        if kind == "receipt":
            observed.update(r.txn_date.strftime("%Y-%m") for r in data.receipts if r.txn_date)
            unknown |= any(not r.txn_date for r in data.receipts)
    elif kind == "deduction":
        lists = views._deduction_reader.read(path)
        files, complete = list_files(path, (".pdf",))
        if not lists.data or not complete:
            return {"reason": "抵扣资料读取不完整。"}
        statistics = statistics_pdfs(path, [Path(name) for name in sorted(files)])
        observed = {item.period for item in lists.data.lists} | {s["period"] for s in statistics}
        unknown = bool(lists.data.unrecognized) or None in observed or list_files(path, (".pdf",)) != (files, True)
    else:
        payroll = views.payroll(company["id"], ocr_reader=None)
        observed = {m["month"] for m in payroll["months"]} | set(payroll["confirmed"])
        unknown = any(f["status"] != "parsed" for f in payroll["files"] if f["kind"] != "other" or f["status"] == "error")
    if _identity(company, key) != identity:
        raise _conflict()
    reason = ("有未归期的报销附件或未能完整读取，请先核对。" if kind == "expense"
              else "资料有未识别项、属期不明或投影待更新，请先核对。")
    return {"identity": identity, "months": sorted(observed - {None}), "statistics": statistics,
            "reason": reason if unknown else ""}


def _context(views, cid):
    views.require_local_source(cid)
    payload = views._registry.get_company(cid)
    company = payload["company"]
    root = views._company_root(company)
    identity = directory_entry(root)
    data = read_review(root, cid)
    scope = evidence_key(cid, identity, payload["revision"], data)
    return company, root, identity, data, scope


def overview(views, cid):
    company, root, _, data, scope = _context(views, cid)
    sources = {}
    for kind in ROLES:
        try:
            sources[kind] = _observation(views, company, kind)
        except (ValueError, OSError, CompanyRegistryError):
            sources[kind] = {"reason": "该类资料读取失败，请重新核对。"}
    drafts = []
    if directory_entry(root / DRAFT_DIR)[0] == "present":
        drafts = [d["name"] for d in list_drafts(root)]
    return {"company_id": cid, "revision": data["revision"], "scope": scope, "sources": sources,
            "empty": data["review"]["empty"], "drafts": drafts, "today": date.today().strftime("%Y-%m")}


def _mark(views, company, review, body):
    kind, month, enabled = body.get("kind"), body.get("month"), body.get("enabled")
    if (not isinstance(kind, str) or kind not in ROLES or not isinstance(month, str)
            or not MONTH.fullmatch(month) or type(enabled) is not bool):
        raise _invalid()
    key = f"{kind}/{month}"
    if not enabled:
        if key not in review["empty"]:
            raise _conflict()
        del review["empty"][key]
        return
    source = _observation(views, company, kind)
    if source["reason"] or month > date.today().strftime("%Y-%m") or month in source["months"]:
        raise _invalid(source["reason"] or "未来月份或已有记录的月份不能确认无发生。")
    if source["identity"] != body.get("identity") or key in review["empty"]:
        raise _conflict()
    review["empty"][key] = source["identity"]


def _allocate(views, company, review, body):
    key, side, lines = body.get("flow"), body.get("side"), body.get("lines")
    if not _hash(key) or not isinstance(side, str) or side not in SIDES:
        raise _invalid()
    saved = review["splits"].get(key)
    if lines == {} and saved and saved["side"] == side:
        del review["splits"][key]
        return
    try:
        amounts = _validate_lines(lines)
    except ValueError as exc:
        raise _invalid(str(exc)) from exc
    result = views.compare(company["id"], SIDES[side], ROLES["bank"])
    if not result.get("allocation_token") or result["allocation_token"] != body.get("token") or result["stale_allocations"]:
        raise _conflict()
    rows = result["records"]
    flow = next((r for r in rows["b"] if (r.get("allocation") or {}).get("key") == key), None)
    if not flow or sum(amounts.values(), Decimal(0)) > Decimal(flow["amount"]):
        raise _invalid("流水不存在或分摊合计超过本笔金额。")
    tickets = {r["allocation"]["key"]: r["allocation"] for r in rows["a"] if r.get("allocation")}
    for ticket, amount in amounts.items():
        item = tickets.get(ticket)
        previous = Decimal(saved["lines"].get(ticket, "0")) if saved else Decimal(0)
        if (not item or item["party"] != flow["allocation"]["party"] or item["date"] > flow["invoice_date"]
                or amount > Decimal(item["remaining"]) + previous):
            raise _invalid("请核对往来单位、开票日和发票未分摊余额。")
    review["splits"][key] = {"side": side, "date": flow["invoice_date"],
                             "lines": {k: f"{v:.2f}" for k, v in amounts.items()}}


def save_review(views, cid, body):
    if not isinstance(body, dict) or body.get("confirm") is not True:
        raise _invalid("请明确确认本次核对。")
    try:
        with LOCK, views.source_binding_write_lock():
            company, root, identity, data, scope = _context(views, cid)
            check_revision(body, data)
            if scope != body.get("scope"):
                raise _conflict()
            if body.get("action") == "empty":
                _mark(views, company, data["review"], body)
            elif body.get("action") == "allocate":
                _allocate(views, company, data["review"], body)
            else:
                raise _invalid()
            # Revalidate the same company, bindings and manual file after reading source evidence.
            if _context(views, cid)[4] != scope:
                raise _conflict()
            data["revision"] += 1
            write_state(root, NAME, data, expected_identity=identity)
            return {"company_id": cid, "revision": data["revision"], "ok": True}
    except (OSError, ValueError) as exc:
        raise CompanyRegistryError("MONTH_REVIEW_UNAVAILABLE", "月度核对读取或保存失败，请重新查询。", status_code=409) from exc


def attach_vouchers(root: Path, name: str, result: dict):
    """Read one selected workbook. Never follow its external document links."""
    from io import BytesIO

    from invoice_hub.bank.jierui import REVIEW_SHEET, read_review_xlsx
    from invoice_hub.services.company_files import read_relative
    from invoice_hub.services.company_ledger import normalize_party
    from invoice_hub.services.company_vouchers import DRAFT_NAME, check_publication

    if not DRAFT_NAME.fullmatch(name):
        raise _invalid("请选择本公司的凭证草稿。")
    check_publication(root / DRAFT_DIR)
    try:
        raw = read_relative(root, f"{DRAFT_DIR}/{name}")
        stream = BytesIO(raw)
        stream.name = name
        display, recon = {}, {}

        def inspect(wb):
            header = [str(value or "").strip() for value in next(wb[REVIEW_SHEET].values, ())]
            if any(header.count(k) != 1 for k in ("来源", "审核", "月份", "日期", "凭证号", "借方金额", "贷方金额")):
                raise ValueError
            if "银行对账" not in wb:
                return
            sheet = wb["银行对账"]
            sheet.reset_dimensions()
            rows = sheet.iter_rows(values_only=True)
            names = next(rows, ())
            if any(names.count(k) != 1 for k in ("日期", "月份", "凭证号", "收/支", "金额", "对方")):
                raise ValueError
            for values in rows:
                if any(value is not None for value in values[len(names):]):
                    raise ValueError
                item = dict(zip(names, values, strict=False))
                if item.get("凭证号"):
                    key = (str(item.get("月份")), str(item.get("凭证号")).zfill(3))
                    recon.setdefault(key, []).append(item)

        # 同一次流式读取核对所有行的来源，避免月度核对另开整本可编辑表和加载整段历史。
        vouchers = read_review_xlsx(stream, event_slice=slice(0), display=display, columns=("来源",), inspect_book=inspect)
        sources: dict[str, list] = {}
        for voucher in vouchers:
            group = {display[line["row"]]["来源"].strip() for line in voucher.lines} - {""}
            if len(group) > 1:
                raise ValueError
            if group:
                sources.setdefault(group.pop(), []).append(voucher)
        check_publication(root / DRAFT_DIR)
        if read_relative(root, f"{DRAFT_DIR}/{name}") != raw:
            raise _conflict()
    except CompanyRegistryError:
        raise
    except Exception as exc:
        raise CompanyRegistryError("MONTH_DRAFT_UNAVAILABLE", "所选审核表不可读或来源列不完整，请重新选择。", status_code=409) from exc

    payable = result["side"] == "payable"
    prefix = "进项发票 " if payable else "销项发票 "
    def bank_facts(row):
        return row["invoice_date"], normalize_party(row["counterpart"]), row["amount"]

    frequency = Counter(bank_facts(r) for r in result["records"]["b"])
    for side, records in result["records"].items():
        for row in records:
            # Both books contain both directions for balance checks. The opposite
            # direction and refunds have no positive settlement evidence on this side.
            if Decimal(row["amount"]) <= 0:
                continue
            source = prefix + row["invoice_number"] if side == "a" else "银行流水 " + row["id"].removeprefix("flow:")
            hits = sources.get(source, [])
            if not hits or (side == "a" and not row["invoice_number"]):
                continue
            if len(hits) != 1:
                row["voucher_issue"] = "草稿同一来源有多张凭证，待核对"
                continue
            voucher = hits[0]
            totals = [sum((line[k] or Decimal(0) for line in voucher.lines), Decimal(0)) for k in ("debit", "credit")]
            if (voucher.voucher_date.strftime("%Y-%m") != voucher.month
                    or any((line["debit"] is None) == (line["credit"] is None)
                           or (line["debit"] or line["credit"] or Decimal(0)) <= 0 for line in voucher.lines)
                    or totals[0] != totals[1] or totals[0] != Decimal(row["amount"])):
                row["voucher_issue"] = "草稿金额或方向不符"
                continue
            if side == "b":
                # The workbook row_id is positional. Require its independent bank reconciliation
                # row as well, including the original booking day even for month-end vouchers.
                candidates = recon.get((voucher.month, voucher.number), [])
                evidence = candidates[0] if len(candidates) == 1 else {}
                if (frequency[bank_facts(row)] != 1 or voucher.month != row["invoice_date"][:7] or str(evidence.get("日期"))[:10] != row["invoice_date"] or not row["counterpart"]
                        or evidence.get("收/支") != ("支出" if payable else "收入")
                        or normalize_party(evidence.get("对方")) != normalize_party(row["counterpart"])
                        or not isinstance(evidence.get("金额"), (int, float))
                        or Decimal(str(evidence["金额"])) != totals[0]):
                    row["voucher_issue"] = "草稿对账记录无法唯一复核"
                    continue
            row["voucher"] = {"month": voucher.month, "number": voucher.number, "approval": voucher.approval,
                              "summary": voucher.lines[0]["summary"], "source": source, "amount": str(totals[0])}
            row["detail"]["steps"].append(f"{name} · {voucher.month} · 凭证 {voucher.number} · {source} · {totals[0]} 元")
            for line in voucher.lines:
                direction = "借" if line["debit"] else "贷"
                amount = line["debit"] or line["credit"]
                row["detail"]["steps"].append(f"审核表第 {line['row']} 行 · {direction} {line['code'] or '科目待补'} · {amount} 元 · {line['summary']}")
    result["draft"] = name


def trace_evidence(result: dict) -> None:
    """Follow only the links already checked by the settlement and receipt readers."""
    records = result["records"]
    index = {side: {r["id"]: r for r in rows} for side, rows in records.items()}
    receipts = defaultdict(list)
    for receipt in result.get("receipts", []):
        for flow in receipt["detail"]["record_ids"]["b"]:
            receipts[flow].append(receipt)
    for row in [*records["a"], *records["b"], *result.get("receipts", [])]:
        detail = row["detail"]
        for side, ids in detail["record_ids"].items():
            for key in ids:
                target = index[side].get(key)
                if target is not None and target is not row:
                    label = target["invoice_number"] or target.get("details") or target["source_file"]
                    project = f" · {target['project']}" if target.get("project") else ""
                    kind = "发票" if side == "a" else "流水"
                    detail["steps"].append(f"关联{kind} · {target['invoice_date']} · {label}{project}")
                    if ref := target.get("voucher"):
                        detail["steps"].append(f"关联草稿 · {ref['month']} · 凭证 {ref['number']} · {ref['source']} · {ref['amount']} 元")
                    elif target.get("voucher_issue"):
                        detail["steps"].append(target["voucher_issue"])
                if side == "b":
                    for receipt in receipts.get(key, []):
                        if receipt is not row:
                            detail["steps"].append(f"关联回单 · {receipt['source_file']} · {receipt['invoice_date']} · {receipt['amount']} 元")
