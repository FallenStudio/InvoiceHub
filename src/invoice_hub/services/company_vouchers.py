"""Voucher draft review on the page (WS-05 stage 1).

The voucher CLI (``bank.voucher_cli draft``) writes ``做账草稿/凭证草稿_<from>_<to>.xlsx``; its
“凭证审核” sheet is what ``voucher_cli export`` reads. This service lets the page read that sheet,
check every voucher with the export's own ``jierui.validate`` (ledger and auxiliary records from
``凭证/``, read-only) and write edits back into the same cells, so the workbook stays the single
reviewed draft and export behaves exactly as before.

Rules kept here, not in the page:
- A save carries the revision (SHA-256 of the file) it was based on; any change since then is a
  conflict and nothing is written.
- Edited vouchers lose their approval unless the same save approves them, and approval
  (``通过``) is refused while the voucher has validation errors (unbalanced, unusable account, …).
- Entries may be added/deleted inside an existing voucher; evidence stays on its first row.
  Other sheets remain intact; formula/merged workbooks refuse structural edits. Nothing under
  ``凭证/`` is written and no ledger is contacted.
- A voucher moved to another month (stage 2) takes the next free number there: the export groups
  rows by month + number, so keeping its old number could silently merge it into another voucher.
  Future months are refused; a date outside the month is saved but blocks approval (``validate``).
- The draft's check sheets (银行对账 / 月度核对 / 库存核对 / 待补科目) are returned read-only.
- Export (stage 2) is ``jierui.export`` itself, with the inputs ``voucher_cli export`` resolves: only
  approved vouchers, a month with any failing voucher is not written at all, numbers restart per
  month (or after ``after``), and a voucher exported before is skipped. It runs only on an explicit
  confirm for the exact file revision the user reviewed, and writes only into 做账草稿/.
- Generating (stage 2) is ``voucher_cli draft`` itself (``prepare`` + ``write_review_xlsx`` + the CLI's
  notes). Regenerating over an existing workbook first copies it to 做账草稿/历史/ and carries the review
  over by business identity. Reviewed workspace drafts retain edits and approval only with matching
  evidence and generation baseline. Older rows without review metadata use source/signature matching.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from invoice_hub.bank import jierui, review_record
from invoice_hub.bank.jierui import (
    APPROVE,
    REJECT,
    REVIEW_COLUMNS,
    REVIEW_SHEET,
    _atomic,
    export,
    read_review_xlsx,
    validate,
)
from invoice_hub.bank.ledger import Ledger, load_aux_values
from invoice_hub.bank.models import money
from invoice_hub.services import company_voucher_habits as habits
from invoice_hub.services import company_voucher_publication as publication
from invoice_hub.services import company_voucher_review as review
from invoice_hub.services import company_voucher_versions as versions
from invoice_hub.services.company_files import DRAFT_WRITE_LOCK as _EXPORT_LOCK
from invoice_hub.services.company_registry import CompanyRegistryError

DRAFT_DIR = "做账草稿"
DRAFT_NAME = re.compile(r"^凭证草稿_[^/\\]+\.xlsx$")
APPROVALS = {"", APPROVE, REJECT}
EDITABLE = ("summary", "code", "debit", "credit", "supplier")
COLUMN_OF = {"summary": "摘要", "code": "科目编码", "debit": "借方金额", "credit": "贷方金额", "supplier": "供应商"}
DISPLAY = ("科目名称", "待处理", "置信度", "依据", "来源")
GENERATION_FILE = publication.GENERATION_FILE
CROSS_PERIOD_HINT = "跨期常见原因：次月到票、补记漏记、月末暂估；需要时可改记入期。"
CHECK_SHEETS = ("月度核对", "银行对账", "库存核对", "待补科目")
CHECK_SHEET_MAX_ROWS = 2000
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_PREPARER = 20
READBACK_DIR = "账套读回"
HISTORY_DIR = versions.HISTORY
# The shared lock also orders payroll confirmation of 做账草稿/申报数据.json.


class VoucherDraftError(CompanyRegistryError):
    """Mapped by the companies routes like any registry error; `details` lists per-voucher blockers."""

    def __init__(self, code: str, message: str, *, status_code: int = 422, details: list | None = None) -> None:
        super().__init__(code, message, status_code=status_code)
        self.details = details or []


@dataclass
class _Books:
    ledger: Ledger | None
    aux: dict[str, set[str]]
    error: str
    source: str = ""


def ledger_location(root: Path, snapshot: str | None) -> tuple[Path | None, str]:
    """(path, label) of the 科目表 to use: a listed 做账草稿/账套读回/ snapshot, else 凭证/科目表.json.

    A snapshot that is no longer listed (deleted, renamed, a link) is returned as missing, never
    swapped for another file (path ``None``), so validation fails closed instead of using a different chart.
    """
    if snapshot:
        label = f"{DRAFT_DIR}/{READBACK_DIR}/{snapshot}"
        if snapshot in _readback_files(root, "科目表_*.json"):
            return root / DRAFT_DIR / READBACK_DIR / snapshot, label
        return None, label
    return root / "凭证" / "科目表.json", "凭证/科目表.json"


def newest_ledger_snapshot(root: Path) -> str | None:
    """The newest books read-back chart, the default the generate panel and 改记入期 use."""
    ledgers = _readback_files(root, "科目表_*.json")
    return ledgers[-1] if ledgers else None


def _draft_ledger(root: Path, name: str) -> str | None:
    """The 科目表 snapshot a draft was generated with, so review and export check the codes it was made from."""
    try:
        params, _remembered = _generation_for(root, name)
    except VoucherDraftError:
        return newest_ledger_snapshot(root)
    ledger = params.get("ledger")
    return ledger if isinstance(ledger, str) and ledger else None


def _books(root: Path, name: str) -> _Books:
    ledger_path, label = ledger_location(root, _draft_ledger(root, name))
    if ledger_path is None or not ledger_path.is_file():
        return _Books(None, {}, f"缺少 {label}，无法校验科目；不能审核通过。", label)
    try:
        aux_path = root / "凭证" / "辅助核算档案.json"
        return _Books(Ledger.load(ledger_path), load_aux_values(aux_path) if aux_path.is_file() else {}, "", label)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return _Books(None, {}, f"{label} 无法读取：{exc}", label)


def _draft_path(root: Path, name: str) -> Path:
    """Only a 凭证草稿_*.xlsx directly inside 做账草稿/, never a link or another file."""
    if not DRAFT_NAME.fullmatch(name or "") or ":" in name or "\x00" in name:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "只能打开 做账草稿/ 下的 凭证草稿_*.xlsx。")
    folder = root / DRAFT_DIR
    path = folder / name
    if (folder.is_symlink() or (hasattr(folder, "is_junction") and folder.is_junction())
            or path.is_symlink() or not path.is_file() or path.resolve().parent != folder.resolve()):
        raise VoucherDraftError("VOUCHER_DRAFT_NOT_FOUND", f"找不到 {DRAFT_DIR}/{name}。", status_code=404)
    return path


def _revision(path: Path) -> str:
    return versions.digest(path)


def _require_revision(path: Path, expected: str | None) -> None:
    if (versions.linked(path.parent) or versions.linked(path)
            or (expected is None and path.exists())
            or (expected is not None and (not path.is_file() or _revision(path) != expected))):
        raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "写入期间审核表已变化，请刷新后核对。", status_code=409)


def _write_unknown():
    return VoucherDraftError(
        "VOUCHER_DRAFT_WRITE_UNKNOWN", "无法确认写入结果。请检查连接，重新读取审核表并核对记入期和备份，切勿直接重复提交。",
        status_code=503,
    )


def _candidate_digest(candidate: Path) -> str:
    import os

    # 在替换前暴露缓存写入失败。共享盘不保证跨文件事务，不能据此推断远端已落盘。
    with candidate.open("r+b") as stream:
        os.fsync(stream.fileno())
    return _revision(candidate)


def _published(path: Path, expected: str, previous: str | None) -> bool:
    # 网络盘可能已经替换成功但回执中断。只读核验，不能重放，也不能给新表回滚旧参数。
    try:
        if versions.linked(path.parent) or versions.linked(path):
            raise _write_unknown()
        try:
            actual = _revision(path)
        except FileNotFoundError:
            if previous is None and path.parent.is_dir():
                return False
            raise
    except OSError as exc:
        raise _write_unknown() from exc
    if actual == expected and actual != previous:
        return True
    if actual == previous:
        return False
    raise _write_unknown()


def _text(value: object) -> str:
    return "" if value is None else str(value)


def _readback_files(root: Path, pattern: str) -> list[str]:
    folder = root / DRAFT_DIR / READBACK_DIR
    if not folder.is_dir():
        return []
    return sorted(path.name for path in folder.glob(pattern) if path.is_file() and not path.is_symlink())


def draft_inputs(root: Path) -> dict:
    """What the generate panel offers: the books read-backs the user may pick, and the month limit."""
    return {
        "booked": _readback_files(root, "序时账_*.txt"),
        "ledgers": _readback_files(root, "科目表_*.json"),
        "tax_file": (root / DRAFT_DIR / "申报数据.json").is_file(),
        "current_month": date.today().strftime("%Y-%m"),
    }


def list_drafts(root: Path) -> list[dict]:
    folder = root / DRAFT_DIR
    if versions.linked(folder):
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "做账草稿目录不能使用链接。")
    if not folder.is_dir():
        return []
    items = []
    for path in sorted(folder.glob("凭证草稿_*.xlsx")):
        if path.is_file() and not path.is_symlink() and DRAFT_NAME.fullmatch(path.name) and ":" not in path.name:
            stat = path.stat()
            items.append({"name": path.name, "size": stat.st_size, "modified_ns": stat.st_mtime_ns})
    return items


def draft_months(root: Path, name: str, *, groups=None, item=None) -> list[dict]:
    check_publication(root / DRAFT_DIR)
    path = _draft_path(root, name)
    before = _revision(path)
    vouchers = read_review_xlsx(path, event_slice=slice(0))
    months = _month_counts(vouchers, _books(root, name), _export_index(path, vouchers, None))
    if _revision(path) != before:
        raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "审核表在读取时变化，请刷新。", status_code=409)
    if groups is not None:
        versions.index_rows(groups, item, vouchers, before)
    return months


def _month_counts(vouchers, books, exported):
    counts: dict[str, dict] = {}
    for voucher in vouchers:
        row = counts.setdefault(voucher.month, {"month": voucher.month, "vouchers": 0, "approved": 0, "blocked": 0, "exported": 0})
        row["vouchers"] += 1
        row["approved"] += voucher.approval == APPROVE
        row["blocked"] += bool(validate(voucher, books.ledger, books.aux)[0]) if books.ledger else True
        row["exported"] += voucher.approval == APPROVE and id(voucher) in exported
    return [counts[month] for month in sorted(counts)]


def draft_index(root: Path) -> dict:
    drafts = list_drafts(root)
    if not drafts:
        # 首次生成可能在参数写入后中断，此时列表为空也要说明原因。
        check_publication(root / DRAFT_DIR)
    totals: dict[str, dict] = {}
    errors = []
    groups = {} if len(drafts) > 1 else None
    for item in drafts:
        try:
            item["months"] = draft_months(root, item["name"], groups=groups, item=item)
        except (*versions.READ_ERRORS, VoucherDraftError) as exc:
            item["months"] = []
            message = exc.message if isinstance(exc, VoucherDraftError) else f"审核表无法读取：{type(exc).__name__}"
            errors.append({"name": item["name"], "message": message})
        for month in item["months"]:
            target = totals.setdefault(month["month"], {"month": month["month"], "vouchers": 0, "approved": 0, "blocked": 0, "exported": 0})
            for key in ("vouchers", "approved", "blocked", "exported"):
                target[key] += month[key]
    if groups:
        versions.mark_differences(groups)
    return {"drafts": drafts, "months": [totals[month] for month in sorted(totals)], "index_errors": errors}


def _cell(value: object) -> object:
    if isinstance(value, date):
        return value.isoformat()[:10]
    if isinstance(value, Decimal):
        return float(value)
    return "" if value is None else value if isinstance(value, (int, float)) else str(value)


def _check_sheets(wb) -> list[dict]:
    """Read the check sheets in the same pass as the review, including shared strings."""
    out = []
    for title in CHECK_SHEETS:
        if title not in wb.sheetnames:
            continue
        # 核对表也按行读取。超出展示上限的行仍遍历检查，避免把截断或损坏误报为完整。
        rows: list[list[object]] = []
        truncated = False
        sheet = wb[title]
        sheet.reset_dimensions()
        for row in sheet.iter_rows(values_only=True):
            values = [_cell(value) for value in row]
            if not any(value != "" for value in values):
                continue
            if len(rows) <= CHECK_SHEET_MAX_ROWS:
                rows.append(values)
            else:
                truncated = True
        if rows:
            # 忽略外部编辑器留下的过期尺寸后，稀疏行缺少的尾列按实际表宽补齐。
            width = max(map(len, rows))
            for values in rows:
                values.extend([""] * (width - len(values)))
            out.append({"name": title, "columns": rows[0], "rows": rows[1:], "truncated": truncated})
    return out


def _invoice_dates(root: Path, invoice_csv: Path | None = None) -> dict[str, date]:
    from invoice_hub.bank.vouchers import load_invoices

    csv_path = invoice_csv if invoice_csv is not None else root / "成本发票明细.csv"
    try:
        return {invoice.number: invoice.issue_date for invoice in load_invoices(csv_path)} if csv_path.is_file() else {}
    except (ValueError, KeyError, InvalidOperation):
        return {}


def _source_documents(source: str, month: str, dates: dict[str, date], overrides: dict[str, dict]) -> list[dict]:
    """The original document behind an invoice voucher, with 同期 / 跨期 against the voucher's month."""
    for kind in ("进项发票", "销项发票"):
        if source.startswith(f"{kind} "):
            number = source.removeprefix(f"{kind} ").strip()
            issued = dates.get(number)
            issue_month = issued.strftime("%Y-%m") if issued else ""
            override = overrides.get(number)
            return [{"kind": kind, "number": number, "issue_date": issued.isoformat() if issued else "",
                     "book_month": month, "cross": bool(issue_month) and issue_month != month,
                     "override": {"month": override.get("month", ""), "reason": override.get("reason", "")} if override else None,
                     "movable": True}]
    if source.startswith("银行流水"):
        # Posted on the statement's booking date; its row ids are positions, so no per-row period override.
        return [{"kind": "银行流水", "number": "", "issue_date": "", "book_month": month, "cross": False, "override": None, "movable": False}]
    return []


