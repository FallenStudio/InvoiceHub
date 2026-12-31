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
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from invoice_hub.services.company_directory_guard import directory_entry
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.tax_kb_catalog import GUIDE_SOURCE, cached_attachments
from invoice_hub.services.tax_kb_providers import (
    FORM_PATH,
    SOURCES,
    TAX_12366,
    TAX_12366_DETAIL_PATHS,
    ZNHD_BY_REGION,
    ZNHD_FIELDS,
    ZNHD_HOSTS,
    NotModified,
    OfficialWhitelistProvider,
    ProviderUnavailable,
    QueryRejected,
    TaxKnowledgeProvider,
    UrlBlocked,
    check_outbound_query,
    normalize_doc_no,
    readable_reference,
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
    SEARCH_SORTS,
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


def _official_link(url: str) -> str | None:
    try:
        target = validate_url(url)
    except UrlBlocked:
        return None
    parts = urlsplit(target)
    # The original URL (including field) is the cache, note and relation key.
    # Only the browser uses /detail, otherwise the official SPA opens its index.
    if parts.hostname in ZNHD_HOSTS and parts.path == "/znhdzsknsrd/":
        match = re.fullmatch(r"id=([1-9][0-9]{0,18})(?:&field=18[0-4])?", parts.query)
        if not match:
            return None
        return f"https://{parts.netloc}/znhdzsknsrd/detail?id={match[1]}"
    if parts.hostname == "12366.chinatax.gov.cn" and parts.path == "/sscx/detail" and parts.query.endswith("&flag=5"):
        return f"{TAX_12366}{FORM_PATH}?{parts.query}" if readable_reference(target) else None
    return target


def _station(code: str | None):
    if not code or code == "000000":
        return ZNHD_BY_REGION["110000"]
    province = resolve_province_for_region(code)
    if not province:
        raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "请选择已接入的地区。")
    return province


def _list_view(row: dict) -> dict:
    extras = json.loads(row.get("extras_json") or "{}")
    return {"doc_id": row["doc_key"], "title": row["title"], "doc_no": row["doc_no"], "authority_level": row["authority_level"],
            "validity_label": extras.get("validity_label"), "region_label": extras.get("region_label"),
            "source_type": row["source_type"], "issuer": row["issuer"], "publish_date": row["publish_date"],
            "effective_from": row["effective_from"],
            "effective_status": row["effective_status"], "region_code": row["region_code"], "tax_tags": json.loads(row["tax_tags_json"]),
            "raw_url": row["raw_url"], "official_url": _official_link(row["raw_url"]),
            "cached": True, "pinned": bool(row["cache_pinned"]), "byte_size": row["byte_size"]}


def _online_view(item: dict, cached: dict | None) -> dict:
    view = _list_view(cached) if cached else {
        "cached": False, "pinned": False, "effective_status": "UNKNOWN", "issuer": None,
        "effective_from": None, "publish_date": None, "region_code": None, "doc_no": None,
    }
    # Online pages own their row identity and current status. A stored
    # article can supplement missing fields, not replace a new page with
    # yesterday's title, authority or validity (notably the old yxx mapping).
    # A legacy HTML search hit has only link text. Its missing document
    # number cannot demote a statute classified from the full text.
    if cached and item.get("source_id") not in ("chinatax_znhd", *TAX_12366_DETAIL_PATHS):
        return view | {"source_id": item.get("source_id")}
    for key, value in item.items():
        if key not in ("external_key", "metadata_version") and value is not None:
            view[key] = value
    if item.get("source_id") == "chinatax_znhd":
        view["doc_no"] = item.get("doc_no")
        view["validity_label"] = item.get("validity_label")
        view["publish_date"] = item.get("publish_date")
    elif item.get("source_id") == GUIDE_SOURCE and cached and cached["publish_date"] and cached["title"] == item["title"]:
        view["publish_date"] = cached["publish_date"]
    view["official_url"] = _official_link(item["raw_url"])
    return view


def _date_rank(value: str | None) -> int | None:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value).toordinal()
    except ValueError:
        return None


