"""Multi-invoice preview and explicit batch reservations for local companies."""
from __future__ import annotations

import base64
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext

from invoice_hub.invoicing.rules import line_total, money
from invoice_hub.invoicing.templates import (
    _load,
    detect_template_version,
    export_batch_issue,
)
from invoice_hub.services.company_costs import PRICING_LOCK, _conflict, _hash
from invoice_hub.services.cost_invoicing_bridge import (
    SAFETY_BOUNDARY,
    CostInvoicingBridgeService,
)
from invoice_hub.services.cost_ledgers import price_signals
from invoice_hub.services.cost_pending import (
    batch_views,
    pending_batches,
    sales_by_buyer,
    seal,
)
from invoice_hub.services.cost_pricing import decimal_text, decimal_value, pricing_date
from invoice_hub.services.cost_reconciliation import normalize_estimates
from invoice_hub.services.invoicing_plans import fields, text
from invoice_hub.targets.companies import taxpayer_type_for

SCHEMA = "invoicehub.invoicing_task_package/2"
TOTALS = ("amount_without_tax", "tax", "total_with_tax")


def _weights(draft, basis):
    # An indivisible goods line and its discount travel together. Splitting
    # only between lines preserves the original quantities, unit prices and tax.
    weights = []
    for line in draft.lines:
        weight = line_total(line, draft.price_mode)
        if basis == "amount_without_tax":
            weight -= line.tax_amount
        if line.discount_of is None:
            weights.append(weight)
        else:
            weights[-1] += weight
    return weights


def _groups(draft, limit, basis):
    weights = _weights(draft, basis)
    start = 0
    subtotal = Decimal(0)
    for i, weight in enumerate(weights):
        if weight <= 0 or (limit and weight > limit):
            raise ValueError(f"第 {i + 1} 行金额非正或单行超限，请人工调整，未拆改数量或单价。")
        if limit and subtotal + weight > limit:
            yield start, i
            start, subtotal = i, Decimal(0)
        subtotal += weight
    yield start, len(weights)


def _validate_lines(invoice, rows):
    if not isinstance(invoice, dict) or "pricing_date" in invoice:
        raise ValueError("单票须为对象，批次统一指定日期。")
    lines = invoice.get("lines")
    if not isinstance(lines, list) or not lines:
        raise ValueError("每张票须有明细。")
    text(invoice.get("buyer_name"))
    if (invoice.get("invoice_type") not in ("special", "ordinary")
            or invoice.get("price_mode") not in ("tax_inclusive", "tax_exclusive")):
        raise ValueError("请明确指定专普票与含税口径。")
    decimal_value(invoice.get("available_credit"), "可用额度")
    if invoice.get("credit_basis") not in ("total_with_tax", "amount_without_tax"):
        raise ValueError("请指定额度口径。")
    for line in lines:
        if not isinstance(line, dict) or not isinstance(line.get("key"), str) or line["key"] not in rows:
            raise ValueError("品目无效或已排除。")
        item = rows[line["key"]]
        for k, field in (("name", "item_name"), ("spec", "spec")):
            if field in line and line[field] != item[k]:
                raise ValueError("品名与规格必须来自本公司品目。")
        if "unit" in line:
            text(line["unit"], 32)
        qty = decimal_value(line.get("quantity"), "数量")
        price = decimal_value(line.get("unit_price"), "单价")
        if not qty or not price or qty * price != money(qty * price):
            raise ValueError("数量与单价须为正且乘积精确到分，请人工调整尾差。")
        if "amount" in line and decimal_value(line["amount"]) != qty * price:
            raise ValueError("行金额与数量乘单价不一致。")
        if "discount_amount" in line:
            discount = decimal_value(line["discount_amount"], "折扣")
            if discount != money(discount):
                raise ValueError("折扣须精确到分。")
        if line.get("rate_kind", "taxable") not in ("taxable", "exempt", "non_taxable", "zero_rate"):
            raise ValueError("征免口径无效。")
        if line.get("rate_kind", "taxable") == "taxable":
            decimal_value(line.get("tax_rate"), "税率")
        elif "tax_rate" in line and decimal_value(line["tax_rate"], "税率"):
            raise ValueError("免税、不征税和零税率项目不能填写非零税率。")
        text(line.get("tax_code"), 19)