def _overrides_state(root: Path) -> dict:
    from invoice_hub.bank.vouchers import PERIOD_OVERRIDES_FILE

    path = root / DRAFT_DIR / PERIOD_OVERRIDES_FILE
    if not path.exists():
        return {"version": 1, "revision": 0, "invoices": {}}
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("invoices"), dict) or not isinstance(data.get("revision"), int):
            raise ValueError("结构不对")
        return data
    except (OSError, ValueError) as exc:
        # Never treated as empty: a rewrite would silently drop the user's adjustments.
        raise VoucherDraftError("VOUCHER_PERIODS_UNREADABLE", f"{PERIOD_OVERRIDES_FILE} 无法读取，未改动：{exc}", status_code=409) from exc


def _live(root, name, vouchers, context):
    """Recheck the whole proof set, including newly added or removed sources."""
    from invoice_hub.bank.vouchers import CompanyPaths, prepare

    has_proof = any(v.proof for v in vouchers)
    if not re.fullmatch(r"凭证草稿_\d{4}-\d{2}_\d{4}-\d{2}\.xlsx", name):
        return None, "请恢复审核表原名后重试。" if has_proof else ""
    params, remembered = _generation_for(root, name)
    if not has_proof and not params.get("evidence"):
        return None, ""
    try:
        if not remembered or not context or not params.get("evidence"):
            raise ValueError("缺少生成依据")
        inputs = draft_inputs(root)
        if any(n not in inputs["booked"] for n in params["booked"]) or (
                params["ledger"] and params["ledger"] not in inputs["ledgers"]):
            raise ValueError("读回文件已变化")
        config = context()
        paths = CompanyPaths.discover(root, config["bank_dir"])
        paths.workspace = config["workspace"]
        paths.reference_status = config.get("reference_status")
        folder = root / DRAFT_DIR
        if params["ledger"]:
            paths.ledger = folder / READBACK_DIR / params["ledger"]
        prepare(paths, folder, params["from"], params["to"], jierui.load_habits(folder),
                [folder / READBACK_DIR / n for n in params["booked"]], params["month_end"], read_only=True)
        if sorted(paths.workspace.evidence) != sorted(v.proof for v in vouchers):
            raise ValueError("原始资料或映射已变更")
        return paths.workspace, ""
    except (OSError, ValueError, CompanyRegistryError, KeyError, TypeError, ArithmeticError) as exc:
        reason = exc.message if isinstance(exc, CompanyRegistryError) else str(exc) if isinstance(exc, ValueError) else "来源不可读"
        return None, f"{reason}，请核对资料并重新生成。"


