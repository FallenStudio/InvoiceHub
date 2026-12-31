from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from invoice_hub.invoicing import red_letter as rl
from invoice_hub.invoicing import usage_risk as ur
from invoice_hub.invoicing.explanations import BLOCK, EXPLANATIONS, INFO, WARN, finding
from invoice_hub.invoicing.rules import (
    BlueDraft,
    DraftLine,
    check_blue_draft,
    check_category_deletion,
    check_element_deletion,
    draft_totals,
    group_delivered_formats,
    to_decimal,
)

CODE_GOODS = "1060201070000000000"
CODE_SERVICE = "3040201000000000000"
CODE_NOSALE = "6000000000000000000"


def line(no=1, **kw):
    base = dict(line_no=no, item_name="*金属制品*螺栓", tax_code=CODE_GOODS, rate_kind="taxable",
                amount=D("100.00"), tax_amount=D("13.00"), tax_rate=D("0.13"),
                quantity=D("10"), unit_price=D("10"), spec="M8", unit="个")
    base.update(kw)
    return DraftLine(**base)


def draft(*lines, **kw):
    base = dict(invoice_type="special", price_mode="tax_exclusive", lines=lines or (line(),),
                available_credit=D("100000"), credit_basis="total_with_tax", taxpayer_status="general")
    base.update(kw)
    return BlueDraft(**base)


def codes(result, severity=None):
    items = result.findings if hasattr(result, "findings") else result
    return [item.code for item in items if severity is None or item.severity == severity]


def test_clean_draft_passes_with_only_code_tree_notice():
    result = check_blue_draft(draft())
    assert not result.blocked
    assert [(f.code, f.severity) for f in result.findings] == [("INV-B06", INFO)]
    assert draft_totals(draft()) == {"total_with_tax": D("113.00"), "tax": D("13.00"), "amount_without_tax": D("100.00")}


def test_every_finding_code_has_three_layer_explanation():
    for code, info in EXPLANATIONS.items():
        assert info.title and info.beginner and info.intermediate and info.reference, code
        assert "复核" in info.reference
    payload = finding("INV-B01", BLOCK, "x", 1).as_dict()
    assert payload["explanation"]["policy_reviewed"] is False
    with pytest.raises(ValueError):
        finding("INV-X99", BLOCK, "x")


@pytest.mark.parametrize("kind", ["exempt", "non_taxable", "zero_rate"])
def test_b01_special_invoice_rejects_exempt_non_taxable_zero(kind):
    bad = line(rate_kind=kind, tax_rate=D("0") if kind == "zero_rate" else None, tax_amount=D("0"),
               preferential_policy="免征增值税" if kind == "exempt" else "")
    assert "INV-B01" in codes(check_blue_draft(draft(bad)), BLOCK)
    assert "INV-B01" not in codes(check_blue_draft(draft(bad, invoice_type="ordinary")))


def test_b02_code_head_and_preferential_type():
    exempt = dict(rate_kind="exempt", tax_rate=None, tax_amount=D("0"))
    ordinary = {"invoice_type": "ordinary"}
    assert "INV-B02" in codes(check_blue_draft(draft(line(tax_code="12345"), **ordinary)), BLOCK)
    nosale = check_blue_draft(draft(line(tax_code=CODE_NOSALE, preferential_policy="免税", **exempt), **ordinary))
    assert any("6 开头" in f.message for f in nosale.findings)
    no_type = check_blue_draft(draft(line(tax_code=CODE_SERVICE, **exempt), **ordinary))
    assert any("优惠政策类型" in f.message for f in no_type.findings)
    ok = check_blue_draft(draft(line(tax_code=CODE_SERVICE, preferential_policy="免税", **exempt), **ordinary))
    assert not ok.blocked
    flagged = check_blue_draft(draft(line(uses_preferential=True)))
    assert any("优惠政策类型" in f.message for f in flagged.findings)


