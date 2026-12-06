"""Blue-letter pre-issuance gate INV-B01..B09 (pure Decimal, no I/O).

Callers (template export now, the AUTO-02 draft flow and MCP tools later) must
run ``check_blue_draft`` and refuse to continue while any finding is BLOCK.
Unknown facts are never guessed: a missing credit basis, taxpayer status or
specific-business element list blocks instead of passing.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from invoice_hub.invoicing.explanations import BLOCK, INFO, WARN, Finding, blocked, finding

TOLERANCE = Decimal("0.01")
CENT = Decimal("0.01")
INVOICE_TYPES = ("special", "ordinary")  # 增值税专用发票 / 普通发票
PRICE_MODES = ("tax_inclusive", "tax_exclusive")
RATE_KINDS = ("taxable", "exempt", "non_taxable", "zero_rate")
CREDIT_BASES = ("total_with_tax", "amount_without_tax")
TAXPAYER_STATUSES = ("general", "transfer_registered", "small_scale")
_CODE = re.compile(r"\d{19}")

# Only the travel element list is spelled out in the design source. Any other
# specific business blocks until its list is reviewed and added here.
SPECIFIC_ELEMENTS: dict[str, tuple[str, ...]] = {
    "旅客运输": ("出行人", "出行日期", "证件类型", "证件号码", "出发地", "到达地", "交通工具类型", "等级"),
}


def to_decimal(value, name="金额") -> Decimal:
    """Accept Decimal/int/str only; floats would silently lose cents."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError(f"{name}不能使用浮点数")
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name}不是有效数字") from None
    if not result.is_finite():
        raise ValueError(f"{name}不是有效数字")
    return result


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class DraftLine:
    line_no: int
    item_name: str
    tax_code: str
    rate_kind: str
    amount: Decimal
    tax_amount: Decimal
    tax_rate: Decimal | None = None  # fraction, e.g. Decimal("0.13"); 0 for zero_rate
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    spec: str = ""
    unit: str = ""
    preferential_policy: str = ""  # 优惠政策类型; required whenever a preference is used
    uses_preferential: bool = False
    discount_of: int | None = None  # line_no of the goods line this discount binds to
    price_mode: str | None = None  # None inherits the draft; a different value is a conflict


@dataclass(frozen=True)
class BlueDraft:
    invoice_type: str
    price_mode: str
    lines: tuple[DraftLine, ...]
    available_credit: Decimal | None = None  # 当月可用发票额度；None = unknown
    credit_basis: str | None = None
    taxpayer_status: str | None = None
    apply_original_rate: bool = False
    specific_business: str = ""
    registered_specific_businesses: frozenset[str] = frozenset()
    specific_elements: dict = field(default_factory=dict)
    code_short_names: dict | None = None  # signed code tree {19-digit code: 简称}; None = not provided


@dataclass(frozen=True)
class GateResult:
    findings: tuple[Finding, ...]

    @property
    def blocked(self) -> bool:
        return blocked(self.findings)

    def as_dict(self) -> dict:
        return {"blocked": self.blocked, "findings": [item.as_dict() for item in self.findings]}


def line_total(line: DraftLine, price_mode: str) -> Decimal:
    """价税合计 contribution of one line under the draft price mode."""
    return line.amount if price_mode == "tax_inclusive" else line.amount + line.tax_amount


def draft_totals(draft: BlueDraft) -> dict[str, Decimal]:
    total = sum((line_total(line, draft.price_mode) for line in draft.lines), Decimal("0"))
    tax = sum((line.tax_amount for line in draft.lines), Decimal("0"))
    return {"total_with_tax": total, "tax": tax, "amount_without_tax": total - tax}


def _b01(draft, out):
    if draft.invoice_type != "special":
        return
    for line in draft.lines:
        if line.rate_kind in ("exempt", "non_taxable", "zero_rate"):
            out.append(finding("INV-B01", BLOCK, "增值税专用发票不能开具免税、不征税或零税率项目，请改开普通发票或核实应税口径。",
                               line.line_no, rate_kind=line.rate_kind))


def _b02(draft, out):
    for line in draft.lines:
        if not _CODE.fullmatch(line.tax_code or ""):
            out.append(finding("INV-B02", BLOCK, "税收分类编码必须是 19 位数字。", line.line_no))
            continue
        head = line.tax_code[0]
        if line.rate_kind == "exempt" and head == "6":
            out.append(finding("INV-B02", BLOCK, "6 开头（未发生销售行为的不征税项目）编码不能选择免税。", line.line_no))
        elif line.rate_kind == "exempt" and head not in "12345":
            out.append(finding("INV-B02", BLOCK, "只有 1–5 开头的编码可以选择免税优惠。", line.line_no, code_head=head))
        if (line.rate_kind == "exempt" or line.uses_preferential) and not line.preferential_policy.strip():
            out.append(finding("INV-B02", BLOCK, "使用优惠政策时必须指定优惠政策类型。", line.line_no))


