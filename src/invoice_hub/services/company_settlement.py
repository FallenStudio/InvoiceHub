"""Counterparty settlement check (WS-07 step 4, 往来核对): invoices ⇄ bank statement flows.

Two sides share one algorithm: cost invoices against payments (应付, outflows) and issued invoices
against receipts (应收, inflows). Invoices are the folder's last projection, one per family, and
only enter when their amounts are recognised and consistent (the ledger rule). Flows are the
statement rows of the company's 银行流水 folder, read like the ledger's bank section.

A flow belongs to a counterparty only when its statement name identifies exactly one invoice
party: equal after normalisation, or a truncated prefix of at least four characters (the 备注
column cuts long names). Matching is deterministic and never guesses:

1. one flow = one invoice of that party with the same 价税合计 (several equal invoices: the
   earliest-dated one, first in first out);
2. one flow = a unique set of two or three unmatched invoices whose totals add up exactly; more
   than one such set is ambiguous and stays unmatched;
0. a red-letter invoice first cancels one blue invoice of the same party for the opposite amount;
3. explicit reviewed amounts are reserved after red offsets and before automatic passes.
   Neither a partial remainder nor unresolved prepayments are guessed; flows of no invoice party are 非发票流水 (fees, taxes, wages, loans).

Balances are per party: opening (everything before ``start``) + invoices − settled = closing.
Opening is zero before the first invoice or flow (no ledger read-back yet), and is labelled so.
"""

from __future__ import annotations

import calendar
import hashlib
import itertools
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from invoice_hub.bank.checks import (
    check_continuity,
    check_statement,
    find_duplicate_rows,
)
from invoice_hub.bank.workpaper import WorkpaperInput
from invoice_hub.services.company_ledger import (
    _families,
    _family_amounts,
    _money,
    _single,
    invoice_month,
    normalize_party,
)

SIDES = {
    "payable": {"label": "应付", "party_field": "seller", "flow": "outflow", "reverse": "inflow", "verb": "付款"},
    "receivable": {"label": "应收", "party_field": "buyer", "flow": "inflow", "reverse": "outflow", "verb": "收款"},
}
MIN_PREFIX = 4
MAX_COMBINATION_POOL = 40
ZERO = Decimal("0")


def _party_index(names: dict[str, str]):
    """Normalised statement name -> (invoice party key | None, reason)."""
    def resolve(raw: str) -> tuple[str | None, str]:
        key = normalize_party(raw)
        if not key:
            return None, "no_name"
        if key in names:
            return key, "exact"
        if len(key) >= MIN_PREFIX:
            hits = [party for party in names if party.startswith(key) or key.startswith(party)]
            if len(hits) == 1:
                return hits[0], "prefix"
            if len(hits) > 1:
                return None, "ambiguous_name"
        return None, "no_party"
    return resolve


def evidence_key(*values) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


def _issue_day(text: str) -> str:
    match = re.match(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})(?!\d)", text)
    if match:
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            pass
    return ""


def _reserve_manual(invoices, flows, splits, side, end, baseline):
    """Reserve reviewed pairs before exact matching; never allocate a residual automatically."""
    eligible = [item for items in invoices.values() for item in items if item["invoice_number"] and item["day"]]
    tickets = {item["key"]: item for item in eligible}
    counts = Counter(item["key"] for item in flows)
    payments = {item["key"]: item for item in flows if item["amount"] > ZERO and counts[item["key"]] == 1}
    used: dict[str, Decimal] = defaultdict(Decimal)
    links, stale = [], []
    for key, split in splits.items():
        if split["side"] != side or (end and split["date"][:7] > end) or (baseline and split["date"][:7] < baseline):
            continue
        flow = payments.get(key)
        parts = {k: Decimal(v) for k, v in split["lines"].items()}
        amount = sum(parts.values(), ZERO)
        if (not flow or flow["date"] != split["date"] or amount > flow["amount"]
                or any(k not in tickets or tickets[k]["party_key"] != flow["party_key"]
                       or tickets[k]["day"] > flow["date"] or used[k] + part > tickets[k]["total"]
                       for k, part in parts.items())):
            stale.append({"key": key, "date": split["date"], "amount": _money(amount)})
            continue
        used[key] = amount
        for ticket, part in parts.items():
            used[ticket] += part
            invoice = tickets[ticket]
            links.append({"flow": key, "invoice": ticket, "number": invoice["invoice_number"],
                          "date": flow["date"], "invoice_date": invoice["day"], "party": invoice["party"], "amount": _money(part),
                          "record_ids": {"a": ["inv:" + invoice["family_key"]], "b": ["flow:" + flow["row_id"]]}})
    return used, links, stale, payments, tickets


