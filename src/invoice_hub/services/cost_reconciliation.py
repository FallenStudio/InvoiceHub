"""Company cost V2 stock-vs-invoicing view and strict 4-state reconciliation (COST-08).

Upstream inputs come from ``CompanyCostService._snapshot`` (one immutable projection
generation of canonicalized goods purchases + deduplicated company sales invoices).
Persisted manual estimates and acknowledged discrepancy fingerprints live exclusively in
``<company_root>/成本开票预估.json``; downstream actual margin reports (``cost_reports``),
book inventory checks (``cost_inventory``), voucher COGS (``bank.vouchers``) and classic v1
workbooks/snapshots never read this file, preventing pre-invoice estimates from polluting
accounting or realized profit figures.
"""
from __future__ import annotations

from decimal import Decimal

from invoice_hub.services.company_costs import (
    ITEM_KEY, PRICING_LOCK, _body, _conflict, _hash, binding_sections, update_bound_state,
)
from invoice_hub.services.company_files import write_state
from invoice_hub.services.cost_pricing import decimal_text, decimal_value, pricing_date
from invoice_hub.services.cost_records import HASH, read_company_state

STOCK_INVOICING_FILE = "成本开票预估.json"
PREVIEW_FIELDS = {"revision", "source_revision", "pricing_date", "estimates"}
ACK_FIELDS = {"revision", "source_revision", "pricing_date", "fingerprints", "confirm"}


def _signed_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def normalize_estimates(raw: object, *, allowed_keys: set[str] | None = None) -> dict[str, str]:
    if not isinstance(raw, dict) or len(raw) > 5000:
        raise ValueError("手填开票预估须为对象且最多 5000 行。")
    result: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not ITEM_KEY.fullmatch(key):
            raise ValueError("品目行标识无效。")
        if allowed_keys is not None and key not in allowed_keys:
            raise ValueError("手填预估包含已不存在或被排除的品目行，请重新读取。")
        if value is None or value == "":
            continue
        qty = decimal_value(value, "手填预估数量")
        result[key] = decimal_text(qty)
    return dict(sorted(result.items()))


def normalize_acknowledged(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict) or len(raw) > 5000:
        raise ValueError("差异确认记录结构无效。")
    result: dict[str, str] = {}
    for key, fp in raw.items():
        if (not isinstance(key, str) or not ITEM_KEY.fullmatch(key)
                or not isinstance(fp, str) or not HASH.fullmatch(fp)):
            raise ValueError("差异确认指纹无效。")
        result[key] = fp
    return dict(sorted(result.items()))


def _normalize_saved_section(section: dict) -> dict:
    if not isinstance(section, dict) or set(section) - {"estimates", "acknowledged_diffs"}:
        raise ValueError(f"{STOCK_INVOICING_FILE} 含未知字段，已保留原文件。")
    return {
        "estimates": normalize_estimates(section.get("estimates", {})),
        "acknowledged_diffs": normalize_acknowledged(section.get("acknowledged_diffs", {})),
    }


