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

from invoice_hub.invoicing.explanations import (
    BLOCK,
    INFO,
    WARN,
    Finding,
    blocked,
    finding,
)

TOLERANCE = Decimal("0.01")
CENT = Decimal("0.01")
INVOICE_TYPES = ("special", "ordinary")  # 增值税专用发票 / 普通发票
PRICE_MODES = ("tax_inclusive", "tax_exclusive")
RATE_KINDS = ("taxable", "exempt", "non_taxable", "zero_rate")
CREDIT_BASES = ("total_with_tax", "amount_without_tax")
TAXPAYER_STATUSES = ("general", "transfer_registered", "small_scale")
_CODE = re.compile(r"\d{19}")
_DATE_8 = re.compile(r"\d{8}")
_DATE_12 = re.compile(r"\d{12}")
_YM_6 = re.compile(r"\d{4}-\d{2}")

# Verified from official templates pt:20260401 (Sheet 3) & mx;20250501 (Sheet 2).
# Canonical keys match the official sheet headers; legacy aliases remain mapped so
# existing callers do not break. Unlisted specific businesses (e.g. 成品油/稀土)
# still block until their official element schema is reviewed and added.
SPECIFIC_BUSINESS_ALIASES: dict[str, str] = {
    "旅客运输": "旅客运输服务",
    "不动产租赁": "不动产经营租赁服务",
    "保险机构代收车船税": "代收车船税",
}

SPECIFIC_ELEMENTS: dict[str, tuple[str, ...]] = {
    "建筑服务": ("建筑服务发生地", "发生地详细地址", "建筑项目名称", "跨地市标志"),
    "货物运输服务": ("起运地", "到达地", "运输工具种类", "运输工具牌号", "运输货物名称"),
    "不动产销售": ("不动产地址", "不动产详细地址", "跨地市标志", "面积单位"),
    "不动产经营租赁服务": (
        "产权证书/不动产权证号码", "不动产地址", "不动产详细地址",
        "租赁期起", "租赁期止", "跨地市标志", "面积单位",
    ),
    "代收车船税": (
        "保险单号", "车牌号/船舶登记号", "税款所属期起", "税款所属期止",
        "代收车船税金额", "滞纳金金额", "金额合计", "车辆识别代码/车架号码",
    ),
    "旅客运输服务": ("出行人", "出行人证件类型", "出行人证件号码", "出行日期", "出发地", "到达地", "交通工具类型"),
    "旅客运输": ("出行人", "出行日期", "证件类型", "证件号码", "出发地", "到达地", "交通工具类型", "等级"),
    "拖拉机和联合收割机": ("是否用于办理拖拉机和联合收割机登记",),
}