def test_b03_credit_limit_unknown_basis_and_shortfall():
    assert "INV-B03" in codes(check_blue_draft(draft(available_credit=None)), BLOCK)
    assert "INV-B03" in codes(check_blue_draft(draft(credit_basis=None)), BLOCK)
    short = check_blue_draft(draft(available_credit=D("112.99")))
    hit = next(f for f in short.findings if f.code == "INV-B03")
    assert hit.facts["shortfall"] == "0.01" and hit.facts["procedure"][0] == "发起"
    assert not check_blue_draft(draft(available_credit=D("100.00"), credit_basis="amount_without_tax")).blocked


def test_b04_specific_business_registration_and_elements():
    travel = dict(specific_business="旅客运输", registered_specific_businesses=frozenset({"旅客运输"}))
    missing = check_blue_draft(draft(**travel, specific_elements={"出行人": "甲"}))
    hit = next(f for f in missing.findings if f.code == "INV-B04")
    assert "出行日期" in hit.facts["missing"] and "出行人" not in hit.facts["missing"]
    full = {
        "出行人": "甲", "出行日期": "20260401", "证件类型": "居民身份证", "证件号码": "110101199001010011",
        "出发地": "北京市东城区", "到达地": "上海市黄浦区", "交通工具类型": "火车", "等级": "二等座",
    }
    assert not check_blue_draft(draft(**travel, specific_elements=full)).blocked
    bad_transport = {**full, "交通工具类型": "热气球"}
    assert "INV-B04" in codes(check_blue_draft(draft(**travel, specific_elements=bad_transport)), BLOCK)
    bad_grade = {**full, "等级": "豪华卧铺"}
    assert "INV-B04" in codes(check_blue_draft(draft(**travel, specific_elements=bad_grade)), BLOCK)
    unregistered = check_blue_draft(draft(specific_business="旅客运输", specific_elements=full))
    assert "INV-B04" in codes(unregistered, BLOCK)
    unknown = check_blue_draft(draft(specific_business="稀土", registered_specific_businesses=frozenset({"稀土"})))
    assert any("尚未收录" in f.message for f in unknown.findings)


def test_b04_all_verified_specific_businesses_from_official_templates():
    # 建筑服务: cross-city flag vs report number mutual constraint
    build_base = {
        "建筑服务发生地": "江苏省南通市崇川区", "发生地详细地址": "合成路1号",
        "建筑项目名称": "合成工程", "跨地市标志": "是", "跨区域涉税事项报验管理编号": "BY-001",
    }
    assert not check_blue_draft(draft(
        specific_business="建筑服务", registered_specific_businesses=frozenset({"建筑服务"}),
        specific_elements=build_base,
    )).blocked
    assert "INV-B04" in codes(check_blue_draft(draft(
        specific_business="建筑服务", registered_specific_businesses=frozenset({"建筑服务"}),
        specific_elements={**build_base, "跨区域涉税事项报验管理编号": ""},
    )), BLOCK)
    assert "INV-B04" in codes(check_blue_draft(draft(
        specific_business="建筑服务", registered_specific_businesses=frozenset({"建筑服务"}),
        specific_elements={**build_base, "跨地市标志": "否"},
    )), BLOCK)

    # 货物运输服务: vehicle type enum
    freight = {
        "起运地": "江苏省南通市崇川区", "到达地": "上海市浦东新区",
        "运输工具种类": "公路运输", "运输工具牌号": "苏F00001", "运输货物名称": "合成建材",
    }
    assert not check_blue_draft(draft(
        specific_business="货物运输服务", registered_specific_businesses=frozenset({"货物运输服务"}),
        specific_elements=freight,
    )).blocked
    assert "INV-B04" in codes(check_blue_draft(draft(
        specific_business="货物运输服务", registered_specific_businesses=frozenset({"货物运输服务"}),
        specific_elements={**freight, "运输工具种类": "马车"},
    )), BLOCK)

    # 不动产经营租赁服务: 8-digit date vs 12-digit minute date for 3040502020200000000
    lease = {
        "产权证书/不动产权证号码": "无", "不动产地址": "江苏省南通市崇川区", "不动产详细地址": "合成街道8号",
        "租赁期起": "20260401", "租赁期止": "20260430", "跨地市标志": "否", "面积单位": "平方米",
    }
    assert not check_blue_draft(draft(
        specific_business="不动产经营租赁服务", registered_specific_businesses=frozenset({"不动产经营租赁服务"}),
        specific_elements=lease,
    )).blocked
    assert "INV-B04" in codes(check_blue_draft(draft(
        line(tax_code="3040502020200000000"),
        specific_business="不动产经营租赁服务", registered_specific_businesses=frozenset({"不动产经营租赁服务"}),
        specific_elements=lease,
    )), BLOCK)
    assert not check_blue_draft(draft(
        line(tax_code="3040502020200000000"),
        specific_business="不动产经营租赁服务", registered_specific_businesses=frozenset({"不动产经营租赁服务"}),
        specific_elements={**lease, "租赁期起": "202604010900", "租赁期止": "202604011800"},
    )).blocked

    # 拖拉机和联合收割机: registration flag vs engine/chassis mutual constraint
    assert not check_blue_draft(draft(
        specific_business="拖拉机和联合收割机", registered_specific_businesses=frozenset({"拖拉机和联合收割机"}),
        specific_elements={"是否用于办理拖拉机和联合收割机登记": "是", "发动机号码": "ENG-001"},
    )).blocked
    assert "INV-B04" in codes(check_blue_draft(draft(
        specific_business="拖拉机和联合收割机", registered_specific_businesses=frozenset({"拖拉机和联合收割机"}),
        specific_elements={"是否用于办理拖拉机和联合收割机登记": "否", "发动机号码": "ENG-001"},
    )), BLOCK)


