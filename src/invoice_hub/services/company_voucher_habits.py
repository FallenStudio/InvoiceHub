"""从本公司已导出的人工科目修改生成只读建议，绝不参与原始凭证重建。"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from invoice_hub.bank import jierui
from invoice_hub.bank.review_record import blocked, snapshot
from invoice_hub.services import company_voucher_versions as versions
from invoice_hub.services.company_voucher_sources import _digest

DRAFT = re.compile(r"凭证草稿_[0-9]{4}-[0-9]{2}_[0-9]{4}-[0-9]{2}\.xlsx")
MAX_HISTORY_BOOKS = 8


def _lines(v, live):
    # 业务对象和行位置取自重建结果。空往来、同一用途多行、拆并行或外部修改隐藏列均不可学习。
    if v.proof not in live.evidence:
        return
    expected, docs = live.evidence[v.proof]
    if expected.original_number or len(expected.lines) != len(v.lines) or not docs:
        return
    party = docs[0].get("party", "")
    if not party or not party.strip():
        return
    slots = Counter(line.slot for line in expected.lines)
    for index, (base, line) in enumerate(zip(expected.lines, v.lines, strict=True)):
        slot = base.slot
        side = "debit" if base.side == "借" else "credit"
        if (not slot.startswith(("inv-", "bank:")) or slot != line["slot"] or slots[slot] != 1
                or base.amount != line[side] or base.qty != line["qty"] or base.unit != line["unit"]):
            continue
        context = _digest(live.cid, expected.order, party, slot, side, docs[0].get("project", ""))
        yield index, context, base, line, party


def examples(vouchers, live, ledger):
    """仅准备候选。正式写出成功的凭证才会把候选附在同一条导出记录。"""
    result = {}
    for v in vouchers:
        edits = v.review.get("account_edits")
        if not edits or v.approval != jierui.APPROVE or blocked(v.review):
            continue
        for index, context, base, line, _ in _lines(v, live):
            code = line["code"]
            edit = edits.get(str(index))
            if not edit or edit["code"] != code or code == base.code or not ledger.is_usable(code):
                continue
            result.setdefault(v.proof, []).append({
                "context": context, "index": index, "before": base.code, "code": code,
                "name": ledger.full_name(code), "aux": ledger.required_aux(code),
            })
    return result


def _read_book(path):
    # 导出后仍可能登记更正。只核对原审核表，不能用相似的备份或同号的另一张表代替。
    try:
        if versions.linked(path) or not path.is_file() or path.stat().st_nlink != 1:
            return {}
        before = versions.digest(path)
        vouchers = jierui.read_review_xlsx(path, event_slice=slice(0))
        if versions.digest(path) != before:
            return {}
        return {v.proof: v for v in vouchers if v.proof}
    except versions.READ_ERRORS:
        return {}


def _history(path, vouchers, entries, contexts):
    history = defaultdict(list)
    incomplete = {}
    books = {path.name: {v.proof: v for v in vouchers}}
    for entry in entries.values():
        choices = entry.get("account_choices", [])
        if not isinstance(choices, list):
            continue
        for choice in choices:
            if not isinstance(choice, dict) or not isinstance(choice.get("context"), str):
                continue
            context = choice["context"]
            if context not in contexts:
                continue
            month = entry.get("month", "")
            if month > contexts[context]:
                continue
            name = entry.get("review_file")
            if (isinstance(name, str) and DRAFT.fullmatch(name) and name not in books
                    and len(books) <= MAX_HISTORY_BOOKS):
                books[name] = _read_book(path.parent / name)
            v = books.get(name, {}).get(entry.get("proof")) if isinstance(name, str) else None
            index = choice.get("index")
            edit = v.review.get("account_edits", {}).get(str(index)) if v else None
            if v and v.review.get("correction"):
                continue
            if (not v or not edit or not entry.get("origin") or v.review.get("origin") != entry["origin"]
                    or month != v.month or entry.get("snapshot") != snapshot(v)
                    or type(index) is not int or not 0 <= index < len(v.lines)
                    or edit["code"] != choice.get("code") or v.lines[index]["code"] != edit["code"]
                    or not isinstance(choice.get("name"), str) or not isinstance(choice.get("before"), str)):
                # 只让受影响月份和业务待核。缺表或超出读取预算时不能把残余样本当成一致意见。
                incomplete[context] = min(month, incomplete.get(context, month))
            elif v.approval == jierui.APPROVE and not blocked(v.review):
                history[context].append((entry, choice, edit["note"]))
    return history, incomplete


def suggestions(path, vouchers, live, ledger, entries, exported):
    if not live or not ledger or not any(e.get("account_choices") for e in entries.values()):
        return {}
    targets = defaultdict(lambda: defaultdict(list))
    latest = {}
    for v in vouchers:
        # 导出索引已按业务身份及来源去重，同一业务不能在换表或重新生成后给自己投票。
        if v.approval or blocked(v.review) or id(v) in exported or live.errors(v):
            continue
        for _, context, base, line, party in _lines(v, live):
            if line["code"] == base.code:
                targets[context][v.month, base.code].append((base, line, party))
                latest[context] = max(v.month, latest.get(context, ""))
    history, incomplete = _history(path, vouchers, entries, latest)
    result = {}
    for context, groups in targets.items():
        samples = sorted(history[context], key=lambda item: item[0].get("exported_at", ""), reverse=True)
        for (month, before), rows in groups.items():
            base, _, party = rows[0]
            seen, options = set(), {}
            reason = ""
            for entry, choice, note in samples:
                origin, code = entry["origin"], choice["code"]
                if entry["month"] > month or origin in seen:
                    continue
                seen.add(origin)
                aux = ledger.required_aux(code)
                if not ledger.is_usable(code) or ledger.full_name(code) != choice["name"] or aux != choice.get("aux"):
                    reason = "历史科目已失效、改名或辅助核算有变，请核对科目表。"
                elif any(dimension != "供应商" for dimension in aux):
                    reason = "该科目需要其他辅助核算，请人工核对。"
                elif before != choice["before"]:
                    reason = "当前生成科目与历史修改前不同，请先核对映射。"
                elif base.slot.startswith("inv-goods:"):
                    reason = "涉及采购品目或库存核算，请先核对科目映射。"
                option = options.setdefault(code, {
                    "code": code, "name": choice["name"], "count": 0, "month": entry["month"],
                    "needs_supplier": "供应商" in aux,
                    "number": str(entry.get("number", "")), "before": choice["before"], "note": note,
                })
                option["count"] += 1
            if context in incomplete and incomplete[context] <= month:
                reason = "部分历史审核表或记录未能核对，请人工选择科目。"
            elif len(options) > 1:
                reason = "同类业务使用过不同科目，请根据本次业务人工选择。"
            elif not options:
                continue
            advice = {"status": "conflict" if reason else "suggested", "party": party,
                      "reason": reason, "options": list(options.values())}
            for _, line, _ in rows:
                result[line["row"]] = advice
    return result
