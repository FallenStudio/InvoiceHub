import io
import zipfile
from decimal import Decimal as D

import pytest
from openpyxl import Workbook, load_workbook

from invoice_hub.invoicing.rules import BlueDraft, DraftLine
from invoice_hub.invoicing.templates import (
    BatchInvoice,
    TemplateRefused,
    export_batch_issue,
    export_blue_detail,
    export_item_catalog,
    fill_template,
)

CODE = "1060201070000000000"
DETAIL_HEADERS = ["*项目名称", "*商品和服务税收分类编码", "规格型号", "单位", "数量", "单价", "*金额", "*税率", "税额", "优惠政策类型"]


def synthetic_template(headers=DETAIL_HEADERS, *, title_rows=1, extra_sheet=False, merged=False, prefill=False):
    """A synthetic stand-in; it is not a copy of any official template."""
    wb = Workbook()
    ws = wb.active
    ws.title = "明细"
    for row in range(1, title_rows + 1):
        ws.cell(row=row, column=1, value="填写说明：合成测试模板")
    head = title_rows + 1
    for col, text in enumerate(headers, start=1):
        ws.cell(row=head, column=col, value=text)
    if merged:
        ws.merge_cells(start_row=head, start_column=1, end_row=head, end_column=2)
    if prefill:
        ws.cell(row=head + 1, column=1, value="示例")
    if extra_sheet:
        other = wb.create_sheet("说明")
        other["A1"] = "保留不动"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def line(no=1, **kw):
    base = dict(line_no=no, item_name="*金属制品*螺栓", tax_code=CODE, rate_kind="taxable",
                amount=D("1234.56"), tax_amount=D("160.49"), tax_rate=D("0.13"),
                quantity=D("3"), unit_price=D("411.52"), spec="M8", unit="个")
    base.update(kw)
    return DraftLine(**base)


def draft(*lines, **kw):
    base = dict(invoice_type="special", price_mode="tax_exclusive", lines=lines or (line(),),
                available_credit=D("100000"), credit_basis="total_with_tax", taxpayer_status="general")
    base.update(kw)
    return BlueDraft(**base)


def sheet_rows(content, title="明细"):
    ws = load_workbook(io.BytesIO(content))[title]
    return [[cell.value for cell in row] for row in ws.iter_rows()]


def test_blue_detail_fills_by_header_name_and_reports_checklist():
    template = synthetic_template(extra_sheet=True)
    result = export_blue_detail(template, draft(line(), line(2, item_name="*金属制品*螺母", amount=D("10.00"),
                                                         tax_amount=D("1.30"), quantity=D("1"), unit_price=D("10"))))
    rows = sheet_rows(result.content)
    assert rows[1] == DETAIL_HEADERS
    assert rows[2][:9] == ["*金属制品*螺栓", CODE, "M8", "个", 3, 411.52, 1234.56, 0.13, 160.49]
    assert load_workbook(io.BytesIO(result.content))["说明"]["A1"].value == "保留不动"
    check = result.checklist
    assert check["header_row"] == 2 and check["row_count"] == 2 and check["unmapped_headers"] == []
    assert check["columns"]["tax_code"] == "B" and check["mapping"]["*金额"] == "amount"
    assert check["totals"] == {"total_with_tax": "1406.35", "tax": "161.79", "amount_without_tax": "1244.56"}
    assert any("不提交、不开具" in note for note in check["notes"])
    assert len(check["template_sha256"]) == 64 and check["output_sha256"] != check["template_sha256"]
    cell = load_workbook(io.BytesIO(result.content))["明细"]["B3"]
    assert cell.data_type == "s" and cell.number_format == "@"


def test_header_order_and_user_mapping_are_respected():
    headers = ["税额", "金额", "税率", "商品编码", "货物名称", "备用列"]
    template = synthetic_template(headers)
    with pytest.raises(TemplateRefused, match="缺少必要列"):
        export_blue_detail(template, draft())
    result = export_blue_detail(template, draft(), mapping={"商品编码": "tax_code", "货物名称": "item_name"})
    assert sheet_rows(result.content)[2][:5] == [160.49, 1234.56, 0.13, CODE, "*金属制品*螺栓"]
    assert result.checklist["unmapped_headers"] == ["备用列"]
    with pytest.raises(TemplateRefused, match="未知字段"):
        export_blue_detail(template, draft(), mapping={"备用列": "secret"})


def test_unmapped_required_marked_column_refuses():
    template = synthetic_template([*DETAIL_HEADERS, "*开票人"])
    with pytest.raises(TemplateRefused, match="必填列无法对应：\\*开票人"):
        export_blue_detail(template, draft())


@pytest.mark.parametrize(("kwargs", "message"), [
    ({"merged": True}, "合并单元格"),
    ({"prefill": True}, "已有内容"),
])
def test_ambiguous_or_non_blank_templates_refuse(kwargs, message):
    with pytest.raises(TemplateRefused, match=message):
        export_blue_detail(synthetic_template(**kwargs), draft())


