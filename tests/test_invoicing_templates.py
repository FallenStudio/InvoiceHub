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


def synthetic_official_batch_template(version="pt:20260401"):
    """Minimal synthetic isomorphic pt:20260401 4-sheet workbook (not an official binary)."""
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "1-发票基本信息"
    ws1["A1"] = "填表说明：合成批量导入测试模板"
    ws1.merge_cells("A1:AM1")
    h1 = [
        "发票流水号", "发票类型", "特定业务类型", "是否含税", "受票方自然人标识",
        "购买方名称", "购买方纳税人识别号", "购买方证件类型", "购买方证件号码", "购买方国籍（或地区）",
        "购买方地址", "购买方所在地区（报废产品收购必填）", None, None, None,
        "购买方详细地址（报废产品收购必填）", "购买方电话", "购买方开户银行", "购买方银行账号",
        "是否展示购买方地址电话银行账号", "是否开具涉税专业服务发票品目", "涉税专业服务协议编号",
        "备注", "报废产品销售类型", "每千克煤炭\n发热量", "干基全硫", "干燥无灰基挥发分",
        "销售方开户行", "销售方银行账号", "是否展示销售方地址电话银行账号", "购买方邮箱",
        "购买方经办人姓名", "购买方经办人证件类型", "购买方经办人证件号码", "经办人国籍(地区)",
        "经办人自然人纳税人识别号", "放弃享受减按1%征收率\n原因", "收款人", "复核人",
    ]
    for c, v in enumerate(h1, start=1):
        ws1.cell(row=3, column=c, value=v)
    ws1.merge_cells("L3:O3")

    ver = wb.create_sheet("excelVersion")
    ver.sheet_state = "hidden"
    ver["A4"] = version

    ws2 = wb.create_sheet("2-发票明细信息")
    ws2["A1"] = "填表说明：明细"
    h2 = [
        "发票流水号", "项目名称", "商品和服务税收编码", "规格型号", "单位", "数量", "单价",
        "金额", "税率", "折扣金额", "是否使用优惠政策", "优惠政策类型", "即征即退类型", "煤炭种类",
    ]
    for c, v in enumerate(h2, start=1):
        ws2.cell(row=3, column=c, value=v)

    ws3 = wb.create_sheet("3-特定业务信息")
    ws3["A3"] = "发票流水号"
    ws3["B1"] = "建筑服务：\n说明"
    ws3.merge_cells("B1:G1")
    for idx, name in enumerate(["建筑服务发生地", "发生地详细地址", "建筑项目名称",
                                "土地增值税项目编号", "跨地市标志", "跨区域涉税事项报验管理编号"], start=2):
        ws3.cell(row=3, column=idx, value=name)
    ws3["H1"] = "不动产租赁\n说明"
    ws3.merge_cells("H1:N1")
    for idx, name in enumerate(["产权证书/不动产权证号码", "不动产地址", "不动产详细地址",
                                "租赁期起", "租赁期止", "跨地市标志", "面积单位"], start=8):
        ws3.cell(row=3, column=idx, value=name)

    ws4 = wb.create_sheet("4-附加要素信息")
    ws4["A1"] = "填表说明：附加要素"
    for c, v in enumerate(["发票流水号", "附加要素名称", "附加要素内容"], start=1):
        ws4.cell(row=3, column=c, value=v)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def synthetic_official_detail_template(version="mx;20250501"):
    """Minimal synthetic isomorphic mx;20250501 2-sheet workbook (not an official binary)."""
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "1-明细模板"
    ws1["A1"] = "填表说明：合成项目明细测试模板"
    ws1.merge_cells("A1:K1")
    h1 = [
        "项目名称", "商品和服务税收分类编码", "规格型号", "单位", "商品数量", "商品单价",
        "金额", "税率", "折扣金额", "优惠政策类型", "煤炭种类",
    ]
    for c, v in enumerate(h1, start=1):
        ws1.cell(row=3, column=c, value=v)
    ws1.cell(row=3, column=21, value="是否开具涉税专业服务发票品目")
    ws1.cell(row=3, column=22, value="涉税专业服务协议编号")

    ver = wb.create_sheet("excelVersion")
    ver.sheet_state = "hidden"
    ver["A4"] = version

    ws2 = wb.create_sheet("2-特定业务信息")
    ws2["A1"] = "不动产销售\n说明"
    ws2.merge_cells("A1:I1")
    for c, v in enumerate(["产权证书/不动产权证号码", "不动产地址", "不动产详细地址",
                           "不动产单元代码/网签合同备案编码", "土地增值税项目编号",
                           "核定计税价格", "实际成交含税金额", "跨地市标志", "面积单位"], start=1):
        ws2.cell(row=3, column=c, value=v)
    ws2["J1"] = "不动产租赁\n说明"
    ws2.merge_cells("J1:Q1")
    for c, v in enumerate(["产权证书/不动产权证号码", "不动产地址", "不动产详细地址",
                           "租赁期起", "租赁期止", "跨地市标志", "面积单位", "车牌号"], start=10):
        ws2.cell(row=3, column=c, value=v)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_official_batch_pt20260401_multisheet_text_folding_and_guards():
    tpl = synthetic_official_batch_template()
    d_goods = draft(
        line(1, amount=D("1000.00"), tax_amount=D("130.00"), quantity=D("10"), unit_price=D("100")),
        line(2, amount=D("-40.00"), tax_amount=D("-5.20"), quantity=None, unit_price=None, discount_of=1),
        extra_elements=(("项目编号", "PRJ-01"),),
    )
    d_build = draft(
        line(1, item_name="*建筑服务*合成工程", tax_code="3050101000000000000", tax_rate=D("0.09"),
             amount=D("10900.00"), tax_amount=D("900.00"), quantity=D("1"), unit_price=D("10900")),
        invoice_type="ordinary",
        price_mode="tax_inclusive",
        specific_business="建筑服务",
        registered_specific_businesses=frozenset({"建筑服务"}),
        specific_elements={
            "建筑服务发生地": "江苏省南通市崇川区", "发生地详细地址": "合成路8号",
            "建筑项目名称": "合成工程", "跨地市标志": "是", "跨区域涉税事项报验管理编号": "BY-01",
        },
    )
    d_scrap = draft(
        line(1, item_name="*报废机动车*废车", tax_code="1110701000000000000", rate_kind="exempt",
             tax_rate=None, amount=D("500.00"), tax_amount=D("0.00"), quantity=D("1"), unit_price=D("500"),
             preferential_policy="免税"),
        invoice_type="ordinary",
        specific_business="报废产品收购",
        registered_specific_businesses=frozenset({"报废产品收购"}),
    )
    result = export_batch_issue(tpl, [
        BatchInvoice("B001", "合成买方甲", d_goods, buyer_tax_id="91320000000000001X", remark="测试备注"),
        BatchInvoice("B002", "合成买方乙", d_build, buyer_tax_id="91320000000000002Y"),
        BatchInvoice(
            "B003", "合成个人卖方", d_scrap, buyer_tax_id="110101199001010011",
            buyer_is_natural_person=True, buyer_id_type="居民身份证", buyer_id_number="110101199001010011",
            buyer_nationality="中华人民共和国", buyer_region=("江苏省", "南通市", "崇川区", "和平桥街道"),
            buyer_detail_address="合成路99号", buyer_phone="13800000000",
            scrap_sale_type="销售自己使用过的报废产品",
        ),
    ])
    check = result.checklist
    assert check["template_version"] == "pt:20260401"
    assert check["layout"] == "official_batch_multi_sheet"
    assert check["sheets_written"] == ["1-发票基本信息", "2-发票明细信息", "3-特定业务信息", "4-附加要素信息"]
    assert check["invoice_count"] == 3 and check["row_count"] == 3

    wb = load_workbook(io.BytesIO(result.content))
    assert wb["excelVersion"]["A4"].value == "pt:20260401"
    # All written cells must be text "@"
    assert wb["1-发票基本信息"]["D4"].value == "否" and wb["1-发票基本信息"]["D4"].number_format == "@"
    assert wb["1-发票基本信息"]["L6"].value == "江苏省" and wb["1-发票基本信息"]["O6"].value == "和平桥街道"
    assert wb["2-发票明细信息"]["H4"].value == "1000.00" and wb["2-发票明细信息"]["J4"].value == "40.00"
    assert wb["2-发票明细信息"]["I6"].value == "0" and wb["2-发票明细信息"]["K6"].value == "是"
    assert wb["3-特定业务信息"]["F4"].value == "是" and wb["3-特定业务信息"]["G4"].value == "BY-01"
    assert wb["4-附加要素信息"]["B4"].value == "项目编号" and wb["4-附加要素信息"]["C4"].value == "PRJ-01"

    # Official batch refusal guards
    with pytest.raises(TemplateRefused):
        export_batch_issue(tpl, [BatchInvoice("B1", "甲", draft(differential_tax=True), buyer_tax_id="91320000000000001X")])
    with pytest.raises(TemplateRefused):
        export_batch_issue(tpl, [BatchInvoice("B1", "甲", draft(), buyer_tax_id="")])
    with pytest.raises(TemplateRefused):
        export_batch_issue(tpl, [BatchInvoice("B1", "甲", draft(invoice_type="ordinary"), buyer_tax_id="")])