def _document_sort_key(item: dict, sort_by: str) -> tuple:
    field = "effective_from" if sort_by == "effective_from_desc" else "publish_date"
    day = _date_rank(item.get(field))
    date_key = (day is None, (day or 0) if sort_by == "publish_date_asc" else -(day or 0), item["doc_id"])
    if sort_by == "authority":
        return (item["authority_level"] != "A_STATUTE", *date_key)
    if sort_by == "pinned_cached":
        return (not item["pinned"], not item["cached"], *date_key)
    return date_key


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

    def close(self) -> None:
        if isinstance(self.provider, OfficialWhitelistProvider):
            self.provider.close()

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
        if type(online) is not bool or not isinstance(region, str) or not re.fullmatch(r"[0-9]{6}", region):
            raise TaxKnowledgeError("TAX_KB_SETTINGS_INVALID", "联网开关或默认地区码无效。")
        _station(region)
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

    def status(self, *, probe: bool = False, region_code: str = "") -> dict:
        online = self._online()
        selected = region_code or self.settings()["default_region_code"]
        # An old unrecognized setting must still allow opening Settings to fix it.
        if not region_code and selected != "000000" and not resolve_province_for_region(selected):
            if probe:
                raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "请先选择有效的节点地区。")
            selected = "000000"
        province = _station(selected)
        host = f"znhd.{province.slug}.chinatax.gov.cn"

        def status_key(source_id: str) -> str:
            return f"{source_id}:{host}" if source_id == "chinatax_znhd" else source_id

        if probe and online:
            try:
                self._guard("")
                observations = self.provider.check_source_health(selected)
            except ProviderUnavailable as exc:
                raise TaxKnowledgeError(exc.code, exc.message, 503) from None
            for source_id, result in observations.items():
                source = next(item for item in SOURCES if item.source_id == source_id)
                self.cache.record_source(status_key(source_id), source.name, source.authority_level, ok=result["ok"], error=result["error"])
        recorded = self.cache.source_status()
        sources = []
        for source in SOURCES:
            row = recorded.get(status_key(source.source_id), {})
            regional = source.source_id == "chinatax_znhd"
            sources.append({"source_id": source.source_id, "name": f"{province.label}公开数据节点" if regional else source.name,
                            "host": f"{host}:8443" if regional else source.host,
                            "authority_level": source.authority_level, "status": row.get("status", "unknown"),
                            "last_online_ok_at": row.get("last_online_ok_at"), "last_checked_at": row.get("last_checked_at"),
                            "last_error": row.get("last_error")})
        return {"mode": "online_first" if online else "offline_only", "provider": self.provider.name,
                "online_search_configured": self.provider.search_configured(),
                "fgk_search_enabled": bool(getattr(self.provider, "fgk_enabled", False)),
                "znhd_search_enabled": bool(getattr(self.provider, "znhd_enabled", False)),
                "calendar_enabled": True,
                "znhd_province_count": len(ZNHD_HOSTS),
                "region_code": selected, "sources": sources, "cache": self._cache_view(), "notes": self._notes_summary(),
                "settings": self.settings()}

    # ---- search -------------------------------------------------------------------------

    def catalog(self, source_id: str, region_code: str = "000000", *, local_only: bool = False) -> dict:
        if source_id not in ("chinatax_znhd", GUIDE_SOURCE):
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "该来源不提供目录。")
        region = _station(region_code).region_code if source_id == "chinatax_znhd" else "000000"
        key = f"catalog:{self.provider.name}:{source_id}:{region}"
        nodes = self.cache.cached_search(key)
        if nodes is not None:
            return {"mode": "cache_fresh", "items": nodes}
        if local_only or not self._online():
            raise TaxKnowledgeError("TAX_KB_OFFLINE_UNCACHED", "本机没有近期目录，请联网后再打开。", 503)
        if not isinstance(self.provider, OfficialWhitelistProvider):
            raise TaxKnowledgeError("TAX_KB_ONLINE_SEARCH_UNCONFIGURED", "当前来源不支持目录。", 503)
        try:
            nodes = self.provider.fetch_catalog(source_id, region)
        except (ProviderUnavailable, UrlBlocked) as exc:
            raise TaxKnowledgeError(exc.code, "暂时无法读取官网目录，请重试。", 503) from None
        self.cache.store_auxiliary(key, nodes)
        return {"mode": "online", "items": nodes}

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
        if source_id := raw.get("source_id"):
            if source_id not in (*TAX_12366_DETAIL_PATHS, "chinatax_znhd"):
                raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "检索来源无效。")
            filters["source_id"] = source_id
        if category := raw.get("category"):
            if source_id != "chinatax_znhd" or category not in ZNHD_FIELDS:
                raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "知识库栏目无效。")
            filters["category"] = category
        filters["include_invalid"] = bool(raw.get("include_invalid"))
        return filters

    def search(
        self, query: str = "", *, page: int = 1, page_size: int = 20, scope: str = "auto",
        sort_by: str | None = None, browse: bool = False, topic_id: str = "", **raw_filters,
    ) -> dict:
        query = (query or "").strip()
        if len(query) > 100 or re.search(r"[\x00-\x1f\x7f]", query):
            raise TaxKnowledgeError("TAX_KB_QUERY_INVALID", "检索词需为 100 个字符以内的单行文本。")
        if page < 1 or not 1 <= page_size <= 100 or page * page_size > 2_147_483_647:
            raise TaxKnowledgeError("TAX_KB_QUERY_INVALID", "分页参数无效。")
        clean_scope = (scope or "auto").strip().lower()
        if clean_scope not in ("auto", "online", "local"):
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "查询范围无效，仅支持 auto、online 或 local。")
        if sort_by is None:
            sort_by = "relevance" if query else "publish_date_desc"
        if sort_by not in SEARCH_SORTS:
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "排序方式无效。")
        filters = self._filters(raw_filters)
        names = self._company_names()
        try:
            # Inbound check applies to cache-only searches too, so one rule covers every path.
            check_outbound_query(query, names or [])
        except QueryRejected as exc:
            raise TaxKnowledgeError("TAX_KB_QUERY_PII", "检索词含有企业身份或业务数据，请改用政策关键词、文号或税种。", 422,
                                    reasons=exc.reasons) from None
        mode, reason, items = "local_cache", None, None
        strict_online = clean_scope == "online"
        source_id = filters.get("source_id")
        if strict_online and source_id == "chinatax_znhd":
            _station(filters["region_code"])
        # No implicit browse on mount, tab, scope or region changes. Only a
        # deliberate column/directory action may send an empty search.
        if browse and (query or not strict_online or not (filters.get("category") or topic_id)):
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "浏览时请明确选择官方栏目或目录。")
        if topic_id:
            if (not strict_online or source_id not in ("chinatax_znhd", GUIDE_SOURCE)
                    or not (query or browse) or not re.fullmatch(r"[1-9][0-9]{0,6}", topic_id)):
                raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "目录筛选无效。")
            # Never send an arbitrary client-supplied number to a public site.
            catalog = self.catalog(str(source_id), filters.get("region_code") or "000000", local_only=True)
            node = next((row for row in catalog["items"] if row["id"] == topic_id), None)
            if not node or (source_id != GUIDE_SOURCE and (not node["parent_id"] or not filters.get("category")
                            or node["category"] and node["category"] != filters["category"])):
                raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "请重新选择当前站点和栏目下的目录。")
            filters.update(topic_id=node["id"], topic_group=node["group"])
            if source_id == GUIDE_SOURCE:
                filters["topic_label"] = node["label"]
        page_info = None
        # An individual official list has its own page boundaries. Combined
        # searches (including legacy auto) still merge and sort before slicing.
        page_provider = self.provider if strict_online and source_id and isinstance(self.provider, OfficialWhitelistProvider) else None
        if clean_scope != "local" and (query or browse) and self._online():
            identity = [self.provider.name, query, filters]
            if page_provider:
                identity.append({"page": page, "page_size": page_size, "version": 2})
            key = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            snapshot = self.cache.cached_search(key)
            if isinstance(snapshot, dict):
                items, page_info = snapshot["items"], snapshot["page_info"]
            else:
                items = snapshot
            mode = "cache_fresh"
            if items is None:
                try:
                    if page_provider:
                        result = page_provider.search_page(query, filters, page, page_size)
                        found = result.items
                        page_info = {"total": result.total, "rows": result.row_count}
                    else:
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
                                    "effective_from",
                                    "effective_status",
                                    "validity_label",
                                    "region_code",
                                    "region_label",
                                    "metadata_version",
                                )
                                if key in item
                            },
                        }
                        for item in found
                        if (not filters["authority_level"] or item["authority_level"] == filters["authority_level"])
                        and (not filters["source_type"] or item["source_type"] == filters["source_type"])
                    ]
                    self.cache.store_search(key, items, page_info=page_info)
                    mode = "online"
        elif clean_scope != "local" and (query or browse):
            mode, reason = "offline_cache", "TAX_KB_ONLINE_DISABLED"
        local_filters = filters
        if source_id in TAX_12366_DETAIL_PATHS:
            local_filters = filters | {"source_url_prefix": f"{TAX_12366}{TAX_12366_DETAIL_PATHS[source_id]}?"}
        local = [] if strict_online else self.cache.search(query, filters=local_filters, limit=500, sort_by=sort_by)
        if strict_online and items is None:
            mode = "online_unavailable" if reason else "online_query_required"
        if items is None:
            merged = [_list_view(row) for row in local]
        else:
            unique: dict[str, dict] = {}
            for item in items:
                unique.setdefault(item["doc_id"], item)
            cached = self.cache.by_doc_keys(list(unique))
            merged = [_online_view(item, cached.get(item["doc_id"])) for item in unique.values()]
            merged += [_list_view(row) for row in local if row["doc_key"] not in unique]
        for item in merged:
            for field in ("publish_date", "effective_from"):
                if _date_rank(item.get(field)) is None:
                    item[field] = None
        if sort_by != "relevance":
            merged.sort(key=lambda item: _document_sort_key(item, sort_by))
        start = 0 if page_info is not None else (page - 1) * page_size
        total = len(merged)
        notice = OFFLINE_NOTICE.format(count=self.cache.stats()["document_count"]) if mode in ("offline_cache", "local_cache") else ""
        if mode == "online_unavailable":
            notice = "当前无法完成官方联网查询，可切换到「本地缓存」查阅已存文档，或前往官网核对。"
            if reason == "TAX_KB_PAGE_MISMATCH":
                notice = "官网返回的页码或条数与请求不符，请重试或回到第一页。"
        if page_info is not None:
            messages = []
            if page_info["total"] is None:
                messages.append("官网未提供总数，仅显示本页。")
            else:
                total = page_info["total"]
            if (page_info["total"] is None or total > page_size) and sort_by != "relevance":
                messages.append("当前排序仅适用于本页。")
            if skipped := page_info["rows"] - len(merged):
                messages.append(f"本页有 {skipped} 条重复或暂不能展示的记录，可到官网核对。")
            notice = "".join(messages)
        elif source_id and mode in ("online", "cache_fresh"):
            notice = "仅展示官网首页与本次候选，排序限于本次结果。"
        elif strict_online and mode in ("online", "cache_fresh"):
            # Combined tabs only merge a limited set of hits. Their count
            # cannot be treated as an official total, even when it is zero.
            notice = "本栏目仅汇总部分结果。要逐页查阅，请切换到「税费知识库」或 12366 专项。"
        return {"mode": mode, "scope": clean_scope, "degraded_reason": reason, "notice": notice, "total": total, "page": page,
                "official_total": page_info["total"] if page_info is not None else None,
                "sort_scope": "page" if page_info is not None and sort_by != "relevance" else "results",
                "page_size": page_size, "sort_by": sort_by, "items": merged[start:start + page_size]}

    # ---- document detail ----------------------------------------------------------------

    def _record(self, url: str, *, ok: bool, error: str = "") -> None:
        host = urlsplit(url).hostname or ""
        source = source_for_host(host)
        if source:
            source_id = f"{source.source_id}:{host}" if host in ZNHD_HOSTS else source.source_id
            self.cache.record_source(source_id, source.name, source.authority_level, ok=ok, error=error)

    def _fetch(self, url: str, external_key: str, etag: str | None, pinned: bool | None) -> str:
        """Returns ``"updated"`` or ``"not_modified"``; provider errors propagate to the caller."""
        try:
            self._guard("")
            fetched = self.provider.fetch_document(url, etag)
            if fetched.get("source_id") == "chinatax_12366_law" and isinstance(self.provider, OfficialWhitelistProvider):
                if urlsplit(url).query.endswith("&flag=5"):
                    candidate = self.cache.candidate(doc_key_for(external_key))
                    if not candidate or candidate["raw_url"] != url or candidate["title"] != fetched["title"]:
                        raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "表证单书标题与所选条目不符。")
                try:
                    fetched["attachments"] = self.provider.law_attachments(url)
                except (ProviderUnavailable, UrlBlocked):
                    # The already verified article remains readable if just
                    # the separate attachment index is unavailable.
                    fetched["attachments_unavailable"] = True
        except NotModified:
            self._record(url, ok=True)
            return "not_modified"
        except (ProviderUnavailable, UrlBlocked) as exc:
            self._record(url, ok=False, error=exc.code)
            raise
        self._record(url, ok=True)
        # Keep the id the user clicked even if the page redirected to its canonical address.
        fetched["external_key"] = external_key
        if fetched.get("source_id") == "chinatax_znhd":
            # Official detail often starts with notes about another statute.
            # Only the same live candidate can supply this document's own number.
            hit = self.cache.search_metadata(doc_key_for(external_key), url)
            if (hit and hit.get("source_id") == "chinatax_znhd" and hit.get("title") == fetched["title"]
                    and hit.get("metadata_version") == 2):
                fetched["effective_status"] = hit["effective_status"]
                fetched["validity_label"] = hit.get("validity_label")
                if hit.get("doc_no"):
                    fetched["doc_no"] = hit["doc_no"]
                    fetched["doc_no_norm"] = normalize_doc_no(hit["doc_no"])
                    for key in ("issuer", "authority_level", "source_type"):
                        fetched[key] = hit[key]
                if _date_rank(hit.get("publish_date")) is not None:
                    fetched["publish_date"] = hit["publish_date"]
                if hit.get("region_code"):
                    fetched["region_code"] = hit["region_code"]
        if fetched.get("source_id") in TAX_12366_DETAIL_PATHS and not fetched.get("publish_date"):
            published = self.cache.search_publication_date(doc_key_for(external_key), url)
            if _date_rank(published) is not None:
                fetched["publish_date"] = published
        try:
            self.cache.upsert(fetched, "official_online", pinned=pinned)
        except TaxKnowledgeCacheError as exc:
            raise TaxKnowledgeError(exc.code, exc.message, exc.status_code) from None
        return "updated"

    def _reference(self, parent_id: str, doc_id: str) -> dict | None:
        # Re-resolve from the saved parent on click. A note, seed, guessed
        # hash or URL supplied by the client cannot authorize a new fetch.
        parent = self.cache.document(_doc_id(parent_id), touch=False)
        if parent and parent["document"]["fetch_mode"] == "official_online":
            for link in parent["relations"]["outgoing"]:
                target = link.get("raw_url")
                if target and readable_reference(target) and doc_key_for(target) == doc_id:
                    return {"raw_url": target, "external_key": target}
        return None

    def document(self, doc_id: str, *, local_only: bool = False, referrer: str = "") -> dict:
        doc_id = _doc_id(doc_id)
        detail = self.cache.document(doc_id)
        if detail is not None:
            row = detail["document"]
            fresh = row["expires_at"] is None or row["expires_at"] > self.cache.stamp()
            if fresh:
                return self._detail_view(detail, mode="cache", stale=False)
            if local_only:
                return self._detail_view(detail, mode="offline_cache", stale=True, reason="TAX_KB_LOCAL_ONLY")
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
        if local_only:
            raise TaxKnowledgeError("TAX_KB_OFFLINE_UNCACHED", "本地缓存中没有这篇文档。", 503)
        candidate = self._reference(referrer, doc_id) if referrer else self.cache.candidate(doc_id)
        if candidate is None:
            raise TaxKnowledgeError("TAX_KB_NOT_FOUND", "没有找到这篇文档，请重新检索。", 404)
        if not self._online():
            raise TaxKnowledgeError("TAX_KB_OFFLINE_UNCACHED", "当前处于离线模式且这篇文档尚未缓存，无法显示原文。", 503)
        try:
            self._fetch(candidate["raw_url"], candidate["external_key"], None, None)
        except (ProviderUnavailable, UrlBlocked) as exc:
            # An empty or mismatched article can come from a reachable site.
            # Retain the public error code but don't diagnose an outage for it.
            message = "暂时无法从官网获取原文，请稍后重试。"
            if exc.code in ("TAX_KB_UPSTREAM_ERROR", "TAX_KB_UPSTREAM_UNSUPPORTED", "TAX_KB_UPSTREAM_NOT_FOUND"):
                message = "未能核对这篇资料的正文，请到官网查看或稍后重试。"
            raise TaxKnowledgeError("TAX_KB_OFFLINE_UNCACHED", message, 503, upstream=exc.code) from None
        return self._detail_view(self.cache.document(doc_id), mode="online", stale=False)

    @staticmethod
    def _detail_view(detail: dict | None, *, mode: str, stale: bool, reason: str | None = None) -> dict:
        if detail is None:
            # A concurrent cache clear can remove a just-fetched article.
            raise TaxKnowledgeError("TAX_KB_NOT_FOUND", "文档已从缓存移除，请重新检索。", 404)
        row = detail["document"]
        insight = detail["insight"]
        if insight is not None:
            insight = {**insight, "review_label": REVIEW_LABELS[insight["review_status"]]}
        document = {key: row[key] for key in ("title", "doc_no", "doc_no_norm", "authority_level", "source_type", "issuer", "publish_date",
                                              "effective_from", "effective_to", "effective_status", "region_code", "content_md",
                                              "raw_url", "content_hash", "fetch_mode", "fetched_at", "expires_at", "byte_size")}
        document |= {"doc_id": row["doc_key"], "tax_tags": json.loads(row["tax_tags_json"]), "pinned": bool(row["cache_pinned"])}
        document["official_url"] = _official_link(row["raw_url"])
        extras = json.loads(row.get("extras_json") or "{}")
        document["attachments"] = []
        if row["fetch_mode"] == "official_online" and readable_reference(row["raw_url"]):
            document["attachments"] = cached_attachments(
                extras.get("attachments"), law=row["raw_url"].startswith(TAX_12366 + "/sscx/"))
        for key in ("validity_label", "validity_note", "region_label", "attachments_unavailable"):
            if key in extras:
                document[key] = extras[key]
        for link in [*detail["related_qa"], *detail["revision_alerts"], *detail["relations"]["incoming"],
                     *detail["relations"]["outgoing"]]:
            if link.get("raw_url"):
                link["official_url"] = _official_link(link["raw_url"])
                if link.get("cached") is False and row["fetch_mode"] == "official_online" and readable_reference(link["raw_url"]):
                    link["doc_id"] = doc_key_for(link["raw_url"])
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
        # Only literal tags or official titles provide candidates, never a tax determination.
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
        rows, untagged = self.cache.documents_with_tags(tags, region_codes, limit)
        items = []
        for row in rows:
            row_tags = set(json.loads(row["tax_tags_json"]))
            reasons = []
            for hit in row["title_hits"]:
                reasons.append(f"官网标题含「{hit}」，请核对适用条件")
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
                "untagged_count": untagged,
                "notice": f"仅在本机按地区、标签和官网标题查找候选，未向公网发送公司信息。范围内有 {untagged} 篇无标签，未命中不代表不适用。"}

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

    def calendar(self, month: str, region_code: str = "000000", *, local_only: bool = False) -> dict:
        if type(local_only) is not bool:
            raise TaxKnowledgeError("TAX_KB_FILTER_INVALID", "local_only 必须是布尔值。")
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
        if local_only or not self._online():
            notice = (
                "当前为仅查本机缓存模式，且本机尚未缓存该月 12366 办税日历；请允许联网后再核验当期申报期限（不可视作无需申报）。"
                if local_only
                else "当前处于离线模式，无法获取 12366 办税日历；请联网后再核验当期申报期限（不可视作无需申报）。"
            )
            return {
                "month": month,
                "region_code": region,
                "region_label": resolved_label,
                "status": "offline",
                "mode": "offline_cache",
                "notice": notice,
                "items": [],
                "source_url": "https://12366.chinatax.gov.cn/bsfw/calendar/main",
            }
        try:
            self._guard("")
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
        self.cache.store_auxiliary(key, [fetched])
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
                stale.append({"doc_id": doc_id, "doc_no": ref.get("doc_no"), "title": ref.get("title") or doc_id,
                              "current_effective_status": None, "reasons": ["本机未缓存原文，暂时无法核对"]})
                continue
            row = detail["document"]
            reasons: list[str] = []
            saved_hash = ref.get("source_content_hash") or ""
            if saved_hash and row["content_hash"] != saved_hash:
                reasons.append("正文内容哈希已更新")
            if row["effective_status"] in ("PARTIAL", "INVALID") or (
                    ref.get("source_effective_status") and ref["source_effective_status"] != row["effective_status"]):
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
                "official_url": _official_link(cached_map[ref["doc_id"]]["raw_url"]) if ref["doc_id"] in cached_map else None,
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
