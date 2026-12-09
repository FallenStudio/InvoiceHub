"""Private global Markdown notes for tax knowledge, isolated from invoice sources."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path

from invoice_hub.services.tax_kb_providers import QueryRejected, check_outbound_query


NOTE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{1,63}\Z")
FORMAT = "invoicehub.tax_kb.note/1"
MAX_NOTE_BYTES = 256 * 1024


class TaxNoteError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 422, **extra):
        super().__init__(message)
        self.code, self.message, self.status_code, self.extra = code, message, status_code, extra


class TaxKnowledgeNotes:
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
            if not raw.startswith("---\n"):
                raise ValueError
            _, front, body = raw.split("---\n", 2)
            # JSON is a strict YAML 1.2 subset, keeping parsing deterministic without a YAML loader.
            meta = json.loads(front)
            if not isinstance(meta, dict) or meta.get("format") != FORMAT or not isinstance(body, str):
                raise ValueError
            return {"metadata": meta, "content_md": body.rstrip("\n")}
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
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
                if row["content_hash"] != ref["content_hash"]:
                    reasons.append("content_hash_changed")
                if row["effective_status"] != ref["effective_status"]:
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
            rows.append({"note_id": meta["note_id"], "title": meta["title"], "revision": meta["revision"],
                         "review_status": meta["review_status"], "related_docs": meta["related_docs"],
                         "stale_refs": item["stale_refs"], "summary": body[:240]})
            if len(rows) >= limit:
                break
        return {"items": rows, "limit": limit}

    def get(self, note_id: str) -> dict:
        path = self._path(note_id)
        if not path.is_file():
            raise TaxNoteError("TAX_NOTE_NOT_FOUND", "笔记不存在。", 404)
        return self._view(path)

    def propose(self, *, note_id: str, title: str, content_md: str, related_docs: list[dict], tax_tags: list[str] | None = None,
                expected_revision: int = 0) -> dict:
        note_id = self._note_id(note_id)
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise TaxNoteError("TAX_NOTE_INVALID", "笔记标题无效。")
        if not isinstance(content_md, str) or not content_md.strip() or len(content_md.encode("utf-8")) > MAX_NOTE_BYTES:
            raise TaxNoteError("TAX_NOTE_INVALID", "笔记正文为空或超出大小限制。")
        if not isinstance(related_docs, list) or len(related_docs) > 32:
            raise TaxNoteError("TAX_NOTE_INVALID", "关联法规列表无效。")
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise TaxNoteError("TAX_NOTE_INVALID", "笔记版本号无效。")
        if tax_tags is not None and (not isinstance(tax_tags, list) or len(tax_tags) > 32 or
                not all(isinstance(tag, str) and 0 < len(tag.strip()) <= 64 for tag in tax_tags)):
            raise TaxNoteError("TAX_NOTE_INVALID", "税种标签无效。")
        refs = []
        for ref in related_docs:
            if not isinstance(ref, dict) or not re.fullmatch(r"[0-9a-f]{24}", str(ref.get("doc_id", ""))):
                raise TaxNoteError("TAX_NOTE_INVALID", "关联法规编号无效。")
            current = self.cache.document(ref["doc_id"], touch=False)
            if current is None:
                raise TaxNoteError("TAX_NOTE_DOC_UNAVAILABLE", "关联法规未在本机缓存，无法安全确认版本。", 409)
            row = current["document"]
            refs.append({"doc_id": row["doc_key"], "content_hash": row["content_hash"],
                         "effective_status": row["effective_status"], "doc_no": row["doc_no"]})
        self._guard(title + "\n" + content_md)
        path = self._path(note_id)
        current = self._parse(path)["metadata"].get("revision", 0) if path.exists() else 0
        if current != expected_revision:
            raise TaxNoteError("TAX_NOTE_STALE_REVISION", "笔记版本已变化，请重新读取后再提案。", 409,
                               current_revision=current)
        return {"note_id": note_id, "title": title.strip(), "content_md": content_md,
                "related_docs": refs, "tax_tags": sorted(set(tax_tags or [])), "expected_revision": expected_revision}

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
            self._guard(proposal["title"] + "\n" + proposal["content_md"])
            for ref in proposal["related_docs"]:
                current = self.cache.document(ref["doc_id"], touch=False)
                if current is None or current["document"]["content_hash"] != ref["content_hash"] or \
                        current["document"]["effective_status"] != ref["effective_status"] or current.get("revision_alerts"):
                    raise TaxNoteError("TAX_NOTE_STALE_REFERENCE", "关联法规版本或修订关系已变化，请重新生成提案。", 409)
            approval_ids = list(existing["metadata"].get("approval_ids", [])) if existing else []
            if approval_id and approval_id not in approval_ids:
                approval_ids.append(approval_id)
            meta = {"format": FORMAT, "note_id": proposal["note_id"], "title": proposal["title"],
                    "revision": current_revision + 1, "review_status": "ai_draft", "source": "external_agent",
                    "related_docs": proposal["related_docs"], "tax_tags": proposal["tax_tags"],
                    "approval_ids": approval_ids}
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
