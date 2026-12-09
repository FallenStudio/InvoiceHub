"""Deterministic, read-only checks for manually prepared invoice drafts.

This service only verifies browser read-back data. It never talks to the tax portal
or exposes an action that can issue, void, submit, or confirm an invoice.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation


MAX_DRAFT_LINES = 500
MATCH_TOLERANCE = Decimal("0.01")
_DECIMAL_FIELDS = ("unit_price", "quantity", "amount")


def _decimal(value: object, *, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field} 必须是有限十进制数。")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError(f"{field} 必须是有限十进制数。") from None
    if not number.is_finite() or abs(number) >= Decimal("1e15") or number.as_tuple().exponent < -8:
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

    for index, (want, got) in enumerate(zip(expected, actual)):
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