# Official dropdown enums from pt:20260401 & mx;20250501 (DataValidation lists).
BATCH_SPECIFIC_BUSINESSES: frozenset[str] = frozenset({
    "成品油", "稀土", "建筑服务", "货物运输服务", "不动产销售", "不动产经营租赁服务",
    "代收车船税", "旅客运输服务", "自产农产品销售", "拖拉机和联合收割机", "机动车",
    "农产品收购", "光伏收购", "卷烟", "专票农产品", "电子烟", "白酒", "报废产品收购",
})
DETAIL_IMPORT_ALLOWED_BUSINESSES: frozenset[str] = frozenset({
    "", "货物运输服务", "自产农产品销售", "农产品收购", "不动产经营租赁服务",
    "白酒", "报废产品收购", "卷烟", "电子烟", "不动产销售",
})
ACQUISITION_BUSINESSES: frozenset[str] = frozenset({"农产品收购", "光伏收购", "报废产品收购"})
FREIGHT_VEHICLE_TYPES: frozenset[str] = frozenset({
    "铁路运输", "公路运输", "水路运输", "航空运输", "管道运输", "其他运输工具",
})
PASSENGER_TRANSPORT_TYPES: frozenset[str] = frozenset({
    "飞机", "火车", "长途汽车", "公共交通", "出租车", "汽车", "船舶", "其他",
})
PASSENGER_GRADES_BY_TRANSPORT: dict[str, frozenset[str]] = {
    "火车": frozenset({"一等座", "二等座", "软席（软座、软卧）", "硬席（硬座、硬卧）", "无座", "其他"}),
    "飞机": frozenset({"经济舱", "头等舱", "公务舱", "其他"}),
    "船舶": frozenset({"一等舱", "二等舱", "三等舱", "其他"}),
}
COAL_TAX_CODES: frozenset[str] = frozenset({
    "1020101000000000000",  # 原煤
    "1020102000000000000",  # 洗煤
    "1020199000000000000",  # 其他煤炭采选产品
})
COAL_TYPES: frozenset[str] = frozenset({
    "政府保供煤", "长协煤-协议期不足半年", "长协煤-协议期在半年至一年之间",
    "长协煤-协议期在一年至两年之间", "长协煤-协议期在两年以上", "市场煤",
})
COAL_METRIC_THRESHOLD = Decimal("10000000")
SCRAP_VEHICLE_TAX_CODES: frozenset[str] = frozenset({
    "1110700000000000000", "1110701000000000000",
    "1110702000000000000", "1110799000000000000",
})
SCRAP_SALE_TYPES: frozenset[str] = frozenset({
    "销售自己使用过的报废产品", "销售收购的报废产品",
})
HOURLY_LEASE_TAX_CODE = "3040502020200000000"
CIGARETTE_UNITS: frozenset[str] = frozenset({"万支", "标准条", "支"})
DETAIL_WARN_ROWS = 2000
DETAIL_HARD_MAX_ROWS = 5000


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
    immediate_refund_type: str = ""  # 即征即退类型（pt:20260401 Sheet 2）
    coal_type: str = ""  # 煤炭种类（煤炭三类商编必填）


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
    # Official template pt:20260401 / mx;20250501 optional business fields
    differential_tax: bool = False  # 差额开具（批量导入不支持）
    reduced_collection: bool = False  # 减按开具（批量导入不支持）
    tax_service_agency: bool = False  # 是否开具涉税专业服务发票品目
    tax_service_protocol: str = ""  # 涉税专业服务协议编号（限20字符）
    coal_calorific_value: str = ""  # 每千克煤炭发热量（千卡，限5字符）
    coal_total_sulfur: str = ""  # 干基全硫（%，保留2位小数，限6字符）
    coal_volatile_matter: str = ""  # 干燥无灰基挥发分（%，保留2位小数，限6字符）
    waive_1pct_reason: str = ""  # 放弃享受减按1%征收率原因
    extra_elements: tuple[tuple[str, str], ...] = ()  # 4-附加要素信息 (名称, 内容)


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


def normalize_specific_business(business: str) -> str:
    cleaned = str(business or "").strip()
    return SPECIFIC_BUSINESS_ALIASES.get(cleaned, cleaned)


def _elem(elements: dict, *keys: str) -> str:
    for key in keys:
        val = str(elements.get(key) or "").strip()
        if val:
            return val
    return ""


