"""Global external-Agent tax KB interpretation notes stored as UTF-8 Markdown files (TAX-01 K1.5 & TAX-02).

Notes live under ``runtime/local_state/tax_kb/notes/<note_id>.md`` and are physically
isolated from ``cache.sqlite`` so clearing the bounded document cache never deletes notes.
Zero external YAML dependencies are used; both YAML Frontmatter (written by the REST/Vue
``TaxKnowledgeNotesStore``) and JSON Frontmatter (a strict YAML 1.2 subset written by the
MCP approval ``TaxKnowledgeNotes`` store) are mutually readable and interoperable on the
same ``notes/`` directory while preserving ``approval_ids`` receipts across edits.
"""
from __future__ import annotations

import json
import os
import re
import stat
import sys
import tempfile
import threading
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

from invoice_hub.platform.trash import move_to_trash
from invoice_hub.services.tax_kb_providers import QueryRejected, check_outbound_query
from invoice_hub.storage.tax_kb_cache import AUTHORITY_LEVELS, EFFECTIVE_STATUSES

NOTE_SCHEMA = "invoicehub.tax_kb.note/1"
FORMAT = NOTE_SCHEMA
MAX_NOTE_BYTES = 512 * 1024
MCP_MAX_NOTE_BYTES = 256 * 1024
NOTE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
NOTE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{1,63}\Z")
DOC_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$")
REGION_PATTERN = re.compile(r"^\d{6}$")
AUTHOR_KINDS = ("external_agent", "user")
AGENT_SOURCES = ("workbuddy", "codex", "claude_code", "manual", "other")
NOTE_REVIEW_STATUSES = ("ai_draft", "human_reviewed")


class TaxKnowledgeNoteError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 422, **extra) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code, self.extra = code, message, status_code, extra