def _export_entries(path):
    try:
        return review.export_entries(path.parent)
    except (OSError, ValueError) as exc:
        raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "原导出记录无法读取，请先核对后再操作。") from exc


def _export_index(path, vouchers, live, entries=None):
    if entries is None:
        entries = _export_entries(path)
    if live:
        live.match_legacy_fees(entries)
    return review.export_index(entries, vouchers, live)


def _unreadable(name, exc):
    cause = str(exc).rstrip("。") if isinstance(exc, ValueError) else "文件格式异常或无法访问"
    return VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", f"{name} 无法读取：{cause}。")


def draft_history(root, name, *, page, revision="", backup="", keyword="", key=None, company_id="", cache=None):
    path = _draft_path(root, name)
    try:
        # 只从当前公司重新枚举候选。查看备份无需解析当前表，更不能把备份当成当前表保存。
        if key is None and not backup:
            return versions.backup_page(versions.related_backups(path), page)
        if backup:
            candidate = next((p for p in versions.related_backups(path) if p.name == backup), None)
            if candidate is None:
                raise VoucherDraftError("VOUCHER_DRAFT_NOT_FOUND", "找不到此审核表的备份，请重新选择。", status_code=404)
            path = candidate

        def check():
            if (versions.linked(path) or versions.linked(path.parent) or not path.is_file()
                    or (backup and path.stat().st_nlink != 1) or _revision(path) != revision):
                raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "文件已变化，请重新读取后核对。", status_code=409)
            stat = path.stat()
            return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns

        # 命中时仍逐次核验原件字节，不能用网络盘的时间戳或客户端传来的修订值代替。
        stamp = check()
        size = versions.EVENT_PAGE
        start = (page - 1) * size
        identity = (company_id, str(path), name, backup, revision, stamp, key)
        reuse = cache is not None and bool(company_id) and key is not None
        hit = cache.get(identity, page) if reuse else None
        if hit is None:
            window = slice(-start - 1, -start - size - 1, -1) if key else slice(0)
            rows = read_review_xlsx(path, event_slice=slice(None) if reuse else window, event_key=key)
        if check() != stamp:
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "文件已变化，请重新读取后核对。", status_code=409)
        if hit is not None:
            total, items = hit
        else:
            if key is None:
                return versions.inspect_rows(rows, page, keyword)
            target = next((v for v in rows if (v.month, v.number) == key), None)
            if target is None:
                raise VoucherDraftError("VOUCHER_DRAFT_NOT_FOUND", "找不到所选凭证，请刷新。", status_code=404)
            total = target.event_count or 0
            items = target.review.get("events", [])
            if reuse:
                # 只在整表通过校验且复核版本一致后发布这一张的记录，其他凭证的事件已丢弃。
                cache.remember(identity, items)
                items = items[window]
        return {"total": total, "page": page, "more": start + size < total, "items": items}
    except versions.READ_ERRORS as exc:
        raise _unreadable(path.name, exc) from exc


def draft_versions(root, name, month, number, revision, history, page, context):
    check_publication(root / DRAFT_DIR)
    path = _draft_path(root, name)
    try:
        if _revision(path) != revision:
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "审核表已变化，请刷新。", status_code=409)
        rows = read_review_xlsx(path, event_slice=slice(0))
        target = next((v for v in rows if (v.month, v.number) == (month, number)), None)
        if not target:
            raise ValueError("找不到当前凭证。")
        live, stale = _live(root, name, rows, context)
        exported = _export_index(path, [target], live)
        result = versions.compare(path, target, live, bool(exported), history, page)
        if _revision(path) != revision:
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "对照期间审核表已变化，请刷新。", status_code=409)
        return {**result, "source_error": stale}
    except versions.READ_ERRORS as exc:
        raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "无法核对版本，请检查草稿、历史目录和复核记录。") from exc


