"""Gateway-only views; unknown strings fail closed rather than guessing their role."""
from __future__ import annotations

import json
import re
from collections import OrderedDict
from decimal import Decimal

from invoice_hub.bank.redaction import RedactedView
from invoice_hub.services.agent_policy import AgentError

NUMBER = re.compile(r"^-?\d+(?:\.\d+)?%?$")
DATE = re.compile(r"^\d{4}-\d{2}(?:-\d{2})?(?:T[\d:.+Z-]+)?$")
IDENTITY_KEYS = {"target_id", "company_id", "revision", "invoice_key", "key", "task_id", "id", "build_id"}
NUMERIC_KEYS = {"count", "total", "amount", "tax", "net_amount", "tax_amount", "gross_amount", "quantity",
    "page", "page_size", "pages", "total_pages", "invoice_count", "file_count", "row_count", "detail_count",
    "unique_invoice_count", "selected_count", "duplicate_count", "selected_file_count", "amount_sum",
    "价税合计", "税金", "金额(除税)", "数量", "单价(除税)", "平均单价(含税)", "税率", "开票金额"}
DATE_KEYS = {"date", "invoice_date", "period", "requested_at", "completed_at", "开票时间", "开票日期"}
SUMMARY_KEYS = NUMERIC_KEYS | {"stats", "totals", "counts", "summary", "amounts", "selected", "deduplicated"}
FIELD_KEYS = IDENTITY_KEYS | SUMMARY_KEYS | set("""ok status items detail rows invoice_number invoice_date date
    seller seller_name buyer buyer_name name tax_id account account_name account_number source_path watch_dir workspace
    path config_path runtime_dir workspace_dir state_dir remarks error code reason message kind type module
    project project_name specification unit price rate tax_rate file_name filename source_file period start end
    task_type requested_at completed_at choice agent_id tool company_id target_id inbound outbound accounts vouchers
    entries debit credit account_code account_id currency checks warnings errors mismatches data fields metadata
    result revision total_count selected_count unique_count has_more read_only generated_at available exists
    amount_excluding_tax amount_including_tax tax_amount gross_amount source_invoice_key""".split())


# Scope these field names to the TAX contracts. A note, insight or proposal may
# also carry content_md/title, but only public source records can expose them.
CALENDAR_PUBLIC_FIELDS = set("""calendar_id tax_item start_date end_date authority_code authority_name note
    source_url region_code region_label""".split())
PUBLIC_FIELDS = set("""doc_id title doc_no doc_no_norm authority_level source_type issuer publish_date effective_from
    effective_to effective_status region_code content_md raw_url official_url content_hash fetch_mode fetched_at
    expires_at tax_tags validity_label validity_note region_label source_id host last_online_ok_at last_checked_at
    relation_type affected_clauses label url""".split())
TAX_FIELDS = PUBLIC_FIELDS | CALENDAR_PUBLIC_FIELDS | set("""document mode scope degraded_reason notice official_total sort_scope sort_by
    cached pinned byte_size size_bytes stale attachments attachments_unavailable revision_alerts related_qa relations incoming
    outgoing insight linked_rules amendments_and_repeals source_status metadata note_id review_status related_docs
    stale_refs reasons missing_fields taxpayer_periods current_taxpayer_type current_taxpayer_label period_taxpayer_type
    taxpayer_type accounting_standard industry tax_types b8 limitations month tax_type source_kind trace_id
    one_sentence applicability_checklist action_steps pitfalls cpa_notes model_version prompt_version clause_ref
    missing source declared paid estimated estimate tax_total tax_basis closing_credit snapshot_id excludes rule_bundle
    form_mapping filing_deadline algorithm_id steps blockers explanation request_id preview expected_revision agent_source author_kind""".split())
TAX_TOOLS = {"invoicehub." + name for name in (
    "search_tax_kb", "get_tax_policy_full", "get_tax_calendar", "list_tax_notes", "get_tax_note", "get_company_tax_profile",
    "explain_tax_estimate", "propose_tax_note", "propose_tax_insight",
)}


