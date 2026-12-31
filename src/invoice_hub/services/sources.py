"""Independent read-only SourceProfiles; never mutate TargetProfiles or monitor state."""
from __future__ import annotations

import copy
import errno
import hashlib
import json
import multiprocessing
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import ExitStack, contextmanager
from decimal import Decimal
from pathlib import Path, PurePosixPath

from invoice_hub.bookkeeping.repository import bookkeeping_write_lock
from invoice_hub.domain.models import utc_now_text
from invoice_hub.extraction import is_valid_money
from invoice_hub.extraction.classification import CLASSIFICATION_STATUS_OK
from invoice_hub.platform import host_rpc
from invoice_hub.projections.cost_analysis import selection_cost_breakdown
from invoice_hub.services.company_files import read_relative
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.file_preview import (
    DOCUMENT_EXTENSIONS,
    MAX_PREVIEW_SELECTION_RECORDS,
    PREVIEW_IMAGE_EXTENSIONS,
    PREVIEW_JOB_TTL_SECONDS,
    FilePreviewError,
    FilePreviewSource,
)
from invoice_hub.services.invoice_selection import (
    invoice_number_from_filename,
    selection_family_key,
    selection_money_value,
)
from invoice_hub.services.source_binding import (
    SOURCE_ID,
    ReadOnlyProjectionSnapshot,
    normalize_binding,
)
from invoice_hub.services.source_worker import worker
from invoice_hub.storage.files import atomic_write_json
from invoice_hub.storage.source_adapters import SourceError, discover_mounted_shares
from invoice_hub.storage.source_cache import (
    DEFAULT_BUDGET,
    cache_path,
    cache_usage,
    evict_objects,
    prune_summary_generations,
)

RUNNING = {"connecting", "scanning", "downloading", "parsing", "publishing"}
BLOCKED = {"auth_required", "host_key_changed", "root_changed"}
READABLE_EXTENSIONS = DOCUMENT_EXTENSIONS | PREVIEW_IMAGE_EXTENSIONS | {".ofd", ".xml"}
_AUTH_MODES = {"ssh_agent", "credential_password", "credential_key"}
_CREDENTIAL_STORE_MESSAGE = "系统凭据库不可用，请在 InvoiceHub 桌面宿主中重查来源状态。"


def _source_credential(mode: str, secret: str | None) -> str:
    if not isinstance(secret, str) or not secret or "\0" in secret:
        raise SourceError("请提供有效的 SFTP 凭据。", "invalid_credential")
    if mode == "credential_password":
        if "\r" not in secret and "\n" not in secret and len(secret.encode()) <= host_rpc.MAX_PASSWORD_BYTES:
            return secret
    elif mode == "credential_key":
        key = secret.replace("\r\n", "\n").strip("\n") + "\n"
        header, _, body = key.partition("\n")
        encoded, _, footer = body.rstrip("\n").rpartition("\n")
        for label in ("OPENSSH PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY", "PRIVATE KEY"):
            if (header == f"-----BEGIN {label}-----" and footer == f"-----END {label}-----"
                    and re.fullmatch(r"[A-Za-z0-9+/=\n]+", encoded) and len(key.encode()) <= host_rpc.MAX_CREDENTIAL_BYTES):
                return key
    raise SourceError("请输入有效密码或支持的 OpenSSH/PEM 私钥。带口令的私钥可通过 SSH Agent 使用。", "invalid_credential")


def _normalize_summary_item(raw: dict) -> dict:
    item = dict(raw)
    name = str(item.get("source_file") or Path(str(item.get("relative") or "")).name)
    item.setdefault("invoice_key", str(item.get("entry_id") or ""))
    item.setdefault("source_file", name)
    if not item.get("file_format"):
        suffix = Path(name).suffix.lower().lstrip(".")
        item["file_format"] = suffix.upper() if suffix in {"pdf", "ofd", "xml"} else ""
    item.setdefault("business_type", "")
    item.setdefault("classification_status", "")
    item.setdefault("classification_issue", "")
    item.setdefault("duplicate", False)
    if not item.get("status"):
        if item["duplicate"]:
            item["status"] = "重复发票"
        elif item["classification_status"] and item["classification_status"] != CLASSIFICATION_STATUS_OK:
            item["status"] = "待核对"
        elif str(item.get("seller") or "").strip() and str(item.get("invoice_number") or "").strip() and is_valid_money(str(item.get("amount") or "")):
            item["status"] = "已识别"
        else:
            item["status"] = "待核对"
    return item


def _invoice_stats(items: list[dict]) -> dict:
    # Match InvoiceListService._invoice_stats: one family contributes only when face amounts agree.
    families: dict[str, set[Decimal]] = {}
    for item in items:
        values = families.setdefault(selection_family_key(item), set())
        if (value := selection_money_value(item.get("amount"))) is not None:
            values.add(value)
    valid = [next(iter(values)) for values in families.values() if len(values) == 1]
    return {
        "total": len(items),
        "recognized": sum(1 for item in items if item.get("status") == "已识别"),
        "needs_review": sum(1 for item in items if item.get("status") == "待核对"),
        "duplicates": sum(1 for item in items if item.get("duplicate")),
        "total_amount": format(sum(valid, Decimal("0")).quantize(Decimal("0.01")), ".2f"),
        "total_amount_valid_count": len(valid),
        "total_amount_missing_count": sum(not values for values in families.values()),
        "total_amount_conflict_count": sum(len(values) > 1 for values in families.values()),
    }


def _selection_metric_total(families: list[list[dict]], field: str) -> dict:
    total = Decimal("0")
    valid_invoice_count = 0
    missing_invoice_count = 0
    conflict_invoice_count = 0
    for family_items in families:
        values = {
            value
            for item in family_items
            if (value := selection_money_value(item.get(field))) is not None
        }
        if not values:
            missing_invoice_count += 1
        elif len(values) > 1:
            conflict_invoice_count += 1
        else:
            total += next(iter(values))
            valid_invoice_count += 1
    return {
        "value": float(total.quantize(Decimal("0.01"))),
        "valid_invoice_count": valid_invoice_count,
        "missing_invoice_count": missing_invoice_count,
        "conflict_invoice_count": conflict_invoice_count,
    }


def _selection_cost_family(sid: str, family_key: str, items: list[dict]) -> dict:
    invoice_numbers = []
    for item in items:
        number = str(item.get("invoice_number") or "").strip()
        if number and number not in invoice_numbers:
            invoice_numbers.append(number)
    if not invoice_numbers:
        for item in items:
            number = invoice_number_from_filename(item)
            if number and number not in invoice_numbers:
                invoice_numbers.append(number)
    return {
        "family_key": family_key,
        "source_invoices": [{
            "invoice_key": str(item["entry_id"]),
            "source_path": str(item["entry_id"]),
            "file_name": str(item.get("source_file") or ""),
            "invoice_number": str(item.get("invoice_number") or ""),
            "target_id": sid,
        } for item in items],
        "invoice_numbers": invoice_numbers,
        "source_paths": [str(item["entry_id"]) for item in items],
        "source_files": [str(item.get("source_file") or "") for item in items],
    }