def read_draft(root: Path, name: str, *, invoice_csv: Path | None = None, context=None, compact=False) -> dict:
    check_publication(root / DRAFT_DIR)
    path = _draft_path(root, name)
    display: dict[int, dict[str, str]] = {}
    try:
        revision = _revision(path)
        sheets = []
        vouchers = read_review_xlsx(path, event_slice=slice(0) if compact else None, display=display, columns=DISPLAY,
                                    inspect_book=lambda wb: sheets.extend(_check_sheets(wb)))
    except versions.READ_ERRORS as exc:
        raise _unreadable(name, exc) from exc
    books = _books(root, name)
    dates = _invoice_dates(root, invoice_csv)
    try:
        periods = _overrides_state(root)
    except VoucherDraftError as exc:
        periods = {"revision": None, "invoices": {}, "error": exc.message}
    live, stale = _live(root, name, vouchers, context)
    entries = _export_entries(path)
    exported = _export_index(path, vouchers, live, entries)
    advice = habits.suggestions(path, vouchers, live, books.ledger, entries, exported)
    if live:
        dates = {i.number: i.issue_date for i in live.invoices}
    items = []
    for voucher in vouchers:
        errors, warnings = validate(voucher, books.ledger, books.aux) if books.ledger else ([books.error], [])
        issues = [stale] if stale else live.errors(voucher) if live else []
        errors.extend(issues)
        if live and voucher.month in live.month_issues:
            errors.append(live.month_issues[voucher.month])
        debit = money(sum((line["debit"] or Decimal(0) for line in voucher.lines), Decimal(0)))
        credit = money(sum((line["credit"] or Decimal(0) for line in voucher.lines), Decimal(0)))
        state = review.view(voucher, exported.get(id(voucher)), live)
        if "exported" in state:
            state["exported"]["available"] = versions.export_location(path.parent, state["exported"]["file"])
        items.append({
            "month": voucher.month, "number": voucher.number, "date": voucher.voucher_date.isoformat(),
            "approval": voucher.approval, "debit_total": str(debit), "credit_total": str(credit),
            "errors": errors, "warnings": warnings,
            "source": voucher.source, "source_errors": issues,
            "review": state,
            "evidence": live.evidence[voucher.proof][1] if live else [],
            "source_documents": _source_documents(display.get(voucher.first_row, {}).get("来源", ""), voucher.month, dates, periods["invoices"]),
            "lines": [{
                "row": line["row"], "summary": line["summary"], "code": line["code"],
                # The current chart names an edited code; the sheet's own name is the fallback.
                "name": (books.ledger.full_name(line["code"]) if books.ledger and line["code"] in books.ledger.by_code
                         else display.get(line["row"], {}).get("科目名称", "")),
                "debit": None if line["debit"] is None else str(line["debit"]),
                "credit": None if line["credit"] is None else str(line["credit"]),
                "supplier": line["supplier"],
                "qty": None if line["qty"] is None else f"{line['qty']:f}", "unit": line["unit"],
                "todo": display.get(line["row"], {}).get("待处理", ""),
                "confidence": display.get(line["row"], {}).get("置信度", ""),
                "basis": display.get(line["row"], {}).get("依据", ""),
                **({"advice": advice[line["row"]]} if line["row"] in advice else {}),
            } for line in voucher.lines],
        })
    check_publication(root / DRAFT_DIR)
    months = _month_counts(vouchers, books, exported)
    if _revision(path) != revision:
        raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "审核表在读取时变化，请刷新。", status_code=409)
    for stat in months:
        stat["blocked"] = sum(bool(i["errors"]) for i in items if i["month"] == stat["month"])
    source_error = stale or ("分录与原始资料不符，核对表为生成时快照。" if any(i["source_errors"] for i in items) else "")
    return {"name": name, "revision": revision, "months": months, "source_error": source_error, "books_error": books.error,
            "excluded_invoices": live.excluded_invoices if live else [],
            "month_checks": live.month_checks if live else {},
            "books_source": books.source, "vouchers": items, "sheets": [] if source_error else sheets,
            "current_month": date.today().strftime("%Y-%m"),
            "periods_revision": periods["revision"], "periods_error": periods.get("error", ""), "cross_period_hint": CROSS_PERIOD_HINT,
            "approved": sum(1 for item in items if item["approval"] == APPROVE),
            "blocked": sum(1 for item in items if item["errors"])}


def _amount(value: object, where: str) -> Decimal | None:
    text = _text(value).replace(",", "").strip()
    if not text:
        return None
    try:
        amount = money(Decimal(text))
    except InvalidOperation as exc:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"{where} 金额无法识别：{text}") from exc
    if not amount.is_finite():
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"{where} 金额无法识别：{text}")
    return amount


def save_draft(root: Path, name: str, body: dict, *, invoice_csv: Path | None = None, context=None, compact=False) -> dict:
    # Saving and exporting must never race over different versions of the same draft.
    with _EXPORT_LOCK:
        check_publication(root / DRAFT_DIR, clear=True)
        try:
            return _save_draft(root, name, body, invoice_csv=invoice_csv, context=context, compact=compact)
        except PermissionError as exc:
            raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "无法访问审核表，请检查文件占用和读写权限。") from exc


