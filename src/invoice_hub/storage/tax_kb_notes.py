"""Global external-Agent tax KB interpretation notes stored as UTF-8 Markdown files (TAX-01 K1.5).

Notes live under ``runtime/local_state/tax_kb/notes/<note_id>.md`` and are physically
isolated from ``cache.sqlite`` so clearing the bounded document cache never deletes notes.
Zero external YAML dependencies are used; Frontmatter parsing and dumping are stdlib-only.
"""
from __future__ import annotations

import json
import os
import re
import stat
import tempfile
import threading
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

from invoice_hub.platform.trash import move_to_trash
from invoice_hub.storage.tax_kb_cache import AUTHORITY_LEVELS, EFFECTIVE_STATUSES

NOTE_SCHEMA = "invoicehub.tax_kb.note/1"
MAX_NOTE_BYTES = 512 * 1024
NOTE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
DOC_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$")
REGION_PATTERN = re.compile(r"^\d{6}$")
AUTHOR_KINDS = ("external_agent", "user")
AGENT_SOURCES = ("workbuddy", "codex", "claude_code", "manual", "other")
NOTE_REVIEW_STATUSES = ("ai_draft", "human_reviewed")


class TaxKnowledgeNoteError(ValueError):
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
    """Parse ``---\\nYAML\\n---\\n<body>`` without PyYAML. Rejects malformed headers."""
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

    meta: dict[str, object] = {}
    fm_lines = lines[1:end_idx]
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line[0].isspace():
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "Frontmatter 存在无法识别的缩进格式。")
        if ":" not in line:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "Frontmatter 存在缺少冒号的字段行。")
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

    body_md = "\n".join(lines[end_idx + 1 :]).lstrip("\n").rstrip()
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
        eff = str(entry_dict.get("source_effective_status") or "UNKNOWN").strip() or "UNKNOWN"
        if eff not in EFFECTIVE_STATUSES:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "关联文档 source_effective_status 无效。")
        cleaned.append({
            "doc_id": doc_id,
            "doc_no": str(entry_dict.get("doc_no") or "").strip()[:200] or None,
            "authority_level": authority,
            "title": str(entry_dict.get("title") or "").strip()[:500] or "",
            "source_content_hash": str(entry_dict.get("source_content_hash") or "").strip()[:128] or "",
            "source_effective_status": eff,
        })
    return cleaned


def clean_note_payload(raw: dict, *, existing: dict | None = None, stamp: str) -> tuple[dict, str]:
    """Validate and normalize note metadata and Markdown body."""
    if not isinstance(raw, dict):
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_INVALID", "笔记内容格式无效。")
    schema = str(raw.get("schema") or (existing or {}).get("schema") or NOTE_SCHEMA).strip()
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
    serialized = dump_note_markdown(meta, body_md)
    if len(serialized.encode("utf-8")) > MAX_NOTE_BYTES:
        raise TaxKnowledgeNoteError("TAX_KB_NOTE_TOO_LARGE", "单篇全局解读笔记超过 512 KiB 上限。", 413)
    return meta, body_md


def _default_trash(path: Path) -> str:
    try:
        move_to_trash(path)
        return "trashed"
    except OSError:
        # Linux / headless containers may lack a native recycle bin; only remove verified files inside notes/.
        path.unlink()
        return "deleted"


class TaxKnowledgeNotesStore:
    """Thread-safe file store for global tax KB Markdown notes under ``notes/``."""

    def __init__(
        self,
        notes_dir: Path,
        *,
        now: Callable[[], datetime] | None = None,
        trash_fn: Callable[[Path], str] | None = None,
    ) -> None:
        self.notes_dir = Path(notes_dir)
        self._now = now or (lambda: datetime.now(UTC))
        self._trash_fn = trash_fn or _default_trash
        self._lock = threading.RLock()

    def _stamp(self) -> str:
        return _iso(self._now())

    def _ensure_safe_dir(self, *, create: bool) -> Path | None:
        if self.notes_dir.exists():
            if _is_link(self.notes_dir) or not self.notes_dir.is_dir():
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_PATH_UNSAFE", "全局笔记目录路径不安全（存在符号链接或非目录）。", 500)
            return self.notes_dir
        if not create:
            return None
        for ancestor in reversed(list(self.notes_dir.parents)):
            if ancestor.exists() and _is_link(ancestor):
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_PATH_UNSAFE", "全局笔记父目录包含符号链接，拒绝写入。", 500)
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        return self.notes_dir

    def _resolve_target(self, note_id: str, *, create_dir: bool) -> Path:
        clean_id = _safe_note_id(note_id)
        directory = self._ensure_safe_dir(create=create_dir)
        if directory is None:
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", "没有找到这篇全局解读笔记。", 404)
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
        # Re-normalize fields via clean_note_payload style checks without bumping revision.
        rev_raw = meta.get("revision")
        revision = int(rev_raw) if isinstance(rev_raw, int) and rev_raw >= 1 else 1
        record = {
            "schema": str(meta.get("schema") or NOTE_SCHEMA),
            "note_id": file_id,
            "title": str(meta.get("title") or file_id).strip(),
            "created_at": str(meta.get("created_at") or "").strip(),
            "updated_at": str(meta.get("updated_at") or "").strip(),
            "revision": revision,
            "author_kind": str(meta.get("author_kind") or "external_agent"),
            "agent_source": str(meta.get("agent_source") or "workbuddy"),
            "model_version": str(meta.get("model_version") or ""),
            "review_status": str(meta.get("review_status") or "ai_draft"),
            "tax_tags": [str(item).strip() for item in (meta.get("tax_tags") or []) if str(item).strip()],
            "region_code": str(meta.get("region_code") or "000000"),
            "related_docs": _clean_related_docs(meta.get("related_docs") or []),
            "body_md": body_md,
            "raw_markdown": raw_markdown,
            "byte_size": len(raw_bytes),
        }
        return record

    def _atomic_write(self, target: Path, content: str) -> None:
        encoded = content.encode("utf-8")
        if _is_link(target):
            raise TaxKnowledgeNoteError("TAX_KB_NOTE_PATH_UNSAFE", "拒绝覆盖符号链接笔记文件。", 403)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.stem}.", suffix=".tmp", dir=target.parent)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        finally:
            if tmp_path.exists():
                with suppress(OSError):
                    tmp_path.unlink()

    def list_notes(self) -> tuple[list[dict], int]:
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
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", "没有找到这篇全局解读笔记。", 404)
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
                merged = {**parsed_meta, **{k: v for k, v in payload.items() if k != "raw_markdown" and v is not None},
                          "body_md": payload.get("body_md") or parsed_body}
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
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", "没有找到这篇全局解读笔记。", 404)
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

    def delete_note(self, note_id: str) -> dict:
        with self._lock:
            target = self._resolve_target(note_id, create_dir=False)
            if not target.exists():
                raise TaxKnowledgeNoteError("TAX_KB_NOTE_NOT_FOUND", "没有找到这篇全局解读笔记。", 404)
            method = self._trash_fn(target)
            return {"note_id": _safe_note_id(note_id), "method": method}
