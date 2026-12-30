"""Read-only existing-folder detection and once-only, selected empty-folder registration."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import Counter
from pathlib import Path

from invoice_hub.services.company_directory_guard import (
    create_empty_subdir,
    directory_entry,
    subdir_snapshot,
)
from invoice_hub.services.company_folders import (
    MAX_CUSTOM_FOLDERS,
    CompanyFolderService,
    clean_folder_label,
    clean_folder_role,
)
from invoice_hub.services.company_registry import (
    STANDARD_SUBDIRS,
    CompanyRegistryError,
    detect_subdir_options,
)
from invoice_hub.services.dossier import INTERNAL_DOSSIER_DIRS
from invoice_hub.storage import atomic_write_json
from invoice_hub.targets.companies import path_key


def _error(message: str, code: str = "COMPANY_DETECT_INVALID", status: int = 422):
    return CompanyRegistryError(code, message, status_code=status)


def _file_preview(root: Path) -> dict:
    """Count visible formats in one bounded pass. No document parsing during detection."""
    pending = [root]
    formats: Counter[str] = Counter()
    visited = 0
    unknown: dict = {"file_count": None, "formats": {}}
    deadline = time.monotonic() + 2
    try:
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    visited += 1
                    if visited > 20000 or time.monotonic() > deadline:
                        return unknown
                    if entry.name.startswith((".", "~$")) or entry.is_symlink() or Path(entry.path).is_junction():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False):
                        suffix = Path(entry.name).suffix[1:].upper()
                        if suffix in {"JPG", "PNG", "JPEG", "WEBP", "BMP", "TIFF", "TIF"}:
                            suffix = "图片"
                        elif suffix not in {"PDF", "OFD", "XML", "XLS", "XLSX", "XLSM", "CSV"}:
                            suffix = "其他"
                        formats[suffix] += 1
    except OSError:
        return unknown
    return {"file_count": formats.total(), "formats": dict(sorted(formats.items()))}


class CompanyDetectionService:
    def __init__(self, registry):
        self.registry = registry
        self.directory = registry.registry_path.parent / "company-registrations"

    def _inspect(self, payload: object, *, include_counts: bool = False) -> tuple[dict, dict]:
        if not isinstance(payload, dict) or not isinstance(payload.get("root_dir"), str) or not payload["root_dir"].strip():
            raise _error("请选择已存在的公司资料夹。")
        root = self.registry._registered_root(payload["root_dir"].strip().strip('"').strip("'"))
        root_status = directory_entry(root)[0]
        detected, candidates = (detect_subdir_options(root) if root_status == "present" else
                                ({key: (label, "default") for key, (label, _) in STANDARD_SUBDIRS.items()}, {}))
        chosen = payload.get("subdirs", {})
        if not isinstance(chosen, dict):
            raise _error("子目录映射须为对象。")
        mappings = self.registry._clean_subdirs(chosen, {key: value[0] for key, value in detected.items()})
        for key, relative in mappings.items():
            if relative not in {detected[key][0], *candidates.get(key, [])}:
                raise _error("请选择本次检测列出的候选目录；其他路径请在登记后编辑映射。")
            detected[key] = (relative, "user" if key in chosen else detected[key][1])
        snapshots = {key: subdir_snapshot(root, value[0]) for key, value in detected.items()}
        candidate_ids = {key: {name: subdir_snapshot(root, name) for name in names} for key, names in candidates.items()}
        # Discover additional direct subfolders not claimed by the six standard slots so the
        # import wizard can register them as custom folders in one pass without moving files.
        extra_names: list[str] = []
        internal: list[str] = []
        if root_status == "present":
            mapped_folded = [rel.casefold() for rel in mappings.values()]
            try:
                for entry in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
                    name = entry.name
                    if name.startswith(".") or (len(extra_names) >= MAX_CUSTOM_FOLDERS and name not in INTERNAL_DOSSIER_DIRS):
                        continue
                    if directory_entry(entry)[0] != "present":
                        continue
                    if name in INTERNAL_DOSSIER_DIRS:
                        internal.append(name)
                        continue
                    folded = name.casefold()
                    if any(folded == other or folded.startswith(other + "/") or other.startswith(folded + "/") for other in mapped_folded):
                        continue
                    extra_names.append(name)
            except OSError:
                extra_names = []
        extra_identities = {name: subdir_snapshot(root, name) for name in extra_names}

        # 只有检测页展示格式统计。比较一个候选或确认登记时仅复核各目录身份，
        # 避免每次都重新递归枚举无关资料；计数从不参与登记授权。
        def preview_files(relative: str, present: bool = True) -> dict:
            if present and include_counts:
                return _file_preview(root / relative)
            return {"file_count": None, "formats": {}}

        subdirs = []
        for key, (label, _) in STANDARD_SUBDIRS.items():
            relative = detected[key][0]
            status = next(reversed(snapshots[key].values()))[0]
            preview = preview_files(relative, status == "present")
            subdirs.append({"key": key, "label": label, "relative_path": relative, "path": str(root / relative),
                            "status": status, **preview, "candidates": candidates.get(key, []),
                            "selection_required": len(candidates.get(key, [])) > 1 and detected[key][1] == "default",
                            "suggested_action": {"present": "keep", "missing": "create"}.get(status, "blocked")})
        extra_folders = [
            {
                "relative_path": name,
                "path": str(root / name),
                "label": name,
                "suggested_role": CompanyFolderService._suggest_role(name),
                **preview_files(name),
            }
            for name in extra_names
        ]
        if (snapshots != {key: subdir_snapshot(root, value[0]) for key, value in detected.items()}
                or candidate_ids != {key: {name: subdir_snapshot(root, name) for name in names} for key, names in candidates.items()}
                or extra_identities != {name: subdir_snapshot(root, name) for name in extra_names}):
            raise _error("检测期间目录已变化，请重新检测。", "COMPANY_PLAN_STALE", 409)
        # Bind identities, not just names. Counts are informational and never authorize mkdir.
        # The user's choice and every offered candidate bind the plan. A same-name
        # replacement must invalidate registration rather than silently select new data.
        binding = {
            "root": str(root),
            "subdirs": mappings,
            "identities": snapshots,
            "candidates": candidate_ids,
            "extra_identities": extra_identities,
        }
        plan_hash = hashlib.sha256(json.dumps(binding, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        return {
            "ok": True,
            "root_status": root_status,
            "subdirs": subdirs,
            "internal_folders": internal,
            "extra_folders": extra_folders,
            "plan_hash": plan_hash,
        }, binding

    def detect(self, payload: object) -> dict:
        with self.registry._lock:
            preview, binding = self._inspect(payload, include_counts=True)
            if preview["root_status"] != "present":
                return preview
            # 清单保存规范路径。仅规范化本次输入（如 macOS 的 /var 别名），不遍历其它公司磁盘。
            # 命中时展示用户已保存的映射，不能用本次名称推断覆盖。
            target = path_key(Path(binding["root"]))
            for company in self.registry._load()["companies"]:
                if str(self.registry._registered_root(company["root_dir"])).casefold() == target:
                    preview["registered_company"] = {"name": company["name"], "subdirs": company["subdirs"]}
                    break
            return preview

    def coverage(self, payload: object) -> dict:
        """Read a single offered candidate. Never accept an arbitrary child path."""
        from invoice_hub.services.company_bank import (
            BankFlowReader,
            build_bank_ledger,
            list_files,
        )
        from invoice_hub.services.company_bank_layouts import BankLayoutService
        from invoice_hub.services.company_deduction import (
            DeductionListReader,
            statistics_pdfs,
        )

        if not isinstance(payload, dict) or payload.get("key") not in ("bank_flow_dir", "input_deduction_dir"):
            raise _error("请选择流水或抵扣来源。")
        key, name = payload["key"], payload.get("candidate")
        _, binding = self._inspect({"root_dir": payload.get("root_dir")})
        choices = binding["candidates"].get(key, {})
        if not isinstance(name, str) or name not in choices:
            raise _error("候选目录已变化，请重新检测。")
        root = Path(binding["root"])
        folder = root / name
        before = choices[name]
        if not before or any(entry[0] != "present" for entry in before.values()):
            raise _error("候选目录不可用。")
        suffixes = (".pdf", ".xlsx", ".csv") if key == "bank_flow_dir" else (".pdf", ".xlsx")
        files, complete = list_files(folder, suffixes)
        if not complete:
            raise _error("目录读取不完整，请缩小检查范围。")
        result: dict = {"files": len(files), "months": {}, "names": []}
        if key == "bank_flow_dir":
            # Match the ledger reader. Only a registered folder inherits that
            # company's approved layouts. New candidates get no inferred mapping.
            layouts = BankLayoutService(self.registry)
            read = BankFlowReader(layouts.discover, cache_context=layouts.cache_revision).read(folder)
            if not read.complete or read.data is None:
                raise _error("对账单读取不完整。")
            book = build_bank_ledger(read.data)
            result.update(names=sorted({a["account_name"] for a in book["accounts"] if a["account_name"]}),
                          months={p["period"]: p["rows"] for p in book["periods"] if p["opening"] is not None or p["rows"]},
                          statements=book["sources"]["statements"],
                          unrecognized=len(book["sources"]["unrecognized"]),
                          balanced=book["checks_ok"] if book["accounts"] else None,
                          receipts=book["sources"]["receipts"], issues=[i["message"] for i in book["issues"]][:5])
        else:
            lists = DeductionListReader().read(folder)
            if not lists.complete or lists.data is None:
                raise _error("抵扣清单读取不完整。")
            result["statistics"] = statistics_pdfs(folder, [Path(path) for path in sorted(files)])
            result.update(names=sorted({x.taxpayer_name for x in lists.data.lists if x.taxpayer_name}),
                          empty=sum(not x.period for x in lists.data.lists),
                          unrecognized=len(lists.data.unrecognized),
                          pdf=sum(path.lower().endswith(".pdf") for path in files))
            for item in lists.data.lists:
                if item.period:
                    result["months"][item.period] = result["months"].get(item.period, 0) + len(item.rows)
        if subdir_snapshot(root, name) != before or list_files(folder, suffixes) != (files, True):
            raise _error("核对期间目录变化，请重新检查。", "COMPANY_PLAN_STALE", 409)
        return result

    def _path(self, plan_hash: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", plan_hash):
            raise _error("登记任务不存在。", "COMPANY_REGISTRATION_NOT_FOUND", 404)
        return self.directory / f"{plan_hash}.json"

    def _save(self, job: dict) -> None:
        path = self._path(job["plan_hash"])
        atomic_write_json(path, job)
        if os.name != "nt":
            descriptor = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

    def get(self, plan_hash: str) -> dict:
        path = self._path(plan_hash)
        with self.registry._lock:
            if not path.exists():
                if path.with_suffix(".started").exists():
                    return {"ok": True, "plan_hash": plan_hash, "state": "unknown", "created": [], "message": "登记结果待核对，不会重复执行。"}
                raise _error("登记任务不存在。", "COMPANY_REGISTRATION_NOT_FOUND", 404)
            try:
                if path.is_symlink() or path.stat().st_size > 65536:
                    raise ValueError()
                job = json.loads(path.read_text(encoding="utf-8"))
                if (not isinstance(job, dict) or job.get("plan_hash") != plan_hash
                        or job.get("state") not in {"creating", "registering", "completed", "failed"}
                        or not isinstance(job.get("created"), list)
                        or any(key not in STANDARD_SUBDIRS for key in job["created"])
                        or not isinstance(job.get("result", {}), dict)):
                    raise ValueError()
            except (ValueError, OSError, TypeError):
                raise _error("登记记录损坏，已保留并停止执行。", "COMPANY_REGISTRATION_CORRUPT", 409) from None
            if job["state"] in {"creating", "registering"}:
                job.update(state="unknown", message="登记结果待核对，不会重复执行。")
            return {"ok": True, **job.get("result", {}), **job}

    def register(self, payload: dict) -> dict:
        plan_hash = str(payload.get("plan_hash") or "")
        path = self._path(plan_hash)
        request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.registry._lock:
            # Persisted intent wins even if mkdir changed the subsequent detection hash.
            if path.exists() or path.with_suffix(".started").exists():
                previous = self.get(plan_hash)
                if previous.get("state") == "failed":
                    # "failed" is only recorded before the registry write, so the plan may run
                    # again; keep the old record beside it instead of overwriting it.
                    path.rename(path.with_name(f"{plan_hash}.failed-{time.time_ns()}.json"))
                    path.with_suffix(".started").unlink(missing_ok=True)
                elif previous.get("request_hash") and previous["request_hash"] != request_hash:
                    raise _error("此检测计划已有登记任务，请查询原结果。", "COMPANY_REGISTRATION_CONFLICT", 409)
                else:
                    return previous
            registry = self.registry._load()
            self.registry._check_revision(registry, payload)
            preview, binding = self._inspect(payload)
            if plan_hash != preview["plan_hash"] or preview["root_status"] != "present":
                raise _error("目录状态已变化，请重新检测后确认。", "COMPANY_PLAN_STALE", 409)
            if any(item["selection_required"] for item in preview["subdirs"]):
                raise _error("同类目录有多个候选，请先明确选择，再登记。")
            keys = payload.get("create_missing", [])
            if not isinstance(keys, list) or any(not isinstance(key, str) or key not in STANDARD_SUBDIRS for key in keys) or len(set(keys)) != len(keys):
                raise _error("补建目录列表无效。")
            available = {item["key"] for item in preview["subdirs"] if item["suggested_action"] == "create"}
            if not set(keys) <= available:
                raise _error("只允许勾选检测为缺失的目录。")
            raw_extra = payload.get("import_extra_folders", [])
            if not isinstance(raw_extra, list) or len(raw_extra) > MAX_CUSTOM_FOLDERS:
                raise _error("顺带导入的其它子目录格式无效。")
            allowed_extra = binding.get("extra_identities") or {}
            extra_by_rel = {item["relative_path"]: item for item in preview.get("extra_folders", [])}
            import_custom: list[dict[str, str]] = []
            seen_extra: set[str] = set()
            for idx, item in enumerate(raw_extra):
                if not isinstance(item, dict):
                    raise _error("顺带导入的子目录条目格式错误。")
                rel = str(item.get("relative_path") or "").strip()
                if rel not in allowed_extra or rel in seen_extra:
                    raise _error("只允许导入本次检测发现的其它子目录。")
                seen_extra.add(rel)
                default_meta = extra_by_rel.get(rel) or {}
                label = clean_folder_label(item.get("label") or default_meta.get("label") or rel, f"import_extra_folders.{idx}.label")
                role = clean_folder_role(item.get("role") or default_meta.get("suggested_role") or "general", f"import_extra_folders.{idx}.role")
                import_custom.append({"label": label, "relative_path": rel, "role": role})
            # Validate all registration fields before the first filesystem effect.
            self.registry._clean_name(payload.get("name"), registry, None)
            self.registry._clean_root(payload["root_dir"], registry, None)
            from invoice_hub.services.company_registry import (
                MAX_COMPANIES,
                clean_accounting_standard,
                clean_industry,
                clean_region_code,
                clean_taxpayer_periods,
            )
            clean_taxpayer_periods(payload.get("taxpayer_periods"))
            clean_region_code(payload.get("region_code"))
            clean_accounting_standard(payload.get("accounting_standard"))
            clean_industry(payload.get("industry"))
            if len(registry["companies"]) >= MAX_COMPANIES:
                raise _error("公司清单已达到数量上限。")
            self.directory.mkdir(parents=True, exist_ok=True)
            try:
                with path.with_suffix(".started").open("x", encoding="utf-8") as stream:
                    stream.write(plan_hash)
                    stream.flush()
                    os.fsync(stream.fileno())
            except FileExistsError:
                return self.get(plan_hash)
            job: dict = {"plan_hash": plan_hash, "request_hash": request_hash, "state": "creating", "created": [], "message": "", "in_progress": ""}
            self._save(job)
            root = Path(binding["root"])
            observed = {}
            for snapshot in binding["identities"].values():
                observed.update(snapshot)
            try:
                for key in keys:
                    relative = binding["subdirs"][key]
                    job["in_progress"] = key
                    self._save(job)
                    create_empty_subdir(root, relative, observed)
                    job["created"].append(key)
                    job["in_progress"] = ""
                    self._save(job)
                for relative in binding["subdirs"].values():
                    current = subdir_snapshot(root, relative)
                    if any(current[prefix] != observed[prefix] for prefix in current):
                        raise _error("目录身份已变化，已创建目录保留，请核对。")
                for extra in import_custom:
                    rel = extra["relative_path"]
                    if subdir_snapshot(root, rel) != allowed_extra[rel]:
                        raise _error("待导入子目录身份已变化，请重新检测后再登记。", "COMPANY_PLAN_STALE", 409)
                job["state"] = "registering"
                self._save(job)
                create_body = {
                    key: value
                    for key, value in payload.items()
                    if key not in {"plan_hash", "create_missing", "import_extra_folders", "custom_folders"}
                }
                create_body["subdirs"] = binding["subdirs"]
                if import_custom:
                    create_body["custom_folders"] = import_custom
                result = self.registry.create_company(create_body)
                job.update(state="completed", result=result, company=result["company"])
                self._save(job)
            except (OSError, CompanyRegistryError) as exc:
                # Registration/event failures may have committed the registry. Keep this
                # stage unknown rather than allowing another registration or mkdir replay.
                if job["state"] != "registering":
                    job.update(state="failed", message=f"创建中止：{type(exc).__name__}；已创建目录保留。")
                    self._save(job)
                else:
                    return self.get(plan_hash)
            return {"ok": True, **job.get("result", {}), **job}