def test_b10_industry_rules_row_limits_and_extra_elements():
    # Coal type & 10M metrics threshold
    coal_line = line(tax_code="1020101000000000000", coal_type="市场煤")
    assert not check_blue_draft(draft(coal_line)).blocked
    assert "INV-B10" in codes(check_blue_draft(draft(line(tax_code="1020101000000000000"))), BLOCK)
    assert "INV-B10" in codes(check_blue_draft(draft(coal_line, coal_calorific_value="5500")), BLOCK)
    big_coal = line(tax_code="1020101000000000000", coal_type="市场煤",
                    amount=D("10000000.00"), tax_amount=D("1300000.00"), quantity=D("10000"), unit_price=D("1000"))
    assert "INV-B10" in codes(check_blue_draft(draft(big_coal, available_credit=D("20000000"))), BLOCK)
    assert not check_blue_draft(draft(
        big_coal, available_credit=D("20000000"),
        coal_calorific_value="5500", coal_total_sulfur="0.80", coal_volatile_matter="32.10",
    )).blocked

    # E-cigarette & cigarette & agricultural rules
    assert "INV-B10" in codes(check_blue_draft(draft(
        line(unit="支", quantity=D("1.5"), unit_price=D("10"), amount=D("15.00"), tax_amount=D("1.95")),
        specific_business="电子烟", registered_specific_businesses=frozenset({"电子烟"}),
    )), BLOCK)
    assert not check_blue_draft(draft(
        line(unit="盒", quantity=D("2"), unit_price=D("50"), amount=D("100.00"), tax_amount=D("13.00")),
        specific_business="电子烟", registered_specific_businesses=frozenset({"电子烟"}),
    )).blocked
    assert "INV-B10" in codes(check_blue_draft(draft(
        line(unit="箱"), specific_business="卷烟", registered_specific_businesses=frozenset({"卷烟"}),
    )), BLOCK)
    agri_bad = line(rate_kind="taxable", tax_rate=D("0.09"), amount=D("100.00"), tax_amount=D("9.00"))
    assert "INV-B10" in codes(check_blue_draft(draft(
        agri_bad, invoice_type="ordinary",
        specific_business="自产农产品销售", registered_specific_businesses=frozenset({"自产农产品销售"}),
    )), BLOCK)
    agri_ok = line(rate_kind="exempt", tax_rate=None, tax_amount=D("0.00"), preferential_policy="免税")
    assert not check_blue_draft(draft(
        agri_ok, invoice_type="ordinary",
        specific_business="自产农产品销售", registered_specific_businesses=frozenset({"自产农产品销售"}),
    )).blocked

    # Tax service protocol & extra elements forbidding "备注"
    assert "INV-B10" in codes(check_blue_draft(draft(tax_service_agency=True)), BLOCK)
    assert not check_blue_draft(draft(tax_service_agency=True, tax_service_protocol="XY-2026-01")).blocked
    assert "INV-B10" in codes(check_blue_draft(draft(extra_elements=(("备注", "非法命名"),))), BLOCK)
    assert not check_blue_draft(draft(extra_elements=(("合同编号", "HT-001"),))).blocked

    # Row limit warning (>2000) and hard block (>5000)
    many_warn = tuple(line(no=i, item_name=f"*金属制品*螺栓{i}", amount=D("1.00"), tax_amount=D("0.13"),
                           quantity=D("1"), unit_price=D("1")) for i in range(1, 2002))
    res_warn = check_blue_draft(draft(*many_warn, available_credit=D("100000")))
    assert not res_warn.blocked and "INV-B10" in codes(res_warn, WARN)
    many_block = tuple(line(no=i, item_name=f"*金属制品*螺栓{i}", amount=D("1.00"), tax_amount=D("0.13"),
                            quantity=D("1"), unit_price=D("1")) for i in range(1, 5002))
    assert "INV-B10" in codes(check_blue_draft(draft(*many_block, available_credit=D("100000"))), BLOCK)