class TaxNoteError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 422, **extra) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code, self.extra = code, message, status_code, extra


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_link(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return stat.S_ISLNK(info.st_mode) or (hasattr(path, "is_junction") and path.is_junction())


def _safe_note_id(value: object, *, allow_slug_from: str | None = None) -> str:
    if isinstance(value, str) and value.strip():
        candidate = value.strip().lower()
        if not NOTE_ID_PATTERN.fullmatch(candidate):
            raise TaxKnowledgeNoteError(
                "TAX_KB_NOTE_ID_INVALID",
                "note_id 仅允许 2–64 位小写字母、数字、下划线或短横线，且须以字母或数字开头。",
            )
        return candidate
    if allow_slug_from is not None:
        raw = re.sub(r"[^a-z0-9_-]+", "-", allow_slug_from.lower()).strip("-_")
        if len(raw) >= 2 and NOTE_ID_PATTERN.fullmatch(raw[:40]):
            return raw[:40]
        return f"note-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    raise TaxKnowledgeNoteError("TAX_KB_NOTE_ID_INVALID", "note_id 不能为空。")


def _parse_scalar(raw: str) -> object:
    text = raw.strip()
    if not text or text in ("null", "~", "Null", "NULL"):
        return ""
    if text in ("true", "True"):
        return True
    if text in ("false", "False"):
        return False
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        if text.startswith('"'):
            try:
                return json.loads(text)
            except ValueError:
                return text[1:-1]
        return text[1:-1].replace("''", "'")
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        try:
            loaded = json.loads(text)
            if isinstance(loaded, list):
                return loaded
        except ValueError:
            pass
        return [str(_parse_scalar(part)) for part in inner.split(",") if part.strip()]
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _dump_scalar(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps("" if value is None else str(value), ensure_ascii=False)


def parse_note_markdown(raw_text: str) -> tuple[dict, str]:
    """Parse ``---\\nYAML or JSON\\n---\\n<body>`` without PyYAML. Rejects malformed headers."""
    text = str(raw_text or "").replace("\r\n", "\n")
    if text.startswith("\ufeff"):
        text = text[1:]
    if not text.startswith("---\n"):
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记文件缺少标准 YAML Frontmatter（需以 --- 开头）。")
    lines = text.split("\n")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记 YAML Frontmatter 未以 --- 闭合。")

    fm_lines = lines[1:end_idx]
    fm_raw = "\n".join(fm_lines).strip()
    body_md = "\n".join(lines[end_idx + 1 :]).lstrip("\n").rstrip()

    # Interop: JSON is a strict YAML 1.2 subset (written by MCP TaxKnowledgeNotes).
    if fm_raw.startswith("{"):
        try:
            loaded = json.loads(fm_raw)
        except json.JSONDecodeError:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记 JSON Frontmatter 格式无效。") from None
        if not isinstance(loaded, dict):
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记 Frontmatter 须为键值对象。")
        meta: dict[str, object] = dict(loaded)
        if "schema" not in meta and meta.get("format"):
            meta["schema"] = meta["format"]
        if "format" not in meta and meta.get("schema"):
            meta["format"] = meta["schema"]
        return meta, body_md

    meta = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line[0].isspace():
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", f"Frontmatter 第 {i + 2} 行存在意外缩进。")
        if ":" not in line:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", f"Frontmatter 第 {i + 2} 行缺少键值分隔符。")
        key, _, rest = line.partition(":")
        key = key.strip()
        if not key:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "Frontmatter 存在空键名。")
        rest_stripped = rest.strip()
        if rest_stripped:
            meta[key] = _parse_scalar(rest_stripped)
            i += 1
            continue

        # Block list (scalar items `- foo` or object items `- doc_id: ...`).
        items: list[object] = []
        i += 1
        while i < len(fm_lines):
            sub = fm_lines[i]
            if not sub.strip() or sub.lstrip().startswith("#"):
                i += 1
                continue
            if not sub[0].isspace() and not sub.startswith("-"):
                break
            stripped = sub.lstrip()
            if not stripped.startswith("-"):
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", f"Frontmatter 字段 {key} 列表项缩进无效。")
            after_dash = stripped[1:].strip()
            if ":" in after_dash and not (after_dash.startswith('"') or after_dash.startswith("'")):
                obj: dict[str, object] = {}
                sub_k, _, sub_v = after_dash.partition(":")
                obj[sub_k.strip()] = _parse_scalar(sub_v)
                i += 1
                while i < len(fm_lines):
                    cont = fm_lines[i]
                    if not cont.strip() or cont.lstrip().startswith("#"):
                        i += 1
                        continue
                    if cont.lstrip().startswith("-") or (cont and not cont[0].isspace()):
                        break
                    if ":" not in cont:
                        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", f"Frontmatter 对象 {key} 子字段格式无效。")
                    ck, _, cv = cont.strip().partition(":")
                    obj[ck.strip()] = _parse_scalar(cv)
                    i += 1
                items.append(obj)
            else:
                items.append(_parse_scalar(after_dash))
                i += 1
        meta[key] = items

    if "schema" not in meta and meta.get("format"):
        meta["schema"] = meta["format"]
    if "format" not in meta and meta.get("schema"):
        meta["format"] = meta["schema"]
    return meta, body_md


def dump_note_markdown(meta: dict, body_md: str) -> str:
    """Serialize normalized metadata + Markdown body deterministically."""
    lines = [
        "---",
        f"schema: {_dump_scalar(meta['schema'])}",
        f"note_id: {_dump_scalar(meta['note_id'])}",
        f"title: {_dump_scalar(meta['title'])}",
        f"created_at: {_dump_scalar(meta['created_at'])}",
        f"updated_at: {_dump_scalar(meta['updated_at'])}",
        f"revision: {int(meta['revision'])}",
        f"author_kind: {_dump_scalar(meta['author_kind'])}",
        f"agent_source: {_dump_scalar(meta['agent_source'])}",
        f"model_version: {_dump_scalar(meta['model_version'])}",
        f"review_status: {_dump_scalar(meta['review_status'])}",
        f"tax_tags: {json.dumps(meta['tax_tags'], ensure_ascii=False)}",
        f"region_code: {_dump_scalar(meta['region_code'])}",
    ]
    approval_ids = [str(item).strip() for item in (meta.get("approval_ids") or []) if str(item).strip()]
    if approval_ids:
        lines.append(f"approval_ids: {json.dumps(approval_ids, ensure_ascii=False)}")
    related = meta.get("related_docs") or []
    if not related:
        lines.append("related_docs: []")
    else:
        lines.append("related_docs:")
        for item in related:
            lines.append(f"  - doc_id: {_dump_scalar(item['doc_id'])}")
            lines.append(f"    doc_no: {_dump_scalar(item.get('doc_no') or '')}")
            lines.append(f"    authority_level: {_dump_scalar(item.get('authority_level') or 'A_STATUTE')}")
            lines.append(f"    title: {_dump_scalar(item.get('title') or '')}")
            lines.append(f"    source_content_hash: {_dump_scalar(item.get('source_content_hash') or '')}")
            lines.append(f"    source_effective_status: {_dump_scalar(item.get('source_effective_status') or 'UNKNOWN')}")
    lines.append("---")
    lines.append("")
    lines.append(body_md.rstrip())
    return "\n".join(lines) + "\n"


def _clean_related_docs(raw: object) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > 50:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "related_docs 必须是数组且不超过 50 项。")
    cleaned: list[dict] = []
    seen: set[str] = set()
    for entry in raw:
        if isinstance(entry, str):
            doc_id = entry.strip()
            entry_dict: dict[str, object] = {"doc_id": doc_id}
        elif isinstance(entry, dict):
            entry_dict = entry
            doc_id = str(entry.get("doc_id") or "").strip()
        else:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "related_docs 每项格式无效。")
        if not DOC_ID_PATTERN.fullmatch(doc_id):
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", f"关联文档 doc_id 格式无效：{doc_id or '空'}。")
        if doc_id in seen:
            continue
        seen.add(doc_id)
        authority = str(entry_dict.get("authority_level") or "A_STATUTE").strip() or "A_STATUTE"
        if authority not in AUTHORITY_LEVELS:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "关联文档 authority_level 无效。")
        eff = str(
            entry_dict.get("source_effective_status")
            or entry_dict.get("effective_status")
            or "UNKNOWN"
        ).strip() or "UNKNOWN"
        if eff not in EFFECTIVE_STATUSES:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "关联文档 source_effective_status 无效。")
        content_hash = str(
            entry_dict.get("source_content_hash")
            or entry_dict.get("content_hash")
            or ""
        ).strip()[:128] or ""
        cleaned.append({
            "doc_id": doc_id,
            "doc_no": str(entry_dict.get("doc_no") or "").strip()[:200] or None,
            "authority_level": authority,
            "title": str(entry_dict.get("title") or "").strip()[:500] or "",
            "source_content_hash": content_hash,
            "source_effective_status": eff,
        })
    return cleaned