class AgentRedactor:
    def __init__(self, key: bytes):
        self.key = key
        self.references: OrderedDict[str, str] = OrderedDict()

    def restore_path(self, value: str) -> str:
        if value.startswith("路径#"):
            try:
                return self.references[value]
            except KeyError:
                raise AgentError("STALE_REVISION", status_code=409) from None
        return value

    def filter(self, payload: dict, level: str, denied_fields: list[str], *, tool: str = "", preset: bool = False) -> dict:
        view = RedactedView(self.key, own_names=set(), own_accounts=set())

        def collect(value, root="", parent=""):
            if isinstance(value, dict):
                for key, item in value.items():
                    # Source names, 12366 authority names, and official policy attachment names are public metadata, not company names.
                    if tool == "invoicehub.search_tax_kb" and root == "source_status" and key == "name":
                        continue
                    if tool == "invoicehub.get_tax_policy_full" and root == "document" and parent == "attachments" and key == "name":
                        continue
                    if tool == "invoicehub.get_tax_calendar" and root == "items" and key == "authority_name":
                        continue
                    if tool == "invoicehub.get_company_tax_profile" and not root and key == "accounting_standard":
                        continue
                    if tool == "invoicehub.bank_layout_preview" and root == "mapping" and type(item) is int:
                        continue  # Column indexes are not account numbers.
                    if isinstance(item, (str, int)) and not isinstance(item, bool) and (any(word in str(key).lower() for word in
                            ("name", "seller", "buyer", "person", "account", "tax_id", "path", "销售方", "购买方", "税号", "姓名", "账号"))):
                        if item:
                            view.sensitive[str(item)] = "业务标识"
                    collect(item, root or key, key)
            elif isinstance(value, list):
                for item in value:
                    collect(item, root, parent)

        collect(payload)

        bank = tool == "invoicehub.bank_layout_preview"
        if bank:
            from invoice_hub.bank.layouts import FIELDS, pdf_layout
            bank_fields = set(FIELDS) | set(pdf_layout.META) | set(pdf_layout.RECEIPT)
            bank_keys = bank_fields | {"columns", "index", "mapping", "numeric", "date_like", "constant",
                                       "has_blanks", "verified", "blocked", "break_rows", "receipt"}
        tax = tool in TAX_TOOLS
        public_roots = {
            "invoicehub.search_tax_kb": {"items", "source_status"},
            "invoicehub.get_tax_policy_full": {"document", "relations", "revision_alerts", "related_qa", "amendments_and_repeals"},
            "invoicehub.get_tax_calendar": {"items", "region_code", "region_label", "source_url"},
        }.get(tool, set())

        def walk(value, key="", summary=False, root="", parent=""):
            if isinstance(value, dict):
                result = {}
                for k, v in value.items():
                    k = str(k)
                    if k in denied_fields or (summary and k not in SUMMARY_KEYS):
                        continue
                    # Projection groups may use a party or project name as a key.
                    # Only machine field names remain literal in a redacted view.
                    alias = k if level == "full" or summary or k in FIELD_KEYS or (tax and k in TAX_FIELDS) or (bank and k in bank_keys) else view.ident(k, "分组")
                    result[alias] = walk(v, k, summary, root or k, key)
                return result
            if isinstance(value, list):
                return [] if summary else [walk(v, key, root=root, parent=key) for v in value]
            if value is None or isinstance(value, bool):
                return value
            if isinstance(value, (int, float, Decimal)):
                if bank and (key in {"index", "break_rows"} or (root == "mapping" and key in bank_fields)):
                    return value
                if level == "full" or (tax and key in {"official_total", "byte_size", "size_bytes", "expected_revision"}) or key in NUMERIC_KEYS or key in IDENTITY_KEYS:
                    return str(value) if isinstance(value, Decimal) else value
                return view.ident(str(value), "标识")
            if not isinstance(value, str):
                return None
            if summary:
                return value if key in NUMERIC_KEYS and NUMBER.fullmatch(value) else None
            if level == "full":
                return value
            if bank and key == "fields" and value in bank_fields:
                return value
            if tax:
                if root in public_roots and (
                    key in PUBLIC_FIELDS
                    or (root == "source_status" and key == "name")
                    or (tool == "invoicehub.get_tax_policy_full" and root == "document" and parent == "attachments" and key == "name")
                    or (tool == "invoicehub.get_tax_calendar" and key in CALENDAR_PUBLIC_FIELDS)
                ):
                    return value
                if tool == "invoicehub.get_tax_calendar":
                    if key == "month" and DATE.fullmatch(value):
                        return value
                    if key == "notice":
                        return value
                if key in {"doc_id", "request_id", "content_hash"} and re.fullmatch(r"[0-9a-f]{24}|[0-9a-f]{32}|[0-9a-f]{64}", value):
                    return value
                if key == "note_id" and re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,63}", value):
                    return value
                if tool in {"invoicehub.get_company_tax_profile", "invoicehub.explain_tax_estimate"}:
                    if key == "code" and re.fullmatch(r"TAX_[A-Z_]+", value):
                        return value
                    if key == "algorithm_id" and value == "vat-general-manual-balance-v1":
                        return value
                    if key in {"month", "effective_from"} and DATE.fullmatch(value):
                        return value
                if key in {"mode", "scope", "sort_by", "sort_scope", "degraded_reason", "status", "review_status",
                           "effective_status", "reasons", "current_taxpayer_type", "period_taxpayer_type", "taxpayer_type",
                           "accounting_standard", "tax_type", "source_kind", "algorithm_id"} and re.fullmatch(r"[a-zA-Z_]{1,64}", value):
                    return value
                if key == "missing_fields" and value in {"地区码", "会计准则", "行业", "税费种认定", "纳税人身份"}:
                    return value
                if key == "current_taxpayer_label" and value in {"一般纳税人", "小规模纳税人", "未设置"}:
                    return value
            if key in IDENTITY_KEYS or (key in NUMERIC_KEYS and NUMBER.fullmatch(value)) or (key in DATE_KEYS and DATE.fullmatch(value)):
                # Identifier fields have fixed shapes; free text cannot masquerade as an ID.
                if key in IDENTITY_KEYS and not re.fullmatch(r"[a-zA-Z0-9_:.\-]{1,128}", value):
                    return view.ident(value, "标识")
                return value
            if "path" in key.lower() or "dir" in key.lower():
                alias = view.ident(value, "路径")
                if alias in self.references and self.references[alias] != value:
                    raise AgentError("REDACTION_BLOCKED")
                self.references[alias] = value
                self.references.move_to_end(alias)
                while len(self.references) > 1024:
                    self.references.popitem(last=False)
                return alias
            if any(w in key.lower() for w in ("name", "seller", "buyer", "销售方", "购买方", "姓名")):
                return view.name(value)
            if any(w in key.lower() for w in ("account", "tax_id", "tax_no", "税号", "识别号", "信用代码", "账号")):
                return view.ident(value, "标识")
            return view.free_text(value)

        if level == "summary_only":
            # Only structural aggregate keys survive: no detail arrays, free text, or dynamic party keys.
            if preset:
                # preset_summary already selected fixed keys. Reject unexpected strings, nested objects
                # and arrays rather than expanding the global summary vocabulary for all other tools.
                for key, value in payload.items():
                    if value is None or type(value) in (bool, int):
                        continue
                    if key != "total_amount" or not isinstance(value, str) or not re.fullmatch(r"-?\d+\.\d{2}", value):
                        raise AgentError("REDACTION_BLOCKED")
                result = {"summary": {k: v for k, v in payload.items() if k not in denied_fields}}
            else:
                result = {"summary": walk(payload, summary=True)}
            for key in ("target_id", "revision"):
                if key not in denied_fields and key in payload:
                    result[key] = payload[key]
        else:
            result = walk(payload)
        if level != "full" and view.scan([json.dumps(result, ensure_ascii=False)]):
            raise AgentError("REDACTION_BLOCKED")
        return result