def test_official_detail_mx20250501_strips_category_folds_discount_and_writes_specific():
    tpl = synthetic_official_detail_template()
    d_lease = draft(
        line(1, item_name="*经营租赁*合成房屋租赁", tax_code="3040502020200000000", tax_rate=D("0.09"),
             amount=D("200.00"), tax_amount=D("18.00"), quantity=D("2"), unit_price=D("100"), unit="小时"),
        line(2, item_name="*经营租赁*合成房屋租赁", tax_code="3040502020200000000", tax_rate=D("0.09"),
             amount=D("-10.00"), tax_amount=D("-0.90"), quantity=None, unit_price=None, discount_of=1),
        specific_business="不动产经营租赁服务",
        registered_specific_businesses=frozenset({"不动产经营租赁服务"}),
        specific_elements={
            "产权证书/不动产权证号码": "无", "不动产地址": "江苏省南通市崇川区",
            "不动产详细地址": "合成路1号", "租赁期起": "202604010900", "租赁期止": "202604011100",
            "跨地市标志": "否", "面积单位": "平方米",
        },
        tax_service_agency=True,
        tax_service_protocol="XY-2026-88",
    )
    res = export_blue_detail(tpl, d_lease)
    assert res.checklist["template_version"] == "mx;20250501"
    assert res.checklist["sheets_written"] == ["1-明细模板", "2-特定业务信息"]
    assert res.checklist["row_count"] == 1 and res.checklist["specific_row_count"] == 1
    wb = load_workbook(io.BytesIO(res.content))
    ws1 = wb["1-明细模板"]
    assert ws1["A4"].value == "合成房屋租赁" and ws1["A4"].number_format == "@"
    assert ws1["E4"].value == "2" and ws1["F4"].value == "100"
    assert ws1["I4"].value == "10.00" and ws1["U4"].value == "是" and ws1["V4"].value == "XY-2026-88"
    ws2 = wb["2-特定业务信息"]
    assert ws2["M4"].value == "202604010900" and ws2["O4"].value == "否" and ws2["P4"].value == "平方米"

    # Unsupported business mode in mx;20250501 must refuse
    d_travel = draft(
        specific_business="旅客运输服务",
        registered_specific_businesses=frozenset({"旅客运输服务"}),
        specific_elements={
            "出行人": "甲", "出行日期": "20260401", "出行人证件类型": "居民身份证",
            "出行人证件号码": "110101199001010011", "出发地": "北京市东城区",
            "到达地": "上海市黄浦区", "交通工具类型": "火车", "等级": "二等座",
        },
    )
    with pytest.raises(TemplateRefused, match="不支持"):
        export_blue_detail(tpl, d_travel)


