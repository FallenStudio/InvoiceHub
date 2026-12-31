"""Controlled read-only PDF preview jobs for company bank statements (M2).

Upstream: ``CompanyBankTransactionsService`` signs opaque ``bank_statement`` preview refs
bound to ``company_id``, ``dir_key``, ``snapshot_id``, ``source_ref``, real 1-based PDF
``page``, and filesystem/SHA-256 signatures. Clients never pass file paths.
Downstream: ``api/routes/companies.py`` serves PNG pages, text layers, and keep-alive under
``/api/v1/companies/{company_id}/bank/statement-preview-jobs`` without touching the existing
5-field ``receipt-preview-jobs`` contract.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
from collections import OrderedDict
from pathlib import Path

from invoice_hub.bank.workpaper import file_sha256
from invoice_hub.services.file_preview import (
    PREVIEW_JOB_TTL_SECONDS,
    FilePreviewError,
    FilePreviewService,
    FilePreviewSource,
)

MAX_STATEMENT_PREVIEW_JOBS = 8


def _is_link_or_junction(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def resolve_bank_directory_scope(registry, company_id: str, dir_key: str) -> tuple[Path, Path, list[tuple]]:
    """Validate and snapshot filesystem identities for company root + registered local bank folder.

    Returns ``(company_root, bank_dir, scope_identities)``. Rejects missing folders, non-bank roles,
    remote server bindings, symlinks/junctions, and external folders without explicit present status.
    """
    company = registry.get_company(company_id)["company"]
    if company.get("root_status") != "present":
        raise FilePreviewError("公司目录不可用，请重新核对后查看。", code="source_changed", status_code=409)
    bound_roles = set(company.get("bound_source_roles") or [])
    subdir = next((item for item in company.get("subdirs", []) if item.get("key") == dir_key), None)
    if subdir is None:
        raise FilePreviewError("公司清单里没有该银行流水目录。", code="bank_dir_not_found", status_code=404)
    role = subdir.get("role") or subdir.get("key")
    if role != "bank_flow_dir":
        raise FilePreviewError("该目录不是银行流水目录。", code="not_bank_dir", status_code=422)
    if subdir.get("source_kind") == "server_source" or dir_key in bound_roles:
        raise FilePreviewError("服务器只读目录暂不支持银行对账单原件预览。", code="remote_unsupported", status_code=409)
    if subdir.get("status") != "present":
        raise FilePreviewError("银行流水目录不存在或不可用。", code="source_changed", status_code=409)

    root = Path(company["root_path"])
    bank = Path(subdir["path"])
    try:
        if _is_link_or_junction(root) or not root.is_dir():
            raise FilePreviewError("公司目录状态已变化，请重新读取。", code="source_changed", status_code=409)
        root_stat = os.lstat(root)
        identities: list[tuple] = [(str(root), root_stat.st_dev, root_stat.st_ino)]

        # Validate every path segment from company root when inside root; for explicit custom
        # external directories, validate the target directory itself without following links.
        try:
            relative = bank.relative_to(root)
            for i in range(1, len(relative.parts) + 1):
                segment = root.joinpath(*relative.parts[:i])
                if _is_link_or_junction(segment) or not segment.is_dir():
                    raise FilePreviewError("银行目录状态已变化，请重新读取。", code="source_changed", status_code=409)
                seg_stat = os.lstat(segment)
                identities.append((str(segment), seg_stat.st_dev, seg_stat.st_ino))
        except ValueError:
            if subdir.get("kind") != "custom":
                raise FilePreviewError("银行目录超出公司范围，拒绝访问。", code="source_changed", status_code=409) from None
            if _is_link_or_junction(bank) or not bank.is_dir():
                raise FilePreviewError("银行目录状态已变化，请重新读取。", code="source_changed", status_code=409) from None
            bank_stat = os.lstat(bank)
            identities.append((str(bank), bank_stat.st_dev, bank_stat.st_ino))
        return root, bank, identities
    except FilePreviewError:
        raise
    except OSError as exc:
        raise FilePreviewError("银行目录状态已变化，请重新读取。", code="source_changed", status_code=409) from exc


def snapshot_pdf_signatures(bank: Path, source: Path) -> list[tuple]:
    """Capture strict non-symlink signatures along every segment under ``bank`` up to the PDF."""
    try:
        relative = source.relative_to(bank)
        if source.suffix.lower() != ".pdf" or any(part in ("..", ".") for part in relative.parts):
            raise FilePreviewError("仅支持本地 PDF 原件预览。", code="source_changed", status_code=409)
        signatures: list[tuple] = []
        for i in range(1, len(relative.parts) + 1):
            segment = bank.joinpath(*relative.parts[:i])
            if _is_link_or_junction(segment):
                raise FilePreviewError("来源文件不可预览（包含符号链接）。", code="source_changed", status_code=409)
            stat = os.lstat(segment)
            if i == len(relative.parts):
                if not segment.is_file():
                    raise FilePreviewError("来源文件已不存在，请重新读取。", code="source_changed", status_code=409)
                signatures.append((str(segment), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
            else:
                if not segment.is_dir():
                    raise FilePreviewError("来源目录结构已变化，请重新读取。", code="source_changed", status_code=409)
                signatures.append((str(segment), stat.st_dev, stat.st_ino))
        return signatures
    except FilePreviewError:
        raise
    except (OSError, ValueError) as exc:
        raise FilePreviewError("来源文件已变化，请重新读取后预览。", code="source_changed", status_code=409) from exc


class CompanyBankStatementPreviewService:
    """Issues HMAC-bound preview refs and serves verified PDF pages for bank statements."""

    def __init__(self, registry, preview_service: FilePreviewService | None = None) -> None:
        self.registry = registry
        self.renderer = preview_service or FilePreviewService()
        self._secret = secrets.token_bytes(32)
        self._lock = threading.RLock()
        self._jobs: OrderedDict[str, tuple] = OrderedDict()
        # Snapshot manifest cache: (company_id, dir_key, snapshot_id) -> {source_ref: (path, sha256, signatures)}
        self._manifests: OrderedDict[tuple[str, str, str], dict[str, tuple[Path, str, list[tuple]]]] = OrderedDict()

    @staticmethod
    def _changed() -> FilePreviewError:
        return FilePreviewError("银行对账单来源或目录已变化，请重新读取后再预览。", code="source_changed", status_code=409)

    def register_manifest(
        self,
        company_id: str,
        dir_key: str,
        snapshot_id: str,
        entries: dict[str, tuple[Path, str, list[tuple]]],
    ) -> None:
        key = (company_id, dir_key, snapshot_id)
        with self._lock:
            self._manifests[key] = dict(entries)
            self._manifests.move_to_end(key)
            while len(self._manifests) > 16:
                self._manifests.popitem(last=False)

    def _token(
        self,
        company_id: str,
        dir_key: str,
        scope: list[tuple],
        snapshot_id: str,
        source_ref: str,
        source_sha256: str,
        page: int,
        file_signatures: list[tuple],
    ) -> str:
        raw = json.dumps(
            [company_id, dir_key, scope, snapshot_id, source_ref, source_sha256, page, file_signatures],
            separators=(",", ":"),
        ).encode("utf-8")
        return hmac.new(self._secret, raw, hashlib.sha256).hexdigest()

    def sign_ref(
        self,
        *,
        company_id: str,
        dir_key: str,
        scope: list[tuple],
        snapshot_id: str,
        source_ref: str,
        source_sha256: str,
        page: int,
        file_signatures: list[tuple],
    ) -> dict:
        token = self._token(company_id, dir_key, scope, snapshot_id, source_ref, source_sha256, page, file_signatures)
        return {
            "kind": "bank_statement",
            "company_id": company_id,
            "dir_key": dir_key,
            "source_ref": source_ref,
            "snapshot_id": snapshot_id,
            "token": token,
            "page": page,
        }

    def create(self, company_id: str, payload: object) -> dict:
        expected_keys = {"kind", "company_id", "dir_key", "source_ref", "snapshot_id", "token", "page"}
        if (
            not isinstance(payload, dict)
            or set(payload) != expected_keys
            or payload.get("kind") != "bank_statement"
            or payload.get("company_id") != company_id
            or not isinstance(payload.get("dir_key"), str)
            or not payload["dir_key"]
            or not isinstance(payload.get("source_ref"), str)
            or not payload["source_ref"]
            or not isinstance(payload.get("snapshot_id"), str)
            or not payload["snapshot_id"]
            or not isinstance(payload.get("token"), str)
            or type(payload.get("page")) is not int
            or payload["page"] < 1
        ):
            raise self._changed()

        dir_key = payload["dir_key"]
        source_ref = payload["source_ref"]
        snapshot_id = payload["snapshot_id"]
        page_num = payload["page"]

        with self._lock:
            manifest = self._manifests.get((company_id, dir_key, snapshot_id))
            if not manifest or source_ref not in manifest:
                raise self._changed()
            source_path, expected_sha, expected_sigs = manifest[source_ref]
            _, bank, scope = resolve_bank_directory_scope(self.registry, company_id, dir_key)
            current_sigs = snapshot_pdf_signatures(bank, source_path)
            if current_sigs != expected_sigs:
                raise self._changed()
            expected_token = self._token(
                company_id, dir_key, scope, snapshot_id, source_ref, expected_sha, page_num, current_sigs
            )
            if not hmac.compare_digest(expected_token, payload["token"]):
                raise self._changed()
            try:
                if file_sha256(source_path) != expected_sha:
                    raise self._changed()
            except OSError as exc:
                raise self._changed() from exc

            rel_display = source_path.relative_to(bank).as_posix()
            job = self.renderer.create_job([FilePreviewSource(source_path, rel_display)])
            entry = job.files[0]
            if entry.preview_type != "pages" or page_num > max(1, entry.page_count):
                raise self._changed()
            self._jobs[job.job_id] = (company_id, dir_key, scope, source_path, current_sigs, expected_sha)
            while len(self._jobs) > MAX_STATEMENT_PREVIEW_JOBS:
                self._jobs.popitem(last=False)
            self._validate(company_id, job.job_id)

            base = f"/api/v1/companies/{company_id}/bank/statement-preview-jobs/{job.job_id}"
            return {
                "ok": True,
                "job_id": job.job_id,
                "keep_alive_url": f"{base}/keep-alive",
                "idle_timeout_seconds": PREVIEW_JOB_TTL_SECONDS,
                "initial_page": page_num,
                "files": [
                    {
                        "file_number": 1,
                        "name": entry.display_name,
                        "preview_type": entry.preview_type,
                        "page_count": entry.page_count,
                        "reason": entry.reason,
                        "page_url_template": f"{base}/pages/{{page_number}}",
                        "text_url": "",
                    }
                ],
            }

    def _validate(self, company_id: str, job_id: str) -> None:
        binding = self._jobs.get(job_id)
        if binding is None or binding[0] != company_id:
            raise FilePreviewError("对账单预览已过期，请重新打开。", code="job_expired", status_code=410)
        _, dir_key, expected_scope, source_path, expected_sigs, expected_sha = binding
        _, bank, current_scope = resolve_bank_directory_scope(self.registry, company_id, dir_key)
        if current_scope != expected_scope or snapshot_pdf_signatures(bank, source_path) != expected_sigs:
            raise self._changed()
        try:
            if file_sha256(source_path) != expected_sha:
                raise self._changed()
        except OSError as exc:
            raise self._changed() from exc

    def page(self, company_id: str, job_id: str, page: int):
        with self._lock:
            self._validate(company_id, job_id)
            result = self.renderer.get_page(job_id, 1, page)
            self._validate(company_id, job_id)
            return result

    def text_layer(self, company_id: str, job_id: str, page: int) -> dict:
        with self._lock:
            self._validate(company_id, job_id)
            result = self.renderer.text_layer(job_id, 1, page)
            self._validate(company_id, job_id)
            return result

    def keep_alive(self, company_id: str, job_id: str) -> dict:
        with self._lock:
            self._validate(company_id, job_id)
            self.renderer.keep_alive(job_id)
            return {"ok": True, "job_id": job_id}