def _save_draft(root: Path, name: str, body: dict, *, invoice_csv: Path | None = None, context=None, compact=False) -> dict:
    """Apply `{revision, vouchers: [{month, number, approval?, move_month?, date?, lines?: [{row, summary?, code?, debit?, credit?, supplier?}]}]}`."""
    path = _draft_path(root, name)
    if body.get("revision") != _revision(path):
        raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "审核表已在别处修改（或刚重新生成），已刷新，请重新编辑。", status_code=409)
    changes = body.get("vouchers")
    if not isinstance(changes, list) or not changes or not all(isinstance(change, dict) for change in changes):
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "没有要保存的改动。")
    try:
        current = {(voucher.month, voucher.number): voucher for voucher in read_review_xlsx(path, for_update=True)}
    except versions.READ_ERRORS as exc:
        raise _unreadable(name, exc) from exc
    live, stale = _live(root, name, list(current.values()), context)
    exported = _export_index(path, current.values(), live)
    selected = None
    if any(item.get("action") == "restore" for item in changes) and len(changes) != 1:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "一次只能恢复一张凭证。")
    pending = {}
    edits: dict[int, dict[str, object]] = {}
    approvals: dict[tuple[str, str], str] = {}
    moves: dict[tuple[str, str], dict] = {}
    originals = {key: [line["row"] for line in voucher.lines] for key, voucher in current.items()}
    structure_changed, temporary_rows, seen = False, set(), set()
    this_month = date.today().strftime("%Y-%m")
    for change in changes:
        key = (str(change.get("month") or ""), str(change.get("number") or "").zfill(3))
        if key in seen:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "同一凭证不能在一次保存中重复出现。")
        seen.add(key)
        voucher = current.get(key)
        if voucher is None:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"审核表里没有 {key[0]} 第 {key[1]} 号凭证。")
        pending[key] = (change, review_record.snapshot(voucher), voucher.approval)
        from invoice_hub.services.company_voucher_rows import apply_rows

        try:
            deleted, added = apply_rows(voucher, change, temporary_rows, _amount)
        except ValueError as exc:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", str(exc)) from exc
        touched = bool(deleted or added)
        structure_changed |= touched
        rows = {line["row"]: line for line in voucher.lines}
        lines = change.get("lines") or []
        if not isinstance(lines, list) or not all(isinstance(line, dict) for line in lines):
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "请求格式不对。")
        for line in lines:
            row = line.get("row")
            if row not in rows:
                raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"第 {row} 行不属于 {key[0]} 第 {key[1]} 号凭证。")
            for field in EDITABLE:
                if field not in line:
                    continue
                where = f"第 {row} 行"
                value = _amount(line[field], where) if field in ("debit", "credit") else _text(line[field]).strip()
                if value != rows[row][field]:
                    rows[row][field] = value
                    edits.setdefault(row, {})[field] = value
                    touched = True
        # 所属期 / 记账日期 (stage 2): the number is assigned below, once every move of this save is known.
        move_month, new_date = change.get("move_month"), change.get("date")
        if move_month is not None and (not isinstance(move_month, str) or not _MONTH.match(move_month)):
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "所属期须为 YYYY-MM。")
        if voucher.proof and move_month and move_month != voucher.month:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "绑定原始资料的凭证不能直接跨月移动，请从原票改记入期。")
        if move_month and move_month > this_month:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"所属期不能选未来月份（{move_month}）。")
        if new_date is not None:
            try:
                new_date = date.fromisoformat(str(new_date))
            except ValueError as exc:
                raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"记账日期无法识别：{new_date}") from exc
        if (move_month and move_month != voucher.month) or (new_date and new_date != voucher.voucher_date):
            moves[key] = {"month": move_month or voucher.month, "date": new_date or voucher.voucher_date}
            touched = True
        approval = change.get("approval")
        if approval is not None and approval not in APPROVALS:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"审核只能是“{APPROVE}”“{REJECT}”或空。")
        # An edited voucher has to be reviewed again; approving it needs the same save to say so.
        if approval is None and touched and voucher.approval == APPROVE:
            approval = ""
        if approval is not None:
            approvals[key] = approval
            voucher.approval = approval

    # A moved voucher takes the next free number of its new month (numbers of vouchers already there,
    # and of earlier moves in this save, are taken), so no two vouchers ever share month + number.
    taken: dict[str, set[int]] = {}
    for (month, number) in current:
        if (month, number) not in moves and number.isdigit():
            taken.setdefault(month, set()).add(int(number))
    for key, move in moves.items():
        voucher = current[key]
        if move["month"] == key[0] and key[1].isdigit() and int(key[1]) not in taken.get(key[0], set()):
            move["number"] = key[1]  # only the date changed
        else:
            used = taken.setdefault(move["month"], set())
            move["number"] = f"{max(used, default=0) + 1:03d}"
        taken.setdefault(move["month"], set()).add(int(move["number"]))
        voucher.month, voucher.number, voucher.voucher_date = move["month"], move["number"], move["date"]

    books = _books(root, name)
    has_records = False
    for key, (change, before, previous) in pending.items():
        voucher = current[key]
        if change.get("action") == "restore":
            try:
                selected = versions.select(path, voucher, live, exported.get(id(voucher)), change.get("version"))
            except ValueError as exc:
                raise VoucherDraftError("VOUCHER_DRAFT_INVALID", str(exc)) from exc
            except versions.READ_ERRORS as exc:
                raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "所选版本无法读取，请重新对照。") from exc
        try:
            recorded = review.apply(voucher, change, before, previous, exported.get(id(voucher)), live, temporary_rows, selected)
        except ValueError as exc:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", str(exc)) from exc
        has_records |= recorded
        if recorded and previous != voucher.approval:
            approvals[key] = voucher.approval
        structure_changed |= change.get("action") in ("undo", "reset", "restore")
    refused = []
    for key, approval in approvals.items():
        if approval != APPROVE:
            continue
        voucher = current[key]
        errors = validate(voucher, books.ledger, books.aux)[0] if books.ledger else [books.error]
        errors.extend([stale] if stale else live.errors(voucher) if live else [])
        if live and voucher.month in live.month_issues:
            errors.append(live.month_issues[voucher.month])
        if errors:
            # Reported under the key the page knows (before any move in this save).
            refused.append({"month": key[0], "number": key[1], "errors": errors})
    if refused:
        raise VoucherDraftError("VOUCHER_DRAFT_NOT_APPROVABLE", "有凭证未通过校验，不能审核通过；未保存任何改动。",
                                details=refused)

    def write(tmp: Path) -> None:
        from openpyxl import load_workbook

        wb = load_workbook(path)
        if structure_changed:
            from invoice_hub.services.company_voucher_rows import write_rows

            try:
                write_rows(wb, current, originals, edits, books.ledger)
                review_record.write(wb[REVIEW_SHEET], current.values())
            except ValueError as exc:
                wb.close()
                raise VoucherDraftError("VOUCHER_DRAFT_INVALID", str(exc)) from exc
            wb.save(tmp)
            wb.close()
            return
        ws = wb[REVIEW_SHEET]
        header = [_text(cell.value).strip() for cell in ws[1]]
        column = {name: header.index(name) + 1 for name in REVIEW_COLUMNS if name in header}
        for row, fields in edits.items():
            for field, value in fields.items():
                # Decimal as the draft command writes it; an emptied cell becomes blank, not "".
                cell = ws.cell(row=row, column=column[COLUMN_OF[field]])
                cell.value = value if isinstance(value, Decimal) else (value or None)
                if isinstance(value, str) and value:
                    cell.data_type = "s"
            if "code" in fields and "科目名称" in column:
                # Keep the sheet's own name in step with an edited code; an unknown code leaves it blank, never stale.
                code, ledger = str(fields["code"]), books.ledger
                ws.cell(row=row, column=column["科目名称"]).value = ledger.full_name(code) if ledger and code in ledger.by_code else None
        for key, move in moves.items():
            for line in current[key].lines:
                ws.cell(row=line["row"], column=column["月份"]).value = move["month"]
                ws.cell(row=line["row"], column=column["凭证号"]).value = move["number"]
                ws.cell(row=line["row"], column=column["日期"]).value = move["date"]
        for key, approval in approvals.items():
            ws.cell(row=current[key].first_row, column=column["审核"]).value = approval or None
            # The approval sits on a voucher's first row; clear any copy on its other rows.
            for line in current[key].lines[1:]:
                ws.cell(row=line["row"], column=column["审核"]).value = None
        # 未增删行时，其他凭证原始记录留在原单元格，避免反复展开并重写全部历史。
        review_record.write(ws, (current[key] for key in pending))
        wb.save(tmp)

    backup = ""
    candidate_digest = None

    def guarded_write(tmp):
        nonlocal backup, candidate_digest
        write(tmp)
        expected = _candidate_digest(tmp)
        if selected:
            # 完整生成候选后再核对双版本、备份当前表，任何一步失败均不发布候选。
            source = selected[0]
            if (versions.linked(source.parent) or versions.linked(source)
                    or _revision(source) != changes[0]["version"]["revision"]):
                raise ValueError("所选版本已变化，请重新对照。")
            backup = versions.backup(path, body["revision"])
        # 大表序列化可能耗时数秒。普通保存和版本恢复都须在临时文件写完后再次核对原表。
        _require_revision(path, body["revision"])
        candidate_digest = expected

    if edits or approvals or moves or structure_changed or has_records:
        if body.get("revision") != _revision(path):
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "保存前审核表已变化，请刷新。", status_code=409)
        try:
            _atomic(path, guarded_write)
        except OSError as exc:
            if candidate_digest is None or not _published(path, candidate_digest, body["revision"]):
                raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "未保存。请关闭占用审核表的程序，检查目录权限、可用空间和连接。") from exc
        except ValueError as exc:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", str(exc)) from exc
    moved = [{"from": {"month": key[0], "number": key[1]}, "to": {"month": move["month"], "number": move["number"]}}
             for key, move in moves.items()]
    added_count = sum(sum(line["row"] < 0 for line in voucher.lines) for voucher in current.values())
    deleted_count = sum(len(rows) - sum(line["row"] > 0 for line in current[key].lines) for key, rows in originals.items())
    try:
        saved = read_draft(root, name, invoice_csv=invoice_csv, context=context, compact=compact)
    except (OSError, VoucherDraftError) as exc:
        # 替换已执行，读回失败时不能向页面报告“未保存”并开放重复提交。
        raise _write_unknown() from exc
    if candidate_digest and saved["revision"] != candidate_digest:
        raise _write_unknown()
    return {**saved, "saved_rows": len(edits) + added_count + deleted_count,
            "added_rows": added_count, "deleted_rows": deleted_count, "saved_approvals": len(approvals), "moved": moved,
            "restore_backup": backup}


EXPORT_TEMPLATE_DIR = "导出模板"


def export_formats(root: Path) -> dict:
    """Built-in profiles plus the user's own blank templates in 做账草稿/导出模板/ (header mapping reported)."""
    from invoice_hub.bank import export_profiles

    formats = [export_profiles.public(profile) for profile in export_profiles.PROFILES.values()]
    folder = root / DRAFT_DIR / EXPORT_TEMPLATE_DIR
    for path in sorted(folder.glob("*.xlsx")) if folder.is_dir() else []:
        if path.is_symlink() or path.name.startswith(("~$", ".")):
            continue
        try:
            _profile, report = export_profiles.profile_from_template(path)
        except Exception as exc:  # one broken template must not hide the others
            formats.append({"key": f"template:{path.name}", "label": path.stem, "status": "custom", "note": f"无法读取：{exc}",
                            "file_suffix": ".xlsx", "sources": [], "usable": False})
            continue
        formats.append({"key": f"template:{path.name}", "label": path.stem, "status": "custom", "file_suffix": ".xlsx", "sources": [],
                        "note": "按上传的模板表头自动对列；对不上的列留空，请先导入一张核对。", "usable": not report["missing"], **report})
    return {"formats": formats, "template_folder": f"{DRAFT_DIR}/{EXPORT_TEMPLATE_DIR}"}


