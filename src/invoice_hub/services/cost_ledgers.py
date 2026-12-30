"""Native company cost views from a single dated projection, with no monitor switches."""
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from pathlib import Path
from unicodedata import normalize

from invoice_hub.projections.cost_analysis import (
    CHECK_HEADERS,
    DETAIL_HEADERS,
    canonical_reference_rows,
    purchase_reference_average_unit_price_with_tax,
    reference_invoice_id,
    resolve_item,
    stock_average_unit_price,
    stock_average_unit_price_with_tax,
)
from invoice_hub.projections.costs import _reference_key
from invoice_hub.services.company_costs import (
    PRICING_LOCK,
    _conflict,
    _date,
    _hash,
    _number,
)
from invoice_hub.services.cost_pricing import (
    calculate_price,
    decimal_text,
    money,
    pricing_date,
    select_rule,
)
from invoice_hub.services.invoicing_plans import read_profile


def _sum(rows, field):
    values = [_number(r.get(field)) for r in rows]
    return sum(values, Decimal(0)) if rows and None not in values else None


def _text(value):
    return decimal_text(value) if value is not None else None


def _ratio(value, qty):
    return value / qty if value is not None and qty else None


def _invoice_number(value):
    return value if isinstance(value, str) and value.isascii() and value.isdigit() and 8 <= len(value) <= 20 else None


def sales_history(rows, cost, refs):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row.get("发票号码") or row.get("源文件")].append(row)
    details = []
    for group in grouped.values():
        first = group[0]
        number = _invoice_number(first.get("发票号码"))
        qty, net, tax = (_sum(group, field) for field in ("数量", "金额(除税)", "税金"))
        gross = net + tax if net is not None and tax is not None else None
        details.append({"invoice_number": number, "invoice_date": _date(first.get("开票日期")) or None,
                        "buyer_name": first.get("购买方"), "quantity": _text(qty),
                        "net_amount": _text(net), "gross_amount": _text(gross),
                        "net_unit_price": _text(_ratio(net, qty)), "gross_unit_price": _text(_ratio(gross, qty)),
                        "preview_ref": refs.get(number)})
    details.sort(key=lambda d: (d["invoice_date"] or "", d["invoice_number"] or ""), reverse=True)
    qty, net, tax = (_sum(rows, field) for field in ("数量", "金额(除税)", "税金"))
    # Sum signed amounts before division: red invoices reduce both sides.
    # Missing amounts or a non-positive denominator cannot establish a price.
    valid = qty is not None and qty > 0
    average = _ratio(net, qty) if valid else None
    gross = (net + tax) / qty if average is not None and tax is not None else None
    markup = (average / cost - 1) * 100 if average is not None and cost and cost > 0 else None
    ranges = {}
    for basis in ("net", "gross"):
        field = basis + "_unit_price"
        prices = [Decimal(d[field]) for d in details if d[field] is not None]
        recent = {d[field] for d in details if d["invoice_date"] == details[0]["invoice_date"]}
        ranges[basis] = {"min": _text(min(prices, default=None)), "max": _text(max(prices, default=None)),
                         "recent": next(iter(recent)) if len(recent) == 1 and details[0]["invoice_date"] else None}
    red_count = sum(d["quantity"] is not None and Decimal(d["quantity"]) < 0 for d in details)
    return {"net_average": _text(average), "gross_average": _text(gross),
            "actual_markup_percent": money(markup) if markup is not None else None,
            "ranges": ranges, "invoices": details,
            "red_invoice_count": red_count,
            "needs_review": bool(rows) and (red_count > 0 or average is None or gross is None or markup is None)}


def price_signals(price, item):
    def below(field):
        basis = item.get(field)
        return price < Decimal(basis) if price is not None and basis is not None else None
    return {"below_cost": below("closing_weighted_unit_cost"), "below_latest": below("latest_purchase_unit_cost")}


