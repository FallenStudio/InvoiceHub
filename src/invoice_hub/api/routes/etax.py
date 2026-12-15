"""Local JSON only. Never attach submitted evidence to an HTTP error."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from invoice_hub.api.common import _state
from invoice_hub.api.routes.costs import _v2_body
from invoice_hub.services.etax_readonly import (
    ACTIONS,
    FORBIDDEN,
    MATRIX,
    EtaxError,
    EtaxReadonlyService,
)

BASE = "/api/v1/companies/{company_id}/etax/"
HEADERS = {"Cache-Control": "private, no-store"}


def failure(status, code):
    return JSONResponse({"ok": False, "error": {"code": code, "message": "电税请求未完成，请核对请求和本地状态。"}},
                        status_code=status, headers=HEADERS)


def endpoint(operation):
    async def handle(request: Request, company_id: str):
        origin = request.headers.get("origin")
        if origin is not None and origin.lower() != f"{request.url.scheme}://{request.url.netloc}".lower():
            return failure(403, "ETAX_ORIGIN")
        if request.query_params:
            return failure(422, "ETAX_INVALID")
        body = {}
        if request.method == "POST":
            if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return failure(415, "ETAX_JSON_REQUIRED")
            try:
                body = await _v2_body(request)
            except HTTPException as exc:
                return failure(exc.status_code, "ETAX_INVALID_BODY")
        service = EtaxReadonlyService(_state(request).company_views, request.app.state.tax_kb)
        try:
            result = await run_in_threadpool(service.execute, company_id, operation, body)
            return JSONResponse({"ok": True, **result}, headers=HEADERS)
        except EtaxError as exc:
            return failure(exc.status, exc.code)

    handle.__name__ = "etax_" + operation
    return handle


def router():
    routes = APIRouter()

    @routes.get("/api/v1/etax/guardrails")
    async def guardrails():
        return JSONResponse({"ok": True, "matrix": MATRIX, "blacklist": ACTIONS, "forbidden": FORBIDDEN}, headers=HEADERS)

    routes.get(BASE + "state")(endpoint("state"))
    for path in ("subject/bind", "snapshots", "reconcile/prefiling", "writeback/preview", "writeback/confirm"):
        routes.post(BASE + path)(endpoint(path.split("/")[-1]))
    return routes