def clean_note_payload(raw: dict, *, existing: dict | None = None, stamp: str) -> tuple[dict, str]:
    """Validate and normalize note metadata and Markdown body."""
    if not isinstance(raw, dict):
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记内容格式无效。")
    schema = str(
        raw.get("schema")
        or raw.get("format")
        or (existing or {}).get("schema")
        or NOTE_SCHEMA
    ).strip()
    if schema != NOTE_SCHEMA:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", f"不支持的笔记 schema：{schema}。")
    title = str(raw.get("title") if "title" in raw else (existing or {}).get("title") or "").strip()
    if not title or len(title) > 200 or "\x00" in title or "\n" in title:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记标题须为 1–200 字的单行文本。")
    body_md = str(raw.get("body_md") if "body_md" in raw else (existing or {}).get("body_md") or "").strip()
    if not body_md or "\x00" in body_md:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记 Markdown 正文不能为空。")

    note_id = existing["note_id"] if existing else _safe_note_id(raw.get("note_id"), allow_slug_from=title)
    author_kind = str(raw.get("author_kind") or (existing or {}).get("author_kind") or "external_agent").strip()
    if author_kind not in AUTHOR_KINDS:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "author_kind 只能是 external_agent 或 user。")
    agent_source = str(raw.get("agent_source") or (existing or {}).get("agent_source") or (
        "manual" if author_kind == "user" else "workbuddy"
    )).strip()
    if agent_source not in AGENT_SOURCES:
        agent_source = "other"
    model_version = str(raw.get("model_version") if "model_version" in raw else (existing or {}).get("model_version") or "").strip()[:100]
    review_status = str(raw.get("review_status") or (existing or {}).get("review_status") or "ai_draft").strip()
    if review_status not in NOTE_REVIEW_STATUSES:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "review_status 只能是 ai_draft 或 human_reviewed。")

    raw_tags = raw.get("tax_tags") if "tax_tags" in raw else (existing or {}).get("tax_tags") or []
    if not isinstance(raw_tags, list) or len(raw_tags) > 20 or not all(isinstance(t, str) and 0 < len(t.strip()) <= 30 for t in raw_tags):
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "tax_tags 必须是最多 20 项的短文本数组。")
    tax_tags = sorted({t.strip() for t in raw_tags})

    region_code = str(raw.get("region_code") if "region_code" in raw else (existing or {}).get("region_code") or "000000").strip() or "000000"
    if not REGION_PATTERN.fullmatch(region_code):
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "region_code 必须是 6 位数字。")

    related_raw = raw.get("related_docs") if "related_docs" in raw else (existing or {}).get("related_docs") or []
    related_docs = _clean_related_docs(related_raw)

    approval_ids = [
        str(item).strip()
        for item in (raw.get("approval_ids") if "approval_ids" in raw else (existing or {}).get("approval_ids") or [])
        if str(item).strip()
    ]

    created_at = str((existing or {}).get("created_at") or raw.get("created_at") or stamp).strip() or stamp
    revision = int((existing or {}).get("revision") or 0) + 1
    meta = {
        "schema": NOTE_SCHEMA,
        "note_id": note_id,
        "title": title,
        "created_at": created_at,
        "updated_at": stamp,
        "revision": revision,
        "author_kind": author_kind,
        "agent_source": agent_source,
        "model_version": model_version,
        "review_status": review_status,
        "tax_tags": tax_tags,
        "region_code": region_code,
        "related_docs": related_docs,
    }
    if approval_ids:
        meta["approval_ids"] = approval_ids
    serialized = dump_note_markdown(meta, body_md)
    if len(serialized.encode("utf-8")) > MAX_NOTE_BYTES:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_TOO_LARGE", "单篇全局解读笔记超过 512 KiB 上限。", 413)
    return meta, body_md


