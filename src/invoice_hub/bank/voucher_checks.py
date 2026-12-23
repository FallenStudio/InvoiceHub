"""凭证生成前核对公司内的账户、票据和缴款依据。"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from .models import money


def unique_fields(pairs):
    # 默认 JSON 解码会把重复的账号或红票号悄悄替换成最后一项。
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("申报数据.json 中有重复字段，请核对账号、发票号及月份。")
    return fields


def mapping(data, key):
    values = data.get(key, {})
    if not isinstance(values, dict) or any(
        not k or k != k.strip() or not isinstance(v, str) or not v or v != v.strip()
        for k, v in values.items()
    ):
        raise ValueError(f"申报数据.json 的{key}须为非空字符串间的对应表，请保留前导零。")
    return values


def bank_accounts(statements, ledger, settings):
    if any(s.currency.upper() not in {"人民币(CNY)", "人民币", "人民币元", "CNY", "RMB"} for s in statements):
        raise ValueError("凭证草稿只支持人民币账户，不合并其他币种。")
    accounts = {s.account_no for s in statements}
    configured = mapping(settings, "银行科目")
    if len(accounts) <= 1 and not configured:
        return {}
    parent = ledger.find_node("银行存款")
    if (not parent or not accounts <= configured.keys() or len(set(configured.values())) != len(configured)
            or any(not ledger.is_usable(c) or not c.startswith(parent) or c == parent for c in configured.values())):
        raise ValueError("请在做账草稿/申报数据.json 的“银行科目”中，将各完整账号分别对应到不同的可用银行存款末级编码。")
    return {account: configured[account] for account in accounts}


def internal_transfers(analysis, accounts, booked):
    """同日同额只能缩小范围。双方均明确列出对方完整账号，才可合成一张。"""
    if len(accounts) < 2:
        return {}
    groups = defaultdict(list)
    for row in analysis.rows:
        receipt = analysis.receipts.get(analysis.match.row_to_receipt.get(row.row_id))
        peer = row.counterparty.account
        if receipt:
            other = receipt.payer if row.inflow else receipt.payee
            if peer and other.account and peer != other.account and (peer in accounts or other.account in accounts):
                raise ValueError("内部转账回单与流水的对方账号不一致。")
            peer = other.account or peer
        if peer in accounts and peer != row.own_account:
            sender, receiver = (peer, row.own_account) if row.inflow else (row.own_account, peer)
            groups[row.booking_date, sender, receiver, row.amount].append(row)
    pairs = {}
    for rows in groups.values():
        if len(rows) != 2 or bool(rows[0].inflow) == bool(rows[1].inflow):
            raise ValueError("内部转账缺少唯一的收付双方流水，请核对日期、金额和对方账号。")
        first, second = rows
        a, b = booked.get(first.row_id), booked.get(second.row_id)
        if bool(a) != bool(b) or (a and a.number != b.number):
            raise ValueError("内部转账两端的序时账凭证不一致，请先核对。")
        pairs[first.row_id], pairs[second.row_id] = second, first
    return pairs


def account_balances(statements):
    if not statements:
        return None, None
    groups = defaultdict(list)
    for s in sorted(statements, key=lambda item: item.period_start):
        groups[s.account_no].append(s)
    first = [group[0].opening for group in groups.values()]
    last = [group[-1].closing for group in groups.values()]
    return sum(first), sum(last) if None not in last else None


def tax_details(row, receipt):
    lines = receipt.tax_lines
    if not row.outflow or sum(line.amount for line in lines) != row.outflow:
        raise ValueError(f"{row.row_id} 缴款方向或税费明细合计与流水不符，请核对回单。")
    result = []
    for line in lines:
        try:
            start, end = (date.fromisoformat(s.replace("/", "-")) for s in (line.period[:10], line.period[11:]))
        except ValueError as exc:
            raise ValueError(f"{row.row_id} 税费明细所属期无法识别。") from exc
        if start > end or line.amount <= 0 or line.amount != money(line.amount):
            raise ValueError(f"{row.row_id} 税费明细金额或所属期无效，请核对退税、冲回及缴款原件。")
        result.append(f"{line.tax_name} {line.period} {line.amount:.2f} 元")
    return result


def credit_links(invoices, candidates, periods, settings, role):
    """退货使用显式蓝票关系，按原票、品名、规格、单位累计校验数量及价税。"""
    index = {inv.number: inv for inv in invoices}
    links = mapping(settings, "红字原票")
    result = {}
    totals = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0)])
    for inv in candidates:
        if inv.gross >= 0 and inv.net >= 0 and inv.tax >= 0:
            if inv.number in links:
                raise ValueError(f"红字原票登记的 {inv.number} 并非负数发票。")
            continue
        blue = index.get(links.get(inv.number))
        if not blue or blue.gross <= 0 or blue.number not in periods:
            raise ValueError(f"红字发票 {inv.number} 请在做账草稿/申报数据.json 的“红字原票”中登记原蓝票号，并将两票纳入同一审核表。")
        if (blue.issue_date > inv.issue_date or periods[blue.number] > periods[inv.number]
                or role(blue) != role(inv) or (blue.buyer, blue.seller) != (inv.buyer, inv.seller)
                or inv.selected_month or inv.number in settings.get("已抵扣进项发票", {})):
            raise ValueError(f"红字发票 {inv.number} 与原蓝票的日期、购销方或抵扣记录冲突。")
        result[inv.number] = blue
    if not result:
        return result

    # 读取同一蓝票的全部已登记冲销，防止分批、跨月生成绕过累计上限。
    originals = {blue.number for blue in result.values()}
    for number in sorted(originals):
        blue = index[number]
        for item in blue.items:
            key = (number, item["item"], item["spec"], item["unit"])
            if not item["item"] or item["net"] <= 0 or item["tax"] < 0 or (item["qty"] or 0) < 0:
                raise ValueError(f"原蓝票 {number} 有混合或不完整明细，须人工核对。")
            for i, field in enumerate(("net", "tax", "qty")):
                totals[key][i] += item[field] or 0
    for number, original in sorted(links.items()):
        if original not in originals:
            continue
        red = index.get(number)
        if not red or (red.seller, red.buyer) != (index[original].seller, index[original].buyer):
            raise ValueError(f"红字发票 {number} 缺少原始资料，无法核对累计冲销。")
        for item in red.items:
            key = (original, item["item"], item["spec"], item["unit"])
            left = totals[key]
            if item["net"] >= 0 or item["tax"] > 0 or (item["qty"] or 0) > 0 or bool(item["qty"]) != bool(left[2]):
                raise ValueError(f"红字发票 {number} 的项目、单位或数量与蓝票不符或超出余额。")
            if left[0] and abs(item["tax"] - money(left[1] * item["net"] / left[0])) > Decimal("0.01"):
                raise ValueError(f"红字发票 {number} 与蓝票税额比例不符。")
            for i, field in enumerate(("net", "tax", "qty")):
                left[i] += item[field] or 0
            if min(left) < 0 or (not left[0] and any(left)) or (item["qty"] and not left[2] and left[0]):
                raise ValueError(f"红字发票 {number} 累计冲销超出原蓝票余额或未能同时冲清价税和数量。")
    return result
