"""Public tax knowledge base API (TAX-01 K1). Reads may go online on explicit user action only."""
import json
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from invoice_hub.services.tax_kb import TaxKnowledgeError, TaxKnowledgeService

MAX_JSON = 64 * 1024
MAX_NOTE_JSON = 512 * 1024
MAX_SEED = 16 * 1024 * 1024


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    obj: dict = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = val
    return obj


async def _json(request: Request, limit: int) -> dict:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, {"code": "TAX_KB_BODY_INVALID", "message": "请求体必须是 JSON。"})
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(413, {"code": "TAX_KB_BODY_TOO_LARGE", "message": "请求体过大。"})
    try:
        value = json.loads(body or b"{}", object_pairs_hook=_unique_object)
    except ValueError:
        raise HTTPException(400, {"code": "TAX_KB_BODY_INVALID", "message": "请求体不是有效 JSON 或包含重复键。"}) from None
    if not isinstance(value, dict):
        raise HTTPException(400, {"code": "TAX_KB_BODY_INVALID", "message": "请求体必须是 JSON 对象。"})
    return value


async def _call(function, *args, **kwargs):
    try:
        return await run_in_threadpool(function, *args, **kwargs)
    except TaxKnowledgeError as exc:
        raise HTTPException(exc.status_code, exc.detail()) from None


def router(service: TaxKnowledgeService, require_write: Callable[[Request], None]) -> APIRouter:
    routes = APIRouter()

    @routes.get("/api/v1/tax-kb/status")
    async def status(probe: bool = False, region_code: str = Query("", max_length=6)):
        return await _call(service.status, probe=probe, region_code=region_code)

    @routes.get("/api/v1/tax-kb/catalog")
    async def catalog(source_id: str, region_code: str = Query("000000", max_length=6), scope: Literal["online", "local"] = "local"):
        return await _call(service.catalog, source_id, region_code, local_only=scope == "local")

    @routes.get("/api/v1/tax-kb/documents")
    async def documents(q: str = Query("", max_length=100), authority_level: str = "", source_type: str = "", region_code: str = "",
                        tax_tag: str = "", effective_status: str = "", include_invalid: bool = False, source_id: str = "", category: str = "",
                        scope: str = Query("auto", max_length=16), topic_id: str = Query("", max_length=7), browse: bool = False,
                        sort_by: str | None = None,
                        page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        return await _call(service.search, q, page=page, page_size=page_size, scope=scope, authority_level=authority_level,
                           source_type=source_type, source_id=source_id, category=category, region_code=region_code, tax_tag=tax_tag,
                           effective_status=effective_status, include_invalid=include_invalid, sort_by=sort_by,
                           topic_id=topic_id, browse=browse)

    @routes.get("/api/v1/tax-kb/documents/{doc_id}")
    async def document(doc_id: str, scope: Literal["auto", "local"] = "auto", referrer: str = Query("", max_length=24)):
        return await _call(service.document, doc_id, local_only=scope == "local", referrer=referrer)

    @routes.get("/api/v1/tax-kb/companies/{company_id}/matches")
    async def company_matches(company_id: str):
        return await _call(service.company_matches, company_id)

    @routes.put("/api/v1/tax-kb/cache/settings")
    async def update_settings(request: Request):
        require_write(request)
        return await _call(service.update_settings, await _json(request, MAX_JSON))

    @routes.post("/api/v1/tax-kb/documents/{doc_id}/pin")
    async def pin(doc_id: str, request: Request):
        require_write(request)
        body = await _json(request, MAX_JSON)
        return await _call(service.pin, doc_id, body.get("pinned"))

    @routes.post("/api/v1/tax-kb/cache/clear")
    async def clear(request: Request):
        require_write(request)
        body = await _json(request, MAX_JSON)
        return await _call(service.clear, body.get("keep_pinned", True))

    @routes.post("/api/v1/tax-kb/seed/import")
    async def import_seed(request: Request):
        require_write(request)
        return await _call(service.import_seed, await _json(request, MAX_SEED))

    @routes.get("/api/v1/tax-kb/calendar")
    async def calendar(month: str = Query(..., min_length=7, max_length=7), region_code: str = Query("000000", max_length=6)):
        return await _call(service.calendar, month, region_code)

    @routes.put("/api/v1/tax-kb/documents/{doc_id}/insight")
    async def put_insight(doc_id: str, request: Request):
        require_write(request)
        return await _call(service.put_insight, doc_id, await _json(request, MAX_JSON))

    @routes.get("/api/v1/tax-kb/notes")
    async def list_notes(
        q: str = Query("", max_length=100),
        doc_id: str = "",
        tax_tag: str = "",
        review_status: str = "",
        stale_only: bool = False,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100),
    ):
        return await _call(
            service.list_notes,
            q=q,
            doc_id=doc_id,
            tax_tag=tax_tag,
            review_status=review_status,
            stale_only=stale_only,
            page=page,
            page_size=page_size,
        )

    @routes.get("/api/v1/tax-kb/notes/{note_id}")
    async def get_note(note_id: str):
        return await _call(service.get_note, note_id)

    @routes.post("/api/v1/tax-kb/notes")
    async def create_note(request: Request):
        require_write(request)
        return await _call(service.create_note, await _json(request, MAX_NOTE_JSON))

    @routes.put("/api/v1/tax-kb/notes/{note_id}")
    async def update_note(note_id: str, request: Request):
        require_write(request)
        return await _call(service.update_note, note_id, await _json(request, MAX_NOTE_JSON))

    @routes.delete("/api/v1/tax-kb/notes/{note_id}")
    async def delete_note(note_id: str, request: Request, revision: int | None = Query(None, ge=1)):
        require_write(request)
        return await _call(service.delete_note, note_id, expected_revision=revision)

    # Company-scoped notes live under that company's folder. They keep the same CAS and
    # stale-ref checks as global notes but may contain the company's own details, so the
    # zero-company-PII guard is only applied to the global notes endpoints above.
    @routes.get("/api/v1/companies/{company_id}/tax-kb/notes")
    async def list_company_notes(
        company_id: str,
        q: str = Query("", max_length=100),
        doc_id: str = "",
        tax_tag: str = "",
        review_status: str = "",
        stale_only: bool = False,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100),
    ):
        return await _call(
            service.list_notes,
            company_id=company_id,
            q=q,
            doc_id=doc_id,
            tax_tag=tax_tag,
            review_status=review_status,
            stale_only=stale_only,
            page=page,
            page_size=page_size,
        )

    @routes.get("/api/v1/companies/{company_id}/tax-kb/notes/{note_id}")
    async def get_company_note(company_id: str, note_id: str):
        return await _call(service.get_note, note_id, company_id=company_id)

    @routes.post("/api/v1/companies/{company_id}/tax-kb/notes")
    async def create_company_note(company_id: str, request: Request):
        require_write(request)
        return await _call(service.create_note, await _json(request, MAX_NOTE_JSON), company_id=company_id)

    @routes.put("/api/v1/companies/{company_id}/tax-kb/notes/{note_id}")
    async def update_company_note(company_id: str, note_id: str, request: Request):
        require_write(request)
        return await _call(
            service.update_note, note_id, await _json(request, MAX_NOTE_JSON), company_id=company_id
        )

    @routes.delete("/api/v1/companies/{company_id}/tax-kb/notes/{note_id}")
    async def delete_company_note(company_id: str, note_id: str, request: Request, revision: int | None = Query(None, ge=1)):
        require_write(request)
        return await _call(service.delete_note, note_id, company_id=company_id, expected_revision=revision)

    return routes
