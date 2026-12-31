"""Company-wide consistency & pending-review aggregation service (WS-17).

Aggregates three read-only diagnostic pillars for a registered company without modifying source
files or switching the active watch_dir:
1. Pending-review invoices across all invoice-role directories (missing fields, classification
   gaps/conflicts, and missing pretax/tax ledger exclusions) with direct review metadata.
2. Multi-format same-invoice consistency groups (PDF/OFD/XML field mismatches) across all
   invoice-role directories.
3. Bank statement consistency checks (balance chain breaks, opening/closing continuity, footer
   totals, period gaps/overlaps, duplicate rows, incomplete month controls, unrecognized files,
   and misfiled period folders) reusing ``company_bank`` / ``bank.checks`` / ``BankLayoutService``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from invoice_hub.extraction import is_valid_money
from invoice_hub.extraction.classification import CLASSIFICATION_STATUS_OK
from invoice_hub.services.company_same_number import INVOICE_DIR_KEYS
from invoice_hub.services.invoice_list import InvoiceListService

if TYPE_CHECKING:
    from invoice_hub.services.company_views import CompanyViewService

_BANK_ISSUE_CATEGORIES = {
    "ROW_BALANCE_MISMATCH": "balance",
    "CLOSING_MISMATCH": "balance",
    "DEBIT_TOTAL_MISMATCH": "footer",
    "CREDIT_TOTAL_MISMATCH": "footer",
    "ROW_OUT_OF_PERIOD": "period",
    "PERIOD_GAP": "continuity",
    "PERIOD_OVERLAP": "continuity",
    "OPENING_MISMATCH": "continuity",
    "BOOK_BANK_DIFFERENCE": "balance",
    "BOOK_DATE_NOT_COVERED": "continuity",
    "DUPLICATE_ROW": "duplicate",
    "MONTH_CONTROLS_INCOMPLETE": "baseline",
    "UNRECOGNIZED_FILE": "unrecognized",
    "RECOGNITION_UNAVAILABLE": "unrecognized",
}

_BANK_SEVERITY_RANK = {"错误": 0, "警告": 1, "提示": 2}


def _fallback_reasons(item: dict) -> tuple[list[str], list[str]]:
    """Compute review/ledger reasons even for remote snapshot items built by older projections."""
    existing_reasons = item.get("review_reasons")
    existing_ledger = item.get("ledger_warnings")
    if isinstance(existing_reasons, list) and isinstance(existing_ledger, list):
        return list(existing_reasons), list(existing_ledger)
    row = {
        "类型识别状态": item.get("classification_status", ""),
        "类型识别说明": item.get("classification_issue", ""),
        "销售方": item.get("seller", ""),
        "发票号码": item.get("invoice_number", ""),
        "开票金额": item.get("amount", ""),
        "除税价": item.get("pretax_amount", ""),
        "税金": item.get("tax_amount", ""),
    }
    return InvoiceListService._review_reasons(row, bool(item.get("duplicate")))


def _build_bank_consistency(views: CompanyViewService, company: dict, bound_roles: set[str]) -> dict:
    bank_ledger = views._bank_ledger(company, granularity="month", start="", end="")
    bank_dir = next((item for item in company["subdirs"] if item["key"] == "bank_flow_dir"), None)
    is_remote = "bank_flow_dir" in bound_roles
    bank_present = bool(bank_dir and bank_dir.get("status") == "present" and not is_remote)

    issues: list[dict] = []
    seen_issue_keys: set[tuple[str, str, str]] = set()

    def _add_issue(level: str, code: str, message: str, *, dir_key: str = "bank_flow_dir", file_name: str = "") -> None:
        key = (level, code, message)
        if key in seen_issue_keys:
            return
        seen_issue_keys.add(key)
        issues.append(
            {
                "level": level,
                "code": code,
                "category": _BANK_ISSUE_CATEGORIES.get(code, "balance"),
                "message": message,
                "dir_key": dir_key,
                "file_name": file_name,
            }
        )

    for raw in bank_ledger.get("issues") or []:
        _add_issue(
            str(raw.get("level") or "警告"),
            str(raw.get("code") or "BANK_ISSUE"),
            str(raw.get("message") or ""),
        )

    for check in bank_ledger.get("checks") or []:
        if not check.get("ok"):
            _add_issue("错误", str(check.get("code") or "BANK_CHECK_FAILED"), str(check.get("message") or ""))

    for account in bank_ledger.get("accounts") or []:
        label = str(account.get("label") or account.get("account_no") or "银行账户")
        for period in account.get("periods") or []:
            missing = list(period.get("missing_months") or [])
            if missing:
                _add_issue(
                    "错误",
                    "PERIOD_GAP",
                    f"{label} {period.get('period', '')} 缺少 {'、'.join(missing)} 对账单",
                )
            elif not period.get("ok"):
                _add_issue(
                    "错误",
                    "ROW_BALANCE_MISMATCH",
                    f"{label} {period.get('period', '')} 期初 + 收入 − 支出 ≠ 期末",
                )

    unrecognized_files: list[dict] = []
    unavailable_files: list[dict] = []
    broken_chain_files: list[dict] = []
    layout_total_files = 0
    recognition_complete = True
    layout_error = ""

    if bank_present:
        try:
            layout_index = views.bank_layouts.index(company["id"], files=True)
            recognition_complete = bool(layout_index.get("recognition_complete", True))
            files = list(layout_index.get("files") or [])
            layout_total_files = len(files)
            for item in files:
                rec = item.get("recognition") or {}
                kind = str(rec.get("kind") or "unrecognized")
                name = str(item.get("name") or "")
                file_ref = str(item.get("file_ref") or "")
                msg = str(rec.get("message") or "")
                if kind == "unrecognized":
                    unrecognized_files.append({"name": name, "file_ref": file_ref, "message": msg or "未匹配到内置或已确认银行版式"})
                    _add_issue("警告", "UNRECOGNIZED_FILE", f"{name}：未识别银行版式，请前往银行流水目录确认列映射", file_name=name)
                elif kind == "unavailable":
                    unavailable_files.append({"name": name, "file_ref": file_ref, "message": msg or "文件读取超限或待核对"})
                    _add_issue("警告", "RECOGNITION_UNAVAILABLE", f"{name}：{msg or '待核对（达到扫描上限或暂不可读）'}", file_name=name)
                if rec.get("chain_ok") is False:
                    breaks = list(rec.get("breaks") or [])
                    broken_chain_files.append(
                        {
                            "name": name,
                            "file_ref": file_ref,
                            "break_count": len(breaks),
                            "message": breaks[0].get("message", "") if breaks else msg,
                        }
                    )
                    if not any(i["file_name"] == name and i["category"] == "balance" for i in issues):
                        _add_issue(
                            "错误",
                            "ROW_BALANCE_MISMATCH",
                            f"{name}：逐笔余额链校验不成立（{len(breaks)} 处断点）",
                            file_name=name,
                        )
        except Exception as exc:
            layout_error = str(exc)
            _add_issue("错误", "BANK_LAYOUT_UNREADABLE", f"银行版式索引读取失败：{layout_error}")

    issues.sort(key=lambda item: (_BANK_SEVERITY_RANK.get(item["level"], 9), item["code"], item["message"]))
    error_count = sum(1 for item in issues if item["level"] == "错误")
    warning_count = sum(1 for item in issues if item["level"] == "警告")
    notice_count = sum(1 for item in issues if item["level"] == "提示")
    state = str(bank_ledger.get("state") or "missing_dir")
    checks_ok = bool(bank_ledger.get("checks_ok", state == "ok")) and error_count == 0 and len(unrecognized_files) == 0

    return {
        "dir_key": "bank_flow_dir",
        "dir_label": bank_dir["label"] if bank_dir else "银行流水",
        "remote": is_remote,
        "state": state,
        "message": str(bank_ledger.get("message") or ""),
        "checks_ok": checks_ok,
        "checks": list(bank_ledger.get("checks") or []),
        "accounts": list(bank_ledger.get("accounts") or []),
        "sources": bank_ledger.get("sources") or {"statements": 0, "receipts": 0, "unrecognized": []},
        "file_count": int(bank_ledger.get("file_count") or layout_total_files),
        "recognition_complete": recognition_complete,
        "layout_error": layout_error,
        "unrecognized_files": unrecognized_files,
        "unavailable_files": unavailable_files,
        "broken_chain_files": broken_chain_files,
        "issues": issues,
        "stats": {
            "issue_count": len(issues),
            "error_count": error_count,
            "warning_count": warning_count,
            "notice_count": notice_count,
            "unrecognized_count": len(unrecognized_files) + len(unavailable_files),
            "account_count": len(bank_ledger.get("accounts") or []),
        },
    }


def build_company_consistency(views: CompanyViewService, company_id: str, *, only_issues: bool = False) -> dict:
    """Build the unified company consistency & pending-review report (WS-17)."""
    company = views._registry.get_company(company_id)["company"]
    active_id = views.active_profile.id
    bindings = views.source_bindings(company_id)
    bound_roles = views.bound_source_roles(company_id)
    invoice_helper = views._active_invoices()

    pending_invoices: list[dict] = []
    all_format_groups: list[dict] = []
    directory_health: list[dict] = []
    needs_review_count = 0
    ledger_incomplete_count = 0

    for subdir in company["subdirs"]:
        if subdir.get("hidden"):
            continue
        key = subdir["key"]
        role = subdir.get("role") or key
        if role not in INVOICE_DIR_KEYS:
            continue
        view, profile, snapshot = views._invoice_source(company, key, active_id, bindings, check_freshness=True)
        remote = snapshot is not None
        editable = not remote and view.get("status") == "present"
        items = views._projection_items(view, profile, snapshot) if view.get("projection", {}).get("summary_exists") else []
        dir_needs_review = 0
        dir_duplicates = 0

        for item in items:
            if item.get("duplicate") or item.get("status") == "重复发票":
                dir_duplicates += 1
            reasons, ledger_warnings = _fallback_reasons(item)
            is_pending = item.get("status") == "待核对" or bool(reasons)
            is_ledger_incomplete = bool(ledger_warnings)
            if is_pending:
                dir_needs_review += 1
                needs_review_count += 1
            if is_ledger_incomplete:
                ledger_incomplete_count += 1
            if is_pending or is_ledger_incomplete:
                pending_invoices.append(
                    {
                        "dir_key": key,
                        "dir_label": view.get("label") or key,
                        "target_id": view.get("target_id") or "",
                        "remote": remote,
                        "editable": editable,
                        "severity": "error" if is_pending else "warning",
                        "invoice_key": str(item.get("invoice_key") or ""),
                        "source_file": item.get("source_file") or item.get("file_name") or "",
                        "source_path": item.get("source_path") or item.get("file_path") or "",
                        "file_type": item.get("file_type") or item.get("file_format") or "",
                        "invoice_number": item.get("invoice_number") or "",
                        "invoice_date": item.get("invoice_date") or "",
                        "seller": item.get("seller") or "",
                        "buyer": item.get("buyer") or "",
                        "amount": item.get("amount") or "",
                        "pretax_amount": item.get("pretax_amount") or "",
                        "tax_amount": item.get("tax_amount") or "",
                        "tax_rate": item.get("tax_rate") or "",
                        "invoice_type": item.get("invoice_type") or "",
                        "business_type": item.get("business_type") or "",
                        "classification_status": item.get("classification_status") or "",
                        "classification_issue": item.get("classification_issue") or "",
                        "status": item.get("status") or "",
                        "has_manual_override": bool(item.get("has_manual_override")),
                        "review_reasons": reasons,
                        "ledger_warnings": ledger_warnings,
                        "detail_url": item.get("detail_url") or "",
                    }
                )

        groups = invoice_helper._build_consistency_groups(items)
        for group in groups:
            all_format_groups.append(
                {
                    **group,
                    "dir_key": key,
                    "dir_label": view.get("label") or key,
                    "target_id": view.get("target_id") or "",
                    "remote": remote,
                    "editable": editable,
                }
            )

        directory_health.append(
            {
                "dir_key": key,
                "dir_label": view.get("label") or key,
                "role": role,
                "remote": remote,
                "status": view.get("status") or "",
                "freshness": view.get("freshness") or {},
                "summary_exists": bool(view.get("projection", {}).get("summary_exists")),
                "total": len(items),
                "needs_review": dir_needs_review,
                "duplicates": dir_duplicates,
            }
        )

    pending_invoices.sort(
        key=lambda item: (
            0 if item["severity"] == "error" else 1,
            item["dir_label"],
            item["invoice_date"] or "",
            item["source_file"],
        )
    )
    all_format_groups.sort(key=lambda group: (group["consistent"], group["dir_label"], group["invoice_number"], group["pair_key"]))
    format_mismatch_count = sum(1 for group in all_format_groups if not group["consistent"])
    format_consistent_count = len(all_format_groups) - format_mismatch_count
    visible_groups = [group for group in all_format_groups if not group["consistent"]] if only_issues else all_format_groups

    bank_consistency = _build_bank_consistency(views, company, bound_roles)

    period_checks: list[dict] = []
    misfiled_period_count = 0
    for check_key, check_label in (("bank_flow_dir", "银行流水"), ("input_deduction_dir", "进项抵扣")):
        subdir = next((item for item in company["subdirs"] if item["key"] == check_key and not item.get("hidden")), None)
        if not subdir or subdir.get("status") != "present" or check_key in bound_roles:
            continue
        try:
            checked = views.period_folders(company_id, check_key)
            mismatched_items = [
                item
                for item in (checked.get("items") or [])
                if item.get("status") in {"mismatch", "outside"}
            ]
            mismatched = int(checked.get("mismatched") or 0)
            misfiled_period_count += mismatched
            period_checks.append(
                {
                    "dir_key": check_key,
                    "dir_label": subdir.get("label") or check_label,
                    "mismatched": mismatched,
                    "outside": sum(1 for item in mismatched_items if item.get("status") == "outside"),
                    "items": mismatched_items[:20],
                    "error": "",
                }
            )
        except Exception as exc:
            period_checks.append(
                {
                    "dir_key": check_key,
                    "dir_label": subdir.get("label") or check_label,
                    "mismatched": 0,
                    "outside": 0,
                    "items": [],
                    "error": str(exc),
                }
            )

    stale_directory_count = sum(
        1
        for item in directory_health
        if item["freshness"].get("state") in {"stale", "never_built", "unknown"}
    )
    bank_attention = bank_consistency["stats"]["error_count"] + bank_consistency["stats"]["warning_count"]
    total_attention_count = len(pending_invoices) + format_mismatch_count + bank_attention + misfiled_period_count

    return {
        "ok": True,
        "company_id": company_id,
        "company_name": company["name"],
        "only_issues": bool(only_issues),
        "summary": {
            "pending_invoice_count": len(pending_invoices),
            "needs_review_invoice_count": needs_review_count,
            "ledger_incomplete_count": ledger_incomplete_count,
            "format_group_total": len(all_format_groups),
            "format_consistent_count": format_consistent_count,
            "format_mismatch_count": format_mismatch_count,
            "bank_state": bank_consistency["state"],
            "bank_checks_ok": bank_consistency["checks_ok"],
            "bank_issue_count": bank_consistency["stats"]["issue_count"],
            "bank_error_count": bank_consistency["stats"]["error_count"],
            "bank_warning_count": bank_consistency["stats"]["warning_count"],
            "bank_unrecognized_count": bank_consistency["stats"]["unrecognized_count"],
            "misfiled_period_count": misfiled_period_count,
            "stale_directory_count": stale_directory_count,
            "total_attention_count": total_attention_count,
        },
        "pending_invoices": pending_invoices,
        "format_groups": visible_groups,
        "directory_health": directory_health,
        "bank_consistency": bank_consistency,
        "period_checks": period_checks,
    }


__all__ = ["build_company_consistency", "is_valid_money", "CLASSIFICATION_STATUS_OK"]