def _reconcile_row(item: dict, estimated_text: str | None, acknowledged_diffs: dict[str, str]) -> tuple[dict, dict | None]:
    key = item["key"]
    name, spec, unit = item["name"], item["spec"], item["unit"]
    purchase_text = item["quantity"]
    in_qty = Decimal(purchase_text) if purchase_text is not None else None
    actual = item["actual_issued"]
    has_sales = actual is not None
    out_text = actual["quantity"] if actual is not None else None
    invoice_count = int(actual.get("invoice_count", 0)) if actual is not None else 0
    row_warnings = list(item["warnings"])

    state = "unissued"
    state_label = "未开票"
    effective_qty: str | None = "0"
    effective_source = "none"
    remaining_qty: str | None = _signed_text(in_qty) if in_qty is not None else None
    qty_diff: str | None = None
    mismatch_reason: str | None = None
    highlight_danger = False
    diff_fp: str | None = None
    alert_message = ""

    if in_qty is None:
        state, state_label = "needs_review", "购入数量待核对"
        effective_qty, effective_source = None, "unknown"
        mismatch_reason = "unknown_purchase_quantity"
        highlight_danger = True
        row_warnings.append("进项发票数量未识别，无法计算剩余可开数量。")
    elif has_sales and out_text is None:
        # Never coerce unreadable sales quantities to zero; block silent reconciliation.
        state = "needs_review"
        state_label = "销项数量待核对"
        effective_qty = None
        effective_source = "unknown"
        remaining_qty = None
        mismatch_reason = "unknown_sales_quantity"
        highlight_danger = True
        diff_fp = _hash({"key": key, "reason": mismatch_reason, "in": purchase_text, "est": estimated_text})
        alert_message = f"{name}（{spec or '无规格'}）：销项发票存在但数量未识别，无法核对已开数量。"
    elif estimated_text is not None and not has_sales:
        est_qty = Decimal(estimated_text)
        state = "estimate_only"
        state_label = "手填预估"
        effective_qty = decimal_text(est_qty)
        effective_source = "manual_estimate"
        remaining_qty = _signed_text(in_qty - est_qty)
        if est_qty > in_qty:
            row_warnings.append("手填预估数量超过当前购入数量，请核对进项发票是否齐全。")
    elif estimated_text is not None and has_sales:
        est_qty = Decimal(estimated_text)
        out_qty = Decimal(out_text)  # type: ignore[arg-type]
        diff = out_qty - est_qty
        qty_diff = _signed_text(diff)
        effective_qty = _signed_text(out_qty)
        effective_source = "sales_invoices"
        remaining_qty = _signed_text(in_qty - out_qty)
        if est_qty == out_qty and Decimal(0) <= out_qty <= in_qty:
            # Exact match within available purchases: actual sales invoices take over cleanly.
            state = "auto_reconciled"
            state_label = "销项已核对"
        else:
            highlight_danger = True
            if out_qty > in_qty and est_qty != out_qty:
                state = "oversold"
                mismatch_reason = "oversold_and_mismatch"
                state_label = "卖超且数量不符"
                alert_message = (
                    f"{name}（{spec or '无规格'}）：手填预估 {estimated_text} {unit}，"
                    f"销项实票 {out_text} {unit}，且超过购入 {purchase_text} {unit}（卖超）。"
                )
            elif out_qty > in_qty:
                state = "oversold"
                mismatch_reason = "oversold"
                state_label = "销项卖超"
                alert_message = (
                    f"{name}（{spec or '无规格'}）：销项实票 {out_text} {unit} 超过购入 {purchase_text} {unit}（卖超）。"
                )
            elif est_qty > out_qty:
                state = "mismatch"
                mismatch_reason = "manual_more"
                state_label = "手填多于销项"
                alert_message = (
                    f"{name}（{spec or '无规格'}）：手填预估 {estimated_text} {unit} 多于销项实票 {out_text} {unit}"
                    f"（差额 {qty_diff} {unit}）。"
                )
            else:
                state = "mismatch"
                mismatch_reason = "sales_more"
                state_label = "销项多于手填"
                alert_message = (
                    f"{name}（{spec or '无规格'}）：销项实票 {out_text} {unit} 多于手填预估 {estimated_text} {unit}"
                    f"（差额 +{qty_diff} {unit}）。"
                )
            diff_fp = _hash({
                "key": key, "reason": mismatch_reason,
                "in": purchase_text, "est": estimated_text, "out": out_text,
            })
    elif has_sales:
        out_qty = Decimal(out_text)  # type: ignore[arg-type]
        effective_qty = _signed_text(out_qty)
        effective_source = "sales_invoices"
        remaining_qty = _signed_text(in_qty - out_qty)
        if out_qty > in_qty:
            state = "oversold"
            mismatch_reason = "oversold"
            state_label = "销项卖超"
            highlight_danger = True
            diff_fp = _hash({"key": key, "reason": "oversold", "in": purchase_text, "est": None, "out": out_text})
            alert_message = (
                f"{name}（{spec or '无规格'}）：销项实票 {out_text} {unit} 超过购入 {purchase_text} {unit}（卖超）。"
            )
        else:
            state = "actual_only"
            state_label = "销项实票"
            if out_qty < 0:
                row_warnings.append("销项净数量为负数（红字冲减），请核对前期蓝字发票是否已纳入目录。")

    acknowledged = bool(diff_fp and acknowledged_diffs.get(key) == diff_fp)
    alert_pending = bool(diff_fp and not acknowledged)

    row = {
        "key": key,
        "name": name,
        "spec": spec,
        "unit": unit,
        "purchase_quantity": purchase_text,
        "estimated_quantity": estimated_text,
        "has_sales_invoices": has_sales,
        "sales_invoice_count": invoice_count,
        "actual_issued_quantity": out_text,
        "effective_issued_quantity": effective_qty,
        "effective_source": effective_source,
        "remaining_quantity": remaining_qty,
        "quantity_difference": qty_diff,
        "legacy_v1_invoiced_quantity": item["manual_issued_snapshot"]["quantity"],
        "state": state,
        "state_label": state_label,
        "mismatch_reason": mismatch_reason,
        "highlight_danger": highlight_danger,
        "diff_fingerprint": diff_fp,
        "alert_acknowledged": acknowledged,
        "alert_pending": alert_pending,
        "closing_weighted_unit_cost": item["closing_weighted_unit_cost"],
        "output_tax_rate_percent": item["output_tax_rate_percent"],
        "warnings": row_warnings,
    }
    alert = None
    if alert_pending and diff_fp is not None:
        alert = {
            "key": key,
            "name": name,
            "spec": spec,
            "unit": unit,
            "state": state,
            "state_label": state_label,
            "mismatch_reason": mismatch_reason,
            "purchase_quantity": purchase_text,
            "estimated_quantity": estimated_text,
            "actual_issued_quantity": out_text,
            "quantity_difference": qty_diff,
            "diff_fingerprint": diff_fp,
            "message": alert_message,
        }
    return row, alert


