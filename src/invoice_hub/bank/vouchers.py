"""凭证草稿：银行流水 + 发票清单 + 申报数据 → 按月编号的参考凭证（待人工审核）。

上游：`workpaper.analyze`（流水、回单、往来角色）、`成本发票明细.csv`（进销发票投影）、
私有 `申报数据.json`（会计人员提供的应纳税额）、`凭证/科目表.json` 等账套事实（只读）。
下游：`jierui.write_review_xlsx` 生成审核表；人工标“通过”后由 `jierui.export` 生成捷锐导入文件。
本模块不写 `凭证/`、不连接账套；所有凭证都是建议，科目找不到时留空并列入待补科目。
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from invoice_hub.projections.cost_analysis import (
    ITEM_TYPE_GOODS,
    ITEM_TYPE_LABELS,
    resolve_item,
)

from . import voucher_checks as checks
from .classify import is_social_insurance
from .ledger import Ledger, load_aux_values, load_mapping_rules
from .models import StatementRow, money
from .stock_mapping import journal_stock, read_setup, resolve_stock
from .voucher_items import STATUS_FILE, non_stock_account, read_catalog
from .workpaper import (
    Analysis,
    BuildOptions,
    WorkpaperInput,
    analyze,
    discover,
    load_directory,
    parties_from_invoice_csv,
)

ZERO = Decimal("0.00")
TAX_PATHS = {
    "增值税": "应交税费/未交增值税",
    "城市维护建设税": "应交税费/应交城市维护建设税",
    "教育费附加": "应交税费/教育费附加",
    "地方教育附加": "应交税费/地方教育附加",
    "印花税": "应交税费/应交印花税",
    "企业所得税": "应交税费/应交所得税",
    "个人所得税": "应交税费/应交个人所得税",
    "房产税": "应交税费/应交房产税",
    "城镇土地使用税": "应交税费/应交城镇土地使用税",
    "车船税": "应交税费/应交车船税",
    "环境保护税": "应交税费/应交环境保护税",
}
SURCHARGES = ("城市维护建设税", "教育费附加", "地方教育附加")
FULL_SURCHARGE_RATES = {"城市维护建设税": Decimal("0.05"), "教育费附加": Decimal("0.03"), "地方教育附加": Decimal("0.02")}
P_BANK = "银行存款/*"
P_INPUT = "应交税费/应交增值税/进项税额"
P_PENDING_INPUT = "应交税费/待认证进项税额"
P_OUTPUT = "应交税费/应交增值税/销项税额"
P_TRANSFER_OUT = "应交税费/应交增值税/转出未交增值税"
P_SURTAX_EXPENSE = "税金及附加"
TAX_ROUNDING = Decimal("0.05")
P_INVENTORY = "库存商品"
P_COST = "主营业务成本"

# 月内凭证顺序（数字小的在前）：按“进货 → 卖货 → 抵扣 → 成本 → 资金 → 税费计提”的业务流排列，读起来像一本流水账。
ORDER_PURCHASE, ORDER_SALE, ORDER_DEDUCT, ORDER_COST, ORDER_BANK, ORDER_FEE = 1, 2, 3, 4, 5, 6
ORDER_SOCIAL, ORDER_VAT, ORDER_SURTAX, ORDER_STAMP, ORDER_CIT = 7, 8, 9, 10, 11
P_SOCIAL = "应付职工薪酬/应付社会保险费"
P_SOCIAL_EXPENSE = "管理费用/管理人员职工薪酬"
P_WAGES = "应付职工薪酬/应付职工工资"


@dataclass
class DraftLine:
    side: str  # 借 / 贷
    code: str
    name: str
    amount: Decimal
    supplier: str = ""
    slot: str = ""  # 习惯学习键：人工改过的科目按此键记住
    qty: Decimal | None = None  # 库存商品按数量核算时带数量（来自发票明细）
    unit: str = ""


@dataclass
class SourceRef:
    """源文件速查：审核表里显示 label，并超链接到 path（私有公司资料夹内的原件）。"""

    label: str
    path: Path | None = None


@dataclass
class DraftVoucher:
    voucher_date: date
    summary: str
    source: str
    confidence: str
    lines: list[DraftLine]
    basis: list[str] = field(default_factory=list)
    todo: list[str] = field(default_factory=list)
    order: int = 0
    number: str = ""
    statement_ref: SourceRef | None = None
    evidence_ref: SourceRef | None = None  # 回单或发票
    event_date: date | None = None  # 业务实际发生日；凭证统一记在月末时用它排序并写进摘要
    proof: str = ""
    original_number: str = ""
    readback: list[BookedLine] = field(default_factory=list)
    invoice_numbers: list[str] = field(default_factory=list)
    bank_rows: list[str] = field(default_factory=list)  # 本凭证覆盖的对账单行，供“银行对账”表回指

    @property
    def month(self) -> str:
        return f"{self.voucher_date:%Y-%m}"

    def balanced(self) -> bool:
        debit = sum((line.amount for line in self.lines if line.side == "借"), ZERO)
        credit = sum((line.amount for line in self.lines if line.side == "贷"), ZERO)
        return money(debit) == money(credit)


@dataclass
class Invoice:
    number: str
    issue_date: date
    seller: str
    buyer: str
    items: list[dict] = field(default_factory=list)
    source_file: str = ""
    role: str = ""
    include_tax: bool = False
    selected_month: str = ""
    tax_note: str = ""
    project: str = ""
    deduction_file: str = ""
    binding: str = ""

    @property
    def net(self) -> Decimal:
        return money(sum((i["net"] for i in self.items), ZERO))

    @property
    def tax(self) -> Decimal:
        return money(sum((i["tax"] for i in self.items), ZERO))

    @property
    def gross(self) -> Decimal:
        return money(self.net + self.tax)


def _clean_party(text: str) -> str:
    return (text or "").replace("名称：", "").strip()


def _dec(text: Any) -> Decimal:
    if text in (None, ""):
        return ZERO
    return money(Decimal(str(text).replace(",", "")))


def load_invoices(path: Path) -> list[Invoice]:
    """把逐行发票明细投影按发票号合并；同一发票的多行商品保留品名、规格与金额。"""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return invoices_from_rows(list(csv.DictReader(handle)))


def invoices_from_rows(rows: list[dict]) -> list[Invoice]:
    invoices: dict[str, Invoice] = {}
    for row in rows:
        number = row["发票号码"].strip()
        if not number:
            continue
        inv = invoices.get(number)
        if inv is None:
            inv = invoices[number] = Invoice(
                number, date.fromisoformat(row["开票日期"].strip()[:10]), _clean_party(row["销售方"]), _clean_party(row["购买方"]),
                source_file=(row.get("源文件") or "").strip(),
            )
        qty_text = (row.get("数量") or "").strip()
        inv.items.append({
            "item": (row.get("内部项目名称") or "").strip(),
            "spec": (row.get("规格型号") or "").strip(),
            "net": _dec(row.get("金额(除税)")),
            "tax": _dec(row.get("税金")),
            "qty": Decimal(qty_text.replace(",", "")) if qty_text else None,
            "unit": (row.get("单位") or "").strip(),
        })
    return sorted(invoices.values(), key=lambda i: (i.issue_date, i.number))


def month_end(month: str) -> date:
    year, mon = int(month[:4]), int(month[5:7])
    nxt = date(year + (mon == 12), mon % 12 + 1, 1)
    return nxt - timedelta(days=1)


def _months(month_from: str, month_to: str) -> list[str]:
    out, cur = [], month_from
    while cur <= month_to:
        out.append(cur)
        y, m = int(cur[:4]), int(cur[5:7])
        cur = f"{y + (m == 12)}-{m % 12 + 1:02d}"
    return out


_REGIONS = ("中国", "江苏省", "江苏", "南通市", "南通", "启东市", "启东", "天津市", "天津", "上海市", "上海", "浙江省", "浙江")
_TRADES = ("建设", "建筑", "建材", "商贸", "电气", "劳务", "销售", "工程", "贸易", "科技", "实业", "集团", "股份", "有限")


def abbr(name: str) -> str:
    """往来单位简称（摘要用）：去掉地名前缀，截到第一个行业词；如“江苏某某建设集团有限公司”→“某某”。自然人原样返回。"""
    text = (name or "").strip()
    changed = True
    while changed:
        changed = False
        for region in _REGIONS:
            if text.startswith(region) and len(text) > len(region) + 1:
                text, changed = text[len(region):], True
    cut = min((i for i in (text.find(t) for t in _TRADES) if i > 0), default=len(text))
    return text[:cut] or name


_PURPOSE_WORDS = ("借款", "还款", "往来款", "垫入款", "垫资", "保证金", "材料款", "电梯款", "货款", "工资", "预付款")


def _purpose(row: StatementRow, receipt_purpose: str) -> str:
    """回单用途优先，其次对账单摘要尾段；只认常见用途词，避免把流水号等写进摘要。"""
    for text in (receipt_purpose, row.details.rsplit("/", 1)[-1]):
        text = (text or "").strip()
        for word in _PURPOSE_WORDS:
            if word in text:
                return "材料款" if word == "预付款" else word
        if text == "借":
            return "借款"
    return ""


def _m(month: str) -> str:
    return f"{int(month[5:7])}月"


def _goods_word(families: list[str]) -> str:
    steel = {"螺纹钢", "盘螺", "线材", "圆钢", "方管", "矩管"}
    return "钢材" if families and set(families) <= steel else "、".join(families)


def _tax_summary(receipt) -> str:
    """缴税回单 → “缴6月税费(含Q2)”/“缴8月社保”。月度属期给月份，季度属期另注 Qn。"""
    social = all(is_social_insurance(t.tax_name) for t in receipt.tax_lines)
    months, quarters = set(), set()
    for line in receipt.tax_lines:
        start, end = line.period[:7].replace("/", "-"), line.period[11:18].replace("/", "-")
        if start == end:
            months.add(start)
        else:
            quarters.add(f"Q{(int(end[5:7]) - 1) // 3 + 1}")
    label = "、".join(_m(m) for m in sorted(months))
    if social:
        return f"缴{label}社保"
    if not label:
        return f"缴{'、'.join(sorted(quarters))}税费"
    return f"缴{label}税费" + (f"(含{'、'.join(sorted(quarters))})" if quarters else "")


def bank_summary(category: str, row: StatementRow, name: str, receipt) -> str:
    """银行流水默认摘要：动作+对方简称+用途，短到捷锐摘要格一眼看完；审核表里可直接改。"""
    who = abbr(name)
    purpose = _purpose(row, receipt.purpose if receipt else "")
    if category == "缴纳税费" and receipt and receipt.tax_lines:
        return _tax_summary(receipt)
    if category == "利息收入":
        return "银行结息"
    if category == "油卡充值":
        return "油卡充值"
    if category == "支付供应商款":
        return f"付{who}{purpose or '货款'}"
    if category == "预付供应商款":
        return f"预付{who}{purpose or '材料款'}"
    if category == "供应商退款":
        return f"收{who}退款"
    if category == "客户回款":
        return f"收{who}货款"
    # 用户在账套里统一改为“往来款”（2026-10-21）：借款、垫入款、垫资都按往来款写，性质看协议，不靠摘要区分
    return f"收{who}往来款" if row.inflow else f"还{who}往来款"


# ---------------------------------------------------------------- 账套读回（已入账月份）


@dataclass
class BookedLine:
    """捷锐“序时账”页复制出的一行：日期、凭证号、摘要、科目编码、科目名称、数量、外币、借方、贷方（制表符分隔）。"""

    booked_date: date
    number: str
    summary: str
    code: str
    name: str
    debit: Decimal
    credit: Decimal
    qty: Decimal = ZERO
    unit: str = ""

    @property
    def month(self) -> str:
        return f"{self.booked_date:%Y-%m}"


def load_booked(paths: list[Path]) -> list[BookedLine]:
    out = []
    for path in paths:
        for line_no, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not text.strip():
                continue
            cells = (text.split("\t") + [""] * 9)[:9]
            try:
                qty_text, _, unit = cells[5].strip().partition(" ")
                out.append(BookedLine(date.fromisoformat(cells[0].strip()), cells[1].strip(), cells[2].strip(), cells[3].strip(),
                                      cells[4].strip(), _dec(cells[7]), _dec(cells[8]),
                                      Decimal(qty_text.replace(",", "")) if qty_text else ZERO, unit.strip()))
            except ValueError as exc:
                raise ValueError(f"{path.name} 第 {line_no} 行不是序时账格式：{exc}") from exc
    return out


def match_booked(rows: list[StatementRow], booked: list[BookedLine], names: dict[str, str],
                 accounts: dict[str, str] | None = None) -> tuple[dict[str, BookedLine], list[BookedLine]]:
    """把已入账的银行存款分录对回对账单行，返回 (row_id → 账面分录, 对不上的账面分录)。

    先一对一（同月、同方向、同金额；摘要含对方简称或 MMDD 的优先），
    再一对多：Q2 曾把同一人多笔来款合成一张凭证（如两笔 50 万记 100 万），只在摘要点名的对方流水里找合计相等的组合。
    对不上的流水就是漏记，由调用方生成补记凭证；绝不按“差不多”的金额硬配。
    """
    from itertools import combinations, islice

    matched: dict[str, BookedLine] = {}
    leftovers: list[BookedLine] = []
    pending = []
    for line in booked:
        inflow = line.debit != ZERO
        amount = line.debit if inflow else line.credit
        pool = [r for r in rows if r.row_id not in matched and f"{r.booking_date:%Y-%m}" == line.month
                 and (not accounts or accounts.get(r.own_account) == line.code)
                and bool(r.inflow) == inflow and r.amount == amount]
        if pool:
            def rank(row, summary=line.summary):
                who = abbr(names.get(row.row_id, ""))
                return (bool(who and who in summary), f"{row.booking_date:%m%d}" in summary)

            pool.sort(key=rank, reverse=True)
            if len(pool) > 1 and rank(pool[0]) == rank(pool[1]):
                raise ValueError(f"{line.month} 银行分录 {line.number} 有多笔同额流水，请核对摘要中的对方和实际日期。")
            matched[pool[0].row_id] = line
        else:
            pending.append((line, inflow, amount))
    for line, inflow, amount in pending:
        named = [r for r in rows if r.row_id not in matched and f"{r.booking_date:%Y-%m}" == line.month
                 and (not accounts or accounts.get(r.own_account) == line.code)
                 and bool(r.inflow) == inflow and names.get(r.row_id) and abbr(names[r.row_id]) in line.summary]
        # 一笔合并入账若有两组解释，任取一组都会改变其余流水的补记结果。
        options = (c for size in range(2, min(len(named), 6) + 1) for c in combinations(named, size))
        combo = None
        for index, choice in enumerate(islice(options, 100001)):
            if index == 100000:
                raise ValueError(f"{line.month} 银行分录 {line.number} 的合并候选过多，请先核对序时账。")
            if sum((r.amount for r in choice), ZERO) == amount:
                if combo:
                    raise ValueError(f"{line.month} 银行分录 {line.number} 对应多组同额流水，请核对合并入账依据。")
                combo = choice
        if combo:
            for r in combo:
                matched[r.row_id] = line
        else:
            leftovers.append(line)
    return matched, leftovers


def goods_family(item: str) -> str:
    for family in ("螺纹钢", "盘螺", "线材", "圆钢"):
        if family in item:
            return family
    if any(word in item for word in ("汽油", "柴油", "燃油")):
        return "燃油"
    return item or "未命名商品"


STOCK, EXPENSE, FIXED_ASSET = "stock", "expense", "fixed_asset"


def purchase_family_treatment(family: str, ledger: "Ledger | None") -> str:
    """Where a purchase family goes without a confirmed mapping rule: 库存商品, an expense or a fixed asset.

    Shared by the voucher drafts (which line they debit) and the company 进销存 check (which lines enter
    stock), so the two can never value different goods: fuel is an expense; an elevator is stock only
    when the books keep an elevator detail under 库存商品, otherwise a fixed asset.
    """
    if family == "燃油":
        return EXPENSE
    if family == "电梯" and not (ledger and ledger.find_child_containing(P_INVENTORY, "电梯")):
        return FIXED_ASSET
    return STOCK


# ---------------------------------------------------------------- 库存与销售成本


@dataclass
class StockRow:
    """“库存核对”表一行：某月某库存明细的期初、购入、销售与期末（数量 + 金额）。"""

    month: str
    code: str
    name: str
    unit: str
    open_qty: Decimal
    open_amt: Decimal
    in_qty: Decimal
    in_amt: Decimal
    adj_qty: Decimal
    adj_amt: Decimal
    out_qty: Decimal
    cost: Decimal
    end_qty: Decimal
    end_amt: Decimal
    price: Decimal | None
    note: str = ""


def stock_opening(booked: list[BookedLine], parent_code: str, before: str) -> dict[str, list]:
    """把读回账套中 `before` 之前月份的库存商品分录累计成期初：code → [名称, 单位, 数量, 金额]。"""
    opening: dict[str, list] = {}
    for line in booked:
        if line.month >= before or not line.code.startswith(parent_code) or line.code == parent_code:
            continue
        item = opening.setdefault(line.code, [line.name, line.unit, ZERO, ZERO])
        sign = 1 if line.debit else -1
        item[1] = item[1] or line.unit
        item[2] += sign * line.qty
        item[3] += line.debit - line.credit
    return opening


def cost_of_sales(month: str, stock: dict[str, list], bought: dict[str, list[Decimal]],
                  sold: dict[str, Decimal], adjust: dict[str, Decimal] | None = None) -> tuple[list[StockRow], dict[str, Decimal], dict[str, Decimal]]:
    """月末一次加权平均：单价 =（期初金额 + 本月购入金额）÷（期初数量 + 本月购入数量），销售成本 = 销售数量 × 单价。

    `adjust` 是更正以前月份出库数量的差额（按发票应有数量 − 账面数量），按本月加权单价计价后先并入库存，再算本月成本。
    卖光时直接结转全部余额，避免留下几分钱尾差；卖超（账面数量不够）时照算并在说明里写清缺口，不替人补数。
    调用后 `stock` 已更新为月末结存，可直接作为下月期初。返回（核对行, code → 本月销售成本, code → 更正金额）。
    """
    rows, costs, fixes = [], {}, {}
    adjust = adjust or {}
    for code in sorted(set(stock) | set(bought) | set(sold) | set(adjust)):
        name, unit, open_qty, open_amt = stock.get(code, [code, "", ZERO, ZERO])
        in_qty, in_amt = bought.get(code, [ZERO, ZERO])
        out_qty = sold.get(code, ZERO)
        adj_qty = adjust.get(code, ZERO)
        if not any((open_qty, open_amt, in_qty, in_amt, out_qty, adj_qty)):
            continue
        qty, amt = open_qty + in_qty, open_amt + in_amt
        price = (amt / qty).quantize(Decimal("0.01")) if qty > 0 else None
        adj_amt = money(adj_qty * amt / qty) if adj_qty and qty > 0 else ZERO
        if adj_qty and not adj_amt:
            adj_qty = ZERO
        if adj_qty:
            fixes[code] = adj_amt
        qty, amt = qty + adj_qty, amt + adj_amt
        note = ""
        if out_qty == 0:
            cost = ZERO
        elif qty <= 0:
            cost, note = ZERO, f"无库存却销售 {out_qty} {unit}：缺进货发票或期初数量，成本未结转"
        elif out_qty >= qty:
            cost = money(amt)
            if out_qty > qty:
                note = f"库存不足：账面 {qty} {unit}，销售 {out_qty} {unit}，缺口 {out_qty - qty} {unit}（成本按全部账面金额结转）"
        else:
            cost = money(amt * out_qty / qty)
        end_qty, end_amt = qty - out_qty, money(amt - cost)
        rows.append(StockRow(month, code, name, unit, open_qty, money(open_amt), in_qty, money(in_amt), adj_qty, adj_amt,
                             out_qty, cost, end_qty, end_amt, price, note))
        if cost:
            costs[code] = cost
        stock[code] = [name, unit, end_qty, end_amt]
    return rows, costs, fixes


def move_to_month_end(vouchers: list[DraftVoucher]) -> None:
    """凭证统一记在当月最后一天。只有收付款凭证在摘要前写实际日期（沿用账套“260605 付某某钢材款”的写法），
    便于和银行对账单逐笔对；进销、抵扣、结转等凭证不带日期，保持摘要简短。"""
    for voucher in vouchers:
        actual = voucher.event_date or voucher.voucher_date
        end = month_end(f"{voucher.voucher_date:%Y-%m}")
        voucher.event_date = actual
        if voucher.bank_rows and len(voucher.bank_rows) == 1 and actual != end:
            voucher.summary = f"{actual:%y%m%d} {voucher.summary}"
        voucher.voucher_date = end


# ---------------------------------------------------------------- 申报数据


def tax_template(data: WorkpaperInput, analysis: Analysis, months: list[str]) -> dict:
    """缴款不证明申报金额或状态。税费回单只进入资金凭证。"""
    return build_tax_template(months)


def build_tax_template(months: list[str]) -> dict:
    """独立初始化尚未指定凭证期间，保留空的月度和季度映射。"""
    monthly = {m: {"状态": "请填写：已申报/未申报", "应纳增值税": None, **{name: None for name in SURCHARGES},
                   "来源": "请按申报表填写，零申报填 0，未申报留空则按发票测算"} for m in months}
    quarters = sorted({f"{m[:4]}-Q{(int(m[5:7]) - 1) // 3 + 1}" for m in months})
    return {
        "说明": "金额以申报表为准。未申报月份的应纳增值税留空时按发票测算并在凭证中标注“测算”。"
                "已抵扣进项发票：登记 发票号 → 抵扣月份；未登记的进项按所属月份是否已申报推断。",
        "月度增值税": monthly,
        "季度税费": {q: {"印花税": None, "企业所得税": None} for q in quarters},
        "已抵扣进项发票": {},
        "银行科目": {},
        "红字原票": {},
        "凭证核对说明": "银行科目填完整账号对应的银行存款末级编码，红字原票填红票号对应的蓝票号。均用字符串保留前导零。",
    }


PERIOD_OVERRIDES_FILE = "记入期调整.json"


def load_period_overrides(out_dir: Path) -> dict[str, dict]:
    """做账草稿/记入期调整.json：发票号 → {month, reason}；页面与命令行生成都读它。损坏时报错，不当作没有调整。"""
    path = out_dir / PERIOD_OVERRIDES_FILE
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    invoices = data.get("invoices") if isinstance(data, dict) else None
    if not isinstance(invoices, dict) or not all(isinstance(item, dict) and re.fullmatch(r"\d{4}-\d{2}", str(item.get("month") or ""))
                                                   for item in invoices.values()):
        raise ValueError(f"{PERIOD_OVERRIDES_FILE} 格式不对，请修正或删除后再生成")
    return invoices


def load_tax_file(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=checks.unique_fields)
    from invoice_hub.bank.salary import confirmed_details
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 须为对象")
    confirmed_details(data)
    for key in ("月度增值税", "季度税费", "已抵扣进项发票"):
        if not isinstance(data.get(key, {}), dict):
            raise ValueError(f"{path.name} 的 {key} 必须是对象")
    data.setdefault("月度增值税", {})
    for month, info in data["月度增值税"].items():
        if not isinstance(info, dict):
            raise ValueError(f"{month} 月度增值税数据须为对象。")
        if info.get("来源") == "缴税回单":
            raise ValueError(f"{month} 为旧版按缴税回单预填的月份，请按申报表核实金额、状态并更新申报数据.json 的来源。")
    return data


def _opt(value: Any) -> Decimal | None:
    return None if value in (None, "") else _dec(value)


# ---------------------------------------------------------------- 生成


class DraftBuilder:
    def __init__(self, ledger: Ledger, aux: dict[str, set[str]], rules: list[dict], habits: dict[str, dict], own_names: set[str]):
        self.ledger = ledger
        self.aux = aux
        self.rules = rules
        self.habits = habits
        self.own = own_names
        self.vouchers: list[DraftVoucher] = []
        self.missing: dict[str, str] = {}  # 待补科目/档案 → 说明

    def line(self, side: str, path: str, amount: Decimal, *, slot: str = "", supplier: str = "",
             child_of: str = "", child_name: str = "", note: str = "", confirmed_code: str = "") -> DraftLine:
        code = confirmed_code
        if not code and slot and slot in self.habits and self.ledger.is_usable(self.habits[slot].get("code", "")):
            code = self.habits[slot]["code"]
            supplier = self.habits[slot].get("supplier", supplier) or supplier
        elif not code and child_of:
            code = self.ledger.find_child_containing(child_of, child_name)
            if not code:
                self.missing[f"科目：{child_of} 下新增明细“{child_name}”"] = note or "科目表中没有对应往来明细"
        elif not code and path:
            code = self.ledger.find(path)
            if not code:
                self.missing[f"科目：{path}"] = note or "科目表中没有此科目或不是唯一末级"
        if code and "供应商" in self.ledger.required_aux(code):
            if not supplier:
                self.missing[f"辅助核算：{self.ledger.full_name(code)} 缺供应商"] = "该科目要求供应商辅助核算"
            elif supplier not in self.aux.get("供应商", set()):
                self.missing[f"辅助核算：供应商档案新增“{supplier}”"] = "捷锐导入时供应商须已建档"
        name = self.ledger.full_name(code) if code else (f"{child_of}/{child_name}" if child_of else path)
        return DraftLine(side, code, name, money(amount), supplier if code and "供应商" in self.ledger.required_aux(code) else "", slot)

    def add(self, voucher: DraftVoucher) -> None:
        # 先借后贷（同方向保持生成顺序），与手工凭证的阅读习惯一致
        voucher.lines = sorted(merge_lines(voucher.lines), key=lambda line: line.side != "借")
        if any(not line.code for line in voucher.lines):
            voucher.todo.insert(0, "有分录缺科目编码，先在捷锐补建科目或在审核表中改填")
            voucher.confidence = "低"
        if not voucher.balanced():
            voucher.todo.insert(0, "借贷不平衡")
        self.vouchers.append(voucher)


def merge_lines(lines: list[DraftLine]) -> list[DraftLine]:
    """同一凭证内同方向、同科目、同辅助核算的分录合并为一行（如社保多个险种）；缺编码的行不合并。"""
    merged: list[DraftLine] = []
    for line in lines:
        same = next((m for m in merged if line.code and m.code == line.code and m.side == line.side
                     and m.supplier == line.supplier), None)
        if same is None:
            merged.append(DraftLine(line.side, line.code, line.name, line.amount, line.supplier, line.slot, line.qty, line.unit))
        else:
            same.amount = money(same.amount + line.amount)
            # 数量只在两边都有且单位一致时相加，否则清空交人工填，避免金额合并后数量对不上
            same.qty = same.qty + line.qty if same.qty is not None and line.qty is not None and same.unit == line.unit else None
            if same.slot != line.slot:
                same.slot = ""
    return merged


NOT_DEDUCTED = "未抵扣"


def _input_policy(inv: Invoice, tax_data: dict, month_status: dict[str, str], output_tax: dict[str, Decimal]) -> tuple[str, str]:
    """返回 (抵扣月份或空, 依据)。空表示暂记待认证进项税额、等待后续月份转入。"""
    registered = tax_data.get("已抵扣进项发票", {}).get(inv.number)
    if registered is not None and (not isinstance(registered, str) or not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", registered)
                                   or registered < inv.issue_date.strftime("%Y-%m")):
        raise ValueError(f"发票 {inv.number} 的登记抵扣期无效或早于开票月份。")
    if inv.include_tax:
        if registered or inv.selected_month:
            raise ValueError(f"发票 {inv.number} 的抵扣记录与不可抵扣分类冲突，请核对。")
        return NOT_DEDUCTED, "不可抵扣税金并入购入成本，不再单列进项税额"
    if inv.selected_month:
        if registered and registered != inv.selected_month:
            raise ValueError(f"发票 {inv.number} 的已登记抵扣期与勾选清单不一致。")
        if not registered:
            return inv.selected_month, f"用途确认清单：{inv.selected_month} 已勾选，申报状态另核"
    if registered:
        return registered, f"申报数据登记：已在 {registered} 抵扣"
    if inv.tax_note:
        return NOT_DEDUCTED, "纳税人身份或票种待确认，暂挂待认证，不推定已抵扣"
    month = f"{inv.issue_date:%Y-%m}"
    # 勾选清单已逐月登记时，没登记的发票就是还没勾选：挂待认证，不能再按“推定已抵扣”处理，否则重复或虚增抵扣。
    complete = sorted(m for m in tax_data.get("勾选清单已登记月份", []) if m >= month)
    if complete:
        return NOT_DEDUCTED, f"勾选清单已登记至 {complete[-1]}，该票尚未勾选抵扣，挂待认证进项税额"
    status = month_status.get(month, "")
    if status != "已申报":
        return month, "所属月份尚未申报，按本月勾选抵扣处理（申报前须在税局完成用途确认）"
    declared = _opt(tax_data["月度增值税"][month].get("应纳增值税"))
    if declared is not None and declared == output_tax.get(month, ZERO):
        return "", "所属月份已申报且未抵扣任何进项（应纳税额=销项税额），暂记待认证进项税额"
    return month, "所属月份已申报且有抵扣，推定已在当月抵扣；如未抵扣请在申报数据中登记"


@dataclass
class ReconRow:
    """“银行对账”表一行：一笔对账单流水对应到哪张凭证；或一条对不上流水的账面银行分录。"""

    month: str
    row_date: date
    direction: str
    amount: Decimal
    party: str
    bank_text: str
    voucher: str
    status: str
    note: str = ""
    statement_ref: SourceRef | None = None
    evidence_ref: SourceRef | None = None


@dataclass
class DraftResult:
    vouchers: list[DraftVoucher]
    missing: dict[str, str]
    vat_summary: dict[str, dict[str, Decimal]]
    recon: list[ReconRow]
    month_check: list[dict[str, Any]]
    stock: list[StockRow] = field(default_factory=list)
    excluded_invoices: list[dict] = field(default_factory=list)


class SourceIndex:
    """按文件名找到公司资料夹里的原件，给审核表做超链接；找不到时只显示文字，不猜路径。"""

    def __init__(self, data: WorkpaperInput, company: Path | None):
        self.by_name: dict[str, Path] = {s.path.name: s.path for s in data.sources}
        self.company = company
        self._scanned = False

    def find(self, name: str) -> Path | None:
        if name and name not in self.by_name and self.company and not self._scanned:
            self._scanned = True
            for path in self.company.rglob("*.pdf"):
                if "做账草稿" not in path.parts:
                    self.by_name.setdefault(path.name, path)
        return self.by_name.get(name)


def build_drafts(
    *,
    data: WorkpaperInput,
    analysis: Analysis,
    invoices: list[Invoice],
    tax_data: dict,
    ledger: Ledger,
    aux: dict[str, set[str]],
    rules: list[dict],
    habits: dict[str, dict],
    month_from: str,
    month_to: str,
    booked: list[BookedLine] | None = None,
    sources: SourceIndex | None = None,
    month_end_dates: bool = False,
    period_overrides: dict[str, dict] | None = None,
    stock_setup: dict | None = None,
    item_catalog: dict[str, dict] | None = None,
) -> DraftResult:
    own = {s.account_name for s in data.statements if s.account_name}
    def role(inv):
        # 工作区按登记目录和票面主体定向。旧 CLI 的混合明细才依赖银行户名。
        return inv.role or ("out" if inv.seller in own else "in" if inv.buyer in own else "")
    months = _months(month_from, month_to)
    sources = sources or SourceIndex(data, None)
    # 已入账月份（有账套读回）只补记对不上的银行流水与发票：月末计提都已在账套里，重复生成会重复入账。
    booked_all = list(booked or [])
    booked = [line for line in booked_all if line.month in months]
    booked_months = {line.month for line in booked}
    read_months = {line.month for line in booked_all}
    b = DraftBuilder(ledger, aux, rules, habits, own)
    def item_identity(item):
        return resolve_item(item_catalog or {}, item["item"])

    def stock_resolution(name):
        return resolve_stock(name, ledger, stock_setup, goods_family)

    def item_stock(item):
        identity = item_identity(item)
        if identity["type"] != ITEM_TYPE_GOODS:
            return identity["standard_name"], "", False
        return stock_resolution(identity["standard_name"])
    from invoice_hub.bank.salary import confirmed_details, summarize
    salaries = confirmed_details(tax_data)

    # 先按属期和税额方向缩小范围。工作区只认唯一的完整票号，遇到
    # 同额候选暂停生成，避免把猜测当成已入账或自动补记第二遍。
    pools = defaultdict(list)
    readback_numbers = defaultdict(list)
    input_codes = {ledger.find(P_INPUT), ledger.find(P_PENDING_INPUT)} - {""}
    output_code = ledger.find(P_OUTPUT)
    for line in booked_all:
        for number in set(re.findall(r"\d+", line.summary)):
            readback_numbers[line.month, number].append(line)
        if line.code in input_codes and line.debit:
            pools[(line.month, "in")].append((line.debit, line))
        if output_code and line.code == output_code and line.credit:
            pools[(line.month, "out")].append((line.credit, line))

    consumed = set()
    purchase_readback = {}

    def already_booked(inv: Invoice, kind: str) -> bool:
        pool = pools[(inv.issue_date.strftime("%Y-%m"), kind)]
        near = [(amount, line) for amount, line in pool if abs(amount - inv.tax) <= TAX_ROUNDING]
        if inv.role:
            month = inv.issue_date.strftime("%Y-%m")
            if inv.number.isdecimal():
                named = readback_numbers[month, inv.number]
            else:
                number = re.compile(r"(?<!\d)" + re.escape(inv.number) + r"(?!\d)")
                named = [line for line in booked_all if line.month == month and number.search(line.summary)]
            if not inv.tax or inv.include_tax:
                hits = [line for line in named if inv.gross in (line.debit, line.credit)]
                if len(hits) == 1 and len({line.number for line in named}) == 1 and id(hits[0]) not in consumed:
                    consumed.add(id(hits[0]))
                    return True
                raise ValueError(f"发票 {inv.number} 缺少可唯一核对的读回依据，请确认记入期。")
            # 税额筛选会漏掉同票号异金额，也可能让一行合并摘要抵掉两张发票。
            matched = [(amount, line) for amount, line in near if line in named]
            if named and (len(matched) != 1 or len({line.number for line in named}) != 1):
                raise ValueError(f"发票 {inv.number} 的同票号读回记录与税额或凭证归属不符，请核对后再生成。")
            if near and len(matched) != 1:
                raise ValueError(f"发票 {inv.number} 在同月读回中有同税额候选，请先核对票号和记入期。")
            near = matched
        if not near:
            return False
        chosen = min(near, key=lambda pair: abs(pair[0] - inv.tax))
        if kind == "in":
            purchase_readback[inv.number] = chosen[1]
        pool.remove(chosen)
        return True

    book_month: dict[str, str] = {}
    candidates = []
    excluded = []

    def exclude(inv, reason):
        excluded.append({"month": inv.issue_date.strftime("%Y-%m"), "number": inv.number, "reason": reason,
                         "kind": "进项发票" if role(inv) == "in" else "销项发票", "amount": str(inv.gross)})

    # 人工调整记入期（做账草稿/记入期调整.json）优先：用户已核对过该票该记哪个月，不再按读回判断是否已入账；
    # 调到范围外的票不进本草稿。抵扣月份仍按开票月与申报数据判断（_input_policy），记入早于可抵扣月份时自然挂待认证。
    overrides = period_overrides or {}
    for inv in invoices:
        month = f"{inv.issue_date:%Y-%m}"
        kind = role(inv)
        if not kind:
            continue
        override = (overrides.get(inv.number) or {}).get("month")
        if override:
            if month_from <= override <= month_to:
                book_month[inv.number] = override
                candidates.append(inv)
            elif month_from <= month <= month_to:
                exclude(inv, f"已改记入 {override}，请查看该月草稿")
            continue
        if month_from <= month <= month_to:
            if month in read_months and already_booked(inv, kind):
                exclude(inv, "已在本月序时账中核对，不再生成")
                continue
            book_month[inv.number] = month
        elif month < month_from and month in read_months and not already_booked(inv, kind):
            book_month[inv.number] = month_from
        else:
            continue
        candidates.append(inv)
    credits = checks.credit_links(invoices, candidates, book_month, tax_data, role)
    for inv in candidates:
        if blue := credits.get(inv.number):
            if book_month[inv.number] in booked_months or book_month[blue.number] in booked_months:
                raise ValueError("红字冲销涉及已读回月份，请人工核对原分录和库存，不自动补记。")
            inv.include_tax = blue.include_tax
    sales = [inv for inv in candidates if role(inv) == "out"]
    purchases = [inv for inv in candidates if role(inv) == "in"]

    def inv_date(inv: Invoice) -> date:
        month = book_month[inv.number]
        return inv.issue_date if f"{inv.issue_date:%Y-%m}" == month else date(int(month[:4]), int(month[5:7]), 1)

    def carry_note(inv: Invoice) -> list[str]:
        month = f"{inv.issue_date:%Y-%m}"
        override = overrides.get(inv.number)
        if override and override.get("month"):
            reason = f"（{override['reason']}）" if override.get("reason") else ""
            return [f"人工调整记入期：{_m(month)}开票，记入{_m(book_month[inv.number])}{reason}"]
        if book_month[inv.number] != month:
            return [f"{_m(month)}发票账套未入账且{_m(month)}已结账，补记在{_m(book_month[inv.number])}；如需记入{_m(month)}须先反结账"]
        if month in booked_months:
            return ["账套漏记：该月已结账的需先反结账再补录"]
        return []

    output_tax: dict[str, Decimal] = defaultdict(lambda: ZERO)
    inventory = ledger.find_node(P_INVENTORY)
    sold: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))  # 月份 → 库存明细 → 销售数量
    unmapped_sales: dict[str, set[str]] = defaultdict(set)
    returns = defaultdict(lambda: defaultdict(lambda: ZERO))
    for inv in sales:
        blue = credits.get(inv.number)
        output_tax[book_month[inv.number]] += inv.tax
        for item in inv.items:
            if item_identity(item)["type"] != ITEM_TYPE_GOODS:
                continue
            _family, code, _explicit = item_stock(item)
            if blue and (not code or not item["qty"]):
                raise ValueError(f"红字发票 {inv.number} 缺少退货数量或库存科目，请核对原票。")
            if blue and book_month[blue.number] != book_month[inv.number]:
                returns[book_month[inv.number]][blue.number, inv.number, code] -= item["qty"]
            elif code and item["qty"] is not None:
                sold[book_month[inv.number]][code] += item["qty"]
            else:
                unmapped_sales[book_month[inv.number]].add(item["item"])
    month_status = {m: str(tax_data["月度增值税"].get(m, {}).get("状态", "")) for m in months}
    input_deducted: dict[str, Decimal] = defaultdict(lambda: ZERO)
    pending_by_month: dict[str, list[Invoice]] = defaultdict(list)
    statements = {s.statement_id: s for s in data.statements}

    def invoice_ref(inv: Invoice) -> SourceRef:
        return SourceRef(f"发票 {inv.number[-8:]}", sources.find(inv.source_file))

    def add_invoice(inv, voucher):
        if blue := credits.get(inv.number):
            # 草稿和导入共用正金额约束。只在分录边界对调借贷，原票、月度税额和库存仍按有符号数计算。
            for line in voucher.lines:
                if line.amount >= 0:
                    raise ValueError(f"红字发票 {inv.number} 混有非负分录，请人工核对。")
                line.side = "贷" if line.side == "借" else "借"
                line.amount = -line.amount
                if line.qty is not None:
                    line.qty = -line.qty
                line.slot = ""
            voucher.original_number = blue.number
            voucher.summary = "红冲" + voucher.summary
            voucher.confidence = "低"
            voucher.basis.insert(0, f"红字 {inv.number} 冲销蓝票 {blue.number}，本次 {abs(inv.gross):.2f} 元")
            voucher.todo.insert(0, "请核对蓝票、退货数量、税额与原分录，确认冲销范围")
        b.add(voucher)

    # 1. 销项发票：确认收入与销项税额。成本结转需要出库数量与库存单价，不在此自动生成。
    for inv in sales:
        families = sorted({item_stock(i)[0] for i in inv.items})
        non_stock = [f"{i['item']}（{ITEM_TYPE_LABELS[item_identity(i)['type']]}）除税 {i['net']:.2f}：不参与货物出库和销售成本结转"
                     for i in inv.items if item_identity(i)["type"] != ITEM_TYPE_GOODS]
        add_invoice(inv, DraftVoucher(
            inv_date(inv), f"销售{_goods_word(families)}-{abbr(inv.buyer)}", f"销项发票 {inv.number}", "高",
            [
                # 往来户名按科目实际启用的维度带上（有的账套应收账款挂“供应商”维度），未启用时 line() 自动丢弃
                b.line("借", "应收账款/*", inv.gross, slot=f"inv-ar:{inv.buyer}", supplier=inv.buyer),
                b.line("贷", "主营业务收入", inv.net, slot=f"inv-revenue:{inv.buyer}"),
                *([b.line("贷", P_OUTPUT, inv.tax)] if inv.tax else []),
            ],
            [f"销项发票 {inv.number}：{'、'.join(families)}；货物成本见本月“结转销售成本”凭证", *non_stock], carry_note(inv),
            order=ORDER_SALE, invoice_numbers=[inv.number], evidence_ref=invoice_ref(inv), event_date=inv.issue_date,
        ))

    # 2. 进项发票：存货/费用/资产 + 进项税额（或待认证）+ 应付（燃油走预付油卡）。
    for inv in purchases:
        groups: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
        quantities: dict[tuple[str, str], tuple[Decimal | None, str]] = {}
        originals: dict[tuple[str, str], set[str]] = defaultdict(set)
        for item in inv.items:
            identity = item_identity(item)
            family, _code, _explicit = item_stock(item)
            key = (identity["type"], family)
            # The company catalog decides type before family aggregation. Otherwise
            # a service containing a steel name contaminates stock, quantities and COGS.
            groups[key] += item["net"] + (item["tax"] if inv.include_tax else ZERO)
            originals[key].add(item["item"])
            qty, unit = quantities.get(key, (ZERO, item["unit"]))
            # 同一品类单位一致时才累计数量；缺数量或单位不一致就留空，让人工按入库单填，不拼凑。
            quantities[key] = ((qty + item["qty"]) if qty is not None and item["qty"] is not None and unit == item["unit"] else None, unit)
        lines, basis, todo, confidence = [], [], carry_note(inv), "高"
        for (kind, family), amount in groups.items():
            slot = f"inv-goods:{inv.seller}:{family}"
            if kind != ITEM_TYPE_GOODS:
                code, reason = non_stock_account(
                    name=family, originals=originals[(kind, family)], seller=inv.seller, ledger=ledger,
                    rules=rules, habits=habits, stock_setup=stock_setup, legacy_family=goods_family,
                )
                label = f"{ITEM_TYPE_LABELS[kind]}：{family}"
                if code:
                    lines.append(b.line("借", "", amount, slot=slot, supplier=inv.seller, confirmed_code=code))
                else:
                    # A blank code preserves the invoice amount and balance while
                    # the shared review/export validator blocks this unresolved voucher.
                    lines.append(DraftLine("借", "", label, money(amount), slot=slot))
                    b.missing[f"科目：{label}"] = reason
                    todo.append(f"{label}：{reason}")
                basis.append(f"{'、'.join(sorted(originals[(kind, family)]))} → {label}，除税 {amount:.2f}；{reason}")
                continue
            # 同一销方和品类有多个候选时，文件顺序不能决定借方科目。
            codes = {str(r.get("debit_account_code") or "") for r in rules
                     if r.get("match_seller") == inv.seller and r.get("match_internal_project") == family}
            has_mapping = bool(codes)
            if slot in habits:
                codes.add(str(habits[slot].get("code") or ""))
            explicit_code = next((item_stock(i)[1] for i in inv.items
                                  if item_identity(i)["type"] == kind and item_stock(i)[0] == family and item_stock(i)[2]), "")
            if explicit_code:
                # Pricing, the stock comparison and drafts consume the same confirmed
                # account. A conflicting manual habit/rule must be resolved, never silently replaced.
                if codes - {explicit_code}:
                    raise ValueError("库存科目对照与已保存做账习惯/映射冲突，请人工核对。")
                lines.append(b.line("借", "", amount, slot=slot, supplier=inv.seller, confirmed_code=explicit_code))
                basis.append(f"{family}：使用已确认库存科目对照")
            elif codes and (len(codes) != 1 or not ledger.is_usable(next(iter(codes)))):
                reason = f"{family} 的采购映射或做账习惯不一致或科目不可用，请核对后指定借方科目"
                b.missing[f"科目：{inv.seller} / {family}"] = reason
                todo.append(reason)
                lines.append(DraftLine("借", "", family, money(amount), slot=slot))
            elif has_mapping:
                code = next(iter(codes))
                lines.append(b.line("借", "", amount, slot=slot, supplier=inv.seller, confirmed_code=code))
                basis.append(f"{family}：沿用已确认映射规则")
            elif purchase_family_treatment(family, ledger) == EXPENSE:
                lines.append(b.line("借", "管理费用/交通费", amount, slot=slot))
                basis.append("燃油：暂记管理费用—交通费，若为送货车辆可改销售费用—运输费")
                confidence = "中"
            elif family == "电梯" and purchase_family_treatment(family, ledger) == FIXED_ASSET:
                lines.append(b.line("借", "固定资产", amount, slot=slot))
                todo.append("确认电梯用途：自用记固定资产并按月折旧；为工程转售则记库存商品并确认收入")
                confidence = "低"
            elif family == "电梯":
                # 项目用、待转售的设备（账套已设库存商品下的项目电梯明细）记库存商品，否则才按固定资产处理
                code = ledger.find_child_containing(P_INVENTORY, "电梯")
                lines.append(DraftLine("借", code, ledger.full_name(code), money(amount), slot=slot))
                basis.append("电梯：项目用、待转售，记库存商品")
            else:
                # A mapped sibling can make resolve_stock return the full account
                # name for an implicit match. Reuse that code instead of looking
                # up an impossible 库存商品/库存商品_品类 path.
                code = next((item_stock(i)[1] for i in inv.items if item_stock(i)[0] == family), "")
                if ledger.is_usable(habits.get(slot, {}).get("code", "")):
                    code = ""  # Keep the existing explicit habit priority for goods.
                lines.append(b.line("借", f"库存商品/{family}", amount, slot=slot,
                                    note="库存商品下没有该品类明细", confirmed_code=code))
                basis.append(f"{family}：按品类记库存商品（沿用账套按品类设明细的习惯）")
            if lines[-1].name.startswith("库存商品"):  # 账套库存商品按数量核算（Q2 凭证带吨数）
                lines[-1].qty, lines[-1].unit = quantities[(kind, family)]
        lines.sort(key=lambda line: line.code or "~")  # 同一张票的多个品类按科目编码排列，和账套科目表顺序一致
        blue = credits.get(inv.number)
        deduct_month, reason = _input_policy(blue or inv, tax_data, month_status, output_tax)
        if blue:
            reason = "原蓝票依据：" + reason
        basis.append(reason)
        if inv.tax_note:
            todo.append(inv.tax_note)
            confidence = "低"
        booked_in = book_month[inv.number]
        if not inv.tax or inv.include_tax:
            pass
        elif deduct_month != NOT_DEDUCTED and deduct_month and deduct_month <= booked_in:
            # 入账当月或之前已抵扣：入账时直接记进项税额；只有当月抵扣的才计入当月进项（之前月份的已在当月申报里）
            if inv.tax:
                lines.append(b.line("借", P_INPUT, inv.tax))
            if blue or deduct_month == booked_in:
                input_deducted[booked_in] += inv.tax
            if not inv.selected_month and month_status.get(booked_in) != "已申报":
                todo.append("申报前在税局完成该发票用途确认（勾选）")
        else:
            # Zero-tax invoices still carry their full net/gross amount, but a
            # zero-value tax entry would fail the shared positive-amount validator.
            if inv.tax:
                lines.append(b.line("借", P_PENDING_INPUT, inv.tax))
            target = "" if deduct_month == NOT_DEDUCTED else (
                deduct_month or next((m for m in months if m > booked_in and month_status.get(m) != "已申报" and m not in booked_months), ""))
            if target and inv.tax:
                pending_by_month[target].append(inv)
        fuel_only = (ITEM_TYPE_GOODS, "燃油") in groups and len(groups) == 1
        if fuel_only:
            lines.append(b.line("贷", "预付账款", inv.gross, slot=f"inv-ap:{inv.seller}"))
            basis.append("油卡加油发票：冲减预付油卡款")
        else:
            lines.append(b.line("贷", "应付账款/*", inv.gross, slot=f"inv-ap:{inv.seller}", supplier=inv.seller))
        add_invoice(inv, DraftVoucher(
            inv_date(inv), "加油费-" + abbr(inv.seller) if fuel_only else f"购{_goods_word([name for _, name in groups])}-{abbr(inv.seller)}",
            f"进项发票 {inv.number}", confidence, lines, basis, todo, order=ORDER_PURCHASE, invoice_numbers=[inv.number], evidence_ref=invoice_ref(inv),
            event_date=inv.issue_date,
        ))

    # 单独生成勾选月时，前期购入已从候选中移除。仅以原票号、待认证借方和当期清单共同证明可转入。
    for inv in invoices:
        target = inv.selected_month or tax_data.get("已抵扣进项发票", {}).get(inv.number)
        if (not inv.tax or role(inv) != "in" or inv.number in book_month or target not in months
                or target in booked_months or inv.issue_date.strftime("%Y-%m") >= target):
            continue
        _input_policy(inv, tax_data, month_status, output_tax)
        line = purchase_readback.get(inv.number)
        if (not line or line.code != ledger.find(P_PENDING_INPUT) or line.debit != inv.tax
                or inv.number not in re.findall(r"\d+", line.summary)
                or any(other.code == line.code and other.credit and line.month <= other.month < target
                       and inv.number in re.findall(r"\d+", other.summary) for other in booked_all)):
            raise ValueError(f"发票 {inv.number} 缺少唯一的前期待认证余额，请同时生成开票月或核对序时账。")
        pending_by_month[target].append(inv)

    # 3. 待认证进项在可抵扣月份转入进项税额。
    for month, items in pending_by_month.items():
        if month not in months or month in booked_months:
            continue
        total = money(sum((inv.tax for inv in items), ZERO))
        if not total:
            continue
        if total < 0:
            raise ValueError("待认证进项转出金额为负，请核对原票和抵扣期。")
        input_deducted[month] += total
        b.add(DraftVoucher(
            month_end(month), f"{_m(month)}勾选抵扣前期进项", "待认证进项转出", "中",
            [b.line("借", P_INPUT, total), b.line("贷", P_PENDING_INPUT, total)],
            ["发票号：" + "、".join(inv.number[-8:] for inv in items)],
            [] if month_status.get(month) == "已申报" else ["申报前须在税局对这些发票完成用途确认，否则不能在本月抵扣"], order=ORDER_DEDUCT,
            invoice_numbers=[inv.number for inv in items],
            readback=[purchase_readback[inv.number] for inv in items if inv.number in purchase_readback],
        ))

    # 3b. 月末结转销售成本：期初取账套读回，购入取本草稿的采购凭证，销售取销项发票数量；逐月滚动。
    stock_rows: list[StockRow] = []
    if inventory:
        stock = stock_opening(booked_all, inventory, month_from)
        if stock_setup and stock_setup["setup"]["opening"] is not None:
            from invoice_hub.services.company_bank import _months_between
            baseline = stock_setup["setup"]["opening"]["month"]
            required = set(_months_between(baseline, month_from)) - {month_from}
            covered = set(stock_setup["setup"]["covered_months"])
            if not required <= covered or not required <= {line.month for line in booked_all}:
                raise ValueError("库存期初到草稿首月之间的完整序时账覆盖不足。")
            stock = journal_stock(stock_setup, booked_all, ledger, month_from)
        # 以前月份出库数量若与发票不符（如账套 6 月按购入数量而非销售数量出库），在首月按发票更正：
        # 应有数量 = 首月之前全部进项发票数量 − 销项发票数量；账面数量 = 账套期初 + 补记到首月的旧进项发票数量。
        by_invoice: dict[str, Decimal] = defaultdict(lambda: ZERO)
        carried: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for inv in invoices:
            if f"{inv.issue_date:%Y-%m}" >= month_from or not role(inv):
                continue
            sign = -1 if role(inv) == "out" else 1
            for item in inv.items:
                _family, code, _explicit = item_stock(item)
                if code and item["qty"] is not None:
                    by_invoice[code] += sign * item["qty"]
                    # 范围前开票、却记入本草稿某月的票（补记到首月或人工调整记入期），其数量在当月购销里计算，
                    # 不能再算进期初应有数量，否则重复。
                    if book_month.get(inv.number):
                        carried[code] += sign * item["qty"]
        opening_fix = {code: by_invoice[code] - stock.get(code, [None, None, ZERO])[2] - carried[code]
                       for code in by_invoice}
        opening_fix = {code: qty for code, qty in opening_fix.items() if abs(qty) > Decimal("0.01")}
        # 没有连续的账面历史时，历史发票合计不能证明账套出库错误。
        prior = [i.issue_date.strftime("%Y-%m") for i in invoices if i.issue_date.strftime("%Y-%m") < month_from]
        if prior and not set(_months(min(prior), month_from)[:-1]) <= read_months:
            opening_fix = {}
        opening_fix = {code: qty for code, qty in opening_fix.items() if code in stock}
        if stock_setup and stock_setup["setup"]["opening"] is not None:
            # A confirmed opening is authoritative. Historical invoice totals do not
            # prove that baseline wrong and must not generate an automatic correction.
            opening_fix = {}
        returned = defaultdict(lambda: ZERO)
        sales_cost = {}
        for month in months:
            if month in booked_months:
                continue
            bought: dict[str, list[Decimal]] = defaultdict(lambda: [ZERO, ZERO])
            for voucher in b.vouchers:
                if voucher.order == ORDER_PURCHASE and voucher.month == month:
                    for line in voucher.lines:
                        if line.code.startswith(inventory) and line.qty is not None:
                            sign = 1 if line.side == "借" else -1
                            bought[line.code][0] += sign * line.qty
                            bought[line.code][1] += sign * line.amount
                            stock.setdefault(line.code, [ledger.full_name(line.code).split("_")[-1], line.unit, ZERO, ZERO])
            # 跨期销退按原月实际结转额退回。累计取整差额归最后一笔，不用退回月的新购入价。
            for (blue_no, red_no, code), qty in returns[month].items():
                key = (book_month[blue_no], code)
                prior_cost = sales_cost.get(key)
                used = returned[key]
                if not prior_cost or prior_cost.note or not prior_cost.cost or used + qty > prior_cost.out_qty:
                    raise ValueError(f"红字发票 {red_no} 缺少原月完整销售成本，请核对库存和原凭证。")
                amount = (money(prior_cost.cost * (used + qty) / prior_cost.out_qty)
                          - money(prior_cost.cost * used / prior_cost.out_qty))
                if amount <= 0:
                    raise ValueError("销售退回成本不足一分，请人工核对。")
                returned[key] += qty
                bought[code][0] += qty
                bought[code][1] += amount
                b.add(DraftVoucher(
                    month_end(month), "冲回销售成本", "销售退回成本", "低",
                    [DraftLine("借", code, ledger.full_name(code), amount, qty=qty, unit=prior_cost.unit),
                     b.line("贷", P_COST, amount)],
                    [f"原月 {key[0]} 结转 {prior_cost.cost} 元 / {prior_cost.out_qty}，本次退回 {qty}"],
                    ["请核对原结转凭证与实际退货"], order=ORDER_COST, invoice_numbers=[red_no, blue_no],
                ))
            rows, costs, fixes = cost_of_sales(month, stock, bought, sold.get(month, {}),
                                               opening_fix if month == month_from else None)
            stock_rows += rows
            sales_cost.update({(month, row.code): row for row in rows})
            if fixes:
                lines = []
                for code, amount in fixes.items():
                    row = next(r for r in rows if r.code == code)
                    # 账面少了：借库存补回；账面多了：贷库存转出
                    lines.append(DraftLine("借" if amount > 0 else "贷", code, ledger.full_name(code), abs(amount),
                                           qty=abs(row.adj_qty), unit=row.unit))
                net = money(sum(fixes.values(), ZERO))  # 差额一行进主营业务成本：补回库存多于转出时冲减成本
                if net:
                    lines.append(b.line("贷" if net > 0 else "借", P_COST, abs(net)))
                b.add(DraftVoucher(
                    month_end(month), "更正前期出库数量", "库存更正", "中", lines,
                    ["账套以前月份出库数量与发票不符，按发票更正（小企业会计准则：差错更正采用未来适用法，计入当期）："
                     + "；".join(f"{r.name} {'+' if r.adj_qty > 0 else ''}{r.adj_qty.normalize()}{r.unit}×{r.price}" for r in rows if r.adj_qty)],
                    ["核对以前月份“钢材出库”凭证：出库数量应等于销项发票数量"], order=ORDER_COST,
                ))
            if not costs:
                continue
            shortages = [r.note for r in rows if r.note]
            lines = [b.line("借", P_COST, money(sum(costs.values(), ZERO)))]
            for code, cost in costs.items():
                row = next(r for r in rows if r.code == code)
                credit = DraftLine("贷", code, ledger.full_name(code), cost, qty=row.out_qty, unit=row.unit)
                lines.append(credit)
            b.add(DraftVoucher(
                month_end(month), f"结转{_m(month)}销售成本", "月末结转", "低" if shortages else "高", lines,
                ["月末一次加权平均：" + "；".join(f"{r.name} {r.out_qty}{r.unit}×{r.price}" for r in rows if r.out_qty)],
                shortages + ([f"销售品名未对上库存明细：{'、'.join(sorted(unmapped_sales[month]))}"] if unmapped_sales.get(month) else []),
                order=ORDER_COST,
                invoice_numbers=[i.number for i in candidates if book_month[i.number] <= month and
                                 any(item_stock(item)[1] in costs for item in i.items)],
            ))

    # 没有可计价库存时，可能连结转凭证都没有。把缺口放回对应销项，不能只写在结转凭证上。
    settled = {(r.month, r.code) for r in stock_rows if r.cost}
    sale_docs = {inv.number: inv for inv in sales}
    for v in b.vouchers:
        if v.order != ORDER_SALE or v.month in booked_months or v.original_number:
            continue
        unresolved = set()
        for item in sale_docs[v.invoice_numbers[0]].items:
            if item_identity(item)["type"] != ITEM_TYPE_GOODS:
                continue
            family, code, explicit = item_stock(item)
            if not explicit and purchase_family_treatment(family, ledger) != STOCK:
                continue
            if code and item["qty"] and sold[v.month].get(code) == ZERO:
                continue  # 同月原货已全额退回，没有净出库。
            if not item["qty"] or (v.month, code) not in settled:
                unresolved.add(item["item"] or family)
        if unresolved:
            v.confidence = "低"
            v.todo.append(f"销售成本未完整结转（{'、'.join(sorted(unresolved))}），请核对数量、库存科目和期初或购入记录")

    # 4. 银行流水：已入账的对回账套凭证，其余逐笔生成凭证；手续费按月汇总为一张。
    names = {row.row_id: analysis.counterparties[row.row_id][0] for row in analysis.rows}
    bank_codes = {a.code for a in ledger.children(ledger.find_node("银行存款"))} if ledger.find_node("银行存款") else set()
    accounts = checks.bank_accounts(data.statements, ledger, tax_data)
    bank_codes.update(accounts.values())
    booked_bank = [line for line in booked if line.code in bank_codes or line.code.startswith("1002")]
    booked_map, booked_left = match_booked(analysis.rows, booked_bank, names, accounts)
    transfers = checks.internal_transfers(analysis, accounts, booked_map)
    receipts = analysis.receipts
    recon: list[ReconRow] = []
    row_refs: dict[str, tuple[SourceRef, SourceRef | None]] = {}
    fees: dict[tuple[str, str], list[StatementRow]] = defaultdict(list)
    for row in analysis.rows:
        statement = statements.get(row.statement_id)
        receipt = receipts.get(analysis.match.row_to_receipt.get(row.row_id, ""))
        st_name = statement.source_file if statement else ""
        st_ref = SourceRef(f"{row.booking_date.month}月对账单 第{row.page}页", sources.find(st_name))
        ev_ref = SourceRef(f"回单 第{receipt.page}页", sources.find(receipt.source_file)) if receipt else None
        row_refs[row.row_id] = (st_ref, ev_ref)
        if row.row_id in booked_map:
            continue
        sug = analysis.suggestions[row.row_id]
        name = names[row.row_id]
        amount = row.amount
        cat = sug.category
        flags = list(sug.flags)
        base = [f"流水 {row.booking_date:%m-%d} {row.direction} {amount:,.2f}"] + sug.reasons[:1]
        code = accounts.get(row.own_account, "")
        if code:
            base.append(f"本方尾号 {row.own_account[-4:]} · 银行科目 {code}")
        if peer := transfers.get(row.row_id):
            if row.inflow:
                continue
            b.add(DraftVoucher(
                row.booking_date, "银行账户间转账", f"银行流水 {row.row_id} / {peer.row_id}", "中",
                [b.line("借", P_BANK, amount, confirmed_code=accounts[peer.own_account]),
                 b.line("贷", P_BANK, amount, confirmed_code=code)],
                [*base, f"转入尾号 {peer.own_account[-4:]}，收付双方流水已核对"], order=ORDER_BANK,
                statement_ref=st_ref, evidence_ref=ev_ref, bank_rows=[row.row_id, peer.row_id],
            ))
            continue
        if cat == "银行手续费":
            fees[f"{row.booking_date:%Y-%m}", code].append(row)
            continue
        bank_line = b.line("借" if row.inflow else "贷", P_BANK, amount, confirmed_code=code)
        if cat == "利息收入":
            counter = b.line("贷", "财务费用/利息费用", amount)
            lines, conf = [bank_line, counter], "高"
            base.append("小企业会计准则：存款利息收入冲减财务费用（账套无利息收入明细，记利息费用贷方）")
        elif cat == "缴纳税费" and receipt and receipt.tax_lines:
            lines = []
            for tax in receipt.tax_lines:
                if tax.tax_name in TAX_PATHS:
                    lines.append(b.line("借", TAX_PATHS[tax.tax_name], tax.amount, slot=f"tax:{tax.tax_name}"))
                elif is_social_insurance(tax.tax_name):
                    lines.append(b.line("借", P_SOCIAL, tax.amount, slot=f"tax:{tax.tax_name}"))
                else:
                    # 未知税费不能沿用曾被误归为社保的旧槽位，留空交给审核人。
                    label = f"税费：{tax.tax_name or '名称缺失'}"
                    b.missing[label] = "未识别税费种，请核对回单并指定科目"
                    lines.append(DraftLine("借", "", label, tax.amount))
                    base.append(f"{label}，待确认科目")
            lines.sort(key=lambda line: line.code)
            lines.append(bank_line)
            conf = sug.confidence
            base.extend(checks.tax_details(row, receipt))
        elif cat == "油卡充值":
            lines, conf = [b.line("借", "预付账款", amount, slot=f"bank:{cat}:{name}"), bank_line], "中"
        elif cat in {"预付供应商款", "支付供应商款", "供应商退款"}:
            side = "借" if row.outflow else "贷"
            counter = b.line(side, "应付账款/*", amount, slot=f"bank:supplier:{name}", supplier=name)
            lines, conf = ([counter, bank_line] if side == "借" else [bank_line, counter]), "中"
            base.append("沿用账套习惯：供应商预付与货款都记应付账款（借方余额即预付）")
        elif cat == "客户回款":
            lines, conf = [bank_line, b.line("贷", "应收账款/*", amount, slot=f"bank:customer:{name}", supplier=name)], "中"
        elif cat in {"自然人/关联方资金往来", "归还自然人/关联方款项", "非客户来款"}:
            side = "贷" if row.inflow else "借"
            counter = b.line(side, "", amount, slot=f"bank:other-payable:{name}", child_of="其他应付款", child_name=name)
            lines = [bank_line, counter] if row.inflow else [counter, bank_line]
            conf = "中" if counter.code else "低"
        else:
            side = "贷" if row.inflow else "借"
            counter = DraftLine(side, "", "待确认科目", amount, slot=f"bank:{cat}:{name}")
            lines = [bank_line, counter] if row.inflow else [counter, bank_line]
            conf = "低"
        todo = sug.needs[:2] + [f for f in flags if f in {"大额", "缺回单"}]
        if row.booking_date.strftime("%Y-%m") in booked_months:
            todo.insert(0, "账套漏记：该月已结账的需先反结账再补录")
        b.add(DraftVoucher(
            row.booking_date, bank_summary(cat, row, name, receipt), f"银行流水 {row.row_id}", conf, lines, base, todo,
            order=ORDER_BANK, statement_ref=st_ref, evidence_ref=ev_ref, bank_rows=[row.row_id],
        ))
    for (month, code), items in fees.items():
        total = money(sum((r.amount for r in items), ZERO))
        st_ref, _ = row_refs[items[0].row_id]
        b.add(DraftVoucher(
            month_end(month), f"{_m(month)}银行手续费", "银行流水汇总", "高",
            [b.line("借", "财务费用/银行手续费", total), b.line("贷", P_BANK, total, confirmed_code=code)],
            ["本月手续费按月汇总：" + "、".join(f"{r.booking_date:%m-%d} {r.amount}" for r in items)], [], order=ORDER_FEE,
            statement_ref=st_ref, bank_rows=[r.row_id for r in items],
        ))

    # Confirmed gross wages accrue once by explicit cost/expense paths. Deductions
    # remain evidence only: social insurance already has its own personal-part entry
    # below, and a payroll sheet alone is not proof of payment or tax remittance.
    for month in months:
        if month not in salaries or month in booked_months:
            continue
        info = salaries[month]
        summary = summarize(info["rows"])
        total = Decimal(summary["totals"]["gross"])
        if not total:
            continue
        lines = [b.line("借", part["expense_path"], Decimal(part["amount"])) for part in summary["allocations"] if Decimal(part["amount"])]
        lines.append(b.line("贷", P_WAGES, total))
        b.add(DraftVoucher(
            month_end(month), f"计提{_m(month)}工资", "工资计提", "高", lines,
            [f"已确认工资表：{summary['headcount']}人，应发 {total:,.2f}；来源 {info['source']}"],
            ["仅计提应发工资；扣款用于核对，不据工资表生成付款或重复扣记社保个人部分"], order=ORDER_SOCIAL,
            evidence_ref=SourceRef(info["source"], sources.company / info["source_file"] if sources.company else None),
        ))

    # 4b. 社保计提：按缴费明细（申报数据“社保明细”）把当月缴款拆成单位与个人部分，冲平应付社会保险费。
    #     单位部分进管理费用；个人部分本应从工资代扣，工资未发时先挂应付职工工资借方，发工资时扣回。
    for month in months:
        info = tax_data.get("社保明细", {}).get(month)
        if not info or month in booked_months:
            continue
        unit_part, person_part = _dec(info.get("单位部分")), _dec(info.get("个人部分"))
        b.add(DraftVoucher(
            month_end(month), f"计提{_m(month)}社保", "月末计提", "高",
            [b.line("借", P_SOCIAL_EXPENSE, unit_part), b.line("借", P_WAGES, person_part),
             b.line("贷", P_SOCIAL, money(unit_part + person_part))],
            [f"社保缴费明细：单位 {unit_part:,.2f}、个人 {person_part:,.2f}" + (f"；{info['来源']}" if info.get("来源") else "")],
            ["工资未发：个人部分先挂应付职工工资借方，发工资时从应发工资中扣回"], order=ORDER_SOCIAL,
        ))

    # 5. 月末计提：增值税结转、附加税费、季度印花税（已入账月份跳过）。
    vat_summary: dict[str, dict[str, Decimal]] = {}
    ratios = _surcharge_ratios(tax_data)
    for month in months:
        if month in booked_months:
            continue
        info = tax_data["月度增值税"].get(month, {})
        declared_vat = _opt(info.get("应纳增值税"))
        estimated = declared_vat is None
        vat: Decimal = (
            max(ZERO, money(output_tax.get(month, ZERO) - input_deducted.get(month, ZERO)))
            if declared_vat is None else declared_vat
        )
        # 申报数与“发票销项−本表进项”不等，说明申报时抵扣/开票的发票没收集全，需补发票再生成，否则应交增值税明细挂余额。
        by_invoice = money(output_tax.get(month, ZERO) - input_deducted.get(month, ZERO))
        vat_summary[month] = {"销项税额": output_tax.get(month, ZERO), "进项税额": input_deducted.get(month, ZERO), "应纳增值税": vat,
                              "发票测算应纳": by_invoice, "申报与发票差异": ZERO if estimated else money(vat - by_invoice)}
        tag = "（测算，申报后以申报表为准）" if estimated else "（申报数据）"
        if vat > 0:
            b.add(DraftVoucher(
                month_end(month), f"结转{_m(month)}未交增值税", "月末结转", "中" if estimated else "高",
                [b.line("借", P_TRANSFER_OUT, vat), b.line("贷", "应交税费/未交增值税", vat)],
                [f"应纳增值税 {vat:,.2f}{tag}"], ["以申报表应纳税额回填申报数据后重新生成"] if estimated else [], order=ORDER_VAT,
            ))
        amounts: dict[str, Decimal] = {}
        for tax in SURCHARGES:
            given = None if estimated else _opt(info.get(tax))
            amounts[tax] = money(vat * ratios[tax]) if given is None else given
        total = money(sum(amounts.values(), ZERO))
        if total > 0:
            b.add(DraftVoucher(
                month_end(month), f"计提{_m(month)}附加税", "月末计提", "中" if estimated else "高",
                [b.line("借", P_SURTAX_EXPENSE, total)] + [b.line("贷", TAX_PATHS[t], a) for t, a in amounts.items() if a > 0],
                [f"附加税费{tag}；比例取自最近一次申报：" + "、".join(f"{t} {ratios[t] * 100:.2f}%" for t in SURCHARGES)], [], order=ORDER_SURTAX,
            ))
    for quarter, values in tax_data.get("季度税费", {}).items():
        q_end = f"{quarter[:4]}-{int(quarter[-1]) * 3:02d}"
        if q_end not in months or q_end in booked_months:
            continue
        stamp = _opt(values.get("印花税"))
        if stamp:
            b.add(DraftVoucher(
                month_end(q_end), f"计提{quarter[-2:]}印花税", "季度计提", "高",
                [b.line("借", P_SURTAX_EXPENSE, stamp), b.line("贷", TAX_PATHS["印花税"], stamp)], ["申报数据：印花税申报表"], [], order=ORDER_STAMP,
            ))
        cit = _opt(values.get("企业所得税"))
        if cit:
            b.add(DraftVoucher(
                month_end(q_end), f"计提{quarter[-2:]}企业所得税", "季度计提", "高",
                [b.line("借", "所得税费用", cit), b.line("贷", TAX_PATHS["企业所得税"], cit)], ["申报数据：企业所得税预缴申报表"], [], order=ORDER_CIT,
            ))

    if month_end_dates:
        move_to_month_end(b.vouchers)
    # 编号：已入账月份接在账套最大凭证号之后，避免与已有凭证撞号。
    vouchers = sorted(b.vouchers, key=lambda v: (v.voucher_date, v.order, v.event_date or v.voucher_date, v.summary))
    counters: dict[str, int] = defaultdict(int)
    for line in booked:
        digits = "".join(ch for ch in line.number if ch.isdigit())
        if digits:
            counters[line.month] = max(counters[line.month], int(digits))
    row_to_voucher: dict[str, DraftVoucher] = {}
    for voucher in vouchers:
        counters[voucher.month] += 1
        voucher.number = f"{counters[voucher.month]:03d}"
        for row_id in voucher.bank_rows:
            row_to_voucher[row_id] = voucher

    # 6. 银行对账：每笔流水 → 账套已有凭证 / 本次凭证；再列出账面有、对账单没有的银行分录。
    for row in analysis.rows:
        month = f"{row.booking_date:%Y-%m}"
        st_ref, ev_ref = row_refs[row.row_id]
        name = names[row.row_id]
        bank_text = _purpose(row, getattr(receipts.get(analysis.match.row_to_receipt.get(row.row_id, "")), "purpose", "")) or row.txn_type
        if row.row_id in booked_map:
            line = booked_map[row.row_id]
            number, summary = line.number, line.summary
            others = {abbr(n) for n in names.values() if n and abbr(n) != abbr(name) and len(abbr(n)) >= 2}
            wrong = name and abbr(name) not in summary and any(o in summary for o in others)
            note = f"{summary}（摘要写的对方与流水不符，流水对方是{abbr(name)}）" if wrong else summary
            recon.append(ReconRow(month, row.booking_date, row.direction, row.amount, name, bank_text, f"记-{number[-3:]}",
                                  "已入账", note, st_ref, ev_ref))
        elif row.row_id in row_to_voucher:
            voucher = row_to_voucher[row.row_id]
            status = "补记（账套漏记）" if month in booked_months else "本次凭证"
            recon.append(ReconRow(month, row.booking_date, row.direction, row.amount, name, bank_text, voucher.number,
                                  status, voucher.summary, st_ref, ev_ref))
        else:
            recon.append(ReconRow(month, row.booking_date, row.direction, row.amount, name, bank_text, "", "未生成凭证",
                                  "请人工处理", st_ref, ev_ref))
    for line in booked_left:
        amount = line.debit if line.debit != ZERO else line.credit
        recon.append(ReconRow(line.month, line.booked_date, "收入" if line.debit != ZERO else "支出", amount, "", "",
                              f"记-{line.number[-3:]}", "账有银无", f"账套有此银行分录，对账单找不到：{line.summary}"))
    recon.sort(key=lambda r: (r.month, r.row_date, r.status == "账有银无"))

    # 7. 月度核对：对账单收支合计 vs（账套已入账 + 本次凭证）的银行存款借贷合计。
    month_check = []
    for month in months:
        st_rows = [r for r in analysis.rows if f"{r.booking_date:%Y-%m}" == month]
        st = [s for s in data.statements if f"{s.period_start:%Y-%m}" == month]
        bank_in = money(sum((r.inflow for r in st_rows), ZERO))
        bank_out = money(sum((r.outflow for r in st_rows), ZERO))
        book_in = money(sum((line.debit for line in booked_bank if line.month == month), ZERO))
        book_out = money(sum((line.credit for line in booked_bank if line.month == month), ZERO))
        draft_in = draft_out = ZERO
        for voucher in vouchers:
            if voucher.month != month:
                continue
            for line in voucher.lines:
                if line.code in bank_codes or line.code.startswith("1002"):
                    if line.side == "借":
                        draft_in += line.amount
                    else:
                        draft_out += line.amount
        total_in, total_out = money(book_in + draft_in), money(book_out + draft_out)
        opening, closing = checks.account_balances(st)
        missing_account = st and set(accounts) - {s.account_no for s in st}
        if missing_account:
            # 某户整月缺单时，其他户的收支对平不能证明公司整体余额。
            opening = closing = None
        month_check.append({
            "月份": month,
            "对账单期初": opening, "对账单收入": bank_in, "对账单支出": bank_out,
            "对账单期末": closing,
            "账套已入账收入": book_in, "账套已入账支出": book_out, "本次凭证收入": money(draft_in), "本次凭证支出": money(draft_out),
            "收入差额": money(total_in - bank_in), "支出差额": money(total_out - bank_out),
            # 没有对账单的月份不能说“一致”：收支合计为 0 也可能只是对账单没放进来。
            "结论": "部分账户缺单" if missing_account else "缺对账单" if not st else (
                "一致" if total_in == bank_in and total_out == bank_out else "不一致"),
        })
    return DraftResult(vouchers, b.missing, vat_summary, recon, month_check, stock_rows, excluded)


def _surcharge_ratios(tax_data: dict) -> dict[str, Decimal]:
    """附加税费比例取最近一个已申报且有增值税的月份（可反映减半等优惠）；没有则用法定全额比例。"""
    for month in sorted(tax_data.get("月度增值税", {}), reverse=True):
        info = tax_data["月度增值税"][month]
        vat = _opt(info.get("应纳增值税"))
        if info.get("状态") == "已申报" and vat and all(_opt(info.get(t)) is not None for t in SURCHARGES):
            return {t: (_dec(info[t]) / vat).quantize(Decimal("0.0001")) for t in SURCHARGES}
    return dict(FULL_SURCHARGE_RATES)


# ---------------------------------------------------------------- 入口


@dataclass
class CompanyPaths:
    company: Path
    bank_dir: Path
    invoice_csv: Path
    ledger: Path
    aux: Path
    rules: Path
    template: Path
    reference_status: Path | None = None
    workspace: Any = None

    @classmethod
    def discover(cls, company: Path, bank_dir: Path | None = None) -> "CompanyPaths":
        vouchers = company / "凭证"
        if bank_dir is None:
            for name in ("各月度银行流水", "银行流水"):
                if (company / name).is_dir():
                    bank_dir = company / name
                    break
        if bank_dir is None:
            raise ValueError("公司资料夹中找不到银行流水目录，请用 --bank 指定")
        return cls(company, bank_dir, company / "成本发票明细.csv", vouchers / "科目表.json",
                   vouchers / "辅助核算档案.json", vouchers / "科目映射.json", vouchers / "导入" / "模板原件.xlsx")


def prepare(paths: CompanyPaths, out_dir: Path, month_from: str, month_to: str, habits: dict[str, dict],
            booked_paths: list[Path] | None = None, month_end_dates: bool = False, *,
            overrides: dict | None = None, read_only: bool = False):
    if not paths.ledger.exists():
        raise ValueError("缺少 凭证/科目表.json：请先从捷锐采集科目表")
    workspace = paths.workspace
    if workspace is None and not paths.invoice_csv.exists():
        raise ValueError("缺少 成本发票明细.csv")
    status_path = paths.reference_status or paths.invoice_csv.parent / STATUS_FILE
    item_catalog, catalog_revision = read_catalog(status_path)
    ledger = Ledger.load(paths.ledger)
    stock_setup = read_setup(paths.company, ledger)
    from invoice_hub.services.company_bank_layouts import company_profiles

    # The explicit company is the same profile boundary as the workspace reader;
    # never infer another company's account from the bank directory's parents.
    profiles = company_profiles(paths.company)
    if profiles and not paths.bank_dir.resolve().is_relative_to(paths.company.resolve()):
        raise ValueError("使用公司版式时，银行目录必须位于指定的公司资料夹内。")
    data = discover([paths.bank_dir], profiles=profiles)
    invoices = workspace.invoices if workspace else load_invoices(paths.invoice_csv)
    if workspace:
        workspace.check_bank(data, _months(month_from, month_to))
    elif not data.statements:
        raise ValueError("银行流水目录中没有可识别的对账单")
    options = BuildOptions(month_from, month_to, invoice_parties=(
        [(i.seller, i.buyer) for i in invoices] if workspace else parties_from_invoice_csv(paths.invoice_csv)))
    options.customers.update(i.buyer for i in invoices if i.role == "out")
    options.suppliers.update(i.seller for i in invoices if i.role == "in")
    analysis = analyze(data, options, load_directory(out_dir.parent / "银行流水整理" / "往来单位.json"))
    tax_path = out_dir / "申报数据.json"
    created = False
    if not tax_path.exists():
        if read_only:
            raise ValueError("申报资料已移除，请重新生成。")
        out_dir.mkdir(parents=True, exist_ok=True)
        tax_path.write_text(json.dumps(tax_template(data, analysis, _months(month_from, month_to)), ensure_ascii=False, indent=2), encoding="utf-8")
        created = True
    tax_data = load_tax_file(tax_path)
    from invoice_hub.bank.salary import confirmed_details
    from invoice_hub.services.company_salary import verify_sources
    booked = load_booked(booked_paths or [])
    verify_sources(paths.company, confirmed_details(tax_data), set(_months(month_from, month_to)) - {line.month for line in booked})
    period_overrides = load_period_overrides(out_dir) if overrides is None else overrides
    result = build_drafts(
        data=data, analysis=analysis, invoices=invoices, tax_data=tax_data,
        ledger=ledger, aux=load_aux_values(paths.aux), rules=load_mapping_rules(paths.rules),
        habits=habits, month_from=month_from, month_to=month_to,
        booked=booked, sources=SourceIndex(data, paths.company), month_end_dates=month_end_dates,
        period_overrides=period_overrides, stock_setup=stock_setup, item_catalog=item_catalog,
    )
    if read_catalog(status_path)[1] != catalog_revision:
        raise ValueError("品目表或来源目录在生成期间变化，请重新生成；未覆盖凭证审核表。")
    if workspace:
        workspace.attach(data, analysis, result, tax_data, paths, booked)
    elif any(v.original_number for v in result.vouchers):
        raise ValueError("红字凭证须在公司工作区生成和复核，以便导出时核对蓝票。")
    return data, analysis, result, tax_path, created
