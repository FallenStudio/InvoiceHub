"""Single-voucher issue handling and review history. No separate writes or ledger access."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from itertools import zip_longest
from pathlib import PureWindowsPath

from invoice_hub.bank import jierui
from invoice_hub.bank.review_record import FIELDS, blocked, snapshot, valid_snapshot

ACTIONS = {"restore": "恢复所选版本", "flag": "标记问题", "resolve": "解除标记", "note": "补充备注", "undo": "撤销上次修改",
           "reset": "恢复自动生成值", "correct": "登记更正", "finish": "记录更正结果"}
CATEGORIES = {"原始资料", "科目归类", "金额或税额", "记入期间", "其他"}


def _baseline(data):
    # 同一张发票改用实际日期制单时，票面证据仍相同，但不能把旧月末日期套回去。
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def export_entries(folder):
    path = folder / jierui.EXPORTED_FILE
    if path.is_symlink():
        raise ValueError("导出记录不能为链接。")
    log = jierui.load_json(path, {"vouchers": {}})
    entries = log.get("vouchers") if isinstance(log, dict) else None
    if not isinstance(entries, dict) or any(
        not isinstance(entry, dict) or not all(isinstance(entry.get(k, ""), str)
                                               for k in ("origin", "proof", "file", "exported_at", "month"))
        or ("snapshot" in entry and not valid_snapshot(entry["snapshot"])) for entry in entries.values()
    ):
        raise ValueError("导出记录无法核对，请检查原记录。")
    return entries


def export_index(entries, vouchers, live):
    """New exports carry business identity. Never infer a match from a draft number alone."""
    return {id(v): entry for v, _, entry in jierui.export_matches(vouchers, entries, live.origins if live else None)
            if entry is not None}


def differences(before, after):
    result = []

    def compare(label, left, right):
        if left != right:
            result.append({"field": label, "before": left, "after": right})

    compare("所属期", before["month"], after["month"])
    compare("日期", before["date"], after["date"])
    for i, (a, b) in enumerate(zip_longest(before["lines"], after["lines"], fillvalue={}), 1):
        for key, label in FIELDS.items():
            if key != "slot":
                compare(f"第 {i} 行 · {label}", a.get(key, ""), b.get(key, ""))
    return result


def generated(live, v):
    if live and v.proof in live.evidence:
        expected = live.evidence[v.proof][0]
        lines = [{"summary": expected.summary, "code": x.code, "debit": x.amount if x.side == "借" else None,
                  "credit": x.amount if x.side == "贷" else None, "supplier": x.supplier, "slot": x.slot,
                  "qty": x.qty, "unit": x.unit} for x in expected.lines]
        return snapshot(jierui.ReviewedVoucher(expected.month, v.number, expected.voucher_date, "", lines, 0))
    return None


def view(v, entry, live):
    record = v.review
    data = {k: record.get(k, "") for k in ("flag", "reason", "correction", "result")}
    data["events"] = record.get("events", [])
    if v.event_count is not None:
        data["event_count"] = v.event_count
    data["modified"] = bool(record.get("modified"))
    data["can_undo"] = bool(record.get("undo")) and (not v.proof or bool(live))
    data["undo_changes"] = differences(record["undo"], snapshot(v)) if data["can_undo"] else []
    auto = generated(live, v)
    data["auto_changes"] = differences(auto, snapshot(v)) if auto else []
    entry = entry or record.get("export")
    if entry:
        data["exported"] = {k: entry.get(k, "") for k in ("month", "number", "exported_at")}
        data["exported"]["file"] = PureWindowsPath(str(entry.get("file", ""))).name
        if entry.get("snapshot"):
            data["exported"]["changes"] = differences(entry["snapshot"], snapshot(v))
        data["exported"]["changed"] = bool((entry.get("proof") and entry["proof"] != v.proof)
                                           or data["exported"].get("changes"))
    return data


def record(v, action, note, before, old_approval):
    after = snapshot(v)
    delta = differences(before, after)
    if old_approval != v.approval:
        delta.append({"field": "审核", "before": old_approval or "待审核", "after": v.approval or "待审核"})
    v.review.setdefault("events", []).append({
        "action": action, "note": note, "time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "changes": delta,
    })


def replace_lines(v, state, temporary_rows, baseline):
    # 恢复只取服务端快照。数量、单位和学习槽位须能逐项回到原始制单依据，不能从请求中带入。
    if state["month"] != v.month or not 1 <= len(state["lines"]) <= 500:
        raise ValueError("不能跨期恢复，请核对记入期后重新生成。")

    def protected(lines):
        return Counter((line["slot"], Decimal(line["qty"]) if line["qty"] else None, line["unit"])
                       for line in lines if line["slot"] or line["qty"] or line["unit"])

    if protected(state["lines"]) - protected(baseline["lines"]):
        raise ValueError("原始数量、单位或科目映射已变，不能套用旧分录。")
    v.voucher_date = date.fromisoformat(state["date"])
    fresh = []
    row = min(temporary_rows, default=0)
    for line in state["lines"]:
        row -= 1
        temporary_rows.add(row)
        clean = {key: line[key] for key in FIELDS}
        for key in ("debit", "credit", "qty"):
            number = Decimal(clean[key]) if clean[key] else None
            if number is not None and not number.is_finite():
                raise ValueError("金额或数量无效。")
            clean[key] = number
        fresh.append(dict(clean, row=row))
    v.lines = fresh


def apply(v, change, before, previous, entry, live, temporary_rows, selected=None):
    """Called after ordinary edits and period renumbering, before approval and atomic write."""
    action = change.get("action", "")
    note = change.get("note", "")
    category = change.get("category")
    if not isinstance(action, str) or (action and action not in ACTIONS):
        raise ValueError("未知的复核操作。")
    if not isinstance(note, str) or len(note) > 500:
        raise ValueError("说明不超过 500 字。")
    note = note.strip()
    if action in ("flag", "resolve", "note", "correct", "finish", "restore") and not note:
        raise ValueError("请填写问题原因或处理说明。")
    allowed = {"month", "number", "action", "note", "version" if action == "restore" else "category"}
    if action and set(change) - allowed:
        raise ValueError("请单独提交复核操作，修改分录后另行审核。")
    state = v.review
    changed = before != snapshot(v)
    correction = state.get("correction")
    # 恢复操作在下面才替换分录，不能仅用当前差异判断已导出的草稿是否会被修改。
    if (entry or correction) and correction != "open" and (changed or action in ("undo", "reset")):
        raise ValueError("已导出的凭证请先登记更正，保留原导出记录。")
    if action == "flag":
        if not isinstance(category, str) or category not in CATEGORIES or correction or entry:
            raise ValueError("请选择问题分类，已导出业务请登记更正。")
        if state.get("flag"):
            raise ValueError("已有待处理问题，请补充备注或核对后解除。")
        state.update(flag=category, reason=note)
    elif action == "resolve":
        if not state.get("flag"):
            raise ValueError("没有待解除的标记。")
        state.update(flag="", reason="", modified=True)
    elif action == "correct":
        if not entry or correction == "open":
            raise ValueError("未找到原导出或已有待处理更正。")
        state.update(correction="open", reason=note, flag="", result="")
        state["export"] = {k: entry.get(k, "") for k in ("file", "number", "exported_at", "month")}
        state["export"]["number"] = str(state["export"]["number"])
        state["export"]["file"] = PureWindowsPath(str(state["export"]["file"])).name
    elif action == "finish":
        if correction != "open":
            raise ValueError("请先登记更正。")
        state.update(correction="closed", result=note)
    elif action in ("undo", "reset", "restore"):
        auto = generated(live, v)
        target = auto if action == "reset" else state.get("undo")
        if action == "restore":
            if not selected or not auto or entry or correction:
                raise ValueError("当前凭证不可从其他版本恢复。")
            target = snapshot(selected[1])
        if not target or (v.proof and not auto):
            raise ValueError("缺少可核对的恢复版本，请先核对来源。")
        try:
            replace_lines(v, target, temporary_rows, auto or before)
        except (InvalidOperation, KeyError, TypeError) as exc:
            raise ValueError("恢复版本异常，未改动审核表。") from exc
        changed = True
    if action and action != "note":
        v.approval = jierui.REJECT if action == "finish" else ""
    if changed:
        # 只有本次明确改过科目的行才能作为后续建议。恢复或拆并行后原行序不再可靠。
        if action or len(before["lines"]) != len(v.lines) or change.get("delete_rows") or change.get("add_lines"):
            state.pop("account_edits", None)
        elif live and not entry:
            for i, line in enumerate(v.lines):
                if line["slot"] and before["lines"][i]["code"] != line["code"]:
                    state.setdefault("account_edits", {})[str(i)] = {"code": line["code"], "note": note}
        state["modified"] = True
        if before["month"] != v.month or action == "undo":
            state.pop("undo", None)
        else:
            state["undo"] = before
    if v.approval == jierui.APPROVE and blocked(state):
        raise ValueError(blocked(state))
    if not action and not changed and previous == v.approval and not note:
        return False
    if live:
        state["origin"] = live.origins[v.proof]
        state["baseline"] = _baseline(generated(live, v))
    label = ACTIONS.get(action, "修改分录" if changed else "更新审核" if previous != v.approval else "补充备注")
    if action == "flag":
        label += " · " + category
    if selected:
        label += f" · {selected[0].name} · 记-{selected[1].number}"
    record(v, label, note, before, previous)
    return True


def regenerate(old, fresh, temporary_rows):
    """Keep edits only under the same proof and retain an explanation when resetting."""
    fresh.review = deepcopy(old.review)
    basis = _baseline(snapshot(fresh))
    same = (old.proof and old.proof == fresh.proof and old.month == fresh.month
            and old.review.get("baseline") == basis)
    fresh.review["baseline"] = basis
    if same:
        if snapshot(old) != snapshot(fresh):
            replace_lines(fresh, snapshot(old), temporary_rows, snapshot(fresh))
        fresh.approval = old.approval
        return True
    if fresh.review:
        fresh.review.pop("undo", None)
        fresh.review.pop("account_edits", None)
        fresh.review["modified"] = True
        if fresh.review.get("correction") == "closed":
            fresh.review.update(correction="open", result="", reason="来源再次变化，请核对原导出。")
        record(fresh, "重新生成", "制单依据变化，未套用旧分录，请重新核对。", snapshot(old), old.approval)
    return False
