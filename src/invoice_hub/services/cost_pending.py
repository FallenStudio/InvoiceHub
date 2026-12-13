"""Company-local batch reservations. Sales projections remain the only source of actuals."""
from collections import defaultdict
from decimal import Decimal

from invoice_hub.services.company_costs import ITEM_KEY, _date, _hash, _number
from invoice_hub.services.cost_pricing import decimal_text, decimal_value, pricing_date
from invoice_hub.services.cost_records import HASH


def seal(digest, batch):
    payload = {k: v for k, v in batch.items() if k != "checksum"}
    return {**payload, "checksum": _hash([digest, payload])}


def pending_batches(section):
    batches = section.get("pending_batches", {})
    try:
        if not isinstance(batches, dict):
            raise ValueError
        for digest, batch in batches.items():
            if (not HASH.fullmatch(digest) or not isinstance(batch, dict)
                    or set(batch) != {"pricing_date", "serials", "revision", "items", "cancelled", "checksum", "request_hash"}
                    or not isinstance(batch["serials"], list) or not 1 <= len(batch["serials"]) <= 100
                    or any(not isinstance(n, str) or not 1 <= len(n) <= 20 for n in batch["serials"])
                    or len(set(batch["serials"])) != len(batch["serials"])
                    or batch != seal(digest, batch) or not HASH.fullmatch(batch["request_hash"])
                    or type(batch["revision"]) is not int or batch["revision"] < 1
                    or not isinstance(batch["items"], dict) or not batch["items"]
                    or type(batch["cancelled"]) is not bool):
                raise ValueError
            pricing_date(batch["pricing_date"])
            for key, entry in batch["items"].items():
                if not ITEM_KEY.fullmatch(key) or set(entry) != {"base", "actual", "buyers", "cancelled_quantity", "had_estimate"}:
                    raise ValueError
                if type(entry["had_estimate"]) is not bool:
                    raise ValueError
                base = decimal_value(entry["base"])
                actual = decimal_value(entry["actual"])
                if base < actual or not isinstance(entry["buyers"], dict) or not entry["buyers"]:
                    raise ValueError
                total = Decimal(0)
                for buyer, line in entry["buyers"].items():
                    if not buyer or set(line) != {"quantity", "prior"} or not decimal_value(line["quantity"]):
                        raise ValueError
                    total += decimal_value(line["quantity"])
                    if _number(line["prior"]) is None or not isinstance(line["prior"], str):
                        raise ValueError
                if batch["cancelled"]:
                    if decimal_value(entry["cancelled_quantity"]) > total:
                        raise ValueError
                elif entry["cancelled_quantity"] is not None:
                    raise ValueError
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise ValueError("批次占位记录损坏，请核对原文件。") from exc
    return batches


def sales_by_buyer(rows, since):
    totals = defaultdict(Decimal)
    for row in rows:
        qty = _number(row.get("数量"))
        buyer = str(row.get("购买方") or "").strip()
        if not buyer or qty is None or not _date(row.get("开票日期")) or not row.get("发票号码"):
            return None
        if _date(row["开票日期"]) >= since:
            totals[buyer] += qty
    return totals


def batch_views(batches, issued_by_key, visible):
    """Attribute only net increases since reservation, capped by buyer and item.

    Batch serials are not official invoice numbers. Never count pre-existing
    sales, another customer's increase or a red-letter reversal as a new sale.
    """
    sales = {}
    for digest, batch in batches.items():
        items = {}
        matched = outstanding = unknown = False
        for key, entry in batch["items"].items():
            since = batch["pricing_date"]
            rows = issued_by_key.get(key, [])
            if (key, since) not in sales:
                sales[key, since] = sales_by_buyer(rows, since) if key in visible else None
            current = sales[key, since]
            buyers = entry["buyers"]
            qty = sum(Decimal(b["quantity"]) for b in buyers.values())
            paid = pending = None
            if batch["cancelled"]:
                paid = qty - Decimal(entry["cancelled_quantity"])
                pending = Decimal(0)
            elif current is None:
                unknown = True
            else:
                growth = sum((_number(r["数量"]) for r in rows), Decimal(0)) - Decimal(entry["actual"])
                attributable = sum(min(Decimal(b["quantity"]), max(Decimal(0),
                                   current.get(name, Decimal(0)) - Decimal(b["prior"])))
                                   for name, b in buyers.items())
                paid = min(max(Decimal(0), growth), attributable)
                pending = qty - paid
                matched |= paid > 0
                outstanding |= pending > 0
            items[key] = {"quantity": decimal_text(qty),
                          "reconciled_quantity": decimal_text(paid) if paid is not None else None,
                          "pending_quantity": decimal_text(pending) if pending is not None else None,
                          "cancelled_quantity": entry["cancelled_quantity"], "buyers": list(buyers)}
        status = ("cancelled" if batch["cancelled"] else "needs_review" if unknown else
                  "reconciled" if not outstanding else "partial" if matched else "pending")
        yield {"package_hash": digest, "pricing_date": batch["pricing_date"],
               "serials": batch["serials"], "revision": batch["revision"], "status": status, "items": items}
