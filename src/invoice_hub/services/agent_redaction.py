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

    def filter(self, payload: dict, level: str, denied_fields: list[str], *, preset=False) -> dict:
        view = RedactedView(self.key, own_names=set(), own_accounts=set())

        def collect(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if isinstance(item, (str, int)) and not isinstance(item, bool) and (any(word in str(key).lower() for word in
                            ("name", "seller", "buyer", "person", "account", "tax_id", "path", "销售方", "购买方", "税号", "姓名", "账号"))):
                        if item:
                            view.sensitive[str(item)] = "业务标识"
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)

        collect(payload)

        def walk(value, key="", summary=False):
            if isinstance(value, dict):
                result = {}
                for k, v in value.items():
                    k = str(k)
                    if k in denied_fields or (summary and k not in SUMMARY_KEYS):
                        continue
                    # Projection groups may use a party or project name as a key.
                    # Only machine field names remain literal in a redacted view.
                    alias = k if level == "full" or summary or k in FIELD_KEYS else view.ident(k, "分组")
                    result[alias] = walk(v, k, summary)
                return result
            if isinstance(value, list):
                return [] if summary else [walk(v, key) for v in value]
            if value is None or isinstance(value, bool):
                return value
            if isinstance(value, (int, float, Decimal)):
                if level == "full" or key in NUMERIC_KEYS or key in IDENTITY_KEYS:
                    return str(value) if isinstance(value, Decimal) else value
                return view.ident(str(value), "标识")
            if not isinstance(value, str):
                return None
            if summary:
                return value if key in NUMERIC_KEYS and NUMBER.fullmatch(value) else None
            if level == "full":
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
