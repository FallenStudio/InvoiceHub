"""Red-letter and paper-invoice state machines INV-R01..R06 (pure, no I/O).

The direct-vs-confirmation decision reads the buyer-side labels that the
AUTO-04 read-only snapshot will supply. Any unknown label resolves to the
stricter mutual-confirmation path; nothing here issues or voids an invoice.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from invoice_hub.invoicing.explanations import BLOCK, INFO, WARN, Finding, finding

RED_REASONS = ("销货退回", "开票有误", "服务中止", "销售折让")
CONFIRMATION_WINDOW = timedelta(hours=72)
DIRECT_ACCOUNTING = ("未入账", "已入账撤销")
EXCISE_NOT_STOCKED = "未勾选库存"
LEGACY_ORIGINS = ("legacy_taxcontrol_electronic", "legacy_paper_ordinary")  # 旧税控电子普票 / 纸质普票
ORIGINS = ("digital", "paper_digital", *LEGACY_ORIGINS)
VOID_FORBIDDEN_KINDS = ("成品油", "机动车", "二手车")


@dataclass(frozen=True)
class BlueInvoiceState:
    origin: str
    is_purchase_invoice: bool = False  # 收购类发票
    vat_use_label: str | None = None  # "" = 空；None = unknown
    excise_use_label: str | None = None
    accounting_status: str | None = None


@dataclass(frozen=True)
class RedLetterDecision:
    path: str  # "direct" | "mutual_confirmation" | "blocked"
    findings: tuple[Finding, ...]


def red_letter_path(invoice: BlueInvoiceState, reason: str) -> RedLetterDecision:
    out: list[Finding] = []
    if reason not in RED_REASONS:
        out.append(finding("INV-R01", BLOCK, "红冲事由须为销货退回、开票有误、服务中止或销售折让之一。", reason=reason))
    if invoice.origin in LEGACY_ORIGINS:
        out.append(finding("INV-R04", BLOCK, "原税控电子普票或纸质普票不能在数电平台发起红字确认。", origin=invoice.origin))
    elif invoice.origin not in ORIGINS:
        out.append(finding("INV-INPUT", BLOCK, "发票来源类型未知。"))
    if out:
        return RedLetterDecision("blocked", tuple(out))
    if invoice.is_purchase_invoice:
        return RedLetterDecision("direct", (finding("INV-R02", INFO, "收购类发票无需对方确认，可直接开具红字发票。"),))
    unmet = []
    if invoice.vat_use_label != "":
        unmet.append("增值税用途标签非空或未知")
    if invoice.excise_use_label != EXCISE_NOT_STOCKED:
        unmet.append("消费税用途已勾选库存或未知")
    if invoice.accounting_status not in DIRECT_ACCOUNTING:
        unmet.append("入账状态为已入账或未知")
    if unmet:
        return RedLetterDecision("mutual_confirmation", (finding(
            "INV-R02", WARN, "不满足单方直冲条件，须发起《红字发票信息确认单》待对方确认。", unmet=unmet),))
    return RedLetterDecision("direct", (finding("INV-R02", INFO, "三项条件均满足，销方可直接开具红字发票。"),))


# --- INV-R03: confirmation form lifecycle ---------------------------------------

FORM_PENDING, FORM_CONFIRMED, FORM_REJECTED, FORM_EXPIRED = "pending", "confirmed", "rejected", "expired"
_TERMINAL = (FORM_CONFIRMED, FORM_REJECTED, FORM_EXPIRED)


@dataclass(frozen=True)
class ConfirmationForm:
    created_at: datetime
    state: str = FORM_PENDING


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("时间必须带时区")
    return value


def confirmation_status(form: ConfirmationForm, now: datetime, warn_within=timedelta(hours=24)) -> dict:
    """Effective state at ``now``; a pending form past 72h is expired, never confirmable."""
    deadline = _aware(form.created_at) + CONFIRMATION_WINDOW
    state = form.state
    if state == FORM_PENDING and _aware(now) >= deadline:
        state = FORM_EXPIRED
    remaining = max(deadline - now, timedelta(0)) if state == FORM_PENDING else timedelta(0)
    findings: list[Finding] = []
    if state == FORM_PENDING and remaining <= warn_within:
        findings.append(finding("INV-R03", WARN, "红字确认单即将超过 72 小时自动作废，请提醒对方处理。",
                                remaining_seconds=int(remaining.total_seconds())))
    elif state == FORM_EXPIRED:
        findings.append(finding("INV-R03", WARN, "红字确认单已超过 72 小时自动作废，须重新发起。"))
    return {"state": state, "deadline": deadline.isoformat(), "remaining_seconds": int(remaining.total_seconds()),
            "can_issue_red": state == FORM_CONFIRMED, "findings": findings}


def transition_confirmation(form: ConfirmationForm, event: str, at: datetime) -> ConfirmationForm:
    current = confirmation_status(form, at)["state"]
    if current in _TERMINAL:
        raise ValueError(f"确认单已处于终态（{current}），不能再{event}")
    if event == "confirm":
        return ConfirmationForm(form.created_at, FORM_CONFIRMED)
    if event == "reject":
        return ConfirmationForm(form.created_at, FORM_REJECTED)
    raise ValueError("确认单只接受 confirm 或 reject")


# --- INV-R05: paper void guard ---------------------------------------------------

@dataclass(frozen=True)
class PaperVoidRequest:
    origin: str
    issued_on: date
    amount_with_tax: Decimal
    use_confirmed: bool | None
    red_flushed: bool | None  # partially or fully flushed
    special_kind: str = ""  # 成品油 / 机动车 / 二手车 统一发票
    void_reason: str = ""


def check_paper_void(request: PaperVoidRequest, today: date) -> dict:
    out: list[Finding] = []
    if request.origin == "digital":
        out.append(finding("INV-R05", BLOCK, "数电票没有作废，只能开具红字发票冲红。"))
    elif request.origin != "paper_digital":
        out.append(finding("INV-R05", BLOCK, "仅纸质全电发票可在数电平台作废。", origin=request.origin))
    if (request.issued_on.year, request.issued_on.month) != (today.year, today.month):
        out.append(finding("INV-R05", BLOCK, "跨月纸质发票不能作废。"))
    if request.red_flushed is not False:
        out.append(finding("INV-R05", BLOCK, "已被部分或全部冲红（或状态未知）的发票不能作废。"))
    if request.use_confirmed is not False:
        out.append(finding("INV-R05", BLOCK, "已做用途确认（或状态未知）的发票不能作废。"))
    if request.special_kind in VOID_FORBIDDEN_KINDS:
        out.append(finding("INV-R05", BLOCK, f"{request.special_kind}统一发票不能作废。"))
    if not request.void_reason.strip():
        out.append(finding("INV-R05", BLOCK, "必须填写作废原因。"))
    allowed = not out
    return {"allowed": allowed, "credit_restored": request.amount_with_tax if allowed else Decimal("0"),
            "findings": out}


# --- INV-R06: paper segment roles -----------------------------------------------

ISSUER, RECEIVER = "issuer", "receiver"  # 开票员 / 领票员
SEG_ASSIGNED, SEG_RETURN_PENDING, SEG_POOL, SEG_CANCELLED, SEG_RETURNED, SEG_BLANK_VOIDED = (
    "assigned_to_issuer", "return_pending", "taxpayer_pool", "cancelled", "returned", "blank_voided")
_SEGMENT_MOVES = {
    (SEG_ASSIGNED, "request_return", ISSUER): SEG_RETURN_PENDING,
    (SEG_RETURN_PENDING, "approve_return", RECEIVER): SEG_POOL,
    (SEG_RETURN_PENDING, "reject_return", RECEIVER): SEG_ASSIGNED,
    (SEG_POOL, "cancel", RECEIVER): SEG_CANCELLED,
    (SEG_POOL, "paper_return", RECEIVER): SEG_RETURNED,
    (SEG_POOL, "blank_void", RECEIVER): SEG_BLANK_VOIDED,
}


def segment_transition(state: str, action: str, role: str, *, by_mail: bool = False) -> tuple[str, tuple[Finding, ...]]:
    """Return (new_state, findings); an illegal move keeps the state and blocks."""
    if role == ISSUER and action in ("blank_void", "paper_return"):
        return state, (finding("INV-R06", BLOCK, "开票员无空白作废与纸质发票退回权限。"),)
    target = _SEGMENT_MOVES.get((state, action, role))
    if target is None:
        message = ("已分配给开票员的号段须先申请退回并经领票员审核入库。" if state in (SEG_ASSIGNED, SEG_RETURN_PENDING)
                   else "当前号段状态或角色不允许该操作。")
        return state, (finding("INV-R06", BLOCK, message, state=state, action=action, role=role),)
    notes = ()
    if action == "paper_return" and by_mail:
        notes = (finding("INV-R06", WARN, "邮寄退回存在丢失风险，由纳税人自担。"),)
    return target, notes
