"""Preview and initialize only the shared payroll declaration, without building vouchers."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from invoice_hub.bank.vouchers import build_tax_template
from invoice_hub.services.company_directory_guard import (
    create_empty_subdir,
    external_path_snapshot,
    subdir_snapshot,
)
from invoice_hub.services.company_files import DRAFT_WRITE_LOCK, write_state
from invoice_hub.services.company_payroll import TAX_FILE, PayrollError, _tax_state
from invoice_hub.services.company_vouchers import DRAFT_DIR


def _stale() -> PayrollError:
    return PayrollError("公司目录或申报数据已变化，请重新预览。", code="PAYROLL_TEMPLATE_STALE", status_code=409)


def _inspect(views, company_id: str) -> tuple[Path, dict, dict]:
    company = views._registry.get_company(company_id)["company"]
    views.require_local_source(company_id)
    root = Path(company["root_path"])
    ancestors, entry = external_path_snapshot(root)
    if entry[0] != "present" or company["root_status"] != "present":
        raise _stale()
    identity = subdir_snapshot(root, DRAFT_DIR)
    tax, revision = _tax_state(root)
    if tax is not None:
        for key in ("月度增值税", "季度税费", "已抵扣进项发票", "银行科目", "红字原票"):
            entries = tax.get(key, {})
            if not isinstance(entries, dict) or (key in {"月度增值税", "季度税费"}
                                                 and any(not isinstance(v, dict) for v in entries.values())):
                raise PayrollError("申报数据结构损坏，已保留原文件。", code="PAYROLL_TAX_UNREADABLE", status_code=409)
    if external_path_snapshot(root)[0] != ancestors or subdir_snapshot(root, DRAFT_DIR) != identity:
        raise _stale()
    exists = tax is not None
    action = "exists" if exists else "create"
    # 同内容的文件也可能来自另一家公司或替换后的目录，预览必须绑定路径和目录身份。
    binding = [company_id, ancestors, identity, action, exists, revision]
    return root, identity, {
        "ok": True, "company_id": company_id, "relative_path": f"{DRAFT_DIR}/{TAX_FILE}",
        "action": action, "tax_file": exists, "tax_revision": revision,
        "salary_months": sorted((tax or {}).get("工资明细", {})),
        "social_months": sorted((tax or {}).get("社保明细", {})),
        "preview_hash": hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest(),
    }


def preview(views, company_id: str) -> dict:
    return _inspect(views, company_id)[2]


def initialize(views, company_id: str, body: object) -> dict:
    token = body.get("preview_hash") if isinstance(body, dict) else None
    if (not isinstance(body, dict) or set(body) != {"preview_hash", "confirm"} or body.get("confirm") is not True
            or not isinstance(token, str) or not re.fullmatch("[0-9a-f]{64}", token)):
        raise PayrollError("请提交有效的预览标识并明确确认初始化。", code="PAYROLL_TEMPLATE_INVALID")

    # 与工资、社保和草稿生成串行，核对后到发布前不允许公司路径或服务器绑定切换。
    with DRAFT_WRITE_LOCK, views.source_binding_write_lock(), views._lock:
        root, identity, state = _inspect(views, company_id)
        if token != state["preview_hash"]:
            raise _stale()
        created = not state["tax_file"]
        revision = state["tax_revision"]
        if created:
            template = build_tax_template([])
            raw = json.dumps(template, ensure_ascii=False, indent=2).encode("utf-8")
            revision = hashlib.sha256(raw).hexdigest()
            try:
                create_empty_subdir(root, DRAFT_DIR, identity)
                write_state(root / DRAFT_DIR, TAX_FILE, template,
                            expected_identity=identity[DRAFT_DIR], create_only=True)
                if subdir_snapshot(root, DRAFT_DIR) != identity or _tax_state(root)[1] != revision:
                    raise ValueError("发布期间目录或文件已变化。")
            except (OSError, ValueError, NotImplementedError, PayrollError) as exc:
                raise PayrollError("无法安全新建申报数据，请重新预览核对。",
                                   code="PAYROLL_TEMPLATE_CREATE_CONFLICT", status_code=409) from exc
        return {
            "ok": True, "created": created, "tax_file": True, "tax_revision": revision,
            "salary_months": state["salary_months"], "social_months": state["social_months"],
            "voucher_created": False,
        }
