"""Public tax knowledge base API (TAX-01 K1). Reads may go online on explicit user action only."""
import json
from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from invoice_hub.services.tax_kb import TaxKnowledgeError, TaxKnowledgeService

MAX_JSON = 64 * 1024
MAX_SEED = 16 * 1024 * 1024


async def _json(request: Request, limit: int) -> dict:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, {"code": "TAX_KB_BODY_INVALID", "message": "请求体必须是 JSON。"})
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(413, {"code": "TAX_KB_BODY_TOO_LARGE", "message": "请求体过大。"})
    try:
        value = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(400, {"code": "TAX_KB_BODY_INVALID", "message": "请求体不是有效 JSON。"}) from None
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
    async def status(probe: bool = False):
        return await _call(service.status, probe=probe)

    @routes.get("/api/v1/tax-kb/documents")
    async def documents(q: str = Query("", max_length=100), authority_level: str = "", source_type: str = "", region_code: str = "",
                        tax_tag: str = "", effective_status: str = "", include_invalid: bool = False,
                        page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        return await _call(service.search, q, page=page, page_size=page_size, authority_level=authority_level, source_type=source_type,
                           region_code=region_code, tax_tag=tax_tag, effective_status=effective_status, include_invalid=include_invalid)

    @routes.get("/api/v1/tax-kb/documents/{doc_id}")
    async def document(doc_id: str):
        return await _call(service.document, doc_id)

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

    return routes