def _default_trash(path: Path) -> str:
    try:
        move_to_trash(path)
        return "trashed"
    except OSError:
        # Linux / headless containers may lack a native recycle bin; only remove verified files inside runtime notes/.
        path.unlink()
        return "deleted"


def _trash_only(path: Path) -> str:
    """User company-folder notes must never silently fall back to permanent unlink."""
    try:
        move_to_trash(path)
        return "trashed"
    except OSError:
        raise TaxKnowledgeNoteError(
            "TAX_KB_NOTE_TRASH_UNAVAILABLE",
            "系统回收站不可用，已拒绝永久删除公司资料夹内的解读笔记。",
            409,
        ) from None


_MACOS_ROOT_ALIASES = frozenset({Path("/tmp"), Path("/var"), Path("/etc")})


class TaxKnowledgeNotesStore:
    """Thread-safe file store for global or company-folder tax KB Markdown notes (REST/Vue K1.5)."""

    def __init__(
        self,
        notes_dir: Path,
        *,
        now: Callable[[], datetime] | None = None,
        trash_fn: Callable[[Path], str] | None = None,
        allow_unlink_fallback: bool = True,
        scope_label: str = "全局解读笔记",
    ) -> None:
        self.notes_dir = Path(notes_dir)
        self._now = now or (lambda: datetime.now(UTC))
        self._trash_fn = trash_fn or (_default_trash if allow_unlink_fallback else _trash_only)
        self._scope_label = scope_label
        self._lock = threading.RLock()

    def _stamp(self) -> str:
        return _iso(self._now())

    def _check_safe_ancestors(self) -> None:
        for ancestor in reversed(list(self.notes_dir.parents)):
            if sys.platform == "darwin" and ancestor in _MACOS_ROOT_ALIASES:
                continue
            if _is_link(ancestor):
                raise TaxKnowledgeNoteError(
                    "TAX_KB_NOTE_PATH_UNSAFE", f"{self._scope_label}父目录包含符号链接，拒绝访问。", 500
                )

    def _ensure_safe_dir(self, *, create: bool) -> Path | None:
        # Check links BEFORE exists() so dangling symlinks/junctions are rejected rather than
        # treated as missing or passed to mkdir(). Also re-verify ancestors even if notes_dir exists.
        self._check_safe_ancestors()
        if _is_link(self.notes_dir):
            raise TaxKnowledgeNoteError(
                "TAX_KB_NOTE_PATH_UNSAFE", f"{self._scope_label}目录路径不安全（存在符号链接或联接）。", 500
            )
        if self.notes_dir.exists():
            if not self.notes_dir.is_dir():
                raise TaxKnowledgeNoteError(
                    "TAX_KB_NOTE_PATH_UNSAFE", f"{self._scope_label}目录路径不安全（非目录）。", 500
                )
            return self.notes_dir
        if not create:
            return None
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        return self.notes_dir

    def _resolve_target(self, note_id: str, *, create_dir: bool) -> Path:
        clean_id = _safe_note_id(note_id)
        directory = self._ensure_safe_dir(create=create_dir)
        if directory is None:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", f"没有找到这篇{self._scope_label}。", 404)
        candidate = directory / f"{clean_id}.md"
        if _is_link(candidate):
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_PATH_UNSAFE", "拒绝读写符号链接笔记文件。", 403)
        if candidate.resolve(strict=False).parent != directory.resolve(strict=False):
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_PATH_UNSAFE", "笔记路径越界，已拒绝。", 403)
        return candidate

    def _read_file(self, path: Path) -> dict:
        if _is_link(path) or not path.is_file():
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_PATH_UNSAFE", "拒绝读取非法笔记条目。", 403)
        raw_bytes = path.read_bytes()
        if len(raw_bytes) > MAX_NOTE_BYTES:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_TOO_LARGE", "笔记文件超过 512 KiB 上限。", 422)
        raw_markdown = raw_bytes.decode("utf-8")
        meta, body_md = parse_note_markdown(raw_markdown)
        file_id = path.stem
        if meta.get("note_id") != file_id:
            meta["note_id"] = _safe_note_id(file_id)
        rev_raw = meta.get("revision")
        revision = int(rev_raw) if isinstance(rev_raw, int) and rev_raw >= 1 else 1
        record = {
            "schema": str(meta.get("schema") or meta.get("format") or NOTE_SCHEMA),
            "note_id": file_id,
            "title": str(meta.get("title") or file_id).strip(),
            "created_at": str(meta.get("created_at") or "").strip(),
            "updated_at": str(meta.get("updated_at") or "").strip(),
            "revision": revision,
            "author_kind": str(meta.get("author_kind") or "external_agent"),
            "agent_source": str(meta.get("agent_source") or meta.get("source") or "workbuddy"),
            "model_version": str(meta.get("model_version") or ""),
            "review_status": str(meta.get("review_status") or "ai_draft"),
            "tax_tags": [str(item).strip() for item in (meta.get("tax_tags") or []) if str(item).strip()],
            "region_code": str(meta.get("region_code") or "000000"),
            "related_docs": _clean_related_docs(meta.get("related_docs") or []),
            "body_md": body_md,
            "raw_markdown": raw_markdown,
            "byte_size": len(raw_bytes),
        }
        if meta.get("approval_ids"):
            record["approval_ids"] = [str(item).strip() for item in meta["approval_ids"] if str(item).strip()]
        return record

    def _atomic_write(self, target: Path, content: str) -> None:
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.stem}-", suffix=".tmp", dir=target.parent)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            if _is_link(target):
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_PATH_UNSAFE", "拒绝写入符号链接目标。", 403)
            os.replace(tmp_path, target)
        finally:
            with suppress(FileNotFoundError):
                tmp_path.unlink()

    def list_notes(self) -> tuple[list[dict], int]:
        """Return ``(valid_notes, corrupt_count)`` sorted by ``updated_at`` descending."""
        with self._lock:
            directory = self._ensure_safe_dir(create=False)
            if directory is None:
                return [], 0
            records: list[dict] = []
            corrupt_count = 0
            for path in sorted(directory.iterdir()):
                if path.name.startswith(".") or path.suffix.lower() != ".md":
                    continue
                if _is_link(path) or not NOTE_ID_PATTERN.fullmatch(path.stem):
                    corrupt_count += 1
                    continue
                try:
                    records.append(self._read_file(path))
                except (TaxKnowledgeNoteError, UnicodeDecodeError, OSError):
                    corrupt_count += 1
            records.sort(key=lambda item: (item["updated_at"], item["note_id"]), reverse=True)
            return records, corrupt_count

    def get_note(self, note_id: str) -> dict:
        with self._lock:
            target = self._resolve_target(note_id, create_dir=False)
            if not target.exists():
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", f"没有找到这篇{self._scope_label}。", 404)
            try:
                return self._read_file(target)
            except (UnicodeDecodeError, TaxKnowledgeNoteError) as exc:
                if isinstance(exc, TaxKnowledgeNoteError):
                    raise
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_CORRUPT", "笔记文件编码损坏，请先手工核对后再处理。", 422) from None

    def create_note(self, payload: dict) -> dict:
        with self._lock:
            merged = dict(payload)
            if isinstance(payload.get("raw_markdown"), str) and payload["raw_markdown"].strip():
                parsed_meta, parsed_body = parse_note_markdown(payload["raw_markdown"])
                merged = {
                    **parsed_meta,
                    **{k: v for k, v in payload.items() if k != "raw_markdown" and v is not None},
                    "body_md": payload.get("body_md") or parsed_body,
                }
            meta, body_md = clean_note_payload(merged, existing=None, stamp=self._stamp())
            target = self._resolve_target(meta["note_id"], create_dir=True)
            if target.exists():
                raise TaxKnowledgeNoteError(
                    "TAX_KB_NOTE_EXISTS",
                    f"笔记编号 {meta['note_id']} 已存在，请换一个编号或改为更新该笔记。",
                    409,
                    note_id=meta["note_id"],
                )
            serialized = dump_note_markdown(meta, body_md)
            self._atomic_write(target, serialized)
            return self._read_file(target)

    def update_note(self, note_id: str, payload: dict) -> dict:
        with self._lock:
            target = self._resolve_target(note_id, create_dir=False)
            if not target.exists():
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", f"没有找到这篇{self._scope_label}。", 404)
            # Refuse to silently overwrite a corrupted existing note file.
            try:
                existing = self._read_file(target)
            except (UnicodeDecodeError, TaxKnowledgeNoteError) as exc:
                if isinstance(exc, TaxKnowledgeNoteError) and exc.code != "TAX_KB_NOTE_INVALID":
                    raise
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_CORRUPT", "原笔记文件已损坏，已拒绝覆盖以防丢失内容。", 409) from None

            expected = payload.get("revision")
            if expected != existing["revision"]:
                raise TaxKnowledgeNoteError(
                    "TAX_KB_NOTE_REVISION_CONFLICT",
                    "笔记已被其他窗口修改，请刷新后重试。",
                    409,
                    revision=existing["revision"],
                )

            merged = dict(payload)
            if isinstance(payload.get("raw_markdown"), str) and payload["raw_markdown"].strip():
                parsed_meta, parsed_body = parse_note_markdown(payload["raw_markdown"])
                merged = {
                    **parsed_meta,
                    **{k: v for k, v in payload.items() if k not in ("raw_markdown", "revision") and v is not None},
                    "body_md": payload.get("body_md") or parsed_body,
                }
            meta, body_md = clean_note_payload(merged, existing=existing, stamp=self._stamp())
            serialized = dump_note_markdown(meta, body_md)
            self._atomic_write(target, serialized)
            return self._read_file(target)

    def delete_note(self, note_id: str, *, expected_revision: int | None = None) -> dict:
        with self._lock:
            target = self._resolve_target(note_id, create_dir=False)
            if not target.exists():
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", f"没有找到这篇{self._scope_label}。", 404)
            if expected_revision is not None:
                try:
                    existing = self._read_file(target)
                except (UnicodeDecodeError, TaxKnowledgeNoteError) as exc:
                    if isinstance(exc, TaxKnowledgeNoteError) and exc.code != "TAX_KB_NOTE_INVALID":
                        raise
                    raise TaxKnowledgeNoteError("TAX_KB_NOTE_CORRUPT", "原笔记文件已损坏，请先核对后再删除。", 409) from None
                if expected_revision != existing["revision"]:
                    raise TaxKnowledgeNoteError(
                        "TAX_KB_NOTE_REVISION_CONFLICT",
                        "笔记已被其他窗口修改，请刷新后再确认删除。",
                        409,
                        revision=existing["revision"],
                    )
            method = self._trash_fn(target)
            return {"note_id": _safe_note_id(note_id), "method": method}


