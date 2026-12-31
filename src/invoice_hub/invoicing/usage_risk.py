"""Input-side usage rules INV-U01..U08 and the three-colour risk gate (pure, no I/O).

These functions feed deduction reconciliation, input-tax transfer-out hints and
voucher drafts later. They only classify and warn: no selection, revocation or
accounting mark is submitted from here. Deduction rates are never built in
(INV-U03); a caller without a signed rate gets a block, not a default.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from invoice_hub.invoicing.explanations import BLOCK, INFO, WARN, Finding, finding

# --- three-colour risk ----------------------------------------------------------

RISK_COLOURS = {"normal": "default", "suspicious": "yellow", "abnormal": "red"}


def deduction_gate(risk_level: str | None, *, already_deducted: bool = False) -> dict:
    """Whether a document may enter deduction selection, plus the follow-up it needs."""
    if risk_level not in RISK_COLOURS:
        return {"colour": None, "selectable": False, "transfer_out_required": False,
                "findings": [finding("INV-INPUT", BLOCK, "发票风险等级未知，暂不参与抵扣勾选。")]}
    colour = RISK_COLOURS[risk_level]
    if risk_level == "abnormal":
        out = [finding("INV-RISK", BLOCK, "异常凭证（红色）禁止勾选抵扣。")]
        if already_deducted:
            out.append(finding("INV-RISK", BLOCK, "已抵扣后转为异常凭证，须做进项税额转出。"))
        return {"colour": colour, "selectable": False, "transfer_out_required": already_deducted, "findings": out}
    if risk_level == "suspicious":
        return {"colour": colour, "selectable": True, "transfer_out_required": False,
                "findings": [finding("INV-RISK", WARN, "疑点发票（黄色），勾选前须核查合同、物流、资金等证据。")]}
    return {"colour": colour, "selectable": True, "transfer_out_required": False, "findings": []}


# --- INV-U01: use-confirmation scope --------------------------------------------

DEDUCTIBLE_DOC_TYPES = ("invoice", "customs_payment", "withheld_tax_certificate")


def use_confirmation_scope(items) -> dict:
    """Split (doc_id, doc_type, selection) into statistics scope and excluded rows.

    ``selection`` is "deduct" or "non_deduct"; non-deduct rows never enter the
    use-confirmation statistics.
    """
    counted, excluded, out = [], [], []
    for doc_id, doc_type, selection in items:
        if doc_type not in DEDUCTIBLE_DOC_TYPES:
            out.append(finding("INV-U01", BLOCK, "该凭证类型不支持抵扣勾选。", doc_id=str(doc_id), doc_type=str(doc_type)))
        elif selection == "deduct":
            counted.append(doc_id)
        elif selection == "non_deduct":
            excluded.append(doc_id)
        else:
            out.append(finding("INV-INPUT", BLOCK, "勾选用途未知。", doc_id=str(doc_id)))
    return {"counted": counted, "excluded": excluded, "findings": out}


def change_selection_allowed(statistics_confirmed: bool) -> tuple[Finding, ...]:
    if statistics_confirmed:
        return (finding("INV-U01", BLOCK, "已统计确认，变更勾选须先撤销统计确认。"),)
    return ()


# --- INV-U02: irreversible selections -------------------------------------------

def revoke_selection(kind: str, selection_period: str, current_period: str) -> tuple[Finding, ...]:
    """Periods are 'YYYY-MM'. Returns BLOCK findings when online revocation is impossible."""
    if kind == "non_deduct":
        if selection_period != current_period:
            return (finding("INV-U02", BLOCK, "往期不抵扣勾选无法在线撤销，须到税务端处理。"),)
        return ()
    if kind == "agent_refund":
        return (finding("INV-U02", BLOCK, "代办退税勾选一经勾选不可撤销。"),)
    if kind == "deduct":
        return ()
    return (finding("INV-INPUT", BLOCK, "勾选类型未知。"),)


def deregistration_selection_check(last_month_filed_normally: bool | None, selection_period: str,
                                   current_period: str) -> tuple[Finding, ...]:
    out = [finding("INV-U02", WARN, "注销勾选及注销当月用途确认属高危操作，操作前须复核。")]
    if last_month_filed_normally is not True:
        out.append(finding("INV-U02", BLOCK, "注销勾选须上月已完成正常申报。"))
    if selection_period != current_period:
        out.append(finding("INV-U02", BLOCK, "注销勾选须属期等于当月。"))
    return tuple(out)


# --- INV-U03: agricultural products ---------------------------------------------

AGRI_KINDS = ("self_produced_ordinary", "small_scale_3pct_special", "agent_issued")


def agricultural_check(kind: str, *, deep_processing_enterprise: bool | None, wants_additional_deduction: bool,
                       signed_deduction_rate=None) -> tuple[Finding, ...]:
    out = []
    if kind not in AGRI_KINDS:
        out.append(finding("INV-INPUT", BLOCK, "农产品进项类型未知。"))
    if wants_additional_deduction and deep_processing_enterprise is not True:
        out.append(finding("INV-U03", BLOCK, "农产品加计扣除勾选仅限农产品深加工企业。"))
    if signed_deduction_rate is None:
        out.append(finding("INV-U03", BLOCK, "未提供已签署的现行扣除率，不能计算有效抵扣税额。"))
    return tuple(out)


# --- INV-U04: period rollback ---------------------------------------------------

def _shift(period: str, months: int) -> str:
    year, month = (int(part) for part in period.split("-"))
    index = year * 12 + month - 1 + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def period_rollback(current_period: str, filing_result_of_previous: str | None,
                    period_switched_to_next: bool) -> dict:
    """One step back only, and only from an unfiled or voided previous period."""
    if filing_result_of_previous in ("未申报", "作废申报") and period_switched_to_next:
        return {"allowed": True, "target_period": _shift(current_period, -1), "findings": []}
    return {"allowed": False, "target_period": None, "findings": [finding(
        "INV-U04", BLOCK, "仅当上一属期为未申报或作废申报且属期已切至下一期时，才可逐期回退一期。",
        filing_result=filing_result_of_previous)]}


# --- INV-U05: cross-period and transfer-out -------------------------------------

def classify_selection_timing(invoice_date: date, selection_period: str) -> dict:
    period_end = date.fromisoformat(_shift(selection_period, 1) + "-01")
    if invoice_date >= period_end:
        return {"status": "not_yet_selectable", "account_hint": "待认证进项税额（跨期到票）",
                "findings": [finding("INV-U05", INFO, "开票日期晚于当前勾选属期，暂不能勾选。")]}
    return {"status": "selectable_period", "account_hint": "", "findings": []}


TRANSFER_OUT_TYPES = ("invoice", "customs_payment", "red_confirmation")


def group_transfer_out(items) -> dict[str, list]:
    """Group (period, doc_type, doc_id) of 应转出 items by period for voucher drafts."""
    grouped: dict[str, list] = {}
    for period, doc_type, doc_id in items:
        if doc_type not in TRANSFER_OUT_TYPES:
            raise ValueError(f"进项转出凭证类型无效：{doc_type}")
        grouped.setdefault(period, []).append((doc_type, doc_id))
    return {period: grouped[period] for period in sorted(grouped)}


# --- INV-U06: four official risk prompts ----------------------------------------

RISK_PROMPTS = {
    "red_invoice": "红字发票提醒",
    "non_deductible_special": "取得不得抵扣增值税专用发票提醒",
    "irregular_real_estate": "开具或取得的不动产发票不规范提醒",
    "upstream_risk": "上游风险企业提醒",
}


def map_risk_prompts(prompts) -> tuple[Finding, ...]:
    out = []
    for key in prompts:
        label = RISK_PROMPTS.get(key)
        if label is None:
            out.append(finding("INV-INPUT", WARN, "未识别的勾选首页预警类型，请人工查看。", prompt=str(key)))
        else:
            out.append(finding("INV-U06", WARN, f"{label}：请核对业务实质后再勾选。", prompt=key))
    return tuple(out)


# --- INV-U07: customs payment audit ---------------------------------------------

AUDIT_MISMATCH = ("不符", "缺联", "重号")
CHECK_ALLOWED = "允许抵扣或退税"


def customs_check_request(audit_result: str, reason: str, attachments: int) -> tuple[Finding, ...]:
    if audit_result not in AUDIT_MISMATCH:
        return (finding("INV-U07", BLOCK, "仅稽核结果为不符、缺联或重号时可发起核查申请。"),)
    if not reason.strip() or attachments <= 0:
        return (finding("INV-U07", BLOCK, "发起核查须填写原因并上传附列资料。"),)
    return ()


def customs_selectable(audit_result: str, check_result: str | None) -> tuple[Finding, ...]:
    if audit_result == "相符":
        return ()
    if check_result == CHECK_ALLOWED:
        return ()
    return (finding("INV-U07", BLOCK, "稽核未相符的缴款书须核查结果为允许抵扣或退税后方可勾选。"),)


# --- INV-U08: accounting mark ----------------------------------------------------

UNRECORDED, RECORDED, RECORDED_REVOKED = "未入账", "已入账", "已入账撤销"
_MARK_MOVES = {
    (UNRECORDED, "mark"): RECORDED,
    (RECORDED, "adjust"): RECORDED,
    (RECORDED, "revoke"): RECORDED_REVOKED,
    (RECORDED_REVOKED, "adjust"): RECORDED,
    (RECORDED_REVOKED, "mark"): RECORDED,
}


def accounting_mark_transition(state: str, action: str) -> tuple[str, tuple[Finding, ...]]:
    target = _MARK_MOVES.get((state, action))
    if target is None:
        message = "未入账的发票不支持入账调整。" if (state, action) == (UNRECORDED, "adjust") else "入账标识状态不允许该操作。"
        return state, (finding("INV-U08", BLOCK, message, state=state, action=action),)
    return target, ()


def locks_direct_red_letter(state: str | None) -> bool:
    """INV-R02 coupling: recorded-and-not-revoked (or unknown) forces mutual confirmation."""
    return state not in (UNRECORDED, RECORDED_REVOKED)


@dataclass(frozen=True)
class MarkReconciliation:
    recorded_not_marked: tuple[str, ...]
    marked_not_recorded: tuple[str, ...]
    duplicate_in_books: tuple[str, ...]
    findings: tuple[Finding, ...]


def reconcile_accounting_marks(etax_marks: dict, book_voucher_counts: dict) -> MarkReconciliation:
    """Compare e-tax marks {invoice: state} with voucher read-back {invoice: voucher count}."""
    in_books = {number for number, count in book_voucher_counts.items() if count > 0}
    marked = {number for number, state in etax_marks.items() if state == RECORDED}
    recorded_not_marked = tuple(sorted(in_books - marked))
    marked_not_recorded = tuple(sorted(marked - in_books))
    duplicates = tuple(sorted(number for number, count in book_voucher_counts.items() if count > 1))
    out = []
    if recorded_not_marked:
        out.append(finding("INV-U08", WARN, "账套已入账但电税未标入账。", invoices=list(recorded_not_marked)))
    if marked_not_recorded:
        out.append(finding("INV-U08", WARN, "电税已标入账但账套未找到对应凭证。", invoices=list(marked_not_recorded)))
    if duplicates:
        out.append(finding("INV-U08", WARN, "同一张发票在账套中出现多次，存在重复入账风险。", invoices=list(duplicates)))
    return MarkReconciliation(recorded_not_marked, marked_not_recorded, duplicates, tuple(out))