def _b03(draft, out):
    if draft.available_credit is None:
        out.append(finding("INV-B03", BLOCK, "未提供当月可用发票额度，不能确认本次可开。"))
        return
    if draft.credit_basis not in CREDIT_BASES:
        out.append(finding("INV-B03", BLOCK, "未确认额度计算口径（含税或除税），请按电税现行口径核对后再校验。"))
        return
    needed = draft_totals(draft)[draft.credit_basis]
    if needed > draft.available_credit:
        out.append(finding("INV-B03", BLOCK, "本次待开金额超过当月可用发票额度，需走人工调增。",
                           needed=str(needed), available=str(draft.available_credit),
                           shortfall=str(needed - draft.available_credit),
                           materials=["购销合同", "固定资产清单"],
                           procedure=["发起", "录入", "审核", "反馈", "查询"]))


def _b04(draft, out):
    business = draft.specific_business.strip()
    if not business:
        return
    if business not in draft.registered_specific_businesses:
        out.append(finding("INV-B04", BLOCK, f"纳税人未登记「{business}」特定业务类别，不能开具该特定要素发票。"))
    required = SPECIFIC_ELEMENTS.get(business)
    if required is None:
        out.append(finding("INV-B04", BLOCK, f"「{business}」的法定要素清单尚未收录复核，请人工核对后开具。"))
        return
    missing = [name for name in required if not str(draft.specific_elements.get(name) or "").strip()]
    if missing:
        out.append(finding("INV-B04", BLOCK, "特定业务必填要素缺失：" + "、".join(missing), missing=missing))


def _expected_tax(line, price_mode):
    rate = line.tax_rate or Decimal("0")
    if line.rate_kind != "taxable":
        return Decimal("0")
    if price_mode == "tax_inclusive":
        return line.amount * rate / (1 + rate)
    return line.amount * rate


def _b05(draft, out):
    by_no = {line.line_no: line for line in draft.lines}
    for line in draft.lines:
        if line.price_mode is not None and line.price_mode != draft.price_mode:
            out.append(finding("INV-B05", BLOCK, "整张发票须统一含税或不含税口径，本行口径与整票不一致。", line.line_no))
        if line.quantity is not None and line.unit_price is not None:
            diff = abs(line.quantity * line.unit_price - line.amount)
            if diff > TOLERANCE:
                out.append(finding("INV-B05", BLOCK, "数量×单价与金额相差超过 0.01。", line.line_no, difference=str(diff)))
        diff = abs(_expected_tax(line, draft.price_mode) - line.tax_amount)
        if diff > TOLERANCE:
            out.append(finding("INV-B05", BLOCK, "税额与金额×税率相差超过 0.01。", line.line_no, difference=str(diff)))
        if line.discount_of is None:
            if line.amount < 0:
                out.append(finding("INV-B05", BLOCK, "负数金额行必须作为折扣行绑定被折扣商品行。", line.line_no))
            continue
        target = by_no.get(line.discount_of)
        if target is None or target.discount_of is not None or target.line_no == line.line_no:
            out.append(finding("INV-B05", BLOCK, "折扣行未绑定有效的被折扣商品行。", line.line_no))
            continue
        if line.amount >= 0 or -line.amount > target.amount:
            out.append(finding("INV-B05", BLOCK, "折扣金额须为负数且不超过被折扣行金额。", line.line_no))
        if (line.rate_kind, line.tax_rate) != (target.rate_kind, target.tax_rate):
            out.append(finding("INV-B05", BLOCK, "折扣行税率须与被折扣行一致。", line.line_no))


def _b06(draft, out):
    goods = [line for line in draft.lines if line.discount_of is None]
    rates = {(line.rate_kind, line.tax_rate) for line in goods}
    if len(rates) > 1:
        out.append(finding("INV-B06", WARN, "同一张发票存在多个税率或征免口径，请逐行确认税率依据。",
                           rates=sorted(f"{kind}:{rate}" for kind, rate in rates)))
    repeated = Counter((line.item_name, line.spec, line.unit) for line in goods)
    for (name, spec, unit), count in sorted(repeated.items()):
        if count > 1:
            out.append(finding("INV-B06", WARN, f"品名「{name}」重复出现 {count} 行，请确认是否录入重复。",
                               item_name=name, spec=spec, unit=unit))
    if draft.code_short_names is None:
        out.append(finding("INV-B06", INFO, "未提供已签署的税收分类编码树，未校验分类简称。"))
        return
    for line in goods:
        short = draft.code_short_names.get(line.tax_code)
        if short is None:
            out.append(finding("INV-B06", WARN, "编码不在已签署编码树中，请核对是否为最新编码。", line.line_no))
        elif not line.item_name.startswith(f"*{short}*"):
            out.append(finding("INV-B06", WARN, f"品名分类简称与编码树「{short}」不一致。", line.line_no, expected=short))