def test_b05_price_mode_rounding_and_discount_binding():
    assert "INV-B05" in codes(check_blue_draft(draft(line(price_mode="tax_inclusive"))), BLOCK)
    assert "INV-B05" in codes(check_blue_draft(draft(line(amount=D("100.02")))), BLOCK)
    assert not check_blue_draft(draft(line(tax_amount=D("13.01")))).blocked  # within 0.01
    assert "INV-B05" in codes(check_blue_draft(draft(line(tax_amount=D("13.02")))), BLOCK)
    inclusive = line(amount=D("113.00"), unit_price=D("11.3"), tax_amount=D("13.00"))
    assert not check_blue_draft(draft(inclusive, price_mode="tax_inclusive")).blocked
    discount = line(2, item_name="*金属制品*螺栓", amount=D("-10.00"), tax_amount=D("-1.30"),
                    quantity=None, unit_price=None, discount_of=1)
    assert not check_blue_draft(draft(line(), discount)).blocked
    assert "INV-B05" in codes(check_blue_draft(draft(line(), replace(discount, discount_of=9))), BLOCK)
    too_big = replace(discount, amount=D("-100.01"), tax_amount=D("-13.00"))
    assert "INV-B05" in codes(check_blue_draft(draft(line(), too_big)), BLOCK)
    other_rate = replace(discount, tax_rate=D("0.09"), tax_amount=D("-0.90"))
    assert "INV-B05" in codes(check_blue_draft(draft(line(), other_rate)), BLOCK)
    assert "INV-B05" in codes(check_blue_draft(draft(line(amount=D("-1.00"), tax_amount=D("-0.13"),
                                                         quantity=None, unit_price=None))), BLOCK)


def test_b06_mixed_rates_duplicates_and_code_tree_warn_without_blocking():
    service = line(2, item_name="*现代服务*设计费", tax_code=CODE_SERVICE, tax_rate=D("0.06"),
                   amount=D("100.00"), tax_amount=D("6.00"), spec="", unit="")
    result = check_blue_draft(draft(line(), service, line(3)))
    assert not result.blocked
    messages = [f.message for f in result.findings if f.code == "INV-B06" and f.severity == WARN]
    assert any("多个税率" in m for m in messages) and any("重复出现 2 行" in m for m in messages)
    tree = check_blue_draft(draft(line(), code_short_names={CODE_GOODS: "金属制品"}))
    assert codes(tree) == []
    mismatch = check_blue_draft(draft(line(), code_short_names={CODE_GOODS: "五金"}))
    assert codes(mismatch, WARN) == ["INV-B06"]


