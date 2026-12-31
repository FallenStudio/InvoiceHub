"""Read-only per-transaction bank workspace service (M2).

Reads ``StatementRow`` and ``BankReceipt`` directly from ``bank/workpaper.py`` under explicit
company/directory/layout identity — never through ``company_settlement.py`` (which flips bank
signs between payable and receivable perspectives).

Invariant order (per M2 contract):
1. Validate company + registered local ``bank_flow_dir`` identity and read company-root layout rev.
2. Bounded folder enumeration (2,000 files, 2s, no symlinks/junctions) -> opaque ``snapshot_id``.
3. Reject stale ``X-InvoiceHub-Bank-Snapshot`` with 409; never mix old and new snapshots.
4. Parse full ``WorkpaperInput`` + re-verify directory signatures/layout rev after parse.
5. Run statement/continuity/duplicate checks AND full-snapshot ``match_receipts()`` BEFORE any
   account/month/direction/keyword filter so ambiguous matches are never narrowed into false uniques.
6. Build unfiltered account/month coverage, scoped summary (separate from filtered totals), apply
   filters/sort/pagination, and sign controlled preview refs for the returned items only.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from invoice_hub.bank.checks import (
    check_continuity,
    check_statement,
    find_duplicate_rows,
)
from invoice_hub.bank.matching import MatchResult, match_receipts
from invoice_hub.bank.models import BankStatement, StatementRow
from invoice_hub.bank.workpaper import WorkpaperInput
from invoice_hub.services.company_bank import (
    BANK_CACHE_FOLDERS,
    ZERO,
    _month_key,
    _months_between,
    _optional_money,
    _statement_months,
    list_files,
)
from invoice_hub.services.company_bank_layouts import SUFFIXES, BankLayoutService
from invoice_hub.services.company_bank_previews import (
    CompanyBankStatementPreviewService,
    resolve_bank_directory_scope,
    snapshot_pdf_signatures,
)
from invoice_hub.services.company_ledger import _money
from invoice_hub.services.company_receipts import CompanyReceiptService
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.file_preview import FilePreviewError

_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
VALID_VIEWS = frozenset({"flows", "receipts", "months", "sources"})
VALID_DIRECTIONS = frozenset({"all", "in", "out"})
VALID_FLOW_MATCH_STATUSES = frozenset({"all", "matched", "unmatched", "ambiguous"})
VALID_RECEIPT_ONLY_MATCH_STATUSES = frozenset({"standalone", "undated"})
VALID_MATCH_STATUSES = VALID_FLOW_MATCH_STATUSES | VALID_RECEIPT_ONLY_MATCH_STATUSES
VALID_SORTS = frozenset({"date_desc", "date_asc", "amount_desc", "amount_asc"})
MAX_QUERY_LEN = 200
MAX_PAGE_SIZE = 200


def _account_ref(account_no: str, bank_name: str, currency: str) -> str:
    raw = f"{account_no}|{bank_name}|{currency}".encode("utf-8")
    return "acct_" + hashlib.sha256(raw).hexdigest()[:12]


def _source_ref(rel_path: str, sha256: str) -> str:
    raw = f"{rel_path}|{sha256}".encode("utf-8")
    return "src_" + hashlib.sha256(raw).hexdigest()[:12]


def _safe_tail(account_no: str) -> str:
    digits = "".join(ch for ch in account_no if ch.isalnum())
    return digits[-4:] if len(digits) >= 4 else digits


def _row_currency(statement: BankStatement) -> str:
    return (statement.currency or "CNY").strip() or "CNY"


def _is_pdf_statement(statement: BankStatement, source_path: Path | None) -> bool:
    if source_path is not None:
        return source_path.suffix.lower() == ".pdf"
    return Path(statement.source_file).suffix.lower() == ".pdf"


@dataclass
class _BankSnapshot:
    snapshot_id: str
    company_id: str
    dir_key: str
    root: Path
    bank_dir: Path
    scope: list[tuple]
    data: WorkpaperInput
    matches: MatchResult
    statement_sources: dict[int, tuple[str, Path | None, str, list[tuple] | None]]
    receipt_sources: dict[int, tuple[str, Path | None, str, list[tuple] | None]]
    sources: list[dict]
    accounts: list[dict]
    periods: list[dict]
    issues: list[dict]
    row_entries: list[dict]
    receipt_entries: list[dict]
    flags: dict[str, bool]
    latest_month: str | None
    state: str


class CompanyBankTransactionsService:
    """Bounded, read-only bank transaction & receipt query service with opaque snapshot pinning."""

    def __init__(
        self,
        registry,
        layouts: BankLayoutService,
        receipts: CompanyReceiptService,
        previews: CompanyBankStatementPreviewService,
    ) -> None:
        self.registry = registry
        self.layouts = layouts
        self.receipts = receipts
        self.previews = previews
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str, str], _BankSnapshot] = OrderedDict()

    def _validate_params(
        self,
        *,
        view: str,
        start: str,
        end: str,
        direction: str,
        match_status: str,
        sort: str,
        q: str,
        page: int,
        page_size: int,
    ) -> None:
        if view not in VALID_VIEWS:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "不支持的银行视图类型。", status_code=422, field="view")
        if start and not _MONTH_RE.match(start):
            raise CompanyRegistryError("BANK_QUERY_INVALID", "起始月份须为 YYYY-MM。", status_code=422, field="start")
        if end and not _MONTH_RE.match(end):
            raise CompanyRegistryError("BANK_QUERY_INVALID", "结束月份须为 YYYY-MM。", status_code=422, field="end")
        if start and end and start > end:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "起始月份不能晚于结束月份。", status_code=422, field="start")
        if direction not in VALID_DIRECTIONS:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "收支方向筛选无效。", status_code=422, field="direction")
        if match_status not in VALID_MATCH_STATUSES:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "回单匹配状态筛选无效。", status_code=422, field="match_status")
        # `standalone` and `undated` slice receipt rows only, while `ambiguous` applies to flow rows only;
        # reject cross-view combinations explicitly so invalid filters never fall through to unfiltered results.
        if view != "receipts" and match_status in VALID_RECEIPT_ONLY_MATCH_STATUSES:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "当前视图不支持该回单状态筛选。", status_code=422, field="match_status")
        if view == "receipts" and match_status == "ambiguous":
            raise CompanyRegistryError("BANK_QUERY_INVALID", "回单视图不支持多候选状态筛选。", status_code=422, field="match_status")
        if sort not in VALID_SORTS:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "排序方式不受支持。", status_code=422, field="sort")
        if len(q) > MAX_QUERY_LEN:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "搜索关键词过长。", status_code=422, field="q")
        if page < 1 or page_size < 1 or page_size > MAX_PAGE_SIZE:
            raise CompanyRegistryError("BANK_QUERY_INVALID", "分页参数超出范围。", status_code=422, field="page")

    def _load_snapshot(self, company_id: str, dir_key: str, expected_snapshot: str) -> _BankSnapshot:
        try:
            root, bank_dir, scope = resolve_bank_directory_scope(self.registry, company_id, dir_key)
        except FilePreviewError as exc:
            raise CompanyRegistryError(exc.code.upper(), str(exc), status_code=exc.status_code) from None

        signatures, complete = list_files(bank_dir, SUFFIXES)
        if not complete:
            raise CompanyRegistryError(
                "BANK_DIR_UNREADABLE",
                "银行流水目录文件过多或无法完整读取，未返回部分结果。",
                status_code=409,
            )
        try:
            layout_rev = self.layouts.layout_revision_for_root(root)
        except (OSError, ValueError):
            raise CompanyRegistryError(
                "BANK_LAYOUT_UNREADABLE",
                "银行版式档案不可读，请检查公司资料夹。",
                status_code=409,
            ) from None

        sig_payload = [[path, list(sig)] for path, sig in sorted(signatures.items())]
        snapshot_id = hashlib.sha256(
            json.dumps([company_id, dir_key, scope, layout_rev, sig_payload], separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:24]

        if expected_snapshot and expected_snapshot != snapshot_id:
            raise CompanyRegistryError(
                "BANK_SNAPSHOT_STALE",
                "银行流水来源或版式已变化，请重新读取。",
                status_code=409,
            )

        cache_key = (company_id, dir_key, snapshot_id)
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._cache.move_to_end(cache_key)
                return cached

        paths = [Path(path) for path in sorted(signatures)]
        try:
            data = self.layouts.discover_for_root(root, paths, parse_receipts=True)
        except Exception as exc:
            raise CompanyRegistryError("BANK_READ_FAILED", f"银行流水读取失败：{exc}", status_code=409) from None

        # Post-parse integrity check: refuse to publish or cache if files/layout mutated mid-parse.
        after_sigs, after_complete = list_files(bank_dir, SUFFIXES)
        try:
            after_layout_rev = self.layouts.layout_revision_for_root(root)
            _, _, after_scope = resolve_bank_directory_scope(self.registry, company_id, dir_key)
        except (OSError, ValueError, FilePreviewError):
            after_layout_rev = None
            after_scope = None
        if not after_complete or after_sigs != signatures or after_layout_rev != layout_rev or after_scope != scope:
            raise CompanyRegistryError(
                "BANK_SNAPSHOT_STALE",
                "银行流水读取期间来源发生变化，请重新读取。",
                status_code=409,
            )

        snapshot = self._build_snapshot(company_id, dir_key, root, bank_dir, scope, snapshot_id, data)
        with self._lock:
            self._cache[cache_key] = snapshot
            self._cache.move_to_end(cache_key)
            while len(self._cache) > BANK_CACHE_FOLDERS:
                self._cache.popitem(last=False)
        return snapshot

    def _build_snapshot(
        self,
        company_id: str,
        dir_key: str,
        root: Path,
        bank_dir: Path,
        scope: list[tuple],
        snapshot_id: str,
        data: WorkpaperInput,
    ) -> _BankSnapshot:
        # 1. Resolve unique source paths & preview manifests.
        stmt_candidates: dict[tuple[str, str], list[Path]] = defaultdict(list)
        rcpt_candidates: dict[tuple[str, str], list[Path]] = defaultdict(list)
        source_by_path: dict[Path, dict] = {}
        sources_list: list[dict] = []
        preview_manifest: dict[str, tuple[Path, str, list[tuple]]] = {}

        for src in data.sources:
            try:
                rel_name = src.path.relative_to(bank_dir).as_posix()
            except ValueError:
                rel_name = src.path.name
            sref = _source_ref(rel_name, src.sha256)
            if src.kind == "对账单":
                stmt_candidates[(src.path.name, src.sha256)].append(src.path)
            elif src.kind == "回单":
                rcpt_candidates[(src.path.name, src.sha256)].append(src.path)

            is_pdf = src.path.suffix.lower() == ".pdf"
            file_sigs: list[tuple] | None = None
            if is_pdf and src.kind in ("对账单", "回单"):
                try:
                    file_sigs = snapshot_pdf_signatures(bank_dir, src.path)
                except FilePreviewError:
                    file_sigs = None
            kind_code = {"对账单": "statement", "回单": "receipt"}.get(src.kind, "unrecognized")
            item = {
                "source_ref": sref,
                "display_name": rel_name,
                "file_name": src.path.name,
                "kind": kind_code,
                "kind_label": src.kind,
                "status": "ok" if kind_code in ("statement", "receipt") else "unrecognized",
                "adapter": "",
                "period_start": None,
                "period_end": None,
                "row_count": 0,
                "receipt_count": 0,
                "previewable": False,
                "preview": None,
                "note": src.note or "",
                "_path": src.path,
                "_sha256": src.sha256,
                "_sigs": file_sigs,
            }
            source_by_path[src.path] = item
            sources_list.append(item)

        # Ambiguous duplicate (name + sha256) PDFs must never register arbitrary preview paths.
        for item in sources_list:
            path: Path = item["_path"]
            sha: str = item["_sha256"]
            sigs: list[tuple] | None = item["_sigs"]
            kind_code = item["kind"]
            unique_ok = (
                (kind_code == "statement" and len(stmt_candidates.get((path.name, sha), [])) == 1)
                or (kind_code == "receipt" and len(rcpt_candidates.get((path.name, sha), [])) == 1)
            )
            if unique_ok and sigs is not None:
                preview_manifest[item["source_ref"]] = (path, sha, sigs)
                item["previewable"] = True
                item["preview"] = self.previews.sign_ref(
                    company_id=company_id,
                    dir_key=dir_key,
                    scope=scope,
                    snapshot_id=snapshot_id,
                    source_ref=item["source_ref"],
                    source_sha256=sha,
                    page=1,
                    file_signatures=sigs,
                )
        self.previews.register_manifest(company_id, dir_key, snapshot_id, preview_manifest)

        # Map each BankStatement and BankReceipt back to its unique source metadata.
        statement_sources: dict[int, tuple[str, Path | None, str, list[tuple] | None]] = {}
        for st in data.statements:
            cands = stmt_candidates.get((st.source_file, st.source_sha256), [])
            if len(cands) == 1 and cands[0] in source_by_path:
                src_item = source_by_path[cands[0]]
                src_item["adapter"] = st.adapter
                src_item["period_start"] = st.period_start.isoformat()
                src_item["period_end"] = st.period_end.isoformat()
                src_item["row_count"] = len(st.rows)
                statement_sources[id(st)] = (
                    src_item["source_ref"],
                    cands[0],
                    st.source_sha256,
                    src_item["_sigs"],
                )
            else:
                statement_sources[id(st)] = (_source_ref(st.source_file, st.source_sha256), None, st.source_sha256, None)

        receipt_sources: dict[int, tuple[str, Path | None, str, list[tuple] | None]] = {}
        for rc in data.receipts:
            cands = rcpt_candidates.get((rc.source_file, rc.source_sha256), [])
            if len(cands) == 1 and cands[0] in source_by_path:
                src_item = source_by_path[cands[0]]
                src_item["adapter"] = rc.adapter
                src_item["receipt_count"] += 1
                receipt_sources[id(rc)] = (
                    src_item["source_ref"],
                    cands[0],
                    rc.source_sha256,
                    src_item["_sigs"],
                )
            else:
                receipt_sources[id(rc)] = (_source_ref(rc.source_file, rc.source_sha256), None, rc.source_sha256, None)

        # 2. Run all checks on the full snapshot.
        issues: list[dict] = []
        row_issue_codes: dict[str, list[str]] = defaultdict(list)
        statement_balance_errors: set[str] = set()
        account_balance_errors: set[str] = set()
        opening_mismatches: set[tuple[str, str]] = set()
        account_conflicts: set[str] = set()
        account_unverified_controls: set[str] = set()
        receipt_read_complete = True
        source_conflict = False

        for issue in data.issues:
            issues.append(
                {
                    "level": issue.level,
                    "code": issue.code,
                    "message": issue.message,
                    "account_ref": None,
                    "source_ref": None,
                    "row_id": issue.row_id or None,
                    "action": "check_sources",
                }
            )
            if issue.code in ("BANK_SOURCE_UNREADABLE", "RECEIPT_PARSE_FAILED", "UNRECOGNIZED_FILE"):
                receipt_read_complete = False

        by_account: dict[str, list[BankStatement]] = defaultdict(list)
        st_by_id = {st.statement_id: st for st in data.statements}
        for st in data.statements:
            aref = _account_ref(st.account_no, st.bank_name, _row_currency(st))
            by_account[aref].append(st)
            sref = statement_sources[id(st)][0]
            if st.baseline and not st.baseline.get("verified", True):
                account_unverified_controls.add(aref)
                missing = "、".join(st.baseline.get("missing") or [])
                issues.append(
                    {
                        "level": "提示",
                        "code": "MONTH_CONTROLS_INCOMPLETE",
                        "message": f"{st.source_file} 缺少{missing}，余额相符仅说明已提取的流水对得上。",
                        "account_ref": aref,
                        "source_ref": sref,
                        "row_id": None,
                        "action": "check_sources",
                    }
                )
            for item in check_statement(st):
                if item.level == "错误":
                    statement_balance_errors.add(st.statement_id)
                    account_balance_errors.add(aref)
                if item.row_id:
                    row_issue_codes[item.row_id].append(item.code)
                issues.append(
                    {
                        "level": item.level,
                        "code": item.code,
                        "message": f"{st.source_file}：{item.message}",
                        "account_ref": aref,
                        "source_ref": sref,
                        "row_id": item.row_id or None,
                        "action": "inspect_flow" if item.row_id else "check_sources",
                    }
                )

        # check_continuity 只按账号分组。先沿用工作区的银行、币种和账号边界，避免串户。
        for aref, statements in by_account.items():
            for item in check_continuity(statements):
                st = st_by_id[item.statement_id]
                if item.code == "PERIOD_OVERLAP":
                    source_conflict = True
                    account_conflicts.add(aref)
                elif item.code == "OPENING_MISMATCH":
                    # 错误指向后一份对账单。范围合计按月判定可信度，跨月单只标记期初所在月。
                    account_balance_errors.add(aref)
                    opening_mismatches.add((aref, _month_key(st.period_start)))
                issues.append(
                    {
                        "level": item.level,
                        "code": item.code,
                        "message": item.message,
                        "account_ref": aref,
                        "source_ref": statement_sources[id(st)][0],
                        "row_id": item.row_id or None,
                        "action": "check_sources",
                    }
                )

        all_rows: list[tuple[BankStatement, StatementRow]] = [
            (st, row) for st in data.statements for row in st.rows
        ]
        dup_issues = find_duplicate_rows([row for _, row in all_rows])
        for item in dup_issues:
            source_conflict = True
            if item.row_id:
                row_issue_codes[item.row_id].append(item.code)
            st = st_by_id.get(item.statement_id)
            aref = _account_ref(st.account_no, st.bank_name, _row_currency(st)) if st else None
            if aref:
                account_conflicts.add(aref)
            issues.append(
                {
                    "level": item.level,
                    "code": item.code,
                    "message": item.message,
                    "account_ref": aref,
                    "source_ref": statement_sources[id(st)][0] if st else None,
                    "row_id": item.row_id or None,
                    "action": "inspect_flow" if item.row_id else "check_sources",
                }
            )

        # 3. Full-snapshot receipt matching BEFORE any filter.
        matches = match_receipts([row for _, row in all_rows], data.receipts)
        ambiguous_set = set(matches.ambiguous_rows)

        # 4. Build accounts and monthly coverage with explicit independent status flags.
        # Detect duplicate last-4 tails so labels stay distinguishable.
        tail_counts: dict[str, int] = defaultdict(int)
        for _aref, sts in by_account.items():
            tail_counts[_safe_tail(sts[0].account_no)] += 1

        accounts: list[dict] = []
        periods: list[dict] = []
        all_months: set[str] = set()
        any_missing_months = False
        month_overlap_accounts: dict[str, set[str]] = defaultdict(set)

        for aref in sorted(by_account):
            sts = sorted(by_account[aref], key=lambda s: (s.period_start, s.period_end, s.source_file))
            sample = sts[0]
            currency = _row_currency(sample)
            tail = _safe_tail(sample.account_no)
            bank_title = sample.bank_name or "银行账户"
            if tail_counts[tail] > 1:
                suffix = f"（{sample.account_name or sample.account_no[-6:]} · {currency}）"
            else:
                suffix = f"（{currency}）" if currency != "CNY" else ""
            label = f"{bank_title} 尾号{tail}{suffix}" if tail else f"{bank_title}{suffix}"

            monthly: dict[str, dict] = {}
            monthly_stmt_ids: dict[str, set[str]] = defaultdict(set)
            for st in sts:
                for month, values in _statement_months(st).items():
                    if month in monthly:
                        month_overlap_accounts[aref].add(month)
                        source_conflict = True
                        account_conflicts.add(aref)
                    monthly.setdefault(month, values)
                    monthly_stmt_ids[month].add(st.statement_id)

            first_month, last_month = min(monthly), max(monthly)
            span = _months_between(first_month, last_month)
            missing_months = [m for m in span if m not in monthly]
            if missing_months:
                any_missing_months = True
            all_months.update(monthly.keys())

            acct_balance_ok = aref not in account_balance_errors
            acct_period_ok = len(missing_months) == 0
            acct_controls_ok = aref not in account_unverified_controls
            acct_conflict = aref in account_conflicts

            accounts.append(
                {
                    "account_ref": aref,
                    "label": label,
                    "account_name": sample.account_name or "",
                    "bank_name": sample.bank_name or "",
                    "account_tail": tail,
                    "currency": currency,
                    "first_month": first_month,
                    "last_month": last_month,
                    "missing_months": missing_months,
                    "statement_count": len(sts),
                    "row_count": sum(len(s.rows) for s in sts),
                    "balance_chain_ok": acct_balance_ok,
                    "period_coverage_ok": acct_period_ok,
                    "month_controls_verified": acct_controls_ok,
                    "source_conflict": acct_conflict,
                    "ok": acct_balance_ok and acct_period_ok and not acct_conflict,
                }
            )

            # Per-month receipt matching counts for this account.
            acct_month_matches: dict[str, dict[str, int]] = defaultdict(
                lambda: {"matched": 0, "unmatched": 0, "ambiguous": 0}
            )
            for st in sts:
                for row in st.rows:
                    mk = _month_key(row.booking_date)
                    if row.row_id in matches.row_to_receipt:
                        acct_month_matches[mk]["matched"] += 1
                    elif row.row_id in ambiguous_set:
                        acct_month_matches[mk]["ambiguous"] += 1
                    else:
                        acct_month_matches[mk]["unmatched"] += 1

            for month in span:
                if month not in monthly:
                    periods.append(
                        {
                            "account_ref": aref,
                            "account_label": label,
                            "currency": currency,
                            "month": month,
                            "opening": None,
                            "inflow": None,
                            "outflow": None,
                            "closing": None,
                            "rows": 0,
                            "missing": True,
                            "balance_chain_ok": False,
                            "period_coverage_ok": False,
                            "month_controls_verified": False,
                            "source_conflict": False,
                            "ok": False,
                            "matched_rows": 0,
                            "unmatched_rows": 0,
                            "ambiguous_rows": 0,
                        }
                    )
                    continue
                bucket = monthly[month]
                st_ids = monthly_stmt_ids[month]
                month_conflict = month in month_overlap_accounts[aref]
                month_bal_ok = (
                    (aref, month) not in opening_mismatches
                    and not any(sid in statement_balance_errors for sid in st_ids)
                    and bucket["opening"] + bucket["inflow"] - bucket["outflow"] == bucket["closing"]
                )
                month_ctrl_ok = all(
                    (st_by_id[sid].baseline is None or bool(st_by_id[sid].baseline.get("verified", True)))
                    for sid in st_ids
                    if sid in st_by_id
                )
                mc = acct_month_matches[month]
                periods.append(
                    {
                        "account_ref": aref,
                        "account_label": label,
                        "currency": currency,
                        "month": month,
                        "opening": None if month_conflict else _optional_money(bucket["opening"]),
                        "inflow": None if month_conflict else _money(bucket["inflow"]),
                        "outflow": None if month_conflict else _money(bucket["outflow"]),
                        "closing": None if month_conflict else _optional_money(bucket["closing"]),
                        "rows": bucket["rows"],
                        "missing": False,
                        "balance_chain_ok": month_bal_ok,
                        "period_coverage_ok": True,
                        "month_controls_verified": month_ctrl_ok,
                        "source_conflict": month_conflict,
                        "ok": month_bal_ok and not month_conflict,
                        "matched_rows": mc["matched"],
                        "unmatched_rows": mc["unmatched"],
                        "ambiguous_rows": mc["ambiguous"],
                    }
                )

        # 5. Build normalized row entries & receipt entries (preview refs signed on-demand per page).
        row_entries: list[dict] = []
        row_to_account_ref: dict[str, str] = {}
        row_to_month: dict[str, str] = {}
        for st, row in all_rows:
            aref = _account_ref(st.account_no, st.bank_name, _row_currency(st))
            sref, spath, ssha, ssigs = statement_sources[id(st)]
            row_to_account_ref[row.row_id] = aref
            mk = _month_key(row.booking_date)
            row_to_month[row.row_id] = mk

            if row.row_id in matches.row_to_receipt:
                m_status = "matched"
                m_method = matches.method.get(row.row_id)
                m_receipt_ref = f"receipt:{matches.row_to_receipt[row.row_id]}"
            elif row.row_id in ambiguous_set:
                m_status = "ambiguous"
                m_method = None
                m_receipt_ref = None
            else:
                m_status = "unmatched"
                m_method = None
                m_receipt_ref = None

            is_pdf = _is_pdf_statement(st, spath)
            pdf_page = row.page if (is_pdf and isinstance(row.page, int) and row.page >= 1) else None
            direction_code = "in" if row.inflow > ZERO else "out"
            amount_dec = row.inflow if row.inflow > ZERO else row.outflow
            row_entries.append(
                {
                    "id": row.row_id,
                    "account_ref": aref,
                    "source_ref": sref,
                    "source_display_name": source_by_path[spath]["display_name"] if spath in source_by_path else st.source_file,
                    "month": mk,
                    "booking_date": row.booking_date.isoformat(),
                    "value_date": row.value_date.isoformat() if row.value_date else None,
                    "direction": direction_code,
                    "inflow": _money(row.inflow),
                    "outflow": _money(row.outflow),
                    "_amount_dec": amount_dec,
                    "_inflow_dec": row.inflow,
                    "_outflow_dec": row.outflow,
                    "balance": _optional_money(row.balance),
                    "currency": _row_currency(st),
                    "counterparty": row.counterparty.name or "",
                    "counterparty_tail": _safe_tail(row.counterparty.account) if row.counterparty.account else None,
                    "counterparty_bank": row.counterparty.bank or "",
                    "txn_type": row.txn_type or "",
                    "details": row.details or "",
                    "reference": row.reference or "",
                    "flow_no": row.flow_no or "",
                    "page": pdf_page,
                    "source_row": row.seq if not is_pdf else None,
                    "match": {
                        "status": m_status,
                        "method": m_method,
                        "receipt_ref": m_receipt_ref,
                    },
                    "issue_codes": list(dict.fromkeys(row_issue_codes.get(row.row_id, []))),
                    "_preview_meta": (sref, ssha, pdf_page, ssigs) if (pdf_page is not None and ssigs is not None and sref in preview_manifest) else None,
                }
            )

        # Build receipt entries with full-snapshot back-links to matched flows.
        receipt_to_flows: dict[str, list[str]] = defaultdict(list)
        for rid, rcpt_id in matches.row_to_receipt.items():
            receipt_to_flows[rcpt_id].append(rid)

        receipt_entries: list[dict] = []
        for rc in data.receipts:
            sref, spath, ssha, ssigs = receipt_sources[id(rc)]
            matched_flows = receipt_to_flows.get(rc.receipt_id, [])
            rc_month = _month_key(rc.txn_date) if rc.txn_date else None
            rc_account_refs = sorted({row_to_account_ref[fid] for fid in matched_flows if fid in row_to_account_ref})
            is_pdf = spath is not None and spath.suffix.lower() == ".pdf"
            pdf_page = rc.page if (is_pdf and isinstance(rc.page, int) and rc.page >= 1) else None
            receipt_entries.append(
                {
                    "id": f"receipt:{rc.receipt_id}",
                    "receipt_id": rc.receipt_id,
                    "source_ref": sref,
                    "source_display_name": source_by_path[spath]["display_name"] if spath in source_by_path else rc.source_file,
                    "txn_date": rc.txn_date.isoformat() if rc.txn_date else None,
                    "month": rc_month,
                    "amount": _optional_money(rc.amount),
                    "direction": {"收入": "in", "支出": "out"}.get(rc.direction, "unknown"),
                    "payer_name": rc.payer.name or "",
                    "payer_tail": _safe_tail(rc.payer.account) if rc.payer.account else None,
                    "payee_name": rc.payee.name or "",
                    "payee_tail": _safe_tail(rc.payee.account) if rc.payee.account else None,
                    "title": rc.title or "",
                    "purpose": rc.purpose or rc.remark or rc.fee_name or "",
                    "flow_no": rc.flow_no or "",
                    "receipt_no": rc.receipt_no or "",
                    "page": pdf_page,
                    "matched_flow_ids": matched_flows,
                    "match_status": "matched" if matched_flows else "standalone",
                    "account_refs": rc_account_refs,
                    "_raw_receipt": rc,
                    "_preview_meta": (sref, ssha, pdf_page, ssigs, spath) if (pdf_page is not None and ssigs is not None and sref in preview_manifest) else None,
                }
            )

        # Clean internal keys from sources before caching.
        clean_sources = [
            {k: v for k, v in item.items() if not k.startswith("_")}
            for item in sources_list
        ]

        unrecognized_count = sum(1 for s in clean_sources if s["kind"] == "unrecognized")
        balance_chain_ok = len(account_balance_errors) == 0 and len(statement_balance_errors) == 0
        period_coverage_ok = not any_missing_months
        month_controls_verified = len(account_unverified_controls) == 0
        latest_month = max(all_months) if all_months else None

        if not data.sources:
            state = "empty"
        elif not data.statements and not data.receipts:
            state = "unrecognized"
        elif unrecognized_count > 0 or not balance_chain_ok or not period_coverage_ok or source_conflict or not receipt_read_complete:
            state = "partial"
        else:
            state = "ok"

        return _BankSnapshot(
            snapshot_id=snapshot_id,
            company_id=company_id,
            dir_key=dir_key,
            root=root,
            bank_dir=bank_dir,
            scope=scope,
            data=data,
            matches=matches,
            statement_sources=statement_sources,
            receipt_sources=receipt_sources,
            sources=clean_sources,
            accounts=accounts,
            periods=periods,
            issues=issues,
            row_entries=row_entries,
            receipt_entries=receipt_entries,
            flags={
                "balance_chain_ok": balance_chain_ok,
                "period_coverage_ok": period_coverage_ok,
                "month_controls_verified": month_controls_verified,
                "receipt_read_complete": receipt_read_complete,
                "source_conflict": source_conflict,
                "complete": state == "ok" and month_controls_verified,
            },
            latest_month=latest_month,
            state=state,
        )

    def _sign_row(self, snap: _BankSnapshot, entry: dict) -> dict:
        preview = None
        meta = entry["_preview_meta"]
        if meta is not None:
            sref, ssha, pdf_page, ssigs = meta
            preview = self.previews.sign_ref(
                company_id=snap.company_id,
                dir_key=snap.dir_key,
                scope=snap.scope,
                snapshot_id=snap.snapshot_id,
                source_ref=sref,
                source_sha256=ssha,
                page=pdf_page,
                file_signatures=ssigs,
            )
        return {
            **{k: v for k, v in entry.items() if not k.startswith("_")},
            "preview": preview,
        }

    def _sign_receipt(self, snap: _BankSnapshot, entry: dict) -> dict:
        preview = None
        meta = entry["_preview_meta"]
        if meta is not None:
            sref, ssha, pdf_page, ssigs, spath = meta
            if snap.dir_key == "bank_flow_dir" and spath is not None:
                # Preserve exact 5-field receipt preview contract for the standard bank folder.
                try:
                    _, rc_scope = self.receipts._context(snap.company_id)
                    _, rc_sigs = self.receipts._source(snap.bank_dir, spath)
                    rc = entry["_raw_receipt"]
                    preview = {
                        "kind": "receipt",
                        "company_id": snap.company_id,
                        "receipt_id": rc.receipt_id,
                        "token": self.receipts._token(snap.company_id, rc_scope, rc, rc_sigs),
                        "page": rc.page,
                    }
                except FilePreviewError:
                    preview = None
            else:
                preview = self.previews.sign_ref(
                    company_id=snap.company_id,
                    dir_key=snap.dir_key,
                    scope=snap.scope,
                    snapshot_id=snap.snapshot_id,
                    source_ref=sref,
                    source_sha256=ssha,
                    page=pdf_page,
                    file_signatures=ssigs,
                )
        return {
            **{k: v for k, v in entry.items() if not k.startswith("_")},
            "preview": preview,
        }

    def query(
        self,
        company_id: str,
        *,
        dir_key: str = "bank_flow_dir",
        view: str = "flows",
        start: str = "",
        end: str = "",
        account_ref: str = "",
        direction: str = "all",
        match_status: str = "all",
        source_ref: str = "",
        q: str = "",
        sort: str = "date_desc",
        page: int = 1,
        page_size: int = 100,
        expected_snapshot: str = "",
    ) -> dict:
        self._validate_params(
            view=view,
            start=start,
            end=end,
            direction=direction,
            match_status=match_status,
            sort=sort,
            q=q,
            page=page,
            page_size=page_size,
        )
        snap = self._load_snapshot(company_id, dir_key, expected_snapshot)

        # Validate account_ref / source_ref belong to this snapshot when explicitly supplied.
        if account_ref and not any(a["account_ref"] == account_ref for a in snap.accounts):
            raise CompanyRegistryError("BANK_ACCOUNT_NOT_FOUND", "当前快照中不存在该银行账户。", status_code=422, field="account_ref")
        if source_ref and not any(s["source_ref"] == source_ref for s in snap.sources):
            raise CompanyRegistryError("BANK_SOURCE_NOT_FOUND", "当前快照中不存在该来源文件。", status_code=422, field="source_ref")

        # 1. Scope rows & periods (account + start/end only, BEFORE direction/match_status/q/source filters).
        def in_scope_month(month: str | None) -> bool:
            if not start and not end:
                return True
            if not month:
                return False
            if start and month < start:
                return False
            if end and month > end:
                return False
            return True

        scoped_periods = [
            p
            for p in snap.periods
            if (not account_ref or p["account_ref"] == account_ref) and in_scope_month(p["month"])
        ]
        scoped_rows = [
            r
            for r in snap.row_entries
            if (not account_ref or r["account_ref"] == account_ref) and in_scope_month(r["month"])
        ]

        # Compute scope_totals (never sum different currencies; opening/closing null if missing/conflict/multi-currency).
        scoped_accounts = [a for a in snap.accounts if not account_ref or a["account_ref"] == account_ref]
        currencies = sorted({a["currency"] for a in scoped_accounts})
        multi_currency = len(currencies) > 1
        any_scoped_missing = any(p["missing"] for p in scoped_periods)
        any_scoped_conflict = any(p["source_conflict"] for p in scoped_periods)
        any_scoped_bal_err = any(not p["balance_chain_ok"] for p in scoped_periods if not p["missing"])
        trusted_scope = bool(scoped_periods) and not multi_currency and not any_scoped_missing and not any_scoped_conflict and not any_scoped_bal_err

        scope_opening: Decimal | None = None
        scope_closing: Decimal | None = None
        scope_inflow: Decimal | None = None
        scope_outflow: Decimal | None = None
        if not multi_currency and not any_scoped_conflict and scoped_periods:
            scope_inflow = sum((r["_inflow_dec"] for r in scoped_rows), ZERO)
            scope_outflow = sum((r["_outflow_dec"] for r in scoped_rows), ZERO)
            if not any_scoped_missing:
                by_acct_periods: dict[str, list[dict]] = defaultdict(list)
                for p in scoped_periods:
                    by_acct_periods[p["account_ref"]].append(p)
                open_sum = ZERO
                close_sum = ZERO
                valid_oc = True
                for plist in by_acct_periods.values():
                    plist.sort(key=lambda item: item["month"])
                    first_open = plist[0]["opening"]
                    last_close = plist[-1]["closing"]
                    if first_open is None or last_close is None:
                        valid_oc = False
                        break
                    open_sum += Decimal(first_open)
                    close_sum += Decimal(last_close)
                if valid_oc:
                    scope_opening = open_sum
                    scope_closing = close_sum

        # Scoped receipt coverage (undated receipts stay explicit, never forced into a month).
        scoped_matched = sum(1 for r in scoped_rows if r["match"]["status"] == "matched")
        scoped_unmatched = sum(1 for r in scoped_rows if r["match"]["status"] == "unmatched")
        scoped_ambiguous = sum(1 for r in scoped_rows if r["match"]["status"] == "ambiguous")
        undated_receipts = [rc for rc in snap.receipt_entries if rc["month"] is None]
        scoped_standalone_receipts = [
            rc
            for rc in snap.receipt_entries
            if rc["match_status"] == "standalone" and rc["month"] is not None and in_scope_month(rc["month"])
        ]

        coverage = {
            "total_flows": len(scoped_rows),
            "matched": scoped_matched,
            "unmatched": scoped_unmatched,
            "ambiguous": scoped_ambiguous,
            "standalone_receipts": len(scoped_standalone_receipts),
            "undated_receipts": len(undated_receipts),
            "complete": snap.flags["receipt_read_complete"] and not any_scoped_conflict,
        }

        # 2. Apply full query filters on rows.
        tokens = [tok.lower() for tok in q.strip().split() if tok]
        filtered_rows: list[dict] = []
        for r in scoped_rows:
            if direction != "all" and r["direction"] != direction:
                continue
            if match_status != "all" and r["match"]["status"] != match_status:
                continue
            if source_ref and r["source_ref"] != source_ref:
                continue
            if tokens:
                haystack = " ".join(
                    [
                        r["booking_date"],
                        r["counterparty"],
                        r["details"],
                        r["reference"],
                        r["flow_no"],
                        r["txn_type"],
                        r["inflow"],
                        r["outflow"],
                    ]
                ).lower()
                if not all(tok in haystack for tok in tokens):
                    continue
            filtered_rows.append(r)

        filtered_currencies = sorted({r["currency"] for r in filtered_rows})
        filtered_multi_currency = len(filtered_currencies) > 1
        filtered_inflow = None if filtered_multi_currency else sum((r["_inflow_dec"] for r in filtered_rows), ZERO)
        filtered_outflow = None if filtered_multi_currency else sum((r["_outflow_dec"] for r in filtered_rows), ZERO)

        summary = {
            "scope_totals": {
                "opening": _optional_money(scope_opening),
                "inflow": _optional_money(scope_inflow),
                "outflow": _optional_money(scope_outflow),
                "closing": _optional_money(scope_closing),
                "row_count": len(scoped_rows),
                "currencies": currencies,
                "multi_currency": multi_currency,
                "complete": not any_scoped_missing and not any_scoped_conflict and not any_scoped_bal_err,
                "trusted": trusted_scope,
            },
            "filtered_totals": {
                "inflow": _optional_money(filtered_inflow),
                "outflow": _optional_money(filtered_outflow),
                "row_count": len(filtered_rows),
                "currencies": filtered_currencies,
                "multi_currency": filtered_multi_currency,
            },
        }

        # 3. Sort filtered rows.
        if sort == "date_desc":
            filtered_rows.sort(key=lambda r: (r["booking_date"], r["id"]), reverse=True)
        elif sort == "date_asc":
            filtered_rows.sort(key=lambda r: (r["booking_date"], r["id"]))
        elif sort == "amount_desc":
            filtered_rows.sort(key=lambda r: (r["_amount_dec"], r["booking_date"], r["id"]), reverse=True)
        elif sort == "amount_asc":
            filtered_rows.sort(key=lambda r: (r["_amount_dec"], r["booking_date"], r["id"]))

        # Filter receipts by scope/direction/source/keyword first so `receipt_counts` reflects the full
        # matching set across pages before applying the `match_status` slice and pagination.
        base_receipts: list[dict] = []
        for rc in snap.receipt_entries:
            if source_ref and rc["source_ref"] != source_ref:
                continue
            if account_ref and rc["account_refs"] and account_ref not in rc["account_refs"]:
                continue
            if (start or end) and rc["month"] is not None and not in_scope_month(rc["month"]):
                continue
            if direction != "all" and rc["direction"] not in (direction, "unknown"):
                continue
            if tokens:
                haystack = " ".join(
                    [
                        rc["txn_date"] or "",
                        rc["payer_name"],
                        rc["payee_name"],
                        rc["purpose"],
                        rc["title"],
                        rc["flow_no"],
                        rc["receipt_no"],
                        rc["amount"] or "",
                    ]
                ).lower()
                if not all(tok in haystack for tok in tokens):
                    continue
            base_receipts.append(rc)

        receipt_counts = {
            "all": len(base_receipts),
            "matched": sum(1 for rc in base_receipts if rc["match_status"] == "matched"),
            "standalone": sum(
                1 for rc in base_receipts if rc["match_status"] == "standalone" and rc["month"] is not None
            ),
            "undated": sum(1 for rc in base_receipts if rc["month"] is None),
        }

        # Exact per-month standalone receipt counts for MonthReview matrix without a 200-item fetch cap.
        standalone_receipts_by_month: dict[str, int] = defaultdict(int)
        for rc in snap.receipt_entries:
            if rc["match_status"] == "standalone" and rc["month"] is not None:
                if account_ref and rc["account_refs"] and account_ref not in rc["account_refs"]:
                    continue
                if in_scope_month(rc["month"]):
                    standalone_receipts_by_month[rc["month"]] += 1

        filtered_receipts: list[dict] = []
        for rc in base_receipts:
            if match_status == "matched" and rc["match_status"] != "matched":
                continue
            if match_status == "unmatched" and rc["match_status"] != "standalone":
                continue
            if match_status == "standalone" and not (rc["match_status"] == "standalone" and rc["month"] is not None):
                continue
            if match_status == "undated" and rc["month"] is not None:
                continue
            filtered_receipts.append(rc)
        filtered_receipts.sort(key=lambda r: (r["txn_date"] or "", r["id"]), reverse=True)

        # 4. Paginate according to requested `view`.
        offset = (page - 1) * page_size
        if view == "flows":
            total = len(filtered_rows)
            page_rows = filtered_rows[offset : offset + page_size]
            signed_rows = [self._sign_row(snap, r) for r in page_rows]
            # Include matched receipts referenced by rows on this page so the detail drawer opens cleanly.
            needed_rcpt_refs = {r["match"]["receipt_ref"] for r in signed_rows if r["match"]["receipt_ref"]}
            signed_receipts = [
                self._sign_receipt(snap, rc) for rc in snap.receipt_entries if rc["id"] in needed_rcpt_refs
            ]
        elif view == "receipts":
            total = len(filtered_receipts)
            page_rcpts = filtered_receipts[offset : offset + page_size]
            signed_receipts = [self._sign_receipt(snap, rc) for rc in page_rcpts]
            needed_flow_ids = {fid for rc in signed_receipts for fid in rc["matched_flow_ids"]}
            signed_rows = [self._sign_row(snap, r) for r in snap.row_entries if r["id"] in needed_flow_ids]
        elif view == "months":
            total = len(scoped_periods)
            signed_rows = []
            signed_receipts = []
        else:  # sources
            total = len(snap.sources)
            signed_rows = []
            signed_receipts = []

        return {
            "ok": True,
            "company_id": company_id,
            "dir_key": dir_key,
            "snapshot_id": snap.snapshot_id,
            "state": snap.state,
            "scope": {
                "start": start or None,
                "end": end or None,
                "latest_month": snap.latest_month,
                **snap.flags,
            },
            "accounts": snap.accounts,
            "periods": scoped_periods,
            "summary": summary,
            "coverage": coverage,
            "receipt_counts": receipt_counts,
            "standalone_receipts_by_month": dict(standalone_receipts_by_month),
            "rows": signed_rows,
            "receipts": signed_receipts,
            "sources": snap.sources,
            "issues": snap.issues,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": total,
                "has_next": offset + page_size < total,
            },
        }