def _quote(snapshot, item, quantity):
    key = item["key"]
    rule, _ = select_rule(snapshot["rules"], item_key=key, customer="", on=snapshot["pricing_date"],
                          legacy_markup=None if key in snapshot["legacy_migrated"] else item["legacy_markup_percent"],
                          default_markup=snapshot["default_markup_percent"], override=None)
    cost = item["closing_weighted_unit_cost"]
    return calculate_price(Decimal(cost) if cost is not None else None, quantity,
                           item["output_tax_rate_percent"], rule, on=snapshot["pricing_date"])


def _reference(snapshot, row, item, mode, history, alias, sources):
    actual = item["actual_issued"]
    if mode == "actual_only":
        issued, source = (actual["quantity"], "sales_invoices") if actual else ("0", "none")
    elif mode == "manual_only":
        issued = row["estimated_quantity"] or "0"
        source = "manual_estimate" if row["estimated_quantity"] is not None else "none"
    else:
        issued, source = row["effective_issued_quantity"], row["effective_source"]
    purchase = row["purchase_quantity"]
    remaining = Decimal(purchase) - Decimal(issued) if purchase is not None and issued is not None else None
    quote = _quote(snapshot, item, decimal_text(remaining) if remaining and remaining > 0 else "1")
    # 阶梯价格取决于预填数量，不能用剩余量的单价倒推；实票接管后仍保留这份估算供对照。
    estimate = row["estimated_quantity"]
    estimated_gross = estimated_price = None
    if estimate is not None:
        if Decimal(estimate) > 0:
            estimated = _quote(snapshot, item, estimate)
            estimated_gross, estimated_price = estimated["gross_amount"], estimated["gross_unit_price"]
        else:
            estimated_gross = "0.00"
    if issued is None or Decimal(issued) < 0:
        amount = None
    elif source == "sales_invoices":
        amount = actual["gross_amount"]
    elif Decimal(issued) == 0:
        amount = "0.00"
    else:
        amount = estimated_gross if estimate == issued else _quote(snapshot, item, issued)["gross_amount"]
    pending = None if remaining is None or remaining < 0 else quote["gross_amount"] if remaining else "0.00"
    return {**row, "search_alias": alias, "sources": sources, "history": history,
            "display_issued_quantity": issued, "display_remaining_quantity": _text(remaining),
            "display_source": source, "issued_gross": amount, "remaining_gross": pending,
            "actual_gross": actual["gross_amount"] if actual else None,
            "estimated_gross": estimated_gross, "estimated_gross_unit_price": estimated_price,
            "reference_net_price": quote["net_unit_price"], "reference_gross_price": quote["gross_unit_price"],
            "markup_percent": quote["markup_percent"], "latest_purchase_unit_cost": item["latest_purchase_unit_cost"],
            **price_signals(_number(quote["net_unit_price"]), item)}


def _summary(rows, purchases):
    def total(values):
        return money(sum((Decimal(v) for v in values), Decimal(0))) if None not in values else None
    quantities = [Decimal(r["display_issued_quantity"]) for r in rows if r["display_issued_quantity"] is not None]
    return {"issued_count": sum(q > 0 for q in quantities), "unissued_count": quantities.count(Decimal(0)),
            "item_count": len(rows), "danger_count": sum(r["highlight_danger"] for r in rows),
            "source_counts": dict(Counter(r["display_source"] for r in rows)),
            "purchase_gross": total([_text(_number(p.get("价税合计"))) for p in purchases]),
            "issued_gross": total([r["issued_gross"] for r in rows]),
            "issued_actual_gross": total([r["issued_gross"] for r in rows if r["display_source"] == "sales_invoices"]),
            "issued_estimated_gross": total([r["issued_gross"] for r in rows if r["display_source"] == "manual_estimate"]),
            "remaining_gross": total([r["remaining_gross"] for r in rows]),
            "unknown_count": sum(r["issued_gross"] is None or r["remaining_gross"] is None for r in rows)}