class TaxKnowledgeNotes:
    """MCP TAX-02 proposal/approval note store sharing ``notes/*.md`` with ``TaxKnowledgeNotesStore``."""

    def __init__(self, root: Path, *, companies, cache):
        self.root = Path(root)
        self.companies = companies
        self.cache = cache
        self._lock = threading.RLock()

    def _safe_root(self) -> Path:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        root = self.root.resolve(strict=True)
        if root != self.root.absolute() and self.root.is_symlink():
            raise TaxNoteError("TAX_NOTE_UNSAFE_PATH", "笔记目录路径不安全。", 409)
        os.chmod(root, 0o700)
        return root

    @staticmethod
    def _note_id(value: str) -> str:
        if not isinstance(value, str) or not NOTE_ID.fullmatch(value):
            raise TaxNoteError("TAX_NOTE_INVALID_ID", "笔记编号无效。", 422)
        return value

    def _path(self, note_id: str) -> Path:
        root = self._safe_root()
        path = root / f"{self._note_id(note_id)}.md"
        if path.is_symlink() or path.parent.resolve() != root:
            raise TaxNoteError("TAX_NOTE_UNSAFE_PATH", "笔记路径不安全。", 409)
        return path

    def _guard(self, content: str) -> None:
        if self.companies is None:
            raise TaxNoteError("TAX_NOTE_GUARD_UNAVAILABLE", "公司清单不可读，已暂停笔记保存。", 503)
        try:
            names = [row.get("name", "") for row in self.companies.list_companies()["companies"]]
            check_outbound_query(content, names)
        except QueryRejected:
            raise TaxNoteError("TAX_NOTE_PII_REJECTED", "笔记包含公司或业务敏感信息，已拒绝保存。", 422) from None
        except TaxNoteError:
            raise
        except Exception:
            raise TaxNoteError("TAX_NOTE_GUARD_UNAVAILABLE", "公司清单不可读，已暂停笔记保存。", 503) from None

    @staticmethod
    def _parse(path: Path) -> dict:
        try:
            raw = path.read_text(encoding="utf-8")
            meta, body = parse_note_markdown(raw)
            fmt = meta.get("format") or meta.get("schema")
            if not isinstance(meta, dict) or fmt != FORMAT or not isinstance(body, str):
                raise ValueError
            normalized_refs = []
            for ref in meta.get("related_docs") or []:
                if isinstance(ref, dict) and ref.get("doc_id"):
                    normalized_refs.append({
                        "doc_id": str(ref["doc_id"]),
                        "content_hash": str(ref.get("content_hash") or ref.get("source_content_hash") or ""),
                        "effective_status": str(ref.get("effective_status") or ref.get("source_effective_status") or "UNKNOWN"),
                        "doc_no": ref.get("doc_no"),
                    })
            normalized_meta = {
                **meta,
                "format": FORMAT,
                "schema": FORMAT,
                "note_id": str(meta.get("note_id") or path.stem),
                "title": str(meta.get("title") or path.stem),
                "revision": int(meta.get("revision") or 1),
                "review_status": str(meta.get("review_status") or "ai_draft"),
                "related_docs": normalized_refs,
                "tax_tags": [str(tag) for tag in (meta.get("tax_tags") or [])],
            }
            return {"metadata": normalized_meta, "content_md": body.rstrip("\n")}
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError, TaxKnowledgeNoteError):
            raise TaxNoteError("TAX_NOTE_INVALID", "笔记文件无效或不可读取。", 409) from None

    def _stale_refs(self, related: list[dict]) -> list[dict]:
        stale = []
        for ref in related:
            current = self.cache.document(ref["doc_id"], touch=False)
            reasons = []
            if current is None:
                reasons.append("document_missing_from_cache")
            else:
                row = current["document"]
                ref_hash = ref.get("content_hash") or ref.get("source_content_hash") or ""
                ref_eff = ref.get("effective_status") or ref.get("source_effective_status") or ""
                if ref_hash and row["content_hash"] != ref_hash:
                    reasons.append("content_hash_changed")
                if row["effective_status"] in ("PARTIAL", "INVALID") or (ref_eff and row["effective_status"] != ref_eff):
                    reasons.append("effective_status_changed")
                if current.get("revision_alerts"):
                    reasons.append("revision_or_repeal_alert")
            if reasons:
                stale.append({"doc_id": ref["doc_id"], "reasons": reasons})
        return stale

    def _view(self, path: Path) -> dict:
        parsed = self._parse(path)
        meta = parsed["metadata"]
        related = meta.get("related_docs", [])
        return {**parsed, "stale_refs": self._stale_refs(related)}

    def list(self, *, q: str = "", doc_id: str = "", tax_tag: str = "", limit: int = 20) -> dict:
        if not 1 <= limit <= 20:
            raise TaxNoteError("TAX_NOTE_INVALID_QUERY", "limit 必须在 1–20 之间。")
        needle = (q or "").casefold()
        rows = []
        root = self._safe_root()
        for path in sorted(root.glob("*.md")):
            if path.is_symlink():
                continue
            item = self._view(path)
            meta, body = item["metadata"], item["content_md"]
            if doc_id and doc_id not in {ref["doc_id"] for ref in meta["related_docs"]}:
                continue
            if tax_tag and tax_tag not in meta.get("tax_tags", []):
                continue
            if needle and needle not in (meta.get("title", "") + " " + body).casefold():
                continue
            rows.append({
                "note_id": meta["note_id"], "title": meta["title"], "revision": meta["revision"],
                "review_status": meta["review_status"], "related_docs": meta["related_docs"],
                "stale_refs": item["stale_refs"], "summary": body[:240],
            })
            if len(rows) >= limit:
                break
        return {"items": rows, "limit": limit}

    def get(self, note_id: str) -> dict:
        path = self._path(note_id)
        if not path.is_file():
            raise TaxNoteError("TAX_NOTE_NOT_FOUND", "笔记不存在。", 404)
        return self._view(path)

    def propose(self, *, note_id: str, title: str, content_md: str, related_docs: list[dict],
                tax_tags: list[str] | None = None, expected_revision: int = 0) -> dict:
        note_id = self._note_id(note_id)
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise TaxNoteError("TAX_NOTE_INVALID", "笔记标题无效。")
        if not isinstance(content_md, str) or not content_md.strip() or len(content_md.encode("utf-8")) > MCP_MAX_NOTE_BYTES:
            raise TaxNoteError("TAX_NOTE_INVALID", "笔记正文为空或超出大小限制。")
        if not isinstance(related_docs, list) or len(related_docs) > 32:
            raise TaxNoteError("TAX_NOTE_INVALID", "关联法规列表无效。")
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise TaxNoteError("TAX_NOTE_INVALID", "笔记版本号无效。")
        if tax_tags is not None and (not isinstance(tax_tags, list) or len(tax_tags) > 20 or
                not all(isinstance(tag, str) and 0 < len(tag.strip()) <= 30 for tag in tax_tags)):
            raise TaxNoteError("TAX_NOTE_INVALID", "税种标签无效。")
        refs = []
        for ref in related_docs:
            if not isinstance(ref, dict) or not re.fullmatch(r"[0-9a-f]{24}", str(ref.get("doc_id", ""))):
                raise TaxNoteError("TAX_NOTE_INVALID", "关联法规编号无效。")
            current = self.cache.document(ref["doc_id"], touch=False)
            if current is None:
                raise TaxNoteError("TAX_NOTE_DOC_UNAVAILABLE", "关联法规未在本机缓存，无法安全确认版本。", 409)
            row = current["document"]
            refs.append({
                "doc_id": row["doc_key"], "content_hash": row["content_hash"],
                "effective_status": row["effective_status"], "doc_no": row["doc_no"],
                "authority_level": row["authority_level"], "title": row["title"],
            })
        self._guard("\n".join([note_id, title, content_md, *(tax_tags or [])]))
        path = self._path(note_id)
        current = self._parse(path)["metadata"].get("revision", 0) if path.exists() else 0
        if current != expected_revision:
            raise TaxNoteError("TAX_NOTE_STALE_REVISION", "笔记版本已变化，请重新读取后再提案。", 409,
                               current_revision=current)
        return {
            "note_id": note_id, "title": title.strip(), "content_md": content_md,
            "related_docs": refs, "tax_tags": sorted({tag.strip() for tag in tax_tags or []}), "expected_revision": expected_revision,
        }

    def commit(self, proposal: dict, *, approval_id: str | None = None) -> dict:
        path = self._path(proposal["note_id"])
        lock_path = path.parent / ".notes.lock"
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(lock_fd, 0, os.SEEK_SET)
                msvcrt.locking(lock_fd, msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
            return self._commit_locked(proposal, path, approval_id)
        finally:
            if os.name == "nt":
                import msvcrt
                os.lseek(lock_fd, 0, os.SEEK_SET)
                msvcrt.locking(lock_fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)

    def has_approval_receipt(self, approval_id: str) -> bool:
        if not re.fullmatch(r"[a-f0-9]{32}", approval_id):
            return False
        root = self._safe_root()
        for path in root.glob("*.md"):
            if path.is_symlink():
                continue
            try:
                if approval_id in self._parse(path)["metadata"].get("approval_ids", []):
                    return True
            except TaxNoteError:
                continue
        return False

    def _commit_locked(self, proposal: dict, path: Path, approval_id: str | None = None) -> dict:
        with self._lock:
            existing = self._parse(path) if path.exists() else None
            if approval_id and existing and approval_id in existing["metadata"].get("approval_ids", []):
                return self.get(proposal["note_id"])
            current_revision = existing["metadata"].get("revision", 0) if existing else 0
            if current_revision != proposal["expected_revision"]:
                raise TaxNoteError("TAX_NOTE_STALE_REVISION", "笔记已被修改，请重新读取后再提案。", 409,
                                   current_revision=current_revision)
            # Re-run PII and source snapshot checks at the approval boundary, not just proposal creation.
            self._guard("\n".join([proposal["note_id"], proposal["title"], proposal["content_md"], *proposal["tax_tags"]]))
            for ref in proposal["related_docs"]:
                current = self.cache.document(ref["doc_id"], touch=False)
                if current is None or current["document"]["content_hash"] != ref["content_hash"] or \
                        current["document"]["effective_status"] != ref["effective_status"] or current.get("revision_alerts"):
                    raise TaxNoteError("TAX_NOTE_STALE_REFERENCE", "关联法规版本或修订关系已变化，请重新生成提案。", 409)
            approval_ids = list(existing["metadata"].get("approval_ids", [])) if existing else []
            if approval_id and approval_id not in approval_ids:
                approval_ids.append(approval_id)
            stamp = _iso(datetime.now(UTC))
            created_at = str((existing["metadata"].get("created_at") if existing else "") or stamp)
            meta = {
                "format": FORMAT,
                "schema": FORMAT,
                "note_id": proposal["note_id"],
                "title": proposal["title"],
                "created_at": created_at,
                "updated_at": stamp,
                "revision": current_revision + 1,
                "author_kind": "external_agent",
                "agent_source": proposal.get("agent_source", "other"),
                "review_status": "ai_draft",
                "source": "external_agent",
                "region_code": str((existing["metadata"].get("region_code") if existing else "") or "000000"),
                "related_docs": proposal["related_docs"],
                "tax_tags": proposal["tax_tags"],
                "approval_ids": approval_ids,
            }
            text = "---\n" + json.dumps(meta, ensure_ascii=False, indent=2) + "\n---\n" + proposal["content_md"].rstrip() + "\n"
            root = self._safe_root()
            fd, tmp = tempfile.mkstemp(prefix=".note-", suffix=".tmp", dir=root)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    stream.write(text)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(tmp, 0o600)
                if path.is_symlink() or path.parent.resolve() != root:
                    raise TaxNoteError("TAX_NOTE_UNSAFE_PATH", "笔记路径不安全。", 409)
                os.replace(tmp, path)
                # The approval receipt lives in this same file; flush the directory entry so
                # a process restart cannot observe a successful write without its receipt.
                if os.name != "nt":
                    dir_fd = os.open(root, os.O_RDONLY)
                    try:
                        os.fsync(dir_fd)
                    finally:
                        os.close(dir_fd)
            finally:
                try:
                    os.unlink(tmp)
                except FileNotFoundError:
                    pass
            return self.get(proposal["note_id"])
