"""Read-only invoice evidence. Never promote a suggestion into an approved mapping."""
import re
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

from invoice_hub.projections.cost_analysis import (
    _cost_detail_row_from_values,
    _local_name,
    canonical_reference_rows,
)
from invoice_hub.projections.costs import _reference_key
from invoice_hub.services.company_costs import PRICING_LOCK, _conflict
from invoice_hub.services.company_files import read_relative
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.cost_pricing import decimal_value, pricing_date
from invoice_hub.services.invoicing_plans import read_profile
from invoice_hub.services.invoicing_staging import _read_records


def _xml_evidence(folder, item, number, buyer, catalog):
    path = Path(item.get("source_path") or "")
    if path.suffix.lower() != ".xml":
        return None, []
    try:
        relative = path.relative_to(folder) if path.is_absolute() else path
        raw = read_relative(folder, str(relative), 2 * 1024 * 1024)
        if b"<!DOCTYPE" in raw.upper() or b"\0" in raw:
            return None, []
        root = ET.fromstring(raw)
    except (ValueError, OSError, ET.ParseError, LookupError):
        return None, []
    values = {_local_name(e.tag): (e.text or "").strip() for e in root.iter() if not len(e)}
    if values.get("invoicenumber") != number or values.get("buyername") != buyer:
        return None, []
    tax_id = next((values[k] for k in ("buyeridnum", "buyertaxid", "buyertaxpayerid", "buyertaxpayeridnum")
                   if re.fullmatch("[0-9A-Z]{15,20}", values.get(k, ""))), None)
    mappings = []
    for element in root.iter():
        if _local_name(element.tag) not in {"issuiteminformation", "issueiteminformation", "iteminformation"}:
            continue
        fields = {_local_name(e.tag): (e.text or "").strip() for e in element}
        code = next((fields[k] for k in ("taxclassificationcode", "goodstaxno", "taxclasscode", "spbm")
                     if re.fullmatch("[0-9]{19}", fields.get(k, ""))), None)
        if not code:
            continue
        row = _cost_detail_row_from_values(fields, {}, "")
        canonical = canonical_reference_rows([row], catalog) if row else []
        if canonical:
            rate = fields.get("taxrate")
            try:
                if decimal_value(rate) >= 1:
                    rate = None
            except ValueError:
                rate = None
            mappings.append((_reference_key(canonical[0]), {"tax_code": code,
                             "official_short_cat": row.get("发票代码(**内文字)") or None, "tax_rate": rate}))
    return tax_id, mappings


def _history(views, context, key=None):
    projected = {r["发票号码"]: r.get("购买方") for r in context["sale_rows"]
                 if r.get("发票号码") and r.get("购买方")}
    if key:
        numbers = {r.get("发票号码") for r in context["issued_by_key"].get(key, [])}
        projected = {k: v for k, v in projected.items() if k in numbers}
    ids, codes = defaultdict(set), []
    profile = context["profiles"]["output"]
    for item in views._projection_items(context["sources"]["output"], profile, None):
        number = item.get("invoice_number")
        if number not in projected:
            continue
        tax_id, mappings = _xml_evidence(Path(profile.watch_dir), item, number, projected[number],
                                         context["cost_inputs"]["item_catalog"])
        if tax_id:
            ids[number].add(tax_id)
        codes.extend(mapping for k, mapping in mappings if k == key)
    # A staged draft alone is not a historical sale. Require the persisted
    # receipt and its matching projected invoice before reusing a code.
    records = _read_records(context["root"], context["company"]["id"])["records"]
    for digest, receipt in context["stock_state"]["stock_invoicing"].get("draft_receipts", {}).items():
        number = receipt["invoice_number"]
        record = records.get(digest)
        if (number not in projected or not record or receipt["stage_hash"] != record.get("stage_hash")
                or record["plan"]["buyer_name"] != projected[number]):
            continue
        plan = record["plan"]
        ids[number].add(plan["buyer_tax_id"])
        codes.extend(line for line in plan["lines"] if line["key"] == key)
    counts = defaultdict(int)
    for number, name in projected.items():
        tax_id = next(iter(ids[number])) if len(ids[number]) == 1 else None
        counts[name, tax_id] += 1
    buyers = [{"buyer_name": name, "buyer_tax_id": tax_id, "invoice_count": count}
              for (name, tax_id), count in counts.items()]
    return sorted(buyers, key=lambda r: (-r["invoice_count"], r["buyer_name"], r["buyer_tax_id"] or "")), codes


def suggestions(stock, cid, on, key=None):
    views = stock.pricing.views
    with PRICING_LOCK:
        views.require_local_source(cid)
        day = pricing_date(on, default=True)
        view, snapshot, context = stock._load(cid, day)
        if not view["complete"] or context["binding_key"]:
            raise _conflict()
        items = {item["key"]: item for item in snapshot["items"]}
        if key is not None and key not in items:
            raise ValueError("请选择本公司有效品目。")
        buyers, history = _history(views, context, key)
        if key is None:
            return {"ok": True, "company_id": cid, "buyers": buyers}
        result, seen = [], set()

        def add(entry, tier):
            code = entry.get("tax_code")
            if not code or code in seen:
                return
            seen.add(code)
            # This whitelist is the complete cross-company response boundary.
            result.append({"tax_code": code, "official_short_cat": entry.get("official_short_cat"),
                           "tax_rate": entry.get("tax_rate"), "source_tier": tier})

        add(read_profile(context["root"], cid)["items"].get(key, {}), 1)
        for entry in history:
            add(entry, 2)
        others = []
        for company in views._registry.list_companies()["companies"]:
            if company["id"] == cid:
                continue
            try:
                views.require_local_source(company["id"])
                approved = read_profile(views._company_root(company), company["id"])["items"]
                if not approved:
                    continue
                if key in approved:
                    others.append(approved[key])
                # Item keys include spec and unit. For different specifications
                # compare only canonical names, never a fuzzy search alias.
                other = stock.pricing._context(company["id"])
                if not other["binding_key"]:
                    for ref in stock.pricing._input_rows(other, "input", day)["references"]:
                        if ref["内部项目名称"] == items[key]["name"] and ref["key"] in approved:
                            others.append(approved[ref["key"]])
            except (CompanyRegistryError, OSError, ValueError):
                continue
        for entry in sorted(others, key=lambda e: e.get("tax_code", "")):
            add(entry, 3)
        return {"ok": True, "company_id": cid, "key": key, "recommendations": result}
