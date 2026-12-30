"""Per-company read-only directory views (WS-07 step 2).

For every subfolder in the company registry this service reports the last projection the app
built for that folder (its own TargetProfile, the same one it would get as watch_dir) and, on
request, whether that projection is out of date. Only the active watch_dir is monitored: other
folders are never scanned in the background, rebuilt or written here. The freshness check is a
bounded, read-only signature comparison against the folder's ``processed_files.json``; it does
not use MonitorState, whose constructor creates directories and whose loader repairs files.

Invoice lists for a non-active folder come from a throwaway ``InvoiceListService`` bound to that
folder's profile, of which only the read-only ``list_invoices`` is called. Its rows keep the
homepage shape but are marked read-only: preview, print, rename and delete stay bound to the
active directory and revalidate ``target_id``, so they cannot act on these rows.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import defaultdict
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path
from typing import Callable

from invoice_hub.domain.models import TargetProfile
from invoice_hub.extraction.parsers import SUPPORTED_EXTS
from invoice_hub.monitoring.state import PROCESSED_FILE_NAME
from invoice_hub.monitoring.state import canonical_path as monitor_path_key
from invoice_hub.platform import open_local_path
from invoice_hub.projections.cost_analysis import COST_DETAIL_CSV_NAME
from invoice_hub.projections.costs import CostProjectionService
from invoice_hub.projections.incremental import current_parser_versions
from invoice_hub.services import (
    company_month_review,
    company_voucher_archive,
    company_voucher_versions,
    company_vouchers,
)
from invoice_hub.services.company_bank import BankFlowReader, build_bank_ledger
from invoice_hub.services.company_bank_layouts import BankLayoutService
from invoice_hub.services.company_bank_previews import (
    CompanyBankStatementPreviewService,
)
from invoice_hub.services.company_bank_transactions import (
    CompanyBankTransactionsService,
)
from invoice_hub.services.company_compare_details import attach_details
from invoice_hub.services.company_deduction import (
    DeductionListReader,
    build_deduction_check,
)
from invoice_hub.services.company_inventory import (
    build_inventory_check,
    read_book_inputs,
)
from invoice_hub.services.company_ledger import (
    LEDGER_DIRECTORIES,
    build_invoice_ledger,
    trace_family,
    validate_period,
)
from invoice_hub.services.company_opening import account_ledger, read_opening
from invoice_hub.services.company_payroll import read_payroll
from invoice_hub.services.company_payroll import save_confirmed as save_payroll_months
from invoice_hub.services.company_projects import (
    MAX_PROJECT_NAME,
    ProjectAssignmentStore,
    build_project_summary,
    project_fields,
    remark_projects,
)
from invoice_hub.services.company_projects import (
    _clean as _clean_project_name,
)
from invoice_hub.services.company_receipts import CompanyReceiptService
from invoice_hub.services.company_refresh import CompanyDataRefreshService
from invoice_hub.services.company_registry import (
    CompanyRegistryError,
    CompanyRegistryService,
)
from invoice_hub.services.company_same_number import (
    INVOICE_DIR_KEYS,
    build_same_number_check,
)
from invoice_hub.services.company_settlement import (
    build_settlement_check,
    statement_errors,
)
from invoice_hub.services.company_tax import CompanyTaxService
from invoice_hub.services.file_preview import (
    MAX_PREVIEW_SELECTION_RECORDS,
    PREVIEW_JOB_TTL_SECONDS,
    FilePreviewError,
    FilePreviewService,
    FilePreviewSource,
)
from invoice_hub.services.invoice_list import InvoiceListService
from invoice_hub.services.invoice_selection import (
    StaleInvoiceSelectionError,
    selection_family_key,
    selection_source_identity,
)
from invoice_hub.services.invoice_tags import TAG_DEFINITIONS_NAME, InvoiceTagStore
from invoice_hub.services.source_binding import (
    ReadOnlyProjectionSnapshot,
    remote_unsupported,
)
from invoice_hub.services.source_move import SourceMoveService, period_folder_check
from invoice_hub.services.workspace_files import WorkspaceFileService
from invoice_hub.services.workspace_search import WorkspaceSearchService
from invoice_hub.storage import SQLiteRepository, generations
from invoice_hub.storage.parse_cache import identity as directory_identity
from invoice_hub.targets import AppConfig, target_profile_for
from invoice_hub.targets.companies import company_outbound_for, company_taxpayer_for
from invoice_hub.targets.paths import path_is_under_root

# Folder pair -> comparison algorithm. Only pairs with a reconciliation relation are listed.
COMPARE_RELATIONS = {
    frozenset(("cost_invoice_dir", "input_deduction_dir")): "deduction",
    frozenset(("cost_invoice_dir", "issued_invoice_dir")): "inventory",
    frozenset(("cost_invoice_dir", "bank_flow_dir")): "settlement_payable",
    frozenset(("issued_invoice_dir", "bank_flow_dir")): "settlement_receivable",
}
# Folder behind each side of a comparison's `records` (same order as frontend/src/relations.ts).
RECORD_SIDES = {
    "deduction": ("cost_invoice_dir", "input_deduction_dir"),
    "inventory": ("cost_invoice_dir", "issued_invoice_dir"),
    "settlement_payable": ("cost_invoice_dir", "bank_flow_dir"),
    "settlement_receivable": ("issued_invoice_dir", "bank_flow_dir"),
}
_MONTH_TEXT = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
FRESHNESS_MAX_ENTRIES = 20_000
FRESHNESS_MAX_SECONDS = 2.0
FRESHNESS_MESSAGES = {
    "monitored": "已设为当前监控目录。请在设置中查看后台监控是否运行。",
    "fresh": "已是最新数据。",
    "stale": "文件夹里的发票有变动，点“更新数据”即可重新汇总。",
    "never_built": "还没读取过数据，点“读取数据”即可直接查看。",
    "unknown": "暂时无法确认是不是最新，可以点“更新数据”重新读取。",
    "missing_dir": "目录不存在或不可用。",
}


def _mtime_text(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except OSError:
        return ""


def _read_processed(state_dir: Path) -> dict[str, dict] | None:
    """The monitor's last file signatures, read without the monitor's repair-on-read."""
    path = state_dir / PROCESSED_FILE_NAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    raw = payload.get("files") if isinstance(payload.get("files"), dict) else payload
    return {monitor_path_key(key): item for key, item in raw.items() if isinstance(item, dict)}


def _scan_signatures(directory: Path) -> tuple[dict[str, tuple[int, int]], bool, int]:
    """Supported invoice files under ``directory`` -> (mtime_ns, size); bounded, no link following.

    Mirrors ``supported_invoice_files`` (recursive, PDF/OFD/XML, skips ``~$`` lock files).
    Returns (signatures, complete, scanned_entries).
    """
    signatures: dict[str, tuple[int, int]] = {}
    deadline = time.monotonic() + FRESHNESS_MAX_SECONDS
    scanned = 0
    pending = [directory]
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    scanned += 1
                    if scanned > FRESHNESS_MAX_ENTRIES or time.monotonic() > deadline:
                        return signatures, False, scanned
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
                            continue
                        if not entry.is_file() or entry.name.startswith("~$"):
                            continue
                        if Path(entry.name).suffix.lower() not in SUPPORTED_EXTS:
                            continue
                        stat = entry.stat()
                    except OSError:
                        return signatures, False, scanned
                    signatures[monitor_path_key(entry.path)] = (int(stat.st_mtime_ns), int(stat.st_size))
        except OSError:
            return signatures, False, scanned
    return signatures, True, scanned


def directory_freshness(directory: Path, profile: TargetProfile) -> dict:
    """Compare the folder with the signatures its last projection was built from."""
    result = {"state": "unknown", "added": 0, "updated": 0, "deleted": 0, "scanned_entries": 0, "complete": False}
    try:
        summary_exists = generations.resolve(Path(profile.workspace_dir), Path(profile.watch_dir), "发票汇总.csv").exists()
    except ValueError:
        return result
    processed = _read_processed(Path(profile.state_dir))
    current, complete, scanned = _scan_signatures(directory)
    result.update(scanned_entries=scanned, complete=complete, source_file_count=len(current))
    if not summary_exists:
        result["state"] = "never_built"
        return result
    if processed is None:
        return result
    added = updated = 0
    for key, (mtime_ns, size) in current.items():
        old = processed.get(key)
        if old is None:
            added += 1
        elif int(old.get("mtime_ns") or old.get("mtime") or 0) != mtime_ns or int(old.get("size") or 0) != size:
            updated += 1
    # Deletions are only knowable from a complete listing.
    deleted = sum(1 for key in processed if key not in current) if complete else 0
    result.update(added=added, updated=updated, deleted=deleted)
    if added or updated or deleted:
        result["state"] = "stale"
    elif complete:
        try:
            parser_stale = generations.parser_versions_stale(
                Path(profile.workspace_dir),
                Path(profile.watch_dir),
                current_parser_versions(),
            )
        except ValueError:
            return result
        if parser_stale:
            result["state"] = "stale"
            result["parser_stale"] = True
        else:
            result["state"] = "fresh"
    return result


class CompanyViewService:
    def __init__(
        self,
        *,
        lock: threading.RLock,
        repo: SQLiteRepository,
        db_path: Path,
        config: Callable[[], AppConfig],
        active_profile: Callable[[], TargetProfile],
        registry: CompanyRegistryService,
        active_invoices: Callable[[], InvoiceListService],
        bank_reader: BankFlowReader | None = None,
        deduction_reader: DeductionListReader | None = None,
        preview_service: FilePreviewService | None = None,
    ) -> None:
        self._lock = lock
        self.repo = repo
        self._db_path = db_path
        self._config = config
        self._active_profile = active_profile
        self._registry = registry
        self._voucher_history = company_voucher_versions.HistoryCache()
        self._active_invoices = active_invoices
        self._preview_service = preview_service or FilePreviewService()
        self.source_bindings: Callable[[str], dict[str, ReadOnlyProjectionSnapshot]] = lambda _company_id: {}
        self.bound_source_roles: Callable[[str], set[str]] = lambda _company_id: set()
        self.source_binding_write_lock = nullcontext
        self.bank_layouts = BankLayoutService(registry)
        self.tax = CompanyTaxService(registry)
        self._bank_reader = bank_reader or BankFlowReader(self.bank_layouts.discover, cache_context=self.bank_layouts.cache_revision)
        self._deduction_reader = deduction_reader or DeductionListReader()
        self._projects = ProjectAssignmentStore()
        self.receipts = CompanyReceiptService(registry)
        self.bank_previews = CompanyBankStatementPreviewService(registry, preview_service=self._preview_service)
        self.bank_transactions = CompanyBankTransactionsService(
            registry, self.bank_layouts, self.receipts, self.bank_previews
        )
        # Tag definitions live beside the company registry; marks live in each company folder.
        self._tags = InvoiceTagStore(Path(registry.registry_path).parent / TAG_DEFINITIONS_NAME)
        # Move plans and journals of misfiled source files (WS-05): runtime state, never business data.
        self._moves = SourceMoveService(Path(registry.registry_path).parent / "source-moves")
        # Read-only background invoice refresh for non-monitored company folders; never switches watch_dir.
        self.refresh = CompanyDataRefreshService(
            registry=registry,
            config=self._config,
            active_profile=self._active_profile,
            repo=repo,
            db_path=db_path,
            freshness_check=directory_freshness,
            bound_roles=lambda company_id: self.bound_source_roles(company_id),
        )
        # Read-only cross-directory / cross-company search and collapsed-project index (WS-11).
        self.search = WorkspaceSearchService(self)
        # File-level browse, upload, rename, cross-directory move, and native trash (WS-12).
        self.files = WorkspaceFileService(self)

    @property
    def config(self) -> AppConfig:
        return self._config()

    @property
    def active_profile(self) -> TargetProfile:
        return self._active_profile()

    def _directory(self, company: dict, key: str) -> tuple[dict, TargetProfile]:
        subdir = next((item for item in company["subdirs"] if item["key"] == key), None)
        if subdir is None:
            raise CompanyRegistryError("COMPANY_DIRECTORY_NOT_FOUND", "未知的子目录类型。", status_code=404, field="key")
        # Same profile the folder would get as watch_dir, so an earlier monitoring run's
        # projection is found here. target_profile_for is pure: it creates nothing.
        return subdir, target_profile_for(self.config, Path(subdir["path"]))

    def _directory_view(self, subdir: dict, profile: TargetProfile, active_id: str, *, check_freshness: bool) -> dict:
        manifest = generations.current(Path(profile.workspace_dir), Path(profile.watch_dir))
        summary_csv = generations.resolve(Path(profile.workspace_dir), Path(profile.watch_dir), "发票汇总.csv", manifest)
        cost_csv = generations.resolve(Path(profile.workspace_dir), Path(profile.watch_dir), COST_DETAIL_CSV_NAME, manifest)
        active = profile.id == active_id
        view = {
            **subdir,
            "target_id": profile.id,
            "active": active,
            "read_only": not active,
            "projection": {
                "summary_exists": summary_csv.exists(),
                "summary_updated_at": _mtime_text(summary_csv),
                "cost_detail_exists": cost_csv.exists(),
                "cost_detail_updated_at": _mtime_text(cost_csv),
            },
        }
        if subdir["status"] != "present":
            freshness = {"state": "missing_dir"}
        elif active:
            # 此处只比较目录与活动档案。后台监控是否运行由独立进程报告，不能据此承诺自动更新。
            freshness = {"state": "monitored"}
        elif check_freshness:
            freshness = directory_freshness(Path(subdir["path"]), profile)
        else:
            freshness = {"state": "not_checked"}
        if freshness.get("parser_stale") and not (freshness.get("added") or freshness.get("updated") or freshness.get("deleted")):
            freshness["message"] = "识别规则已更新，点“更新数据”即可重新汇总。"
        else:
            freshness["message"] = FRESHNESS_MESSAGES.get(freshness["state"], "")
        view["freshness"] = freshness
        return view

    def company_directories(self, company_id: str, *, check_freshness: bool = True) -> dict:
        payload = self._registry.get_company(company_id)
        company = payload["company"]
        active_id = self.active_profile.id
        bindings = self.source_bindings(company_id)
        directories = [self._invoice_source(company, subdir["key"], active_id, bindings, check_freshness=check_freshness)[0]
                       for subdir in company["subdirs"]]
        return {"ok": True, "revision": payload["revision"], "company": company, "directories": directories}

    def _invoice_source(self, company, key, active_id, bindings, *, check_freshness=True):
        snapshot = bindings.get(key)
        if snapshot is None:
            subdir, profile = self._directory(company, key)
            view = self._directory_view(subdir, profile, active_id, check_freshness=check_freshness)
            return view, profile, None
        subdir = next(item for item in company["subdirs"] if item["key"] == key)
        state, message = {
            "current": ("fresh", "服务器来源完整代际。"),
            "stale": ("stale", "服务器来源离线或待核验，显示上次完整代际。"),
            "none": ("never_built", "绑定目录尚无完整代际，请在服务器来源中汇总。"),
            "unknown": ("unknown", "服务器来源绑定或汇总无法核对，请检查来源状态。"),
        }[snapshot.snapshot_state]
        cost_complete = bool(snapshot.coverage.get("cost_complete"))
        if state == "fresh" and not cost_complete:
            message = "服务器来源票头汇总可用，部分成本明细待核对。"
        # The bound role shadows the local projection for these consumers. There is
        # no TargetProfile or system path for the remote cache to pass into local actions.
        view = {
            **subdir, **snapshot.metadata(), "path": "", "relative_path": "", "hidden": False,
            "status": "present", "target_id": "", "active": False, "source_name": snapshot.name,
            "freshness": {"state": state, "message": message},
            "projection": {
                "summary_exists": snapshot.generation is not None, "summary_updated_at": snapshot.last_complete_at or "",
                "cost_detail_exists": cost_complete,
                "cost_detail_updated_at": (snapshot.last_complete_at or "") if cost_complete else "",
            },
        }
        return view, None, snapshot

    def require_local_source(self, company_id: str, key: str | None = None) -> None:
        roles = self.bound_source_roles(company_id)
        if roles and (key is None or key in roles):
            raise remote_unsupported()

    def _projection_items(self, view, profile, snapshot) -> list[dict]:
        if snapshot is not None:
            return list(snapshot.items)
        return self._list_payload(profile, {})[0]["items"] if view["status"] == "present" else []

    def _projection_cost_inputs(self, company, profile, snapshot) -> dict:
        if snapshot is None:
            return self._cost_service(profile).read_only_inputs()
        from invoice_hub.projections.cost_analysis import (
            effective_tax_profile,
            reference_tax_profile_from_status,
        )
        from invoice_hub.targets.companies import current_month, taxpayer_type_for

        periods = company["taxpayer_periods"]
        taxpayer = {"taxpayer_type": taxpayer_type_for(periods, current_month()), "periods": periods}
        return {
            "detail_rows": list(snapshot.cost_rows), "check_rows": list(snapshot.check_rows), "item_catalog": {},
            "tax_profile": effective_tax_profile(reference_tax_profile_from_status({}), taxpayer),
        }

    def directory_invoices(self, company_id: str, key: str, filters: dict | None = None) -> dict:
        company = self._registry.get_company(company_id)["company"]
        view, profile, snapshot = self._invoice_source(
            company, key, self.active_profile.id, self.source_bindings(company_id), check_freshness=False,
        )
        filters = dict(filters or {})
        page = filters.pop("page", None)
        page_size = max(1, min(200, int(filters.pop("page_size", None) or 100)))
        tag_filter = str(filters.pop("tag", "") or "")
        sort_by = str(filters.pop("sort_by", "") or "")
        sort_dir = str(filters.pop("sort_dir", "") or "")
        date_sort = str(filters.pop("date_sort", "") or "")
        # Read the full directory projection once so project assignments and tags can participate
        # in workspace multi-token search, project filtering, and directory-wide filter_options.
        if snapshot is not None:
            items = [dict(item, detail_url="", read_only=True) for item in snapshot.items]
            stats = InvoiceListService._invoice_stats(items)
            if snapshot.generation is None:
                stats["total_amount"] = None
            payload = {"ok": True, "items": items, "stats": {"all": stats}, "snapshot": {
                **snapshot.metadata(), "revision": snapshot.generation, "provisional": False,
                "source_label": snapshot.name,
            }}
            read_only = True
        else:
            payload, read_only = self._list_payload(profile, {})
        if not read_only:
            payload = self.active_project_fields(payload)
        # Copies: the active folder's rows come from the live homepage service, whose payload
        # must not pick up the company fields or tags added here.
        payload = dict(payload)
        items = [dict(item) for item in payload["items"]]
        payload["items"] = items
        if read_only and (view.get("role") or key) in INVOICE_DIR_KEYS and company.get("root_status") == "present":
            self._attach_company_project_fields(payload, Path(company["root_path"]), profile, snapshot)
        # Tags are display data only: attached after the list is built, never fed back into it.
        tags_error = ""
        marks: dict[str, list[str]] = {}
        if company.get("root_status") == "present":
            try:
                marks = self._tags.visible_marks(Path(company["root_path"]))
            except CompanyRegistryError as exc:
                tags_error = exc.message
        for item in items:
            item["tags"] = marks.get(str(item.get("invoice_number") or ""), [])
        filter_options = InvoiceListService.collect_filter_options(items)
        try:
            items = InvoiceListService.filter_invoice_items(items, filters)
        except ValueError as exc:
            raise CompanyRegistryError("INVOICE_FILTER_INVALID", str(exc), status_code=422) from exc
        if tag_filter:
            if tag_filter == "__untagged__":
                items = [item for item in items if not item["tags"]]
            else:
                items = [item for item in items if tag_filter in item["tags"]]
        items = InvoiceListService.sort_invoice_items(items, sort_by=sort_by, sort_dir=sort_dir, date_sort=date_sort)
        count = len(items)
        payload["items"] = items
        payload["count"] = count
        payload["stats"] = {**payload["stats"], "filtered": InvoiceListService._invoice_stats(items)}
        if snapshot is not None and snapshot.generation is None:
            payload["stats"]["filtered"]["total_amount"] = None
        if page is not None:
            last_page = max(1, (count + page_size - 1) // page_size)
            page = max(1, min(int(page), last_page))
            payload.update(page=page, page_size=page_size, items=items[(page - 1) * page_size:page * page_size])
        payload.update(
            company_id=company_id,
            directory_key=key,
            directory=view,
            read_only=read_only,
            tags_error=tags_error,
            filter_options=filter_options,
        )
        return payload

    def _list_payload(self, profile: TargetProfile, filters: dict) -> tuple[dict, bool]:
        """Homepage-shaped rows of one folder's projection and whether they are read-only."""
        if profile.id == self.active_profile.id:
            # The active folder keeps every homepage action; hand over to the live service.
            return self._active_invoices().list_invoices(filters), False
        reader = InvoiceListService(
            # Private lock: this reader shares no cache or file with the active services.
            lock=threading.RLock(),
            repo=self.repo,
            db_path=self._db_path,
            active_profile=lambda: profile,
            cost_service=lambda: self._cost_service(profile),
        )
        payload = reader.list_invoices(filters)
        for item in payload["items"]:
            item["detail_url"] = ""
            item["read_only"] = True
        payload["snapshot"]["source_label"] = "上次汇总（非监控目录，只读）"
        return payload, True

    def _invoice_reader_for(self, profile: TargetProfile) -> InvoiceListService:
        if profile.id == self.active_profile.id:
            return self._active_invoices()
        return InvoiceListService(
            lock=threading.RLock(),
            repo=self.repo,
            db_path=self._db_path,
            active_profile=lambda: profile,
            cost_service=lambda: self._cost_service(profile),
        )

    def directory_invoice_detail(self, company_id: str, key: str, invoice_key: str) -> dict:
        """Read single invoice detail + 10 editable fields for any company invoice directory (WS-17)."""
        from invoice_hub.extraction import BUSINESS_TYPES, INVOICE_TYPES

        company = self._registry.get_company(company_id)["company"]
        view, profile, snapshot = self._invoice_source(
            company, key, self.active_profile.id, self.source_bindings(company_id), check_freshness=False,
        )
        if snapshot is not None:
            try:
                index = int(invoice_key)
                if index < 0:
                    raise IndexError(index)
                item = dict(snapshot.items[index])
            except (ValueError, IndexError, TypeError):
                raise CompanyRegistryError("INVOICE_NOT_FOUND", "未找到该发票记录。", status_code=404) from None
            item.setdefault("invoice_key", str(index))
            item["read_only"] = True
            return {
                "ok": True,
                "company_id": company_id,
                "directory_key": key,
                "directory": view,
                "target_id": "",
                "editable": False,
                "remote": True,
                "item": item,
                "invoice": item,
                "editable_fields": {},
                "available_invoice_types": list(INVOICE_TYPES),
                "available_business_types": list(BUSINESS_TYPES),
            }
        if view.get("status") != "present" or profile is None:
            raise CompanyRegistryError("DIRECTORY_UNAVAILABLE", "目标目录不存在或暂不可用。", status_code=404)
        reader = self._invoice_reader_for(profile)
        try:
            detail = reader.invoice_detail(invoice_key)
        except KeyError:
            raise CompanyRegistryError("INVOICE_NOT_FOUND", "未找到该发票记录。", status_code=404) from None
        return {
            **detail,
            "company_id": company_id,
            "directory_key": key,
            "directory": view,
            "target_id": profile.id,
            "editable": True,
            "remote": False,
        }

    def update_directory_manual_fields(self, company_id: str, key: str, invoice_key: str, payload: dict | None) -> dict:
        """Save or reset protected 10-field overrides for any local company invoice directory (WS-17).

        Non-monitored local folders write only inside their workspace/state dirs (zero source-dir
        writes) and never switch watch_dir; remote server sources are rejected via require_local_source.
        """
        self.require_local_source(company_id, key)
        company = self._registry.get_company(company_id)["company"]
        subdir, profile = self._directory(company, key)
        if subdir.get("status") != "present":
            raise CompanyRegistryError("DIRECTORY_UNAVAILABLE", "目标目录不存在或暂不可用。", status_code=404)
        try:
            result = self._active_invoices().update_manual_fields(
                invoice_key,
                payload,
                profile_override=profile,
                cost_service_override=self._cost_service(profile),
            )
        except ValueError as exc:
            raise CompanyRegistryError("MANUAL_FIELDS_INVALID", str(exc), status_code=422) from exc
        except StaleInvoiceSelectionError as exc:
            raise CompanyRegistryError("INVOICE_SELECTION_STALE", str(exc), status_code=409) from exc
        except KeyError:
            raise CompanyRegistryError("INVOICE_NOT_FOUND", "未找到该发票记录。", status_code=404) from None
        return {**result, "company_id": company_id, "directory_key": key, "target_id": profile.id}

    def prepare_directory_preview(self, company_id: str, key: str, payload: dict | None) -> dict:
        """Create a bounded read-only original-file preview job for any local company directory (WS-17).

        Every requested record is revalidated against this directory's current projection and
        confined inside the resolved directory root (no arbitrary client paths, no watch_dir switch).
        """
        self.require_local_source(company_id, key)
        company = self._registry.get_company(company_id)["company"]
        subdir, profile = self._directory(company, key)
        if subdir.get("status") != "present":
            raise CompanyRegistryError("DIRECTORY_UNAVAILABLE", "目标目录不存在或暂不可用。", status_code=404)
        body = payload if isinstance(payload, dict) else {}
        expected_target = str(body.get("target_id") or "").strip()
        if expected_target and expected_target != profile.id:
            raise FilePreviewError("目录投影标识已变化，请刷新列表后再预览。", code="source_changed", status_code=409)
        raw_items = body.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            raise FilePreviewError("请先选择要预览的发票。", code="empty_selection", status_code=422)
        if len(raw_items) > MAX_PREVIEW_SELECTION_RECORDS:
            raise FilePreviewError(f"单次预览最多支持 {MAX_PREVIEW_SELECTION_RECORDS} 份文件。", code="too_many_items", status_code=422)

        list_payload, _ = self._list_payload(profile, {})
        items_by_key = {str(item.get("invoice_key") or ""): item for item in list_payload.get("items") or []}
        root = Path(profile.watch_dir).resolve()
        sources: list[FilePreviewSource] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                raise FilePreviewError("预览请求条目无效。", code="invalid_selection", status_code=422)
            ikey = str(entry.get("invoice_key") or "").strip()
            expected_path = str(entry.get("source_path") or "").strip()
            matched = items_by_key.get(ikey)
            if matched is None:
                raise FilePreviewError("所选发票记录已变化，请刷新列表后重试。", code="source_changed", status_code=409)
            live_path = str(matched.get("source_path") or matched.get("file_path") or "").strip()
            if expected_path and selection_source_identity(expected_path) != selection_source_identity(live_path):
                raise FilePreviewError("所选发票文件已变化，请刷新列表后重试。", code="source_changed", status_code=409)
            source = Path(live_path).expanduser()
            if not source.is_absolute():
                source = root / source
            try:
                resolved = source.resolve()
            except (OSError, RuntimeError) as exc:
                raise FilePreviewError("源文件路径已失效，请刷新列表后重试。", code="source_changed", status_code=409) from exc
            if not path_is_under_root(resolved, root) or not resolved.is_file():
                raise FilePreviewError("源文件已移动、删除或不在目标目录内。", code="source_changed", status_code=409)
            sources.append(FilePreviewSource(path=resolved, display_name=resolved.relative_to(root).as_posix()))

        job = self._preview_service.create_job(sources)
        files = []
        for item in job.files:
            base_url = f"/api/v1/invoices/preview-jobs/{job.job_id}/files/{item.file_number}"
            dir_open_base = f"/api/v1/companies/{company_id}/directories/{key}/preview-jobs/{job.job_id}/files/{item.file_number}"
            files.append(
                {
                    "file_number": item.file_number,
                    "name": item.display_name,
                    "file_name": item.file_name,
                    "extension": item.extension,
                    "size_bytes": item.size,
                    "modified_at": item.modified_at,
                    "preview_type": item.preview_type,
                    "page_count": item.page_count,
                    "reason": item.reason,
                    "error_code": item.error_code,
                    "text_truncated": item.text_truncated,
                    "page_url_template": f"{base_url}/pages/{{page_number}}" if item.preview_type == "pages" else "",
                    "text_url": f"{base_url}/text" if item.preview_type == "text" else "",
                    "open_file_url": f"{dir_open_base}/open-file",
                    "open_location_url": f"{dir_open_base}/open-location",
                }
            )
        return {
            "ok": True,
            "job_id": job.job_id,
            "company_id": company_id,
            "directory_key": key,
            "record_count": job.record_count,
            "file_count": len(job.files),
            "renderable_page_count": job.renderable_page_count,
            "created_at": job.created_at,
            "expires_at": job.expires_at,
            "idle_timeout_seconds": PREVIEW_JOB_TTL_SECONDS,
            "keep_alive_url": f"/api/v1/invoices/preview-jobs/{job.job_id}/keep-alive",
            "files": files,
        }

    def open_directory_preview_file(
        self, company_id: str, key: str, job_id: str, file_number: int, *, reveal_folder: bool = False,
    ) -> dict:
        self.require_local_source(company_id, key)
        company = self._registry.get_company(company_id)["company"]
        subdir, profile = self._directory(company, key)
        if subdir.get("status") != "present":
            raise FilePreviewError("目标目录不存在或暂不可用。", code="source_changed", status_code=409)
        entry = self._preview_service.get_file(job_id, file_number)
        root = Path(profile.watch_dir).resolve()
        if not path_is_under_root(entry.path, root) or not entry.path.is_file():
            raise FilePreviewError("源文件已不在目标目录内，请重新打开预览。", code="source_changed", status_code=409)
        try:
            open_local_path(entry.path.parent if reveal_folder else entry.path)
        except (OSError, RuntimeError) as exc:
            raise FilePreviewError("系统无法打开该文件。", code="open_failed") from exc
        return {
            "ok": True,
            "opened": True,
            "job_id": job_id,
            "file_number": file_number,
            "file_name": entry.path.name,
        }

    @contextmanager
    def _local_trace_items(self, company: dict, key: str, revision: str):
        subdir = next((row for row in company["subdirs"] if row["key"] == key), None)
        if not subdir or subdir["status"] != "present":
            raise CompanyRegistryError("DIRECTORY_UNAVAILABLE", "目标目录不存在或暂不可用。", status_code=404)
        _, profile = self._directory(company, key)
        workspace, source = Path(profile.workspace_dir), Path(profile.watch_dir)
        identity = directory_identity(source)
        manifest = generations.current(workspace, source)
        if manifest and (manifest.get("scan_complete") is not True or manifest.get("root_identity") != identity):
            raise ValueError
        path = generations.resolve(workspace, source, "发票汇总.csv", manifest, touch=False)
        if not path.is_file() or path.is_symlink():
            raise ValueError
        # 行号会在重建后复用。只取正式投影，读取前后核对同一档案、汇总及手改文件。
        reader = self._invoice_reader_for(profile)
        if reader.projection_revision(reader.projection_key(path)) != revision:
            raise ValueError
        payload = reader.projection_payload(path, expected_target=profile.id)
        snapshot = payload["snapshot"]
        if (snapshot.get("provisional") is not False or snapshot.get("revision") != revision
                or snapshot.get("target_id") != profile.id or payload.get("target_id") != profile.id
                or not snapshot.get("source_exists") or snapshot.get("source_path") != str(path)
                or Path(payload["watch_dir"]).resolve() != source.resolve()):
            raise ValueError
        yield payload["items"], source
        if (generations.current(workspace, source) != manifest or directory_identity(source) != identity
                or reader.projection_revision(reader.projection_key(path)) != revision):
            raise ValueError

    @staticmethod
    def _trace_result(items, source, key, invoice_key, start, end):
        matches = [row for row in items if row.get("invoice_key") == invoice_key]
        if not matches:
            return None
        if len(matches) != 1:
            raise ValueError
        family_key = selection_family_key(matches[0])
        family = [row for row in items if selection_family_key(row) == family_key]
        for row in family:
            path = row.get("source_path")
            if source is None:
                if not path or row.get("entry_id") != path or row.get("invoice_key") != path:
                    raise ValueError
            elif not path or not path_is_under_root(Path(path), source):
                raise ValueError
        return trace_family(family, key, start, end)

    def invoice_ledger_trace(self, company_id: str, key: str, invoice_key: str, snapshot_revision: str,
                             *, start: str = "", end: str = "") -> dict:
        try:
            if not snapshot_revision.strip():
                raise ValueError("请提供汇总版本 snapshot_revision。")
            validate_period(start, end)
        except ValueError as exc:
            raise CompanyRegistryError("COMPANY_LEDGER_INVALID", str(exc), status_code=422) from exc

        registered = self._registry.get_company(company_id)
        company = registered["company"]
        try:
            bound = key in self.bound_source_roles(company_id)
            if bound:
                # 服务器行以 entry_id 定位，绝不能将它当本地行号或在绑定失效时回退本地。
                remote = self.source_bindings(company_id).get(key)
                if (not remote or remote.source_kind != "server_source" or not remote.source_id or not remote.content_sha256
                        or remote.snapshot_state not in {"current", "stale"} or remote.generation != snapshot_revision
                        or remote.coverage.get("scan_complete") is not True):
                    raise ValueError
                result = self._trace_result(remote.items, None, key, invoice_key, start, end)
                if self.source_bindings(company_id).get(key) != remote:
                    raise ValueError
            else:
                with self._local_trace_items(company, key, snapshot_revision) as (items, source):
                    result = self._trace_result(items, source, key, invoice_key, start, end)
            if (self._registry.get_company(company_id)["revision"] != registered["revision"]
                    or (key in self.bound_source_roles(company_id)) != bound):
                raise ValueError
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
            raise CompanyRegistryError("INVOICE_TRACE_STALE", "汇总版本或来源已变化，请刷新列表后重试。", status_code=409) from exc
        if result is None:
            raise CompanyRegistryError("INVOICE_NOT_FOUND", "未找到该发票记录。", status_code=404)
        return {"ok": True, "company_id": company_id, "directory_key": key, "invoice_key": invoice_key,
                "snapshot_revision": snapshot_revision, **result}

    def company_ledger(
        self, company_id: str, *, granularity: str = "month", start: str = "", end: str = "", check_freshness: bool = True,
        include_bank: bool = True,
    ) -> dict:
        """进项 (成本发票) and 销项 (开具发票) from their last projections, plus 银行流水 statements."""
        payload = self._registry.get_company(company_id)
        company = payload["company"]
        active_id = self.active_profile.id
        bindings = self.source_bindings(company_id)
        sources = {}
        rows = {}
        unavailable = set()
        for key, direction in LEDGER_DIRECTORIES.items():
            view, profile, snapshot = self._invoice_source(company, key, active_id, bindings, check_freshness=check_freshness)
            sources[direction] = view
            rows[direction] = self._projection_items(view, profile, snapshot)
            if snapshot is not None and snapshot.generation is None:
                unavailable.add(direction)
        try:
            ledger = build_invoice_ledger(
                rows["input"], rows["output"], granularity=granularity, start=start, end=end,
                taxpayer_periods=company["taxpayer_periods"], unavailable=unavailable,
            )
        except ValueError as exc:
            raise CompanyRegistryError("COMPANY_LEDGER_INVALID", str(exc), status_code=422) from exc
        for direction, label in (("input", "进项（成本发票）"), ("output", "销项（开具发票）")):
            state = sources[direction]["freshness"]["state"]
            if state in {"stale", "never_built", "unknown", "missing_dir"}:
                ledger["warnings"].insert(0, {"code": f"source_{state}", "direction": direction,
                                              "message": f"{label}：{sources[direction]['freshness']['message']}"})
        bank = self._bank_ledger(company, granularity=granularity, start=start, end=end) if include_bank else None
        from invoice_hub.services.company_inventory import read_book_inputs
        root = self._company_root(company)
        book = read_book_inputs(root)
        accounts = account_ledger(read_opening(root), book.booked, start=start, end=end, error=book.error)
        return {"ok": True, "revision": payload["revision"], "company": company, "sources": sources, **ledger, "bank": bank, "accounts": accounts}

    def compare(self, company_id: str, a: str, b: str, *, start: str = "", end: str = "", draft: str = "") -> dict:
        """Compare two folders of one company by their relation (WS-07 step 4).

        The algorithm follows the pair, not the request: pairs with no reconciliation relation are
        refused, so the page never shows a made-up link between unrelated documents.
        """
        for label, value in (("start", start), ("end", end)):
            if value and not _MONTH_TEXT.match(value):
                raise CompanyRegistryError("COMPANY_COMPARE_INVALID", f"{label} 须为 YYYY-MM。", status_code=422, field=label)
        if start and end and start > end:
            raise CompanyRegistryError("COMPANY_COMPARE_INVALID", "开始月份不能晚于结束月份。", status_code=422, field="start")
        relation = COMPARE_RELATIONS.get(frozenset((a, b)))
        if relation is None:
            raise CompanyRegistryError(
                "COMPANY_COMPARE_UNSUPPORTED", "这两类资料之间没有可勾稽的关系，只能分别查看。", status_code=422, field="b",
            )
        payload = self._registry.get_company(company_id)
        company = payload["company"]
        base = {"ok": True, "revision": payload["revision"], "company": company, "a": a, "b": b,
                "start": start, "end": end, "relation": relation}
        bindings = self.source_bindings(company_id)
        if relation.startswith("settlement_"):
            result = self._compare_settlement(company, base, bindings, side=relation.removeprefix("settlement_"), start=start, end=end)
        else:
            handler = self._compare_deduction if relation == "deduction" else self._compare_inventory
            result = handler(company, base, bindings, start=start, end=end)
        for side, key in zip(("a", "b"), RECORD_SIDES[relation], strict=True):
            self._attach_previews((result.get("records") or {}).get(side), company, key, (result.get("sources") or {}).get(key))
        attach_details(result)
        if draft:
            self.require_local_source(company_id)
            if not result.get("records") or result.get("relation") != "settlement":
                raise CompanyRegistryError("COMPANY_COMPARE_INVALID", "凭证证据仅用于往来核对。")
            company_month_review.attach_vouchers(self._company_root(company), draft, result)
        if result.get("records") and result.get("relation") == "settlement":
            try:
                manifest = result.pop("_statement_manifest", [])
                catalog = self.receipts.catalog(company_id, start=start, end=end)
                # Identical file bytes can be read with a different column mapping.
                # Compare the actual parsed rows before joining positional receipt IDs.
                if manifest != catalog["statements"]:
                    raise CompanyRegistryError("RECEIPT_STALE", "对账单已变化，请重新读取。")
                visible = {row["id"] for row in result["records"]["b"]}
                result["receipts"] = catalog["records"]
                result["warnings"].extend(catalog["issues"])
                by_id = {row["id"]: row["detail"] for row in result["records"]["b"]}
                for receipt in result["receipts"]:
                    flow_ids = set(receipt.pop("flow_ids")) & visible
                    related = [by_id[row_id] for row_id in flow_ids]
                    receipt["detail"] = {"label": f"回单 · {receipt['source_file']}", "steps": receipt.pop("steps"),
                                         "record_ids": {"a": sorted({id_ for row in related for id_ in row["record_ids"]["a"]}),
                                                        "b": sorted(flow_ids)}}
            except (FilePreviewError, CompanyRegistryError):
                result["receipts"] = []
                result["warnings"].append({"code": "receipts_unavailable", "message": "银行回单暂不可读取，请核对公司目录后重新核对。"})
            company_month_review.trace_evidence(result)
        return result

    def _attach_previews(self, records: list[dict] | None, company: dict, key: str, view: dict | None) -> None:
        """Give the monitored folder's invoice records the identities the preview pipeline needs (WS-04).

        Only the active folder: preview-jobs re-validates `invoice_key + source_path` against the current
        watch_dir list, so identities of any other folder would be stale positions of another projection.
        A provisional list has no stable identity yet and gets none.
        """
        subdir = next((item for item in company["subdirs"] if item["key"] == key), None)
        role = (subdir.get("role") or key) if subdir else key
        if not records or role not in INVOICE_DIR_KEYS or not view or not view.get("active"):
            return
        payload = self._list_payload(self._directory(company, key)[1], {})[0]
        if (payload.get("snapshot") or {}).get("provisional"):
            return
        families: dict[str, list[dict]] = defaultdict(list)
        for item in payload["items"]:
            if item.get("source_path") and item.get("invoice_key"):
                families[selection_family_key(item)].append({"invoice_key": item["invoice_key"], "source_path": item["source_path"]})
        for record in records:
            items = families.get(f"number:{record.get('invoice_number') or ''}")
            if record.get("invoice_number") and items:
                record["preview"] = {"target_id": view["target_id"], "items": items[:MAX_PREVIEW_SELECTION_RECORDS]}

    def same_number(self, company_id: str, a: str, b: str, *, b_company_id: str = "") -> dict:
        """Invoice numbers on both of two invoice folders without a relation, possibly of two companies (WS-04).

        Pairs that do have a reconciliation relation belong to ``compare`` and are refused here, so a
        related pair is never reduced to a bare number match.
        """
        b_company_id = b_company_id or company_id
        same_company = b_company_id == company_id
        if same_company and a == b:
            raise CompanyRegistryError("COMPANY_COMPARE_INVALID", "请选择两个不同的目录。", status_code=422, field="b")
        companies = {"a": self._registry.get_company(company_id)["company"], "b": self._registry.get_company(b_company_id)["company"]}
        keys = {"a": a, "b": b}
        active_id = self.active_profile.id
        sides, rows, labels, roles = {}, {}, {}, {}
        for side in ("a", "b"):
            subdir, profile = self._directory(companies[side], keys[side])
            role = str(subdir.get("role") or keys[side])
            if role not in INVOICE_DIR_KEYS:
                raise CompanyRegistryError(
                    "COMPANY_COMPARE_INVALID",
                    "同号检查只用于发票目录（功能指向为成本发票、开具发票或费用报销的目录）。",
                    status_code=422,
                    field=side,
                )
            roles[side] = role
        if same_company and frozenset((a, b)) in COMPARE_RELATIONS:
            raise CompanyRegistryError("COMPANY_COMPARE_UNSUPPORTED", "这两类资料有勾稽关系，请用“勾稽”核对。", status_code=422, field="b")
        bindings = {cid: self.source_bindings(cid) for cid in {company_id, b_company_id}}
        for side in ("a", "b"):
            view, profile, snapshot = self._invoice_source(companies[side], keys[side], active_id, bindings[companies[side]["id"]])
            labels[side] = f"{companies[side]['name']} · {view['label']}"
            sides[side] = {"company_id": companies[side]["id"], "company_name": companies[side]["name"], "key": keys[side],
                           "role": roles[side], "label": labels[side], "source": view}
            rows[side] = self._projection_items(view, profile, snapshot)
        base = {"ok": True, "relation": "same_number", "sides": sides}
        missing = [labels[side] for side in ("a", "b") if sides[side]["source"]["status"] != "present"]
        if missing:
            return {**base, "state": "missing_dir", "message": f"{'、'.join(missing)} 目录不存在。"}
        if any(view["source"].get("source_kind") == "server_source" and not view["source"]["generation"] for view in sides.values()):
            return {**base, "state": "unreadable", "message": "服务器绑定目录尚无可用的完整代际。"}
        result = build_same_number_check(rows["a"], rows["b"], a_key=roles["a"], b_key=roles["b"], same_company=same_company, labels=labels)
        for side in ("a", "b"):
            self._attach_previews(result["records"][side], companies[side], keys[side], sides[side]["source"])
        self._freshness_warnings(result, {side: sides[side]["source"] for side in ("a", "b")}, labels)
        types = {side: companies[side].get("current_taxpayer_type") for side in ("a", "b")}
        if not same_company and types["a"] != types["b"]:
            result["warnings"].append({"code": "taxpayer_differs",
                                       "message": "两家公司的纳税人身份不同（或有一方未设置），税额不可直接比较。"})
        if not rows["a"] and not rows["b"]:
            return {**base, "state": "no_details", "message": "两个目录都还没有汇总过（设为监控目录汇总一次后才有发票）。", **result}
        return {**base, "state": "ok", "message": "", **result}

    @staticmethod
    def _freshness_warnings(result: dict, views: dict[str, dict], labels: dict[str, str]) -> None:
        for key, view in views.items():
            state = view["freshness"]["state"]
            if state in {"stale", "never_built", "unknown", "missing_dir"}:
                result["warnings"].insert(0, {"code": f"source_{state}", "message": f"{labels[key]}：{view['freshness']['message']}"})

    def _compare_deduction(self, company: dict, base: dict, bindings: dict, *, start: str, end: str) -> dict:
        active_id = self.active_profile.id
        cost_view, cost_profile, snapshot = self._invoice_source(company, "cost_invoice_dir", active_id, bindings)
        list_subdir = next(item for item in company["subdirs"] if item["key"] == "input_deduction_dir")
        sources = {"cost_invoice_dir": cost_view, "input_deduction_dir": {**list_subdir}}
        base = {**base, "sources": sources}
        if snapshot is not None and snapshot.generation is None:
            return {**base, "state": "unreadable", "message": cost_view["freshness"]["message"]}
        cost_rows = self._projection_items(cost_view, cost_profile, snapshot)
        if list_subdir["status"] != "present":
            return {**base, "state": "missing_dir", "message": FRESHNESS_MESSAGES["missing_dir"]}
        read = self._deduction_reader.read(Path(list_subdir["path"]))
        sources["input_deduction_dir"].update(file_count=read.file_count, cached=read.cached)
        if read.data is None:
            return {**base, "state": "unreadable", "message": read.error}
        result = build_deduction_check(cost_rows, read.data, start=start, end=end)
        self._freshness_warnings(result, {"cost_invoice_dir": cost_view}, {"cost_invoice_dir": "成本发票"})
        return {**base, "state": "ok" if read.data.lists else "no_lists",
                "message": "" if read.data.lists else "进项抵扣目录里没有可识别的用途确认信息导出（.xlsx）。", **result}

    def _compare_inventory(self, company: dict, base: dict, bindings: dict, *, start: str, end: str) -> dict:
        active_id = self.active_profile.id
        cost_view, cost_profile, input_snapshot = self._invoice_source(company, "cost_invoice_dir", active_id, bindings)
        sale_view, sale_profile, output_snapshot = self._invoice_source(company, "issued_invoice_dir", active_id, bindings)
        base = {**base, "sources": {"cost_invoice_dir": cost_view, "issued_invoice_dir": sale_view}}
        if cost_view["status"] != "present" or sale_view["status"] != "present":
            return {**base, "state": "missing_dir", "message": "成本发票或开具发票目录不存在。"}
        if any(snapshot is not None and not snapshot.coverage.get("cost_complete")
               for snapshot in (input_snapshot, output_snapshot)):
            return {**base, "state": "unreadable", "message": "服务器绑定目录的完整成本明细待核对。"}
        # Read-only: these folders may not be the watch_dir, so nothing may refresh their projection.
        purchases = self._projection_cost_inputs(company, cost_profile, input_snapshot)
        sales = self._projection_cost_inputs(company, sale_profile, output_snapshot)
        # The opening comes from the books' 序时账 read-back in the company folder (read-only, request time);
        # without one the check starts from zero and says so.
        try:
            book = read_book_inputs(Path(company["root_path"]), company["id"]) if company.get("root_status") == "present" else None
            # The item catalog and taxpayer type belong to the purchase side (the 成本发票 folder).
            result = build_inventory_check(
                purchases["detail_rows"], purchases["check_rows"], sales["detail_rows"],
                item_catalog=purchases["item_catalog"], tax_profile=purchases["tax_profile"], book=book, start=start, end=end,
            )
        except (ValueError, OSError) as exc:
            # A stale confirmed account binding cannot silently return a legacy
            # stock category; the comparison must give the same repair signal as V2.
            raise CompanyRegistryError("COMPANY_STOCK_INVALID", str(exc), status_code=409) from exc
        self._freshness_warnings(result, {"cost_invoice_dir": cost_view, "issued_invoice_dir": sale_view},
                                 {"cost_invoice_dir": "成本发票", "issued_invoice_dir": "开具发票"})
        if not purchases["detail_rows"] and not sales["detail_rows"]:
            return {**base, "state": "no_details", "message": "两个目录都还没有成本明细（设为监控目录汇总一次后才有发票明细行）。", **result}
        return {**base, "state": "ok", "message": "", **result}

    def _compare_settlement(self, company: dict, base: dict, bindings: dict, *, side: str, start: str, end: str) -> dict:
        active_id = self.active_profile.id
        key = "cost_invoice_dir" if side == "payable" else "issued_invoice_dir"
        label = "成本发票" if side == "payable" else "开具发票"
        invoice_view, invoice_profile, snapshot = self._invoice_source(company, key, active_id, bindings)
        bank_subdir = next(item for item in company["subdirs"] if item["key"] == "bank_flow_dir")
        sources = {key: invoice_view, "bank_flow_dir": {**bank_subdir}}
        base = {**base, "relation": "settlement", "side": side, "sources": sources}
        if snapshot is not None and snapshot.generation is None:
            return {**base, "state": "unreadable", "message": invoice_view["freshness"]["message"]}
        items = self._projection_items(invoice_view, invoice_profile, snapshot)
        from invoice_hub.bank.workpaper import WorkpaperInput
        read = self._bank_reader.read(Path(bank_subdir["path"])) if bank_subdir["status"] == "present" else None
        if read:
            sources["bank_flow_dir"].update(file_count=read.file_count, cached=read.cached)
        data = read.data if read and read.data else WorkpaperInput([], [], [], [])
        root = self._company_root(company)
        local = not bindings and not self.bound_source_roles(company["id"])
        fresh = invoice_view["freshness"]["state"] == "fresh"
        if local and invoice_view["active"] and invoice_view["status"] == "present":
            fresh = directory_freshness(Path(invoice_view["path"]), invoice_profile)["state"] == "fresh"
        review, problem = None, ""
        if local:
            try:
                review = company_month_review.read_review(root, company["id"])
            except CompanyRegistryError as exc:
                problem = exc.message
        usable = (review and fresh and not bank_subdir.get("hidden") and not invoice_view.get("hidden")
                  and data.statements and not statement_errors(data))
        splits = review["review"]["splits"] if review else {}
        suspend = bool(problem or (not usable and any(s["side"] == side for s in splits.values())))
        result = build_settlement_check(items, data, side=side, own_names={company["name"]}, start=start, end=end,
                                        opening=read_opening(root), splits=splits, suspend=suspend,
                                        binding=company_month_review.binding_key(company, side) if usable else "")
        result["_statement_manifest"] = data.statements
        if suspend:
            result["warnings"].append({"code": "allocation_unavailable",
                                       "message": problem or "来源未就绪，已暂停人工分摊，请更新目录并检查流水。"})

        self._freshness_warnings(result, {key: invoice_view}, {key: label})
        try:
            assignments = self._projects.load(root)
            manual = assignments["invoices"]
            details = self._projection_cost_inputs(company, invoice_profile, snapshot)["detail_rows"] if items else []
            remarks = remark_projects(details)
            for row in [*result["records"]["a"], *result["allocations"]]:
                # A payment in range may settle an earlier invoice. Use the same project
                # mapping for that link even when its invoice is outside the visible rows.
                fields = project_fields(row.get("invoice_number") or row.get("number", ""), remarks, manual, assignments.get("aliases"))
                row.update(project=fields["project"] or None,
                           project_source=fields["project_source"] if fields["project_source"] in {"manual", "remark"} else None)
        except (CompanyRegistryError, OSError, ValueError):
            result["warnings"].append({"code": "projects_unavailable", "message": "项目归属无法读取，请到项目页核对。"})
        state, message = "ok", ""
        if invoice_view["status"] != "present" or bank_subdir["status"] != "present":
            state, message = "missing_dir", f"{label}或银行流水目录不存在。"
        elif read and read.data is None:
            state, message = "unreadable", read.error
        elif not data.statements:
            state, message = "no_statements", "银行流水目录里没有可识别的对账单。"
        if usable and result["checks_ok"] and not start and not end:
            result["allocation_token"] = company_month_review.comparison_token(company, result, review["revision"])
        if state != "ok" or not fresh or problem:
            for row in result["records"]["a"]:
                row["flow_match"] = None
        return {**base, "state": state, "message": message, **result}

    def _company_root(self, company: dict) -> Path:
        if company.get("root_status") != "present":
            raise CompanyRegistryError("COMPANY_ROOT_UNAVAILABLE", "公司资料夹不存在或不可用。", status_code=409)
        return Path(company["root_path"])

    def company_projects(self, company_id: str, *, granularity: str = "month", start: str = "", end: str = "") -> dict:
        """Project summary (WS-03): remark project names, manual assignments win, 未归属 kept apart."""
        payload = self._registry.get_company(company_id)
        company = payload["company"]
        root = self._company_root(company)
        assignments = self._projects.load(root)
        active_id = self.active_profile.id
        rows, details, sources = {}, {}, {}
        unavailable, server_directions = set(), set()
        bindings = self.source_bindings(company_id)
        for direction, key in (("input", "cost_invoice_dir"), ("output", "issued_invoice_dir")):
            view, profile, snapshot = self._invoice_source(company, key, active_id, bindings)
            sources[direction] = view
            rows[direction] = self._projection_items(view, profile, snapshot)
            details[direction] = self._projection_cost_inputs(company, profile, snapshot)["detail_rows"] if view["status"] == "present" else []
            if snapshot is not None:
                server_directions.add(direction)
                if snapshot.generation is None:
                    unavailable.add(direction)
        try:
            result = build_project_summary(
                rows["input"], rows["output"], input_details=details["input"], output_details=details["output"],
                manual=assignments["invoices"],
                aliases=assignments["aliases"],
                granularity=granularity, start=start, end=end,
                unavailable=unavailable, read_only=server_directions,
            )
        except ValueError as exc:
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", str(exc)) from exc
        self._freshness_warnings(result, {"cost_invoice_dir": sources["input"], "issued_invoice_dir": sources["output"]},
                                 {"cost_invoice_dir": "成本发票", "issued_invoice_dir": "开具发票"})
        return {"ok": True, "revision": payload["revision"], "company": company, "sources": sources,
                "assignments_revision": assignments["revision"],
                "rename_history": assignments.get("rename_history", []), **result}

    def _attach_company_project_fields(self, result: dict, root: Path, profile: TargetProfile | None,
                                       snapshot: ReadOnlyProjectionSnapshot | None = None) -> None:
        # Enrich copied rows of a company's cost/issued directory without mutating cached payloads.
        for row in result["items"]:
            row.setdefault("project", "")
            row.setdefault("project_source", "none")
        try:
            details = snapshot.cost_rows if snapshot is not None else self._cost_service(profile).read_only_inputs()["detail_rows"]
            remarks = remark_projects(details)
            loaded = self._projects.load(root)
            manual, aliases = loaded["invoices"], loaded["aliases"]
            for row in result["items"]:
                family = selection_family_key(row)
                number = family.split(":", 1)[1] if family.startswith("number:") else ""
                row.update(project_fields(number, remarks, manual, aliases))
        except (CompanyRegistryError, OSError, ValueError):
            result["projects_error"] = "项目归属无法读取，未显示项目；请到公司项目页核对。"
            for row in result["items"]:
                row["project"] = ""
                row["project_source"] = "unavailable"

    def active_project_fields(
        self,
        payload: dict,
        *,
        tag_filter: str = "",
        page: int | None = None,
        page_size: int = 100,
    ) -> dict:
        # Enrich copies after paging (or before paging when tag filtering is requested);
        # project/tag edits must be visible without invalidating the invoice identity cache,
        # and must never change selection totals or write projections.
        profile = self.active_profile
        try:
            tag_definitions = self._tags.definitions().get("tags", [])
        except (CompanyRegistryError, OSError, ValueError):
            tag_definitions = []
        result = {
            **payload,
            "items": [{**row, "project": "", "project_source": "none", "tags": []} for row in payload["items"]],
            "tag_definitions": tag_definitions,
            "active_company": None,
        }
        if payload.get("target_id") == profile.id:
            try:
                def _monitored_invoice_company(item: dict) -> bool:
                    if not item.get("monitored"):
                        return False
                    mkey = item.get("monitored_subdir_key")
                    sub = next((s for s in item.get("subdirs") or [] if s["key"] == mkey), None)
                    return bool(sub and (sub.get("role") or mkey) in INVOICE_DIR_KEYS)

                company = next((company for company in self._registry.list_companies()["companies"]
                                if _monitored_invoice_company(company)), None)
                remarks = remark_projects(self._cost_service(profile).read_only_inputs()["detail_rows"])
                loaded = self._projects.load(self._company_root(company)) if company else {"invoices": {}, "aliases": {}}
                manual, aliases = loaded["invoices"], loaded["aliases"]
                visible_marks: dict[str, list[str]] = {}
                tags_revision = 0
                if company:
                    root = self._company_root(company)
                    try:
                        tags_revision = self._tags.marks(root)["revision"]
                        visible_marks = self._tags.visible_marks(root)
                    except (CompanyRegistryError, OSError, ValueError):
                        result["tags_error"] = "发票标签无法读取，未显示标签。"
                project_names_set: set[str] = set()
                for row in result["items"]:
                    # The ledger also accepts a unique 20-digit filename family when the
                    # format has no header number; all copies must show the same project.
                    family = selection_family_key(row)
                    number = family.split(":", 1)[1] if family.startswith("number:") else ""
                    pfields = project_fields(number, remarks, manual, aliases)
                    row.update(pfields)
                    if pfields["project"]:
                        project_names_set.add(pfields["project"])
                    row["tags"] = list(visible_marks.get(number, [])) if number else []
                if company:
                    for entry in manual.values():
                        if isinstance(entry, dict) and entry.get("unassigned") is not True:
                            name = _clean_project_name(entry.get("project"))
                            if name:
                                project_names_set.add(name)
                    for target_name in aliases.values():
                        if target_name:
                            project_names_set.add(target_name)
                    result["active_company"] = {
                        "id": company["id"],
                        "name": company["name"],
                        "assignments_revision": loaded["revision"],
                        "tags_revision": tags_revision,
                        "project_names": sorted(project_names_set, key=lambda v: v.casefold()),
                    }
            except (CompanyRegistryError, OSError, ValueError):
                result["projects_error"] = "项目归属无法读取，未显示项目；请到公司项目页核对。"
                for row in result["items"]:
                    row["project_source"] = "unavailable"
        tag_filter_clean = str(tag_filter or "").strip()
        if tag_filter_clean:
            if tag_filter_clean == "__untagged__":
                filtered_items = [item for item in result["items"] if not item.get("tags")]
            else:
                filtered_items = [item for item in result["items"] if tag_filter_clean in (item.get("tags") or ())]
            count = len(filtered_items)
            all_stats = (result.get("stats") or {}).get("all") or InvoiceListService._invoice_stats(result["items"])
            result["count"] = count
            result["stats"] = {"all": all_stats, "filtered": InvoiceListService._invoice_stats(filtered_items)}
            if page is not None:
                size = max(1, min(200, int(page_size or 100)))
                current_page = max(1, min(int(page), max(1, (count + size - 1) // size)))
                result["page"] = current_page
                result["page_size"] = size
                result["items"] = filtered_items[(current_page - 1) * size : current_page * size]
            else:
                result["items"] = filtered_items
        return result

    def save_project_assignments(self, company_id: str, body: object) -> dict:
        self.require_local_source(company_id)
        # Written into the company folder on the user's explicit save only; rebuilds never touch it.
        company = self._registry.get_company(company_id)["company"]
        saved = self._projects.update(self._company_root(company), body)
        return {"ok": True, "assignments_revision": saved["revision"], "count": len(saved["invoices"])}

    def _compute_project_rename_preview(self, company_id: str, body: object) -> tuple[dict, dict, dict | None, Path]:
        import hashlib
        import json as _json

        from invoice_hub.services.cost_records import read_company_state
        from invoice_hub.services.cost_service_costs import (
            SERVICE_COST_FILE,
            normalize_costs,
        )

        self.require_local_source(company_id)
        if not isinstance(body, dict):
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", "请求格式不正确。")
        revision = body.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", "缺少项目归属版本号 revision。", field="revision")
        from_name = _clean_project_name(body.get("from_name"))
        to_name = _clean_project_name(body.get("to_name"))
        if not from_name or len(from_name) > MAX_PROJECT_NAME:
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", f"原项目名称须为 1—{MAX_PROJECT_NAME} 个字。", field="from_name")
        if not to_name or len(to_name) > MAX_PROJECT_NAME:
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", f"新项目名称须为 1—{MAX_PROJECT_NAME} 个字。", field="to_name")
        if from_name == to_name:
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", "新项目名称不能与原名称相同。", field="to_name")
        sync_service_costs = body.get("sync_service_costs", True)
        if not isinstance(sync_service_costs, bool):
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", "sync_service_costs 必须是布尔值。", field="sync_service_costs")

        company = self._registry.get_company(company_id)["company"]
        root = self._company_root(company)
        current = self._projects.load(root)
        if revision != current["revision"]:
            raise CompanyRegistryError("COMPANY_PROJECTS_CONFLICT", "项目归属已被修改，请刷新后重试。", status_code=409, field="revision")

        summary = self.company_projects(company_id, granularity="month", start="", end="")
        manual_count = sum(1 for item in summary["invoices"] if item["project"] == from_name and item["source"] == "manual")
        remark_count = sum(1 for item in summary["invoices"] if item["project"] == from_name and item["source"] == "remark")
        stored_manual_count = sum(
            1 for row in current["invoices"].values()
            if isinstance(row, dict) and row.get("unassigned") is not True and _clean_project_name(row.get("project")) == from_name
        )

        # Check linked manual service costs so renaming a project never silently splits service revenue and cost.
        service_state: dict | None = None
        service_cost_count = 0
        service_costs_revision: int | None = None
        if (root / SERVICE_COST_FILE).exists():
            try:
                loaded_service = read_company_state(root, SERVICE_COST_FILE, company_id, "costs")
                normalized_costs = normalize_costs(loaded_service["costs"])
                service_state = {**loaded_service, "costs": normalized_costs}
                service_costs_revision = int(loaded_service["revision"])
                service_cost_count = sum(1 for row in normalized_costs.values() if row["project"] == from_name)
            except (OSError, ValueError) as exc:
                raise CompanyRegistryError(
                    "COMPANY_PROJECTS_UNREADABLE",
                    f"关联的服务成本文件无法读取，未执行重命名：{exc}",
                    status_code=409,
                ) from exc

        known_projects = set(summary["project_names"])
        if from_name not in known_projects and stored_manual_count == 0 and service_cost_count == 0:
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", f"未找到项目「{from_name}」。", field="from_name")

        merges_into_existing = to_name in known_projects
        preview_core = {
            "company_id": company_id,
            "revision": current["revision"],
            "from_name": from_name,
            "to_name": to_name,
            "manual_count": manual_count,
            "remark_count": remark_count,
            "stored_manual_count": stored_manual_count,
            "total_invoices": manual_count + remark_count,
            "merges_into_existing": merges_into_existing,
            "sync_service_costs": sync_service_costs,
            "service_cost_count": service_cost_count,
            "service_costs_revision": service_costs_revision,
        }
        preview_hash = hashlib.sha256(
            _json.dumps(preview_core, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return {"ok": True, **preview_core, "preview_hash": preview_hash}, current, service_state, root

    def preview_project_rename(self, company_id: str, body: object) -> dict:
        preview, _current, _service_state, _root = self._compute_project_rename_preview(company_id, body)
        return preview

    def rename_project(self, company_id: str, body: object) -> dict:
        from datetime import datetime

        from invoice_hub.services.company_costs import PRICING_LOCK
        from invoice_hub.services.company_files import write_state
        from invoice_hub.services.cost_service_costs import SERVICE_COST_FILE
        from invoice_hub.storage import atomic_write_json

        if not isinstance(body, dict) or body.get("confirm") is not True:
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", "项目重命名需要明确确认。", field="confirm")
        expected_hash = str(body.get("preview_hash") or "").strip()
        if not expected_hash:
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", "缺少 preview_hash，请先预览影响。", field="preview_hash")
        expected_sc_rev = body.get("service_costs_revision")
        if expected_sc_rev is not None and (isinstance(expected_sc_rev, bool) or not isinstance(expected_sc_rev, int)):
            raise CompanyRegistryError("COMPANY_PROJECTS_INVALID", "service_costs_revision 格式不正确。", field="service_costs_revision")

        # Lock order: PRICING_LOCK -> self._projects._lock to stay deadlock-free with cost reports.
        with PRICING_LOCK, self._projects._lock:
            preview, current, service_state, root = self._compute_project_rename_preview(company_id, body)
            if expected_sc_rev is not None and expected_sc_rev != preview["service_costs_revision"]:
                raise CompanyRegistryError("COMPANY_PROJECTS_CONFLICT", "关联的服务成本记录已变化，请重新预览。", status_code=409)
            if expected_hash != preview["preview_hash"]:
                raise CompanyRegistryError("COMPANY_PROJECTS_CONFLICT", "项目数据已变化，请重新预览后再确认重命名。", status_code=409)
            now = datetime.now().isoformat(timespec="seconds")
            planned_sc_updates = preview["service_cost_count"] if preview["sync_service_costs"] else 0
            updated_projects, manual_updated = self._projects.apply_rename(
                current,
                preview["from_name"],
                preview["to_name"],
                now,
                remark_count=preview["remark_count"],
                service_costs_updated=planned_sc_updates,
            )
            atomic_write_json(self._projects.path(root), updated_projects)

            service_costs_updated = 0
            if preview["sync_service_costs"] and service_state is not None and preview["service_cost_count"] > 0:
                next_costs = {}
                for rec_id, row in service_state["costs"].items():
                    if row["project"] == preview["from_name"]:
                        next_costs[rec_id] = {**row, "project": preview["to_name"]}
                        service_costs_updated += 1
                    else:
                        next_costs[rec_id] = row
                write_state(
                    root,
                    SERVICE_COST_FILE,
                    {
                        "version": 1,
                        "revision": service_state["revision"] + 1,
                        "company_id": company_id,
                        "costs": next_costs,
                    },
                )

            return {
                "ok": True,
                "from_name": preview["from_name"],
                "to_name": preview["to_name"],
                "assignments_revision": updated_projects["revision"],
                "manual_updated": manual_updated,
                "remark_count": preview["remark_count"],
                "merges_into_existing": preview["merges_into_existing"],
                "service_costs_updated": service_costs_updated,
                "aliases": updated_projects["aliases"],
                "rename_history": updated_projects.get("rename_history", []),
            }

    def remove_project_alias(self, company_id: str, body: object) -> dict:
        self.require_local_source(company_id)
        company = self._registry.get_company(company_id)["company"]
        removed = self._projects.remove_alias(self._company_root(company), body)
        updated = removed["updated"]
        return {
            "ok": True,
            "from_name": removed["from_name"],
            "to_name": removed["to_name"],
            "assignments_revision": updated["revision"],
            "aliases": updated["aliases"],
            "rename_history": updated.get("rename_history", []),
        }

    # ---- voucher draft review (WS-05 stage 1): the CLI's review workbook in 做账草稿/, edited in place.
    def cost_tax_profile(self, company_id: str, month: str = "") -> dict:
        from invoice_hub.projections.cost_analysis import (
            effective_tax_profile,
            reference_tax_profile_from_status,
        )
        from invoice_hub.projections.costs import _read_reference_status_payload
        from invoice_hub.targets.companies import current_month, taxpayer_type_for

        company = self._registry.get_company(company_id)["company"]
        subdir, profile = self._directory(company, "cost_invoice_dir")
        status_path = generations.resolve(Path(profile.workspace_dir), Path(profile.watch_dir), "成本开票状态.json")
        # A read-only identity lookup must not adopt another company's status through a
        # replaced directory or state-file link. The registry's availability is authoritative.
        if subdir["status"] != "present" or status_path.is_symlink():
            raise CompanyRegistryError("COMPANY_DIRECTORY_UNAVAILABLE", "本公司成本目录或状态文件不可用，请核对资料夹。", status_code=409)
        selected_month = month or current_month()
        taxpayer_type = taxpayer_type_for(company["taxpayer_periods"], selected_month)
        saved = reference_tax_profile_from_status(_read_reference_status_payload(status_path))
        effective = effective_tax_profile(saved, {
            "company_id": company_id, "company_name": company["name"], "month": selected_month,
            "taxpayer_type": taxpayer_type,
        })
        # Historical context is a read-only lookup, not a workbook rewrite or a second target.
        payload = effective.api_payload()
        payload.update(company_id=company_id, month=selected_month,
                       source="company" if taxpayer_type else "fallback")
        return {"ok": True, **payload}

    def voucher_drafts(self, company_id: str) -> dict:
        company = self._registry.get_company(company_id)["company"]
        root = self._company_root(company)
        return {"ok": True, **company_vouchers.draft_index(root), "inputs": company_vouchers.draft_inputs(root),
                **company_vouchers.export_formats(root)}

    @staticmethod
    def _voucher_bank_dir(company: dict) -> Path:
        # Use the registry's bank mapping just like the workspace ledger; a renamed
        # subfolder must not silently send generation back to the old standard path.
        subdir = next(item for item in company["subdirs"] if item["key"] == "bank_flow_dir")
        if subdir["status"] != "present":
            raise company_vouchers.VoucherDraftError("VOUCHER_DRAFT_INVALID", "银行流水目录不可用，请核对公司目录映射。")
        return Path(subdir["path"])

    def _voucher_invoice_inputs(self, company: dict) -> dict:
        subdir, profile = self._directory(company, "cost_invoice_dir")
        if subdir["status"] != "present":
            return {}
        workspace, source = Path(profile.workspace_dir), Path(profile.watch_dir)
        manifest = generations.current(workspace, source)
        path = generations.resolve(workspace, source, "成本发票明细.csv", manifest)
        # The immutable CSV lives in the workspace generation, but its company
        # catalog remains in the mapped source. Pass them together, never guess
        # a catalog from the generation's parent or another company's active target.
        return {"invoice_csv": path, "reference_status": source / "成本开票状态.json"} if manifest or path.is_file() else {}

    def _voucher_context(self, company):
        from invoice_hub.services.company_voucher_sources import collect

        self.require_local_source(company["id"])
        try:
            inputs = self._voucher_invoice_inputs(company)
            workspace = collect(self, company)
            cost, _ = self._directory(company, "cost_invoice_dir")
            if cost["status"] == "present":
                inputs["reference_status"] = Path(cost["path"]) / "成本开票状态.json"
            return dict(inputs, bank_dir=self._voucher_bank_dir(company), workspace=workspace)
        except (OSError, ValueError, KeyError, ArithmeticError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "请检查资料目录与发票投影。"
            raise company_vouchers.VoucherDraftError("VOUCHER_DRAFT_GENERATE_FAILED", f"来源核对失败：{reason}") from exc

    def _voucher_invoice_csv(self, company: dict) -> Path | None:
        return self._voucher_invoice_inputs(company).get("invoice_csv")

    def generate_voucher_draft(self, company_id: str, body: object) -> dict:
        self.require_local_source(company_id)
        # Only on the user's confirm: writes 做账草稿/ the way `voucher_cli draft` does, backing up an existing table.
        company = self._registry.get_company(company_id)["company"]
        if not isinstance(body, dict):
            raise company_vouchers.VoucherDraftError("VOUCHER_DRAFT_INVALID", "请求格式不对。")
        return {"ok": True, **company_vouchers.generate_draft(self._company_root(company), body, company_id=company_id, **self._voucher_context(company))}

    def voucher_draft(self, company_id: str, name: str, *, compact=False) -> dict:
        company = self._registry.get_company(company_id)["company"]
        return {"ok": True, **company_vouchers.read_draft(self._company_root(company), name, invoice_csv=self._voucher_invoice_csv(company), context=lambda: self._voucher_context(company), compact=compact)}

    def voucher_archive(self, company_id, kind, page):
        self.require_local_source(company_id)
        company = self._registry.get_company(company_id)["company"]
        folder = self._company_root(company) / company_vouchers.DRAFT_DIR
        try:
            return {"ok": True, **company_voucher_archive.inventory(folder, company_id, kind, page)}
        except OSError as exc:
            raise company_vouchers.VoucherDraftError(
                "VOUCHER_DRAFT_UNREADABLE", "备份无法读取或核对记录已变化，请检查公司资料夹并重新统计。", status_code=503) from exc

    def voucher_recovery(self, company_id, *, batch="", command=None):
        self.require_local_source(company_id)
        company = self._registry.get_company(company_id)["company"]
        return {"ok": True, **company_vouchers.recover_metadata(
            self._company_root(company), company_id, batch=batch, command=command)}

    def voucher_history(self, company_id, name, **params):
        company = self._registry.get_company(company_id)["company"]
        return {"ok": True, **company_vouchers.draft_history(
            self._company_root(company), name, company_id=company_id, cache=self._voucher_history, **params)}

    def voucher_versions(self, company_id, name, month, number, revision, history, page):
        company = self._registry.get_company(company_id)["company"]
        return {"ok": True, **company_vouchers.draft_versions(
            self._company_root(company), name, month, number, revision, history, page,
            context=lambda: self._voucher_context(company))}

    def save_voucher_draft(self, company_id: str, name: str, body: object, *, compact=False) -> dict:
        self.require_local_source(company_id)
        # Written only on the user's explicit save, into the workbook the export command reads.
        company = self._registry.get_company(company_id)["company"]
        if not isinstance(body, dict):
            raise company_vouchers.VoucherDraftError("VOUCHER_DRAFT_INVALID", "请求格式不对。")
        return {"ok": True, **company_vouchers.save_draft(self._company_root(company), name, body, invoice_csv=self._voucher_invoice_csv(company), context=lambda: self._voucher_context(company), compact=compact)}

    # ---- 工资社保 (WS-05 stage 3): read-only parsing; 申报数据.json is written only on the user's confirm.
    def payroll(self, company_id: str, *, reveal: bool = False, ocr_reader=None, dir_key: str = "") -> dict:
        company = self._registry.get_company(company_id)["company"]
        root = self._company_root(company)
        target_key = dir_key or "payroll_social_dir"
        subdir = next((item for item in company["subdirs"] if item["key"] == target_key), None)
        if subdir is None:
            raise CompanyRegistryError("COMPANY_DIRECTORY_NOT_FOUND", "未知的子目录类型。", status_code=404, field="dir_key")
        if (subdir.get("role") or target_key) != "payroll_social_dir":
            raise CompanyRegistryError("COMPANY_INVALID", "该文件夹的功能指向不是工资社保。", status_code=422, field="dir_key")
        folder = Path(subdir["path"]) if subdir["status"] == "present" else None
        is_custom = subdir.get("kind") == "custom"
        return {"ok": True, "dir_key": target_key, "folder": subdir["relative_path"], "folder_present": folder is not None,
                **read_payroll(root, folder, reveal=reveal, ocr_reader=ocr_reader, include_saved=not is_custom)}

    def save_payroll(self, company_id: str, body: object) -> dict:
        company = self._registry.get_company(company_id)["company"]
        if not isinstance(body, dict):
            raise CompanyRegistryError("PAYROLL_INVALID", "请求格式不对。")
        return {"ok": True, **save_payroll_months(self._company_root(company), body)}

    # ---- period folders (WS-05 stage 2): content period vs. folder name, and confirmed moves.
    def _present_subdir(self, company_id: str, key: str) -> tuple[dict, dict, Path]:
        company = self._registry.get_company(company_id)["company"]
        subdir, _profile = self._directory(company, key)
        if subdir["status"] != "present":
            raise CompanyRegistryError("COMPANY_DIRECTORY_MISSING", "这个子目录不存在或不可用。", status_code=409)
        return company, subdir, Path(subdir["path"])

    def _move_context(self, company_id: str, key: str):
        from invoice_hub.services.company_bank_layouts import company_profiles

        company, subdir, root = self._present_subdir(company_id, key)
        role = str(subdir.get("role") or key)
        try:
            profiles = company_profiles(self._company_root(company)) if role == "bank_flow_dir" else {}
        except (OSError, ValueError) as exc:
            raise CompanyRegistryError("BANK_LAYOUT_UNAVAILABLE", "银行版式不可读，请先检查档案。", status_code=409) from exc
        return role, root, profiles

    def period_folders(self, company_id: str, key: str) -> dict:
        role, root, profiles = self._move_context(company_id, key)
        checked = period_folder_check(root, role, profiles=profiles)
        return {"ok": True, **checked, "key": key, "role": role}

    def prepare_source_move(self, company_id: str, body: object) -> dict:
        if not isinstance(body, dict):
            raise CompanyRegistryError("SOURCE_MOVE_INVALID", "请求格式不对。")
        key = str(body.get("key") or "")
        self.require_local_source(company_id, key)
        role, root, profiles = self._move_context(company_id, key)
        job = self._moves.prepare(profiles=profiles, company_id=company_id, key=key, role=role, root=root, items=body.get("items"),
                                  guard=Path(self.active_profile.watch_dir))
        return {"ok": True, **self._moves.public(job)}

    def confirm_source_move(self, company_id: str, job_id: str, body: object) -> dict:
        confirmed = body.get("confirmed") if isinstance(body, dict) else None
        from invoice_hub.services.source_move import profile_revision

        def validate(plan):
            # A remap or a new bank direction invalidates the period shown before confirmation.
            self.require_local_source(company_id, plan["key"])
            role, root, profiles = self._move_context(company_id, plan["key"])
            watch = Path(self.active_profile.watch_dir)
            if (root != Path(plan["root"]) or role != plan["role"] or profile_revision(profiles) != plan.get("profiles")
                    or root.is_relative_to(watch) or watch.is_relative_to(root)):
                raise CompanyRegistryError("SOURCE_MOVE_STALE", "目录或版式已变化，请重新核对。", status_code=409)

        job = self._moves.commit(job_id, company_id=company_id, confirmed=confirmed, validate=validate)
        return {"ok": True, **self._moves.public(job)}

    def source_move(self, company_id: str, job_id: str) -> dict:
        job = self._moves.get(job_id)
        if job["company_id"] != company_id:
            raise CompanyRegistryError("SOURCE_MOVE_INVALID", "移动记录不属于这家公司。", status_code=404)
        return {"ok": True, **self._moves.public(job)}

    def rebook_voucher_invoice(self, company_id: str, name: str, body: object) -> dict:
        self.require_local_source(company_id)
        # Corrects where an invoice is booked (generated data, 做账草稿/记入期调整.json), then regenerates; no source file moves.
        company = self._registry.get_company(company_id)["company"]
        if not isinstance(body, dict):
            raise company_vouchers.VoucherDraftError("VOUCHER_DRAFT_INVALID", "请求格式不对。")
        return {"ok": True, **company_vouchers.rebook_invoice(self._company_root(company), name, body, company_id=company_id, **self._voucher_context(company))}

    def export_voucher_draft(self, company_id: str, name: str, body: object) -> dict:
        self.require_local_source(company_id)
        # Only on the user's confirm; files go to the company folder's 做账草稿/, for manual import into the books.
        company = self._registry.get_company(company_id)["company"]
        if not isinstance(body, dict):
            raise company_vouchers.VoucherDraftError("VOUCHER_DRAFT_INVALID", "请求格式不对。")
        from invoice_hub.services.company_export_jobs import run_export_job
        return {"ok": True, **run_export_job(self._company_root(company), name, body, context=lambda: self._voucher_context(company))}

    def voucher_export_job(self, company_id: str, name: str, token: str) -> dict:
        from invoice_hub.services.company_export_jobs import get_export_job
        company = self._registry.get_company(company_id)["company"]
        return {"ok": True, **get_export_job(self._company_root(company), name, token)}

    def invoice_tags(self, *, include_usage: bool = False) -> dict:
        with self._lock:
            result = {"ok": True, **self._tags.definitions()}
            if not include_usage:
                return result
            numbers = {tag["id"]: set() for tag in result["tags"]}
            unavailable = []
            for company in self._registry.list_companies()["companies"]:
                try:
                    root = self._company_root(company)
                    marks = self._tags.visible_marks(root)
                except (CompanyRegistryError, OSError):
                    unavailable.append({"id": company["id"], "name": company["name"]})
                    continue
                for number, ids in marks.items():
                    for tag_id in ids:
                        if tag_id in numbers:
                            numbers[tag_id].add(number)
            # Numbers are global across registered folders. Offline folders make this a
            # known subtotal, never evidence that an otherwise unseen tag has zero uses.
            result.update(usage={key: len(value) for key, value in numbers.items()},
                          usage_unavailable=unavailable, usage_complete=not unavailable)
            return result

    def save_invoice_tags(self, body: object) -> dict:
        _saved, removed = self._tags.save_definitions(body)
        purged, failed = 0, []
        if removed:
            # A deleted tag disappears from every company folder; offline folders are listed and
            # their stale marks stay hidden because reads ignore unknown tag ids.
            for company in self._registry.list_companies()["companies"]:
                if company.get("root_status") != "present":
                    failed.append(company["name"])
                    continue
                try:
                    purged += int(self._tags.purge(Path(company["root_path"]), removed))
                except (CompanyRegistryError, OSError):
                    failed.append(company["name"])
        return {**self.invoice_tags(include_usage=True), "purged_companies": purged, "purge_failed": failed}

    def company_invoice_tags(self, company_id: str) -> dict:
        company = self._registry.get_company(company_id)["company"]
        root = self._company_root(company)
        return {"ok": True, "revision": self._tags.marks(root)["revision"], "invoices": self._tags.visible_marks(root)}

    def save_company_invoice_tags(self, company_id: str, body: object) -> dict:
        self.require_local_source(company_id)
        company = self._registry.get_company(company_id)["company"]
        root = self._company_root(company)
        saved = self._tags.save_marks(root, body)
        return {"ok": True, "revision": saved["revision"], "invoices": self._tags.visible_marks(root)}

    def _cost_service(self, profile: TargetProfile) -> CostProjectionService:
        return CostProjectionService(
            Path(profile.watch_dir), Path(profile.workspace_dir), profile.id,
            reference_markup_rate=self.config.reference_markup_rate,
            company_taxpayer=lambda: company_taxpayer_for(self.config, Path(profile.watch_dir)),
            company_outbound=lambda: company_outbound_for(self.config, Path(profile.watch_dir)),
        )

    def _bank_ledger(self, company: dict, *, granularity: str, start: str, end: str) -> dict:
        # Bank figures sit beside the invoice ledger, not inside it: its checks_ok stays about
        # invoices, and a bank folder that cannot be read never hides the invoice totals.
        subdir = next(item for item in company["subdirs"] if item["key"] == "bank_flow_dir")
        base = {"path": subdir["path"], "status": subdir["status"]}
        if subdir["status"] != "present":
            return {**base, "state": "missing_dir", "message": FRESHNESS_MESSAGES["missing_dir"]}
        read = self._bank_reader.read(Path(subdir["path"]))
        base.update(file_count=read.file_count, cached=read.cached)
        if read.data is None:
            return {**base, "state": "unreadable", "message": read.error}
        if not read.data.statements:
            return {**base, "state": "no_statements", "message": "尚未识别到银行对账单。请在银行流水的“文件与导入”中检查文件和版式。",
                    **build_bank_ledger(read.data, granularity=granularity, start=start, end=end)}
        return {**base, "state": "ok", "message": "",
                **build_bank_ledger(read.data, granularity=granularity, start=start, end=end)}