def statement_errors(bank):
    errors = [issue for issue in bank.issues if issue.level == "错误"]
    errors.extend(issue for st in bank.statements for issue in check_statement(st) if issue.level == "错误")
    errors.extend(issue for issue in check_continuity(bank.statements) if issue.level == "错误" or issue.code == "PERIOD_OVERLAP")
    errors.extend(find_duplicate_rows([row for st in bank.statements for row in st.rows]))
    return errors


def build_settlement_check(invoice_items: list[dict], bank: WorkpaperInput, *, side: str,
                           own_names: set[str] | None = None, start: str = "", end: str = "", opening: dict | None = None,
                           splits: dict | None = None, binding: str = "", suspend: bool = False) -> dict:
    if side not in SIDES:
        raise ValueError("side 只能是 payable 或 receivable")
    spec = SIDES[side]
    opening = opening or {"state": "missing", "month": "", "parties": [], "message": "未提供往来期初。"}
    use_opening = opening["state"] == "ok" and not (start and start < opening["month"]) and not (end and end < opening["month"])
    baseline = opening["month"] if use_opening else ""
    initial = {normalize_party(row["name"]): row for row in opening["parties"] if row["side"] == side} if use_opening else {}
    own_field = "buyer" if side == "payable" else "seller"
    # Transfers between the company's own accounts are not settlements of any invoice.
    own = {normalize_party(name) for name in (own_names or set()) if name}
    own |= {normalize_party(item.get(own_field)) for item in invoice_items if item.get(own_field)}
    own |= {normalize_party(statement.account_name) for statement in bank.statements if statement.account_name}
    own.discard("")

    def before_end(month: str | None) -> bool:
        return month is not None and not (end and month > end) and not (baseline and month < baseline)

    def in_range(month: str | None) -> bool:
        return before_end(month) and not (start and month < start)

    # --- invoices: one per family, amounts must be recognised (same rule as the ledger) ---
    invoices: list[dict] = []
    excluded: list[dict] = []
    party_names: dict[str, str] = {key: row["name"] for key, row in initial.items()}
    for family_key, family in _families(invoice_items).items():
        amounts, reason = _family_amounts(family)
        month, _ = _single({value for item in family if (value := invoice_month(item.get("invoice_date")))})
        name = next((str(item.get(spec["party_field"]) or "").strip() for item in family if item.get(spec["party_field"])), "")
        number = next((str(item.get("invoice_number") or "") for item in family if item.get("invoice_number")), "")
        record = {"family_key": family_key, "invoice_number": number, "party": name, "month": month,
                  "invoice_date": next((str(item.get("invoice_date") or "") for item in family if item.get("invoice_date")), ""),
                  "source_files": sorted({str(item.get("source_file") or "") for item in family})}
        if reason or month is None or not name:
            excluded.append({**record, "reason": reason or ("no_date" if month is None else "no_party")})
            continue
        if not before_end(month):
            continue
        party = normalize_party(name)
        party_names.setdefault(party, name)
        day = _issue_day(record["invoice_date"])
        if len({normalize_party(row.get(spec["party_field"])) for row in family}) != 1 or len({
            _issue_day(str(row.get("invoice_date") or "")) for row in family
        }) != 1:
            day = ""
        invoices.append({**record, "party_key": party, "total": amounts["total"], "day": day,
                         "key": evidence_key("invoice", side, binding, record, amounts,
                                             sorted({normalize_party(row.get(own_field)) for row in family}))})
    invoices.sort(key=lambda item: (item["invoice_date"], item["invoice_number"]))

    # --- flows: statement rows up to end, both directions kept for the balance ---
    resolve = _party_index(party_names)
    flows: list[dict] = []
    non_invoice: list[dict] = []
    ambiguous: list[dict] = []
    for statement in bank.statements:
        for position, row in enumerate(statement.rows):
            month = f"{row.booking_date:%Y-%m}"
            if not before_end(month):
                continue
            amount = getattr(row, spec["flow"]) - getattr(row, spec["reverse"])
            flow = {"row_id": row.row_id, "date": row.booking_date.isoformat(), "month": month,
                    "counterparty": row.counterparty.name, "details": row.details, "amount": amount,
                    "primary": bool(getattr(row, spec["flow"])), "file": statement.source_file}
            party, how = resolve(row.counterparty.name)
            if normalize_party(row.counterparty.name) in own:
                how, party = "own_account", None
            if party is None:
                target = ambiguous if how == "ambiguous_name" else non_invoice
                target.append({**flow, "reason": how})
                continue
            # Display row_id is renumbered when a statement is added. Bind to the original
            # bytes, position and interpreted facts instead, so a new row cannot inherit money.
            key = evidence_key("flow", side, binding, statement.source_sha256, statement.account_no, position,
                               flow["date"], party, amount, row.details, row.counterparty.name)
            flows.append({**flow, "party_key": party, "name_match": how, "key": key})
    flows.sort(key=lambda item: (item["date"], item["row_id"]))

    # --- deterministic matching on primary-direction flows ---
    open_invoices: dict[str, list[dict]] = defaultdict(list)
    red_open: list[dict] = []
    for invoice in invoices:
        (open_invoices[invoice["party_key"]] if invoice["total"] > 0 else red_open).append(invoice)
    # Pass 0: a red-letter invoice cancels one blue invoice of the same party for exactly the
    # opposite amount (earliest first); otherwise the blue one would read as unpaid at balance 0.
    offsets: list[dict] = []
    red_unmatched: list[dict] = []
    for red in red_open:
        same = [item for item in open_invoices[red["party_key"]] if item["total"] == -red["total"]]
        if same:
            open_invoices[red["party_key"]].remove(same[0])
            offsets.append({"red": red, "blue": same[0]})
        else:
            red_unmatched.append(red)
    matches: list[dict] = []
    matched_flow_ids: set[str] = set()

    used, links, stale, payments, tickets = _reserve_manual(
        open_invoices, [] if suspend else flows, splits or {}, side, end, baseline)
    # A changed source may still have the same amount. Never let an automatic
    # pairing silently replace the explicit split pending review in this direction.
    automatic = [] if stale or suspend else flows
    for party, pool in open_invoices.items():
        open_invoices[party] = [i for i in pool if used.get(i["key"]) != i["total"]]
    matched_flow_ids.update(f["row_id"] for f in flows if f.get("key") in used and used[f["key"]] == f["amount"])

    def issued_before(invoice, flow):
        return bool(invoice["day"] and invoice["day"] <= flow["date"] and invoice["key"] not in used)

    def take(party: str, chosen: list[dict]) -> None:
        for invoice in chosen:
            open_invoices[party].remove(invoice)

    for flow in automatic:  # pass 1: one flow = one invoice
        if flow["key"] in used or not flow["primary"] or flow["amount"] <= 0:
            continue
        # A prepayment cannot be represented as settlement of a future invoice.
        # Keep it in the party balance without inventing an invoice-level association.
        same = [item for item in open_invoices[flow["party_key"]] if item["total"] == flow["amount"] and issued_before(item, flow)]
        if same:
            take(flow["party_key"], [same[0]])
            matched_flow_ids.add(flow["row_id"])
            matches.append({"kind": "one_to_one", "flow": flow, "invoices": [same[0]],
                            "basis": "同额多张，按开票先后" if len(same) > 1 else "金额一致"})
    for flow in automatic:  # pass 2: one flow = a unique set of 2–3 invoices
        if flow["key"] in used or flow["row_id"] in matched_flow_ids or not flow["primary"] or flow["amount"] <= 0:
            continue
        pool = [item for item in open_invoices[flow["party_key"]] if issued_before(item, flow)][:MAX_COMBINATION_POOL]
        found = [combo for size in (2, 3) for combo in itertools.combinations(pool, size)
                 if sum((item["total"] for item in combo), ZERO) == flow["amount"]]
        if len(found) == 1:
            take(flow["party_key"], list(found[0]))
            matched_flow_ids.add(flow["row_id"])
            matches.append({"kind": "combination", "flow": flow, "invoices": list(found[0]), "basis": f"{len(found[0])} 张合计一致"})
        elif len(found) > 1:
            flow["combination_candidates"] = len(found)

    # --- per party balances: opening before start, movement in range ---
    parties: dict[str, dict] = {}
    for key, name in party_names.items():
        parties[key] = {"name": name, "opening": Decimal(initial[key]["balance"]) if key in initial else ZERO, "invoiced": ZERO, "settled": ZERO,
                        "invoice_count": 0, "flow_count": 0, "unpaid": [], "unallocated": []}
    for invoice in invoices:
        party = parties[invoice["party_key"]]
        if in_range(invoice["month"]):
            party["invoiced"] += invoice["total"]
            party["invoice_count"] += 1
        else:
            party["opening"] += invoice["total"]
    for flow in flows:
        party = parties[flow["party_key"]]
        if in_range(flow["month"]):
            party["settled"] += flow["amount"]
            party["flow_count"] += 1
            if flow["row_id"] not in matched_flow_ids:
                party["unallocated"].append(flow)
        else:
            party["opening"] -= flow["amount"]
    for key, items in open_invoices.items():
        parties[key]["unpaid"] = [item for item in items if in_range(item["month"])]

    def public_flow(flow: dict) -> dict:
        result = {key: (_money(value) if isinstance(value, Decimal) else value) for key, value in flow.items() if key != "key"}
        if flow.get("key") in used:
            result["remaining"] = _money(flow["amount"] - used[flow["key"]])
        return result

    def public_invoice(invoice: dict) -> dict:
        return {"invoice_number": invoice["invoice_number"], "invoice_date": invoice["invoice_date"],
                **({"remaining": _money(invoice["total"] - used[invoice["key"]])} if invoice["key"] in used else {}),
                "total": _money(invoice["total"]), "source_files": invoice["source_files"]}

    # Side-by-side source lists (WS-04): a = the invoice folder, b = the statements; ids tie categories to rows.
    def invoice_id(invoice: dict) -> str:
        return f"inv:{invoice['family_key']}"

    def flow_id(flow: dict) -> str:
        return f"flow:{flow['row_id']}"

    party_rows = []
    for key in sorted(parties, key=lambda item: parties[item]["name"]):
        party = parties[key]
        closing = party["opening"] + party["invoiced"] - party["settled"]
        # A party nets to zero after a red-letter offset but still had invoices: keep it listed.
        if not (party["opening"] or party["invoice_count"] or party["flow_count"]):
            continue
        party_rows.append({
            "name": party["name"], "opening": _money(party["opening"]), "invoiced": _money(party["invoiced"]),
            "settled": _money(party["settled"]), "closing": _money(closing),
            "invoice_count": party["invoice_count"], "flow_count": party["flow_count"],
            "unpaid": [public_invoice(item) for item in party["unpaid"]],
            "unallocated": [public_flow(item) for item in party["unallocated"]],
            "record_ids": {"a": [invoice_id(item) for item in invoices if item["party_key"] == key and in_range(item["month"])],
                           "b": [flow_id(item) for item in flows if item["party_key"] == key and in_range(item["month"])]},
            "steps": [f"期初 {_money(party['opening'])}（{'显式期初 + ' if use_opening else ''}{start or '最早'} 之前的发票 − {spec['verb']}）",
                      f"期初 {_money(party['opening'])} + 本期发票 {_money(party['invoiced'])}（{party['invoice_count']} 张）"
                      f" − 本期{spec['verb']} {_money(party['settled'])}（{party['flow_count']} 笔）= 期末 {_money(closing)}"],
        })

    in_range_flows = [flow for flow in flows if in_range(flow["month"])]
    in_range_matches = [item for item in matches if in_range(item["flow"]["month"])]
    listed_non_invoice = [public_flow(item) for item in non_invoice if in_range(item["month"])]
    listed_ambiguous = [public_flow(item) for item in ambiguous if in_range(item["month"])]
    unallocated_count = sum(len(item["unallocated"]) for item in party_rows)

    checks = []
    total_closing = sum((Decimal(item["closing"]) for item in party_rows), ZERO)
    # Recomputed from the raw lists, not from the party rows: nothing may fall between them.
    expected = sum((Decimal(row["balance"]) for row in initial.values()), ZERO) + sum((item["total"] for item in invoices), ZERO) - sum((item["amount"] for item in flows), ZERO)
    checks.append({"code": "party_balance", "ok": total_closing == expected,
                   "message": f"各往来单位期末合计 {_money(total_closing)} = 显式期初 + 覆盖期内发票 − 全部{spec['verb']} {_money(expected)}"})
    rows_in_range = sum(1 for statement in bank.statements for row in statement.rows if in_range(f"{row.booking_date:%Y-%m}"))
    paid = sum(flow["row_id"] in matched_flow_ids for flow in in_range_flows)
    classified = paid + unallocated_count + len(listed_non_invoice) + len(listed_ambiguous)
    checks.append({"code": "flow_accounting", "ok": classified == rows_in_range,
                   "message": f"本期流水：对上发票 {paid} + 未逐笔对应 {unallocated_count} + 非发票 {len(listed_non_invoice)}"
                              f" + 户名不唯一 {len(listed_ambiguous)} = 对账单 {rows_in_range} 笔"})
    invoices_in_range = [item for item in invoices if in_range(item["month"])]
    matched_invoices = sum(1 for item in matches for invoice in item["invoices"] if in_range(invoice["month"]))
    matched_invoices += sum(used.get(i["key"]) == i["total"] for i in invoices_in_range)
    offset_invoices = sum(in_range(item["red"]["month"]) + in_range(item["blue"]["month"]) for item in offsets)
    unpaid_count = sum(len(item["unpaid"]) for item in party_rows)
    red_left = sum(1 for item in red_unmatched if in_range(item["month"]))
    checks.append({"code": "invoice_accounting",
                   "ok": matched_invoices + offset_invoices + unpaid_count + red_left == len(invoices_in_range),
                   "message": f"本期发票：已对上{spec['verb']} {matched_invoices} + 红冲抵销 {offset_invoices} + 未对上 {unpaid_count}"
                              f" + 未找到原票的红字 {red_left} = {len(invoices_in_range)} 张"})
    errors = statement_errors(bank)
    checks.append({"code": "statement_checks", "ok": not errors,
                   "message": "对账单逐行余额、页脚合计、期间衔接均成立" if not errors
                   else f"对账单自检有 {len(errors)} 处错误，流水可能不全"})

    matched_families = {inv["family_key"] for match in matches for inv in match["invoices"]}
    offset_families = {inv["family_key"] for offset in offsets for inv in (offset["red"], offset["blue"])}
    def flow_state(item: dict) -> str | None:
        if stale or suspend or not bank.statements or not all(check["ok"] for check in checks) or item["total"] <= ZERO or item["family_key"] in offset_families:
            return None
        if item["key"] in used:
            return "matched" if used[item["key"]] == item["total"] else "partial"
        if item["family_key"] in matched_families:
            return "matched"
        year, month = map(int, item["month"].split("-"))
        first_day, last_day = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
        # An absent match is meaningful only with a complete statement period for
        # that invoice month. Other months or partial mapped tables prove nothing.
        return "unmatched" if any(s.period_start <= first_day and s.period_end >= last_day for s in bank.statements) else None

    def allocation(item: dict, *, invoice: bool) -> dict | None:
        key = item.get("key")
        if invoice:
            if key not in tickets or item["family_key"] in matched_families:
                return None
        elif key not in payments or (item["row_id"] in matched_flow_ids and key not in used):
            return None
        total = item["total"] if invoice else item["amount"]
        value = used.get(key, ZERO)
        return {"key": key, "party": item["party_key"], "date": item["day"] if invoice else item["date"],
                "allocated": _money(value), "remaining": _money(total - value)}

    warnings = []
    if stale:
        warnings.append({"code": "allocation_stale", "message": "有人工分摊与当前来源不符，已暂停关联，请在月度核对中复核。"})

    first = min([item["month"] for item in invoices] + [item["month"] for item in flows], default=None)
    if use_opening:
        warnings.append({"code": "opening_snapshot", "message": f"往来期初取 {baseline} 月初显式快照；此前发票和流水不重复计入。期初不拆成虚拟发票，逐票未付不代表往来余额。"})
    elif first:
        warnings.append({"code": "opening_zero", "message": f"往来期初按 0 起算（从 {first} 起），未含此前发票与收付款及账套期初。"})
    if opening["state"] == "unreadable" or (opening["state"] == "ok" and not use_opening):
        warnings.append({"code": "opening_unavailable", "message": opening["message"] if opening["state"] == "unreadable" else "所选期间早于期初覆盖，未倒推期初。"})
    prefix = sum(1 for item in in_range_flows if item["name_match"] == "prefix")
    if prefix:
        warnings.append({"code": "name_prefix", "message": f"{prefix} 笔流水的户名在对账单里被截断，按唯一前缀归到往来单位。"})
    multi = sum(1 for item in in_range_flows if item.get("combination_candidates"))
    if multi:
        warnings.append({"code": "combination_ambiguous", "message": f"{multi} 笔流水可由多组发票凑成同一金额，未自动对应。"})
    if listed_ambiguous:
        warnings.append({"code": "ambiguous_name", "message": f"{len(listed_ambiguous)} 笔流水的户名对应不止一个往来单位，未归属。"})
    if excluded:
        warnings.append({"code": "excluded_invoices", "message": f"{len(excluded)} 张发票金额、日期或对方名称未识别，不参与往来核对。"})
    return {
        "relation": "settlement",
        "side": side,
        "side_label": spec["label"],
        "opening_source": {"state": "ok" if use_opening else "outside_coverage" if opening["state"] == "ok" else opening["state"], "month": baseline, "source": opening.get("source", "")},
        "basis_label": f"往来口径（{spec['label']}）：价税合计对银行{spec['verb']}；只按金额与户名确定性对应，对不上的不猜。",
        "allocations": [link for link in links if in_range(link["date"][:7])],
        "stale_allocations": stale,
        "parties": party_rows,
        "matches": [{"kind": item["kind"], "basis": item["basis"], "flow": public_flow(item["flow"]),
                     "invoices": [public_invoice(inv) for inv in item["invoices"]],
                     "record_ids": {"a": [invoice_id(inv) for inv in item["invoices"]], "b": [flow_id(item["flow"])]}}
                    for item in in_range_matches],
        "records": {
            "a": [{"id": invoice_id(item), "invoice_number": item["invoice_number"], "invoice_date": item["invoice_date"],
                   "counterpart": party_names.get(item["party_key"], item["party"]), "amount": _money(item["total"]),
                   "source_file": item["source_files"][0] if item["source_files"] else "",
                   # Red offsets settle invoices without a bank flow; only actual matching IDs
                   # can produce the gallery's matched pill, including matches before start.
                   "flow_match": flow_state(item), "allocation": allocation(item, invoice=True),
                   "project": None, "project_source": None}
                  for item in invoices if in_range(item["month"])],
            "b": [{"id": flow_id(item), "invoice_number": "", "invoice_date": item["date"], "counterpart": item["counterparty"],
                   "allocation": allocation(item, invoice=False), "amount": _money(item["amount"]), "source_file": item["file"], "details": item["details"]}
                  for item in sorted(in_range_flows + [f for f in non_invoice + ambiguous if in_range(f["month"])],
                                     key=lambda item: (item["date"], item["row_id"]))],
        },
        "red_offsets": [{"red": public_invoice(item["red"]), "blue": public_invoice(item["blue"])}
                        for item in offsets if in_range(item["red"]["month"]) or in_range(item["blue"]["month"])],
        "red_unmatched": [public_invoice(item) for item in red_unmatched if in_range(item["month"])],
        "non_invoice_flows": listed_non_invoice,
        "ambiguous_flows": listed_ambiguous,
        "excluded_invoices": excluded,
        "totals": {
            "opening": _money(sum((Decimal(item["opening"]) for item in party_rows), ZERO)),
            "invoiced": _money(sum((Decimal(item["invoiced"]) for item in party_rows), ZERO)),
            "settled": _money(sum((Decimal(item["settled"]) for item in party_rows), ZERO)),
            "closing": _money(total_closing),
        },
        "warnings": warnings,
        "checks": checks,
        "checks_ok": all(item["ok"] for item in checks),
    }