def _export_profile(root: Path, key: object):
    from invoice_hub.bank import export_profiles

    key = _text(key) or "generic"
    if key == "jierui":
        return None  # explicit jierui profile keeps 凭证/导入/模板原件.xlsx's exact golden column order
    if key in export_profiles.PROFILES:
        return export_profiles.PROFILES[key]
    if key.startswith("template:"):
        name = key.removeprefix("template:")
        folder = root / DRAFT_DIR / EXPORT_TEMPLATE_DIR
        path = folder / name
        if "/" in name or "\\" in name or not path.is_file() or path.is_symlink() or path.parent != folder:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"找不到导出模板 {name}。")
        profile, report = export_profiles.profile_from_template(path)
        if report["missing"]:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"模板 {name} 缺少必需的列：{'、'.join(report['missing'])}。")
        return profile
    raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"未知的导出格式：{key}")


def export_draft(root: Path, name: str, body: dict, *, context=None) -> dict:
    """Write the import files for the approved vouchers, as ``voucher_cli export`` does.

    `{revision, preparer, after?: {YYYY-MM: last used number}, format?: jierui|ningmeng|yonyou_t3|template:<file>, confirm: true}`.
    """
    path = _draft_path(root, name)
    dry_run = body.get("dry_run") is True
    month = body.get("month", "")
    if not isinstance(month, str) or (month and not _MONTH.fullmatch(month)):
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "导出月份格式无效。")
    if not dry_run and body.get("confirm") is not True:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "导出需要确认。")
    preparer = _text(body.get("preparer")).strip()
    if not preparer or len(preparer) > MAX_PREPARER:
        # 捷锐 refuses a whole voucher without 制单人 (measured 2026-10-21), so it is required here too.
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"请填写制单人（1—{MAX_PREPARER} 字），须与账套里的制单人一致。")
    after_raw = body.get("after", {})
    if not isinstance(after_raw, dict):
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "请求格式不对。")
    after = {}
    # 接号只改变该月编号，不能覆盖用户选择的导出期间（包括全部月份）。
    for period, number in after_raw.items():
        if month and period != month:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "接号月份超出所选导出期间。")
        if not _MONTH.fullmatch(str(period)) or not isinstance(number, int) or isinstance(number, bool) or not 0 <= number <= 999:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"账套已用到的凭证号须为 0—999 的整数（{period}）。")
        if number:
            after[period] = number
    books = _books(root, name)
    if books.ledger is None:
        raise VoucherDraftError("VOUCHER_DRAFT_BOOKS_UNAVAILABLE", books.error, status_code=409)
    with _EXPORT_LOCK:
        check_publication(root / DRAFT_DIR)
        # Checked inside the lock: the file exported is the one the user reviewed.
        if body.get("revision") != _revision(path):
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "审核表已在别处修改（或刚重新生成），已刷新，请重新核对后再导出。", status_code=409)
        try:
            vouchers = read_review_xlsx(path, event_slice=slice(0))
        except versions.READ_ERRORS as exc:
            raise _unreadable(name, exc) from exc
        live, stale = _live(root, name, vouchers, context)
        _export_index(path, vouchers, live)
        if stale:
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", stale, status_code=409)
        if live:
            for v in vouchers:
                if (not month or month == v.month) and (issues := live.errors(v)):
                    raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"{v.month} 记-{v.number}：{issues[0]}")
        if body["revision"] != _revision(path):
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "核对期间审核表已变化，请重新读取。", status_code=409)
        if after_raw and not set(after_raw) <= {v.month for v in vouchers}:
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "接号月份不在当前审核表内。")
        try:
            result = export(path, root / DRAFT_DIR, books.ledger, books.aux, template=root / "凭证" / "导入" / "模板原件.xlsx",
                            preparer=preparer, after=after, profile=_export_profile(root, body.get("format")), dry_run=dry_run, month=month,
                            origins=live.origins if live else None, checked_vouchers=vouchers,
                            month_issues=live.month_issues if live else None,
                            dependencies=live.dependencies if live else None,
                            account_examples=habits.examples(vouchers, live, books.ledger) if live and not dry_run else None)
        except (ValueError, KeyError) as exc:
            raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", f"{name} 无法导出：{exc}") from exc
    if dry_run:
        from invoice_hub.bank.export_profiles import match_columns
        return {"name": name, "dry_run": True, **result, "unmatched": [] if result["format"] == "generic" else match_columns(result["columns"])[1]}
    return {
        "name": name,
        # File names only: the files stay in the company folder's 做账草稿/.
        "files": [file.name for file in result.files],
        "exported": result.exported, "skipped": result.skipped,
        "errors": [{"voucher": label, "errors": errors} for label, errors in result.errors.items()],
        "blocked_months": sorted({label.split(" ")[0] for label in result.errors}),
        "warnings": [{"voucher": label, "warnings": warnings} for label, warnings in result.warnings.items()],
        "duplicates": result.duplicates, "learned": result.learned,
    }


def _review_state(path: Path) -> list[dict]:
    """Per voucher of a review workbook: key, source, approval, line summaries and content signature."""
    vouchers = read_review_xlsx(path, for_update=True)
    out = []
    for voucher in vouchers:
        source = voucher.source
        out.append({"voucher": voucher, "month": voucher.month, "number": voucher.number, "source": source,
                    "approval": voucher.approval, "summaries": [line["summary"] for line in voucher.lines],
                    "signature": (jierui._signature(voucher), voucher.proof,
                                  [(line["qty"], line["unit"]) for line in voucher.lines])})
    return out


def _identity(item: dict) -> tuple:
    """Pairs a voucher across regenerations by what it was made from, never by its number."""
    source, voucher = item["source"], item["voucher"]
    if source.startswith(("销项发票 ", "进项发票 ")):
        return ("invoice", source)
    debit = sum((line["debit"] or Decimal(0) for line in voucher.lines), Decimal(0))
    if source.startswith("银行流水 "):
        # row ids are positions in the statement set; the amount guards against a renumbered row.
        return ("bank", source, str(money(debit)))
    return ("other", source, item["month"], tuple(sorted({line["code"] for line in voucher.lines})))


