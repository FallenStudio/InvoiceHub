"""Public tax knowledge service: online-first lookup with an honest bounded-cache fallback.

Mounted on ``app.state.tax_kb`` (never ``AppState``). Company data only flows inward: the
registry supplies names for the outbound no-PII guard and abstract labels for local matching.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from invoice_hub.services.company_directory_guard import directory_entry
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.tax_kb_providers import (
    SOURCES,
    ZNHD_HOSTS,
    NotModified,
    OfficialWhitelistProvider,
    ProviderUnavailable,
    QueryRejected,
    TaxKnowledgeProvider,
    UrlBlocked,
    check_outbound_query,
    resolve_province_for_region,
    source_for_host,
    validate_url,
)
from invoice_hub.storage.tax_kb_cache import (
    AUTHORITY_LEVELS,
    EFFECTIVE_STATUSES,
    MAX_BUDGET,
    MIB,
    MIN_BUDGET,
    SOURCE_TYPES,
    TaxKnowledgeCache,
    TaxKnowledgeCacheError,
    doc_key_for,
)
from invoice_hub.storage.tax_kb_notes import (
    NOTE_REVIEW_STATUSES,
    TaxKnowledgeNoteError,
    TaxKnowledgeNotesStore,
)

SEED_SCHEMA = "invoicehub.tax_kb.seed/1"
MAX_SEED_DOCUMENTS = 500
OFFLINE_NOTICE = "当前仅检索本机已缓存的 {count} 篇文档，未覆盖全部官方政策；检索不到不代表官方未发布相关规定。"
REVIEW_LABELS = {"ai_draft": "AI 预解读草稿，未经人工复核，不是官方结论", "human_reviewed": "已人工复核的辅助解读，仍以原文为准",
                 "stale": "原文已变化或条款核验失败，此解读已失效"}
NOTE_REVIEW_LABELS = {
    "ai_draft": "外部 Agent 解读草稿（仅供参考，以 A 级原文为准）",
    "human_reviewed": "已人工复核的全局解读笔记（仍以 A 级原文为准）",
}
COMPANY_NOTE_REVIEW_LABELS = {
    "ai_draft": "外部 Agent 解读草稿（仅供参考，以 A 级原文为准）",
    "human_reviewed": "已人工复核的本公司解读笔记（仍以 A 级原文为准）",
}


class TaxKnowledgeError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 422, **extra) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code, self.extra = code, message, status_code, extra

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message, **self.extra}


def _doc_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{24}", value):
        raise TaxKnowledgeError("TAX_KB_NOT_FOUND", "文档编号无效。", 404)
    return value


def _list_view(row: dict) -> dict:
    return {"doc_id": row["doc_key"], "title": row["title"], "doc_no": row["doc_no"], "authority_level": row["authority_level"],
            "source_type": row["source_type"], "issuer": row["issuer"], "publish_date": row["publish_date"],
            "effective_status": row["effective_status"], "region_code": row["region_code"], "tax_tags": json.loads(row["tax_tags_json"]),
            "raw_url": row["raw_url"], "cached": True, "pinned": bool(row["cache_pinned"]), "byte_size": row["byte_size"]}


class TaxKnowledgeService:
    def __init__(
        self,
        path: Path,
        companies=None,
        *,
        company_views=None,
        provider: TaxKnowledgeProvider | None = None,
        now: Callable[[], datetime] | None = None,
        note_trash_fn: Callable[[Path], str] | None = None,
    ) -> None:
        self.cache = TaxKnowledgeCache(path, now=now)
        self.notes = TaxKnowledgeNotesStore(Path(path).parent / "notes", now=now, trash_fn=note_trash_fn)
        self._now = now
        self._note_trash_fn = note_trash_fn
        self.companies = companies
        self.company_views = company_views
        self._company_notes_lock = threading.Lock()
        self._company_notes_stores: dict[Path, TaxKnowledgeNotesStore] = {}
        self.provider = provider or OfficialWhitelistProvider(query_guard=self._guard)

    # ---- guards and settings ------------------------------------------------------------

    def _company_names(self) -> list[str] | None:
        """``None`` means the registry is unreadable: callers must not go online without the guard."""
        if self.companies is None:
            return []
        try:
            return [str(item.get("name") or "") for item in self.companies.list_companies()["companies"]]
        except Exception:  # Registry corruption is reported by the company pages; here it only blocks outbound.
            return None

    def _guard(self, query: str) -> None:
        names = self._company_names()
        if names is None:
            raise ProviderUnavailable("TAX_KB_GUARD_UNAVAILABLE", "公司清单暂时不可读，为防止泄漏已暂停联网检索。")
        check_outbound_query(query, names)

    def settings(self) -> dict:
        return {"revision": int(self.cache.meta("settings_revision", "1")),
                "cache_budget_mib": self.cache.stats()["budget_bytes"] // MIB,
                "online_enabled": self.cache.meta("online_enabled", "1") == "1",
                "default_region_code": self.cache.meta("default_region_code", "000000")}

    def _online(self) -> bool:
        return self.cache.meta("online_enabled", "1") == "1"

    def update_settings(self, body: dict) -> dict:
        current = self.settings()
        if body.get("revision") != current["revision"]:
            raise TaxKnowledgeError("TAX_KB_REVISION_CONFLICT", "设置已被其他窗口修改，请刷新后重试。", 409, revision=current["revision"])
        budget = body.get("cache_budget_mib", current["cache_budget_mib"])
        online = body.get("online_enabled", current["online_enabled"])
        region = body.get("default_region_code", current["default_region_code"])
        if type(budget) is not int or not MIN_BUDGET // MIB <= budget <= MAX_BUDGET // MIB:
            raise TaxKnowledgeError("TAX_KB_BUDGET_INVALID", "缓存上限必须是 16–256 之间的整数（MiB）。")
        if type(online) is not bool or not isinstance(region, str) or not re.fullmatch(r"\d{6}", region):
            raise TaxKnowledgeError("TAX_KB_SETTINGS_INVALID", "联网开关或默认地区码无效。")
        try:
            result = self.cache.set_budget(budget * MIB)
        except TaxKnowledgeCacheError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None
        self.cache.set_meta({"online_enabled": "1" if online else "0", "default_region_code": region,
                             "settings_revision": str(current["revision"] + 1)})
        return {"settings": self.settings(), "evicted": result["evicted"], "cache": self._cache_view()}

    def _cache_view(self) -> dict:
        stats = self.cache.stats()
        return {**stats, "min_budget_bytes": MIN_BUDGET, "max_budget_bytes": MAX_BUDGET,
                "path_hint": "runtime/local_state/tax_kb/cache.sqlite"}

    def _notes_summary(self) -> dict:
        records, corrupt = self.notes.list_notes()
        stale_count = sum(1 for item in records if self._compute_stale_refs(item["related_docs"]))
        return {
            "count": len(records),
            "stale_count": stale_count,
            "corrupt_count": corrupt,
            "path_hint": "runtime/local_state/tax_kb/notes/",
        }

    def _normalize_company_scope(self, company_id: str | None) -> str | None:
        """Keep None (global) strictly separate from empty string so "" can never skip the PII guard."""
        if company_id is None:
            return None
        cleaned = company_id.strip() if isinstance(company_id, str) else ""
        if not cleaned:
            raise TaxKnowledgeError("TAX_KB_COMPANY_NOT_FOUND", "公司编号无效。", 404)
        return cleaned

    def _company_notes_store(self, company_id: str) -> TaxKnowledgeNotesStore:
        """Company-scoped notes live inside a local company's folder and share one RLock per folder."""
        if self.companies is None:
            raise TaxKnowledgeError("TAX_KB_COMPANY_NOT_FOUND", "公司不存在。", 404)
        try:
            company = self.companies.get_company(company_id)["company"]
        except Exception:
            raise TaxKnowledgeError("TAX_KB_COMPANY_NOT_FOUND", "公司不存在或公司清单暂时不可读。", 404) from None
        # Server read-only bound companies may still have a present local root_path in companies.json;
        # enforce the same local-source-only boundary used by invoicing/etax/costs before touching disk.
        if self.company_views is not None:
            try:
                self.company_views.require_local_source(company_id)
            except CompanyRegistryError as exc:
                raise TaxKnowledgeError(
                    "TAX_KB_COMPANY_SOURCE_READONLY",
                    "当前公司绑定了只读服务器来源，不支持本公司资料夹解读笔记。",
                    exc.status_code,
                ) from None
        root = str(company.get("root_path") or "").strip()
        if not root or company.get("root_status") != "present":
            raise TaxKnowledgeError("TAX_KB_COMPANY_FOLDER_UNAVAILABLE", "公司资料夹不存在或不可用，无法归档公司级笔记。", 409)
        root_path = Path(root)
        if directory_entry(root_path)[0] != "present":
            raise TaxKnowledgeError("TAX_KB_COMPANY_FOLDER_UNAVAILABLE", "公司资料夹不可用或包含符号链接，已拒绝访问。", 409)
        notes_dir = Path(os.path.normpath(os.path.abspath(str(root_path / "税务解读笔记"))))
        with self._company_notes_lock:
            store = self._company_notes_stores.get(notes_dir)
            if store is None:
                store = TaxKnowledgeNotesStore(
                    notes_dir,
                    now=self._now,
                    trash_fn=self._note_trash_fn,
                    allow_unlink_fallback=False,
                    scope_label="本公司解读笔记",
                )
                self._company_notes_stores[notes_dir] = store
            return store

    def _notes_scope_store(self, company_id: str | None) -> TaxKnowledgeNotesStore:
        scope_id = self._normalize_company_scope(company_id)
        return self.notes if scope_id is None else self._company_notes_store(scope_id)

    def status(self, *, probe: bool = False) -> dict:
        online = self._online()
        if probe and online:
            # Probing is an explicit user action; nothing here runs on a timer.
            for source_id, result in self.provider.check_source_health().items():
                source = next(item for item in SOURCES if item.source_id == source_id)
                self.cache.record_source(source_id, source.name, source.authority_level, ok=result["ok"], error=result["error"])
        recorded = self.cache.source_status()
        sources = [{"source_id": source.source_id, "name": source.name,
                    "host": f"{source.host}:{source.port}" if source.port != 443 else source.host,
                    "authority_level": source.authority_level,
                    "status": recorded.get(source.source_id, {}).get("status", "unknown"),
                    "last_online_ok_at": recorded.get(source.source_id, {}).get("last_online_ok_at"),
                    "last_error": recorded.get(source.source_id, {}).get("last_error")} for source in SOURCES]
        return {"mode": "online_first" if online else "offline_only", "provider": self.provider.name,
                "online_search_configured": self.provider.search_configured(),
                "fgk_search_enabled": bool(getattr(self.provider, "fgk_enabled", False)),
                "znhd_search_enabled": bool(getattr(self.provider, "znhd_enabled", False)),
                "calendar_enabled": True,
                "znhd_province_count": len(ZNHD_HOSTS),
                "sources": sources, "cache": self._cache_view(), "notes": self._notes_summary(), "settings": self.settings()}

    # ---- search -------------------------------------------------------------------------

    @staticmethod
    def _filters(raw: dict) -> dict:
        filters = {key: raw.get(key) or None for key in ("authority_level", "source_type", "region_code", "tax_tag", "effective_status")}
        if filters["authority_level"] not in (None, *AUTHORITY_LEVELS) or filters["source_type"] not in (None, *SOURCE_TYPES) \
                or filters["effective_status"] not in (None, *EFFECTIVE_STATUSES):
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "筛选条件无效。")
        if filters["region_code"] is not None and not re.fullmatch(r"\d{6}", filters["region_code"]):
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "地区码必须是 6 位数字。")
        if filters["tax_tag"] is not None and len(filters["tax_tag"]) > 30:
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "税种标签过长。")
        filters["include_invalid"] = bool(raw.get("include_invalid"))
        return filters

    def search(self, query: str = "", *, page: int = 1, page_size: int = 20, scope: str = "auto", **raw_filters) -> dict:
        query = (query or "").strip()
        if len(query) > 100 or re.search(r"[\x00-\x1f\x7f]", query):
            raise TaxKnowledgeError("TAX_KB_QUERY_INVALID", "检索词需为 100 个字符以内的单行文本。")
        if page < 1 or not 1 <= page_size <= 100:
            raise TaxKnowledgeError("TAX_KB_QUERY_INVALID", "分页参数无效。")
        clean_scope = (scope or "auto").strip().lower()
        if clean_scope not in ("auto", "online", "local"):
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "查询范围无效，仅支持 auto、online 或 local。")
        filters = self._filters(raw_filters)
        names = self._company_names()
        try:
            # Inbound check applies to cache-only searches too, so one rule covers every path.
            check_outbound_query(query, names or [])
        except QueryRejected as exc:
            raise TaxKnowledgeError("TAX_KB_QUERY_PII", "检索词含有企业身份或业务数据，请改用政策关键词、文号或税种。", 422,
                                    reasons=exc.reasons) from None
        mode, reason, items = "local_cache", None, None
        if clean_scope != "local" and query and self._online():
            key = hashlib.sha256(json.dumps([self.provider.name, query, filters], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            items = self.cache.cached_search(key)
            mode = "cache_fresh"
            if items is None:
                try:
                    found = self.provider.search(query, filters)
                except (ProviderUnavailable, UrlBlocked) as exc:
                    mode, reason = "offline_cache", exc.code
                except QueryRejected as exc:
                    raise TaxKnowledgeError("TAX_KB_QUERY_PII", "检索词含有企业身份或业务数据。", 422, reasons=exc.reasons) from None
                else:
                    items = [
                        {
                            "doc_id": doc_key_for(item["external_key"]),
                            **{
                                key: item.get(key)
                                for key in (
                                    "external_key",
                                    "raw_url",
                                    "title",
                                    "doc_no",
                                    "authority_level",
                                    "source_type",
                                    "source_id",
                                    "issuer",
                                    "publish_date",
                                    "region_code",
                                )
                                if key in item
                            },
                        }
                        for item in found
                        if (not filters["authority_level"] or item["authority_level"] == filters["authority_level"])
                        and (not filters["source_type"] or item["source_type"] == filters["source_type"])
                    ]
                    self.cache.store_search(key, items)
                    mode = "online"
        elif clean_scope != "local" and query:
            mode, reason = "offline_cache", "TAX_KB_ONLINE_DISABLED"
        local = self.cache.search(query, filters=filters, limit=500)
        if items is None:
            merged = [_list_view(row) for row in local]
        else:
            cached = self.cache.by_doc_keys([item["doc_id"] for item in items])
            merged = [
                _list_view(cached[item["doc_id"]])
                if item["doc_id"] in cached
                else {
                    "doc_id": item["doc_id"],
                    "title": item["title"],
                    "doc_no": item["doc_no"],
                    "authority_level": item["authority_level"],
                    "source_type": item["source_type"],
                    "raw_url": item["raw_url"],
                    "source_id": item.get("source_id"),
                    "issuer": item.get("issuer"),
                    "publish_date": item.get("publish_date"),
                    "region_code": item.get("region_code"),
                    "cached": False,
                    "pinned": False,
                }
                for item in items
            ]
            seen = {item["doc_id"] for item in merged}
            merged += [_list_view(row) for row in local if row["doc_key"] not in seen]
        start = (page - 1) * page_size
        notice = OFFLINE_NOTICE.format(count=self.cache.stats()["document_count"]) if mode in ("offline_cache", "local_cache") else ""
        return {"mode": mode, "scope": clean_scope, "degraded_reason": reason, "notice": notice, "total": len(merged), "page": page,
                "page_size": page_size, "items": merged[start:start + page_size]}

    # ---- document detail ----------------------------------------------------------------

    def _record(self, url: str, *, ok: bool, error: str = "") -> None:
        from urllib.parse import urlsplit

        source = source_for_host(urlsplit(url).hostname or "")
        if source:
            self.cache.record_source(source.source_id, source.name, source.authority_level, ok=ok, error=error)

    def _fetch(self, url: str, external_key: str, etag: str | None, pinned: bool | None) -> str:
        """Returns ``"updated"`` or ``"not_modified"``; provider errors propagate to the caller."""
        try:
            fetched = self.provider.fetch_document(url, etag)
        except NotModified:
            self._record(url, ok=True)
            return "not_modified"
        except (ProviderUnavailable, UrlBlocked) as exc:
            self._record(url, ok=False, error=exc.code)
            raise
        self._record(url, ok=True)
        # Keep the id the user clicked even if the page redirected to its canonical address.
        fetched["external_key"] = external_key
        try:
            self.cache.upsert(fetched, "official_online", pinned=pinned)
        except TaxKnowledgeCacheError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None
        return "updated"

    def document(self, doc_id: str) -> dict:
        doc_id = _doc_id(doc_id)
        detail = self.cache.document(doc_id)
        if detail is not None:
            row = detail["document"]
            fresh = row["expires_at"] is None or row["expires_at"] > self.cache.stamp()
            if fresh:
                return self._detail_view(detail, mode="cache", stale=False)
            if not self._online():
                return self._detail_view(detail, mode="offline_cache", stale=True, reason="TAX_KB_ONLINE_DISABLED")
            try:
                outcome = self._fetch(row["raw_url"], row["external_key"], row["etag"], None)
            except (ProviderUnavailable, UrlBlocked) as exc:
                # Expired but readable: show the old full text, clearly marked, instead of failing the read.
                return self._detail_view(detail, mode="offline_cache", stale=True, reason=exc.code)
            if outcome == "not_modified":
                self.cache.renew(doc_id)
            return self._detail_view(self.cache.document(doc_id), mode="online", stale=False)
        candidate = self.cache.candidate(doc_id)
        if candidate is None:
            raise TaxKnowledgeError("TAX_KB_NOT_FOUND", "没有找到这篇文档，请重新检索。", 404)
        if not self._online():
            raise TaxKnowledgeError("TAX_KB_OFFLINE_UNCACHED", "当前处于离线模式且这篇文档尚未缓存，无法显示原文。", 503)
        try:
            self._fetch(candidate["raw_url"], candidate["external_key"], None, None)
        except (ProviderUnavailable, UrlBlocked) as exc:
            # Never return an empty body that looks like a successful read.
            raise TaxKnowledgeError("TAX_KB_OFFLINE_UNCACHED", "官方站点暂时无法访问且本机没有缓存这篇文档。", 503, upstream=exc.code) from None
        return self._detail_view(self.cache.document(doc_id), mode="online", stale=False)

    @staticmethod
    def _detail_view(detail: dict, *, mode: str, stale: bool, reason: str | None = None) -> dict:
        row = detail["document"]
        insight = detail["insight"]
        if insight is not None:
            insight = {**insight, "review_label": REVIEW_LABELS[insight["review_status"]]}
        document = {key: row[key] for key in ("title", "doc_no", "doc_no_norm", "authority_level", "source_type", "issuer", "publish_date",
                                              "effective_from", "effective_to", "effective_status", "region_code", "content_md",
                                              "raw_url", "content_hash", "fetch_mode", "fetched_at", "expires_at", "byte_size")}
        document |= {"doc_id": row["doc_key"], "tax_tags": json.loads(row["tax_tags_json"]), "pinned": bool(row["cache_pinned"])}
        return {"mode": mode, "stale": stale, "degraded_reason": reason, "document": document,
                "revision_alerts": detail["revision_alerts"], "related_qa": detail["related_qa"], "relations": detail["relations"],
                "insight": insight, "linked_rules": detail["linked_rules"]}

    # ---- company matching (local only) --------------------------------------------------

    def company_matches(self, company_id: str, *, limit: int = 50) -> dict:
        if self.companies is None:
            raise TaxKnowledgeError("TAX_KB_COMPANY_NOT_FOUND", "公司不存在。", 404)
        try:
            company = self.companies.get_company(company_id)["company"]
        except Exception:
            raise TaxKnowledgeError("TAX_KB_COMPANY_NOT_FOUND", "公司不存在或公司清单暂时不可读。", 404) from None
        taxpayer = company.get("current_taxpayer_type")
        label = company.get("current_taxpayer_label") if taxpayer else None
        # Region, accounting standard and industry are optional registry fields; a missing
        # value stays unknown (never assumed) and is disclosed in `unavailable_dimensions`.
        # Optional fields are matched only against literal document tags, never inferred.
        region = str(company.get("region_code") or "").strip() or None
        standard = str(company.get("accounting_standard") or "").strip() or None
        standard_label = str(company.get("accounting_standard_label") or "").strip() or None
        industry = str(company.get("industry") or "").strip() or None
        dimensions = {
            "region_code": region,
            "taxpayer_type": taxpayer,
            "taxpayer_label": label,
            "accounting_standard": standard,
            "accounting_standard_label": standard_label,
            "industry": industry,
            "tax_types": [],
        }
        unavailable = [
            name for name, value in (
                ("地区码", region), ("会计准则", standard), ("税费种认定", None),
                ("行业", industry), ("纳税人身份", label),
            ) if not value
        ]
        tags = [value for value in (label, standard_label, industry) if value]
        region_codes = ["000000"]
        if region:
            province = f"{region[:2]}0000"
            if province not in region_codes:
                region_codes.append(province)
            if region not in region_codes:
                region_codes.append(region)
        rows = self.cache.documents_with_tags(tags, region_codes, limit) if tags else []
        items = []
        for row in rows:
            row_tags = set(json.loads(row["tax_tags_json"]))
            reasons = []
            if label and label in row_tags:
                reasons.append(f"纳税人身份「{label}」与文档税种标签一致")
            if standard_label and standard_label in row_tags:
                reasons.append(f"会计准则「{standard_label}」与文档标签一致")
            if industry and industry in row_tags:
                reasons.append(f"行业「{industry}」与文档标签一致")
            if row["region_code"] == "000000":
                reasons.append("适用地区：全国")
            elif row["region_code"].endswith("0000"):
                reasons.append(f"适用地区：本省（{row['region_code']}）")
            else:
                reasons.append(f"适用地区：本地（{row['region_code']}）")
            items.append({**_list_view(row), "match_reasons": reasons})
        return {"mode": "local_cache", "company_id": company_id, "dimensions": dimensions, "unavailable_dimensions": unavailable,
                "items": items,
                "notice": "只在本机已缓存文档中按已登记的地区码、会计准则、行业与纳税人身份标签匹配，没有向公网发送任何公司信息。"}

    # ---- cache management ---------------------------------------------------------------

    def pin(self, doc_id: str, pinned: object) -> dict:
        if type(pinned) is not bool:
            raise TaxKnowledgeError("TAX_KB_SETTINGS_INVALID", "pinned 必须是布尔值。")
        try:
            return self.cache.set_pinned(_doc_id(doc_id), pinned)
        except TaxKnowledgeCacheError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None

    def clear(self, keep_pinned: object = True) -> dict:
        if type(keep_pinned) is not bool:
            raise TaxKnowledgeError("TAX_KB_SETTINGS_INVALID", "keep_pinned 必须是布尔值。")
        return self.cache.clear(keep_pinned=keep_pinned)

    def import_seed(self, package: object) -> dict:
        """Curated seed: schema + SHA-256 over canonical ``documents`` JSON, official hosts only, all-or-nothing."""
        if not isinstance(package, dict) or package.get("schema") != SEED_SCHEMA or not isinstance(package.get("documents"), list):
            raise TaxKnowledgeError("TAX_KB_SEED_INVALID", "种子包格式无效。")
        documents = package["documents"]
        if not 1 <= len(documents) <= MAX_SEED_DOCUMENTS:
            raise TaxKnowledgeError("TAX_KB_SEED_INVALID", f"种子包文档数量须在 1–{MAX_SEED_DOCUMENTS} 之间。")
        canonical = json.dumps(documents, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if package.get("sha256") != hashlib.sha256(canonical).hexdigest():
            raise TaxKnowledgeError("TAX_KB_SEED_HASH_MISMATCH", "种子包校验值不一致，未导入任何内容。")
        entries = []
        for item in documents:
            if not isinstance(item, dict):
                raise TaxKnowledgeError("TAX_KB_SEED_INVALID", "种子包文档格式无效。")
            try:
                validate_url(item.get("raw_url") or "")
            except UrlBlocked:
                raise TaxKnowledgeError("TAX_KB_SEED_INVALID", "种子包只能收录官方白名单站点的原文链接。") from None
            if type(item.get("pinned", False)) is not bool:
                raise TaxKnowledgeError("TAX_KB_SEED_INVALID", "pinned 必须是布尔值。")
            raw = {key: value for key, value in item.items() if key not in ("pinned", "insight")}
            entries.append((raw, item.get("pinned", False), item.get("insight")))
        try:
            return self.cache.import_seed(entries)
        except TaxKnowledgeCacheError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None

    # ---- 12366 monthly calendar ---------------------------------------------------------

    def calendar(self, month: str, region_code: str = "000000") -> dict:
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", str(month or "")):
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "month 必须是 YYYY-MM。")
        raw_region = (region_code or "000000").strip()
        resolved_label = "全国"
        if raw_region == "000000":
            region = "000000"
        else:
            province = resolve_province_for_region(raw_region)
            if province is None:
                raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "region_code 必须是 000000 或 36 个省级/地市级 6 位税务代码。")
            region = province.region_code
            resolved_label = province.label
        key = hashlib.sha256(f"calendar:{self.provider.name}:{month}:{region}".encode()).hexdigest()
        cached = self.cache.cached_search(key)
        if isinstance(cached, list) and cached and isinstance(cached[0], dict):
            return {**cached[0], "mode": "cache_fresh"}
        if not self._online():
            return {
                "month": month,
                "region_code": region,
                "region_label": resolved_label,
                "status": "offline",
                "mode": "offline_cache",
                "notice": "当前处于离线模式，无法获取 12366 办税日历；请联网后再核验当期申报期限。",
                "items": [],
                "source_url": "https://12366.chinatax.gov.cn/bsfw/calendar/main",
            }
        try:
            fetched = self.provider.fetch_calendar(month, region)
        except (ProviderUnavailable, UrlBlocked) as exc:
            self._record("https://12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth", ok=False, error=exc.code)
            return {
                "month": month,
                "region_code": region,
                "region_label": resolved_label,
                "status": "offline",
                "mode": "offline_cache",
                "degraded_reason": exc.code,
                "notice": "12366 办税日历暂不可达，无法核实当月征期（不可视作无需申报）。",
                "items": [],
                "source_url": "https://12366.chinatax.gov.cn/bsfw/calendar/main",
            }
        self._record("https://12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth", ok=True)
        # Store as a non-candidate payload in tax_kb_search_cache without polluting tax_kb_candidates.
        with self.cache._lock, self.cache._db() as db:
            from invoice_hub.storage.tax_kb_cache import SEARCH_TTL

            now = self.cache.stamp()
            db.execute(
                "INSERT OR REPLACE INTO tax_kb_search_cache VALUES (?, ?, ?, ?)",
                (key, json.dumps([fetched], ensure_ascii=False), now, self.cache.stamp(SEARCH_TTL)),
            )
        return {**fetched, "mode": "online"}

    # ---- K1.5 insights & global Markdown notes ------------------------------------------

    def _guard_user_text(self, *parts: object) -> None:
        """Check human/Agent authored titles, checklists, and note Markdown for company PII."""
        names = self._company_names()
        if names is None:
            raise TaxKnowledgeError("TAX_KB_GUARD_UNAVAILABLE", "公司清单暂时不可读，为防止企业隐私泄漏已暂停保存。", 503)
        text = "\n".join(str(part or "") for part in parts if part is not None)
        try:
            check_outbound_query(text, names)
        except QueryRejected as exc:
            raise TaxKnowledgeError(
                "TAX_KB_QUERY_PII",
                "内容疑似包含企业名称、税号、发票号或业务金额，全局知识库与笔记禁止保存具体企业隐私。",
                422,
                reasons=exc.reasons,
            ) from None

    def put_insight(self, doc_id: str, body: object) -> dict:
        doc_id = _doc_id(doc_id)
        if not isinstance(body, dict):
            raise TaxKnowledgeError("TAX_KB_INVALID_INSIGHT", "预解读请求体必须是 JSON 对象。")
        pin_document = bool(body.get("pin_document"))
        step_texts = [item.get("text") for item in (body.get("action_steps") or []) if isinstance(item, dict)]
        pit_texts = [item.get("text") for item in (body.get("pitfalls") or []) if isinstance(item, dict)]
        cpa_texts = [item.get("text") for item in (body.get("cpa_notes") or []) if isinstance(item, dict)]
        checklist = [item for item in (body.get("applicability_checklist") or []) if isinstance(item, str)]
        self._guard_user_text(body.get("one_sentence"), *checklist, *step_texts, *pit_texts, *cpa_texts)
        insight_payload = {key: value for key, value in body.items() if key != "pin_document"}
        try:
            self.cache.put_insight(doc_id, insight_payload)
            if pin_document:
                self.cache.set_pinned(doc_id, True)
        except TaxKnowledgeCacheError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None
        return self.document(doc_id)

    def _enrich_related_docs_for_write(self, raw_related: object, *, pin_related: bool = False) -> list[dict]:
        if not isinstance(raw_related, list):
            return []
        enriched: list[dict] = []
        ids: list[str] = []
        for entry in raw_related:
            if isinstance(entry, str) and entry.strip():
                ids.append(entry.strip())
                enriched.append({"doc_id": entry.strip()})
            elif isinstance(entry, dict) and str(entry.get("doc_id") or "").strip():
                doc_id = str(entry["doc_id"]).strip()
                ids.append(doc_id)
                enriched.append(dict(entry))
            else:
                enriched.append(entry)  # Let TaxKnowledgeNotesStore raise the canonical validation error.
        cached_map = self.cache.by_doc_keys([item for item in ids if re.fullmatch(r"[0-9a-f]{24}", item)])
        out: list[dict] = []
        for entry in enriched:
            if not isinstance(entry, dict):
                out.append(entry)
                continue
            doc_id = str(entry.get("doc_id") or "").strip()
            row = cached_map.get(doc_id)
            if row is not None:
                if pin_related:
                    try:
                        self.cache.set_pinned(doc_id, True)
                    except TaxKnowledgeCacheError:
                        pass
                out.append({
                    "doc_id": doc_id,
                    "doc_no": entry.get("doc_no") or row.get("doc_no"),
                    "authority_level": entry.get("authority_level") or row["authority_level"],
                    "title": entry.get("title") or row["title"],
                    "source_content_hash": entry.get("source_content_hash") or row["content_hash"],
                    "source_effective_status": entry.get("source_effective_status") or row["effective_status"],
                })
            else:
                out.append(entry)
        return out

    def _compute_stale_refs(self, related_docs: list[dict]) -> list[dict]:
        stale: list[dict] = []
        for ref in related_docs:
            doc_id = ref["doc_id"]
            detail = self.cache.document(doc_id, touch=False)
            if detail is None:
                continue
            row = detail["document"]
            reasons: list[str] = []
            saved_hash = ref.get("source_content_hash") or ""
            if saved_hash and row["content_hash"] != saved_hash:
                reasons.append("正文内容哈希已更新")
            if row["effective_status"] in ("PARTIAL", "INVALID"):
                reasons.append(f"效力状态已变为 {row['effective_status']}")
            alerts = detail.get("revision_alerts") or []
            if alerts:
                reasons.append(f"存在 {len(alerts)} 条修订/废止上游关联")
            if reasons:
                stale.append({
                    "doc_id": doc_id,
                    "doc_no": row.get("doc_no") or ref.get("doc_no"),
                    "title": row["title"],
                    "current_effective_status": row["effective_status"],
                    "reasons": reasons,
                })
        return stale

    def _note_view(self, record: dict, *, include_body: bool, company_id: str | None = None) -> dict:
        stale_refs = self._compute_stale_refs(record["related_docs"])
        cached_map = self.cache.by_doc_keys([ref["doc_id"] for ref in record["related_docs"]])
        related_view = [
            {
                **ref,
                "cached": ref["doc_id"] in cached_map,
                "current_effective_status": cached_map[ref["doc_id"]]["effective_status"]
                if ref["doc_id"] in cached_map else None,
                "current_title": cached_map[ref["doc_id"]]["title"] if ref["doc_id"] in cached_map else ref.get("title"),
            }
            for ref in record["related_docs"]
        ]
        labels = COMPANY_NOTE_REVIEW_LABELS if company_id is not None else NOTE_REVIEW_LABELS
        view = {
            "schema": record["schema"],
            "note_id": record["note_id"],
            "title": record["title"],
            "created_at": record["created_at"],
            "updated_at": record["updated_at"],
            "revision": record["revision"],
            "author_kind": record["author_kind"],
            "agent_source": record["agent_source"],
            "model_version": record["model_version"],
            "review_status": record["review_status"],
            "review_label": labels.get(record["review_status"], labels["ai_draft"]),
            "tax_tags": record["tax_tags"],
            "region_code": record["region_code"],
            "related_docs": related_view,
            "stale_refs": stale_refs,
            "stale_count": len(stale_refs),
            "byte_size": record["byte_size"],
            "excerpt": record["body_md"].replace("\n", " ")[:180],
        }
        if include_body:
            view["body_md"] = record["body_md"]
            view["raw_markdown"] = record["raw_markdown"]
        return view

    def list_notes(
        self,
        *,
        q: str = "",
        doc_id: str = "",
        tax_tag: str = "",
        review_status: str = "",
        stale_only: bool = False,
        page: int = 1,
        page_size: int = 20,
        company_id: str | None = None,
    ) -> dict:
        if page < 1 or not 1 <= page_size <= 100:
            raise TaxKnowledgeError("TAX_KB_QUERY_INVALID", "分页参数无效。")
        if doc_id and not re.fullmatch(r"[0-9a-f]{24}", doc_id):
            raise TaxKnowledgeError("TAX_KB_NOT_FOUND", "文档编号无效。", 404)
        if review_status and review_status not in NOTE_REVIEW_STATUSES:
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "笔记复核状态筛选无效。")
        scope_id = self._normalize_company_scope(company_id)
        try:
            records, corrupt_count = self._notes_scope_store(scope_id).list_notes()
        except TaxKnowledgeNoteError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code, **exc.extra) from None

        needle = (q or "").strip().casefold()
        views = []
        for rec in records:
            if doc_id and not any(ref["doc_id"] == doc_id for ref in rec["related_docs"]):
                continue
            if tax_tag and tax_tag not in rec["tax_tags"]:
                continue
            if review_status and rec["review_status"] != review_status:
                continue
            if needle:
                hay = "\n".join([
                    rec["title"],
                    rec["note_id"],
                    " ".join(rec["tax_tags"]),
                    " ".join(str(ref.get("doc_no") or "") for ref in rec["related_docs"]),
                    rec["body_md"],
                ]).casefold()
                if needle not in hay:
                    continue
            view = self._note_view(rec, include_body=False, company_id=scope_id)
            if stale_only and view["stale_count"] == 0:
                continue
            views.append(view)
        start = (page - 1) * page_size
        return {
            "total": len(views),
            "page": page,
            "page_size": page_size,
            "corrupt_count": corrupt_count,
            "items": views[start : start + page_size],
        }

    def get_note(self, note_id: str, *, company_id: str | None = None) -> dict:
        scope_id = self._normalize_company_scope(company_id)
        try:
            record = self._notes_scope_store(scope_id).get_note(note_id)
        except TaxKnowledgeNoteError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code, **exc.extra) from None
        return self._note_view(record, include_body=True, company_id=scope_id)

    def _pin_related_docs_after_write(self, related: list[dict]) -> None:
        for ref in related:
            doc_id = str(ref.get("doc_id") or "").strip()
            if doc_id:
                try:
                    self.cache.set_pinned(doc_id, True)
                except TaxKnowledgeCacheError:
                    pass

    def create_note(self, body: object, *, company_id: str | None = None) -> dict:
        if not isinstance(body, dict):
            raise TaxKnowledgeError("TAX_KB_NOTE_INVALID", "笔记请求体必须是 JSON 对象。")
        scope_id = self._normalize_company_scope(company_id)
        store = self._notes_scope_store(scope_id)
        pin_related = bool(body.get("pin_related_docs"))
        payload = {k: v for k, v in body.items() if k != "pin_related_docs"}
        raw_md = payload.get("raw_markdown")
        enriched_related: list[dict] = []
        if isinstance(raw_md, str) and raw_md.strip():
            # Strip YAML frontmatter before PII guard so 24-char doc_id / 64-char sha256 don't trip long-hex rules.
            from invoice_hub.storage.tax_kb_notes import parse_note_markdown

            try:
                parsed_meta, parsed_body = parse_note_markdown(raw_md)
            except TaxKnowledgeNoteError as exc:
                raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None
            if scope_id is None:
                self._guard_user_text(
                    payload.get("title") or parsed_meta.get("title"),
                    payload.get("body_md") or parsed_body,
                    *(payload.get("tax_tags") or parsed_meta.get("tax_tags") or []),
                )
            rel_input = payload.get("related_docs") if "related_docs" in payload else parsed_meta.get("related_docs")
            if rel_input is not None:
                enriched_related = self._enrich_related_docs_for_write(rel_input, pin_related=False)
                payload["related_docs"] = enriched_related
        else:
            raw_tags = payload.get("tax_tags")
            tags: list[object] = list(raw_tags) if isinstance(raw_tags, list) else []
            if scope_id is None:
                self._guard_user_text(payload.get("title"), payload.get("body_md"), *tags)
            if "related_docs" in payload:
                enriched_related = self._enrich_related_docs_for_write(payload.get("related_docs"), pin_related=False)
                payload["related_docs"] = enriched_related
        try:
            record = store.create_note(payload)
        except TaxKnowledgeNoteError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code, **exc.extra) from None
        # Only mutate global cache pin state after the note write has durably succeeded.
        if pin_related and enriched_related:
            self._pin_related_docs_after_write(enriched_related)
        return self._note_view(record, include_body=True, company_id=scope_id)

    def update_note(self, note_id: str, body: object, *, company_id: str | None = None) -> dict:
        if not isinstance(body, dict):
            raise TaxKnowledgeError("TAX_KB_NOTE_INVALID", "笔记请求体必须是 JSON 对象。")
        scope_id = self._normalize_company_scope(company_id)
        store = self._notes_scope_store(scope_id)
        pin_related = bool(body.get("pin_related_docs"))
        payload = {k: v for k, v in body.items() if k != "pin_related_docs"}
        raw_md = payload.get("raw_markdown")
        enriched_related: list[dict] = []
        if isinstance(raw_md, str) and raw_md.strip():
            from invoice_hub.storage.tax_kb_notes import parse_note_markdown

            try:
                parsed_meta, parsed_body = parse_note_markdown(raw_md)
            except TaxKnowledgeNoteError as exc:
                raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None
            if scope_id is None:
                self._guard_user_text(
                    payload.get("title") or parsed_meta.get("title"),
                    payload.get("body_md") or parsed_body,
                    *(payload.get("tax_tags") or parsed_meta.get("tax_tags") or []),
                )
            rel_input = payload.get("related_docs") if "related_docs" in payload else parsed_meta.get("related_docs")
            if rel_input is not None:
                enriched_related = self._enrich_related_docs_for_write(rel_input, pin_related=False)
                payload["related_docs"] = enriched_related
        else:
            raw_tags = payload.get("tax_tags")
            tags: list[object] = list(raw_tags) if isinstance(raw_tags, list) else []
            if scope_id is None:
                self._guard_user_text(payload.get("title"), payload.get("body_md"), *tags)
            if "related_docs" in payload:
                enriched_related = self._enrich_related_docs_for_write(payload.get("related_docs"), pin_related=False)
                payload["related_docs"] = enriched_related
        try:
            record = store.update_note(note_id, payload)
        except TaxKnowledgeNoteError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code, **exc.extra) from None
        if pin_related and enriched_related:
            self._pin_related_docs_after_write(enriched_related)
        return self._note_view(record, include_body=True, company_id=scope_id)

    def delete_note(
        self, note_id: str, *, company_id: str | None = None, expected_revision: int | None = None
    ) -> dict:
        scope_id = self._normalize_company_scope(company_id)
        try:
            return self._notes_scope_store(scope_id).delete_note(note_id, expected_revision=expected_revision)
        except TaxKnowledgeNoteError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code, **exc.extra) from None