def _synthetic_aux_template(headers, version="aux:test-1"):
    wb = Workbook()
    ws = wb.active
    ws.title = "清单"
    ws.append(headers)
    wb.create_sheet("excelVersion")["A1"] = version
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_invoice_booking_template_writes_reads_back_and_keeps_version():
    from invoice_hub.invoicing.templates import export_invoice_booking

    template = _synthetic_aux_template(["发票代码", "发票号码", "开票日期", "入账状态", "入账时间"])
    result = export_invoice_booking(template, [{
        "invoice_code": "010000000000", "invoice_number": "12345678", "issue_date": "2026-01-05",
        "booking_status": "已入账(企业所得税税前扣除)", "booking_time": "2026-01-06",
    }])
    wb = load_workbook(io.BytesIO(result.content))
    ws = wb["清单"]

    assert [cell.value for cell in ws[2]] == [
        "010000000000", "12345678", "2026-01-05", "已入账（企业所得税税前扣除）", "2026-01-06",
    ]
    assert all(cell.number_format == "@" for cell in ws[2])
    assert wb["excelVersion"]["A1"].value == "aux:test-1"
    assert result.checklist["kind"] == "invoice_booking"
    assert result.checklist["template_version"] == "aux:test-1"
    assert result.checklist["all_text"] is True and result.checklist["row_count"] == 1
    with pytest.raises(TemplateRefused, match="重复"):
        export_invoice_booking(template, [
            {"invoice_number": "12345678", "issue_date": "2026-01-05", "booking_status": "未入账"},
            {"invoice_number": "12345678", "issue_date": "2026-01-05", "booking_status": "未入账"},
        ])
    with pytest.raises(TemplateRefused, match="入账状态"):
        export_invoice_booking(template, [{"invoice_number": "12345678", "issue_date": "2026-01-05", "booking_status": "随意"}])
    with pytest.raises(TemplateRefused, match="开票日期"):
        export_invoice_booking(template, [{"invoice_number": "12345678", "issue_date": "20260105", "booking_status": "未入账"}])
    with pytest.raises(TemplateRefused, match="缺少必要列"):
        export_invoice_booking(_synthetic_aux_template(["发票号码", "开票日期"]), [{
            "invoice_number": "12345678", "issue_date": "2026-01-05", "booking_status": "未入账",
        }])