def build_stock_invoicing_view(snapshot: dict, state_doc: dict) -> dict:
    section = _normalize_saved_section(state_doc["stock_invoicing"])
    estimates = section["estimates"]
    acknowledged = section["acknowledged_diffs"]

    rows, alerts = [], []
    counts = {
        "total": 0, "unissued": 0, "estimate_only": 0, "auto_reconciled": 0,
        "actual_only": 0, "mismatch": 0, "oversold": 0, "needs_review": 0,
        "danger_count": 0, "unacknowledged_count": 0,
    }
    for item in snapshot["items"]:
        row, alert = _reconcile_row(item, estimates.get(item["key"]), acknowledged)
        rows.append(row)
        counts["total"] += 1
        counts[row["state"]] += 1
        if row["highlight_danger"]:
            counts["danger_count"] += 1
        if alert is not None:
            alerts.append(alert)
    counts["unacknowledged_count"] = len(alerts)

    # Preserve estimates saved on keys temporarily absent before pricing_date so editing
    # on an earlier date never silently drops future-dated item estimates.
    return {
        "ok": True,
        "company_id": snapshot["company_id"],
        "pricing_date": snapshot["pricing_date"],
        "revision": state_doc["revision"],
        "source_revision": snapshot["revision"],
        "complete": snapshot["complete"],
        "estimates": estimates,
        "acknowledged_diffs": acknowledged,
        "items": rows,
        "unacknowledged_alerts": alerts,
        "summary": counts,
        "sources": snapshot["sources"],
        "warnings": snapshot["warnings"],
        "basis_label": (
            "手填预估仅用于开票前剩余库存统计与销项实票数量核对；"
            "不参与 V2 实际毛利分析、账面库存核对或凭证销售成本结转，也不改写经典 v1 已开金额快照。"
        ),
    }