def _b04(draft, out):
    raw_business = draft.specific_business.strip()
    if not raw_business:
        return
    business = normalize_specific_business(raw_business)
    registered = {normalize_specific_business(item) for item in draft.registered_specific_businesses}
    if business not in registered and raw_business not in draft.registered_specific_businesses:
        out.append(finding("INV-B04", BLOCK, f"纳税人未登记「{raw_business}」特定业务类别，不能开具该特定要素发票。"))
    # These specific businesses carry their rules in _b10 / Sheet 1-2 rather than Sheet 3.
    if business in ("自产农产品销售", "农产品收购", "光伏收购", "报废产品收购", "白酒", "卷烟", "电子烟", "专票农产品"):
        return
    required = SPECIFIC_ELEMENTS.get(business)
    if required is None:
        out.append(finding("INV-B04", BLOCK, f"「{raw_business}」的法定要素清单尚未收录复核，请人工核对后开具。"))
        return
    elems = draft.specific_elements or {}
    # Accept both official headers and legacy short keys for passenger transport.
    alias_lookup = {
        "出行人证件类型": ("出行人证件类型", "证件类型"),
        "出行人证件号码": ("出行人证件号码", "证件号码"),
    }
    missing = [name for name in required if not _elem(elems, *alias_lookup.get(name, (name,)))]
    if business == "旅客运输服务":
        transport = _elem(elems, "交通工具类型")
        if transport and transport not in PASSENGER_TRANSPORT_TYPES:
            out.append(finding("INV-B04", BLOCK, f"旅客运输交通工具类型「{transport}」不在官方允许列表中。",
                               transport_type=transport))
        grade = _elem(elems, "等级")
        allowed_grades = PASSENGER_GRADES_BY_TRANSPORT.get(transport)
        if allowed_grades is not None:
            if not grade:
                missing.append("等级")
            elif grade not in allowed_grades:
                out.append(finding("INV-B04", BLOCK, f"{transport}的等级「{grade}」不在官方允许列表中。",
                                   transport_type=transport, grade=grade))
        elif raw_business == "旅客运输" and not transport and not grade:
            # Preserve legacy strict check when caller uses legacy label with incomplete elements.
            missing.append("等级")
    if missing:
        out.append(finding("INV-B04", BLOCK, "特定业务必填要素缺失：" + "、".join(missing), missing=missing))
        return

    # Conditional cross-field checks verified from pt:20260401 Sheet 3 & mx;20250501 Sheet 2.
    if business == "建筑服务":
        cross = _elem(elems, "跨地市标志")
        report_no = _elem(elems, "跨区域涉税事项报验管理编号")
        if cross not in ("是", "否"):
            out.append(finding("INV-B04", BLOCK, "建筑服务「跨地市标志」须填「是」或「否」。"))
        elif cross == "是" and not report_no:
            out.append(finding("INV-B04", BLOCK, "建筑服务跨地市标志为「是」时，必填「跨区域涉税事项报验管理编号」。"))
        elif cross == "否" and report_no:
            out.append(finding("INV-B04", BLOCK, "建筑服务跨地市标志为「否」时，不可填写「跨区域涉税事项报验管理编号」。"))
        if len(_elem(elems, "建筑服务发生地")) + len(_elem(elems, "发生地详细地址")) > 120:
            out.append(finding("INV-B04", BLOCK, "建筑服务发生地与详细地址合计不得超过 120 字符。"))
    elif business == "货物运输服务":
        vtype = _elem(elems, "运输工具种类")
        if vtype not in FREIGHT_VEHICLE_TYPES:
            out.append(finding("INV-B04", BLOCK, f"货物运输工具种类「{vtype}」不在官方允许列表中。", vehicle_type=vtype))
    elif business == "不动产销售":
        if len(_elem(elems, "不动产地址")) + len(_elem(elems, "不动产详细地址")) > 120:
            out.append(finding("INV-B04", BLOCK, "不动产地址与详细地址合计不得超过 120 字符。"))
        if _elem(elems, "核定计税价格") and not _elem(elems, "实际成交含税金额"):
            out.append(finding("INV-B04", BLOCK, "按核定计税价格征税的不动产销售必须填写「实际成交含税金额」。"))
    elif business == "不动产经营租赁服务":
        if len(_elem(elems, "不动产地址")) + len(_elem(elems, "不动产详细地址")) > 120:
            out.append(finding("INV-B04", BLOCK, "不动产地址与详细地址合计不得超过 120 字符。"))
        start_s, end_s = _elem(elems, "租赁期起"), _elem(elems, "租赁期止")
        needs_minute = any(line.tax_code == HOURLY_LEASE_TAX_CODE for line in draft.lines)
        pattern = _DATE_12 if needs_minute else _DATE_8
        fmt_hint = "YYYYMMDDHHMM（12位）" if needs_minute else "YYYYMMDD（8位）"
        if not pattern.fullmatch(start_s) or not pattern.fullmatch(end_s):
            out.append(finding("INV-B04", BLOCK, f"不动产租赁期起止格式须为 {fmt_hint}。"))
        elif end_s < start_s:
            out.append(finding("INV-B04", BLOCK, "不动产租赁期止必须大于等于租赁期起。"))
    elif business == "代收车船税":
        start_s, end_s = _elem(elems, "税款所属期起"), _elem(elems, "税款所属期止")
        if not _YM_6.fullmatch(start_s) or not _YM_6.fullmatch(end_s):
            out.append(finding("INV-B04", BLOCK, "代收车船税所属期起止格式须为 YYYY-MM。"))
        elif end_s < start_s:
            out.append(finding("INV-B04", BLOCK, "代收车船税所属期止必须大于等于税款所属期起。"))
    elif business == "拖拉机和联合收割机":
        reg = _elem(elems, "是否用于办理拖拉机和联合收割机登记")
        engine = _elem(elems, "发动机号码")
        chassis = _elem(elems, "底盘号/机架号")
        if reg not in ("是", "否"):
            out.append(finding("INV-B04", BLOCK, "「是否用于办理拖拉机和联合收割机登记」须填「是」或「否」。"))
        elif reg == "是" and not (engine or chassis):
            out.append(finding("INV-B04", BLOCK, "用于办理登记时，「发动机号码」和「底盘号/机架号」至少填写一项。"))
        elif reg == "否" and (engine or chassis):
            out.append(finding("INV-B04", BLOCK, "不用于办理登记时，「发动机号码」和「底盘号/机架号」均不可填写。"))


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


