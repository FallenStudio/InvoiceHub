"""Company ledgers, protected preview references and pending invoice batches."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from invoice_hub.api.common import _state
from invoice_hub.api.routes.invoicing import call, payload
from invoice_hub.services import FilePreviewError, StaleInvoiceSelectionError
from invoice_hub.services.cost_batches import CostBatchService
from invoice_hub.services.cost_ledgers import CostLedgerService
from invoice_hub.services.invoicing_suggestions import suggestions


def router():
    routes = APIRouter()

    @routes.get("/api/v1/companies/{company_id}/cost-analysis/v2/ledger")
    async def ledger(request: Request, company_id: str,
                     view: Literal["details", "project", "reference", "checks"] = "reference",
                     basis: Literal["smart", "actual_only", "manual_only"] = "smart",
                     pricing_date: str = "", q: str = Query("", max_length=240),
                     page: int = Query(1, ge=1), page_size: int = 30, revision: str | None = None):
        if page_size not in (30, 60, 100):
            raise HTTPException(422, "每页须为 30、60 或 100 行。")
        return await call(request, lambda s: CostLedgerService(s.stock).read(
            company_id, pricing_date, view, basis, q, page, page_size, revision))

    @routes.post("/api/v1/companies/{company_id}/cost-analysis/v2/ledger/preview-jobs")
    async def preview(request: Request, company_id: str):
        body = await payload(request)

        def prepare(service):
            selection = CostLedgerService(service.stock).resolve(company_id, body)
            try:
                return _state(request).preview_print.prepare_invoice_preview(selection)
            except StaleInvoiceSelectionError as exc:
                raise HTTPException(409, "原票已变化，请重新读取。") from exc
            except FilePreviewError as exc:
                raise HTTPException(exc.status_code, "原票暂不可预览。") from exc

        return await call(request, prepare)

    @routes.get("/api/v1/companies/{company_id}/invoicing/buyers")
    async def buyers(request: Request, company_id: str, pricing_date: str = ""):
        return await call(request, lambda s: suggestions(s.stock, company_id, pricing_date))

    @routes.get("/api/v1/companies/{company_id}/invoicing/tax-code-recommendations")
    async def codes(request: Request, company_id: str, key: str, pricing_date: str = ""):
        return await call(request, lambda s: suggestions(s.stock, company_id, pricing_date, key))

    @routes.get("/api/v1/companies/{company_id}/cost-analysis/v2/pending-batches")
    async def batches(request: Request, company_id: str):
        return await call(request, lambda s: CostBatchService(s.stock).read(company_id))

    @routes.post("/api/v1/companies/{company_id}/cost-analysis/v2/pending-batches")
    async def reserve(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda s: CostBatchService(s.stock).reserve(company_id, body))

    @routes.post("/api/v1/companies/{company_id}/cost-analysis/v2/pending-batches/cancel")
    async def cancel(request: Request, company_id: str):
        body = await payload(request)
        return await call(request, lambda s: CostBatchService(s.stock).cancel(company_id, body))

    return routes
