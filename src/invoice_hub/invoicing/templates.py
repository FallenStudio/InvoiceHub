"""Fill a user-supplied blank official e-tax Excel template (no built-in column layout).

The repository holds no verified copy of the official templates, so column
positions are never hard-coded. The user downloads the blank template from the
e-tax portal; we locate its header row, map each header to a field by name (or
by an explicit user mapping) and refuse to export when a required column cannot
be mapped, the layout is ambiguous, or any draft fails the INV-B gate. The
labels below are matching candidates, not a claim about the official headers.
Output is returned as bytes; placing the file is the caller's job (P4-05 part 2).
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from invoice_hub.invoicing.explanations import Finding, finding
from invoice_hub.invoicing.rules import BlueDraft, check_blue_draft, draft_totals

MAX_TEMPLATE_BYTES = 10 * 1024 * 1024
MAX_HEADER_SCAN_ROWS = 30
MAX_ROWS = 10_000
EXCEL_DIGITS = 15  # Excel stores IEEE doubles; more significant digits would be silently lost


@dataclass(frozen=True)
class FieldSpec:
    key: str
    labels: tuple[str, ...]
    kind: str = "text"  # text | money | decimal | rate | code19
    required: bool = False


_LINE_FIELDS = (
    FieldSpec("item_name", ("项目名称", "货物或应税劳务、服务名称", "商品名称"), required=True),
    FieldSpec("tax_code", ("商品和服务税收分类编码", "税收分类编码"), "code19", required=True),
    FieldSpec("spec", ("规格型号",)),
    FieldSpec("unit", ("单位",)),
    FieldSpec("quantity", ("数量",), "decimal"),
    FieldSpec("unit_price", ("单价",), "decimal"),
    FieldSpec("amount", ("金额",), "money", required=True),
    FieldSpec("tax_rate", ("税率", "税率/征收率", "征收率"), "rate", required=True),
    FieldSpec("tax_amount", ("税额",), "money"),
    FieldSpec("preferential_policy", ("优惠政策类型",)),
)

TEMPLATE_KINDS: dict[str, tuple[FieldSpec, ...]] = {
    "blue_detail": _LINE_FIELDS,
    "batch_issue": (
        FieldSpec("serial", ("发票流水号", "流水号", "序号"), required=True),
        FieldSpec("invoice_type", ("发票类型", "发票种类")),
        FieldSpec("buyer_name", ("购买方名称",), required=True),
        FieldSpec("buyer_tax_id", ("购买方纳税人识别号", "购买方统一社会信用代码/纳税人识别号")),
        FieldSpec("remark", ("备注",)),
        *_LINE_FIELDS,
    ),
    "item_catalog": (
        FieldSpec("item_name", ("项目名称",), required=True),
        FieldSpec("tax_code", ("商品和服务税收分类编码", "税收分类编码"), "code19", required=True),
        FieldSpec("spec", ("规格型号",)),
        FieldSpec("unit", ("单位",)),
        FieldSpec("unit_price", ("单价",), "decimal"),
        FieldSpec("tax_rate", ("税率", "税率/征收率", "征收率"), "rate"),
        FieldSpec("preferential_policy", ("优惠政策类型",)),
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


def _locate(workbook, specs, mapping, sheet, header_row):
    sheets = [workbook[sheet]] if sheet else workbook.worksheets
    if sheet and sheet not in workbook.sheetnames:
        raise TemplateRefused(f"模板中没有工作表「{sheet}」。")
    found = [(ws, hit) for ws in sheets if (hit := _match_header(ws, specs, mapping, header_row))]
    if not found:
        raise TemplateRefused("未在模板中识别到表头，请确认模板类型或提供字段映射。")
    if len(found) > 1:
        raise TemplateRefused("多个工作表都含可识别表头，请指定工作表。")
    ws, (row, columns, raw) = found[0]
    duplicated = [key for key, cols in columns.items() if len(cols) > 1]
    if duplicated:
        raise TemplateRefused("多个列映射到同一字段：" + "、".join(sorted(duplicated)))
    for merged in ws.merged_cells.ranges:
        if merged.min_row <= row <= merged.max_row:
            raise TemplateRefused("模板表头含合并单元格，请指定字段映射或使用单行表头模板。")
    return ws, row, {key: cols[0] for key, cols in columns.items()}, raw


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


def _cell_value(spec: FieldSpec, value, rate_style: str):
    if value is None or value == "":
        return None
    if spec.kind == "text":
        return str(value)
    if spec.kind == "code19":
        text = str(value)
        if not re.fullmatch(r"\d{19}", text):
            raise TemplateRefused("税收分类编码必须是 19 位数字。")
        return text  # text keeps all 19 digits; a number would round in Excel
    if spec.kind == "rate" and isinstance(value, str):
        return value
    if not isinstance(value, Decimal) or not value.is_finite():
        raise TemplateRefused(f"{spec.key} 须为 Decimal。")
    if spec.kind == "money" and value != value.quantize(Decimal("0.01")):
        raise TemplateRefused(f"{spec.key} 须精确到分。")
    if spec.kind == "rate" and rate_style == "percent":
        return f"{(value * 100).normalize():f}%"
    if len(value.normalize().as_tuple().digits) > EXCEL_DIGITS:
        raise TemplateRefused(f"{spec.key} 超过 Excel 15 位有效数字。")
    return value


def fill_template(template: bytes, kind: str, rows, *, mapping=None, sheet=None, header_row=None,
                  rate_style="fraction", extra_findings=(), totals=None) -> TemplateResult:
    if kind not in TEMPLATE_KINDS or rate_style not in RATE_STYLES:
        raise TemplateRefused("模板类型或税率写法无效。")
    rows = list(rows)
    if not rows or len(rows) > MAX_ROWS:
        raise TemplateRefused("导出行数须在 1 到 10000 之间。")
    specs = {spec.key: spec for spec in TEMPLATE_KINDS[kind]}
    workbook = _load(template)
    ws, head, columns, raw = _locate(workbook, specs.values(), mapping, sheet, header_row)
    unmapped = _check_columns(specs.values(), columns, raw)
    for row in ws.iter_rows(min_row=head + 1):
        if any(cell.value not in (None, "") for cell in row):
            raise TemplateRefused("模板表头下方已有内容，请提供空白模板。")
    written = []
    for offset, item in enumerate(rows, start=1):
        unknown = set(item) - set(specs)
        if unknown:
            raise TemplateRefused("导出行包含未知字段：" + "、".join(sorted(unknown)))
        values = {}
        for key, col in columns.items():
            value = _cell_value(specs[key], item.get(key), rate_style)
            if value is not None:
                ws.cell(row=head + offset, column=col, value=value)
                if specs[key].kind == "code19":
                    ws.cell(row=head + offset, column=col).number_format = "@"
            values[col] = value
        written.append(values)
    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()
    _verify_round_trip(content, ws.title, head, written)
    checklist = {
        "kind": kind,
        "template_sha256": hashlib.sha256(template).hexdigest(),
        "output_sha256": hashlib.sha256(content).hexdigest(),
        "sheet": ws.title,
        "header_row": head,
        "mapping": {raw[col]: key for key, col in sorted(columns.items(), key=lambda pair: pair[1])},
        "columns": {key: get_column_letter(col) for key, col in columns.items()},
        "unmapped_headers": unmapped,
        "row_count": len(rows),
        "rate_style": rate_style,
        "totals": {name: str(value) for name, value in (totals or {}).items()},
        "warnings": [item.as_dict() for item in extra_findings],
        "notes": [
            "列对应来自模板表头与字段名匹配，未内置官方列位；上传前请对照模板说明核对每列。",
            "税率列写法（小数或百分比、免税/不征税文字）须与模板填写说明一致。",
            "本文件只供用户在电子税务局人工上传审核，InvoiceHub 不提交、不开具。",
        ],
    }
    return TemplateResult(content, checklist)


def _verify_round_trip(content: bytes, title: str, head: int, written) -> None:
    ws = load_workbook(io.BytesIO(content))[title]
    for offset, values in enumerate(written, start=1):
        for col, expected in values.items():
            actual = ws.cell(row=head + offset, column=col).value
            if expected is None:
                ok = actual in (None, "")
            elif isinstance(expected, Decimal):
                ok = actual is not None and not isinstance(actual, str) and Decimal(repr(actual)) == expected
            else:
                ok = str(actual) == expected
            if not ok:
                raise TemplateRefused("写入后读回核对不一致，已拒绝导出。")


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


def export_blue_detail(template: bytes, draft: BlueDraft, **options) -> TemplateResult:
    warnings = _gate(draft)
    return fill_template(template, "blue_detail", _line_rows(draft), extra_findings=warnings,
                         totals=draft_totals(draft), **options)


@dataclass(frozen=True)
class BatchInvoice:
    serial: str
    buyer_name: str
    draft: BlueDraft
    buyer_tax_id: str = ""
    remark: str = ""


def export_batch_issue(template: bytes, invoices, **options) -> TemplateResult:
    invoices = list(invoices)
    serials = [item.serial for item in invoices]
    if not invoices or len(set(serials)) != len(serials) or not all(str(s).strip() for s in serials):
        raise TemplateRefused("批量开票流水号须非空且不重复。")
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
        if not re.fullmatch(r"\d{19}", code) or not str(item.get("item_name") or "").strip():
            raise TemplateRefused("项目信息须有项目名称和 19 位税收分类编码。",
                                  (finding("INV-B02", "block", "税收分类编码必须是 19 位数字。"),))
        rows.append(dict(item))
    return fill_template(template, "item_catalog", rows, **options)