def test_b07_deletion_guards():
    assert check_element_deletion("el-1", ["备注模板A"]).blocked
    assert not check_element_deletion("el-1", []).blocked
    assert check_category_deletion("五金", ["螺栓", "螺母"], confirmed=False).blocked
    assert not check_category_deletion("五金", ["螺栓"], confirmed=True).blocked


def test_b08_original_rate_requires_general_or_transfer_registered():
    assert "INV-B08" in codes(check_blue_draft(draft(apply_original_rate=True, taxpayer_status="small_scale")), BLOCK)
    assert "INV-B08" in codes(check_blue_draft(draft(apply_original_rate=True, taxpayer_status=None)), BLOCK)
    for status in ("general", "transfer_registered"):
        assert not check_blue_draft(draft(apply_original_rate=True, taxpayer_status=status)).blocked


def test_b09_formats_grouped_by_number_with_xml_primary_and_duplicate_warning():
    groups, notes = group_delivered_formats([
        ("001", "pdf", "a.pdf"), ("001", ".XML", "a.xml"), ("001", "ofd", "a.ofd"),
        ("002", "pdf", "b.pdf"), ("002", "pdf", "b-copy.pdf"), ("", "pdf", "c.pdf"), ("003", "jpg", "d.jpg"),
    ])
    assert groups["001"]["primary"] == "a.xml" and set(groups["001"]["formats"]) == {"xml", "pdf", "ofd"}
    assert groups["002"]["primary"] == "b.pdf"
    assert codes(notes) == ["INV-B09", "INV-INPUT", "INV-INPUT"]


def test_inputs_must_be_decimal_and_structurally_valid():
    with pytest.raises(ValueError):
        to_decimal(1.1)
    assert "INV-INPUT" in codes(check_blue_draft(draft(line(amount=100.0))), BLOCK)
    assert "INV-INPUT" in codes(check_blue_draft(draft(line(), line())), BLOCK)
    assert "INV-INPUT" in codes(check_blue_draft(draft(line(tax_rate=None))), BLOCK)
    assert "INV-INPUT" in codes(check_blue_draft(draft(invoice_type="paper")), BLOCK)


# --- red letter ----------------------------------------------------------------

def blue(**kw):
    base = dict(origin="digital", vat_use_label="", excise_use_label="未勾选库存", accounting_status="未入账")
    base.update(kw)
    return rl.BlueInvoiceState(**base)


def test_r01_r04_reason_and_legacy_origin_block():
    assert rl.red_letter_path(blue(), "调整账期").path == "blocked"
    assert "INV-R01" in codes(rl.red_letter_path(blue(), "调整账期"))
    for origin in ("legacy_taxcontrol_electronic", "legacy_paper_ordinary"):
        decision = rl.red_letter_path(blue(origin=origin), "销货退回")
        assert decision.path == "blocked" and codes(decision) == ["INV-R04"]


@pytest.mark.parametrize("changes", [
    {"vat_use_label": "抵扣"}, {"vat_use_label": None}, {"excise_use_label": "已勾选库存"},
    {"accounting_status": "已入账"}, {"accounting_status": None},
])
def test_r02_any_unmet_or_unknown_condition_requires_mutual_confirmation(changes):
    assert rl.red_letter_path(blue(**changes), "开票有误").path == "mutual_confirmation"


def test_r02_direct_paths():
    assert rl.red_letter_path(blue(), "销售折让").path == "direct"
    assert rl.red_letter_path(blue(accounting_status="已入账撤销"), "服务中止").path == "direct"
    assert rl.red_letter_path(blue(is_purchase_invoice=True, vat_use_label=None), "销货退回").path == "direct"


