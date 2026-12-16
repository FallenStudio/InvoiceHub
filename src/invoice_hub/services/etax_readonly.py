"""Company-local e-tax evidence. No browser, online provider or filing operations."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import stat
import unicodedata
from copy import deepcopy
from datetime import date
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from invoice_hub.bank.salary import confirmed_details
from invoice_hub.bookkeeping.repository import bookkeeping_write_lock
from invoice_hub.services import company_payroll, company_tax, company_vouchers
from invoice_hub.services.company_costs import _unique_object
from invoice_hub.services.company_directory_guard import (
    create_empty_subdir,
    directory_entry,
    subdir_snapshot,
)
from invoice_hub.services.company_files import (
    DRAFT_WRITE_LOCK,
    read_relative,
    write_state,
)
from invoice_hub.services.company_registry import CompanyRegistryError

LIMIT = 2 * 1024 * 1024
DRAFT = "做账草稿"
STAGE = "电税只读暂存.json"
DECL = company_payroll.TAX_FILE
TAX = company_tax.TAX_FILE
JOURNAL = ".电税回写中.json"
ACTIONS = "确认 提交 申报 更正 作废 缴款 退税 开具 签收 签订 注销 授权".split()
FORBIDDEN = "发件邮箱设置 发件邮箱授权码 开用票授权管理 发件服务器地址".split()
RED_MODULES = ("税费缴纳 出口免税 稽查案件管理 跨区域涉税事项管理 对外支付综合办税 "
               "互联网平台企业涉税信息报送 综合信息报告 其他事项申请 统计签字 发票额度调整申请 "
               "三方协议 税务文书送达确认 我要缴款 我要退税 注销勾选 海关缴款书双方确认").split()
MATRIX: dict[str, Any] = {
    "green": {
        "/loginb/": "信用、征期、提醒、待办前三列、政策公告",
        "/szzh/": "身份、信用、试算与属期文本",
        "/szzh/zhcx": "纳税人、申报、缴退、财报、优惠、证明、欠税、违法、信用、定额与文书查询",
        "/szzh/dailyTaxManage": "历史算税、企税计税凭证查询",
        "/invoice-business": "额度、蓝红票、用票、异常概览、查验、收票箱及官方清单导出",
        "prefiling_form": "人工打开的草稿只读栏次",
    },
    "yellow": ["蓝红字草稿", "入账标识清册", "长期资产核对", "未开票凭证清单", "开票信息维护参考"],
    "red": FORBIDDEN + RED_MODULES,
}
CREDENTIALS = "password passwd pwd cookie token authorization secret authcode 验证码 授权码 密码 sessionid bearer apikey accesskey credential csrf 短信码 口令".split()

# These are read-only descriptions, not controls. Only their exact text leaves
# under the top-level snapshots object are exempt from the short action-word
# substring check, so control wrappers cannot spoof an evidence suffix.
EVIDENCE_PATHS = (
    ("taxpayer_profile", "tax_types"),
    ("taxpayer_profile", "qualifications"),
    ("taxpayer_profile", "credit_grade"),
    ("taxpayer_profile", "filing_window"),
    ("taxpayer_profile", "todos", "item"),
    ("taxpayer_profile", "todos", "period"),
    ("abnormal_invoices", "reason"),
    ("postfiling_receipts", "financial_receipts"),
    ("postfiling_receipts", "income_certificates"),
    ("postfiling_receipts", "taxes", "<tax_type>", "receipt_id"),
    ("postfiling_receipts", "social", "insurance"),
)


class EtaxError(Exception):
    def __init__(self, code="ETAX_CONFLICT", status=409):
        self.code, self.status = code, status


def normalized(text):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", text).casefold())


HARD_WORDS = tuple(normalized(word) for word in CREDENTIALS + MATRIX["red"])
ACTION_WORDS = tuple(normalized(word) for word in ACTIONS)
ACTION_SET = frozenset(ACTION_WORDS)


def is_evidence(path):
    if not path or path[0] != "snapshots":
        return False
    relative = path[1:]
    for pattern in EVIDENCE_PATHS:
        if len(relative) == len(pattern) and all(
                (key in company_tax.TAX_TYPES) if expected == "<tax_type>" else expected == key
                for expected, key in zip(pattern, relative, strict=True)):
            return True
    return False


def guard(value, depth=0, path=()):
    if depth > 16:
        raise EtaxError("ETAX_INVALID", 422)
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "identity_switched" and item is True:
                raise EtaxError("ETAX_IDENTITY_SWITCHED")
            if isinstance(key, str):
                key_text = normalized(key)
                if (any(word in key_text for word in HARD_WORDS)
                        or any(word in key_text for word in ACTION_WORDS)):
                    raise EtaxError("ETAX_FORBIDDEN", 422)
            guard(item, depth + 1, path + (str(key),))
    elif isinstance(value, list):
        for item in value:
            guard(item, depth + 1, path)
    elif isinstance(value, str):
        text = normalized(value)
        if any(word in text for word in HARD_WORDS):
            raise EtaxError("ETAX_FORBIDDEN", 422)
        if text in ACTION_SET or (not is_evidence(path) and any(word in text for word in ACTION_WORDS)):
            raise EtaxError("ETAX_FORBIDDEN", 422)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


def decimal_text(value):
    Decimal(value)
    return value


def valid_date(value):
    date.fromisoformat(value)
    return value


def tax_type(value):
    if value not in company_tax.TAX_TYPES:
        raise ValueError
    return value


Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Month = Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), AfterValidator(company_tax._month)]
Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(valid_date)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160, pattern=r"^[^\x00-\x1f\x7f]+$")]
Money = Annotated[str, Field(pattern=r"^[0-9]{1,16}(\.[0-9]{1,2})?$"), AfterValidator(decimal_text)]
Signed = Annotated[str, Field(pattern=r"^-?[0-9]{1,16}(\.[0-9]{1,2})?$"), AfterValidator(decimal_text)]
Count = Annotated[str, Field(pattern=r"^[0-9]{1,12}$"), AfterValidator(decimal_text)]
Rate = Annotated[str, Field(pattern=r"^(0(\.[0-9]{1,8})?|1(\.0{1,8})?)$"), AfterValidator(decimal_text)]
TaxType = Annotated[str, AfterValidator(tax_type)]


class Todo(Strict):
    item: Text
    period: Text | None
    deadline: Day | None


class Profile(Strict):
    period: Month
    taxpayer_type: Literal["general", "small_scale"] | None
    tax_types: list[Text] | None
    qualifications: list[Text] | None
    credit_grade: Text | None
    filing_window: Text | None
    todos: list[Todo] | None


class Export(Strict):
    format: Literal["xlsx", "xls", "xml", "pdf", "zip"]
    sha256: Hash
    rows: Count | None


class Totals(Strict):
    amount: Signed | None = None
    tax: Signed | None
    count: Count | None


class Issued(Strict):
    period: Month
    blue: Totals
    red: Totals
    exports: list[Export]


class Deduction(Strict):
    period: Month
    selectable: Totals
    confirmed: Totals
    exports: list[Export]


class Flag(Strict):
    period: Month
    invoice_number: Annotated[str, Field(pattern=r"^[0-9]{8,20}$")]
    invoice_date: Day
    seller_hash: Hash
    amount: Signed | None
    tax: Signed | None
    reason: Text
    resolved: bool = False


class Form(Strict):
    period: Month
    tax_type: TaxType
    output_tax: Signed | None
    input_tax: Signed | None
    deductible_tax: Signed | None
    transfer_out: Signed | None
    opening_credit: Money | None
    closing_credit: Money | None
    payable: Signed | None
    output_sales: Signed | None = None
    input_amount: Signed | None = None


class Quota(Strict):
    period: Month
    available: Money | None
    total: Money | None

    @model_validator(mode="after")
    def bounds(self):
        if self.available and self.total and Decimal(self.available) > Decimal(self.total):
            raise ValueError
        return self


class Side(Strict):
    due: Money | None
    count: Count | None = None
    wage: Money | None = None
    base: Money | None = None
    rate: Rate | None = None


class Insurance(Strict):
    insurance: Text
    unit: Side
    personal: Side
    total: Money | None = None

    @model_validator(mode="after")
    def balance(self):
        if self.total and self.unit.due and self.personal.due:
            if Decimal(self.total) != Decimal(self.unit.due) + Decimal(self.personal.due):
                raise ValueError
        return self


class Receipt(Strict):
    declared: Money | None = None
    paid: Money | None = None
    refunded: Money | None = None
    receipt_id: Text


class Postfiling(Strict):
    period: Month
    taxes: dict[TaxType, Receipt]
    social: list[Insurance] | None = Field(default=None, min_length=1)
    financial_receipts: list[Text] = Field(default_factory=list)
    income_certificates: list[Text] = Field(default_factory=list)


class Snapshots(Strict):
    taxpayer_profile: Profile | None = None
    issued_overview: Issued | None = None
    abnormal_invoices: list[Flag] | None = None
    deduction_overview: Deduction | None = None
    prefiling_form: Form | None = None
    postfiling_receipts: Postfiling | None = None
    credit_quota: Quota | None = None

    @model_validator(mode="after")
    def supplied(self):
        if any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError
        flags = self.abnormal_invoices or []
        if len({row.invoice_number for row in flags}) != len(flags):
            raise ValueError
        return self


class State(Strict):
    version: int = Field(ge=1, le=1)
    revision: int = Field(ge=1)
    subject_fingerprint: Hash
    snapshots: Snapshots


class RequestData(Strict):
    subject_fingerprint: Hash
    identity_switched: bool = False


class Bind(RequestData):
    revision: int = Field(ge=0)
    confirm: bool


class Stage(RequestData):
    revision: int = Field(ge=0)
    snapshots: Snapshots


class Compare(RequestData):
    period: Month


class Confirm(RequestData):
    preview_hash: Hash
    tax_revision: int = Field(ge=0)
    declaration_revision: Hash
    confirm: bool


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def packed(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode()


def signature(data):
    return digest(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode())


def read(root, name):
    try:
        if not stat.S_ISREG((root / name).lstat().st_mode):
            raise EtaxError()
        return read_relative(root, name, LIMIT)
    except FileNotFoundError:
        return None


def decode(raw):
    data = json.loads(raw, object_pairs_hook=_unique_object)
    if not isinstance(data, dict):
        raise ValueError
    packed(data)
    return data


def write_raw(root, name, raw, *, expected_identity=None):
    identity = directory_entry(root)
    if identity[0] != "present" or Path(name).name != name or (expected_identity is not None and identity != expected_identity):
        raise ValueError("公司目录不可用。")
    if len(raw) > LIMIT:
        raise ValueError("状态文件超过上限。")
    temporary = f".{name}.{secrets.token_hex(8)}.tmp"
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW) if os.open in os.supports_dir_fd else None
    try:
        if descriptor is not None:
            info = os.fstat(descriptor)
            if identity != ["present", [info.st_dev, info.st_ino]]:
                raise ValueError("公司目录身份已变化，未写入。")
        options = {"dir_fd": descriptor} if descriptor is not None else {}
        path = temporary if descriptor is not None else root / temporary
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600, **options)
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        if directory_entry(root) != identity:
            raise ValueError("公司目录身份已变化，未写入。")
        # Replace relative to the verified directory handle, as write_state does,
        # so a last-moment root swap cannot redirect the backup.
        if descriptor is not None:
            os.replace(temporary, name, src_dir_fd=descriptor, dst_dir_fd=descriptor)
        else:
            os.replace(root / temporary, root / name)
    finally:
        try:
            if descriptor is not None:
                os.unlink(temporary, dir_fd=descriptor)
            else:
                (root / temporary).unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        if descriptor is not None:
            os.close(descriptor)


def snapshot(root):
    identity = subdir_snapshot(root, DRAFT)
    if identity["."][0] != "present" or identity[DRAFT][0] not in ("missing", "present"):
        raise EtaxError()
    return identity


def load(root, identity):
    raw = read(root, f"{DRAFT}/{STAGE}") if identity[DRAFT][0] == "present" else None
    if raw is None:
        return {"revision": 0, "subject_fingerprint": None, "snapshots": {}, "version": 1}
    data = decode(raw)
    try:
        guard(data)
    except EtaxError:
        raise EtaxError("ETAX_STATE_UNREADABLE") from None
    State.model_validate(data)
    return data


def difference(prefiling, book):
    if prefiling is None or book is None:
        return dict(prefiling_value=prefiling, book_value=book, diff=None, matched=None, status="needs_review")
    delta = Decimal(prefiling) - Decimal(book)
    return dict(prefiling_value=prefiling, book_value=book, diff=f"{delta:.2f}",
                matched=not delta, status="different" if delta else "matched")


def local_references(cache):
    # The normal provider can contact public sites. Even a cache miss must not
    # initialize a database or send invoice details outside this process.
    try:
        rows = cache.search("异常凭证", filters={}, limit=5, readonly=True)
        return [{key: row[key] for key in ("doc_key", "title", "authority_level", "effective_status")} for row in rows]
    except (sqlite3.Error, OSError, ValueError):
        return []


def compare_prefiling_vs_books(views, cache, company_id, root, snapshots, period):
    form = snapshots.get("prefiling_form")
    if not form or form["period"] != period:
        raise EtaxError("ETAX_FORM_MISSING")
    ledger = views.company_ledger(company_id, granularity="month", start=period, end=period, include_bank=False)
    check = views.compare(company_id, "cost_invoice_dir", "input_deduction_dir", start=period, end=period)
    index = company_vouchers.draft_index(root)
    draft = next((row for row in index["months"] if row["month"] == period), None)
    books = {}
    for side in ("input", "output"):
        bucket = ledger["totals"][side]
        if bucket["count"] and not ledger["excluded_count"][side]:
            books[side + "_tax"] = bucket["tax"]
            if form["tax_type"] == "vat":
                books["output_sales" if side == "output" else "input_amount"] = bucket["pretax"]
    # WS-07 skips missing amounts in its subtotal. An incomplete list cannot
    # establish a zero, even when every known row contributes zero.
    selected = check.get("matched", []) + check.get("list_only", [])
    current = next((row for row in check.get("periods", []) if row["period"] == period), None)
    if (check.get("state") == "ok" and current and current["list_rows"] and not check["duplicates"]
            and all(c["ok"] for c in check["checks"] if c["code"].startswith("list_total:"))
            and all(row.get("有效抵扣税额") is not None for row in selected)
            and not any(w["code"] in {"taxpayer_varies", "unrecognized"} for w in check["warnings"])):
        books["deductible_tax"] = current["deductible_tax"]
    numbers = {side: {row["invoice_number"] for row in check.get("records", {}).get(side, [])}
               for side in ("a", "b")}
    # A missing monthly list makes compare() omit BOTH record sets. Cost
    # membership can still be established independently from the projection.
    unresolved = [row for row in snapshots.get("abnormal_invoices", []) if not row.get("resolved")]
    if unresolved and any(row["invoice_number"] not in numbers["a"] for row in unresolved):
        if ledger["sources"]["input"]["status"] == "present":
            costs = views.directory_invoices(company_id, "cost_invoice_dir")
            numbers["a"].update(row.get("invoice_number") for row in costs["items"])
    flags = [{"invoice_number": flag["invoice_number"], "period": flag["period"], "reason": flag["reason"],
              "cost_match": flag["invoice_number"] in numbers["a"],
              "deduction_match": flag["invoice_number"] in numbers["b"]}
             for flag in unresolved]
    # Face VAT cannot support a comparison against an unrelated tax. Draft
    # counts alone never establish a transfer, balance or amount payable.
    if form["tax_type"] != "vat":
        books.clear()
    else:
        declaration = read(root, f"{DRAFT}/{DECL}")
        if declaration is not None:
            monthly = decode(declaration).get("月度增值税", {})
            if not isinstance(monthly, dict) or not isinstance(monthly.get(period, {}), dict):
                raise EtaxError()
            vat = monthly.get(period, {})
            payable = vat.get("应纳增值税")
            if vat.get("状态") == "已申报" and isinstance(payable, str) and company_tax.AMOUNT.fullmatch(payable):
                books["payable"] = f"{Decimal(payable):.2f}"
    refs = local_references(cache) if flags else []
    warnings = [*ledger.get("warnings", []), *check.get("warnings", [])]
    for side, label in (("input", "进项"), ("output", "销项")):
        undated = ledger.get("undated", {}).get(side, {})
        if undated.get("count"):
            warnings.append({"code": "undated_invoices", "direction": side,
                             "message": f"{label}有 {undated['count']} 张日期未识别的发票，未计入所属期合计。"})
    return {
        "period": period, "tax_type": form["tax_type"],
        "fields": {k: difference(v, books.get(k)) for k, v in form.items() if k not in {"period", "tax_type"}},
        "draft": draft, "draft_status": "needs_review" if index["index_errors"] else "generated" if draft else "未生成",
        "deduction_blocked": bool(flags), "risk_level": "red" if flags else "needs_review",
        "flags": flags, "blockers": [{"code": "ABNORMAL_INVOICE_RED_FLAG",
                                    "message": "异常凭证未解除，阻断抵扣，请人工核实转出与留存证据。"}] if flags else [],
        "warnings": warnings,
        "references": refs, "cache_hint": "仅检索本地缓存" if refs else "未关联本地缓存条目，未联网",
        "notice": "调表与正式申报完全由人工完成",
    }


def targets(root):
    tax_raw = read(root, TAX)
    decl_raw = read(root, f"{DRAFT}/{DECL}")
    tax = decode(tax_raw) if tax_raw is not None else {"version": 1, "revision": 0, "months": {}}
    if company_tax.CompanyTaxService._state(root) != tax:
        raise EtaxError()
    declaration = decode(decl_raw) if decl_raw is not None else {}
    company_payroll._confirmed_details(declaration)
    confirmed_details(declaration)
    for key in ("月度增值税", "季度税费", "已抵扣进项发票", "电税回写回执"):
        if not isinstance(declaration.get(key, {}), dict):
            raise EtaxError()
    for key in ("月度增值税", "季度税费"):
        if not all(isinstance(row, dict) for row in declaration.get(key, {}).values()):
            raise EtaxError()
    for key, value in declaration.get("电税回写回执", {}).items():
        if not all(isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s) for s in (key, value)):
            raise EtaxError()
    return tax, declaration, tax_raw, decl_raw


def changes_for(post, tax, declaration):
    period = post.period
    changes = []
    for kind, receipt in post.taxes.items():
        values = {key: f"{Decimal(v):.2f}" for key in ("declared", "paid") if (v := getattr(receipt, key)) is not None}
        if not values:
            continue
        month = tax["months"].setdefault(period, {})
        before = month.get(kind, {})
        # Null evidence never erases a manual value. Refunds cannot be netted
        # against paid without an explicit B8 refund field.
        source = "电税回执 " + receipt.receipt_id
        if any(before.get(k) is not None and k not in values for k in ("declared", "paid")):
            source = before["source"] + " / " + source
            if len(source) > 200:
                raise EtaxError("ETAX_SOURCE_TOO_LONG")
        after = {"declared": None, "paid": None, "assessment": None, **before, **values, "source": source}
        company_tax._record(after, kind)
        for key in (*values, "source"):
            if before.get(key) != after[key]:
                changes.append(dict(path=[TAX, period, kind, key], before=before.get(key), after=after[key]))
        month[kind] = after
    if post.social:
        if any(row.unit.due is None or row.personal.due is None for row in post.social):
            raise EtaxError("ETAX_INCOMPLETE_SOCIAL")
        rows = [row.model_dump() for row in post.social]
        details = declaration.setdefault("社保明细", {})
        entry = {"来源": "电税应缴明细", "险种明细": rows}
        for side, label in (("unit", "单位部分"), ("personal", "个人部分")):
            entry[label] = f"{sum(Decimal(row[side]['due']) for row in rows):.2f}"
        if details.get(period) != entry:
            changes.append(dict(path=[DECL, "社保明细", period], before=details.get(period), after=entry))
        details[period] = entry
        company_payroll._confirmed_details(declaration)
    if not changes:
        raise EtaxError("ETAX_NO_CHANGES")
    return changes


def plan(root, company_id, state, identity):
    raw = state["snapshots"].get("postfiling_receipts")
    if not raw:
        raise EtaxError("ETAX_RECEIPTS_MISSING")
    post = Postfiling.model_validate(raw)
    tax, declaration, tax_raw, decl_raw = targets(root)
    receipts = declaration.setdefault("电税回写回执", {})
    key = signature([state["subject_fingerprint"], post.model_dump(exclude={"financial_receipts", "income_certificates"})])
    if key in receipts:
        raise EtaxError("ETAX_ALREADY_APPLIED")
    changes = changes_for(post, tax, declaration)
    tax_changed = any(change["path"][0] == TAX for change in changes)
    preview = {"tax_revision": tax["revision"], "declaration_revision": digest(decl_raw or b""),
               "changes": changes, "receipt": key}
    # Bind both byte streams and directory identities, even for a manual edit
    # which failed to advance the B8 revision.
    preview["preview_hash"] = signature([company_id, identity, state, digest(tax_raw or b""), preview])
    receipts[key] = preview["preview_hash"]
    if tax_changed:
        tax["revision"] += 1
    if max(len(packed(data)) for data in (tax, declaration)) > LIMIT:
        raise EtaxError("ETAX_SIZE_LIMIT", 413)
    return preview, tax, declaration, tax_raw, decl_raw


def publish(root, identity, state, prepared):
    preview, tax, declaration, tax_raw, decl_raw = prepared
    draft = root / DRAFT
    journal = draft / JOURNAL
    backup = root / ".电税原税费记录.bak"
    tax_changed = any(change["path"][0] == TAX for change in preview["changes"])

    def verify(expected):
        if (snapshot(root) != identity or load(root, identity) != state or read(root, TAX) != expected
                or read(root, f"{DRAFT}/{DECL}") != decl_raw):
            raise EtaxError()

    verify(tax_raw)
    if os.path.lexists(backup) or os.path.lexists(journal):
        raise EtaxError("ETAX_RECOVERY_REQUIRED")
    # Two renames cannot be a single filesystem transaction. Keep an exact
    # byte copy of the original until the declaration (including the receipt)
    # commits. A plain file works on filesystems without hard links. On
    # interruption leave a marker so the next request cannot replay blindly.
    write_state(draft, JOURNAL, {"preview_hash": preview["preview_hash"], "tax_before": digest(tax_raw or b""),
                                 "tax_after": digest(packed(tax)) if tax_changed else digest(tax_raw or b""),
                                 "declaration_before": preview["declaration_revision"],
                                 "declaration_after": digest(packed(declaration))}, expected_identity=identity[DRAFT])
    backed_up = False
    try:
        if tax_changed:
            if tax_raw is not None:
                write_raw(root, backup.name, tax_raw, expected_identity=identity["."])
                backed_up = True
                if read(root, backup.name) != tax_raw:
                    raise EtaxError("ETAX_RECOVERY_REQUIRED")
            verify(tax_raw)
            write_state(root, TAX, tax, expected_identity=identity["."])
            verify(packed(tax))
        write_state(draft, DECL, declaration, expected_identity=identity[DRAFT])
    except Exception:
        if snapshot(root) != identity or read(root, f"{DRAFT}/{DECL}") != decl_raw:
            raise EtaxError("ETAX_RECOVERY_REQUIRED") from None
        current = read(root, TAX)
        if tax_changed and current == packed(tax):
            if tax_raw is None:
                (root / TAX).unlink()
            elif backed_up and read(root, backup.name) == tax_raw:
                os.replace(backup, root / TAX)
                backed_up = False
            else:
                raise EtaxError("ETAX_RECOVERY_REQUIRED") from None
        elif current != tax_raw:
            raise EtaxError("ETAX_RECOVERY_REQUIRED") from None
        if backed_up:
            backup.unlink()
        journal.unlink()
        raise
    if snapshot(root) != identity:
        raise EtaxError("ETAX_RECOVERY_REQUIRED")
    if backed_up:
        backup.unlink()
    journal.unlink()
    return {"receipt": preview["receipt"], "tax_revision": tax["revision"],
            "declaration_revision": digest(packed(declaration))}


class EtaxReadonlyService:
    def __init__(self, views, tax_kb):
        self.views = views
        self.cache = tax_kb.cache

    def context(self, company_id):
        self.views.require_local_source(company_id)
        company = self.views._registry.get_company(company_id)["company"]
        root = self.views._company_root(company)
        identity = snapshot(root)
        if identity[DRAFT][0] == "present" and os.path.lexists(root / DRAFT / JOURNAL):
            raise EtaxError("ETAX_RECOVERY_REQUIRED")
        return root, identity, load(root, identity)

    def execute(self, company_id, operation, body):
        guard(body)
        try:
            root, identity, state = self.context(company_id)
            if operation == "state":
                decl = read(root, f"{DRAFT}/{DECL}") if identity[DRAFT][0] == "present" else None
                receipts = decode(decl).get("电税回写回执", {}) if decl is not None else {}
                if not isinstance(receipts, dict):
                    raise EtaxError()
                return {**state, "applied_previews": [v for v in receipts.values()
                                                      if isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)]}
            if operation != "bind" and (not state["subject_fingerprint"]
                                        or body.get("subject_fingerprint") != state["subject_fingerprint"]):
                raise EtaxError("ETAX_SUBJECT_FINGERPRINT_MISMATCH")
            model = {"bind": Bind, "snapshots": Stage, "prefiling": Compare,
                     "preview": RequestData, "confirm": Confirm}[operation]
            try:
                req = model.model_validate(body)
                if isinstance(req, (Bind, Confirm)) and not req.confirm:
                    raise ValueError
                if isinstance(req, Stage) and not req.snapshots.model_fields_set:
                    raise ValueError
            except ValueError:
                raise EtaxError("ETAX_INVALID", 422) from None
            if operation == "prefiling":
                result = compare_prefiling_vs_books(self.views, self.cache, company_id, root, state["snapshots"], req.period)
            elif operation == "preview":
                result = plan(root, company_id, state, identity)[0]
            else:
                return self.save(company_id, root, identity, state, req)
            if self.context(company_id) != (root, identity, state):
                raise EtaxError()
            return result
        except (OSError, ValueError, DecimalException, RecursionError, TypeError, KeyError, OverflowError):
            raise EtaxError("ETAX_STATE_UNREADABLE") from None
        except CompanyRegistryError as exc:
            raise EtaxError("ETAX_SOURCE_UNAVAILABLE", exc.status_code) from None

    def save(self, company_id, root, identity, state, req):
        # Check identity before acquiring the file lock (which creates its
        # directory), then re-read under the same lock used by CompanyTaxService.
        lock = self.views._registry.registry_path.parent / "company-p2-locks" / company_id
        with DRAFT_WRITE_LOCK, bookkeeping_write_lock(lock):
            if self.context(company_id) != (root, identity, state):
                raise EtaxError()
            if isinstance(req, Confirm):
                prepared = plan(root, company_id, state, identity)
                if any(getattr(req, k) != prepared[0][k] for k in ("preview_hash", "tax_revision", "declaration_revision")):
                    raise EtaxError()
                return publish(root, identity, state, prepared)
            if req.revision != state["revision"]:
                raise EtaxError()
            updated = deepcopy(state)
            if isinstance(req, Bind):
                if req.subject_fingerprint != state["subject_fingerprint"]:
                    updated.update(subject_fingerprint=req.subject_fingerprint, snapshots={})
            else:
                incoming = req.snapshots.model_dump(exclude_unset=True)
                # A partial refresh is not evidence that a red flag was lifted.
                if "abnormal_invoices" in incoming:
                    flags = incoming["abnormal_invoices"]
                    seen = {row["invoice_number"] for row in flags}
                    flags.extend(row for row in state["snapshots"].get("abnormal_invoices", [])
                                 if not row.get("resolved") and row["invoice_number"] not in seen)
                updated["snapshots"].update(incoming)
            updated["revision"] += 1
            if len(packed(updated)) > LIMIT:
                raise EtaxError("ETAX_SIZE_LIMIT", 413)
            if identity[DRAFT][0] == "missing":
                create_empty_subdir(root, DRAFT, identity)
            if self.context(company_id) != (root, identity, state):
                raise EtaxError()
            write_state(root / DRAFT, STAGE, updated, expected_identity=identity[DRAFT])
            return updated