def _carry_review(old: list[dict], path: Path, workspace=None, ledger=None) -> dict:
    new = _review_state(path)
    pool: dict[tuple, list[dict]] = defaultdict(list)
    # 科目、行数、金额都可能已人工修改。优先匹配原业务，只有旧表才退回历史配对。
    def identity(item, previous):
        voucher = item["voucher"]
        # 资料已变化后首次标记时无法取到旧业务摘要。票号和方向仍可关联疑问，分录另验依据。
        if item["source"].startswith(("进项发票 ", "销项发票 ")):
            return _identity(item)
        origin = voucher.review.get("origin") if previous else None
        if workspace and voucher.proof:
            origin = workspace.origins.get(voucher.proof, origin)
        if origin:
            return ("origin", origin)
        return _identity(item)

    originals = {(item["month"], item["number"]): [line["row"] for line in item["voucher"].lines] for item in new}
    current = {(item["month"], item["number"]): item["voucher"] for item in new}
    temporary_rows = set()
    history = False
    carried_summaries = 0
    for item in old:
        pool[identity(item, True)].append(item)
    def label(item):
        return f"{item['month']} 第 {item['number']} 号 {item['summaries'][0] if item['summaries'] else ''}".strip()
    kept, review_again, fresh, approvals, summaries = [], [], [], {}, {}
    for item in new:
        candidates = pool.get(identity(item, False))
        if not candidates:
            fresh.append(label(item))
            continue
        before = candidates.pop(0)
        voucher = item["voucher"]
        prior = before["voucher"]
        # 无来源校验的旧表仍按签名沿用结论及人工摘要。仅补充备注不应改变旧表重生成规则。
        if prior.review and not (prior.proof or voucher.proof):
            history = True
            voucher.review = prior.review.copy()
        elif prior.review:
            history = True
            if review.regenerate(prior, voucher, temporary_rows):
                carried_summaries += sum(bool(value) and (i >= len(item["summaries"]) or item["summaries"][i] != value)
                                         for i, value in enumerate(before["summaries"]))
                if prior.approval:
                    approvals[voucher.first_row] = prior.approval
                    kept.append(label(before))
                continue
            if workspace and voucher.proof in workspace.origins:
                voucher.review["origin"] = workspace.origins[voucher.proof]
            review_again.append(label(item))
            continue
        if len(before["summaries"]) == len(voucher.lines):
            for line, summary in zip(voucher.lines, before["summaries"], strict=True):
                if summary and summary != line["summary"]:
                    summaries[line["row"]] = summary
                    line["summary"] = summary
        if voucher.review and before["signature"] != item["signature"]:
            voucher.review.pop("undo", None)
            voucher.review["modified"] = True
            review.record(voucher, "重新生成", "旧表分录已变化，请核对。", review_record.snapshot(prior), prior.approval)
        # Listed with the summary the user will recognise: the carried one when there is one.
        shown = {**item, "summaries": [summaries.get(voucher.first_row, item["summaries"][0] if item["summaries"] else "")]}
        if before["signature"] == item["signature"]:
            if before["approval"]:
                approvals[voucher.first_row] = before["approval"]
                kept.append(label(shown))
        elif before["approval"]:
            review_again.append(label(shown))
    gone = [label(item) for items in pool.values() for item in items]
    if approvals or summaries or history:
        def write(tmp: Path) -> None:
            from openpyxl import load_workbook

            wb = load_workbook(path)
            ws = wb[REVIEW_SHEET]
            header = [_text(cell.value).strip() for cell in ws[1]]
            for row, approval in approvals.items():
                ws.cell(row=row, column=header.index("审核") + 1).value = approval
            for row, summary in summaries.items():
                cell = ws.cell(row=row, column=header.index("摘要") + 1)
                cell.value = summary
                cell.data_type = "s"
            if temporary_rows:
                from invoice_hub.services.company_voucher_rows import write_rows
                for voucher in current.values():
                    voucher.approval = approvals.get(voucher.first_row, "")
                    for line in voucher.lines:
                        line["summary"] = summaries.get(line["row"], line["summary"])
                write_rows(wb, current, originals, {}, ledger)
            review_record.write(ws, current.values())
            wb.save(tmp)

        _atomic(path, write)
    return {"kept": kept, "review_again": review_again, "new": fresh, "gone": gone, "summaries_kept": len(summaries) + carried_summaries}


def recover_metadata(root, company_id, *, batch="", command=None):
    if command is not None and (not isinstance(command, dict) or set(command) != {"confirm", "plan_hash"}
                                or command["confirm"] is not True or not isinstance(command["plan_hash"], str)):
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "请预览配套差异并明确确认。")
    # 共用生成、改期和审核写锁。确认时按当前公司重新推导目标，页面不传路径、内容或恢复方向。
    with _EXPORT_LOCK:
        try:
            recovery = publication.Recovery(root / DRAFT_DIR, company_id, batch)
        except (OSError, ValueError, RecursionError) as exc:
            raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "核对记录或文件无法读取，请检查连接并保留现场。",
                                    status_code=503) from exc
        if command is None:
            return recovery.view
        if recovery.view["status"] != "ready" or command["plan_hash"] != recovery.view["plan_hash"]:
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "批次、文件或备份已变化，请重新预览。", status_code=409)
        try:
            recovery.apply()
        except (OSError, ValueError, RecursionError) as exc:
            raise _write_unknown() from exc
        return {"status": "restored", "batch": recovery.view["batch"], "name": recovery.view["name"],
                "absent": recovery.view["absent"]}


def check_publication(folder, *, clear=False):
    try:
        publication.check(folder, clear=clear)
    except publication.MixedVersions as exc:
        raise VoucherDraftError(
            "VOUCHER_DRAFT_UNREADABLE", f"上次发布的文件版本不一致。{exc}。已暂停写入，请核查历史备份和记入期调整，"
            "恢复同一版本后重新读取。", status_code=503,
        ) from exc
    except (OSError, ValueError, RecursionError) as exc:
        # 和坏表使用同一只读核查入口。即使重启后页面丢失请求状态，也不能放行不一致的表。
        raise VoucherDraftError(
            "VOUCHER_DRAFT_UNREADABLE", "无法确认上次发布。请检查连接，核对审核表、草稿生成参数与记入期调整，"
            "可只读核查历史备份。三者一致前暂停写入。", status_code=503,
        ) from exc


def _generation_bytes(raw, name, params):
    import json

    try:
        saved = json.loads(raw) if raw is not None else {}
    except ValueError as exc:
        raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "生成参数无法读取，未覆盖原记录。") from exc
    if not isinstance(saved, dict):
        raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "生成参数格式有误，未覆盖原记录。")
    saved[name] = params
    return json.dumps(saved, ensure_ascii=False, indent=2).encode("utf-8")


def _save_generation(folder, before, after):
    for name, raw in after.items():
        if raw == before[name]:
            continue
        if publication.snapshot(folder)[name] != before[name]:
            raise OSError("配套文件已变化")
        publication.replace_metadata(folder / name, raw)


def _generation_for(root: Path, name: str) -> tuple[dict, bool]:
    """(parameters, remembered): a table made on the command line falls back to its name's range and the defaults."""
    import json

    path = root / DRAFT_DIR / GENERATION_FILE
    try:
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        saved = {}
    if isinstance(saved, dict) and isinstance(saved.get(name), dict):
        return saved[name], True
    match = re.match(r"^凭证草稿_(\d{4}-\d{2})_(\d{4}-\d{2})\.xlsx$", name)
    if not match:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "无法从文件名确定这份审核表的起止月份。")
    inputs = draft_inputs(root)
    return {"from": match.group(1), "to": match.group(2), "month_end": True, "booked": inputs["booked"],
            "ledger": newest_ledger_snapshot(root)}, False


def rebook_invoice(root: Path, name: str, body: dict, *, bank_dir: Path | None = None, invoice_csv: Path | None = None,
                   reference_status: Path | None = None, workspace=None, company_id="") -> dict:
    """`{revision, number, month ('' = back to the issue month), reason}`: correct where an invoice is booked, then regenerate."""
    path = _draft_path(root, name)
    number = _text(body.get("number")).strip()
    month = _text(body.get("month")).strip()
    reason = _text(body.get("reason")).strip()[:40]
    dates = {i.number: i.issue_date for i in workspace.invoices} if workspace else _invoice_dates(root, invoice_csv)
    if number not in dates:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"成本发票明细里没有发票 {number}。")
    if month and (not _MONTH.match(month) or month > date.today().strftime("%Y-%m")):
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "记入期须为不晚于本月的 YYYY-MM。")
    with _EXPORT_LOCK:
        check_publication(root / DRAFT_DIR)
        params, remembered = _generation_for(root, name)
        state = _overrides_state(root)
        if body.get("revision") != state["revision"]:
            raise VoucherDraftError("VOUCHER_PERIODS_CONFLICT", "记入期调整已在别处修改，已刷新，请重新操作。", status_code=409)
        entries = _export_entries(path)
        if entries:
            try:
                related = [v for v in read_review_xlsx(path, event_slice=slice(0)) if v.source in (f"进项发票 {number}", f"销项发票 {number}")]
            except versions.READ_ERRORS as exc:
                raise _unreadable(name, exc) from exc
            # 改期会先写公司级调整并重生成，必须在两者之前拦住其他草稿中已导出的同票。
            origins = workspace.invoice_origins(number) if workspace else set()
            if any(e.get("origin") in origins for e in entries.values()) or review.export_index(entries, related, None):
                raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "这张发票已导出，请在原凭证登记更正，不能直接改期。")
        issue_month = dates[number].strftime("%Y-%m")
        if month and month != issue_month:
            state["invoices"][number] = {"month": month, "reason": reason, "updated_at": datetime.now().isoformat(timespec="seconds")}
        else:
            state["invoices"].pop(number, None)  # back to the issue month: no adjustment left
        state["revision"] += 1
        if body.get("draft_revision") is not None and body["draft_revision"] != _revision(root / DRAFT_DIR / name):
            raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "审核表已变化，请刷新。", status_code=409)
        generated = generate_draft(root, {**params, "confirm": True}, bank_dir=bank_dir, invoice_csv=invoice_csv,
                                   reference_status=reference_status, workspace=workspace, pending=state, company_id=company_id)
    return {"periods_revision": state["revision"], "generation_remembered": remembered,
            "out_of_range": bool(month) and not params["from"] <= month <= params["to"], "generated": generated}