def test_r03_confirmation_form_72h_lifecycle():
    t0 = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    form = rl.ConfirmationForm(t0)
    early = rl.confirmation_status(form, t0 + timedelta(hours=1))
    assert early["state"] == "pending" and early["findings"] == [] and not early["can_issue_red"]
    late = rl.confirmation_status(form, t0 + timedelta(hours=60))
    assert codes(late["findings"]) == ["INV-R03"] and late["remaining_seconds"] == 12 * 3600
    assert rl.confirmation_status(form, t0 + timedelta(hours=72))["state"] == "expired"
    with pytest.raises(ValueError):
        rl.transition_confirmation(form, "confirm", t0 + timedelta(hours=72, seconds=1))
    confirmed = rl.transition_confirmation(form, "confirm", t0 + timedelta(hours=71))
    assert rl.confirmation_status(confirmed, t0 + timedelta(hours=100))["can_issue_red"]
    rejected = rl.transition_confirmation(form, "reject", t0)
    with pytest.raises(ValueError):
        rl.transition_confirmation(rejected, "confirm", t0)
    with pytest.raises(ValueError):
        rl.confirmation_status(rl.ConfirmationForm(datetime(2026, 12, 1)), t0)


def test_r05_paper_void_five_prohibitions_and_credit_restore():
    ok = rl.PaperVoidRequest("paper_digital", date(2026, 12, 2), D("113.00"), False, False, "", "开错抬头")
    result = rl.check_paper_void(ok, date(2026, 12, 20))
    assert result["allowed"] and result["credit_restored"] == D("113.00")
    for bad in (replace(ok, origin="digital"), replace(ok, issued_on=date(2026, 11, 30)),
                replace(ok, red_flushed=True), replace(ok, red_flushed=None), replace(ok, use_confirmed=True),
                replace(ok, special_kind="机动车"), replace(ok, void_reason=" ")):
        outcome = rl.check_paper_void(bad, date(2026, 12, 20))
        assert not outcome["allowed"] and outcome["credit_restored"] == 0 and "INV-R05" in codes(outcome["findings"])


def test_r06_segment_roles_and_return_flow():
    state, notes = rl.segment_transition(rl.SEG_ASSIGNED, "blank_void", rl.ISSUER)
    assert state == rl.SEG_ASSIGNED and codes(notes) == ["INV-R06"]
    state, notes = rl.segment_transition(rl.SEG_ASSIGNED, "cancel", rl.RECEIVER)
    assert state == rl.SEG_ASSIGNED and "先申请退回" in notes[0].message
    state, _ = rl.segment_transition(rl.SEG_ASSIGNED, "request_return", rl.ISSUER)
    state, _ = rl.segment_transition(state, "approve_return", rl.RECEIVER)
    assert state == rl.SEG_POOL
    returned, notes = rl.segment_transition(state, "paper_return", rl.RECEIVER, by_mail=True)
    assert returned == rl.SEG_RETURNED and notes[0].severity == WARN
    assert rl.segment_transition(state, "blank_void", rl.RECEIVER)[0] == rl.SEG_BLANK_VOIDED


# --- usage -----------------------------------------------------------------------

def test_risk_three_colours():
    red = ur.deduction_gate("abnormal", already_deducted=True)
    assert red["colour"] == "red" and not red["selectable"] and red["transfer_out_required"]
    yellow = ur.deduction_gate("suspicious")
    assert yellow["colour"] == "yellow" and yellow["selectable"] and yellow["findings"][0].severity == WARN
    assert ur.deduction_gate("normal") == {"colour": "default", "selectable": True,
                                           "transfer_out_required": False, "findings": []}
    assert not ur.deduction_gate(None)["selectable"]


def test_u01_scope_and_change_after_statistics():
    scope = ur.use_confirmation_scope([("a", "invoice", "deduct"), ("b", "customs_payment", "non_deduct"),
                                       ("c", "receipt", "deduct"), ("d", "invoice", "?")])
    assert scope["counted"] == ["a"] and scope["excluded"] == ["b"]
    assert codes(scope["findings"]) == ["INV-U01", "INV-INPUT"]
    assert codes(ur.change_selection_allowed(True)) == ["INV-U01"] and ur.change_selection_allowed(False) == ()