class CostStockInvoicingService:
    def __init__(self, pricing):
        self.pricing = pricing

    @staticmethod
    def _state(context):
        state = read_company_state(context["root"], STOCK_INVOICING_FILE, context["company"]["id"],
                                   "stock_invoicing", allow_bindings=True)
        for section in [state["stock_invoicing"], *binding_sections(state).values()]:
            _normalize_saved_section(section)
        return state

    @staticmethod
    def _view(snapshot, state, context):
        key = context["binding_key"]
        section = binding_sections(state).get(key, {}) if key else state["stock_invoicing"]
        return build_stock_invoicing_view(snapshot, {**state, "stock_invoicing": section})

    def _write(self, context, snapshot, section):
        root = context["root"]
        with self.pricing._manual_write(context, root / STOCK_INVOICING_FILE, snapshot["revision"]) as identity:
            current = self._state(context)
            if current != context["stock_state"]:
                raise _conflict("手填预估版本已变化，请重新读取。")
            data = update_bound_state(current, "stock_invoicing", section, context)
            write_state(root, STOCK_INVOICING_FILE, data, expected_identity=identity)
            verified = self._state(context)
            if verified != data:
                raise _conflict("手填预估保存结果未知，请重新读取核对，不要重复提交。")
            return {**self._view(snapshot, verified, context), "changed": True}

    def _load(self, company_id: str, on: str) -> tuple[dict, dict, dict]:
        snapshot, context = self.pricing._snapshot(company_id, pricing_date(on, default=True))
        context["stock_state"] = self._state(context)
        view = self._view(snapshot, context["stock_state"], context)
        if snapshot["revision"] != self.pricing._fingerprint(self.pricing._context(company_id)):
            raise _conflict()
        return view, snapshot, context

    def read(self, company_id: str, *, on: str = "") -> dict:
        with PRICING_LOCK:
            return self._load(company_id, on)[0]

    def _preview(self, company_id: str, body: dict) -> tuple[dict, dict, dict, dict]:
        on = pricing_date(body.get("pricing_date", ""), default=True)
        current, snapshot, context = self._load(company_id, on)
        if (type(body.get("revision")) is not int
                or body["revision"] != current["revision"]
                or body.get("source_revision") != current["source_revision"]):
            raise _conflict("成本发票、销项发票或手填预估版本已变化，请重新读取后再预览；未重放保存。")
        visible_keys = {item["key"] for item in snapshot["items"]}
        submitted = normalize_estimates(body.get("estimates"), allowed_keys=visible_keys)
        # Keep estimates belonging to items outside the current pricing_date cutoff intact,
        # while allowing visible rows to be added, updated or cleared (omitted/empty).
        merged_estimates = {
            **{k: v for k, v in current["estimates"].items() if k not in visible_keys},
            **submitted,
        }
        merged_estimates = dict(sorted(merged_estimates.items()))
        candidate_doc = {
            "version": 1,
            "revision": current["revision"] + 1,
            "company_id": company_id,
            "stock_invoicing": {
                "estimates": merged_estimates,
                "acknowledged_diffs": current["acknowledged_diffs"],
            },
        }
        candidate_view = build_stock_invoicing_view(snapshot, candidate_doc)
        active_fps = {
            row["key"]: row["diff_fingerprint"]
            for row in candidate_view["items"]
            if row["diff_fingerprint"] is not None
        }
        # Prune stale acknowledgments for visible rows that reconciled or changed fingerprint.
        cleaned_ack = {
            k: fp for k, fp in current["acknowledged_diffs"].items()
            if k not in visible_keys or active_fps.get(k) == fp
        }
        next_section = {"estimates": merged_estimates, "acknowledged_diffs": dict(sorted(cleaned_ack.items()))}
        after_doc = {**candidate_doc, "stock_invoicing": next_section}
        after_view = build_stock_invoicing_view(snapshot, after_doc)

        before_map = {row["key"]: row for row in current["items"]}
        changes = []
        for row in after_view["items"]:
            prev = before_map[row["key"]]
            if prev["estimated_quantity"] != row["estimated_quantity"] or prev["state"] != row["state"]:
                changes.append({
                    "key": row["key"],
                    "name": row["name"],
                    "spec": row["spec"],
                    "unit": row["unit"],
                    "purchase_quantity": row["purchase_quantity"],
                    "before_estimated": prev["estimated_quantity"],
                    "after_estimated": row["estimated_quantity"],
                    "actual_issued_quantity": row["actual_issued_quantity"],
                    "after_effective_quantity": row["effective_issued_quantity"],
                    "after_remaining_quantity": row["remaining_quantity"],
                    "after_state": row["state"],
                    "after_state_label": row["state_label"],
                    "highlight_danger": row["highlight_danger"],
                })
        preview_payload = {
            "ok": True,
            "company_id": company_id,
            "pricing_date": snapshot["pricing_date"],
            "revision": current["revision"],
            "source_revision": current["source_revision"],
            "before_estimates": current["estimates"],
            "after_estimates": merged_estimates,
            "changes": changes,
            "unacknowledged_alerts": after_view["unacknowledged_alerts"],
            "summary": after_view["summary"],
        }
        preview_hash = _hash({
            "company_id": company_id,
            "revision": current["revision"],
            "source_revision": current["source_revision"],
            "pricing_date": snapshot["pricing_date"],
            "next_section": next_section,
            "changes": changes,
        })
        return {**preview_payload, "preview_hash": preview_hash}, after_doc, snapshot, context

    def preview(self, company_id: str, body: dict) -> dict:
        _body(body, PREVIEW_FIELDS)
        with PRICING_LOCK:
            return self._preview(company_id, body)[0]

    def save(self, company_id: str, body: dict) -> dict:
        _body(body, PREVIEW_FIELDS | {"preview_hash", "confirm"})
        if body.get("confirm") is not True:
            raise ValueError("请先预览并明确确认保存手填开票预估。")
        with PRICING_LOCK:
            preview, after_doc, snapshot, context = self._preview(company_id, body)
            if body.get("preview_hash") != preview["preview_hash"]:
                raise _conflict("预览内容已变化或未确认，请重新预览；手填预估未保存。")
            current = self._view(snapshot, context["stock_state"], context)
            if {"estimates": current["estimates"], "acknowledged_diffs": current["acknowledged_diffs"]} == after_doc["stock_invoicing"]:
                return {**current, "changed": False}
            return self._write(context, snapshot, after_doc["stock_invoicing"])

    def acknowledge(self, company_id: str, body: dict) -> dict:
        _body(body, ACK_FIELDS)
        if body.get("confirm") is not True:
            raise ValueError("请明确确认已知晓当前数量核对差异。")
        requested = normalize_acknowledged(body.get("fingerprints"))
        if not requested:
            raise ValueError("请提供至少一条待确认的差异指纹。")
        with PRICING_LOCK:
            on = pricing_date(body.get("pricing_date", ""), default=True)
            current, snapshot, context = self._load(company_id, on)
            if (type(body.get("revision")) is not int
                    or body["revision"] != current["revision"]
                    or body.get("source_revision") != current["source_revision"]):
                raise _conflict("成本或核对状态已变化，请重新读取后再确认差异提示。")
            active_fps = {
                row["key"]: row["diff_fingerprint"]
                for row in current["items"]
                if row["diff_fingerprint"] is not None
            }
            for key, fp in requested.items():
                if active_fps.get(key) != fp:
                    raise _conflict("差异内容已变化，请重新查看最新核对结果后再确认。")
            visible_keys = {row["key"] for row in current["items"]}
            merged_ack = {
                k: fp for k, fp in current["acknowledged_diffs"].items()
                if k not in visible_keys or active_fps.get(k) == fp
            }
            merged_ack.update(requested)
            next_section = {
                "estimates": current["estimates"],
                "acknowledged_diffs": dict(sorted(merged_ack.items())),
            }
            if next_section["acknowledged_diffs"] == current["acknowledged_diffs"]:
                return {**current, "changed": False}
            return self._write(context, snapshot, next_section)