def generate_draft(root: Path, body: dict, *, bank_dir: Path | None = None, invoice_csv: Path | None = None,
                   reference_status: Path | None = None, workspace=None, pending=None, company_id="") -> dict:
    """`{from, to, month_end?: true, booked?: [序时账_*.txt], ledger?: 科目表_*.json, confirm: true}` -> the CLI's draft."""
    import json
    from contextlib import nullcontext
    from tempfile import TemporaryDirectory

    from invoice_hub.bank.voucher_cli import NOTES
    from invoice_hub.bank.vouchers import PERIOD_OVERRIDES_FILE, CompanyPaths, prepare

    if body.get("confirm") is not True:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "生成需要确认。")
    month_from, month_to = str(body.get("from") or ""), str(body.get("to") or "")
    this_month = date.today().strftime("%Y-%m")
    if not _MONTH.match(month_from) or not _MONTH.match(month_to) or month_from > month_to:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "请选择起止年月（起不能晚于止）。")
    if month_to > this_month:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", f"不能生成未来月份（{month_to}）。")
    inputs = draft_inputs(root)
    booked = body.get("booked") or []
    ledger = body.get("ledger") or None
    # Only read-backs listed in 做账草稿/账套读回/: the page never names an arbitrary file.
    if not isinstance(booked, list) or any(name not in inputs["booked"] for name in booked):
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "只能选择 做账草稿/账套读回/ 下的 序时账_*.txt。")
    if ledger is not None and ledger not in inputs["ledgers"]:
        raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "只能选择 做账草稿/账套读回/ 下的 科目表_*.json。")
    out_dir = root / DRAFT_DIR
    readback = out_dir / READBACK_DIR
    name = f"凭证草稿_{month_from}_{month_to}.xlsx"
    path = out_dir / name
    # 改记入期已持有同一非重入锁。先用内存候选生成整个审核表，再发布调整和新表。
    with (_EXPORT_LOCK if pending is None else nullcontext()):
        if versions.linked(out_dir) or versions.linked(path):
            raise VoucherDraftError("VOUCHER_DRAFT_INVALID", "草稿目录和审核表不能使用链接。")
        check_publication(out_dir, clear=True)
        try:
            before = publication.snapshot(out_dir)
        except OSError as exc:
            raise _unreadable(name, exc) from exc
        try:
            previous = _revision(path)
        except FileNotFoundError:
            previous = None
        except OSError as exc:
            raise _unreadable(name, exc) from exc
        try:
            paths = CompanyPaths.discover(root, bank_dir=bank_dir)
            if invoice_csv is not None:
                paths.invoice_csv = invoice_csv
            paths.reference_status = reference_status
            paths.workspace = workspace
            if ledger:
                # A read-back snapshot only replaces where accounts come from; 凭证/科目表.json is not touched.
                paths.ledger = readback / ledger
            _data, _analysis, result, _tax_path, created = prepare(
                paths, out_dir, month_from, month_to, jierui.load_habits(out_dir),
                [readback / item for item in booked], bool(body.get("month_end", True)),
                overrides=pending["invoices"] if pending else None,
            )
        except (ValueError, KeyError, InvalidOperation) as exc:
            raise VoucherDraftError("VOUCHER_DRAFT_GENERATE_FAILED", f"生成失败：{exc}") from exc
        old, backup = None, None
        if path.is_file() and not path.is_symlink():
            try:
                old = _review_state(path)
            except versions.READ_ERRORS as exc:
                raise _unreadable(name, exc) from exc
            try:
                backup = versions.backup(path, previous)
            except (ValueError, OSError) as exc:
                raise VoucherDraftError("VOUCHER_DRAFT_GENERATE_FAILED", "无法安全备份到历史目录，未覆盖原表。") from exc
        with TemporaryDirectory(dir=out_dir) as staging:
            candidate = Path(staging) / name
            jierui.write_review_xlsx(candidate, result, NOTES)
            try:
                carried = _carry_review(old, candidate, workspace, Ledger.load(paths.ledger)) if old is not None else None
            except (ValueError, KeyError) as exc:
                raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", f"无法安全沿用复核记录，原表未覆盖：{exc}") from exc
            _require_revision(path, previous)
            if pending and _overrides_state(root)["revision"] != pending["revision"] - 1:
                raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "生成期间资料已变化，请刷新。", status_code=409)
            params = {"from": month_from, "to": month_to, "month_end": bool(body.get("month_end", True)),
                      "booked": list(booked), "ledger": ledger, "evidence": bool(workspace)}
            after = {**before, GENERATION_FILE: _generation_bytes(before[GENERATION_FILE], name, params)}
            if pending:
                after[PERIOD_OVERRIDES_FILE] = json.dumps(pending, ensure_ascii=False, indent=2).encode("utf-8")
            try:
                expected = _candidate_digest(candidate)
                if publication.snapshot(out_dir) != before:
                    raise VoucherDraftError("VOUCHER_DRAFT_CONFLICT", "生成参数或记入期调整已变化，请刷新。", status_code=409)
                transaction = publication.Publication(path, previous, expected, before, after, company_id=company_id)
                transaction.begin()
            except OSError as exc:
                raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "未发布审核表，请检查草稿目录、核对记录和可用空间。") from exc
            try:
                _save_generation(out_dir, before, after)
                transaction.verify()
                _require_revision(path, previous)
                try:
                    candidate.replace(path)
                except OSError:
                    if not _published(path, expected, previous):
                        raise
            except (OSError, VoucherDraftError) as exc:
                if isinstance(exc, VoucherDraftError) and exc.code == "VOUCHER_DRAFT_WRITE_UNKNOWN":
                    raise
                try:
                    transaction.rollback()
                except OSError as rollback:
                    raise _write_unknown() from rollback
                if isinstance(exc, VoucherDraftError):
                    raise
                raise VoucherDraftError("VOUCHER_DRAFT_UNREADABLE", "保存失败，已保留原审核表和调整。请检查文件占用、空间和连接。") from exc
            # 已进入替换后的核对阶段。断连时保留摘要，决不能再用旧记入期回滚新表。
            try:
                transaction.finish()
            except OSError as exc:
                raise _write_unknown() from exc
    return {
        "name": name, "tax_file_created": created, "vouchers": len(result.vouchers),
        "low_confidence": sum(1 for voucher in result.vouchers if voucher.confidence == "低"),
        "missing_accounts": len(result.missing), "backup": f"{HISTORY_DIR}/{backup}" if backup else "",
        "carried": carried,
    }