def test_u02_irreversible_selections():
    assert ur.revoke_selection("non_deduct", "2026-12", "2026-12") == ()
    assert codes(ur.revoke_selection("non_deduct", "2026-11", "2026-12")) == ["INV-U02"]
    assert codes(ur.revoke_selection("agent_refund", "2026-12", "2026-12")) == ["INV-U02"]
    ok = ur.deregistration_selection_check(True, "2026-12", "2026-12")
    assert [f.severity for f in ok] == [WARN]
    bad = ur.deregistration_selection_check(None, "2026-11", "2026-12")
    assert [f.severity for f in bad].count(BLOCK) == 2


def test_u03_agricultural_never_defaults_rate():
    assert codes(ur.agricultural_check("agent_issued", deep_processing_enterprise=False,
                                       wants_additional_deduction=False, signed_deduction_rate=D("0.09"))) == []
    blocked = ur.agricultural_check("agent_issued", deep_processing_enterprise=None, wants_additional_deduction=True)
    assert [f.message for f in blocked] == ["农产品加计扣除勾选仅限农产品深加工企业。", "未提供已签署的现行扣除率，不能计算有效抵扣税额。"]


def test_u04_single_period_rollback():
    assert ur.period_rollback("2027-01", "未申报", True)["target_period"] == "2026-12"
    assert ur.period_rollback("2026-12", "作废申报", True)["allowed"]
    assert not ur.period_rollback("2026-12", "已申报", True)["allowed"]
    assert not ur.period_rollback("2026-12", "未申报", False)["allowed"]


def test_u05_cross_period_and_transfer_out_grouping():
    assert ur.classify_selection_timing(date(2026, 12, 1), "2026-11")["status"] == "not_yet_selectable"
    assert ur.classify_selection_timing(date(2026, 11, 30), "2026-11")["status"] == "selectable_period"
    grouped = ur.group_transfer_out([("2026-12", "invoice", "1"), ("2026-11", "red_confirmation", "2")])
    assert list(grouped) == ["2026-11", "2026-12"]
    with pytest.raises(ValueError):
        ur.group_transfer_out([("2026-12", "bank", "3")])


def test_u06_u07_prompts_and_customs_audit():
    notes = ur.map_risk_prompts(["red_invoice", "upstream_risk", "new_kind"])
    assert codes(notes) == ["INV-U06", "INV-U06", "INV-INPUT"]
    assert codes(ur.customs_check_request("相符", "x", 1)) == ["INV-U07"]
    assert codes(ur.customs_check_request("缺联", "", 1)) == ["INV-U07"]
    assert ur.customs_check_request("重号", "重复导入", 2) == ()
    assert codes(ur.customs_selectable("不符", None)) == ["INV-U07"]
    assert ur.customs_selectable("不符", "允许抵扣或退税") == ()


def test_u08_accounting_mark_state_machine_and_red_letter_coupling():
    state, notes = ur.accounting_mark_transition(ur.UNRECORDED, "adjust")
    assert state == ur.UNRECORDED and codes(notes) == ["INV-U08"]
    state, _ = ur.accounting_mark_transition(ur.UNRECORDED, "mark")
    assert state == ur.RECORDED and ur.locks_direct_red_letter(state)
    assert rl.red_letter_path(blue(accounting_status=state), "开票有误").path == "mutual_confirmation"
    state, _ = ur.accounting_mark_transition(state, "revoke")
    assert state == ur.RECORDED_REVOKED and not ur.locks_direct_red_letter(state)
    assert rl.red_letter_path(blue(accounting_status=state), "开票有误").path == "direct"
    assert ur.locks_direct_red_letter(None)
    recon = ur.reconcile_accounting_marks({"1": ur.RECORDED, "2": ur.UNRECORDED, "4": ur.RECORDED},
                                          {"1": 1, "2": 1, "3": 2})
    assert recon.recorded_not_marked == ("2", "3") and recon.marked_not_recorded == ("4",)
    assert recon.duplicate_in_books == ("3",) and len(recon.findings) == 3