class CostBatchService:
    def __init__(self, stock):
        self.stock = stock
        self.bridge = CostInvoicingBridgeService(stock)

    def _load(self, cid, on, *, latest=False):
        self.stock.pricing.views.require_local_source(cid)
        loaded = self.stock._load(cid, on)
        if latest and loaded[2]["last_sale"] > on:
            loaded = self.stock._load(cid, loaded[2]["last_sale"])
        view, _, context = loaded
        if context["binding_key"] or not view["complete"] or (latest and context["last_sale"] > view["pricing_date"]):
            raise _conflict("请先核验本地公司的完整进销项投影。")
        return loaded

    def _prepare(self, cid, body, loaded):
        fields(body, {"pricing_date", "revision", "source_revision", "invoices"}, {"limit", "limit_basis"})
        view, snapshot, context = loaded
        if (type(body["revision"]) is not int or body["revision"] != view["revision"]
                or body["source_revision"] != view["source_revision"]):
            raise _conflict()
        on = pricing_date(body["pricing_date"])
        basis = body.get("limit_basis", "total_with_tax")
        if basis not in ("total_with_tax", "amount_without_tax"):
            raise ValueError("单票上限口径无效。")
        limit = decimal_value(body["limit"], "上限") if "limit" in body else None
        if limit is not None and (not limit or limit != money(limit)):
            raise ValueError("单票上限须为正且精确到分。")
        invoices = body["invoices"]
        if not isinstance(invoices, list) or not 1 <= len(invoices) <= 100:
            raise ValueError("批次须为 1 到 100 张票。")
        rows = {r["key"]: r for r in view["items"]}
        costs = {r["key"]: r for r in snapshot["items"]}
        taxpayer = taxpayer_type_for(context["company"]["taxpayer_periods"], on[:7])
        if not taxpayer:
            raise ValueError("请核对开票月份的纳税人身份。")
        warnings, blocks, docs, tickets = [], [], [], []
        serials, rates, types = set(), set(), set()
        requested = defaultdict(lambda: defaultdict(Decimal))
        totals = dict.fromkeys(TOTALS, Decimal(0))
        count = 0
        credit = None
        cross_unit = False
        for index, invoice in enumerate(invoices, 1):
            _validate_lines(invoice, rows)
            count += len(invoice["lines"])
            if count > 500:
                raise ValueError("批次最多 500 行。")
            if invoice.get("taxpayer_status", taxpayer) != taxpayer:
                raise ValueError("纳税人身份与登记期间不符。")
            pair = (invoice["credit_basis"], Decimal(invoice["available_credit"]))
            if credit is not None and credit != pair:
                raise ValueError("同一批次须使用相同的可用额度与口径。")
            credit = pair
            serial = text(invoice.get("serial", f"INV{on.replace('-', '')}{index:03}"), 20)
            payload = {**invoice, "pricing_date": on, "serial": serial, "taxpayer_status": taxpayer}
            original, draft, _, _, _ = self.bridge._build_objects(cid, payload, loaded=loaded)
            groups = list(_groups(draft, limit, basis))
            subtotal = dict.fromkeys(TOTALS, Decimal(0))
            for part, (start, end) in enumerate(groups, 1):
                number = serial if len(groups) == 1 else f"{serial}-{part}"
                if number in serials or len(number) > 20 or len(tickets) >= 100:
                    raise ValueError("拆票流水号重复、超过 20 位或拆票超过 100 张。")
                serials.add(number)
                fragment = {**payload, "serial": number, "lines": invoice["lines"][start:end]}
                package, _, ticket, _, _ = self.bridge._build_objects(cid, fragment, loaded=loaded)
                if package["blocked"]:
                    blocks.append(f"{number} 未通过单票预检。")
                types.add(ticket.draft.invoice_type)
                tickets.append(ticket)
                doc = package["invoice"]
                docs.append({**doc, "gate": package["gate"], "batch_findings": package["batch_findings"],
                             "totals": package["totals"]})
                for field in TOTALS:
                    subtotal[field] += Decimal(package["totals"][field])
                # Compare the discounted net unit price, never gross against net.
                net = _weights(ticket.draft, "amount_without_tax")
                for line, amount in zip(doc["lines"], net, strict=True):
                    key = line["key"]
                    rates.add((line["rate_kind"], Decimal(line["tax_rate"])))
                    if line["unit"] != rows[key]["unit"]:
                        cross_unit = True
                        warnings.append(f"{number} 第 {line['line_no']} 行跨单位，须人工折算，不可自动占位。")
                        continue
                    qty = Decimal(line["quantity"])
                    line.update(price_signals(amount / qty, costs[key]))
                    requested[key][doc["buyer_name"]] += qty
            for field in TOTALS:
                if subtotal[field] != Decimal(original["totals"][field]):
                    raise ValueError("拆票后金额或税额不守恒，请人工调整。")
                totals[field] += subtotal[field]
        if totals[credit[0]] > credit[1]:
            blocks.append("整批超过可用额度。")
        if len(rates) > 1:
            warnings.append("本批包含不同税率或征免口径，请复核分票。")
        if len(types) > 1:
            warnings.append("本批混合专票与普票，请逐票复核。")
        items = {}
        for key, buyers in requested.items():
            row = rows[key]
            if row.get("batch_pending") or row.get("draft_confirmed") or row["highlight_danger"]:
                blocks.append(f"{row['name']} 有未核销占位、回执或数量异常。")
                continue
            actual = Decimal(row["actual_issued_quantity"] or "0")
            base = Decimal(row["effective_issued_quantity"])
            prior = sales_by_buyer(context["issued_by_key"].get(key, []), on)
            if actual < 0 or prior is None or sum(buyers.values()) > Decimal(row["remaining_quantity"]):
                blocks.append(f"{row['name']} 销项待核对或整批超过剩余量。")
                continue
            items[key] = {"base": decimal_text(base), "actual": decimal_text(actual), "cancelled_quantity": None,
                          "had_estimate": key in view["estimates"],
                          "buyers": {name: {"quantity": decimal_text(qty), "prior": decimal_text(prior[name])}
                                     for name, qty in buyers.items()}}
        if context["last_sale"] > on:
            blocks.append("截止日之后已有销项，请更新日期后核对。")
        result = {"ok": True, "schema": SCHEMA, "company_id": cid, "pricing_date": on,
                  "revision": view["revision"], "source_revision": snapshot["revision"],
                  "invoices": docs, "totals": {k: str(v) for k, v in totals.items()},
                  "blocked": bool(blocks), "blocks": blocks, "warnings": warnings,
                  "reservation_preview": {k: {"base": v["base"], "increment": decimal_text(sum(requested[k].values())),
                                                "target": decimal_text(Decimal(v["base"]) + sum(requested[k].values()))}
                                          for k, v in items.items()} if not blocks and not cross_unit else {},
                  "can_reserve": not blocks and not cross_unit, "safety_boundary": SAFETY_BOUNDARY}
        result["package_hash"] = _hash([body, result])
        return result, tickets, items

    def preview(self, cid, body):
        with PRICING_LOCK, localcontext() as ctx:
            ctx.prec = 60
            return self._prepare(cid, body, self._load(cid, pricing_date(body.get("pricing_date"))))[0]

    def export(self, cid, body):
        fields(body, {"request", "package_hash", "template_base64", "confirm"})
        req = body["request"]
        if body["confirm"] is not True or not isinstance(req, dict):
            raise ValueError("请先确认拆票结果。")
        with PRICING_LOCK, localcontext() as ctx:
            ctx.prec = 60
            result, tickets, _ = self._prepare(cid, req, self._load(cid, pricing_date(req.get("pricing_date"))))
        if body["package_hash"] != result["package_hash"]:
            raise _conflict()
        if result["blocked"] or not isinstance(body["template_base64"], str):
            raise ValueError("请核对预检结果与空白模板。")
        template = base64.b64decode(body["template_base64"], validate=True)
        if detect_template_version(_load(template)) != "pt:20260401":
            raise ValueError("多票导出仅支持 pt:20260401 官方空白模板。")
        with localcontext() as ctx:
            ctx.prec = 60
            return export_batch_issue(template, tickets)

    @staticmethod
    def _list(loaded):
        view, _, context = loaded
        records = pending_batches(context["stock_state"]["stock_invoicing"])
        batches = list(batch_views(records, context["issued_by_key"], {r["key"] for r in view["items"]}))
        return {"ok": True, "company_id": view["company_id"], "revision": view["revision"],
                "source_revision": view["source_revision"],
                "batches": sorted(batches, key=lambda b: b["revision"], reverse=True)}

    def read(self, cid):
        with PRICING_LOCK:
            return self._list(self._load(cid, date.today().isoformat(), latest=True))

    def reserve(self, cid, body):
        fields(body, {"request", "package_hash", "confirm"})
        req, digest = body["request"], body["package_hash"]
        if body["confirm"] is not True or not isinstance(req, dict) or not isinstance(digest, str):
            raise ValueError("请明确确认占位并提供原预览请求。")
        with PRICING_LOCK, localcontext() as ctx:
            ctx.prec = 60
            loaded = self._load(cid, pricing_date(req.get("pricing_date")))
            view, snapshot, context = loaded
            batches = pending_batches(context["stock_state"]["stock_invoicing"])
            if digest in batches:
                if batches[digest]["request_hash"] != _hash(req):
                    raise _conflict("同一批次不能更换请求。")
                return {**self.read(cid), "changed": False}
            result, _, items = self._prepare(cid, req, loaded)
            if result["package_hash"] != digest or not result["can_reserve"]:
                raise _conflict("批次已变化或不允许占位，请重新核对。")
            estimates = dict(view["estimates"])
            for key, line in items.items():
                delta = sum(Decimal(b["quantity"]) for b in line["buyers"].values())
                estimates[key] = decimal_text(Decimal(line["base"]) + delta)
            batch = {"pricing_date": view["pricing_date"], "revision": view["revision"] + 1,
                     "serials": [i["serial"] for i in result["invoices"]],
                     "request_hash": _hash(req), "items": items, "cancelled": False}
            self._commit(context, snapshot, view, estimates, digest, batch)
            return {**self.read(cid), "changed": True}

    def _commit(self, context, snapshot, view, estimates, digest, batch):
        # COST-08 rechecks the complete state under the company write lock.
        # A lost response can be recovered by reading this same atomic document.
        batches = pending_batches(context["stock_state"]["stock_invoicing"])
        self.stock._write(context, snapshot, {
            "estimates": normalize_estimates(estimates), "acknowledged_diffs": view["acknowledged_diffs"],
            "pending_batches": {**batches, digest: seal(digest, batch)},
        })

    def cancel(self, cid, body):
        fields(body, {"package_hash", "revision", "source_revision", "confirm"})
        digest = body["package_hash"]
        if body["confirm"] is not True or not isinstance(digest, str):
            raise ValueError("请明确确认撤销本批未核销占位。")
        with PRICING_LOCK:
            loaded = self._load(cid, date.today().isoformat(), latest=True)
            view, snapshot, context = loaded
            if (type(body["revision"]) is not int or body["revision"] != view["revision"]
                    or body["source_revision"] != view["source_revision"]):
                raise _conflict()
            current = next((b for b in self._list(loaded)["batches"] if b["package_hash"] == digest), None)
            if not current or current["status"] not in ("pending", "partial"):
                raise _conflict("批次不存在、已结束或待核对。")
            saved = pending_batches(context["stock_state"]["stock_invoicing"])[digest]
            rows = {r["key"]: r for r in view["items"]}
            estimates, items = dict(view["estimates"]), {}
            for key, line in current["items"].items():
                pending = Decimal(line["pending_quantity"])
                entry = saved["items"][key]
                items[key] = {**entry, "cancelled_quantity": line["pending_quantity"]}
                if pending:
                    actual = Decimal(rows[key]["actual_issued_quantity"] or "0")
                    expected = Decimal(entry["base"]) + Decimal(line["quantity"])
                    if key not in estimates or Decimal(estimates[key]) != expected:
                        raise _conflict("占位基础已变化，请人工核对。")
                    restored = max(actual, expected - pending)
                    if not restored and not entry["had_estimate"] and not rows[key]["has_sales_invoices"]:
                        del estimates[key]
                    else:
                        estimates[key] = decimal_text(restored)
            self._commit(context, snapshot, view, estimates, digest, {**saved, "items": items, "cancelled": True})
            return {**self.read(cid), "changed": True}
