"""Fill a user-supplied blank official e-tax Excel template (in-place, read-back verified).

The repository never ships official e-tax binary workbooks. The user downloads a
blank template from the e-tax portal and supplies its bytes here; we preserve
all hidden version/dictionary sheets and Excel DataValidation rules intact,
locate columns dynamically by header name (plus Row-1 section merges for
duplicate headers in specific-business sheets), enforce INV-B01..B10 and
template-specific constraints, write cells, and verify every written cell by
re-loading the saved bytes before returning.

Supported layouts:
1. Official batch-issuance multi-sheet template (e.g. ``excelVersion = pt:20260401``):
   ``1-发票基本信息`` + ``2-发票明细信息`` + optional ``3-特定业务信息`` / ``4-附加要素信息``.
2. Official blue-detail import template (e.g. ``excelVersion = mx;20250501``):
   ``1-明细模板`` + optional ``2-特定业务信息``.
3. Generic single-sheet templates (backward-compatible dynamic header mapping).

Output is returned as bytes; placing the file is the caller's job. Nothing in
this module submits or issues an invoice.
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from invoice_hub.invoicing.explanations import Finding, finding
from invoice_hub.invoicing.rules import (
    ACQUISITION_BUSINESSES,
    DETAIL_HARD_MAX_ROWS,
    DETAIL_IMPORT_ALLOWED_BUSINESSES,
    SCRAP_SALE_TYPES,
    SCRAP_VEHICLE_TAX_CODES,
    BlueDraft,
    check_blue_draft,
    draft_totals,
    normalize_specific_business,
)

MAX_TEMPLATE_BYTES = 10 * 1024 * 1024
MAX_HEADER_SCAN_ROWS = 30
MAX_ROWS = 10_000
EXCEL_DIGITS = 15  # Excel stores IEEE doubles; more significant digits would be silently lost
OFFICIAL_MAX_DECIMALS = 13  # Official templates allow up to 13 decimal places for qty/unit_price
_SHORT_CAT_PREFIX = re.compile(r"^\*[^*]+\*")


@dataclass(frozen=True)
class FieldSpec:
    key: str
    labels: tuple[str, ...]
    kind: str = "text"  # text | money | decimal | rate | code19
    required: bool = False
    max_len: int | None = None


_LINE_FIELDS = (
    FieldSpec("item_name", ("项目名称", "货物或应税劳务、服务名称", "商品名称"), required=True, max_len=100),
    FieldSpec("tax_code", ("商品和服务税收分类编码", "商品和服务税收编码", "税收分类编码"), "code19", required=True, max_len=20),
    FieldSpec("spec", ("规格型号",), max_len=40),
    FieldSpec("unit", ("单位",), max_len=22),
    FieldSpec("quantity", ("数量", "商品数量"), "decimal", max_len=16),
    FieldSpec("unit_price", ("单价", "商品单价"), "decimal", max_len=16),
    FieldSpec("amount", ("金额",), "money", required=True, max_len=18),
    FieldSpec("tax_rate", ("税率", "税率/征收率", "征收率"), "rate", required=True, max_len=8),
    FieldSpec("tax_amount", ("税额",), "money"),
    FieldSpec("discount_amount", ("折扣金额",), "money", max_len=18),
    FieldSpec("uses_preferential", ("是否使用优惠政策",), max_len=2),
    FieldSpec("preferential_policy", ("优惠政策类型",), max_len=15),
    FieldSpec("immediate_refund_type", ("即征即退类型",), max_len=46),
    FieldSpec("coal_type", ("煤炭种类",), max_len=15),
    FieldSpec("tax_service_agency", ("是否开具涉税专业服务发票品目",), max_len=2),
    FieldSpec("tax_service_protocol", ("涉税专业服务协议编号",), max_len=20),
)

_BATCH_HEADER_FIELDS = (
    FieldSpec("serial", ("发票流水号",), required=True, max_len=20),
    FieldSpec("invoice_type", ("发票类型",), required=True, max_len=10),
    FieldSpec("specific_business", ("特定业务类型",), max_len=10),
    FieldSpec("price_inclusive", ("是否含税",), required=True, max_len=2),
    FieldSpec("buyer_is_natural_person", ("受票方自然人标识",), max_len=2),
    FieldSpec("buyer_name", ("购买方名称",), required=True, max_len=100),
    FieldSpec("buyer_tax_id", ("购买方纳税人识别号",), max_len=20),
    FieldSpec("buyer_id_type", ("购买方证件类型",), max_len=40),
    FieldSpec("buyer_id_number", ("购买方证件号码",), max_len=30),
    FieldSpec("buyer_nationality", ("购买方国籍（或地区）", "购买方国籍(或地区)"), max_len=40),
    FieldSpec("buyer_address", ("购买方地址",), max_len=100),
    FieldSpec("buyer_detail_address", ("购买方详细地址（报废产品收购必填）", "购买方详细地址(报废产品收购必填)"), max_len=100),
    FieldSpec("buyer_phone", ("购买方电话",), max_len=50),
    FieldSpec("buyer_bank", ("购买方开户银行",), max_len=100),
    FieldSpec("buyer_bank_account", ("购买方银行账号",), max_len=100),
    FieldSpec("show_buyer_info", ("是否展示购买方地址电话银行账号",), max_len=20),
    FieldSpec("tax_service_agency", ("是否开具涉税专业服务发票品目",), max_len=2),
    FieldSpec("tax_service_protocol", ("涉税专业服务协议编号",), max_len=20),
    FieldSpec("remark", ("备注",), max_len=230),
    FieldSpec("scrap_sale_type", ("报废产品销售类型",), max_len=24),
    FieldSpec("coal_calorific_value", ("每千克煤炭发热量",), max_len=5),
    FieldSpec("coal_total_sulfur", ("干基全硫",), max_len=6),
    FieldSpec("coal_volatile_matter", ("干燥无灰基挥发分",), max_len=6),
    FieldSpec("seller_bank", ("销售方开户行",), max_len=100),
    FieldSpec("seller_bank_account", ("销售方银行账号",), max_len=60),
    FieldSpec("show_seller_info", ("是否展示销售方地址电话银行账号",), max_len=20),
    FieldSpec("buyer_email", ("购买方邮箱",), max_len=72),
    FieldSpec("agent_name", ("购买方经办人姓名",), max_len=150),
    FieldSpec("agent_id_type", ("购买方经办人证件类型",), max_len=40),
    FieldSpec("agent_id_number", ("购买方经办人证件号码",), max_len=30),
    FieldSpec("agent_nationality", ("经办人国籍(地区)", "经办人国籍（地区）"), max_len=40),
    FieldSpec("agent_tax_id", ("经办人自然人纳税人识别号",), max_len=20),
    FieldSpec("waive_1pct_reason", ("放弃享受减按1%征收率原因",), max_len=100),
    FieldSpec("payee", ("收款人",), max_len=16),
    FieldSpec("reviewer", ("复核人",), max_len=16),
)

_BATCH_DETAIL_FIELDS = (
    FieldSpec("serial", ("发票流水号",), required=True, max_len=20),
    FieldSpec("item_name", ("项目名称",), required=True, max_len=100),
    FieldSpec("tax_code", ("商品和服务税收编码", "商品和服务税收分类编码", "税收分类编码"), "code19", required=True, max_len=20),
    FieldSpec("spec", ("规格型号",), max_len=40),
    FieldSpec("unit", ("单位",), max_len=22),
    FieldSpec("quantity", ("数量", "商品数量"), "decimal", max_len=16),
    FieldSpec("unit_price", ("单价", "商品单价"), "decimal", max_len=16),
    FieldSpec("amount", ("金额",), "money", required=True, max_len=16),
    FieldSpec("tax_rate", ("税率",), "rate", required=True, max_len=8),
    FieldSpec("discount_amount", ("折扣金额",), "money", max_len=16),
    FieldSpec("uses_preferential", ("是否使用优惠政策",), max_len=2),
    FieldSpec("preferential_policy", ("优惠政策类型",), max_len=15),
    FieldSpec("immediate_refund_type", ("即征即退类型",), max_len=46),
    FieldSpec("coal_type", ("煤炭种类",), max_len=15),
)

_EXTRA_ELEMENT_FIELDS = (
    FieldSpec("serial", ("发票流水号",), required=True, max_len=20),
    FieldSpec("element_name", ("附加要素名称",), required=True, max_len=50),
    FieldSpec("element_content", ("附加要素内容",), required=True, max_len=300),
)

_MERGED_BUYER_REGION_HEADER = "购买方所在地区（报废产品收购必填）"
_BUYER_REGION_KEYS = ("buyer_region_prov", "buyer_region_city", "buyer_region_district", "buyer_region_street")

# Row-1 section prefix -> canonical specific business name (for 3-特定业务信息 / 2-特定业务信息).
_SPECIFIC_SECTION_MAP = (
    ("建筑服务", "建筑服务"),
    ("货物运输服务", "货物运输服务"),
    ("不动产销售", "不动产销售"),
    ("不动产租赁", "不动产经营租赁服务"),
    ("不动产经营租赁", "不动产经营租赁服务"),
    ("保险机构代收车船税", "代收车船税"),
    ("代收车船税", "代收车船税"),
    ("旅客运输服务", "旅客运输服务"),
    ("拖拉机和联合收割机", "拖拉机和联合收割机"),
)

# Legacy short key -> official Sheet-3 column header mapping for passenger transport.
_SPECIFIC_KEY_ALIASES = {
    "证件类型": "出行人证件类型",
    "证件号码": "出行人证件号码",
}

TEMPLATE_KINDS: dict[str, tuple[FieldSpec, ...]] = {
    "blue_detail": _LINE_FIELDS,
    "batch_issue": (
        FieldSpec("serial", ("发票流水号", "流水号", "序号"), required=True, max_len=20),
        FieldSpec("invoice_type", ("发票类型", "发票种类")),
        FieldSpec("buyer_name", ("购买方名称",), required=True, max_len=100),
        FieldSpec("buyer_tax_id", ("购买方纳税人识别号", "购买方统一社会信用代码/纳税人识别号"), max_len=20),
        FieldSpec("remark", ("备注",), max_len=230),
        *_LINE_FIELDS,
    ),
    "item_catalog": (
        FieldSpec("item_name", ("项目名称",), required=True, max_len=100),
        FieldSpec("tax_code", ("商品和服务税收分类编码", "商品和服务税收编码", "税收分类编码"), "code19", required=True, max_len=20),
        FieldSpec("spec", ("规格型号",), max_len=40),
        FieldSpec("unit", ("单位",), max_len=22),
        FieldSpec("unit_price", ("单价", "商品单价"), "decimal", max_len=16),
        FieldSpec("tax_rate", ("税率", "税率/征收率", "征收率"), "rate", max_len=8),
        FieldSpec("preferential_policy", ("优惠政策类型",), max_len=15),
    ),
    # The three ancillary official templates never issue an invoice. They are filled
    # from user-confirmed data only and still go through the same in-place,
    # read-back-verified path (AUTO-02 follow-up).
    "invoice_booking": (
        FieldSpec("invoice_code", ("发票代码",), max_len=12),
        FieldSpec("invoice_number", ("发票号码",), required=True, max_len=20),
        FieldSpec("issue_date", ("开票日期",), required=True, max_len=20),
        FieldSpec("booking_status", ("入账状态",), required=True, max_len=40),
        FieldSpec("booking_time", ("入账时间",), max_len=20),
    ),
    "invoice_verification": (
        FieldSpec("invoice_code", ("发票代码",), max_len=12),
        FieldSpec("invoice_number", ("发票号码",), required=True, max_len=20),
        FieldSpec("issue_date", ("开票日期",), required=True, max_len=20),
        FieldSpec("seller_tax_id", ("销售方识别号", "销售方纳税人识别号"), max_len=20),
    ),
    "customs_payment": (
        FieldSpec("customs_number", ("海关缴款书号码", "缴款书号码"), required=True, max_len=30),
        FieldSpec("issue_date", ("填发日期",), required=True, max_len=20),
        FieldSpec("tax_amount", ("税款金额", "税额"), "money", required=True, max_len=18),
        FieldSpec("tax_type", ("税种", "税种名称"), max_len=30),
    ),
}

RATE_STYLES = ("fraction", "percent")
_RATE_TEXT = {"exempt": "免税", "non_taxable": "不征税"}
_INVOICE_TYPE_TEXT = {"special": "增值税专用发票", "ordinary": "普通发票"}


class TemplateRefused(ValueError):
    def __init__(self, message: str, findings: tuple[Finding, ...] = ()):
        super().__init__(message)
        self.findings = findings


@dataclass(frozen=True)
class TemplateResult:
    content: bytes
    checklist: dict = field(default_factory=dict)


def _norm(text) -> str:
    value = re.sub(r"\s+", "", str(text or ""))
    return value.strip("*＊")


def _required_mark(text) -> bool:
    value = re.sub(r"\s+", "", str(text or ""))
    return value.startswith(("*", "＊")) or value.endswith(("*", "＊"))


def strip_short_category(item_name: str) -> str:
    """Strip leading '*分类简称*' prefix when official mx;20250501 forbids it."""
    cleaned = _SHORT_CAT_PREFIX.sub("", str(item_name or ""), count=1).strip()
    return cleaned or str(item_name or "").strip()


def detect_template_version(workbook) -> str | None:
    """Read official hidden 'excelVersion' sheet marker (e.g. pt:20260401 / mx;20250501)."""
    if "excelVersion" not in workbook.sheetnames:
        return None
    ws = workbook["excelVersion"]
    for row in range(1, min(ws.max_row, 10) + 1):
        val = ws.cell(row=row, column=1).value
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _is_official_batch_workbook(workbook, version: str | None) -> bool:
    if version and version.startswith("pt:"):
        return True
    return {"1-发票基本信息", "2-发票明细信息"} <= set(workbook.sheetnames)


def _is_official_detail_workbook(workbook, version: str | None) -> bool:
    if version and version.startswith("mx;"):
        return True
    return "1-明细模板" in workbook.sheetnames


def _load(template: bytes):
    if not isinstance(template, (bytes, bytearray)) or not template:
        raise TemplateRefused("未提供模板文件。")
    if len(template) > MAX_TEMPLATE_BYTES:
        raise TemplateRefused("模板文件超过 10 MiB，请确认是电税下载的空白模板。")
    try:
        with zipfile.ZipFile(io.BytesIO(template)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        raise TemplateRefused("模板不是 .xlsx 文件。") from None
    if any(name.lower().endswith("vbaproject.bin") for name in names):
        raise TemplateRefused("模板含宏，拒绝处理。")
    try:
        return load_workbook(io.BytesIO(template))
    except Exception:  # openpyxl raises many types for malformed packages
        raise TemplateRefused("模板无法读取，请重新下载空白模板。") from None


def _match_header(ws, specs, mapping, header_row):
    by_label = {}
    for spec in specs:
        for label in spec.labels:
            by_label[_norm(label)] = spec.key
    user = {_norm(header): key for header, key in (mapping or {}).items()}
    known = {spec.key for spec in specs}
    if any(key not in known for key in user.values()):
        raise TemplateRefused("自定义映射包含未知字段。")
    rows = [header_row] if header_row else range(1, min(ws.max_row, MAX_HEADER_SCAN_ROWS) + 1)
    candidates = []
    for row in rows:
        columns, raw = {}, {}
        for cell in ws[row]:
            if cell.value is None or not str(cell.value).strip():
                continue
            raw[cell.column] = str(cell.value)
            key = user.get(_norm(cell.value)) or by_label.get(_norm(cell.value))
            if key:
                columns.setdefault(key, []).append(cell.column)
        if len(columns) >= 2:
            candidates.append((row, columns, raw))
    if not candidates:
        return None
    best = max(len(item[1]) for item in candidates)
    top = [item for item in candidates if len(item[1]) == best]
    if len(top) > 1:
        raise TemplateRefused("模板中有多行都像表头，请指定表头行。")
    return top[0]


def _locate(workbook, specs, mapping, sheet, header_row, *, allow_merged_region_header: bool = False):
    if sheet and sheet not in workbook.sheetnames:
        raise TemplateRefused(f"模板中没有工作表「{sheet}」。")
    sheets = [workbook[sheet]] if sheet else [ws for ws in workbook.worksheets if ws.sheet_state == "visible"]
    found = [(ws, hit) for ws in sheets if (hit := _match_header(ws, specs, mapping, header_row))]
    if not found:
        raise TemplateRefused("未在模板中识别到表头，请确认模板类型或提供字段映射。")
    if len(found) > 1:
        raise TemplateRefused("多个工作表都含可识别表头，请指定工作表。")
    ws, (row, columns, raw) = found[0]
    duplicated = [key for key, cols in columns.items() if len(cols) > 1]
    if duplicated:
        raise TemplateRefused("多个列映射到同一字段：" + "、".join(sorted(duplicated)))
    merged_regions: dict[str, int] = {}
    for merged in ws.merged_cells.ranges:
        if merged.min_row <= row <= merged.max_row:
            head_text = _norm(ws.cell(row=merged.min_row, column=merged.min_col).value)
            # pt:20260401 Sheet 1 merges L3:O3 for the 4-level scrap-acquisition region cascade.
            if (allow_merged_region_header and head_text == _norm(_MERGED_BUYER_REGION_HEADER)
                    and merged.min_row == merged.max_row == row and (merged.max_col - merged.min_col + 1) == 4):
                for idx, reg_key in enumerate(_BUYER_REGION_KEYS):
                    merged_regions[reg_key] = merged.min_col + idx
                continue
            raise TemplateRefused("模板表头含合并单元格，请指定字段映射或使用单行表头模板。")
    col_map = {key: cols[0] for key, cols in columns.items()}
    col_map.update(merged_regions)
    return ws, row, col_map, raw


def _ensure_blank_below(ws, head: int) -> None:
    for row in ws.iter_rows(min_row=head + 1):
        if any(cell.value not in (None, "") for cell in row):
            raise TemplateRefused(f"工作表「{ws.title}」表头下方已有内容，请提供空白模板。")


def _check_columns(specs, columns, raw):
    missing = [spec.key for spec in specs if spec.required and spec.key not in columns]
    mapped_cols = set(columns.values())
    unmapped_required = [text for col, text in sorted(raw.items()) if col not in mapped_cols and _required_mark(text)]
    problems = []
    if missing:
        problems.append("模板缺少必要列：" + "、".join(missing))
    if unmapped_required:
        problems.append("模板必填列无法对应：" + "、".join(unmapped_required))
    if problems:
        raise TemplateRefused("；".join(problems))
    return [text for col, text in sorted(raw.items()) if col not in mapped_cols]


def _decimal_to_plain_text(value: Decimal) -> str:
    norm = value.normalize()
    if norm == 0:
        return "0"
    return format(norm, "f")


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _reject_formula_text(label: str, text: str) -> str:
    """Refuse spreadsheet formula/DDE prefixes on text cells so exported templates stay literal data."""
    if text and (text[0] in _FORMULA_PREFIXES or text.lstrip().startswith("=")):
        raise TemplateRefused(f"{label} 不能以公式前缀字符开头，已拒绝导出。")
    return text


def _cell_value(spec: FieldSpec, value, rate_style: str, *, all_text: bool = False):
    if value is None or value == "":
        return None
    if spec.kind == "text":
        text = _reject_formula_text(spec.key, str(value))
        if all_text and spec.max_len and len(text) > spec.max_len:
            raise TemplateRefused(f"{spec.key} 超过官方字符上限（限 {spec.max_len} 字符）。")
        return text
    if spec.kind == "code19":
        text = str(value)
        if not re.fullmatch(r"\d{19}", text, re.ASCII):
            raise TemplateRefused("税收分类编码必须是 19 位数字。")
        return text  # text keeps all 19 digits; a number would round in Excel
    if spec.kind == "rate" and isinstance(value, str):
        text = _reject_formula_text(spec.key, value)
        if all_text and spec.max_len and len(text) > spec.max_len:
            raise TemplateRefused(f"{spec.key} 超过官方字符上限（限 {spec.max_len} 字符）。")
        return text
    if not isinstance(value, Decimal) or not value.is_finite():
        raise TemplateRefused(f"{spec.key} 须为 Decimal。")
    if spec.kind == "money" and value != value.quantize(Decimal("0.01")):
        raise TemplateRefused(f"{spec.key} 须精确到分。")
    if all_text:
        if spec.kind == "money":
            text = f"{value.quantize(Decimal('0.01')):.2f}"
        elif spec.kind == "decimal":
            exp = value.normalize().as_tuple().exponent
            if isinstance(exp, int) and exp < -OFFICIAL_MAX_DECIMALS:
                raise TemplateRefused(f"{spec.key} 超过官方最多 {OFFICIAL_MAX_DECIMALS} 位小数限制。")
            text = _decimal_to_plain_text(value)
        elif spec.kind == "rate":
            text = f"{(value * 100).normalize():f}%" if rate_style == "percent" else _decimal_to_plain_text(value)
        else:
            text = _decimal_to_plain_text(value)
        if spec.max_len and len(text) > spec.max_len:
            raise TemplateRefused(f"{spec.key} 文本长度超过官方上限（限 {spec.max_len} 字符）。")
        return text
    if spec.kind == "rate" and rate_style == "percent":
        return f"{(value * 100).normalize():f}%"
    if len(value.normalize().as_tuple().digits) > EXCEL_DIGITS:
        raise TemplateRefused(f"{spec.key} 超过 Excel 15 位有效数字。")
    return value


def _write_sheet_rows(ws, head: int, specs: dict[str, FieldSpec], columns: dict[str, int],
                      rows: list[dict], rate_style: str, *, all_text: bool = False) -> list[dict[int, object]]:
    written: list[dict[int, object]] = []
    for offset, item in enumerate(rows, start=1):
        unknown = set(item) - set(specs) - set(_BUYER_REGION_KEYS)
        if unknown:
            raise TemplateRefused("导出行包含未知字段：" + "、".join(sorted(unknown)))
        values: dict[int, object] = {}
        for key, col in columns.items():
            if key in _BUYER_REGION_KEYS:
                raw_val = item.get(key)
                value = _reject_formula_text(key, str(raw_val)) if raw_val not in (None, "") else None
                if value and len(value) > 100:
                    raise TemplateRefused(f"{key} 超过官方字符上限（限 100 字符）。")
            else:
                value = _cell_value(specs[key], item.get(key), rate_style, all_text=all_text)
            if value is not None:
                cell = ws.cell(row=head + offset, column=col, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"
                if all_text or (key in specs and specs[key].kind == "code19"):
                    cell.number_format = "@"
            values[col] = value
        written.append(values)
    return written


def _verify_round_trip(content: bytes, sheet_records: list[tuple[str, int, list[dict[int, object]], bool]],
                       expected_version: str | None = None) -> None:
    wb = load_workbook(io.BytesIO(content))
    if expected_version is not None and detect_template_version(wb) != expected_version:
        raise TemplateRefused("写入后模板版本表（excelVersion）校验不一致，已拒绝导出。")
    for title, head, written, all_text in sheet_records:
        ws = wb[title]
        for offset, values in enumerate(written, start=1):
            for col, expected in values.items():
                cell = ws.cell(row=head + offset, column=col)
                actual = cell.value
                if expected is None:
                    ok = actual in (None, "") and cell.data_type != "f"
                elif cell.data_type == "f":
                    ok = False
                elif all_text:
                    ok = (
                        isinstance(actual, str)
                        and actual == expected
                        and cell.number_format == "@"
                        and cell.data_type == "s"
                    )
                elif isinstance(expected, Decimal):
                    ok = actual is not None and not isinstance(actual, str) and Decimal(repr(actual)) == expected
                else:
                    ok = str(actual) == expected
                if not ok:
                    raise TemplateRefused(f"工作表「{title}」写入后读回核对不一致，已拒绝导出。")


def fill_template(template: bytes, kind: str, rows, *, mapping=None, sheet=None, header_row=None,
                  rate_style="fraction", extra_findings=(), totals=None, all_text=False) -> TemplateResult:
    if kind not in TEMPLATE_KINDS or rate_style not in RATE_STYLES:
        raise TemplateRefused("模板类型或税率写法无效。")
    rows = list(rows)
    if not rows or len(rows) > MAX_ROWS:
        raise TemplateRefused("导出行数须在 1 到 10000 之间。")
    specs = {spec.key: spec for spec in TEMPLATE_KINDS[kind]}
    workbook = _load(template)
    version = detect_template_version(workbook)
    ws, head, columns, raw = _locate(workbook, specs.values(), mapping, sheet, header_row)
    unmapped = _check_columns(specs.values(), columns, raw)
    _ensure_blank_below(ws, head)
    written = _write_sheet_rows(ws, head, specs, columns, rows, rate_style, all_text=all_text)
    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()
    _verify_round_trip(content, [(ws.title, head, written, all_text)], expected_version=version)
    checklist = {
        "kind": kind,
        "template_version": version,
        "layout": "generic_single_sheet",
        "template_sha256": hashlib.sha256(template).hexdigest(),
        "output_sha256": hashlib.sha256(content).hexdigest(),
        "sheet": ws.title,
        "header_row": head,
        "mapping": {raw[col]: key for key, col in sorted(columns.items(), key=lambda pair: pair[1])},
        "columns": {key: get_column_letter(col) for key, col in columns.items()},
        "unmapped_headers": unmapped,
        "row_count": len(rows),
        "rate_style": rate_style,
        "all_text": all_text,
        "totals": {name: str(value) for name, value in (totals or {}).items()},
        "warnings": [item.as_dict() for item in extra_findings],
        "notes": [
            "列对应来自模板表头与字段名匹配，未内置官方列位；上传前请对照模板说明核对每列。",
            "税率列写法（小数或百分比、免税/不征税文字）须与模板填写说明一致。",
            "本文件只供用户在电子税务局人工上传审核，InvoiceHub 不提交、不开具。",
        ],
    }
    return TemplateResult(content, checklist)


# --- official specific-business section locator ----------------------------------

def _locate_specific_sections(ws) -> tuple[int, int | None, dict[str, dict[str, int]]]:
    """Resolve Row-1 merged specific-business sections -> Row-3 header -> column index.

    Official sheets (3-特定业务信息 and 2-特定业务信息) reuse header names such as
    '跨地市标志', '不动产地址' and '到达地' across different business blocks; pairing
    each column with its Row-1 merged section resolves every column unambiguously
    without hard-coding column letters.
    """
    header_row = 3
    serial_col = None
    for cell in ws[header_row]:
        if _norm(cell.value) == "发票流水号":
            serial_col = cell.column
            break

    section_spans: list[tuple[int, int, str]] = []
    for merged in ws.merged_cells.ranges:
        if merged.min_row == 1:
            raw_title = str(ws.cell(row=1, column=merged.min_col).value or "").strip()
            first_line = raw_title.splitlines()[0] if raw_title else ""
            for prefix, canonical in _SPECIFIC_SECTION_MAP:
                if first_line.startswith(prefix):
                    section_spans.append((merged.min_col, merged.max_col, canonical))
                    break

    sections: dict[str, dict[str, int]] = {}
    for start_col, end_col, business in section_spans:
        col_map = sections.setdefault(business, {})
        for col in range(start_col, end_col + 1):
            label = str(ws.cell(row=header_row, column=col).value or "").strip()
            if label:
                col_map[_norm(label)] = col
    return header_row, serial_col, sections


def _write_specific_rows(ws, entries: list[tuple[str | None, str, dict]]) -> tuple[int, list[dict[int, object]]]:
    """Write specific-business rows into 3-特定业务信息 (with serial) or 2-特定业务信息."""
    head, serial_col, sections = _locate_specific_sections(ws)
    _ensure_blank_below(ws, head)
    written: list[dict[int, object]] = []
    for offset, (serial, business, elements) in enumerate(entries, start=1):
        col_map = sections.get(business)
        if not col_map:
            raise TemplateRefused(f"工作表「{ws.title}」缺少「{business}」特定业务区块。")
        values: dict[int, object] = {}
        if serial is not None:
            if serial_col is None:
                raise TemplateRefused(f"工作表「{ws.title}」缺少「发票流水号」列。")
            serial_text = _reject_formula_text("发票流水号", str(serial))
            cell = ws.cell(row=head + offset, column=serial_col, value=serial_text)
            cell.data_type = "s"
            cell.number_format = "@"
            values[serial_col] = serial_text
        for raw_key, raw_val in (elements or {}).items():
            if raw_val is None or str(raw_val).strip() == "":
                continue
            canonical_key = _SPECIFIC_KEY_ALIASES.get(raw_key, raw_key)
            col = col_map.get(_norm(canonical_key))
            if col is None:
                raise TemplateRefused(f"工作表「{ws.title}」的「{business}」区块未找到列「{canonical_key}」。")
            text = _reject_formula_text(canonical_key, str(raw_val).strip())
            cell = ws.cell(row=head + offset, column=col, value=text)
            cell.data_type = "s"
            cell.number_format = "@"
            values[col] = text
        written.append(values)
    return head, written


# --- draft → rows ----------------------------------------------------------------

def _gate(draft: BlueDraft):
    result = check_blue_draft(draft)
    if result.blocked:
        raise TemplateRefused("待开发票未通过开票前置校验，已拒绝导出。", result.findings)
    return [item for item in result.findings if item.severity != "info"]


def _line_rows(draft: BlueDraft):
    rows = []
    for line in draft.lines:
        rate = _RATE_TEXT.get(line.rate_kind, line.tax_rate if line.rate_kind == "taxable" else Decimal("0"))
        rows.append({
            "item_name": line.item_name, "tax_code": line.tax_code, "spec": line.spec, "unit": line.unit,
            "quantity": line.quantity, "unit_price": line.unit_price, "amount": line.amount,
            "tax_rate": rate, "tax_amount": line.tax_amount, "preferential_policy": line.preferential_policy,
        })
    return rows


def _official_folded_line_rows(draft: BlueDraft, *, serial: str | None, strip_category_prefix: bool,
                               include_uses_preferential: bool, include_tax_service_on_line: bool) -> list[dict]:
    """Fold negative discount lines into positive 折扣金额 on their parent goods row."""
    discounts_by_parent: dict[int, Decimal] = {}
    for line in draft.lines:
        if line.discount_of is not None:
            discounts_by_parent[line.discount_of] = discounts_by_parent.get(line.discount_of, Decimal("0")) + (-line.amount)

    rows: list[dict] = []
    for idx, line in enumerate(draft.lines):
        if line.discount_of is not None:
            continue
        discount = discounts_by_parent.get(line.line_no)
        name = strip_short_category(line.item_name) if strip_category_prefix else line.item_name
        # Official templates represent exempt / non_taxable / zero_rate tax_rate as "0"
        # and distinguish them via 优惠政策类型 (e.g. 免税 / 不征税).
        rate = line.tax_rate if line.rate_kind == "taxable" else Decimal("0")
        policy = line.preferential_policy.strip()
        if not policy and line.rate_kind == "non_taxable":
            policy = "不征税"
        used_pref = line.uses_preferential or line.rate_kind == "exempt" or bool(policy)
        row: dict = {
            "item_name": name,
            "tax_code": line.tax_code,
            "spec": line.spec,
            "unit": line.unit,
            "quantity": line.quantity,
            "unit_price": line.unit_price,
            "amount": line.amount,
            "tax_rate": rate,
            "discount_amount": discount if discount and discount > 0 else None,
            "preferential_policy": policy,
            "coal_type": line.coal_type,
        }
        if serial is not None:
            row["serial"] = serial
        if include_uses_preferential:
            row["uses_preferential"] = "是" if used_pref else "否"
            row["immediate_refund_type"] = line.immediate_refund_type
        if include_tax_service_on_line and idx == 0 and draft.tax_service_agency:
            row["tax_service_agency"] = "是"
            row["tax_service_protocol"] = draft.tax_service_protocol.strip()
        rows.append(row)
    return rows


def _export_official_detail(template: bytes, workbook, version: str | None, draft: BlueDraft,
                            warnings: list[Finding], *, strip_category_prefix: bool = True) -> TemplateResult:
    business = normalize_specific_business(draft.specific_business)
    if business not in DETAIL_IMPORT_ALLOWED_BUSINESSES:
        raise TemplateRefused(
            f"官方项目明细导入模板不支持「{draft.specific_business}」特定业务模式。",
            (finding("INV-B10", "block", f"项目明细导入模板不支持「{draft.specific_business}」特定业务模式。"),),
        )
    detail_rows = _official_folded_line_rows(
        draft, serial=None, strip_category_prefix=strip_category_prefix,
        include_uses_preferential=False, include_tax_service_on_line=True,
    )
    if not detail_rows or len(detail_rows) > DETAIL_HARD_MAX_ROWS:
        raise TemplateRefused(f"项目明细导出行数须在 1 到 {DETAIL_HARD_MAX_ROWS} 之间。")

    specs = {spec.key: spec for spec in _LINE_FIELDS}
    ws, head, columns, raw = _locate(workbook, specs.values(), None, "1-明细模板", None)
    unmapped = _check_columns(specs.values(), columns, raw)
    _ensure_blank_below(ws, head)
    written_detail = _write_sheet_rows(ws, head, specs, columns, detail_rows, "fraction", all_text=True)

    sheet_records: list[tuple[str, int, list[dict[int, object]], bool]] = [(ws.title, head, written_detail, True)]
    sheets_written = [ws.title]
    specific_count = 0
    if business in ("不动产销售", "不动产经营租赁服务") and "2-特定业务信息" in workbook.sheetnames:
        ws_spec = workbook["2-特定业务信息"]
        spec_head, written_spec = _write_specific_rows(ws_spec, [(None, business, draft.specific_elements)])
        sheet_records.append((ws_spec.title, spec_head, written_spec, True))
        sheets_written.append(ws_spec.title)
        specific_count = len(written_spec)

    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()
    _verify_round_trip(content, sheet_records, expected_version=version)
    checklist = {
        "kind": "blue_detail",
        "template_version": version,
        "layout": "official_detail_multi_sheet",
        "template_sha256": hashlib.sha256(template).hexdigest(),
        "output_sha256": hashlib.sha256(content).hexdigest(),
        "sheet": ws.title,
        "sheets_written": sheets_written,
        "header_row": head,
        "mapping": {raw[col]: key for key, col in sorted(columns.items(), key=lambda pair: pair[1])},
        "columns": {key: get_column_letter(col) for key, col in columns.items()},
        "unmapped_headers": unmapped,
        "row_count": len(detail_rows),
        "specific_row_count": specific_count,
        "rate_style": "fraction",
        "totals": {name: str(value) for name, value in draft_totals(draft).items()},
        "warnings": [item.as_dict() for item in warnings],
        "notes": [
            f"已识别官方项目明细导入模板（版本：{version or 'mx'}），保留隐藏版本表与行政区划字典，全单元格按文本格式（@）写入。",
            "已按官方填表说明自动剥离项目名称前的「*分类简称*」并将折扣行折算为对应商品行的正数「折扣金额」。",
            "本文件只供用户在电子税务局人工上传审核，InvoiceHub 不提交、不开具。",
        ],
    }
    return TemplateResult(content, checklist)


def export_blue_detail(template: bytes, draft: BlueDraft, **options) -> TemplateResult:
    warnings = _gate(draft)
    strip_prefix = options.pop("strip_category_prefix", True)
    if not options.get("mapping") and not options.get("sheet") and not options.get("header_row"):
        workbook = _load(template)
        version = detect_template_version(workbook)
        if _is_official_detail_workbook(workbook, version):
            return _export_official_detail(
                template, workbook, version, draft, warnings, strip_category_prefix=strip_prefix
            )
    return fill_template(template, "blue_detail", _line_rows(draft), extra_findings=warnings,
                         totals=draft_totals(draft), **options)


@dataclass(frozen=True)
class BatchInvoice:
    serial: str
    buyer_name: str
    draft: BlueDraft
    buyer_tax_id: str = ""
    remark: str = ""
    # Official pt:20260401 Sheet 1 optional fields
    buyer_is_natural_person: bool | None = None
    buyer_id_type: str = ""
    buyer_id_number: str = ""
    buyer_nationality: str = ""
    buyer_address: str = ""
    buyer_region: tuple[str, str, str, str] = ("", "", "", "")  # 报废产品收购 4 级省/市/区县/街道
    buyer_detail_address: str = ""
    buyer_phone: str = ""
    buyer_bank: str = ""
    buyer_bank_account: str = ""
    show_buyer_info: str = ""
    scrap_sale_type: str = ""
    seller_bank: str = ""
    seller_bank_account: str = ""
    show_seller_info: str = ""
    buyer_email: str = ""
    agent_name: str = ""
    agent_id_type: str = ""
    agent_id_number: str = ""
    agent_nationality: str = ""
    agent_tax_id: str = ""
    payee: str = ""
    reviewer: str = ""


def _validate_official_batch_invoice(item: BatchInvoice) -> list[Finding]:
    """Enforce pt:20260401 Sheet 1 fill rules that apply specifically to batch import."""
    errors: list[Finding] = []
    d = item.draft
    business = normalize_specific_business(d.specific_business)
    if len(str(item.serial).strip()) > 20:
        errors.append(finding("INV-B10", "block", f"流水号 {item.serial} 超过 20 字符上限。"))
    if d.differential_tax or d.reduced_collection:
        errors.append(finding("INV-B10", "block", f"流水号 {item.serial}：官方批量导入模板不支持差额开具或减按开具。"))
    tax_id = item.buyer_tax_id.strip()
    if d.invoice_type == "special" and not tax_id:
        errors.append(finding("INV-B10", "block", f"流水号 {item.serial}：增值税专用发票必填购买方纳税人识别号。"))
    elif d.invoice_type == "ordinary" and not tax_id and item.buyer_is_natural_person is not True:
        errors.append(finding(
            "INV-B10", "block",
            f"流水号 {item.serial}：企业/个体户普通发票须填购买方纳税人识别号；若受票方为自然人请显式设置 buyer_is_natural_person=True。",
        ))
    if d.tax_service_agency and not tax_id:
        errors.append(finding("INV-B10", "block", f"流水号 {item.serial}：涉税专业服务品目必填购买方纳税人识别号。"))
    if business in ("农产品收购", "报废产品收购") or (business == "光伏收购" and item.buyer_is_natural_person is True):
        missing = [
            label for label, val in (
                ("购买方纳税人识别号", tax_id),
                ("购买方证件类型", item.buyer_id_type.strip()),
                ("购买方证件号码", item.buyer_id_number.strip()),
                ("购买方国籍（或地区）", item.buyer_nationality.strip()),
            ) if not val
        ]
        if missing:
            errors.append(finding("INV-B10", "block", f"流水号 {item.serial}「{business}」必填项缺失：" + "、".join(missing)))
    if business == "报废产品收购":
        region = tuple(str(part or "").strip() for part in item.buyer_region)
        if len(region) != 4 or not all(region) or not item.buyer_detail_address.strip() or not item.buyer_phone.strip():
            errors.append(finding(
                "INV-B10", "block",
                f"流水号 {item.serial}「报废产品收购」必填 4 级所在地区、详细地址与购买方电话。",
            ))
        has_scrap_vehicle = any(line.tax_code in SCRAP_VEHICLE_TAX_CODES for line in d.lines if line.discount_of is None)
        if has_scrap_vehicle and item.scrap_sale_type.strip() not in SCRAP_SALE_TYPES:
            errors.append(finding(
                "INV-B10", "block",
                f"流水号 {item.serial}「报废产品收购」含报废机动车编码时，必填官方「报废产品销售类型」。",
            ))
    if business in ACQUISITION_BUSINESSES and item.buyer_is_natural_person is False and business == "报废产品收购":
        # Buyer region still required regardless of natural person flag; already checked above.
        pass
    return errors


def _export_official_batch(template: bytes, workbook, version: str | None,
                           invoices: list[BatchInvoice]) -> TemplateResult:
    header_rows: list[dict] = []
    detail_rows: list[dict] = []
    specific_entries: list[tuple[str | None, str, dict]] = []
    extra_rows: list[dict] = []
    warnings: list[Finding] = []
    failures: list[Finding] = []
    totals = {"total_with_tax": Decimal("0"), "tax": Decimal("0"), "amount_without_tax": Decimal("0")}

    sheet3_businesses = {canonical for _, canonical in _SPECIFIC_SECTION_MAP}

    for item in invoices:
        if not item.buyer_name.strip():
            raise TemplateRefused(f"流水号 {item.serial} 缺少购买方名称。")
        result = check_blue_draft(item.draft)
        extra_errors = _validate_official_batch_invoice(item)
        if result.blocked or extra_errors:
            failures.extend(f for f in result.findings if f.severity == "block")
            failures.extend(extra_errors)
            continue
        warnings.extend(x for x in result.findings if x.severity != "info")
        for name, value in draft_totals(item.draft).items():
            totals[name] += value

        d = item.draft
        business = normalize_specific_business(d.specific_business)
        region = tuple(str(part or "").strip() for part in item.buyer_region)
        if len(region) != 4:
            region = ("", "", "", "")

        header_rows.append({
            "serial": str(item.serial).strip(),
            "invoice_type": _INVOICE_TYPE_TEXT[d.invoice_type],
            "specific_business": business,
            "price_inclusive": "是" if d.price_mode == "tax_inclusive" else "否",
            "buyer_is_natural_person": "" if item.buyer_is_natural_person is None else ("是" if item.buyer_is_natural_person else "否"),
            "buyer_name": item.buyer_name.strip(),
            "buyer_tax_id": item.buyer_tax_id.strip(),
            "buyer_id_type": item.buyer_id_type.strip(),
            "buyer_id_number": item.buyer_id_number.strip(),
            "buyer_nationality": item.buyer_nationality.strip(),
            "buyer_address": item.buyer_address.strip(),
            "buyer_region_prov": region[0],
            "buyer_region_city": region[1],
            "buyer_region_district": region[2],
            "buyer_region_street": region[3],
            "buyer_detail_address": item.buyer_detail_address.strip(),
            "buyer_phone": item.buyer_phone.strip(),
            "buyer_bank": item.buyer_bank.strip(),
            "buyer_bank_account": item.buyer_bank_account.strip(),
            "show_buyer_info": item.show_buyer_info.strip(),
            "tax_service_agency": "是" if d.tax_service_agency else "",
            "tax_service_protocol": d.tax_service_protocol.strip() if d.tax_service_agency else "",
            "remark": item.remark,
            "scrap_sale_type": item.scrap_sale_type.strip(),
            "coal_calorific_value": d.coal_calorific_value.strip(),
            "coal_total_sulfur": d.coal_total_sulfur.strip(),
            "coal_volatile_matter": d.coal_volatile_matter.strip(),
            "seller_bank": item.seller_bank.strip(),
            "seller_bank_account": item.seller_bank_account.strip(),
            "show_seller_info": item.show_seller_info.strip(),
            "buyer_email": item.buyer_email.strip(),
            "agent_name": item.agent_name.strip(),
            "agent_id_type": item.agent_id_type.strip(),
            "agent_id_number": item.agent_id_number.strip(),
            "agent_nationality": item.agent_nationality.strip(),
            "agent_tax_id": item.agent_tax_id.strip(),
            "waive_1pct_reason": d.waive_1pct_reason.strip(),
            "payee": item.payee.strip(),
            "reviewer": item.reviewer.strip(),
        })
        detail_rows.extend(_official_folded_line_rows(
            d, serial=str(item.serial).strip(), strip_category_prefix=False,
            include_uses_preferential=True, include_tax_service_on_line=False,
        ))
        if business in sheet3_businesses and d.specific_elements:
            specific_entries.append((str(item.serial).strip(), business, d.specific_elements))
        for el_name, el_content in d.extra_elements:
            extra_rows.append({
                "serial": str(item.serial).strip(),
                "element_name": str(el_name).strip(),
                "element_content": str(el_content).strip(),
            })

    if failures:
        raise TemplateRefused("部分待开发票未通过开票前置校验，已拒绝整批导出。", tuple(failures))

    head_specs = {spec.key: spec for spec in _BATCH_HEADER_FIELDS}
    ws1, head1, cols1, raw1 = _locate(workbook, head_specs.values(), None, "1-发票基本信息", None,
                                      allow_merged_region_header=True)
    _check_columns(head_specs.values(), cols1, raw1)
    _ensure_blank_below(ws1, head1)
    written1 = _write_sheet_rows(ws1, head1, head_specs, cols1, header_rows, "fraction", all_text=True)

    det_specs = {spec.key: spec for spec in _BATCH_DETAIL_FIELDS}
    ws2, head2, cols2, raw2 = _locate(workbook, det_specs.values(), None, "2-发票明细信息", None)
    _check_columns(det_specs.values(), cols2, raw2)
    _ensure_blank_below(ws2, head2)
    written2 = _write_sheet_rows(ws2, head2, det_specs, cols2, detail_rows, "fraction", all_text=True)

    sheet_records: list[tuple[str, int, list[dict[int, object]], bool]] = [
        (ws1.title, head1, written1, True),
        (ws2.title, head2, written2, True),
    ]
    sheets_written = [ws1.title, ws2.title]

    if specific_entries:
        if "3-特定业务信息" not in workbook.sheetnames:
            raise TemplateRefused("批次含特定业务发票，但模板缺少「3-特定业务信息」工作表。")
        ws3 = workbook["3-特定业务信息"]
        head3, written3 = _write_specific_rows(ws3, specific_entries)
        sheet_records.append((ws3.title, head3, written3, True))
        sheets_written.append(ws3.title)

    if extra_rows:
        if "4-附加要素信息" not in workbook.sheetnames:
            raise TemplateRefused("批次含附加要素，但模板缺少「4-附加要素信息」工作表。")
        ext_specs = {spec.key: spec for spec in _EXTRA_ELEMENT_FIELDS}
        ws4, head4, cols4, raw4 = _locate(workbook, ext_specs.values(), None, "4-附加要素信息", None)
        _check_columns(ext_specs.values(), cols4, raw4)
        _ensure_blank_below(ws4, head4)
        written4 = _write_sheet_rows(ws4, head4, ext_specs, cols4, extra_rows, "fraction", all_text=True)
        sheet_records.append((ws4.title, head4, written4, True))
        sheets_written.append(ws4.title)

    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()
    _verify_round_trip(content, sheet_records, expected_version=version)

    checklist = {
        "kind": "batch_issue",
        "template_version": version,
        "layout": "official_batch_multi_sheet",
        "template_sha256": hashlib.sha256(template).hexdigest(),
        "output_sha256": hashlib.sha256(content).hexdigest(),
        "sheet": ws1.title,
        "sheets_written": sheets_written,
        "header_row": head1,
        "invoice_count": len(invoices),
        "row_count": len(detail_rows),
        "specific_row_count": len(specific_entries),
        "extra_element_count": len(extra_rows),
        "rate_style": "fraction",
        "totals": {name: str(value) for name, value in totals.items()},
        "warnings": [item.as_dict() for item in warnings],
        "notes": [
            f"已识别官方批量开票多表模板（版本：{version or 'pt'}），保留全部隐藏版本表、下拉字典与数据验证，全单元格按文本格式（@）写入。",
            "折扣行已自动折算为对应商品行的正数「折扣金额」，由电子税务局导入时自动生成折扣行。",
            "本文件只供用户在电子税务局人工上传审核，InvoiceHub 不提交、不开具。",
        ],
    }
    return TemplateResult(content, checklist)


def export_batch_issue(template: bytes, invoices, **options) -> TemplateResult:
    invoices = list(invoices)
    serials = [str(item.serial).strip() for item in invoices]
    if not invoices or len(set(serials)) != len(serials) or not all(serials):
        raise TemplateRefused("批量开票流水号须非空且不重复。")

    if not options.get("mapping") and not options.get("sheet") and not options.get("header_row"):
        workbook = _load(template)
        version = detect_template_version(workbook)
        if _is_official_batch_workbook(workbook, version):
            return _export_official_batch(template, workbook, version, invoices)

    rows, warnings, failures = [], [], []
    totals = {"total_with_tax": Decimal("0"), "tax": Decimal("0"), "amount_without_tax": Decimal("0")}
    for item in invoices:
        if not item.buyer_name.strip():
            raise TemplateRefused(f"流水号 {item.serial} 缺少购买方名称。")
        result = check_blue_draft(item.draft)
        if result.blocked:
            failures.extend(result.findings)
            continue
        warnings.extend(x for x in result.findings if x.severity != "info")
        for name, value in draft_totals(item.draft).items():
            totals[name] += value
        head = {"serial": item.serial, "invoice_type": _INVOICE_TYPE_TEXT[item.draft.invoice_type],
                "buyer_name": item.buyer_name, "buyer_tax_id": item.buyer_tax_id, "remark": item.remark}
        rows.extend({**head, **line} for line in _line_rows(item.draft))
    if failures:
        raise TemplateRefused("部分待开发票未通过开票前置校验，已拒绝整批导出。", tuple(failures))
    result = fill_template(template, "batch_issue", rows, extra_findings=warnings, totals=totals, **options)
    result.checklist["invoice_count"] = len(invoices)
    return result


def export_item_catalog(template: bytes, items, **options) -> TemplateResult:
    rows = []
    for item in items:
        code = str(item.get("tax_code") or "")
        if not re.fullmatch(r"\d{19}", code, re.ASCII) or not str(item.get("item_name") or "").strip():
            raise TemplateRefused("项目信息须有项目名称和 19 位税收分类编码。",
                                  (finding("INV-B02", "block", "税收分类编码必须是 19 位数字。"),))
        rows.append(dict(item))
    return fill_template(template, "item_catalog", rows, **options)


# --- AUTO-02 ancillary official templates (booking / verification / customs) -----

_INVOICE_DATE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$", re.ASCII)
_BOOKING_TIME = re.compile(
    r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(?:[ T]([01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?)?$",
    re.ASCII,
)
_INVOICE_CODE = re.compile(r"^\d{10,12}$", re.ASCII)
_INVOICE_NUMBER = re.compile(r"^\d{8,20}$", re.ASCII)
_TAX_ID = re.compile(r"^[0-9A-Z]{15,20}$", re.ASCII)
_CUSTOMS_NUMBER = re.compile(r"^[0-9A-Za-z]{18,22}$", re.ASCII)
_BOOKING_STATES = ("已入账（企业所得税税前扣除）", "已入账（企业所得税不扣除）", "未入账")


def _valid_iso_date(value: str) -> bool:
    if not _INVOICE_DATE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _valid_booking_time(value: str) -> bool:
    if not _BOOKING_TIME.fullmatch(value):
        return False
    return _valid_iso_date(value[:10])


def _booking_status_text(value: object) -> str:
    text = str(value or "").strip().replace("(", "（").replace(")", "）")
    return text if text in _BOOKING_STATES else ""


def _require_invoice_identity(row: dict, index: int, *, need_code: bool) -> tuple[str, str]:
    number = str(row.get("invoice_number") or "").strip()
    code = str(row.get("invoice_code") or "").strip()
    if not _INVOICE_NUMBER.fullmatch(number):
        raise TemplateRefused(f"第 {index} 行发票号码须为 8–20 位数字。")
    if code and not _INVOICE_CODE.fullmatch(code):
        raise TemplateRefused(f"第 {index} 行发票代码须为 10–12 位数字。")
    if need_code and not code:
        raise TemplateRefused(f"第 {index} 行缺少发票代码。")
    return code, number


def export_invoice_booking(template: bytes, rows, **options) -> TemplateResult:
    """Fill the official 批量发票入账导入 template from confirmed booking rows only.

    Callers must pass rows already backed by a confirmed voucher (not a draft).
    No upload or e-tax write happens here; the user uploads the returned file.
    """
    rows = list(rows)
    if not rows or len(rows) > MAX_ROWS:
        raise TemplateRefused("导出行数须在 1 到 10000 之间。")
    normalized = []
    seen: set[tuple[str, str]] = set()
    for index, raw in enumerate(rows, start=1):
        row = dict(raw)
        code, number = _require_invoice_identity(row, index, need_code=False)
        if (code, number) in seen:
            raise TemplateRefused(f"第 {index} 行发票代码与号码重复，入账清册不能重复计入同一发票。")
        seen.add((code, number))
        issue_date = str(row.get("issue_date") or "").strip()
        if not _valid_iso_date(issue_date):
            raise TemplateRefused(f"第 {index} 行开票日期须为有效 YYYY-MM-DD 日期。")
        status = _booking_status_text(row.get("booking_status"))
        if not status:
            raise TemplateRefused(f"第 {index} 行入账状态须为「已入账（企业所得税税前扣除）」「已入账（企业所得税不扣除）」或「未入账」。")
        booking_time = str(row.get("booking_time") or "").strip()
        if booking_time and not _valid_booking_time(booking_time):
            raise TemplateRefused(f"第 {index} 行入账时间须为有效 YYYY-MM-DD 或 YYYY-MM-DD HH:MM[:SS]。")
        normalized.append({"invoice_code": code, "invoice_number": number, "issue_date": issue_date,
                           "booking_status": status, "booking_time": booking_time})
    return fill_template(template, "invoice_booking", normalized, all_text=True, **options)


def export_invoice_verification(template: bytes, rows, **options) -> TemplateResult:
    """Fill the official 发票批量查验 template with a to-verify list (never an e-tax call)."""
    rows = list(rows)
    if not rows or len(rows) > MAX_ROWS:
        raise TemplateRefused("导出行数须在 1 到 10000 之间。")
    normalized = []
    seen: set[tuple[str, str]] = set()
    for index, raw in enumerate(rows, start=1):
        row = dict(raw)
        code, number = _require_invoice_identity(row, index, need_code=False)
        if (code, number) in seen:
            raise TemplateRefused(f"第 {index} 行发票代码与号码重复。")
        seen.add((code, number))
        issue_date = str(row.get("issue_date") or "").strip()
        if not _valid_iso_date(issue_date):
            raise TemplateRefused(f"第 {index} 行开票日期须为有效 YYYY-MM-DD 日期。")
        seller = str(row.get("seller_tax_id") or "").strip()
        if seller and not _TAX_ID.fullmatch(seller):
            raise TemplateRefused(f"第 {index} 行销售方识别号格式无效。")
        normalized.append({"invoice_code": code, "invoice_number": number, "issue_date": issue_date,
                           "seller_tax_id": seller})
    return fill_template(template, "invoice_verification", normalized, all_text=True, **options)


def export_customs_payment(template: bytes, rows, **options) -> TemplateResult:
    """Fill the official 海关缴款书清单导入 template (tax type and amount stay caller-confirmed)."""
    rows = list(rows)
    if not rows or len(rows) > MAX_ROWS:
        raise TemplateRefused("导出行数须在 1 到 10000 之间。")
    normalized = []
    seen: set[str] = set()
    for index, raw in enumerate(rows, start=1):
        row = dict(raw)
        number = str(row.get("customs_number") or "").strip()
        if not _CUSTOMS_NUMBER.fullmatch(number):
            raise TemplateRefused(f"第 {index} 行海关缴款书号码须为 18–22 位数字或字母。")
        if number in seen:
            raise TemplateRefused(f"第 {index} 行海关缴款书号码重复。")
        seen.add(number)
        issue_date = str(row.get("issue_date") or "").strip()
        if not _valid_iso_date(issue_date):
            raise TemplateRefused(f"第 {index} 行填发日期须为有效 YYYY-MM-DD 日期。")
        amount = row.get("tax_amount")
        if not isinstance(amount, Decimal) or not amount.is_finite() or amount < 0 or amount.is_signed():
            raise TemplateRefused(f"第 {index} 行税款金额须为非负 Decimal。")
        normalized.append({"customs_number": number, "issue_date": issue_date,
                           "tax_amount": amount, "tax_type": str(row.get("tax_type") or "").strip()})
    return fill_template(template, "customs_payment", normalized, all_text=True, **options)