def test_invoice_verification_template_requires_dates_and_seller_tax_ids():
    from invoice_hub.invoicing.templates import export_invoice_verification

    template = _synthetic_aux_template(["发票代码", "发票号码", "开票日期", "销售方识别号"])
    result = export_invoice_verification(template, [{
        "invoice_code": "", "invoice_number": "1" * 20, "issue_date": "2026-01-05", "seller_tax_id": "91320000000000001X",
    }])
    ws = load_workbook(io.BytesIO(result.content))["清单"]
    assert ws["A2"].value is None and ws["B2"].value == "1" * 20
    assert ws["B2"].number_format == "@" and ws["D2"].value == "91320000000000001X"
    assert result.checklist["kind"] == "invoice_verification"
    with pytest.raises(TemplateRefused, match="销售方识别号"):
        export_invoice_verification(template, [{
            "invoice_number": "12345678", "issue_date": "2026-01-05", "seller_tax_id": "bad id",
        }])


def test_customs_payment_template_requires_amount_and_uses_decimal():
    from invoice_hub.invoicing.templates import export_customs_payment

    template = _synthetic_aux_template(["海关缴款书号码", "填发日期", "税款金额", "税种"])
    result = export_customs_payment(template, [{
        "customs_number": "020120261000000001", "issue_date": "2026-01-05", "tax_amount": D("123.45"), "tax_type": "增值税",
    }])
    ws = load_workbook(io.BytesIO(result.content))["清单"]
    assert ws["A2"].value == "020120261000000001" and ws["C2"].value == "123.45"
    assert ws["C2"].number_format == "@" and ws["D2"].value == "增值税"
    assert result.checklist["kind"] == "customs_payment"
    with pytest.raises(TemplateRefused, match="精确到分"):
        export_customs_payment(template, [{
            "customs_number": "020120261000000001", "issue_date": "2026-01-05", "tax_amount": D("1.005"), "tax_type": "增值税",
        }])
    with pytest.raises(TemplateRefused, match="海关缴款书号码"):
        export_customs_payment(template, [{
            "customs_number": "bad", "issue_date": "2026-01-05", "tax_amount": D("1.00"), "tax_type": "增值税",
        }])