def _b08(draft, out):
    if not draft.apply_original_rate:
        return
    if draft.taxpayer_status not in TAXPAYER_STATUSES:
        out.append(finding("INV-B08", BLOCK, "纳税人身份未确认，不能判断原适用税率开票资格。"))
    elif draft.taxpayer_status not in ("general", "transfer_registered"):
        out.append(finding("INV-B08", BLOCK, "仅增值税一般纳税人及转登记纳税人可申请原适用税率开票。"))


def _structure(draft, out):
    if draft.invoice_type not in INVOICE_TYPES or draft.price_mode not in PRICE_MODES:
        out.append(finding("INV-INPUT", BLOCK, "发票类型或含税口径无效。"))
        return False
    if not draft.lines:
        out.append(finding("INV-INPUT", BLOCK, "待开发票没有明细行。"))
        return False
    numbers = [line.line_no for line in draft.lines]
    if len(set(numbers)) != len(numbers):
        out.append(finding("INV-INPUT", BLOCK, "明细行号重复。"))
        return False
    ok = True
    for line in draft.lines:
        try:
            for name in ("amount", "tax_amount", "tax_rate", "quantity", "unit_price"):
                value = getattr(line, name)
                if value is not None:
                    to_decimal(value, name)
                    if not isinstance(value, Decimal):
                        raise ValueError(f"{name}须为 Decimal")
        except ValueError as exc:
            out.append(finding("INV-INPUT", BLOCK, str(exc), line.line_no))
            ok = False
            continue
        if not line.item_name.strip() or line.rate_kind not in RATE_KINDS:
            out.append(finding("INV-INPUT", BLOCK, "品名为空或征免口径无效。", line.line_no))
            ok = False
        elif line.rate_kind == "taxable" and (line.tax_rate is None or not Decimal("0") < line.tax_rate < 1):
            out.append(finding("INV-INPUT", BLOCK, "应税行须提供 0 到 1 之间的税率。", line.line_no))
            ok = False
    if draft.available_credit is not None and not isinstance(draft.available_credit, Decimal):
        out.append(finding("INV-INPUT", BLOCK, "可用额度须为 Decimal。"))
        ok = False
    return ok


def check_blue_draft(draft: BlueDraft) -> GateResult:
    out: list[Finding] = []
    if _structure(draft, out):
        for rule in (_b01, _b02, _b03, _b04, _b05, _b06, _b08):
            rule(draft, out)
    return GateResult(tuple(out))


# --- INV-B07: deletion guards for 附加要素 and 项目/客户分类 ---------------------

def check_element_deletion(element_id: str, referencing_templates) -> GateResult:
    refs = sorted(set(referencing_templates or ()))
    if refs:
        return GateResult((finding("INV-B07", BLOCK, "该附加要素仍被备注栏场景模板引用，请先解除引用再删除。",
                                   element_id=element_id, templates=refs),))
    return GateResult(())


def check_category_deletion(category: str, descendants, confirmed: bool) -> GateResult:
    children = sorted(set(descendants or ()))
    if children and not confirmed:
        return GateResult((finding("INV-B07", BLOCK, f"删除「{category}」会级联删除其下 {len(children)} 个子项，需二次确认。",
                                   descendants=children),))
    return GateResult(())


# --- INV-B09: one invoice, several delivered formats ---------------------------

FORMAT_PRIORITY = ("xml", "ofd", "pdf")


def group_delivered_formats(files) -> tuple[dict[str, dict], tuple[Finding, ...]]:
    """Group (invoice_number, format, reference) by number; XML is the primary record.

    Returns ``{number: {"primary": ref, "formats": {fmt: ref}}}``. A second file
    of the same format for one number is reported instead of overwriting.
    """
    groups: dict[str, dict] = {}
    out: list[Finding] = []
    for number, fmt, ref in files:
        number = str(number or "").strip()
        fmt = str(fmt or "").lower().lstrip(".")
        if not number or fmt not in FORMAT_PRIORITY:
            out.append(finding("INV-INPUT", WARN, "文件缺少票号或不是 XML/PDF/OFD，未参与去重。", reference=str(ref)))
            continue
        formats = groups.setdefault(number, {"formats": {}})["formats"]
        if fmt in formats and formats[fmt] != ref:
            out.append(finding("INV-B09", WARN, f"票号 {number} 出现多份 {fmt.upper()} 文件，请人工核对。",
                               invoice_number=number, references=[str(formats[fmt]), str(ref)]))
            continue
        formats[fmt] = ref
    for group in groups.values():
        group["primary"] = next(group["formats"][fmt] for fmt in FORMAT_PRIORITY if fmt in group["formats"])
    return groups, tuple(out)
