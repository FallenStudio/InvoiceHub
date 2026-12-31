"""Company-local drafts and explicit reconciliation. No invoice issuance."""
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from invoice_hub.api.common import _state
from invoice_hub.api.routes.costs import _v2_body, _v2_call
from invoice_hub.services.company_costs import CompanyCostService, _conflict
from invoice_hub.services.cost_pricing import pricing_date
from invoice_hub.services.cost_reconciliation import CostStockInvoicingService
from invoice_hub.services.invoicing_automation import (
    DraftSourceConflict,
    InvoicingAutomationService,
)
from invoice_hub.services.invoicing_staging import InvoiceDraftService


def _origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is not None and origin.lower() != f"{request.url.scheme}://{request.url.netloc}".lower():
        raise HTTPException(403, "跨来源开票请求已拒绝。")


def require_json(request: Request) -> None:
    _origin(request)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "请使用 JSON 请求。")


async def payload(request: Request) -> dict:
    require_json(request)
    return await _v2_body(request)


async def call(request, action):
    if request.method == "GET":
        _origin(request)
    service = InvoiceDraftService(CostStockInvoicingService(CompanyCostService(_state(request).company_views)))

    def invoke():
        try:
            return action(service)
        except DraftSourceConflict as exc:
            raise _conflict(str(exc)) from exc

    result = await _v2_call(invoke)
    response = result if isinstance(result, Response) else JSONResponse(result)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def router() -> APIRouter:
    routes = APIRouter()

    @routes.post("/api/v1/companies/{company_id}/invoicing/draft/preview")
    async def preview_draft(request: Request, response: Response, company_id: str):
        body = await payload(request)
        if (set(body) != {"revision", "source_revision", "pricing_date", "selections"}
                or type(body["revision"]) is not int or body["revision"] < 0
                or not isinstance(body["source_revision"], str) or not body["source_revision"].strip()):
            raise HTTPException(422, "请仅提供预估版本、来源版本、开票日期与拟开品目。")
        views = _state(request).company_views

        def preview():
            views.require_local_source(company_id)
            # A dated view is required because a source fingerprint alone cannot
            # distinguish different cutoffs over the same invoice files.
            on = pricing_date(body["pricing_date"])
            service = InvoicingAutomationService(CostStockInvoicingService(CompanyCostService(views)))
            try:
                bound = service.prepare_cost_bound_selections(
                    company_id, body["selections"], revision=body["revision"],
                    source_revision=body["source_revision"], pricing_date=on,
                )
            except DraftSourceConflict as exc:
                raise _conflict(str(exc)) from exc
            # COST-08 has neither verified buyer identity nor official code mappings.
            return {"ok": True, "stage": "selection_preview", "missing_fields": [
                "buyer", "tax_code", "official_short_cat",
            ], **bound}

        response.headers["Cache-Control"] = "private, no-store"
        return await _v2_call(preview)

    @routes.get("/api/v1/companies/{company_id}/invoicing/profile")
    async def read_profile(request: Request, company_id: str):
        return await call(request, lambda service: service.profile(company_id))

    @routes.post("/api/v1/companies/{company_id}/invoicing/profile/preview")
    async def preview_profile(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda service: service.profile(company_id, body))

    @routes.put("/api/v1/companies/{company_id}/invoicing/profile")
    async def save_profile(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda service: service.profile(company_id, body, save=True))

    @routes.post("/api/v1/companies/{company_id}/invoicing/draft/plan/preview")
    async def preview_plan(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda service: service.preview(company_id, body))

    @routes.get("/api/v1/companies/{company_id}/invoicing/draft/plans")
    async def list_plans(request: Request, company_id: str, status: str | None = None, with_sales: bool = False):
        def listing(service):
            if len(request.query_params.getlist("status")) > 1:
                raise ValueError("只允许指定一个草稿状态。")
            return service.list_plans(company_id, status, with_sales=with_sales)

        return await call(request, listing)

    @routes.get("/api/v1/companies/{company_id}/invoicing/draft/plans/{plan_hash}")
    async def read_plan(request: Request, company_id: str, plan_hash: str):
        return await call(request, lambda service: service.read(company_id, plan_hash))

    @routes.get("/api/v1/companies/{company_id}/invoicing/draft/plans/{plan_hash}/candidates")
    async def plan_candidates(request: Request, company_id: str, plan_hash: str):
        return await call(request, lambda service: service.candidates(company_id, plan_hash))

    @routes.post("/api/v1/companies/{company_id}/invoicing/draft/plan")
    async def plan_draft(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda service: service.advance(company_id, "plan", body))

    @routes.post("/api/v1/companies/{company_id}/invoicing/draft/verify")
    async def verify_draft(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda service: service.advance(company_id, "verify", body))

    @routes.post("/api/v1/companies/{company_id}/invoicing/draft/stage")
    async def stage_draft(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda service: service.advance(company_id, "stage", body))

    @routes.post("/api/v1/companies/{company_id}/invoicing/draft/confirm")
    async def confirm_draft(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda service: service.advance(company_id, "confirm", body))

    @routes.get("/api/v1/companies/{company_id}/invoicing/storage")
    async def invoicing_storage(request: Request, company_id: str):
        return await call(request, lambda service: service.storage(company_id))

    return routes