def test_ancillary_templates_block_formula_injection_bad_dates_fullwidth_and_neg_zero(monkeypatch):
    import invoice_hub.invoicing.templates as tpl_mod
    from invoice_hub.invoicing.templates import (
        export_customs_payment,
        export_invoice_booking,
        export_invoice_verification,
    )

    customs_tpl = _synthetic_aux_template(["海关缴款书号码", "填发日期", "税款金额", "税种"])
    for payload in ("=CMD|' /C calc'!A0", "+1+1", "-2+3", "@SUM(1,2)", "\t=1", " =1"):
        with pytest.raises(TemplateRefused, match="公式前缀"):
            export_customs_payment(customs_tpl, [{
                "customs_number": "020120261000000001", "issue_date": "2026-01-05",
                "tax_amount": D("10.00"), "tax_type": payload,
            }])
    with pytest.raises(TemplateRefused, match="非负 Decimal"):
        export_customs_payment(customs_tpl, [{
            "customs_number": "020120261000000001", "issue_date": "2026-01-05",
            "tax_amount": D("-0.00"), "tax_type": "增值税",
        }])
    with pytest.raises(TemplateRefused, match="有效 YYYY-MM-DD"):
        export_customs_payment(customs_tpl, [{
            "customs_number": "020120261000000001", "issue_date": "2026-02-31",
            "tax_amount": D("10.00"), "tax_type": "增值税",
        }])

    booking_tpl = _synthetic_aux_template(["发票代码", "发票号码", "开票日期", "入账状态", "入账时间"])
    with pytest.raises(TemplateRefused, match="发票号码"):
        export_invoice_booking(booking_tpl, [{
            "invoice_code": "010000000000", "invoice_number": "１２３４５６７８",
            "issue_date": "2026-01-05", "booking_status": "未入账",
        }])
    with pytest.raises(TemplateRefused, match="入账时间"):
        export_invoice_booking(booking_tpl, [{
            "invoice_number": "12345678", "issue_date": "2026-01-05",
            "booking_status": "未入账", "booking_time": "2026-01-05;garbage",
        }])

    verify_tpl = _synthetic_aux_template(["发票代码", "发票号码", "开票日期", "销售方识别号"])
    with pytest.raises(TemplateRefused, match="发票代码"):
        export_invoice_verification(verify_tpl, [{
            "invoice_code": "０１００００００００００", "invoice_number": "12345678", "issue_date": "2026-01-05",
        }])

    # Prove fill_template forwards all_text=True to _verify_round_trip (catches missing '@' format).
    seen_flags: list[bool] = []
    real_verify = tpl_mod._verify_round_trip

    def spy_verify(content, sheet_records, expected_version=None):
        seen_flags.extend(flag for *_rest, flag in sheet_records)
        return real_verify(content, sheet_records, expected_version=expected_version)

    monkeypatch.setattr(tpl_mod, "_verify_round_trip", spy_verify)
    export_customs_payment(customs_tpl, [{
        "customs_number": "020120261000000001", "issue_date": "2026-01-05",
        "tax_amount": D("10.00"), "tax_type": "增值税",
    }])
    assert seen_flags == [True]