def test_multiple_header_sheets_need_explicit_sheet():
    wb = Workbook()
    for title in ("甲", "乙"):
        ws = wb.create_sheet(title)
        ws.append(DETAIL_HEADERS)
    wb.remove(wb["Sheet"])
    buffer = io.BytesIO()
    wb.save(buffer)
    with pytest.raises(TemplateRefused, match="指定工作表"):
        export_blue_detail(buffer.getvalue(), draft())
    result = export_blue_detail(buffer.getvalue(), draft(), sheet="乙")
    assert result.checklist["sheet"] == "乙" and result.checklist["header_row"] == 1


def test_non_xlsx_oversize_and_macro_templates_refuse():
    with pytest.raises(TemplateRefused, match="不是 .xlsx"):
        export_blue_detail(b"not a zip", draft())
    with pytest.raises(TemplateRefused, match="10 MiB"):
        export_blue_detail(b"x" * (10 * 1024 * 1024 + 1), draft())
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(synthetic_template())) as src, zipfile.ZipFile(buffer, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("xl/vbaProject.bin", b"macro")
    with pytest.raises(TemplateRefused, match="含宏"):
        export_blue_detail(buffer.getvalue(), draft())


def test_blocked_draft_never_exports():
    with pytest.raises(TemplateRefused) as caught:
        export_blue_detail(synthetic_template(), draft(available_credit=D("1.00")))
    assert [item.code for item in caught.value.findings if item.severity == "block"] == ["INV-B03"]
    exempt = line(rate_kind="exempt", tax_rate=None, tax_amount=D("0.00"), preferential_policy="免税")
    with pytest.raises(TemplateRefused) as caught:
        export_blue_detail(synthetic_template(), draft(exempt))
    assert "INV-B01" in [item.code for item in caught.value.findings]


def test_warnings_pass_through_and_rate_styles():
    duplicated = draft(line(), line(2), invoice_type="ordinary")
    result = export_blue_detail(synthetic_template(), duplicated, rate_style="percent")
    assert [w["code"] for w in result.checklist["warnings"]] == ["INV-B06"]
    assert sheet_rows(result.content)[2][7] == "13%"
    exempt = line(rate_kind="exempt", tax_rate=None, tax_amount=D("0.00"), preferential_policy="免税",
                  tax_code="3040201000000000000")
    assert sheet_rows(export_blue_detail(synthetic_template(), draft(exempt, invoice_type="ordinary")).content)[2][7] == "免税"


def test_precision_limits_are_enforced_not_silently_rounded():
    template = synthetic_template()
    base = {"item_name": "x", "tax_code": CODE, "amount": D("1.00"), "tax_rate": D("0.13")}
    with pytest.raises(TemplateRefused, match="精确到分"):
        fill_template(template, "blue_detail", [{**base, "amount": D("1.005")}])
    with pytest.raises(TemplateRefused, match="15 位"):
        fill_template(template, "blue_detail", [{**base, "unit_price": D("1.234567890123456")}])
    with pytest.raises(TemplateRefused, match="Decimal"):
        fill_template(template, "blue_detail", [{**base, "amount": 1.0}])
    ok = fill_template(template, "blue_detail", [{**base, "unit_price": D("0.12345678901234")}])
    assert sheet_rows(ok.content)[2][5] == 0.12345678901234
    with pytest.raises(TemplateRefused, match="未知字段"):
        fill_template(template, "blue_detail", [{**base, "buyer_tax_id": "x"}])


def test_batch_issue_groups_rows_by_serial_and_refuses_whole_batch_on_any_block():
    headers = ["*发票流水号", "发票类型", "*购买方名称", "购买方纳税人识别号", "备注", *DETAIL_HEADERS]
    template = synthetic_template(headers, title_rows=0)
    invoices = [BatchInvoice("A1", "合成购买方甲", draft(line(), line(2, item_name="*金属制品*螺母"))),
                BatchInvoice("A2", "合成购买方乙", draft(invoice_type="ordinary"), remark="合成")]
    result = export_batch_issue(template, invoices)
    rows = sheet_rows(result.content)
    assert [row[0] for row in rows[1:]] == ["A1", "A1", "A2"]
    assert rows[3][1] == "普通发票" and rows[3][4] == "合成"
    assert result.checklist["invoice_count"] == 2 and result.checklist["row_count"] == 3
    with pytest.raises(TemplateRefused, match="整批"):
        export_batch_issue(template, [*invoices, BatchInvoice("A3", "丙", draft(available_credit=None))])
    with pytest.raises(TemplateRefused, match="不重复"):
        export_batch_issue(template, [invoices[0], invoices[0]])


def test_item_catalog_requires_code_and_name():
    template = synthetic_template(["*项目名称", "*商品和服务税收分类编码", "单位", "单价"])
    result = export_item_catalog(template, [{"item_name": "*金属制品*螺栓", "tax_code": CODE, "unit": "个",
                                             "unit_price": D("1.20")}])
    assert sheet_rows(result.content)[2] == ["*金属制品*螺栓", CODE, "个", 1.2]
    with pytest.raises(TemplateRefused):
        export_item_catalog(template, [{"item_name": "x", "tax_code": "123"}])