def _matches(words, *values):
    haystack = normalize("NFKC", " ".join(str(x or "") for x in values)).casefold()
    return all(word in haystack for word in words)


def _references(views, context, side, rows, revision, on):
    source = context["sources"][side]
    if side in context["snapshots"] or not source.get("active"):
        return {}, {}
    role = "issued_invoice_dir" if side == "output" else "cost_invoice_dir"
    numbers = {n for r in rows if (n := _invoice_number(r.get("发票号码")))}
    records = [{"invoice_number": n} for n in numbers]
    views._attach_previews(records, context["company"], role, source)
    refs, selections = {}, {}
    root = Path(context["profiles"][side].watch_dir)
    for rec in records:
        selection = rec.get("preview")
        if not selection:
            continue
        for item in selection["items"]:
            path = root / item["source_path"]
            if (not path.is_relative_to(root) or ".." in path.parts or not path.is_file()
                    or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents) if p.is_relative_to(root))
                    or not path.resolve().is_relative_to(root.resolve())):
                break
        else:
            # Return only an opaque identifier. The original target and path
            # stay on the server and are re-resolved before preview-jobs runs.
            number = rec["invoice_number"]
            digest = _hash([context["company"]["id"], role, number, selection, revision, on])
            refs[number] = digest
            selections[digest] = selection
    return refs, selections


def _columns(raw, headers):
    result = {}
    for field in headers:
        if field == "源文件":
            continue
        value = _invoice_number(raw.get(field)) if field == "发票号码" else raw.get(field)
        if field in ("说明", "类型识别说明") and any(token in str(value) for token in ("/", chr(92))):
            # Parser diagnostics can contain an absolute local or share path.
            value = "请在来源目录核对。"
        result[field] = str(value) if isinstance(value, (float, Decimal)) else value
    return result


def _purchases(context, aliases, refs, words):
    cost = context["cost_inputs"]
    catalog, excluded = cost["item_catalog"], cost["reference_exclusions"]
    rows, sources, names, included = [], defaultdict(dict), defaultdict(set), defaultdict(list)
    for raw in context["purchases"]:
        canonical = canonical_reference_rows([raw], catalog)
        key = _reference_key(canonical[0]) if canonical else None
        name = raw.get("内部项目名称", "")
        standard = resolve_item(catalog, name)["standard_name"]
        alias = aliases.get(key)
        number = _invoice_number(raw.get("发票号码"))
        omitted = key in excluded.get("keys", {}) or reference_invoice_id(raw) in excluded.get("invoices", {})
        if key and not omitted:
            included[key].append(raw)
            names[key].add(name)
            sources[key][reference_invoice_id(raw)] = {"invoice_number": number, "preview_ref": refs.get(number)}
        if _matches(words, name, standard, alias, raw.get("规格型号"), number, raw.get("销售方")):
            rows.append({**_columns(raw, DETAIL_HEADERS),
                         "key": key, "standard_name": standard, "search_alias": alias,
                         "excluded": omitted, "preview_ref": refs.get(number)})
    return rows, sources, names, included


def _projects(details):
    grouped = defaultdict(list)
    for row in details:
        grouped[tuple(row[k] for k in ("销售方", "发票代码(**内文字)", "内部项目名称", "规格型号", "单位"))].append(row)
    for (seller, category, name, spec, unit), group in grouped.items():
        qty, net, gross = (_sum(group, k) for k in ("数量", "金额(除税)", "价税合计"))
        yield {"seller": seller, "category": category, "name": name, "spec": spec, "unit": unit,
               "quantity": _text(qty), "net_amount": _text(net), "gross_amount": _text(gross),
               "tax_amount": _text(_sum(group, "税金")),
               # Project averages follow the workbook's purchase rules. Signed
               # netting applies only to the separate sales history.
               "net_average": _text(stock_average_unit_price(group)),
               "gross_average": _text(stock_average_unit_price_with_tax(group)),
               "purchase_reference_gross": _text(purchase_reference_average_unit_price_with_tax(group)),
               "invoice_numbers": sorted({r["发票号码"] for r in group if r["发票号码"]}),
               "preview_refs": sorted({r["preview_ref"] for r in group if r["preview_ref"]})}