def _b10(draft, out):
    """Official template pt:20260401 & mx;20250501 row limits and industry checks."""
    goods = [line for line in draft.lines if line.discount_of is None]
    if len(draft.lines) > DETAIL_HARD_MAX_ROWS:
        out.append(finding("INV-B10", BLOCK, f"单张发票明细行数（{len(draft.lines)}）超过官方硬上限 {DETAIL_HARD_MAX_ROWS} 行，无法开具。",
                           row_count=len(draft.lines), limit=DETAIL_HARD_MAX_ROWS))
    elif len(draft.lines) > DETAIL_WARN_ROWS:
        out.append(finding("INV-B10", WARN, f"单张发票明细行数（{len(draft.lines)}）超过 {DETAIL_WARN_ROWS} 行，电税导入可能发生服务器异常，建议拆票。",
                           row_count=len(draft.lines), warn_limit=DETAIL_WARN_ROWS))

    business = normalize_specific_business(draft.specific_business)
    if business in ("自产农产品销售", "农产品收购"):
        for line in goods:
            is_zero_exempt = (line.rate_kind == "exempt" or line.tax_rate == Decimal("0")) and line.preferential_policy == "免税"
            if not is_zero_exempt:
                out.append(finding("INV-B10", BLOCK, f"「{business}」明细须税率为 0 且优惠政策类型选择「免税」。", line.line_no))
    elif business == "电子烟":
        for line in goods:
            qty_ok = line.quantity is not None and line.quantity > 0 and line.quantity == line.quantity.to_integral_value()
            if line.unit != "盒" or line.unit_price is None or not qty_ok:
                out.append(finding("INV-B10", BLOCK, "电子烟明细单位须为「盒」，单价不可空，且数量须为大于 0 的整数。", line.line_no))
    elif business == "卷烟":
        for line in goods:
            if line.unit not in CIGARETTE_UNITS or line.quantity is None or line.unit_price is None:
                out.append(finding("INV-B10", BLOCK, "卷烟明细单位须为「万支」「标准条」或「支」，且数量与单价不可为空。", line.line_no))

    coal_lines = [line for line in goods if line.tax_code in COAL_TAX_CODES]
    for line in coal_lines:
        if line.coal_type not in COAL_TYPES:
            out.append(finding("INV-B10", BLOCK, "原煤/洗煤/其他煤炭采选产品编码必须选择官方「煤炭种类」。", line.line_no))
    coal_metrics = (draft.coal_calorific_value.strip(), draft.coal_total_sulfur.strip(), draft.coal_volatile_matter.strip())
    if coal_lines:
        coal_total = sum((line.amount for line in coal_lines), Decimal("0"))
        if coal_total >= COAL_METRIC_THRESHOLD and not all(coal_metrics):
            out.append(finding("INV-B10", BLOCK, "单张发票煤炭销售金额达 1000 万元及以上时，必填发热量、干基全硫与干燥无灰基挥发分。",
                               coal_total=str(coal_total)))
        elif coal_total < COAL_METRIC_THRESHOLD and any(coal_metrics):
            out.append(finding("INV-B10", BLOCK, "单张发票煤炭销售金额未达 1000 万元时，不可填写发热量/干基全硫/挥发分。",
                               coal_total=str(coal_total)))
    elif any(coal_metrics):
        out.append(finding("INV-B10", BLOCK, "非煤炭开票不可填写煤炭发热量/干基全硫/挥发分。"))

    if draft.tax_service_agency:
        proto = draft.tax_service_protocol.strip()
        if not proto or len(proto) > 20:
            out.append(finding("INV-B10", BLOCK, "开具涉税专业服务发票品目时，须填写不超过 20 字符的「涉税专业服务协议编号」。"))

    for name, content in draft.extra_elements:
        name_s, content_s = str(name or "").strip(), str(content or "").strip()
        if not name_s or not content_s:
            out.append(finding("INV-B10", BLOCK, "附加要素名称与内容均不可为空。"))
        elif name_s == "备注":
            out.append(finding("INV-B10", BLOCK, "附加要素名称不可命名为「备注」（备注请在发票基本信息栏填写）。"))
        elif len(name_s) > 50 or len(content_s) > 300:
            out.append(finding("INV-B10", BLOCK, "附加要素名称限 50 字符、内容限 300 字符。", element_name=name_s))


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
        for rule in (_b01, _b02, _b03, _b04, _b05, _b06, _b08, _b10):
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
