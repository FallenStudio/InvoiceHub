"""对账单行与电子回单匹配。

优先按银行流水号 + 金额精确匹配（同一流水号可同时出现转账与手续费两行）；
没有流水号时退到 日期 + 金额 + 方向 且候选唯一。多候选不猜，交给人工确认。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .models import BankReceipt, StatementRow


@dataclass
class MatchResult:
    row_to_receipt: dict[str, str]
    method: dict[str, str]
    ambiguous_rows: list[str]
    unmatched_rows: list[str]
    unmatched_receipts: list[str]


def match_receipts(rows: list[StatementRow], receipts: list[BankReceipt]) -> MatchResult:
    available = {r.receipt_id: r for r in receipts}
    row_to_receipt: dict[str, str] = {}
    method: dict[str, str] = {}
    ambiguous: set[str] = set()

    # Both ends must be unique in the same snapshot. Consuming the first match
    # greedily would assign one voucher to an arbitrary same-day transaction.
    for exact in (True, False):
        candidates: dict[str, str] = {}
        counts: Counter[str] = Counter()
        groups: dict[tuple, list[BankReceipt]] = defaultdict(list)
        for receipt in available.values():
            groups[(receipt.amount, receipt.flow_key if exact else receipt.txn_date)].append(receipt)
        for row in rows:
            if row.row_id in row_to_receipt or row.row_id in ambiguous or (exact and not row.flow_no):
                continue
            hit = ""
            for receipt in groups[(row.amount, row.flow_no if exact else row.booking_date)]:
                if not exact and row.flow_no and receipt.flow_key:
                    continue
                if receipt.direction not in (row.direction, "未知") or (receipt.txn_date and receipt.txn_date != row.booking_date):
                    continue
                own = receipt.payee.account if row.inflow else receipt.payer.account
                # 不同账户的流水号可能相同。回单给出本方账号时，金额和流水号均不能覆盖账号冲突。
                if own and row.own_account and own != row.own_account:
                    continue
                if receipt.adapter == "transfer-v1":
                    if own != row.own_account or receipt.direction == "未知":
                        continue
                if not exact and receipt.direction == "未知":
                    continue
                # Keep only one id per row even for a large batch of identical amounts.
                if hit:
                    ambiguous.add(row.row_id)
                hit = receipt.receipt_id
                counts[hit] += 1
            if hit:
                candidates[row.row_id] = hit
        for rid, hit in candidates.items():
            if rid in ambiguous or counts[hit] != 1:
                ambiguous.add(rid)
                continue
            row_to_receipt[rid] = hit
            method[rid] = "流水号+金额" if exact else "日期+金额+方向"
        # Reserve ambiguous exact candidates too: a weaker match cannot take them.
        for receipt_id in counts:
            available.pop(receipt_id)

    unmatched_rows = [r.row_id for r in rows if r.row_id not in row_to_receipt and r.row_id not in ambiguous]
    unused = sorted({r.receipt_id for r in receipts} - set(row_to_receipt.values()))
    return MatchResult(row_to_receipt, method, [r.row_id for r in rows if r.row_id in ambiguous], unmatched_rows, unused)
