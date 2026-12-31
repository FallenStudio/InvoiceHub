"""Shared findings and three-layer explanations for the invoicing business layer.

Every gate in ``invoicing`` reports a ``Finding`` whose code must exist in
``EXPLANATIONS``; the page, the template checklist and the future MCP tools read
the same text, so a block can never be explained differently per channel.
The references point at the section ranges cited in
docs/INVOICE_BUSINESS_LAYER_DESIGN.md. They are a 2022 operating guide, not
signed policy: ``POLICY_REVIEWED`` stays False until the A-level review in
docs/TAX_POLICY_SOURCES_AND_REVIEW.md signs them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

BLOCK = "block"  # hard stop: no draft, template or downstream action may proceed
WARN = "warn"  # must be acknowledged by a person; never silently merged or fixed
INFO = "info"

POLICY_REVIEWED = False
GUIDE = "《发票电子化改革（金税四期）新电子税务局版操作指引（纳税人端）V1.0》（2022-12-12）"


@dataclass(frozen=True)
class Explanation:
    title: str
    beginner: str
    intermediate: str
    reference: str


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    message: str
    line_no: int | None = None
    facts: dict = field(default_factory=dict)

    def explanation(self) -> Explanation:
        return EXPLANATIONS[self.code]

    def as_dict(self) -> dict:
        info = self.explanation()
        return {
            "code": self.code, "severity": self.severity, "message": self.message,
            "line_no": self.line_no, "facts": dict(self.facts),
            "explanation": {"title": info.title, "beginner": info.beginner,
                            "intermediate": info.intermediate, "reference": info.reference,
                            "policy_reviewed": POLICY_REVIEWED},
        }


def _ref(sections: str) -> str:
    return f"{GUIDE} {sections}；进入可计算规则包前须对照最新 A 级官方原文复核。"


_B = _ref("§2.1、§2.4–§2.6")
_R = _ref("§2.2、§2.3、§3.4")
_U = _ref("§3.1、§3.2、§3.6、§3.8")

EXPLANATIONS: dict[str, Explanation] = {
    "INV-B01": Explanation(
        "专票不能开免税、不征税或零税率",
        "增值税专用发票是给对方抵扣用的，免税、不征税、零税率的项目没有可抵扣税额，所以不能开专票。",
        "确实免税或不征税的业务应改开普通发票；若认为应税，先核实税率口径再开专票，不要为了对方抵扣强行改税率。",
        _B),
    "INV-B02": Explanation(
        "税收分类编码与免税优惠边界",
        "19 位税收分类编码第一位代表大类，只有货物、劳务、服务、无形资产、不动产（1–5 开头）才能选免税，选免税还要写明是哪种优惠。",
        "6 开头表示未发生销售行为的不征税项目，不能混选免税；编码位数不对或优惠类型空缺都会被电税拒绝。",
        _B),
    "INV-B03": Explanation(
        "本次开票不能超过可用发票额度",
        "电子税务局给每户每月一个可开发票额度，超过就开不出来。",
        "额度不足且动态授信未覆盖时，需要准备购销合同、固定资产清单等材料走人工调增（发起→录入→审核→反馈→查询）；额度按哪个口径计算须以电税现行口径核对。",
        _B),
    "INV-B04": Explanation(
        "特定业务发票需要资格和专属要素",
        "旅客运输、建筑、不动产、运输、差额征税等特定业务发票，只有登记了对应特定业务类别的企业才能开，还必须填齐专属信息。",
        "开具前核对登记的自定义类别；要素清单未收录的特定业务一律交人工核对，不按经验放行。",
        _B),
    "INV-B05": Explanation(
        "含税口径与折扣行必须一致",
        "一张发票的单价和金额要统一按含税或不含税填写；数量×单价、金额×税率之间的差不能超过 1 分钱。",
        "折扣行必须绑定被折扣的商品行，税率相同、金额为负且不超过原行；口径混用或舍入失配会导致票面金额错误。",
        _B),
    "INV-B06": Explanation(
        "混税率和重复行需要确认",
        "同一张票上出现不同税率，或者同一品名重复出现，可能是录错了，需要人确认。",
        "多税率混开本身不一定违规，但要确认每行税率依据；分类简称以最新官方编码树为准，系统不会自动合并行或改税率。",
        _B),
    "INV-B07": Explanation(
        "被引用的附加要素和分类不能随手删",
        "备注栏模板还在用的自定义附加要素不能删；删项目或客户分类会把下面的子项一起删掉。",
        "删除前先解除模板引用；分类级联删除必须二次确认，避免留下引用不存在要素的孤儿模板。",
        _B),
    "INV-B08": Explanation(
        "原适用税率开票资格",
        "只有增值税一般纳税人和转登记纳税人可以申请按原适用税率开票。",
        "小规模纳税人或身份未确认的主体不适用该申请；身份以税务登记为准。",
        _B),
    "INV-B09": Explanation(
        "同一张票的多种格式只算一张",
        "开具后会同时生成 XML、PDF、OFD 三种文件，它们是同一张发票。",
        "归集与回写以 XML 结构化数据为主、按票号去重；同票同格式出现多份或票号冲突需人工核对。",
        _B),
    "INV-B10": Explanation(
        "官方模板导入范围、行数与行业专项约束",
        "官方批量开票和明细导入模板对行数、特定业务模式和煤炭/农产品/烟草/涉税服务等行业字段有明确硬要求，填错会被电税退回。",
        "批量导入仅支持数电票且不支持差额/减按开具；明细行超过 2000 行可能报错、超过 5000 行无法开具；农产品收购/自产农产品、煤炭、卷烟、电子烟及涉税专业服务须按最新官方模板口径填齐专项字段。",
        _ref("§2.1、§2.4 及官方模板 pt:20260401 / mx;20250501 填表说明")),
    "INV-R01": Explanation(
        "红冲只能用四类法定事由",
        "红字发票只能因为销货退回、开票有误、服务中止或销售折让而开。",
        "其他理由（如单纯调整账期）不能红冲；部分退回和部分中止按实际金额红冲。",
        _R),
    "INV-R02": Explanation(
        "什么时候可以不经对方确认直接红冲",
        "收购类发票可以直接红冲；其他发票只有在对方还没勾选用途、没勾选消费税库存、也没入账（或已撤销入账）时才可以直接红冲。",
        "任一条件不满足或状态未知，都必须发起《红字发票信息确认单》等对方确认；对方入账标识会直接锁住单方红冲。",
        _R),
    "INV-R03": Explanation(
        "红字确认单 72 小时内要处理",
        "对方 72 小时内不确认，确认单会被系统自动作废，需要重新发起。",
        "被拒绝或超时作废后不能沿用旧确认单开红票；临近超时要提醒对方处理。",
        _R),
    "INV-R04": Explanation(
        "旧税控普票不能在数电平台发起红字确认",
        "原税控系统开的电子普票和纸质普票，不能在数电平台走红字确认单。",
        "这类发票须按原税控渠道处理，不要混入数电红冲流程。",
        _R),
    "INV-R05": Explanation(
        "纸质发票作废的条件",
        "数电票只能红冲没有作废；纸质发票只能在开票当月、还没做用途确认时作废，并且必须写作废原因。",
        "跨月票、已被部分或全部红冲的票、已做用途确认的票、成品油/机动车/二手车统一发票都不能作废；作废成功后当期额度回补。",
        _R),
    "INV-R06": Explanation(
        "纸票号段的角色权限",
        "开票员不能做空白作废和纸质发票退回。",
        "分配给开票员的号段要先申请退回、经领票员审核回到纳税人号段库，才能缴销、退回或空白作废；邮寄退回丢失风险自担。",
        _R),
    "INV-U01": Explanation(
        "用途确认统计的范围",
        "能做抵扣勾选的是发票、海关缴款书和代扣代缴完税凭证；勾了不抵扣的不进入用途确认统计。",
        "统计确认后形成申报抵扣汇总，要改勾选必须先撤销统计确认。",
        _U),
    "INV-U02": Explanation(
        "有些勾选做了就撤不回",
        "不抵扣勾选只能在线撤销当期的；代办退税勾选一经勾选不能撤销；注销勾选风险很高。",
        "往期不抵扣勾选须到税务端处理；注销勾选要求上月已正常申报、属期等于当月，操作前务必复核。",
        _U),
    "INV-U03": Explanation(
        "农产品进项的边界",
        "自产农产品普票、小规模农产品专票和代开农产品的抵扣方式不同；农产品加计扣除只有深加工企业能勾。",
        "扣除率须取自已签署的现行政策，系统不内置指南举例的扣除率。",
        _U),
    "INV-U04": Explanation(
        "税款所属期只能逐期回退",
        "只有当期申报结果是未申报或作废申报、并且属期已经切到下一期时，才能回退到上一个未申报属期勾选。",
        "每次只能回退一期，已申报的属期不能回退。",
        _U),
    "INV-U05": Explanation(
        "跨期到票与进项转出",
        "开票日期晚于当前勾选属期的发票还不能勾，账上先记待认证进项税额。",
        "应转出的发票、海关缴款书和红字确认单按属期归集，对应凭证草稿的进项转出分录。",
        _U),
    "INV-U06": Explanation(
        "勾选首页的四类风控预警",
        "红字发票提醒、取得不得抵扣专票提醒、不动产发票不规范提醒、上游风险企业提醒都要看一眼。",
        "这些预警不自动阻断，但需要逐项核对业务实质再决定勾选。",
        _U),
    "INV-U07": Explanation(
        "海关缴款书稽核",
        "稽核结果为不符、缺联或重号时，要填写原因并上传附列资料才能申请核查；核查结果允许抵扣或退税后才能勾选。",
        "核查前不要勾选，也不要把稽核不符的缴款书计入抵扣。",
        _U),
    "INV-U08": Explanation(
        "发票入账标识",
        "入账标识用来防止同一张票重复入账；除未入账外都可以做入账调整。",
        "已入账未撤销会锁住销方单方红冲；账套已入账但电税未标入账、或同票多次入账都要核对。",
        _U),
    "INV-RISK": Explanation(
        "发票风险三色",
        "正常票可按业务实质勾选；黄色疑点票要先核查合同、物流、资金等证据；红色异常凭证禁止勾选。",
        "已抵扣后变为异常凭证的要做进项税额转出，解除异常后再勾选的单独统计。",
        _U),
    "INV-INPUT": Explanation(
        "输入不完整或格式无效",
        "缺少必要字段、金额不是有效数字或状态未知时，系统不会替你猜。",
        "补齐字段后重新校验；未知状态按更严格的路径处理。",
        _ref("（输入校验，非政策条款）")),
}


def finding(code: str, severity: str, message: str, line_no: int | None = None, **facts) -> Finding:
    if code not in EXPLANATIONS or severity not in (BLOCK, WARN, INFO):
        raise ValueError(f"unknown finding {code}/{severity}")
    return Finding(code, severity, message, line_no, facts)


def blocked(findings) -> bool:
    return any(item.severity == BLOCK for item in findings)
