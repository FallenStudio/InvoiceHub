"""Bounded, rebuildable SQLite cache for public tax documents (TAX-01 K1).

The cache only holds documents a user searched, opened, pinned or imported from a curated
seed. It is never a source of truth: deleting ``cache.sqlite`` loses nothing but reading
history and pins. Budget accounting uses each row's ``byte_size`` estimate, not file size.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

MIB = 1024 * 1024
DEFAULT_BUDGET = 64 * MIB
MIN_BUDGET = 16 * MIB
MAX_BUDGET = 256 * MIB
SEARCH_TTL = timedelta(minutes=30)
DOCUMENT_TTL = timedelta(days=7)
MAX_SEARCH_ROWS = 500
MAX_CANDIDATES = 5000
SCHEMA_VERSION = "3"

AUTHORITY_LEVELS = ("A_STATUTE", "B_OFFICIAL_QA", "B_INTERPRETATION")
SOURCE_TYPES = ("REGULATION", "FAQ", "INTERPRETATION")
SEARCH_SORTS = (
    "publish_date_desc", "publish_date_asc", "effective_from_desc", "relevance", "authority", "pinned_cached",
)
_PUBLISH_DAY = "CASE WHEN date(d.publish_date, '+0 days') = d.publish_date THEN d.publish_date END"
_EFFECTIVE_DAY = "CASE WHEN date(d.effective_from, '+0 days') = d.effective_from THEN d.effective_from END"
_SEARCH_SQL_SORT = {
    "publish_date_desc": f"{_PUBLISH_DAY} DESC NULLS LAST",
    "publish_date_asc": f"{_PUBLISH_DAY} ASC NULLS LAST",
    "effective_from_desc": f"{_EFFECTIVE_DAY} DESC NULLS LAST",
    "authority": f"(d.authority_level = 'A_STATUTE') DESC, {_PUBLISH_DAY} DESC NULLS LAST",
    "pinned_cached": f"d.cache_pinned DESC, {_PUBLISH_DAY} DESC NULLS LAST",
}
EFFECTIVE_STATUSES = ("VALID", "PARTIAL", "INVALID", "PENDING", "UNKNOWN")
FETCH_MODES = ("official_online", "remote_index", "curated_seed")
RELATION_TYPES = ("AMENDS", "REPEALS_FULL", "REPEALS_PARTIAL", "INTERPRETS", "CITES", "SUPERSEDES")
# Readers must see repeal/amend notices before the body; the order is the banner priority.
REVISION_PRIORITY = {"REPEALS_FULL": 0, "REPEALS_PARTIAL": 1, "SUPERSEDES": 2, "AMENDS": 3}
REVIEW_STATUSES = ("ai_draft", "human_reviewed", "stale")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS tax_kb_documents (
    id INTEGER PRIMARY KEY,
    doc_key TEXT NOT NULL UNIQUE,
    external_key TEXT NOT NULL UNIQUE,
    authority_level TEXT NOT NULL CHECK (authority_level IN {AUTHORITY_LEVELS}),
    source_type TEXT NOT NULL CHECK (source_type IN {SOURCE_TYPES}),
    doc_no TEXT,
    doc_no_norm TEXT,
    content_hash TEXT NOT NULL,
    title TEXT NOT NULL,
    region_code TEXT NOT NULL DEFAULT '000000',
    tax_tags_json TEXT NOT NULL DEFAULT '[]',
    issuer TEXT NOT NULL,
    publish_date TEXT,
    effective_from TEXT,
    effective_to TEXT,
    effective_status TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (effective_status IN {EFFECTIVE_STATUSES}),
    extras_json TEXT NOT NULL DEFAULT '{{}}',
    content_md TEXT NOT NULL,
    raw_url TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    cache_pinned INTEGER NOT NULL DEFAULT 0,
    fetch_mode TEXT NOT NULL CHECK (fetch_mode IN {FETCH_MODES}),
    etag TEXT,
    fetched_at TEXT NOT NULL,
    last_accessed_at TEXT NOT NULL,
    expires_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tax_kb_docs_doc_no_norm ON tax_kb_documents(doc_no_norm);
CREATE INDEX IF NOT EXISTS idx_tax_kb_docs_lru ON tax_kb_documents(cache_pinned, last_accessed_at ASC);
CREATE INDEX IF NOT EXISTS idx_tax_kb_docs_filter ON tax_kb_documents(authority_level, region_code, effective_status, publish_date DESC);
CREATE TABLE IF NOT EXISTS tax_kb_relations (
    id INTEGER PRIMARY KEY,
    from_doc_id INTEGER NOT NULL REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    to_doc_id INTEGER REFERENCES tax_kb_documents(id) ON DELETE SET NULL,
    to_external_key TEXT,
    to_doc_no_raw TEXT,
    to_raw_url TEXT,
    relation_type TEXT NOT NULL CHECK (relation_type IN {RELATION_TYPES}),
    affected_clauses TEXT,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_tax_kb_rel_from ON tax_kb_relations(from_doc_id);
CREATE INDEX IF NOT EXISTS idx_tax_kb_rel_to ON tax_kb_relations(to_doc_id);
CREATE INDEX IF NOT EXISTS idx_tax_kb_rel_to_key ON tax_kb_relations(to_external_key);
CREATE TABLE IF NOT EXISTS tax_kb_insights (
    doc_id INTEGER PRIMARY KEY REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    one_sentence TEXT NOT NULL,
    applicability_checklist_json TEXT NOT NULL,
    action_steps_json TEXT NOT NULL,
    pitfalls_json TEXT NOT NULL,
    cpa_notes_json TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'ai_draft' CHECK (review_status IN {REVIEW_STATUSES}),
    model_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    approval_id TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS tax_kb_fts USING fts5(
    title, doc_no_norm, tax_tags_json, content_md,
    content='tax_kb_documents', content_rowid='id', tokenize='trigram'
);
CREATE TRIGGER IF NOT EXISTS tax_kb_fts_ai AFTER INSERT ON tax_kb_documents BEGIN
    INSERT INTO tax_kb_fts(rowid, title, doc_no_norm, tax_tags_json, content_md)
    VALUES (new.id, new.title, new.doc_no_norm, new.tax_tags_json, new.content_md);
END;
CREATE TRIGGER IF NOT EXISTS tax_kb_fts_ad AFTER DELETE ON tax_kb_documents BEGIN
    INSERT INTO tax_kb_fts(tax_kb_fts, rowid, title, doc_no_norm, tax_tags_json, content_md)
    VALUES ('delete', old.id, old.title, old.doc_no_norm, old.tax_tags_json, old.content_md);
END;
CREATE TRIGGER IF NOT EXISTS tax_kb_fts_au AFTER UPDATE OF title, doc_no_norm, tax_tags_json, content_md ON tax_kb_documents BEGIN
    INSERT INTO tax_kb_fts(tax_kb_fts, rowid, title, doc_no_norm, tax_tags_json, content_md)
    VALUES ('delete', old.id, old.title, old.doc_no_norm, old.tax_tags_json, old.content_md);
    INSERT INTO tax_kb_fts(rowid, title, doc_no_norm, tax_tags_json, content_md)
    VALUES (new.id, new.title, new.doc_no_norm, new.tax_tags_json, new.content_md);
END;
CREATE TABLE IF NOT EXISTS tax_kb_search_cache (
    query_key TEXT PRIMARY KEY,
    results_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tax_kb_candidates (
    doc_key TEXT PRIMARY KEY,
    external_key TEXT NOT NULL,
    raw_url TEXT NOT NULL,
    title TEXT NOT NULL,
    authority_level TEXT NOT NULL,
    source_type TEXT NOT NULL,
    seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tax_kb_source_status (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    authority_level TEXT NOT NULL,
    region_code TEXT NOT NULL DEFAULT '000000',
    last_online_ok_at TEXT,
    last_checked_at TEXT,
    last_error TEXT,
    status TEXT NOT NULL CHECK (status IN ('online', 'degraded', 'offline'))
);
CREATE TABLE IF NOT EXISTS tax_kb_rule_links (
    doc_external_key TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    clause_ref TEXT,
    last_checked_hash TEXT,
    PRIMARY KEY (doc_external_key, rule_id)
);
CREATE TABLE IF NOT EXISTS tax_kb_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class TaxKnowledgeCacheError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def doc_key_for(external_key: str) -> str:
    """Opaque public id: the API never accepts a raw URL, so it cannot act as a fetch proxy."""
    return hashlib.sha256(external_key.encode("utf-8")).hexdigest()[:24]


def content_hash_for(issuer: str, title: str, content_md: str) -> str:
    return hashlib.sha256("\x00".join((issuer, title, content_md)).encode("utf-8")).hexdigest()


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _text(value: object, field: str, *, limit: int, required: bool = True) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", f"{field} 不能为空。")
        return None
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", f"{field} 格式无效。")
    return value.strip()


def _date(value: object, field: str) -> str | None:
    text = _text(value, field, limit=10, required=False)
    if text is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", f"{field} 必须是 YYYY-MM-DD。")
    return text


def clean_document(raw: dict, fetch_mode: str) -> dict:
    """Validate one provider/seed document. Unknown dates stay NULL; nothing is inferred here."""
    if not isinstance(raw, dict):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "文档格式无效。")
    authority = raw.get("authority_level")
    # C/D-level sources (media, self-published commentary) have no column value and are refused outright.
    if authority not in AUTHORITY_LEVELS:
        raise TaxKnowledgeCacheError("TAX_KB_AUTHORITY_REJECTED", "只接受 A 级官方原文或 B 级官方问答/解读。")
    source_type = raw.get("source_type")
    expected = {"A_STATUTE": ("REGULATION",), "B_OFFICIAL_QA": ("FAQ",), "B_INTERPRETATION": ("INTERPRETATION",)}[authority]
    if source_type not in expected:
        raise TaxKnowledgeCacheError("TAX_KB_AUTHORITY_REJECTED", "来源类型与权威级别不一致。")
    if fetch_mode not in FETCH_MODES:
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "抓取方式无效。")
    status = raw.get("effective_status") or "UNKNOWN"
    if status not in EFFECTIVE_STATUSES:
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "效力状态无效。")
    region = raw.get("region_code") or "000000"
    if not isinstance(region, str) or not re.fullmatch(r"\d{6}", region):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "地区码必须是 6 位数字。")
    tags = raw.get("tax_tags") or []
    if not isinstance(tags, list) or len(tags) > 20 or not all(isinstance(tag, str) and 0 < len(tag) <= 30 for tag in tags):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "税种标签格式无效。")
    raw_url = _text(raw.get("raw_url"), "raw_url", limit=2048)
    if not raw_url or not raw_url.startswith("https://"):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "原文链接必须是 HTTPS。")
    document = {
        "external_key": _text(raw.get("external_key") or raw_url, "external_key", limit=2048),
        "authority_level": authority,
        "source_type": source_type,
        "doc_no": _text(raw.get("doc_no"), "doc_no", limit=200, required=False),
        "doc_no_norm": _text(raw.get("doc_no_norm"), "doc_no_norm", limit=200, required=False),
        "title": _text(raw.get("title"), "title", limit=500),
        "region_code": region,
        "tax_tags_json": json.dumps(sorted(set(tags)), ensure_ascii=False),
        "issuer": _text(raw.get("issuer"), "issuer", limit=200),
        "publish_date": _date(raw.get("publish_date"), "publish_date"),
        "effective_from": _date(raw.get("effective_from"), "effective_from"),
        "effective_to": _date(raw.get("effective_to"), "effective_to"),
        "effective_status": status,
        "content_md": _text(raw.get("content_md"), "content_md", limit=4 * MIB),
        "raw_url": raw_url,
        "fetch_mode": fetch_mode,
        "etag": _text(raw.get("etag"), "etag", limit=500, required=False),
    }
    # These fields come only from verified online parsers. Imported seeds
    # cannot inject a download URL or a source-specific validity explanation.
    extras = {}
    if fetch_mode == "official_online":
        for key in ("attachments", "attachments_unavailable", "validity_note", "validity_label", "region_label"):
            if raw.get(key):
                extras[key] = raw[key]
    document["extras_json"] = json.dumps(extras, ensure_ascii=False, separators=(",", ":"))
    document["content_hash"] = content_hash_for(document["issuer"], document["title"], document["content_md"])
    document["doc_key"] = doc_key_for(document["external_key"])
    relations = [_clean_relation(item) for item in raw.get("relations") or []]
    document["byte_size"] = 256 + sum(len(str(document[key] or "").encode("utf-8")) for key in (
        "external_key", "doc_no", "title", "tax_tags_json", "issuer", "content_md", "raw_url", "extras_json")) + sum(
        len(json.dumps(item, ensure_ascii=False).encode("utf-8")) for item in relations)
    return {"document": document, "relations": relations}


def _clean_relation(raw: object) -> dict:
    if not isinstance(raw, dict) or raw.get("relation_type") not in RELATION_TYPES:
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "关联关系类型无效。")
    target_url = _text(raw.get("to_raw_url"), "to_raw_url", limit=2048, required=False)
    target_key = _text(raw.get("to_external_key") or target_url, "to_external_key", limit=2048, required=False)
    doc_no = _text(raw.get("to_doc_no"), "to_doc_no", limit=200, required=False)
    if not (target_key or doc_no):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_DOCUMENT", "关联关系必须给出目标文号或链接。")
    return {"relation_type": raw["relation_type"], "to_external_key": target_key, "to_doc_no_raw": doc_no, "to_raw_url": target_url,
            "affected_clauses": _text(raw.get("affected_clauses"), "affected_clauses", limit=500, required=False),
            "note": _text(raw.get("note"), "note", limit=1000, required=False)}


def clean_insight(raw: object, content_md: str) -> dict:
    """Every action step must cite a clause that exists verbatim in the cached original text."""
    if not isinstance(raw, dict):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_INSIGHT", "预解读格式无效。")
    body = _compact(content_md)

    def items(key: str, *, ref_required: bool) -> str:
        values = raw.get(key) or []
        if not isinstance(values, list) or len(values) > 50:
            raise TaxKnowledgeCacheError("TAX_KB_INVALID_INSIGHT", f"{key} 必须是列表。")
        for item in values:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
                raise TaxKnowledgeCacheError("TAX_KB_INVALID_INSIGHT", f"{key} 每项必须有 text。")
            ref = item.get("clause_ref")
            if ref is None and not ref_required:
                continue
            if not isinstance(ref, str) or not ref.strip() or _compact(ref) not in body:
                raise TaxKnowledgeCacheError("TAX_KB_CLAUSE_REF_MISSING", f"{key} 引用的条款在原文中不存在。")
        return json.dumps(values, ensure_ascii=False)

    status = raw.get("review_status") or "ai_draft"
    if status not in ("ai_draft", "human_reviewed"):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_INSIGHT", "预解读复核状态只能是 ai_draft 或 human_reviewed。")
    checklist = raw.get("applicability_checklist") or []
    if not isinstance(checklist, list) or not all(isinstance(item, str) for item in checklist):
        raise TaxKnowledgeCacheError("TAX_KB_INVALID_INSIGHT", "适用前提必须是文本列表。")
    return {
        "one_sentence": _text(raw.get("one_sentence"), "one_sentence", limit=500),
        "applicability_checklist_json": json.dumps(checklist, ensure_ascii=False),
        "action_steps_json": items("action_steps", ref_required=True),
        "pitfalls_json": items("pitfalls", ref_required=False),
        "cpa_notes_json": items("cpa_notes", ref_required=False),
        "review_status": status,
        "model_version": _text(raw.get("model_version"), "model_version", limit=100),
        "prompt_version": _text(raw.get("prompt_version"), "prompt_version", limit=100),
    }


class TaxKnowledgeCache:
    """Thread-safe store; each call opens its own connection under one process lock."""

    def __init__(self, path: Path, *, now: Callable[[], datetime] | None = None) -> None:
        self.path = Path(path)
        self._now = now or (lambda: datetime.now(UTC))
        self._lock = threading.RLock()
        self._ready = False

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            if not self._ready:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.executescript(SCHEMA)
                # Additive migration only on a normal open. Keep the ALTERs
                # and version atomic; AUTO-04's readonly search bypasses _db.
                connection.execute("BEGIN IMMEDIATE")
                for table, column, definition in (
                    ("tax_kb_insights", "approval_id", "TEXT"),
                    ("tax_kb_documents", "extras_json", "TEXT NOT NULL DEFAULT '{}'"),
                    ("tax_kb_source_status", "last_checked_at", "TEXT"),
                ):
                    if column not in {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}:
                        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                connection.execute("INSERT INTO tax_kb_meta VALUES ('schema_version', ?) "
                                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value "
                                   "WHERE CAST(tax_kb_meta.value AS INTEGER) < ?", (SCHEMA_VERSION, int(SCHEMA_VERSION)))
                connection.execute("INSERT OR IGNORE INTO tax_kb_meta VALUES ('budget_bytes', ?)", (str(DEFAULT_BUDGET),))
                connection.commit()
                self._ready = True
            with connection:
                yield connection
        finally:
            connection.close()

    def stamp(self, offset: timedelta = timedelta()) -> str:
        return _iso(self._now() + offset)

    # ---- settings and accounting --------------------------------------------------------

    def meta(self, key: str, default: str = "") -> str:
        with self._lock, self._db() as db:
            row = db.execute("SELECT value FROM tax_kb_meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, values: dict[str, str]) -> None:
        with self._lock, self._db() as db:
            db.executemany("INSERT INTO tax_kb_meta VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", values.items())

    def stats(self) -> dict:
        with self._lock, self._db() as db:
            row = db.execute("SELECT COUNT(*) AS documents, COALESCE(SUM(byte_size), 0) AS used, "
                             "COALESCE(SUM(cache_pinned), 0) AS pinned, "
                             "COALESCE(SUM(CASE WHEN cache_pinned=1 THEN byte_size ELSE 0 END), 0) AS pinned_bytes FROM tax_kb_documents").fetchone()
            budget = int(db.execute("SELECT value FROM tax_kb_meta WHERE key='budget_bytes'").fetchone()["value"])
        return {"budget_bytes": budget, "used_bytes": row["used"], "document_count": row["documents"],
                "pinned_count": row["pinned"], "pinned_bytes": row["pinned_bytes"]}

    def set_budget(self, budget: int) -> dict:
        if not MIN_BUDGET <= budget <= MAX_BUDGET:
            raise TaxKnowledgeCacheError("TAX_KB_BUDGET_INVALID", "缓存上限必须在 16–256 MiB 之间。")
        with self._lock, self._db() as db:
            pinned = db.execute("SELECT COALESCE(SUM(byte_size), 0) FROM tax_kb_documents WHERE cache_pinned=1").fetchone()[0]
            # Pins are exempt from LRU, so a budget below them could never be honoured; refuse instead of silently overrunning.
            if pinned > budget:
                raise TaxKnowledgeCacheError("TAX_KB_BUDGET_BELOW_PINNED", "新上限小于已钉选文档占用，请先取消部分钉选。", 409)
            db.execute("UPDATE tax_kb_meta SET value=? WHERE key='budget_bytes'", (str(budget),))
            evicted = self._evict(db)
        return {**self.stats(), "evicted": evicted}

    def _evict(self, db: sqlite3.Connection, *, keep_id: int | None = None) -> int:
        """LRU over unpinned rows only; pinned core documents are never reclaimed."""
        budget = int(db.execute("SELECT value FROM tax_kb_meta WHERE key='budget_bytes'").fetchone()["value"])
        used = db.execute("SELECT COALESCE(SUM(byte_size), 0) FROM tax_kb_documents").fetchone()[0]
        evicted = 0
        for row in db.execute("SELECT id, byte_size FROM tax_kb_documents WHERE cache_pinned=0 AND id IS NOT ? "
                              "ORDER BY last_accessed_at ASC, id ASC", (keep_id,)).fetchall():
            if used <= budget:
                break
            db.execute("DELETE FROM tax_kb_documents WHERE id=?", (row["id"],))
            used -= row["byte_size"]
            evicted += 1
        return evicted

    # ---- documents ----------------------------------------------------------------------

    def upsert(self, raw: dict, fetch_mode: str, *, pinned: bool | None = None, insight: dict | None = None) -> dict:
        cleaned = clean_document(raw, fetch_mode)
        with self._lock, self._db() as db:
            row = self._write(db, cleaned, pinned=pinned, insight=insight)
        return row

    def _write(self, db: sqlite3.Connection, cleaned: dict, *, pinned: bool | None, insight: dict | None) -> dict:
        doc, relations = cleaned["document"], cleaned["relations"]
        budget = int(db.execute("SELECT value FROM tax_kb_meta WHERE key='budget_bytes'").fetchone()["value"])
        if doc["byte_size"] > budget:
            raise TaxKnowledgeCacheError("TAX_KB_DOCUMENT_TOO_LARGE", "单篇文档超过缓存上限。", 413)
        now = self.stamp()
        expires = None if doc["fetch_mode"] == "curated_seed" else self.stamp(DOCUMENT_TTL)
        existing = db.execute("SELECT id, content_hash, cache_pinned FROM tax_kb_documents WHERE external_key=?", (doc["external_key"],)).fetchone()
        keep_pin = int(pinned) if pinned is not None else (existing["cache_pinned"] if existing else 0)
        if keep_pin:
            self._check_pin_room(db, doc["byte_size"], exclude_id=existing["id"] if existing else None, budget=budget)
        columns = [key for key in doc if key not in ("external_key",)]
        if existing:
            db.execute(f"UPDATE tax_kb_documents SET {', '.join(f'{key}=?' for key in columns)}, cache_pinned=?, fetched_at=?, "
                       "last_accessed_at=?, expires_at=? WHERE id=?",
                       [doc[key] for key in columns] + [keep_pin, now, now, expires, existing["id"]])
            doc_id = existing["id"]
            if existing["content_hash"] != doc["content_hash"]:
                # Original text changed: any pre-interpretation written against the old text is no longer trustworthy.
                db.execute("UPDATE tax_kb_insights SET review_status='stale', updated_at=? WHERE doc_id=?", (now, doc_id))
            db.execute("DELETE FROM tax_kb_relations WHERE from_doc_id=?", (doc_id,))
        else:
            doc_id = db.execute("INSERT INTO tax_kb_documents (external_key, " + ", ".join(columns) + ", cache_pinned, fetched_at, "
                                "last_accessed_at, expires_at) VALUES (" + ", ".join("?" * (len(columns) + 5)) + ")",
                                [doc["external_key"]] + [doc[key] for key in columns] + [keep_pin, now, now, expires]).lastrowid
        for relation in relations:
            target = db.execute("SELECT id FROM tax_kb_documents WHERE external_key=?", (relation["to_external_key"],)).fetchone() \
                if relation["to_external_key"] else None
            db.execute("INSERT INTO tax_kb_relations (from_doc_id, to_doc_id, to_external_key, to_doc_no_raw, to_raw_url, relation_type, "
                       "affected_clauses, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (doc_id, target["id"] if target else None, relation["to_external_key"], relation["to_doc_no_raw"],
                        relation["to_raw_url"], relation["relation_type"], relation["affected_clauses"], relation["note"]))
        # Relations cached earlier may point at this document before it was fetched; attach them now.
        db.execute("UPDATE tax_kb_relations SET to_doc_id=? WHERE to_doc_id IS NULL AND to_external_key=?", (doc_id, doc["external_key"]))
        if insight is not None:
            self._write_insight(db, doc_id, insight, doc["content_md"], now)
        self._evict(db, keep_id=doc_id)
        return dict(db.execute("SELECT * FROM tax_kb_documents WHERE id=?", (doc_id,)).fetchone())

    def _write_insight(self, db: sqlite3.Connection, doc_id: int, raw: dict, content_md: str, now: str) -> None:
        insight = clean_insight(raw, content_md)
        db.execute("INSERT INTO tax_kb_insights (doc_id, one_sentence, applicability_checklist_json, action_steps_json, "
                   "pitfalls_json, cpa_notes_json, review_status, model_version, prompt_version, updated_at) "
                   "VALUES (:doc_id, :one_sentence, :applicability_checklist_json, :action_steps_json, "
                   ":pitfalls_json, :cpa_notes_json, :review_status, :model_version, :prompt_version, :updated_at) "
                   "ON CONFLICT(doc_id) DO UPDATE SET one_sentence=excluded.one_sentence, "
                   "applicability_checklist_json=excluded.applicability_checklist_json, action_steps_json=excluded.action_steps_json, "
                   "pitfalls_json=excluded.pitfalls_json, cpa_notes_json=excluded.cpa_notes_json, review_status=excluded.review_status, "
                   "model_version=excluded.model_version, prompt_version=excluded.prompt_version, updated_at=excluded.updated_at",
                   {**insight, "doc_id": doc_id, "updated_at": now})

    def put_insight_for_approval(self, doc_key: str, raw: dict, *, expected_content_hash: str, approval_id: str) -> dict:
        """Commit insight and its approval receipt in one SQLite transaction."""
        with self._lock:
            with self._db() as db:
                receipt = db.execute("SELECT d.doc_key FROM tax_kb_insights i JOIN tax_kb_documents d ON d.id=i.doc_id WHERE i.approval_id=?", (approval_id,)).fetchone()
                if receipt:
                    if receipt["doc_key"] != doc_key:
                        raise TaxKnowledgeCacheError("TAX_KB_APPROVAL_CONFLICT", "审批回执与法规不匹配。", 409)
                    return {"doc_id": doc_key, "saved": True, "replayed": True}
                row = db.execute("SELECT id, content_md, content_hash FROM tax_kb_documents WHERE doc_key=?", (doc_key,)).fetchone()
                if not row:
                    raise TaxKnowledgeCacheError("TAX_KB_NOT_FOUND", "文档未缓存。", 404)
                if row["content_hash"] != expected_content_hash:
                    raise TaxKnowledgeCacheError("TAX_KB_STALE_REFERENCE", "法规原文已变化，请重新生成提案。", 409)
                insight = clean_insight(raw, row["content_md"])
                now = self.stamp()
                db.execute("INSERT INTO tax_kb_insights (doc_id, one_sentence, applicability_checklist_json, action_steps_json, "
                           "pitfalls_json, cpa_notes_json, review_status, model_version, prompt_version, updated_at, approval_id) "
                           "VALUES (:doc_id, :one_sentence, :applicability_checklist_json, :action_steps_json, :pitfalls_json, "
                           ":cpa_notes_json, :review_status, :model_version, :prompt_version, :updated_at, :approval_id) "
                           "ON CONFLICT(doc_id) DO UPDATE SET one_sentence=excluded.one_sentence, "
                           "applicability_checklist_json=excluded.applicability_checklist_json, action_steps_json=excluded.action_steps_json, "
                           "pitfalls_json=excluded.pitfalls_json, cpa_notes_json=excluded.cpa_notes_json, review_status=excluded.review_status, "
                           "model_version=excluded.model_version, prompt_version=excluded.prompt_version, updated_at=excluded.updated_at, "
                           "approval_id=excluded.approval_id",
                           {**insight, "doc_id": row["id"], "updated_at": now, "approval_id": approval_id})
                return {"doc_id": doc_key, "saved": True, "replayed": False}

    def has_approval_receipt(self, approval_id: str) -> bool:
        with self._lock, self._db() as db:
            return db.execute("SELECT 1 FROM tax_kb_insights WHERE approval_id=?", (approval_id,)).fetchone() is not None

    def put_insight(self, doc_key: str, raw: dict, *, expected_content_hash: str | None = None) -> None:
        with self._lock:
            with self._db() as db:
                row = db.execute("SELECT id, content_md, content_hash FROM tax_kb_documents WHERE doc_key=?", (doc_key,)).fetchone()
                if not row:
                    raise TaxKnowledgeCacheError("TAX_KB_NOT_FOUND", "文档未缓存。", 404)
                if expected_content_hash is not None and row["content_hash"] != expected_content_hash:
                    raise TaxKnowledgeCacheError("TAX_KB_STALE_REFERENCE", "法规原文已变化，请重新生成提案。", 409)
            try:
                with self._db() as db:
                    self._write_insight(db, row["id"], raw, row["content_md"], self.stamp())
            except TaxKnowledgeCacheError:
                # The rejected write rolled back; a card whose replacement failed checking is no longer trusted either.
                with self._db() as db:
                    db.execute("UPDATE tax_kb_insights SET review_status='stale', updated_at=? WHERE doc_id=?", (self.stamp(), row["id"]))
                raise

    def _check_pin_room(self, db: sqlite3.Connection, size: int, *, exclude_id: int | None, budget: int) -> None:
        pinned = db.execute("SELECT COALESCE(SUM(byte_size), 0) FROM tax_kb_documents WHERE cache_pinned=1 AND id IS NOT ?",
                            (exclude_id,)).fetchone()[0]
        if pinned + size > budget:
            raise TaxKnowledgeCacheError("TAX_KB_PIN_BUDGET", "已钉选文档总量将超过缓存上限，请先取消部分钉选或调高上限。", 409)

    def set_pinned(self, doc_key: str, pinned: bool) -> dict:
        with self._lock, self._db() as db:
            row = db.execute("SELECT id, byte_size FROM tax_kb_documents WHERE doc_key=?", (doc_key,)).fetchone()
            if not row:
                raise TaxKnowledgeCacheError("TAX_KB_NOT_FOUND", "文档未缓存，请先联网打开后再钉选。", 404)
            if pinned:
                budget = int(db.execute("SELECT value FROM tax_kb_meta WHERE key='budget_bytes'").fetchone()["value"])
                self._check_pin_room(db, row["byte_size"], exclude_id=row["id"], budget=budget)
            db.execute("UPDATE tax_kb_documents SET cache_pinned=? WHERE id=?", (int(pinned), row["id"]))
            if not pinned:
                self._evict(db)
        return {"doc_id": doc_key, "pinned": pinned, **self.stats()}

    def clear(self, *, keep_pinned: bool) -> dict:
        with self._lock, self._db() as db:
            removed = db.execute("DELETE FROM tax_kb_documents" + (" WHERE cache_pinned=0" if keep_pinned else "")).rowcount
            db.execute("DELETE FROM tax_kb_search_cache")
            db.execute("DELETE FROM tax_kb_candidates")
        with self._lock, self._db() as db:
            db.execute("INSERT INTO tax_kb_fts(tax_kb_fts) VALUES ('optimize')")
        return {"removed": removed, **self.stats()}

    def document(self, doc_key: str, *, touch: bool = True) -> dict | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM tax_kb_documents WHERE doc_key=?", (doc_key,)).fetchone()
            if not row:
                return None
            if touch:
                db.execute("UPDATE tax_kb_documents SET last_accessed_at=? WHERE id=?", (self.stamp(), row["id"]))
            return self._detail(db, dict(row))

    def renew(self, doc_key: str) -> None:
        """HTTP 304: the original is unchanged, so only the soft expiry moves forward."""
        with self._lock, self._db() as db:
            db.execute("UPDATE tax_kb_documents SET fetched_at=?, expires_at=? WHERE doc_key=?", (self.stamp(), self.stamp(DOCUMENT_TTL), doc_key))

    def _detail(self, db: sqlite3.Connection, row: dict) -> dict:
        incoming = [dict(item) for item in db.execute(
            "SELECT r.*, d.doc_key AS from_doc_key, d.title AS from_title, d.doc_no AS from_doc_no, d.authority_level AS from_authority, "
            "d.raw_url AS from_raw_url FROM tax_kb_relations r JOIN tax_kb_documents d ON d.id=r.from_doc_id WHERE r.to_doc_id=?", (row["id"],))]
        outgoing = [dict(item) for item in db.execute(
            "SELECT r.*, d.doc_key AS to_doc_key, d.title AS to_title FROM tax_kb_relations r "
            "LEFT JOIN tax_kb_documents d ON d.id=r.to_doc_id WHERE r.from_doc_id=?", (row["id"],))]
        alerts = sorted((item for item in incoming if item["relation_type"] in REVISION_PRIORITY),
                        key=lambda item: (REVISION_PRIORITY[item["relation_type"]], item["id"]))
        insight = db.execute("SELECT * FROM tax_kb_insights WHERE doc_id=?", (row["id"],)).fetchone()
        links = [dict(item) | {"stale": item["last_checked_hash"] != row["content_hash"]} for item in db.execute(
            "SELECT rule_id, clause_ref, last_checked_hash FROM tax_kb_rule_links WHERE doc_external_key=? ORDER BY rule_id",
            (row["external_key"],))]
        return {
            "document": row,
            "revision_alerts": [self._relation_view(item, incoming=True) for item in alerts],
            "related_qa": [self._relation_view(item, incoming=True) for item in incoming
                           if item["relation_type"] == "INTERPRETS" and item["from_authority"] == "B_OFFICIAL_QA"],
            "relations": {"incoming": [self._relation_view(item, incoming=True) for item in incoming],
                          "outgoing": [self._relation_view(item, incoming=False) for item in outgoing]},
            "insight": None if insight is None else {
                "one_sentence": insight["one_sentence"],
                "applicability_checklist": json.loads(insight["applicability_checklist_json"]),
                "action_steps": json.loads(insight["action_steps_json"]),
                "pitfalls": json.loads(insight["pitfalls_json"]),
                "cpa_notes": json.loads(insight["cpa_notes_json"]),
                "review_status": insight["review_status"], "model_version": insight["model_version"],
                "prompt_version": insight["prompt_version"], "updated_at": insight["updated_at"]},
            "linked_rules": links,
        }

    @staticmethod
    def _relation_view(item: dict, *, incoming: bool) -> dict:
        view = {"relation_type": item["relation_type"], "affected_clauses": item["affected_clauses"], "note": item["note"]}
        if incoming:
            return view | {"doc_id": item["from_doc_key"], "title": item["from_title"], "doc_no": item["from_doc_no"],
                           "authority_level": item["from_authority"], "raw_url": item["from_raw_url"]}
        return view | {"doc_id": item.get("to_doc_key"), "title": item.get("to_title"), "doc_no": item["to_doc_no_raw"],
                       "raw_url": item["to_raw_url"], "cached": item.get("to_doc_key") is not None}

    def search(self, query: str, *, filters: dict, limit: int, readonly: bool = False, sort_by: str = "relevance") -> list[dict]:
        """Search only the cached subset. Trigram FTS needs three characters; shorter terms use LIKE."""
        where, params = ["1=1"], []
        for key in ("authority_level", "source_type", "effective_status"):
            if filters.get(key):
                where.append(f"d.{key}=?")
                params.append(filters[key])
        if filters.get("region_code"):
            where.append("d.region_code IN (?, '000000')")
            params.append(filters["region_code"])
        if filters.get("tax_tag"):
            where.append("EXISTS (SELECT 1 FROM json_each(d.tax_tags_json) WHERE value=?)")
            params.append(filters["tax_tag"])
        if source_url_prefix := filters.get("source_url_prefix"):
            where.append("instr(d.raw_url, ?) = 1")
            params.append(source_url_prefix)
        if filters.get("source_id") == "chinatax_znhd":
            where.append("d.raw_url LIKE 'https://znhd.%:8443/znhdzsknsrd/?id=%'")
            if category := filters.get("category"):
                where.append("d.raw_url LIKE ?")
                params.append(f"%&field={category}")
        if not filters.get("include_invalid") and not filters.get("effective_status"):
            where.append("d.effective_status != 'INVALID'")
        terms = [term for term in query.split() if term]
        use_fts = bool(terms) and all(len(term) >= 3 for term in terms)
        # Sort before LIMIT so a local document with the best date or pin state
        # can enter the candidate set even if its FTS rank is low.
        order_by = _SEARCH_SQL_SORT.get(sort_by)
        if order_by is not None:
            order_by += ", d.doc_key"
        else:
            order_by = "bm25(tax_kb_fts), d.publish_date DESC, d.id DESC" if use_fts else "d.publish_date DESC, d.id DESC"
        if use_fts:
            match = " AND ".join('"' + term.replace('"', '""') + '"' for term in terms)
            sql = ("SELECT d.* FROM tax_kb_fts f JOIN tax_kb_documents d ON d.id=f.rowid WHERE tax_kb_fts MATCH ? AND "
                   + " AND ".join(where) + f" ORDER BY {order_by} LIMIT ?")
            params = [match, *params, limit]
        else:
            for term in terms:
                escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                where.append("(d.title LIKE ? ESCAPE '\\' OR d.doc_no_norm LIKE ? ESCAPE '\\' OR d.content_md LIKE ? ESCAPE '\\')")
                params.extend([f"%{escaped}%"] * 3)
            sql = "SELECT d.* FROM tax_kb_documents d WHERE " + " AND ".join(where) + f" ORDER BY {order_by} LIMIT ?"
            params.append(limit)
        if readonly:
            # AUTO-04 must not run _db's schema migrations or create a missing
            # cache. Avoid SQLite sidecars for a checkpointed, inactive database.
            with self._lock:
                if not self.path.is_file() or self.path.is_symlink():
                    return []
                uri = self.path.absolute().as_uri() + "?mode=ro"
                if not Path(str(self.path) + "-wal").exists():
                    uri += "&immutable=1"
                elif not Path(str(self.path) + "-shm").is_file():
                    return []
                with closing(sqlite3.connect(uri, uri=True)) as db:
                    db.row_factory = sqlite3.Row
                    return [dict(row) for row in db.execute(sql, params)]
        with self._lock, self._db() as db:
            return [dict(row) for row in db.execute(sql, params)]

    def by_doc_keys(self, keys: list[str]) -> dict[str, dict]:
        if not keys:
            return {}
        with self._lock, self._db() as db:
            rows = db.execute(f"SELECT * FROM tax_kb_documents WHERE doc_key IN ({', '.join('?' * len(keys))})", keys)
            return {row["doc_key"]: dict(row) for row in rows}

    def documents_with_tags(self, tags: list[str], region_codes: list[str], limit: int) -> tuple[list[dict], int]:
        with self._lock, self._db() as db:
            rows = db.execute(
                "SELECT * FROM tax_kb_documents WHERE effective_status != 'INVALID' AND region_code IN "
                f"({', '.join('?' * len(region_codes))}) ORDER BY publish_date DESC, id DESC", region_codes).fetchall()
        wanted = set(tags)
        matches = []
        untagged = 0
        for row in rows:
            labels = set(json.loads(row["tax_tags_json"]))
            if not labels:
                untagged += 1
            # Official pages often lack tags. Keep literal title hits separate from
            # stored labels and never persist company attributes into the shared cache.
            title_hits = []
            if row["fetch_mode"] == "official_online":
                title_hits = [tag for tag in tags if len(tag) >= 2 and tag in row["title"] and tag not in labels]
            if (wanted & labels or title_hits) and len(matches) < limit:
                matches.append({**dict(row), "title_hits": title_hits})
        return matches, untagged

    # ---- search TTL cache and candidate registry ----------------------------------------

    def cached_search(self, query_key: str) -> list[dict] | dict | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT results_json, expires_at FROM tax_kb_search_cache WHERE query_key=?", (query_key,)).fetchone()
        if not row or row["expires_at"] <= self.stamp():
            return None
        return json.loads(row["results_json"])

    def search_publication_date(self, doc_key: str, url: str) -> str | None:
        return (self.search_metadata(doc_key, url) or {}).get("publish_date")

    def search_metadata(self, doc_key: str, url: str) -> dict | None:
        # A matching title alone is insufficient. Search both the legacy
        # arrays and the paged snapshots, using the exact candidate identity.
        with self._lock, self._db() as db:
            row = db.execute(
                "SELECT item.value "
                "FROM tax_kb_search_cache AS s, json_each(s.results_json, "
                "CASE json_type(s.results_json) WHEN 'object' THEN '$.items' ELSE '$' END) AS item "
                "WHERE s.expires_at > ? AND instr(s.results_json, ?) > 0 "
                "AND json_extract(item.value, '$.doc_id') = ? AND json_extract(item.value, '$.raw_url') = ? "
                "ORDER BY s.fetched_at DESC, s.rowid DESC LIMIT 1",
                (self.stamp(), doc_key, doc_key, url),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def _store_snapshot(self, db: sqlite3.Connection, query_key: str, payload: object) -> str:
        now = self.stamp()
        db.execute("DELETE FROM tax_kb_search_cache WHERE expires_at <= ?", (now,))
        db.execute("INSERT OR REPLACE INTO tax_kb_search_cache VALUES (?, ?, ?, ?)",
                   (query_key, json.dumps(payload, ensure_ascii=False), now, self.stamp(SEARCH_TTL)))
        db.execute("DELETE FROM tax_kb_search_cache WHERE query_key NOT IN (SELECT query_key FROM tax_kb_search_cache "
                   "ORDER BY fetched_at DESC, rowid DESC LIMIT ?)", (MAX_SEARCH_ROWS,))
        return now

    def store_auxiliary(self, query_key: str, payload: list[dict]) -> None:
        # Public trees and calendars share the TTL but never register article
        # candidates. Limit the larger directory snapshots independently.
        with self._lock, self._db() as db:
            self._store_snapshot(db, query_key, payload)
            if query_key.startswith("catalog:"):
                db.execute("DELETE FROM tax_kb_search_cache WHERE query_key GLOB 'catalog:*' AND query_key NOT IN "
                           "(SELECT query_key FROM tax_kb_search_cache WHERE query_key GLOB 'catalog:*' "
                           "ORDER BY fetched_at DESC, rowid DESC LIMIT 4)")

    def store_search(self, query_key: str, results: list[dict], *, page_info: dict | None = None) -> None:
        # Keep the official count and the corresponding page in one TTL snapshot.
        # Old lists and calendar entries remain readable without a schema migration.
        payload = {"page_info": page_info, "items": results} if page_info is not None else results
        with self._lock, self._db() as db:
            now = self._store_snapshot(db, query_key, payload)
            for item in results:
                # A revocation must outlive the short search snapshot. Expire
                # only the matching online copy; the reader refreshes on click
                # and can still show a marked stale copy offline.
                if item.get("source_id") in ("chinatax_znhd", "chinatax_12366_law"):
                    status = item.get("effective_status")
                    db.execute(
                        "UPDATE tax_kb_documents SET expires_at=:now WHERE doc_key=:doc_id AND raw_url=:raw_url "
                        "AND fetch_mode='official_online' AND expires_at>:now AND (title<>:title "
                        "OR (:published IS NOT NULL AND publish_date IS NOT :published) "
                        "OR (:status IS NOT NULL AND effective_status<>:status) "
                        "OR (:label IS NOT NULL AND json_extract(extras_json, '$.validity_label') IS NOT :label))",
                        {**item, "now": now, "published": item.get("publish_date"),
                         "status": status if status != "UNKNOWN" else None, "label": item.get("validity_label")},
                    )
                db.execute("INSERT OR REPLACE INTO tax_kb_candidates VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (item["doc_id"], item["external_key"], item["raw_url"], item["title"], item["authority_level"],
                            item["source_type"], now))
            db.execute("DELETE FROM tax_kb_candidates WHERE doc_key NOT IN (SELECT doc_key FROM tax_kb_candidates "
                       "ORDER BY seen_at DESC LIMIT ?)", (MAX_CANDIDATES,))

    def candidate(self, doc_key: str) -> dict | None:
        """Only URLs a provider returned to an explicit search can later be fetched by doc id."""
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM tax_kb_candidates WHERE doc_key=?", (doc_key,)).fetchone()
        return dict(row) if row else None

    # ---- source reachability and rule links ---------------------------------------------

    def record_source(self, source_id: str, name: str, authority: str, *, ok: bool, error: str = "") -> None:
        now = self.stamp()
        with self._lock, self._db() as db:
            db.execute("INSERT INTO tax_kb_source_status (source_id, source_name, authority_level, last_online_ok_at, last_error, status, last_checked_at) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(source_id) DO UPDATE SET source_name=excluded.source_name, "
                       "authority_level=excluded.authority_level, last_online_ok_at=COALESCE(excluded.last_online_ok_at, last_online_ok_at), "
                       "last_error=excluded.last_error, status=excluded.status, last_checked_at=excluded.last_checked_at",
                       (source_id, name, authority, now if ok else None, None if ok else error[:200], "online" if ok else "offline", now))

    def source_status(self) -> dict[str, dict]:
        with self._lock, self._db() as db:
            return {row["source_id"]: dict(row) for row in db.execute("SELECT * FROM tax_kb_source_status")}

    def link_rule(self, doc_key: str, rule_id: str, clause_ref: str | None) -> None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT external_key, authority_level, content_hash, content_md FROM tax_kb_documents WHERE doc_key=?",
                             (doc_key,)).fetchone()
            if not row:
                raise TaxKnowledgeCacheError("TAX_KB_NOT_FOUND", "文档未缓存。", 404)
            # Only A-level original text may back a computable rule; Q&A and interpretations stay advisory.
            if row["authority_level"] != "A_STATUTE":
                raise TaxKnowledgeCacheError("TAX_KB_AUTHORITY_REJECTED", "只有 A 级官方原文可以关联计税规则。")
            if clause_ref and _compact(clause_ref) not in _compact(row["content_md"]):
                raise TaxKnowledgeCacheError("TAX_KB_CLAUSE_REF_MISSING", "引用的条款在原文中不存在。")
            db.execute("INSERT OR REPLACE INTO tax_kb_rule_links VALUES (?, ?, ?, ?)",
                       (row["external_key"], rule_id, clause_ref, row["content_hash"]))

    # ---- curated seed packages ----------------------------------------------------------

    def import_seed(self, entries: list[tuple[dict, bool, dict | None]]) -> dict:
        """All-or-nothing: validate every entry and the final budget before committing any row."""
        cleaned = [(clean_document(raw, "curated_seed"), pinned, insight) for raw, pinned, insight in entries]
        for item, _pinned, insight in cleaned:
            if insight is not None:
                clean_insight(insight, item["document"]["content_md"])
        with self._lock, self._db() as db:
            budget = int(db.execute("SELECT value FROM tax_kb_meta WHERE key='budget_bytes'").fetchone()["value"])
            pinned_now = db.execute("SELECT COALESCE(SUM(byte_size), 0) FROM tax_kb_documents WHERE cache_pinned=1 AND external_key NOT IN "
                                    f"({', '.join('?' * len(cleaned)) or 'NULL'})",
                                    [item["document"]["external_key"] for item, _p, _i in cleaned]).fetchone()[0]
            incoming = sum(item["document"]["byte_size"] for item, _p, _i in cleaned)
            if incoming > budget or pinned_now + sum(item["document"]["byte_size"] for item, pinned, _i in cleaned if pinned) > budget:
                raise TaxKnowledgeCacheError("TAX_KB_SEED_OVER_BUDGET", "种子包超过当前缓存上限，未导入任何内容。", 413)
            rows = [self._write(db, item, pinned=pinned, insight=insight) for item, pinned, insight in cleaned]
        return {"imported": len(rows), **self.stats()}