class CostLedgerService:
    def __init__(self, stock):
        self.stock = stock
        self.views = stock.pricing.views

    def resolve(self, cid, body):
        if set(body) != {"pricing_date", "preview_ref"} or not isinstance(body["preview_ref"], str):
            raise ValueError("请提供原票引用和日期。")
        with PRICING_LOCK:
            view, _, context = self.stock._load(cid, pricing_date(body["pricing_date"]))
            for side, rows in (("output", context["sale_rows"]), ("input", context["purchases"])):
                _, choices = _references(self.views, context, side, rows, view["source_revision"], view["pricing_date"])
                if body["preview_ref"] in choices:
                    return choices[body["preview_ref"]]
        raise _conflict("原票不在本公司当前活动目录或已过期。")

    def read(self, cid, on, view, mode, query, page, size, revision):
        with PRICING_LOCK, localcontext() as ctx:
            ctx.prec = 50
            stock, snapshot, context = self.stock._load(cid, pricing_date(on, default=True))
            profile = ({"revision": 0, "items": {}} if context["binding_key"]
                       else read_profile(context["root"], cid))
            aliases = {k: v["search_alias"] for k, v in profile["items"].items() if "search_alias" in v}
            epoch = _hash([cid, stock["pricing_date"], stock["revision"], snapshot["revision"],
                           profile["revision"], view, mode, query, size])
            if revision is not None and revision != epoch:
                raise _conflict()
            words = normalize("NFKC", query).casefold().split()
            inp, _ = _references(self.views, context, "input", context["purchases"], snapshot["revision"], stock["pricing_date"])
            details, sources, names, included = _purchases(context, aliases, inp, words)
            summary = None
            if view == "reference":
                out, _ = _references(self.views, context, "output", context["sale_rows"], snapshot["revision"], stock["pricing_date"])
                items = {item["key"]: item for item in snapshot["items"]}
                result = []
                for row in stock["items"]:
                    key = row["key"]
                    if not _matches(words, row["name"], row["spec"], aliases.get(key), *names[key]):
                        continue
                    cost = row["closing_weighted_unit_cost"]
                    history = sales_history(context["issued_by_key"].get(key, []), Decimal(cost) if cost else None, out)
                    result.append(_reference(snapshot, row, items[key], mode, history, aliases.get(key),
                                             list(sources[key].values())))
                if stock["complete"]:
                    # Searching one original name selects the complete canonical stock row.
                    summary = _summary(result, [p for r in result for p in included[r["key"]]])
            elif view == "details":
                result = details
            elif view == "project":
                result = list(_projects(details))
            else:
                result = []
                matched = {r["发票号码"] for r in details if r["发票号码"]}
                for check in context["cost_inputs"]["check_rows"]:
                    if _date(check.get("开票日期")) > stock["pricing_date"]:
                        continue
                    number = _invoice_number(check.get("发票号码"))
                    if number in matched or _matches(words, number, check.get("销售方"), check.get("校验状态")):
                        result.append({**_columns(check, CHECK_HEADERS),
                                       "preview_ref": inp.get(number)})
            return {"ok": True, "company_id": cid, "view": view, "basis": mode,
                    "pricing_date": stock["pricing_date"], "revision": epoch, "stock_revision": stock["revision"],
                    "source_revision": snapshot["revision"], "profile_revision": profile["revision"],
                    "complete": stock["complete"], "remote": bool(context["binding_key"]),
                    "page": page, "page_size": size, "total": len(result), "summary": summary,
                    "items": result[(page - 1) * size:page * size]}
