"""Rebuild voucher evidence from this company's local sources. Never open workbook URLs."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from invoice_hub.bank import vouchers as bank
from invoice_hub.projections.cost_analysis import (
    INPUT_TAX_NON_DEDUCTIBLE,
    INPUT_TAX_PENDING,
    TAXPAYER_SMALL_SCALE,
    input_tax_index,
    purchase_taxpayer_type,
)
from invoice_hub.services import company_month_review as monthly
from invoice_hub.services.company_deduction import (
    AMOUNT_COLUMNS,
    SELECTED,
    TOLERANCE,
    _sum,
)
from invoice_hub.services.company_ledger import (
    _families,
    _family_amounts,
    invoice_month,
    normalize_party,
)
from invoice_hub.services.company_projects import project_fields, remark_projects
from invoice_hub.services.company_settlement import statement_errors


def _digest(*args):
    return hashlib.sha256(json.dumps(args, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _invoices(rows, headers):
    # 同一文件中的相同行仍是两行。只有不同格式的整组明细相同，才可合并。
    copies = defaultdict(lambda: defaultdict(list))
    for row in rows:
        number = row["发票号码"].strip()
        if not number or not row.get("金额(除税)") or (not row.get("税金") and row.get("价税合计") != row["金额(除税)"]):
            raise ValueError("发票明细缺号码、金额或税金，请先核对。")
        copies[number][row["源文件"]].append(row)
    seen = set()
    for family in _families(headers).values():
        numbers = {r["invoice_number"] for r in family if r.get("invoice_number")}
        amounts, error = _family_amounts(family)
        if error or len(numbers) != 1:
            raise ValueError("存在未识别或票面金额冲突的发票，请先核对公司账簿。")
        number = numbers.pop()
        groups = copies.get(number)
        if not groups or number in seen:
            raise ValueError(f"发票 {number} 缺少可唯一对应的明细，请更新汇总。")
        seen.add(number)
        choices = []
        for group in groups.values():
            if len({(r["销售方"], r["购买方"], r["开票日期"]) for r in group}) != 1:
                raise ValueError(f"发票 {number} 的日期或购销方冲突。")
            choices.append(bank.invoices_from_rows(group)[0])
        inv = choices[0]
        if any((item.get("invoice_date") and invoice_month(item["invoice_date"]) != inv.issue_date.strftime("%Y-%m"))
               or (item.get("seller") and normalize_party(item["seller"]) != normalize_party(inv.seller))
               or (item.get("buyer") and normalize_party(item["buyer"]) != normalize_party(inv.buyer))
               for item in family):
            raise ValueError(f"发票 {number} 的开票月或购销方与明细不一致，请核对原票。")
        if (any((other.seller, other.buyer, other.issue_date, other.items) !=
                (inv.seller, inv.buyer, inv.issue_date, inv.items) for other in choices[1:])
                or any(abs(amounts[k] - n) > Decimal("0.01") for k, n in
                       (("pretax", inv.net), ("tax", inv.tax), ("total", inv.gross)))):
            raise ValueError(f"发票 {number} 的明细和票面不一致，请核对。")
        yield inv
    if seen != set(copies):
        raise ValueError("发票明细与公司账簿不一致，请更新汇总。")


def _deductions(views, company):
    folder = monthly._folder(company, "input_deduction_dir")
    selected = defaultdict(list)
    if folder["status"] == "present" and not folder.get("hidden"):
        data = views._deduction_reader.read(Path(folder["path"])).data
        if data is None or data.unrecognized:
            raise ValueError("进项抵扣清单无法完整识别，请先核对。")
        for sheet in data.lists:
            if sheet.taxpayer_name and normalize_party(sheet.taxpayer_name) != normalize_party(company["name"]):
                raise ValueError("勾选清单纳税人名称与公司不符。")
            if sheet.total_row and any(sheet.total_row[key] is not None
                                       and abs(_sum(sheet.rows, key) - sheet.total_row[key]) > TOLERANCE
                                       for key in AMOUNT_COLUMNS):
                raise ValueError("勾选清单明细与合计不符。")
            for row in sheet.rows:
                if row["status"] == SELECTED:
                    selected[row["invoice_number"]].append((sheet, row))
    return selected


def collect(views, company):
    from invoice_hub.services.company_views import directory_freshness

    root = views._company_root(company)
    review = monthly.read_review(root, company["id"])["review"]
    bank_id = monthly._identity(company, "bank_flow_dir")
    empty = {key.split("/")[1] for key, identity in review["empty"].items()
             if key.startswith("bank/") and identity == bank_id}
    pool = Sources(company["id"], company["name"], bank_id, empty)
    selected = _deductions(views, company)
    projects = views._projects.load(root)
    mapped = False
    for role, key, label in (("in", "cost_invoice_dir", "进项"), ("out", "issued_invoice_dir", "销项")):
        view, profile = views._directory(company, key)
        if view["status"] != "present" or view.get("hidden"):
            continue
        folder = Path(view["path"])
        fresh = directory_freshness(folder, profile)
        if fresh["state"] == "never_built" and fresh["complete"] and not fresh["source_file_count"]:
            continue
        if fresh["state"] != "fresh":
            raise ValueError(f"{label}资料已变更或读取不完整，请先更新数据再生成。")
        mapped = True
        inputs = views._projection_cost_inputs(company, profile, None)
        headers = views._projection_items(view, profile, None)
        rows = inputs["detail_rows"]
        remarks = remark_projects(rows)
        statuses = input_tax_index(inputs["check_rows"])
        binding = monthly._identity(company, key)
        for inv in _invoices(rows, headers):
            own, other = (inv.buyer, inv.seller) if role == "in" else (inv.seller, inv.buyer)
            if (normalize_party(own) != normalize_party(company["name"]) or not other
                    or normalize_party(other) == normalize_party(own)):
                raise ValueError(f"{label}发票 {inv.number} 的购销方与登记公司不符，请核对目录和公司名称。")
            inv.role, inv.binding = role, binding
            inv.project = project_fields(inv.number, remarks, projects["invoices"], projects.get("aliases"))["project"] or ""
            if role == "in" and inv.tax:
                taxpayer = purchase_taxpayer_type(inputs["tax_profile"], inv.issue_date.isoformat())
                status = statuses.get(inv.source_file, INPUT_TAX_PENDING)
                inv.include_tax = taxpayer == TAXPAYER_SMALL_SCALE or status == INPUT_TAX_NON_DEDUCTIBLE
                if not taxpayer or not company.get("taxpayer_periods") or status == INPUT_TAX_PENDING:
                    inv.tax_note = "请核对开票时的纳税人身份与票种，抵扣资格待确认"
                hits = selected.get(inv.number, [])
                if hits:
                    sheet, row = hits[0]
                    if (len(hits) != 1 or not sheet.period or sheet.period < inv.issue_date.strftime("%Y-%m")
                            or row["金额"] != inv.net or row["税额"] != inv.tax or row["有效抵扣税额"] != inv.tax
                            or (row["seller"] and normalize_party(row["seller"]) != normalize_party(inv.seller))):
                        raise ValueError(f"进项 {inv.number} 的勾选清单存在重复或冲突，请核对抵扣期、销方和税额。")
                    inv.selected_month, inv.deduction_file = sheet.period, Path(sheet.file).name
            pool.invoices.append(inv)
        if review["splits"]:
            side = "payable" if role == "in" else "receivable"
            result = views._compare_settlement(company, {}, {}, side=side, start="", end="")
            if result["stale_allocations"]:
                raise ValueError("已确认的收付款分摊与当前来源不符，请先核对。")
            for link in result["allocations"]:
                pool.links[link["record_ids"]["b"][0].removeprefix("flow:")].append(link)
    if not mapped and (root / "成本发票明细.csv").is_file():
        # 历史单份混合明细只在两个目录均无代际时兼容，不叠加到当前代际。
        for inv in bank.load_invoices(root / "成本发票明细.csv"):
            if normalize_party(inv.seller) == normalize_party(company["name"]):
                inv.role = "out"
            elif normalize_party(inv.buyer) == normalize_party(company["name"]):
                inv.role = "in"
            else:
                raise ValueError(f"混合明细发票 {inv.number} 与登记公司不符。")
            pool.invoices.append(inv)
    if len({i.number for i in pool.invoices}) != len(pool.invoices):
        raise ValueError("进销项存在同号发票，请先核对来源。")
    pool.invoices.sort(key=lambda i: (i.issue_date, i.number))
    return pool


def _ticket(inv):
    return {"kind": "进项发票" if inv.role == "in" else "销项发票", "number": inv.number,
            "date": inv.issue_date.isoformat(), "party": inv.seller if inv.role == "in" else inv.buyer,
            "file": Path(inv.source_file).name, "project": inv.project, "amount": str(inv.gross),
            "net": str(inv.net), "tax": str(inv.tax), "items": inv.items,
            "note": "税金计入成本" if inv.include_tax else inv.tax_note}


@dataclass
class Sources:
    cid: str
    company: str
    bank_id: str
    empty: set
    invoices: list = field(default_factory=list)
    links: dict = field(default_factory=lambda: defaultdict(list))
    evidence: dict = field(default_factory=dict)
    origins: dict = field(default_factory=dict)
    dependencies: dict = field(default_factory=dict)
    fee_history: dict = field(default_factory=dict)
    month_issues: dict[str, str] = field(default_factory=dict)
    month_checks: dict[str, dict] = field(default_factory=dict)
    excluded_invoices: list[dict] = field(default_factory=list)

    def match_legacy_fees(self, entries):
        # 旧版手续费每月只有一个来源。新增账户后按历史贷方编码找回原记录，不能让原户再导一次。
        previous = {entry.get("origin"): entry for entry in entries.values()}
        for proof, (legacy, code) in self.fee_history.items():
            entry = previous.get(legacy)
            if entry and self.origins[proof] not in previous:
                credits = {line["code"] for line in entry.get("snapshot", {}).get("lines", []) if line["credit"]}
                if not credits or code in credits:
                    self.origins[proof] = legacy

    def invoice_origins(self, number):
        # 记入期调整作用于整家公司，即使从别的月份发起，也要按与 attach 相同的业务身份查原导出。
        return {_digest(self.cid, order, [number]) for order in (bank.ORDER_PURCHASE, bank.ORDER_SALE)}

    def check_bank(self, data, months):
        errors = statement_errors(data)
        if errors:
            issue = errors[0]
            raise ValueError(f"银行来源自检失败，{issue.statement_id} {issue.message}。请核对重复、期间及余额。")
        if any(s.account_name and normalize_party(s.account_name) != normalize_party(self.company) for s in data.statements):
            raise ValueError("对账单户名与登记公司不符。")
        if not data.statements and not set(months) <= self.empty:
            raise ValueError("银行流水目录中没有可识别的对账单，请在月度核对中确认当月无发生。")
        if any(r.booking_date.strftime("%Y-%m") in self.empty for s in data.statements for r in s.rows):
            raise ValueError("已确认无发生的月份出现流水，请在月度核对中撤回确认。")

    def attach(self, data, analysis, result, tax, paths, booked):
        self.excluded_invoices = result.excluded_invoices
        invoices = {i.number: i for i in self.invoices}
        rows = {r.row_id: r for r in analysis.rows}
        statements = {s.statement_id: s for s in data.statements}
        multiple_accounts = len({s.account_no for s in data.statements}) > 1
        monthly_numbers = defaultdict(list)
        for v in result.vouchers:
            if v.order in (bank.ORDER_PURCHASE, bank.ORDER_SALE, bank.ORDER_DEDUCT):
                monthly_numbers[v.month].extend(v.invoice_numbers)
        # 跨月表允许先核对已有资料。缺单月份不得借用相邻月的对账单或无发生确认通过审核。
        for check in result.month_check:
            month = check["月份"]
            if check["结论"] == "部分账户缺单":
                self.month_issues[month] = f"{month} 部分账户缺银行对账单，请补齐各账户资料。"
                continue
            if check["结论"] == "缺对账单":
                if month not in self.empty:
                    self.month_issues[month] = f"{month} 缺银行对账单，请补齐资料或在月度核对中确认无发生。"
                    continue
                check["结论"] = "已确认无发生"
            if check["收入差额"] or check["支出差额"]:
                check["结论"] = "不一致"
                self.month_issues[month] = f"{month} 银行收支与账面及草稿合计不符，请查看月度核对和银行对账。"
        # 结账前核查读取本次重建的完整结果。工作簿展示页有行数上限，零凭证月份也可能缺单。
        for check in result.month_check:
            month = check["月份"]
            self.month_checks[month] = {
                "bank": self.month_issues.get(month, ""),
                "vat": str(result.vat_summary.get(month, {}).get("申报与发票差异", 0)),
                "stock": [], "unmatched": [],
            }
        for row in result.stock:
            if row.note and row.month in self.month_checks:
                self.month_checks[row.month]["stock"].append(f"{row.name} · {row.note}")
        for row in result.recon:
            if row.status in ("未生成凭证", "账有银无") and row.month in self.month_checks:
                self.month_checks[row.month]["unmatched"].append(
                    f"{row.row_date} {row.direction} {row.amount} 元 · {row.party} {row.status} {row.note}".strip())
        seen_origins = set()
        for v in result.vouchers:
            docs, versions = [], []
            if v.order in (bank.ORDER_VAT, bank.ORDER_SURTAX):
                v.invoice_numbers = monthly_numbers[v.month]
            # 原蓝票只用作冲销依据，不能改变红票自身的业务身份或重复计入税额。
            numbers = [*v.invoice_numbers, v.original_number] if v.original_number else v.invoice_numbers
            for number in dict.fromkeys(numbers):
                inv = invoices[number]
                docs.append(_ticket(inv))
                versions.append(inv.binding)
                if inv.selected_month:
                    docs.append({"kind": "用途确认清单", "number": number, "date": inv.selected_month,
                                 "amount": str(inv.tax), "file": inv.deduction_file, "note": "已勾选，申报状态另核"})
            for line in v.readback:
                docs.append({"kind": "序时账", "number": line.number, "date": str(line.booked_date),
                             "amount": str(line.debit), "note": f"{line.code} 待认证进项 · {line.summary}"})
            transactions = []
            for key in v.bank_rows:
                row = rows[key]
                st = statements[row.statement_id]
                versions.extend([self.bank_id, st.source_sha256])
                transactions.append((st.account_no, str(row.booking_date), row.flow_no or (st.statement_id, row.seq)))
                links = self.links.get(key, [])
                left = row.amount - sum((Decimal(link["amount"]) for link in links), Decimal(0))
                docs.append({"kind": "银行流水", "number": key, "date": row.booking_date.isoformat(),
                             "amount": str(row.amount), "party": analysis.counterparties[key][0],
                             "file": st.source_file, "page": row.page, "direction": row.direction,
                             "note": (f"本方尾号 {st.account_no[-4:]} · " if multiple_accounts else "") +
                                     f"{row.details or row.txn_type} · 余额 {row.balance}" +
                                     (f" · 未分摊 {left:.2f}" if links else "")})
                receipt = analysis.receipts.get(analysis.match.row_to_receipt.get(key))
                if receipt:
                    versions.append(receipt.source_sha256)
                    docs.append({"kind": "银行回单", "number": receipt.receipt_id,
                                 "date": str(receipt.txn_date or ""), "file": receipt.source_file,
                                 "page": receipt.page, "note": receipt.purpose or receipt.title,
                                 "amount": str(receipt.amount) if receipt.amount is not None else ""})
                for link in links:
                    docs.append({**_ticket(invoices[link["number"]]), "note": f"本笔已确认分摊 {link['amount']} 元"})
                if receipt and receipt.tax_lines:
                    for tax_line in receipt.tax_lines:
                        docs.append({"kind": "缴款明细", "number": receipt.receipt_id, "date": tax_line.period,
                                     "amount": str(tax_line.amount), "note": tax_line.tax_name})
            if v.order == bank.ORDER_COST:
                for r in result.stock:
                    if r.month == v.month and (r.out_qty or r.adj_qty):
                        docs.append({"kind": "库存核对", "number": r.code, "date": v.month, "amount": str(r.cost),
                                     "party": r.name, "note": f"期初 {r.open_qty}{r.unit} / {r.open_amt} 元 · 购入 {r.in_qty}{r.unit} / "
                                     f"{r.in_amt} 元 · 出库 {r.out_qty}{r.unit} · 加权单价 {r.price or '待核对'}"})
            if v.order >= bank.ORDER_SOCIAL:
                if v.order == bank.ORDER_SOCIAL:
                    section = "工资明细" if v.source == "工资计提" else "社保明细"
                    period = v.month
                elif v.order >= bank.ORDER_STAMP:
                    section, period = "季度税费", f"{v.month[:4]}-Q{int(v.month[-2:]) // 3}"
                else:
                    section, period = "月度增值税", v.month
                # 工资人员行仅参与校验，页面只收到已确认汇总与制单依据。
                versions.append(_digest(tax.get(section, {}).get(period)))
                docs.insert(0, {"kind": section, "date": period, "note": "；".join(v.basis),
                                "amount": str(sum(line.amount for line in v.lines if line.side == "借"))})
            # 分录号、行位置和人工摘要不参与证据身份。原始资料、金额和数量变化需要重审。
            shape = [(line.side, line.code, str(line.amount), str(line.qty), line.unit) for line in v.lines]
            v.proof = _digest(self.cid, v.source, v.month, v.order, versions, docs, shape, v.basis, v.todo)
            if v.proof in self.evidence:
                raise ValueError("凭证来源无法唯一定位，请核对重复记录。")
            self.evidence[v.proof] = (v, docs)
            # 同票改期、改金额后仍是原业务。月度汇总只允许同类每月一次。
            if v.order in (bank.ORDER_PURCHASE, bank.ORDER_SALE):
                key = v.invoice_numbers
            elif v.order == bank.ORDER_BANK:
                key = transactions
            elif v.order == bank.ORDER_FEE:
                key = (v.month, v.source, transactions[0][0])
                self.fee_history[v.proof] = (_digest(self.cid, v.order, (v.month, v.source)), v.lines[-1].code)
            elif v.source == "销售退回成本":
                key = (v.source, v.invoice_numbers, v.lines[0].code)
            else:
                key = (v.month, v.source)
            origin = _digest(self.cid, v.order, key)
            if origin in seen_origins:
                raise ValueError(f"{v.month} 记-{v.number} 与其他凭证来源重复，请核对原始资料。")
            seen_origins.add(origin)
            self.origins[v.proof] = origin

        by_number = {v.invoice_numbers[0]: v.proof for v in result.vouchers if v.order in (bank.ORDER_PURCHASE, bank.ORDER_SALE)}
        sales_costs = {v.month: v.proof for v in result.vouchers if v.order == bank.ORDER_COST and v.source == "月末结转"}
        for v in result.vouchers:
            if v.original_number:
                self.dependencies[v.proof] = [by_number[v.original_number]]
            elif v.source == "销售退回成本":
                self.dependencies[v.proof] = [by_number[n] for n in v.invoice_numbers]
                prior = self.evidence[by_number[v.invoice_numbers[1]]][0]
                self.dependencies[v.proof].append(sales_costs[prior.month])
                # 跨月销退与对应成本必须同时具备写出条件，不能只导收入冲销或只退库存。
                self.dependencies[by_number[v.invoice_numbers[0]]].append(v.proof)
            elif v.order == bank.ORDER_DEDUCT:
                self.dependencies[v.proof] = [by_number[n] for n in v.invoice_numbers if n in by_number]

    def errors(self, voucher):
        found = self.evidence.get(voucher.proof)
        if not found:
            return ["来源已变化或无法定位，请重新生成并审核。"]
        expected, _ = found
        if voucher.source != expected.source or voucher.month != expected.month:
            return ["来源或记入期不一致，请通过原票改记入期并重新生成。"]
        if (expected.original_number or expected.source == "销售退回成本" or expected.order == bank.ORDER_DEDUCT
                or any(doc["kind"] == "缴款明细" for doc in found[1])):
            for line in expected.lines:
                key = "debit" if line.side == "借" else "credit"
                if line.code and not any(row["code"] == line.code and row[key] == line.amount for row in voucher.lines):
                    return ["冲销、抵扣或缴款分录的科目和金额与来源不符，请核对原始凭证。"]
        for side, key in (("借", "debit"), ("贷", "credit")):
            total = sum(line.amount for line in expected.lines if line.side == side)
            if sum(line[key] or 0 for line in voucher.lines) != total:
                return [f"{side}方与来源金额不符，应为 {total:,.2f} 元。"]
            if expected.order in (bank.ORDER_PURCHASE, bank.ORDER_SALE, bank.ORDER_COST):
                # 价税互挪或等额换量不能靠借贷合计识别。仍允许改摘要、补科目与辅助项。
                def shape(amount, qty, unit):
                    return (amount, str(qty.normalize()) if qty is not None else "", unit or "")
                planned = sorted(shape(line.amount, line.qty, line.unit) for line in expected.lines if line.side == side)
                actual = sorted(shape(line[key], line["qty"], line["unit"]) for line in voucher.lines if line[key])
                if planned != actual:
                    return [f"{side}方分项金额、数量或单位与来源不符，请核对原始资料。"]
            if expected.bank_rows:
                codes = {line.code for line in expected.lines if line.name.startswith("银行存款") or line.code.startswith("1002")}
                for code in codes:
                    source = sum(line.amount for line in expected.lines if line.side == side and line.code == code)
                    if sum(line[key] or 0 for line in voucher.lines if line["code"] == code) != source:
                        return ["银行存款金额或借贷方向与原流水不符。"]
        return []