class SourceService:
    def __init__(self, root, *, previews, companies, worker_target=worker):
        self.root, self.previews, self.companies = Path(root), previews, companies
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.root.is_symlink() and not self.root.is_junction():
            os.chmod(self.root, 0o700)
        self.lock, self.tasks, self.leases = threading.RLock(), {}, {}
        self.worker_target = worker_target
        self.registry = self.root / "sources.json"
        self.profiles, self.snapshots = {}, {}
        self.load_error = ""
        self._registry_version = None
        try:
            contents = self._registry_bytes()
            if contents is not None:
                self._registry_version = hashlib.sha256(contents).digest()
                data = json.loads(contents)
                if data.get("version") != 1 or not isinstance(data.get("sources"), list):
                    raise SourceError("服务器来源登记损坏，未覆盖原件。")
                handles = set()
                for profile in data["sources"]:
                    sid = profile["id"]
                    self._id(sid)
                    if sid in self.profiles:
                        raise SourceError("服务器来源登记含重复身份。")
                    profile["binding"] = normalize_binding(profile.get("binding"))
                    mode = profile.get("auth_mode", "ssh_agent")
                    active = profile.get("credential_id")
                    pending = profile.get("pending_credential_cleanup")
                    if mode not in _AUTH_MODES or (active and mode == "ssh_agent"):
                        raise SourceError("服务器来源认证配置损坏。")
                    for handle in (active, pending):
                        if handle is not None:
                            self._id(handle)
                            if handle in handles or profile["protocol"] != "sftp":
                                raise SourceError("服务器来源凭据引用冲突。")
                            handles.add(handle)
                    if profile.get("sync") in RUNNING:
                        profile.update(sync="failed", error="上次任务中断，完整快照已保留；请重新连接。", error_code="interrupted")
                    self.profiles[sid] = profile
                    snapshot = self._dir(sid) / "snapshot.json"
                    self.snapshots[sid] = self._read(snapshot) if snapshot.is_symlink() or snapshot.exists() else {}
                    current = self.snapshots[sid]
                    if "committed_cursor" in current and current.get("fingerprint") == profile.get("fingerprint"):
                        profile["root_identity"] = current["root_identity"]
                    profile["connection"] = "auth_required" if self._cursor_access_blocked(profile) else "offline"
                    for part in self._dir(sid).glob("*.part"):
                        part.unlink()
                    for stage in self._dir(sid).glob(".summary-*"):
                        if stage.is_dir() and not stage.is_symlink():
                            shutil.rmtree(stage)
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            self.profiles.clear()
            self.snapshots.clear()
            self.load_error = "服务器来源登记损坏或不可读，已保留原件；本地业务仍可使用。"

    @staticmethod
    def _read(path):
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.is_junction()
                or info.st_size > 64 * 1024 * 1024):
            raise SourceError("来源状态文件无效，未覆盖原件。")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("expected object")
            return value
        except (ValueError, OSError):
            raise SourceError("来源状态无法读取，未覆盖原件。") from None

    @staticmethod
    def _id(sid):
        if not isinstance(sid, str) or not re.fullmatch(r"[a-f0-9]{32}", sid):
            raise SourceError("来源不存在。", "not_found")

    def _dir(self, sid):
        self._id(sid)
        result = self.root / sid
        if result.is_symlink() or result.is_junction():
            raise SourceError("来源缓存目录包含链接。", "unsafe_path")
        result.mkdir(exist_ok=True, mode=0o700)
        return result

    def _get(self, sid):
        self._id(sid)
        if sid not in self.profiles:
            raise SourceError("来源不存在。", "not_found")
        return self.profiles[sid]

    def _registry_bytes(self):
        if self.root.is_symlink() or self.root.is_junction():
            raise SourceError("服务器来源目录包含链接。", "unsafe_path")
        try:
            info = self.registry.lstat()
        except FileNotFoundError:
            return None
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or self.registry.is_junction()
                or info.st_size > 64 * 1024**2):
            raise SourceError("服务器来源登记不可读，已保留原件。", "registry_unreadable")
        return read_relative(self.root, self.registry.name, 64 * 1024**2)

    def _check_registry_version(self):
        contents = self._registry_bytes()
        version = hashlib.sha256(contents).digest() if contents is not None else None
        if version != self._registry_version:
            raise SourceError("本机来源登记已在另一个会话修改，请重新启动后核对。", "revision_conflict")

    @contextmanager
    def _registry_write(self):
        if self.load_error:
            raise SourceError(self.load_error, "registry_unreadable")
        lock_path = self.root / ".bookkeeping.write.lock"
        temporary = self.registry.with_suffix(".json.tmp")
        if self.root.is_symlink() or self.root.is_junction():
            raise SourceError("服务器来源登记目录包含链接。", "unsafe_path")
        for path in (lock_path, temporary):
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.is_junction():
                raise SourceError("服务器来源登记路径不安全。", "unsafe_path")
        with ExitStack() as lock:
            try:
                lock.enter_context(bookkeeping_write_lock(self.registry))
            except OSError as exc:
                if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK} or getattr(exc, "winerror", None) in {32, 33}:
                    raise SourceError("来源登记正被另一个会话写入，请刷新后重试。", "revision_conflict") from None
                raise
            self._check_registry_version()
            yield

    @contextmanager
    def binding_write_lock(self):
        # Company manual-file CAS and source publication must observe the same
        # binding and generation through the final replacement, including across processes.
        try:
            with self.lock, self._registry_write():
                yield
        except SourceError as exc:
            raise CompanyRegistryError("SOURCE_BINDING_CONFLICT", str(exc), status_code=409) from None

    def _save(self, profiles=None):
        with self._registry_write():
            atomic_write_json(self.registry, {"version": 1, "sources": list((self.profiles if profiles is None else profiles).values())})
            self._registry_version = hashlib.sha256(self.registry.read_bytes()).digest()
            try:
                os.chmod(self.registry, 0o600)
            except OSError:
                # The enclosing source directory is private. Do not report a
                # committed handle change as failed if mode tightening fails.
                pass

    def _replace(self, profile, **changes):
        updated = {**profile, **changes}
        self._save({**self.profiles, profile["id"]: updated})
        profile.update(changes)

    def _write_snapshot(self, sid, snapshot, *, check_current=False):
        path = self._dir(sid) / "snapshot.json"
        for candidate in (path, path.with_suffix(".json.tmp")):
            try:
                info = candidate.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or candidate.is_junction():
                raise SourceError("来源快照路径不安全。", "unsafe_path")
        if check_current:
            saved = self._read(path) if path.exists() else {}
            previous = self.snapshots[sid]
            keys = ("manifest_id", "generation", "committed_cursor", "summaries")
            if any(saved.get(key) != previous.get(key) for key in keys):
                raise SourceError("本机来源快照已在另一会话发布，请重新启动后核对。", "revision_conflict")
        atomic_write_json(path, snapshot)

    @staticmethod
    def _summaries(profile, snapshot):
        if "summaries" in snapshot:
            # Cursor generations use the snapshot as their sole pointer; the
            # registry can still have older pointers after an interrupted save.
            return dict(snapshot["summaries"]) if snapshot.get("fingerprint") == profile.get("fingerprint") else {}
        summaries = dict(profile.get("summaries") or {})
        if profile.get("summary") and "" not in summaries:
            summaries[""] = profile["summary"]
        return summaries

    def _cursor_access_blocked(self, profile):
        blocked = profile.get("blocked_cursor_manifest")
        return bool(blocked and blocked == self.snapshots[profile["id"]].get("manifest_id"))

    def _block_cursor_access(self, profile):
        manifest_id = self.snapshots[profile["id"]].get("manifest_id")
        if manifest_id and not self._cursor_access_blocked(profile):
            # Tie denial to the threatened manifest: a successful atomic rebase
            # replaces it even if the process dies before saving task status.
            profile["blocked_cursor_manifest"] = manifest_id
            return True
        return False

    def _active_pinned_objects(self, sid) -> set[str]:
        """Collect object keys currently held by live preview leases and prune expired leases."""
        pinned: set[str] = set()
        for job, lease in list(self.leases.items()):
            if lease[0] != sid:
                continue
            try:
                self.previews.get_job(job, renew=False)
            except FilePreviewError:
                self.leases.pop(job, None)
                continue
            for _eid, info in lease[1]:
                if isinstance(info, dict) and info.get("object"):
                    pinned.add(str(info["object"]))
        return pinned

    def _public(self, profile):
        fields = ("id", "revision", "protocol", "name", "root", "host", "port", "username", "connection",
                  "sync", "error", "error_code", "task_id", "epoch", "cache_budget", "binding", "summary",
                  "summaries", "fingerprint", "root_identity", "last_verified_at", "progress")
        result = {key: profile[key] for key in fields if key in profile}
        if profile["protocol"] == "sftp":
            result.update(auth_mode=profile.get("auth_mode", "ssh_agent"), has_credential=bool(profile.get("credential_id")))
        result["fingerprints"] = list(profile.get("candidate_keys", {}))
        snapshot = self.snapshots.get(profile["id"], {})
        summaries = self._summaries(profile, snapshot)
        if "summaries" in snapshot:
            result.update(summary=summaries.get("", ""), summaries=summaries)
        binding = profile.get("binding")
        company_modules = bool(binding and len(self._profiles_for_binding(binding)) == 1)
        result.update(snapshot="none" if not snapshot else "current" if profile["connection"] == "online" and not profile.get("error") and profile["sync"] == "idle" else "unknown",
                      generation=snapshot.get("generation", ""), last_complete_at=snapshot.get("last_complete_at", ""),
                      scan_complete=bool(snapshot), coverage=snapshot.get("strength", ""),
                      cached_count=len(snapshot.get("cached", {})), entry_count=len(snapshot.get("entries", [])),
                      summarized_scopes=sorted(summaries),
                      cache_usage=cache_usage(self._dir(profile["id"])),
                      modules={"source_summary": True, "company_modules": company_modules,
                               "company_directories": company_modules, "company_ledger": company_modules,
                               "company_projects": company_modules, "company_costs_v2": company_modules,
                               "company_inventory": company_modules, "company_compare": company_modules,
                               "bookkeeping": False, "tax": False, "workspace_search": False,
                               "export": False, "remote_write": False})
        return result

    def mounted_shares(self):
        return {"ok": True, "shares": discover_mounted_shares()}

    def list(self):
        with self.lock:
            sftp = bool(shutil.which("ssh") and shutil.which("ssh-keyscan"))
            credentials = sftp and host_rpc.credential_store_available()
            return {"ok": True, "sources": [self._public(p) for p in self.profiles.values()], "error": self.load_error,
                    "capabilities": {"mounted": True, "sftp_agent": sftp, "private_key": credentials,
                                     "password": credentials and bool(host_rpc.source_askpass_executable()),
                                     "remote_write": False, "change_cursor": False}}

    def get(self, sid):
        with self.lock:
            return self._public(self._get(sid))

    def add(self, payload):
        if self.load_error:
            raise SourceError(self.load_error, "registry_unreadable")
        protocol, name, root = payload.get("protocol"), str(payload.get("name", "")).strip(), payload.get("root", "")
        if protocol not in {"mounted", "sftp"} or not 1 <= len(name) <= 100 or not isinstance(root, str) or not root or len(root) > 2048 or any(ord(c) < 32 for c in root):
            raise SourceError("请填写来源名称、协议与有效根目录。", "invalid_config")
        if protocol == "mounted":
            if "://" in root or not Path(root).is_absolute():
                raise SourceError("请选择系统已挂载的绝对目录；不能输入 smb:// 或 sftp:// 地址。", "invalid_config")
            root = str(Path(root))
        else:
            root = root.strip()
            if len(root) > 1 and root.endswith("/"):
                root = root.rstrip("/") or "/"
            host = str(payload.get("host", "")).strip()
            username = str(payload.get("username", "")).strip()
            if not root.startswith("/") or "\\" in root or any(p in {".", ".."} for p in root.split("/")) or str(PurePosixPath(root)) != root:
                raise SourceError("SFTP 根须为规范绝对路径，不含链接或上级跳转。", "invalid_config")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]{0,252}", host) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,63}", username):
                raise SourceError("主机名或 SSH 用户名无效，不接受 URL、口令或命令。", "invalid_config")
            if type(payload.get("port")) is not int or not 1 <= payload["port"] <= 65535:
                raise SourceError("端口须为 1—65535。", "invalid_config")
        with self.lock:
            if len(self.profiles) >= 50:
                raise SourceError("最多登记 50 个来源。")
            profile = {"id": uuid.uuid4().hex, "revision": 1, "protocol": protocol, "name": name, "root": root,
                       "connection": "offline", "sync": "idle", "error": "", "error_code": "", "task_id": "", "epoch": 0,
                       "cache_budget": DEFAULT_BUDGET, "binding": None, "summary": ""}
            if protocol == "sftp":
                profile.update(host=host, port=payload["port"], username=username, auth_mode="ssh_agent")
            self._dir(profile["id"])
            self._save({**self.profiles, profile["id"]: profile})
            self.profiles[profile["id"]], self.snapshots[profile["id"]] = profile, {}
            return self._public(profile)

    def _credential_profile(self, sid, revision):
        profile = self._get(sid)
        if profile["revision"] != revision or sid in self.tasks:
            raise SourceError("来源版本已变化或任务运行中，请刷新后重试。", "revision_conflict")
        if profile["protocol"] != "sftp":
            raise SourceError("仅 SFTP 来源支持应用凭据。", "invalid_config")
        self._dir(sid)
        return profile

    def _finish_credential_cleanup(self, profile):
        pending = profile.get("pending_credential_cleanup")
        if pending:
            host_rpc.credential_delete(pending)
            self._replace(profile, pending_credential_cleanup=None)

    def put_credential(self, sid, revision, auth_mode, secret):
        if auth_mode not in _AUTH_MODES or auth_mode == "ssh_agent" and secret is not None:
            raise SourceError("SFTP 认证方式无效。", "invalid_credential")
        if auth_mode != "ssh_agent":
            secret = _source_credential(auth_mode, secret)
            if (not host_rpc.credential_store_available()
                    or auth_mode == "credential_password" and not host_rpc.source_askpass_executable()):
                raise host_rpc.CredentialStoreUnavailable(_CREDENTIAL_STORE_MESSAGE)
        with self.lock, self._registry_write():
            profile = self._credential_profile(sid, revision)
            self._finish_credential_cleanup(profile)
            if auth_mode == "ssh_agent":
                self._revoke_credential(profile, auth_mode)
                return self._public(profile)
            new_id = uuid.uuid4().hex
            old_id = profile.get("credential_id")
            # Journal the candidate before touching the vault. Until publication the
            # previous handle stays active; after publication only it can be retired.
            self._replace(profile, pending_credential_cleanup=new_id)
            host_rpc.credential_put(new_id, secret)
            self._replace(profile, credential_id=new_id, pending_credential_cleanup=old_id,
                          auth_mode=auth_mode, revision=revision + 1, connection="offline",
                          sync="idle", error="", error_code="")
            self._finish_credential_cleanup(profile)
            return self._public(profile)

    def _revoke_credential(self, profile, auth_mode):
        handle = profile.get("credential_id")
        if handle or auth_mode != profile.get("auth_mode", "ssh_agent"):
            if handle and not host_rpc.credential_store_available():
                raise host_rpc.CredentialStoreUnavailable(_CREDENTIAL_STORE_MESSAGE)
            needs_credential = auth_mode != "ssh_agent"
            self._replace(profile, credential_id=None, pending_credential_cleanup=handle, auth_mode=auth_mode,
                          revision=profile["revision"] + 1, sync="idle",
                          connection="auth_required" if needs_credential else "offline",
                          error_code="auth_required" if needs_credential else "",
                          error="请为此来源保存系统凭据。" if needs_credential else "")
            self._finish_credential_cleanup(profile)

    def delete_credential(self, sid, revision):
        with self.lock, self._registry_write():
            profile = self._credential_profile(sid, revision)
            self._finish_credential_cleanup(profile)
            self._revoke_credential(profile, profile.get("auth_mode", "ssh_agent"))
            return self._public(profile)

    def _profiles_for_binding(self, binding):
        return [profile for profile in self.profiles.values() if (
            (other := profile.get("binding")) and other["company_id"] == binding["company_id"]
            and other["role"] == binding["role"]
        )]

    def bound_roles(self, company_id) -> set[str]:
        with self.lock:
            return {binding["role"] for profile in self.profiles.values()
                    if (binding := profile.get("binding")) and binding["company_id"] == company_id}

    def _settings_plan(self, sid, payload):
        profile = self._get(sid)
        if payload["revision"] != profile["revision"] or sid in self.tasks:
            raise SourceError("来源版本已变化或任务运行中，请刷新后重试。", "revision_conflict")
        previous = profile.get("binding")
        binding = normalize_binding(payload.get("binding"))
        company_revision = None
        scope_generation = None
        if binding:
            try:
                company_revision = self.companies.get_company(binding["company_id"])["revision"]
            except CompanyRegistryError:
                raise SourceError("绑定的公司不可用，请重新选择。", "invalid_binding") from None
            if any(partner["id"] != sid for partner in self._profiles_for_binding(binding)):
                raise SourceError("该公司此角色已有服务器来源，请先解除原绑定。", "binding_conflict")
            old_revision = previous["binding_revision"] if previous else 0
            if "binding_revision" in payload["binding"] and binding["binding_revision"] != old_revision:
                raise SourceError("来源绑定版本已变化，请重新读取。", "revision_conflict")
            binding["binding_revision"] = old_revision
            scope = binding["scope_parent_id"]
            if scope and binding != previous:
                if self._entry(sid, scope)["kind"] != "directory":
                    raise SourceError("只能绑定来源内已有的目录。", "invalid_binding")
                scope_generation = self.snapshots[sid]["generation"]
            if binding != previous:
                binding["binding_revision"] = profile["revision"] + 1
        budget = payload.get("cache_budget", profile["cache_budget"])
        if type(budget) is not int or not 64 * 1024**2 <= budget <= 10 * 1024**3:
            raise SourceError("缓存预算须在 64 MiB—10 GiB。")
        plan = {"source_id": sid, "revision": profile["revision"], "binding": binding, "cache_budget": budget,
                "company_revision": company_revision, "scope_generation": scope_generation}
        return {**plan, "preview_hash": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()}

    def preview_settings(self, sid, payload):
        with self.lock:
            return self._settings_plan(sid, payload)

    def configure(self, sid, payload):
        with self.lock, self._registry_write():
            profile = self._get(sid)
            plan = self._settings_plan(sid, payload)
            if plan["binding"] == profile.get("binding") and plan["cache_budget"] == profile["cache_budget"]:
                return self._public(profile)
            if payload.get("confirm") is not True or payload.get("preview_hash") != plan["preview_hash"]:
                raise SourceError("设置预览已变化或未经确认，请重新预览。", "revision_conflict")
            # Commit the binding before reclaiming disposable objects. Published browse
            # generations remain available; company reads require an exact binding match.
            self._replace(profile, binding=plan["binding"], cache_budget=plan["cache_budget"],
                          revision=profile["revision"] + 1)
            snapshot = self.snapshots[sid]
            if snapshot.get("generation") and isinstance(snapshot.get("cached"), dict):
                try:
                    eviction = evict_objects(self._dir(sid), snapshot["cached"], budget=plan["cache_budget"],
                                             pinned_objects=self._active_pinned_objects(sid))
                    if eviction["evicted_entries"]:
                        self._write_snapshot(sid, snapshot, check_current="summaries" in snapshot)
                except OSError as exc:
                    raise SourceError("设置已保存，副本回收未完成。请读取当前来源状态。", "cache_cleanup_failed") from exc
            return self._public(profile)

    def company_bindings(self, company_id) -> dict[str, ReadOnlyProjectionSnapshot]:
        # Capture both roles under one lock so a single company response cannot pick
        # one side before rebinding and the other after it.
        with self.lock:
            bindings = {}
            roles = self.bound_roles(company_id)
            try:
                if roles:
                    self._check_registry_version()
            except (OSError, ValueError):
                return {role: ReadOnlyProjectionSnapshot("server_source", None, 0, snapshot_state="unknown",
                        coverage={"reason": "binding_registry_changed"}) for role in roles}
            for role in sorted(roles):
                profiles = self._profiles_for_binding({"company_id": company_id, "role": role})
                bindings[role] = (self._bound_snapshot(profiles[0]) if len(profiles) == 1 else
                                  ReadOnlyProjectionSnapshot("server_source", None, 0, snapshot_state="unknown",
                                                             coverage={"reason": "binding_conflict"}))
            return bindings

    def _bound_snapshot(self, profile):
        sid = profile["id"]
        binding = profile["binding"]
        scope = binding["scope_parent_id"]
        connection = profile["connection"]
        metadata = {"source_kind": "server_source", "source_id": sid, "binding_revision": binding["binding_revision"],
                    "scope_parent_id": scope, "name": profile["name"], "connection": connection}
        if connection in BLOCKED or self._cursor_access_blocked(profile):
            reason = "auth_required" if self._cursor_access_blocked(profile) else connection
            return ReadOnlyProjectionSnapshot(**metadata, snapshot_state="unknown", coverage={"reason": reason})
        snapshot = self.snapshots[sid]
        generation = self._summaries(profile, snapshot).get(scope)
        if not generation:
            return ReadOnlyProjectionSnapshot(**metadata, coverage={"reason": "summary_required"})
        try:
            if not SOURCE_ID.fullmatch(generation):
                raise ValueError("invalid generation")
            raw = read_relative(self.root, f"{sid}/summary-generations/{generation}/view.json", 64 * 1024**2)
            view = json.loads(raw)
            if (view["generation"] != generation or view.get("scope_parent_id") != scope
                    or not SOURCE_ID.fullmatch(view["source_generation"])):
                raise ValueError("invalid scope")
            if view.get("binding") != binding:
                return ReadOnlyProjectionSnapshot(**metadata, coverage={"reason": "binding_summary_required"})
            items, detail, checks = view["items"], view["cost_rows"], view["check_rows"]
            if any(not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)
                   for rows in (items, detail, checks)):
                raise ValueError("invalid projection")
            entry_ids = {item["entry_id"] for item in items}
            if (any(not SOURCE_ID.fullmatch(key) for key in entry_ids)
                    or any(item.get("source_path") != item["entry_id"] for item in items)
                    or any(row.get("源文件") not in entry_ids for row in detail + checks)):
                raise ValueError("invalid projection identity")
            current = (view["source_generation"] == snapshot.get("generation") and connection == "online"
                       and profile["sync"] == "idle" and not profile.get("error"))
            failed_count = view["cost_failed_count"]
            if type(failed_count) is not int or failed_count < 0 or not isinstance(view["cost_error"], str):
                raise ValueError("invalid cost coverage")
            return ReadOnlyProjectionSnapshot(
                **metadata, generation=generation, last_complete_at=view["last_complete_at"],
                last_verified_at=view.get("last_verified_at"), snapshot_state="current" if current else "stale",
                coverage={"scan_complete": True, "strength": view["strength"],
                          "cost_complete": not (view["cost_error"] or failed_count), "cost_failed_count": failed_count,
                          "cost_missing_detail_count": view.get("cost_missing_detail_count", 0)},
                items=tuple(_normalize_summary_item(item) for item in items), cost_rows=tuple(detail),
                check_rows=tuple(checks), content_sha256=hashlib.sha256(raw).hexdigest(),
            )
        except (OSError, ValueError, TypeError, KeyError):
            return ReadOnlyProjectionSnapshot(**metadata, snapshot_state="unknown", coverage={"reason": "cache_damaged"})

    def confirm(self, sid, revision, fingerprint):
        with self.lock, self._registry_write():
            profile = self._get(sid)
            if revision != profile["revision"] or fingerprint not in profile.get("candidate_keys", {}) or sid in self.tasks:
                raise SourceError("指纹候选已变化，请重新读取并核对。", "revision_conflict")
            changes = {"host_key": profile["candidate_keys"][fingerprint], "fingerprint": fingerprint,
                       "revision": revision + 1, "connection": "offline", "error": "", "error_code": ""}
            if profile.get("fingerprint") and profile["fingerprint"] != fingerprint:
                self._finish_credential_cleanup(profile)
                # Previous complete views belong to the previously authorized server.
                changes.update(summary="", summaries={}, root_identity=None, blocked_cursor_manifest=None)
                handle = profile.get("credential_id")
                if handle:
                    if not host_rpc.credential_store_available():
                        raise host_rpc.CredentialStoreUnavailable(_CREDENTIAL_STORE_MESSAGE)
                    # A newly accepted host may be a different server. Never
                    # allow it to receive the prior server's saved credential.
                    changes.update(credential_id=None, pending_credential_cleanup=handle,
                                   connection="auth_required", error_code="auth_required",
                                   error="主机指纹已更新，请为此来源重新保存系统凭据。")
            self._replace(profile, **changes)
            self._finish_credential_cleanup(profile)
            return self._public(profile)

    def start(self, sid, kind, *, entry_id="", entry_ids=None, parent_id="", full=False, verify=False):
        with self.lock:
            profile = self._get(sid)
            if sid in self.tasks:
                return self._public(profile)
            if len(self.tasks) >= 2:
                raise SourceError("已有两个来源任务运行，请等待或取消其中一个。", "busy")
            if kind not in {"probe", "scan", "download", "summary"} or (kind == "probe" and profile["protocol"] != "sftp"):
                raise SourceError("任务类型无效。")
            snapshot = self.snapshots[sid]
            if kind in {"summary", "download"} and (not snapshot or profile["connection"] != "online" or self._cursor_access_blocked(profile)):
                raise SourceError("请先连接并完整刷新目录。", "offline")
            if kind != "probe" and profile["protocol"] == "sftp" and not profile.get("host_key"):
                raise SourceError("请先读取并确认主机密钥指纹。", "auth_required")
            if kind != "probe" and profile.get("auth_mode", "ssh_agent") != "ssh_agent" and not profile.get("credential_id"):
                raise SourceError("请为此来源保存系统凭据。", "auth_required")
            data = {"entries": snapshot.get("entries", []), "cached": snapshot.get("cached", {}),
                    "all_cached": snapshot.get("cached", {}),
                    "pinned_objects": sorted(self._active_pinned_objects(sid)),
                    "generation": snapshot.get("generation", ""), "verify": verify, "full": full}
            if kind in {"scan", "summary"}:
                data["summaries"] = self._summaries(profile, snapshot)
                if snapshot.get("fingerprint") == profile.get("fingerprint"):
                    data["committed_cursor"] = snapshot.get("committed_cursor")
                    data["cursor_root_identity"] = snapshot.get("root_identity")
            if kind == "download":
                batch_ids = list(dict.fromkeys(entry_ids or []))
                if batch_ids:
                    if len(batch_ids) > MAX_PREVIEW_SELECTION_RECORDS:
                        raise SourceError(f"单次最多下载 {MAX_PREVIEW_SELECTION_RECORDS} 个文件。")
                    batch_entries = []
                    for item_id in batch_ids:
                        entry = self._entry(sid, item_id)
                        if entry["kind"] != "file":
                            raise SourceError("请选择文件。")
                        batch_entries.append(entry)
                    data["download_entries"] = batch_entries
                    data["cached_map"] = {e["id"]: snapshot.get("cached", {}).get(e["id"]) for e in batch_entries}
                else:
                    data["entry"] = self._entry(sid, entry_id)
                    if data["entry"]["kind"] != "file":
                        raise SourceError("请选择文件。")
                    data["cached"] = snapshot.get("cached", {}).get(entry_id)
            elif kind == "summary" and parent_id:
                parent = self._entry(sid, parent_id)
                if parent["kind"] != "directory":
                    raise SourceError("请选择目录。")
                data["scope_parent_id"] = parent_id
                data["scope_prefix"] = parent["relative"] + "/"
                data["scope_name"] = parent["name"]
            binding = profile.get("binding")
            if binding and kind in {"scan", "summary"}:
                scope = binding["scope_parent_id"]
                if scope in data["summaries"] or (kind == "summary" and scope == parent_id):
                    context = self._summary_context(binding)
                    data["summary_contexts"] = {scope: context}
                    if kind == "summary" and scope == parent_id:
                        data.update(context)
            self._replace(profile, epoch=profile["epoch"] + 1, task_id=uuid.uuid4().hex,
                          sync="connecting" if kind in {"scan", "probe"} else "downloading",
                          error="", error_code="", progress={"phase": "connecting"},
                          connection="connecting" if kind in {"scan", "probe"} else "online")
            cancel = threading.Event()
            task = {"cancel": cancel, "epoch": profile["epoch"], "thread": None}
            self.tasks[sid] = task
            thread = threading.Thread(target=self._run, args=(sid, copy.deepcopy(profile), kind, copy.deepcopy(data), task), daemon=True)
            task["thread"] = thread
            thread.start()
            return self._public(profile)

    def _summary_context(self, binding):
        from invoice_hub.targets.companies import current_month, taxpayer_type_for

        try:
            company = self.companies.get_company(binding["company_id"])["company"]
        except CompanyRegistryError:
            # A removed company must not authorize a new company projection;
            # standalone source browsing can still use the same entries.
            return {}
        month, periods = current_month(), company["taxpayer_periods"]
        return {"binding": binding, "taxpayer": {"taxpayer_type": taxpayer_type_for(periods, month),
                                                "periods": periods, "month": month, "company_name": company["name"]}}

    @staticmethod
    def _kill(process):
        if process.pid:
            if os.name == "nt" and process.is_alive():
                try:
                    subprocess.run([str(Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/taskkill.exe"), "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=5, check=False)
                finally:
                    if process.is_alive():
                        process.kill()
            elif os.name != "nt":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    if process.is_alive():
                        process.kill()
            process.join(timeout=1)

    def _run(self, sid, saved, kind, data, task):
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        process = scratch = None
        result, error, last = None, None, time.monotonic()
        cache_updates = published = False
        try:
            secret = None
            if kind != "probe" and saved.get("credential_id"):
                # Only the owned FastAPI process can call the native vault. The
                # child gets just this job's secret over the private spawn pipe.
                secret = host_rpc.credential_get(saved["credential_id"])
                if secret is None:
                    raise SourceError("系统凭据已失效，请重新保存。", "auth_required")
                if task["cancel"].is_set():
                    raise SourceError("任务已取消，保留上次完整结果。", "cancelled")
                scratch = tempfile.TemporaryDirectory(prefix="invoicehub-sftp-")
                data["auth_scratch"] = scratch.name
                data["askpass_executable"] = host_rpc.source_askpass_executable()
            process = context.Process(target=self.worker_target, args=(child, saved, str(self._dir(sid)), kind, data), daemon=True)
            process.start()
            child.close()
            if secret is not None:
                parent.send_bytes(secret.encode())
                del secret
            while True:
                if task["cancel"].is_set():
                    raise SourceError("任务已取消，保留上次完整结果。", "cancelled")
                if time.monotonic() - last > 30:
                    raise SourceError("来源读取空闲超过 30 秒，保留上次完整结果。", "timeout")
                if parent.poll(0.1):
                    message = parent.recv()
                    last = time.monotonic()
                    if "result" in message:
                        result = message["result"]
                        break
                    if "error" in message:
                        error = message["error"]
                        break
                    with self.lock:
                        profile = self._get(sid)
                        if profile["epoch"] == saved["epoch"]:
                            progress = dict(message["progress"])
                            entry_id, info = progress.pop("cache_entry", ""), progress.pop("cache_info", None)
                            if entry_id and info and data["generation"] == self.snapshots[sid].get("generation"):
                                self.snapshots[sid].setdefault("cached", {})[entry_id] = info
                                cache_updates = True
                            profile.update(progress=progress, sync=progress["phase"])
                            if (progress.get("reconcile_reason") in {"scope_changed", "permission_changed"}
                                    and self._block_cursor_access(profile)):
                                self._save()
                elif not process.is_alive():
                    raise SourceError("来源工作进程中断，保留上次完整结果。", "interrupted")
        except host_rpc.CredentialStoreUnavailable:
            error = {"code": "credential_store_unavailable", "message": _CREDENTIAL_STORE_MESSAGE}
        except (SourceError, EOFError, OSError) as exc:
            error = {"code": exc.code if isinstance(exc, SourceError) else "interrupted", "message": str(exc) if isinstance(exc, SourceError) else "来源任务中断，保留完整快照。"}
        finally:
            try:
                if process is not None:
                    self._kill(process)
            except (OSError, subprocess.SubprocessError):
                error = {"code": "source_unavailable", "message": "来源工作进程清理异常，保留上次完整结果。"}
            finally:
                child.close()
                parent.close()
                if scratch is not None:
                    try:
                        scratch.cleanup()
                    except OSError:
                        error = {"code": "storage_failed", "message": "SFTP 临时认证目录清理失败。"}
            with self.lock:
                profile = self._get(sid)
                if profile["epoch"] == saved["epoch"] and profile["revision"] == saved["revision"]:
                    if not error and task["cancel"].is_set():
                        error = {"code": "cancelled", "message": "任务已取消，保留上次完整结果。"}
                    if error:
                        code = error["code"]
                        profile.update(sync="cancelled" if code == "cancelled" else "failed", error=error["message"], error_code=code,
                                       connection=code if code in BLOCKED else "offline")
                        if code == "auth_required":
                            self._block_cursor_access(profile)
                    elif result is not None:
                        try:
                            self._commit(sid, profile, kind, data, result)
                            published = True
                        except SourceError as exc:
                            profile.update(sync="failed", error=str(exc), error_code=exc.code)
                        except (ValueError, OSError):
                            profile.update(sync="failed", error="结果发布异常；请核对磁盘并重查当前完整快照。", error_code="publish_failed")
                    try:
                        self._save()
                    except (OSError, SourceError):
                        profile.update(sync="failed", error="任务状态保存失败，请核对磁盘空间。", error_code="storage_failed")
                if not published and cache_updates and data["generation"] == self.snapshots[sid].get("generation"):
                    # Legacy downloads may preserve completed copies on failure;
                    # cursor candidates never update the published cache via progress.
                    try:
                        with self._registry_write():
                            snapshot = self.snapshots[sid]
                            self._write_snapshot(sid, snapshot, check_current="summaries" in snapshot)
                    except (OSError, ValueError):
                        profile.update(sync="failed", error="副本索引保存失败，完整汇总仍保留。", error_code="storage_failed")
                self.tasks.pop(sid, None)
                for part in self._dir(sid).glob("*.part"):
                    part.unlink(missing_ok=True)

    def _commit(self, sid, profile, kind, data, result):
        # Disk publication precedes visible pointers. A failed atomic write must not
        # promote an in-memory generation that will disappear after a restart.
        previous = self.snapshots[sid]
        cursor_snapshot = result.get("cursor_snapshot")
        snapshot = copy.deepcopy(previous) if cursor_snapshot is None else cursor_snapshot
        updated = dict(profile)
        if cursor_snapshot is not None:
            fingerprint = profile.get("fingerprint")
            current_cursor = previous.get("committed_cursor") if previous.get("fingerprint") == fingerprint else None
            if (kind not in {"scan", "summary"} or data["generation"] != previous.get("generation", "")
                    or data.get("committed_cursor") != current_cursor or snapshot["fingerprint"] != fingerprint):
                raise SourceError("来源代际已变化，迟到的变更候选未发布。", "revision_conflict")
            updated.update(root_identity=snapshot["root_identity"], connection="online", sync="idle",
                           summary="", summaries={}, blocked_cursor_manifest=None)
            if kind == "summary":
                updated["last_verified_at"] = snapshot["last_complete_at"]
        elif kind == "probe":
            updated.update(candidate_keys=result["keys"], connection="offline", sync="idle")
            if profile.get("fingerprint") and profile["fingerprint"] not in result["keys"]:
                updated.update(connection="host_key_changed", error="主机密钥变化，旧授权已阻断；请联系管理员核对。", error_code="host_key_changed")
        elif kind == "scan":
            entries = result["entries"]
            for entry in entries:
                entry["id"] = hashlib.sha256((sid + "\0" + entry["relative"]).encode()).hexdigest()[:32]
            fingerprint = profile.get("fingerprint")
            previous_cache = snapshot.get("cached", {}) if snapshot.get("fingerprint") == fingerprint else {}
            cached = {e["id"]: previous_cache[e["id"]] for e in entries if e["id"] in previous_cache
                      and previous_cache[e["id"]]["version"] == e["version"]}
            snapshot = {"generation": uuid.uuid4().hex, "entries": entries, "cached": cached,
                        "fingerprint": fingerprint, "strength": result["strength"], "last_complete_at": utc_now_text()}
            if "summaries" in previous:
                # A source that loses its cursor capability must not revive older
                # registry pointers. A fresh legacy summary can populate this map.
                snapshot["summaries"] = {} if "committed_cursor" in previous else self._summaries(profile, previous)
            updated.update(root_identity=result["root_identity"], connection="online", sync="idle", blocked_cursor_manifest=None)
        else:
            if data["generation"] != snapshot.get("generation"):
                raise SourceError("来源代际已变化，迟到任务未发布。", "revision_conflict")
            if kind == "download":
                if isinstance(result.get("all_cached"), dict):
                    snapshot["cached"] = result["all_cached"]
                elif "cached_map" in result:
                    snapshot.setdefault("cached", {}).update(result["cached_map"])
                else:
                    snapshot.setdefault("cached", {})[data["entry"]["id"]] = result["cached"]
            else:
                snapshot["cached"] = result["cached"]
                if data.get("binding") and data["binding"] != profile.get("binding"):
                    raise SourceError("公司绑定已变化，迟到的汇总未发布。", "revision_conflict")
                scope_parent_id = str(result.get("scope_parent_id") or "")
                generation = result["summary"]["generation"]
                summaries = self._summaries(profile, snapshot)
                summaries[scope_parent_id] = generation
                if "summaries" in snapshot:
                    snapshot["summaries"] = summaries
                else:
                    updated["summaries"] = summaries
                    if not scope_parent_id:
                        updated["summary"] = generation
            updated.update(connection="online", sync="idle", last_verified_at=utc_now_text())
        with self._registry_write():
            if snapshot and kind != "probe":
                self._write_snapshot(sid, snapshot, check_current="summaries" in snapshot)
            if "summaries" not in snapshot or kind == "probe":
                self._save({**self.profiles, sid: updated})
            # For cursor sources the replace above commits entries, views and
            # cursor together. The separate task-status save cannot roll it back.
            profile.update(updated)
            self.snapshots[sid] = snapshot
        # Best-effort post-commit garbage collection: reclaim orphan objects and superseded
        # summary generations without blocking or touching active preview leases.
        try:
            with self._registry_write():
                active_gens = {g for g in self._summaries(profile, snapshot).values() if g}
                prune_summary_generations(self._dir(sid), active_gens)
                if isinstance(snapshot.get("cached"), dict):
                    eviction = evict_objects(
                        self._dir(sid),
                        snapshot["cached"],
                        budget=updated.get("cache_budget", DEFAULT_BUDGET),
                        pinned_objects=self._active_pinned_objects(sid),
                    )
                    if eviction["evicted_entries"] and snapshot.get("generation"):
                        self._write_snapshot(sid, snapshot, check_current="summaries" in snapshot)
        except (OSError, SourceError):
            pass

    def cancel(self, sid, *, disconnect=False):
        with self.lock:
            profile = self._get(sid)
            task = self.tasks.get(sid)
            if task:
                task["cancel"].set()
            if disconnect:
                self._replace(profile, epoch=profile["epoch"] + 1, connection="offline",
                              sync="cancelled" if task else "idle")
            else:
                self._save()
            return self._public(profile)

    def _entry(self, sid, entry_id):
        for entry in self.snapshots[sid].get("entries", []):
            if entry["id"] == entry_id:
                return entry
        raise SourceError("文件条目不存在或清单已变化，请刷新。", "not_found")

    def _breadcrumbs(self, sid, parent_id=""):
        profile = self._get(sid)
        entries = self.snapshots[sid].get("entries", [])
        crumbs = [{"id": "", "name": profile["name"]}]
        if not parent_id:
            return crumbs, ""
        parent = self._entry(sid, parent_id)
        if parent["kind"] != "directory":
            raise SourceError("请选择目录。")
        prefix = parent["relative"] + "/"
        ancestors = [
            {"id": e["id"], "name": e["name"], "depth": e["relative"].count("/")}
            for e in entries
            if e["kind"] == "directory" and prefix.startswith(e["relative"] + "/")
        ]
        ancestors.sort(key=lambda item: item["depth"])
        crumbs.extend({"id": item["id"], "name": item["name"]} for item in ancestors)
        return crumbs, prefix

    def _resolve_summary(self, sid, parent_id=""):
        profile = self._get(sid)
        crumbs, prefix = self._breadcrumbs(sid, parent_id)
        summaries = self._summaries(profile, self.snapshots[sid])
        # Prefer the narrowest summary covering parent_id (exact scope first, then nearest ancestor).
        chosen_scope = ""
        generation = ""
        for crumb in reversed(crumbs):
            candidate = summaries.get(crumb["id"])
            if candidate:
                chosen_scope = crumb["id"]
                generation = candidate
                break
        if not generation:
            return None, crumbs, prefix, chosen_scope, ""
        if not re.fullmatch(r"[a-f0-9]{32}", generation):
            raise SourceError("汇总代际无效。", "cache_damaged")
        root = self._dir(sid) / "summary-generations" / generation
        if root.is_symlink() or root.parent.is_symlink():
            raise SourceError("汇总缓存路径无效。", "cache_damaged")
        return self._read(root / "view.json"), crumbs, prefix, chosen_scope, generation

    def entries(self, sid, parent_id="", page=1, keyword=""):
        with self.lock:
            profile = self._get(sid)
            crumbs, prefix = self._breadcrumbs(sid, parent_id)
            snapshot = self.snapshots[sid]
            entries = snapshot.get("entries", [])
            cached_map = snapshot.get("cached", {})
            scoped = [e for e in entries if e["relative"].startswith(prefix)]
            children = [e for e in scoped if "/" not in e["relative"][len(prefix):] and keyword.casefold() in e["name"].casefold()]
            children.sort(key=lambda e: (e["kind"] != "directory", e["name"]))
            page_items = [
                {**({key: item[key] for key in ("id", "relative", "name", "size", "kind")} if "file_id" in item else item),
                 "cached": bool(item["kind"] == "file" and cached_map.get(item["id"], {}).get("version") == item["version"])}
                for item in children[(page - 1) * 200:page * 200]
            ]
            return {"source": self._public(profile), "items": page_items, "count": len(children), "page": page,
                    "breadcrumbs": crumbs, "scope": {"files": sum(e["kind"] == "file" for e in scoped),
                    # Count the complete subtree, not the filtered page: metadata-only files
                    # remain visible but must not imply readable invoice/preview content.
                    "readable_files": sum(e["kind"] == "file" and Path(e["name"]).suffix.casefold() in READABLE_EXTENSIONS for e in scoped),
                    "bytes": sum(e["size"] for e in scoped if e["kind"] == "file")}}

    def summary(self, sid, parent_id="", *, page=1, page_size=200, keyword="", file_ext="", status="", invoice_type="", date_sort=""):
        with self.lock:
            profile = self._get(sid)
            result, crumbs, prefix, scope_parent_id, generation = self._resolve_summary(sid, parent_id)
            if result is None:
                return {"available": False, "message": "尚无完整汇总，请连接后汇总。", "breadcrumbs": crumbs,
                        "scope_parent_id": parent_id, "scope_name": crumbs[-1]["name"]}
            snapshot = self.snapshots[sid]
            entry_versions = {e["id"]: e["version"] for e in snapshot.get("entries", [])}
            cached_map = snapshot.get("cached", {})
            scoped_items = [_normalize_summary_item(e) for e in result.get("items", []) if e["relative"].startswith(prefix)]
            kw = keyword.strip().casefold()
            ext = file_ext.strip().casefold()
            st = status.strip()
            inv_type = invoice_type.strip()

            def matches(item: dict) -> bool:
                if kw and not any(kw in str(item.get(k) or "").casefold() for k in ("seller", "buyer", "invoice_number", "source_file", "relative")):
                    return False
                if ext and not str(item.get("source_file") or "").casefold().endswith(ext):
                    return False
                if st and item.get("status") != st:
                    return False
                if inv_type and item.get("invoice_type") != inv_type:
                    return False
                return True

            filtered = [item for item in scoped_items if matches(item)]
            if date_sort in {"asc", "desc"}:
                with_date = [item for item in filtered if str(item.get("invoice_date") or "").strip()]
                without_date = [item for item in filtered if not str(item.get("invoice_date") or "").strip()]
                with_date.sort(key=lambda item: (str(item.get("invoice_date") or ""), str(item.get("relative") or "")), reverse=date_sort == "desc")
                filtered = with_date + without_date

            offset = (page - 1) * page_size
            page_items = [
                {
                    **item,
                    "cached": bool(
                        item["entry_id"] in entry_versions
                        and cached_map.get(item["entry_id"], {}).get("version") == entry_versions[item["entry_id"]]
                    ),
                }
                for item in filtered[offset:offset + page_size]
            ]
            from invoice_hub.services.company_ledger import build_invoice_ledger
            return {
                "available": True,
                "generation": generation,
                "source_generation": result.get("source_generation", ""),
                "last_complete_at": result["last_complete_at"],
                "stale": (result["source_generation"] != snapshot.get("generation") or profile["connection"] != "online"
                          or ("committed_cursor" in snapshot and (profile["sync"] != "idle" or bool(profile.get("error"))))),
                "items": page_items,
                "count": len(filtered),
                "total_count": len(scoped_items),
                "page": page,
                "page_size": page_size,
                "breadcrumbs": crumbs,
                "scope_parent_id": scope_parent_id,
                "scope_name": crumbs[-1]["name"],
                "invoice_stats": {"all": _invoice_stats(scoped_items), "filtered": _invoice_stats(filtered)},
                "cost_failed_count": int(result.get("cost_failed_count") or 0),
                "cost_error": str(result.get("cost_error") or ""),
                "ledger": build_invoice_ledger(scoped_items, []),
                "scope": result["scope"],
                "stats": result["stats"],
            }

    def selection_summary(self, sid, *, entry_ids, parent_id="", generation=""):
        with self.lock:
            result, _crumbs, prefix, _scope_parent_id, active_generation = self._resolve_summary(sid, parent_id)
            if result is None:
                raise SourceError("尚无完整汇总，请先汇总目录。", "not_found")
            if generation and generation != active_generation:
                raise SourceError("汇总代际已变化，请刷新列表后重新勾选。", "revision_conflict")
            if not isinstance(entry_ids, list) or not entry_ids:
                raise SourceError("请至少勾选一张发票。")
            if len(entry_ids) > 1000:
                raise SourceError("单次最多汇总 1000 条发票记录。")
            unique_ids = list(dict.fromkeys(str(item).strip() for item in entry_ids if str(item).strip()))
            if len(unique_ids) != len(entry_ids):
                raise SourceError("勾选列表中包含无效或重复条目。")
            scoped = {
                str(e["entry_id"]): _normalize_summary_item(e)
                for e in result.get("items", [])
                if e["relative"].startswith(prefix)
            }
            selected_items = []
            for eid in unique_ids:
                item = scoped.get(eid)
                if item is None:
                    raise SourceError("勾选内容已过期，请刷新列表后重新勾选。", "revision_conflict")
                selected_items.append(item)
            grouped: dict[str, list[dict]] = {}
            for item in selected_items:
                grouped.setdefault(selection_family_key(item), []).append(item)
            families = list(grouped.values())
            cost_families = [_selection_cost_family(sid, key, items) for key, items in grouped.items()]
            return {
                "ok": True,
                "generation": active_generation,
                "selection": {
                    "record_count": len(selected_items),
                    "invoice_count": len(families),
                    "collapsed_record_count": len(selected_items) - len(families),
                },
                "totals": {
                    "pretax_amount": _selection_metric_total(families, "pretax_amount"),
                    "tax_amount": _selection_metric_total(families, "tax_amount"),
                    "total_with_tax": _selection_metric_total(families, "amount"),
                },
                "cost_breakdown": selection_cost_breakdown(result.get("cost_rows") or [], cost_families),
            }

    def preview(self, sid, entry_id="", *, entry_ids=None, allow_stale=False):
        with self.lock:
            profile = self._get(sid)
            if self._cursor_access_blocked(profile):
                raise SourceError("来源授权范围待核对，旧预览已暂停。", "auth_required")
            if profile["connection"] in BLOCKED:
                raise SourceError("来源身份或认证需重新核对，旧预览授权已阻断。", profile["connection"])
            ids = list(dict.fromkeys(entry_ids)) if entry_ids else ([entry_id] if entry_id else [])
            if not ids:
                raise SourceError("请选择需要预览的文件。")
            if len(ids) > MAX_PREVIEW_SELECTION_RECORDS:
                raise SourceError(f"单次最多预览 {MAX_PREVIEW_SELECTION_RECORDS} 个源文件。")
            stale = profile["connection"] != "online"
            if stale and not allow_stale:
                raise SourceError("当前离线，请明确选择查看上次核验的副本。", "offline")
            cached_map = self.snapshots[sid].get("cached", {})
            preview_sources = []
            lease_entries = []
            for item_id in ids:
                entry = self._entry(sid, item_id)
                info = cached_map.get(item_id)
                if not info or info["version"] != entry["version"]:
                    raise SourceError("尚无完整离线副本，请连接后下载。", "not_cached")
                path = cache_path(self._dir(sid), info)
                preview_sources.append(FilePreviewSource(path, entry["name"]))
                lease_entries.append((item_id, copy.deepcopy(info)))
            job = self.previews.create_job(preview_sources, allow_system_open=False)
            self.leases[job.job_id] = (sid, lease_entries, profile["revision"])
            first_file = job.files[0]
            first_id, first_info = lease_entries[0]
            files_payload = [
                {
                    "file_number": item.file_number,
                    "entry_id": lease_entries[idx][0],
                    "name": item.display_name,
                    "preview_type": item.preview_type,
                    "page_count": item.page_count,
                    "reason": item.reason,
                    "stale": stale,
                    "verified_at": lease_entries[idx][1]["verified_at"],
                    "page_url_template": f"/api/v1/sources/{sid}/previews/{job.job_id}/files/{item.file_number}/pages/{{page_number}}",
                    "text_url": f"/api/v1/sources/{sid}/previews/{job.job_id}/files/{item.file_number}/text",
                }
                for idx, item in enumerate(job.files)
            ]
            return {
                "job_id": job.job_id,
                "preview_type": first_file.preview_type,
                "page_count": first_file.page_count,
                "reason": first_file.reason,
                "stale": stale,
                "verified_at": first_info["verified_at"],
                "source_id": sid,
                "entry_id": first_id,
                "record_count": len(files_payload),
                "idle_timeout_seconds": PREVIEW_JOB_TTL_SECONDS,
                "keep_alive_url": f"/api/v1/sources/{sid}/previews/{job.job_id}/keep-alive",
                "files": files_payload,
            }

    def _verify_preview_lease(self, sid, job_id, file_number=None):
        lease = self.leases.get(job_id)
        profile = self._get(sid)
        if (not lease or lease[0] != sid or lease[2] != profile["revision"]
                or profile["connection"] in BLOCKED or self._cursor_access_blocked(profile)):
            raise SourceError("来源预览授权已失效。", "not_found")
        entries = lease[1]
        if file_number is not None:
            if file_number < 1 or file_number > len(entries):
                raise SourceError("预览文件不存在。", "not_found")
            eid, info = entries[file_number - 1]
            entry = self._entry(sid, eid)
            if info["version"] != entry["version"]:
                raise SourceError("来源文件版本已变化，请重新打开。", "source_changed")
        else:
            for eid, info in entries:
                entry = self._entry(sid, eid)
                if info["version"] != entry["version"]:
                    raise SourceError("来源文件版本已变化，请重新打开。", "source_changed")

    def preview_content(self, sid, job_id, page=None, *, file_number=1):
        with self.lock:
            self._verify_preview_lease(sid, job_id, file_number=file_number)
        if page is not None:
            return self.previews.get_page(job_id, file_number, page).content
        return self.previews.get_text(job_id, file_number).content

    def preview_text_layer(self, sid, job_id, page: int, *, file_number: int = 1) -> dict:
        with self.lock:
            self._verify_preview_lease(sid, job_id, file_number=file_number)
        return self.previews.text_layer(job_id, file_number, page)

    def keep_alive_preview(self, sid, job_id):
        with self.lock:
            self._verify_preview_lease(sid, job_id)
        job = self.previews.get_job(job_id, renew=True)
        return {"ok": True, "job_id": job.job_id, "expires_at": job.expires_at}

    def _require_cache_idle(self, sid):
        if sid in self.tasks:
            raise SourceError("请先取消并等待任务结束。", "busy")
        for job, lease in list(self.leases.items()):
            if lease[0] == sid:
                try:
                    self.previews.get_job(job, renew=False)
                except FilePreviewError:
                    self.leases.pop(job, None)
                else:
                    raise SourceError("请等待预览作业过期后清理，活动副本仍有租约。", "busy")

    def clear_cache(self, sid):
        with self.lock, self._registry_write():
            self._get(sid)
            self._require_cache_idle(sid)
            snapshot = {**self.snapshots[sid], "cached": {}}
            if snapshot.get("generation"):
                self._write_snapshot(sid, snapshot, check_current="summaries" in snapshot)
            self.snapshots[sid] = snapshot
            objects = self._dir(sid) / "objects"
            if objects.exists():
                shutil.rmtree(objects)
            return {"ok": True}

    def release_preview(self, sid, job_id):
        with self.lock:
            lease = self.leases.get(job_id)
            if not lease or lease[0] != sid:
                raise SourceError("来源预览不存在。", "not_found")
            self.previews.release_job(job_id)
            self.leases.pop(job_id, None)
            return {"ok": True}

    def forget(self, sid, revision):
        with self.lock, self._registry_write():
            profile = self._get(sid)
            if profile["revision"] != revision:
                raise SourceError("来源版本已变化，请刷新。", "revision_conflict")
            self._require_cache_idle(sid)
            source_dir = self._dir(sid)
            self._finish_credential_cleanup(profile)
            self._revoke_credential(profile, profile.get("auth_mode", "ssh_agent"))
            self._save({key: value for key, value in self.profiles.items() if key != sid})
            self.profiles.pop(sid)
            self.snapshots.pop(sid)
            shutil.rmtree(source_dir)
            return {"ok": True}

    def close(self):
        with self.lock:
            tasks = list(self.tasks.values())
            for task in tasks:
                task["cancel"].set()
        for task in tasks:
            task["thread"].join(timeout=3)
