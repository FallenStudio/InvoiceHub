"""Deterministic, read-only checks for manually prepared invoice drafts.

This service binds selections and verifies browser read-back data. It never talks to the tax portal
or exposes an action that can issue, void, submit, or confirm an invoice.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

MAX_DRAFT_LINES = 500
MAX_COST_SELECTIONS = 500
MATCH_TOLERANCE = Decimal("0.01")
_DECIMAL_FIELDS = ("unit_price", "quantity", "amount")


class DraftSourceConflict(ValueError):
    """The selected COST-08 snapshot cannot be used. Require a fresh read."""


def _decimal(value: object, *, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field} 必须是有限十进制数。")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError(f"{field} 必须是有限十进制数。") from None
    if not number.is_finite() or number.copy_abs() >= Decimal("1e15") or number.as_tuple().exponent < -8:
        raise ValueError(f"{field} 超出支持的十进制范围。")
    return number


def _line_text(row: dict, field: str) -> str:
    value = row.get(field)
    if not isinstance(value, str):
        raise ValueError(f"明细字段 {field} 必须是文本。")
    return value


def _validate_line(row: object, *, index: int, expected: bool) -> dict:
    if not isinstance(row, dict):
        raise ValueError(f"第 {index + 1} 行不是对象。")
    if expected:
        category = row.get("official_short_cat")
        item_name = row.get("item_name")
        if not isinstance(category, str) or not category or not isinstance(item_name, str) or not item_name:
            raise ValueError(f"第 {index + 1} 行缺少官方分类简称或品名。")
        normalized = {
            "name": f"*{category}*{item_name}",
            "spec": _line_text(row, "spec"),
            "unit": _line_text(row, "unit"),
        }
    else:
        normalized = {
            "name": _line_text(row, "name"),
            "spec": _line_text(row, "spec"),
            "unit": _line_text(row, "unit"),
        }
    for field in _DECIMAL_FIELDS:
        normalized[field] = _decimal(row.get(field), field=f"第 {index + 1} 行 {field}")
    return normalized


def verify_draft_exact_match(
    expected_rows: object,
    actual_rows: object,
    *,
    expected_total: object,
    actual_total: object,
) -> dict:
    """Compare every draft row with exact identity fields and cent-bounded decimals.

    Names use the official ``*分类简称*品名`` composition and are compared with
    equality, never substring matching. Input ordering is preserved because browser
    read-back must correspond row-for-row to the prepared draft.
    """
    if not isinstance(expected_rows, list) or not isinstance(actual_rows, list):
        raise ValueError("expected_rows 和 actual_rows 必须是列表。")
    if not expected_rows or len(expected_rows) > MAX_DRAFT_LINES or len(actual_rows) > MAX_DRAFT_LINES:
        raise ValueError(f"发票明细必须为 1–{MAX_DRAFT_LINES} 行。")

    expected = [_validate_line(row, index=index, expected=True) for index, row in enumerate(expected_rows)]
    actual = [_validate_line(row, index=index, expected=False) for index, row in enumerate(actual_rows)]
    differences: list[dict] = []
    if len(expected) != len(actual):
        differences.append({"code": "line_count_mismatch", "expected": len(expected), "actual": len(actual)})

    for index, (want, got) in enumerate(zip(expected, actual, strict=False)):
        for field in ("name", "spec", "unit"):
            if want[field] != got[field]:
                differences.append({"code": f"{field}_mismatch", "line": index + 1,
                                    "expected": want[field], "actual": got[field]})
        for field in _DECIMAL_FIELDS:
            delta = abs(want[field] - got[field])
            if delta > MATCH_TOLERANCE:
                differences.append({"code": f"{field}_mismatch", "line": index + 1,
                                    "expected": str(want[field]), "actual": str(got[field]),
                                    "difference": str(delta)})

    wanted_total = _decimal(expected_total, field="expected_total")
    observed_total = _decimal(actual_total, field="actual_total")
    total_delta = abs(wanted_total - observed_total)
    if total_delta > MATCH_TOLERANCE:
        differences.append({"code": "total_mismatch", "expected": str(wanted_total),
                            "actual": str(observed_total), "difference": str(total_delta)})
    return {"ok": not differences, "tolerance": str(MATCH_TOLERANCE), "differences": differences}


def bind_draft_selections_to_cost_view(
    cost_view: object,
    selections: object,
    *,
    expected_revision: object,
    expected_source_revision: object,
) -> dict:
    """Bind selected draft quantities to a fresh COST-08 server read.

    The caller supplies only opaque row keys and quantities; item identity and
    available quantity are copied from the server-side view. This read-only
    preparation primitive does not issue, submit, or persist an invoice.
    """
    if not isinstance(cost_view, dict) or cost_view.get("ok") is not True:
        raise DraftSourceConflict("成本开票核对数据不可用，请重新读取。")
    if cost_view.get("complete") is not True:
        raise DraftSourceConflict("成本来源尚未完整核验，不能准备开票草稿。")
    if (type(expected_revision) is not int or type(expected_source_revision) is not str
            or expected_revision != cost_view.get("revision")
            or expected_source_revision != cost_view.get("source_revision")):
        raise DraftSourceConflict("成本或销项来源版本已变化，请重新读取后再准备草稿。")
    if not isinstance(selections, list) or not selections or len(selections) > MAX_COST_SELECTIONS:
        raise ValueError(f"拟开品目须为 1–{MAX_COST_SELECTIONS} 行。")

    source_items = cost_view.get("items")
    if not isinstance(source_items, list):
        raise ValueError("成本开票品目数据格式无效。")
    by_key = {}
    for row in source_items:
        key = row.get("key") if isinstance(row, dict) else None
        if not isinstance(key, str) or not key or key in by_key:
            raise DraftSourceConflict("成本视图品目标识缺失或重复，请重新核对。")
        by_key[key] = row
    seen: set[str] = set()
    lines: list[dict] = []
    for index, selection in enumerate(selections, start=1):
        if not isinstance(selection, dict) or set(selection) != {"key", "quantity"}:
            raise ValueError(f"第 {index} 行只能包含品目标识和拟开数量。")
        key = selection.get("key")
        if not isinstance(key, str) or key not in by_key or key in seen:
            raise ValueError(f"第 {index} 行品目标识无效、重复或已不在当前成本视图中。")
        seen.add(key)
        item = by_key[key]
        if item.get("batch_pending"):
            raise ValueError("该品目有待核销批次，请先核销或撤销占位。")
        if item.get("draft_confirmed"):
            raise ValueError("该品目有未核销的确认回执，请先核对销项实票。")
        if item.get("state") not in {"unissued", "estimate_only", "auto_reconciled"} or item.get("highlight_danger"):
            raise ValueError(f"{item.get('name') or '该品目'}存在已开/差异/异常状态，暂不能加入草稿。")
        # Do not let JSON float rounding turn an over-limit quantity into a valid one.
        raw = selection["quantity"]
        if type(raw) not in (int, str) or len(str(raw)) > 64:
            raise ValueError(f"第 {index} 行拟开数量须为整数或十进制文本。")
        quantity = _decimal(raw, field=f"第 {index} 行拟开数量")
        # COST-08 subtracts manual estimates from remaining_quantity for display, but
        # an estimate is not an issued invoice. For estimate_only rows, bind against
        # purchased quantity; otherwise a valid selected estimate would be double-subtracted.
        available_text = item.get("purchase_quantity") if item.get("state") == "estimate_only" else item.get("remaining_quantity")
        available = _decimal(available_text, field=f"第 {index} 行剩余可开数量")
        if quantity <= 0 or quantity > available:
            raise ValueError(f"{item.get('name') or '该品目'}拟开数量须大于 0 且不超过剩余可开数量。")
        lines.append({
            "source_key": key,
            "item_name": item.get("name"),
            "spec": item.get("spec") or "",
            "unit": item.get("unit") or "",
            "quantity": format(quantity, "f"),
            "available_quantity": format(available, "f"),
        })

    return {
        "company_id": cost_view.get("company_id"),
        "pricing_date": cost_view.get("pricing_date"),
        "revision": cost_view["revision"],
        "source_revision": cost_view["source_revision"],
        "lines": lines,
    }


class InvoicingAutomationService:
    """Read-only service facade binding plans to a fresh COST-08 view."""

    def __init__(self, stock_invoicing):
        self.stock_invoicing = stock_invoicing

    def prepare_cost_bound_selections(
        self,
        company_id: str,
        selections: object,
        *,
        revision: object,
        source_revision: object,
        pricing_date: str = "",
    ) -> dict:
        # Re-read COST-08 inside the service before binding selections. Caller-supplied
        # row identities or stale quantities must never become the source of truth.
        view = self.stock_invoicing.read(company_id, on=pricing_date)
        if not isinstance(view, dict) or view.get("company_id") != company_id:
            raise DraftSourceConflict("成本开票核对数据所属公司不匹配，请重新读取。")
        if pricing_date and view.get("pricing_date") != pricing_date:
            raise DraftSourceConflict("成本开票日期不匹配，请重新读取。")
        return bind_draft_selections_to_cost_view(
            view,
            selections,
            expected_revision=revision,
            expected_source_revision=source_revision,
        )
