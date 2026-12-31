"""Company registry (WS-07 step 1), read-only directory views (step 2), the ledger (step 3) and comparisons (step 4).

Handlers resolve AppState per request via _state(request) and call ``state.companies`` or
``state.company_views``. Nothing here switches watch_dir or the monitor; registry writes carry
the registry ``revision`` and subfolder creation needs the preview ``plan_hash`` plus
``confirm: true``. Directory views only read the last projection of each folder.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from invoice_hub.api.common import (
    PREVIEW_CONTENT_HEADERS,
    _require_native_picker_origin,
    _require_same_origin_write,
    _run_native_picker,
    _state,
)
from invoice_hub.bank.stock_mapping import unique_object
from invoice_hub.services import (
    company_consistency,
    company_month_close,
    company_month_review,
)
from invoice_hub.services.company_files import STATE_LIMIT_BYTES
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.file_preview import FilePreviewError


def _error_response(exc: CompanyRegistryError) -> JSONResponse:
    error = {"code": exc.code, "message": exc.message}
    if exc.field:
        error["field"] = exc.field
    if getattr(exc, "details", None):
        error["details"] = exc.details
    return JSONResponse(status_code=exc.status_code, content={"ok": False, "detail": exc.message, "error": error})


async def _call(action: Callable[[], dict]) -> dict | JSONResponse:
    # Root checks and mkdir touch the filesystem (possibly a slow network share): keep them
    # off the event loop like the other directory routes.
    try:
        return await run_in_threadpool(action)
    except CompanyRegistryError as exc:
        return _error_response(exc)


async def _json_body(request: Request) -> object:
    try:
        return await request.json()
    except ValueError:
        return {}


def router() -> APIRouter:
    routes = APIRouter()

    @routes.get("/api/v1/companies")
    async def list_companies(request: Request):
        def read():
            state = _state(request)
            result = state.companies.list_companies()
            for company in result["companies"]:
                if roles := state.company_views.bound_source_roles(company["id"]):
                    company["bound_source_roles"] = sorted(roles)
            return result
        return await _call(read)

    @routes.post("/api/v1/companies")
    async def create_company(request: Request):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.create_company(payload))

    @routes.post("/api/v1/companies/source-coverage")
    async def source_coverage(request: Request):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.detection.coverage(payload))

    @routes.post("/api/v1/companies/detect")
    async def detect_company(request: Request):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.detection.detect(payload))

    @routes.get("/api/v1/companies/registration-jobs/{plan_hash}")
    async def company_registration_result(request: Request, plan_hash: str):
        return await _call(lambda: _state(request).companies.detection.get(plan_hash))

    @routes.post("/api/v1/companies/pick-directory")
    async def pick_company_directory(request: Request):
        _require_native_picker_origin(request)
        raw = await request.body()
        if raw.strip():
            try:
                valid = json.loads(raw) == {}
            except (ValueError, UnicodeDecodeError):
                valid = False
            if not valid:
                raise HTTPException(status_code=422, detail="公司选择器只接受空请求。")
        return await _call(lambda: _run_native_picker(_state(request).companies.pick_directory))

    @routes.post("/api/v1/companies/setup-jobs")
    async def plan_company_setup(request: Request):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.setup.plan(payload))

    @routes.get("/api/v1/companies/setup-jobs/{job_id}")
    async def get_company_setup(request: Request, job_id: str):
        return await _call(lambda: _state(request).companies.setup.get(job_id))

    @routes.post("/api/v1/companies/setup-jobs/{job_id}/confirm")
    async def confirm_company_setup(request: Request, job_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.setup.confirm(job_id, payload))

    @routes.get("/api/v1/companies/{company_id}")
    async def get_company(request: Request, company_id: str):
        return await _call(lambda: _state(request).companies.get_company(company_id))

    @routes.patch("/api/v1/companies/{company_id}")
    async def update_company(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.update_company(company_id, payload))

    @routes.delete("/api/v1/companies/{company_id}")
    async def delete_company(request: Request, company_id: str, revision: int | None = Query(None)):
        _require_same_origin_write(request)
        return await _call(lambda: _state(request).companies.delete_company(company_id, revision))

    @routes.post("/api/v1/companies/{company_id}/trash-preview")
    async def preview_trash_company(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.folders.preview_trash_company(company_id, payload))

    @routes.post("/api/v1/companies/{company_id}/trash")
    async def trash_company(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.folders.trash_company(company_id, payload))

    @routes.post("/api/v1/companies/trash/{trash_id}/restore")
    async def restore_trashed_company(request: Request, trash_id: str):
        _require_same_origin_write(request)
        return await _call(lambda: _state(request).companies.folders.restore_trashed_company(trash_id))

    @routes.post("/api/v1/companies/{company_id}/open-root")
    async def open_company_root(request: Request, company_id: str):
        _require_same_origin_write(request)
        return await _call(lambda: _state(request).companies.open_company_root(company_id))

    @routes.get("/api/v1/companies/{company_id}/subdirs/plan")
    async def company_subdir_plan(request: Request, company_id: str, keys: str = Query("")):
        parsed = [item.strip() for item in keys.split(",") if item.strip()] if keys.strip() else None
        return await _call(lambda: _state(request).companies.subdir_plan(company_id, keys=parsed))

    @routes.post("/api/v1/companies/{company_id}/subdirs/create")
    async def create_company_subdirs(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).companies.create_subdirs(company_id, payload))

    @routes.get("/api/v1/companies/{company_id}/directories")
    async def company_directories(request: Request, company_id: str, check_freshness: bool = Query(True)):
        return await _call(
            lambda: _state(request).company_views.company_directories(company_id, check_freshness=check_freshness)
        )

    @routes.get("/api/v1/companies/{company_id}/refresh-data")
    async def company_refresh_status(request: Request, company_id: str):
        return await _call(lambda: _state(request).company_views.refresh.status(company_id))

    @routes.post("/api/v1/companies/{company_id}/refresh-data")
    async def refresh_company_data(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        body = payload if isinstance(payload, dict) else {}
        keys = body.get("keys")
        force = bool(body.get("force", False))
        mode = str(body.get("mode") or "incremental").strip()
        return await _call(lambda: _state(request).company_views.refresh.start(company_id, keys=keys, force=force, mode=mode))

    @routes.get("/api/v1/companies/{company_id}/directories/{key}/invoices")
    async def company_directory_invoices(
        request: Request,
        company_id: str,
        key: str,
        search_scope: Literal["invoice", "filename", "all", "workspace", "party", "buyer"] = "all",
        page: int | None = Query(None, ge=1),
        page_size: int = Query(100, ge=1, le=200),
        date_sort: Literal["", "asc", "desc"] = "",
        sort_by: Literal["", "invoice_date", "amount", "seller", "buyer", "source_file"] = "",
        sort_dir: Literal["", "asc", "desc"] = "",
    ):
        # Same filters as GET /api/v1/invoices plus workspace multi-token, project, amount and tax_rate filters.
        filters = {
            **dict(request.query_params),
            "search_scope": search_scope,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        }
        return await _call(lambda: _state(request).company_views.directory_invoices(company_id, key, filters))

    @routes.get("/api/v1/companies/{company_id}/directories/{key}/invoices/{invoice_key}")
    async def company_directory_invoice_detail(request: Request, company_id: str, key: str, invoice_key: str):
        return await _call(
            lambda: _state(request).company_views.directory_invoice_detail(company_id, key, invoice_key)
        )

    @routes.get("/api/v1/companies/{company_id}/directories/{key}/invoices/{invoice_key}/ledger-trace",
                openapi_extra={"parameters": [{"name": "snapshot_revision", "in": "query", "required": True,
                                               "schema": {"type": "string", "minLength": 1}}]})
    async def invoice_ledger_trace(request: Request, company_id: str, key: str, invoice_key: str,
                                   start: str = "", end: str = ""):
        # 缺少版本和期间非法都由公司服务返回统一的 COMPANY_LEDGER_INVALID。
        revision = request.query_params.get("snapshot_revision", "")
        return await _call(lambda: _state(request).company_views.invoice_ledger_trace(
            company_id, key, invoice_key, revision, start=start, end=end))

    @routes.patch("/api/v1/companies/{company_id}/directories/{key}/invoices/{invoice_key}/manual-fields")
    async def company_directory_manual_fields(request: Request, company_id: str, key: str, invoice_key: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(
            lambda: _state(request).company_views.update_directory_manual_fields(company_id, key, invoice_key, payload)
        )

    @routes.post("/api/v1/companies/{company_id}/directories/{key}/preview-jobs")
    async def company_directory_preview(request: Request, company_id: str, key: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        try:
            result = await run_in_threadpool(_state(request).company_views.prepare_directory_preview, company_id, key, payload)
            return JSONResponse(result, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.post("/api/v1/companies/{company_id}/directories/{key}/preview-jobs/{job_id}/files/{file_number}/open-file")
    async def company_directory_preview_open_file(request: Request, company_id: str, key: str, job_id: str, file_number: int):
        _require_same_origin_write(request)
        try:
            result = await run_in_threadpool(
                _state(request).company_views.open_directory_preview_file,
                company_id,
                key,
                job_id,
                file_number,
                reveal_folder=False,
            )
            return JSONResponse(result, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.post("/api/v1/companies/{company_id}/directories/{key}/preview-jobs/{job_id}/files/{file_number}/open-location")
    async def company_directory_preview_open_location(request: Request, company_id: str, key: str, job_id: str, file_number: int):
        _require_same_origin_write(request)
        try:
            result = await run_in_threadpool(
                _state(request).company_views.open_directory_preview_file,
                company_id,
                key,
                job_id,
                file_number,
                reveal_folder=True,
            )
            return JSONResponse(result, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.get("/api/v1/companies/{company_id}/consistency")
    async def company_consistency_report(
        request: Request,
        company_id: str,
        only_issues: bool = Query(False),
    ):
        return await _call(
            lambda: company_consistency.build_company_consistency(
                _state(request).company_views, company_id, only_issues=only_issues
            )
        )

    @routes.get("/api/v1/companies/{company_id}/cost-tax-profile")
    async def company_cost_tax_profile(request: Request, company_id: str,
                                       month: str = Query("", pattern=r"^(|\d{4}-(0[1-9]|1[0-2]))$")):
        return await _call(lambda: _state(request).company_views.cost_tax_profile(company_id, month))

    @routes.get("/api/v1/companies/{company_id}/ledger")
    async def company_ledger(
        request: Request,
        company_id: str,
        granularity: Literal["month", "quarter", "year"] = "month",
        start: str = Query("", pattern=r"^(|\d{4}-(0[1-9]|1[0-2]))$"),
        end: str = Query("", pattern=r"^(|\d{4}-(0[1-9]|1[0-2]))$"),
        check_freshness: bool = Query(True),
        include_bank: bool = Query(True),
    ):
        return await _call(lambda: _state(request).company_views.company_ledger(
            company_id, granularity=granularity, start=start, end=end, check_freshness=check_freshness,
            include_bank=include_bank,
        ))

    @routes.get("/api/v1/companies/{company_id}/compare")
    async def company_compare(
        request: Request,
        company_id: str,
        a: str = Query(..., min_length=1),
        b: str = Query(..., min_length=1),
        start: str = Query(""),
        end: str = Query(""),
        draft: str = Query("", max_length=255),
    ):
        return await _call(lambda: _state(request).company_views.compare(company_id, a, b, start=start, end=end, draft=draft))

    @routes.get("/api/v1/companies/{company_id}/same-number")
    async def company_same_number(
        request: Request,
        company_id: str,
        a: str = Query(..., min_length=1),
        b: str = Query(..., min_length=1),
        b_company: str = Query(""),
    ):
        return await _call(lambda: _state(request).company_views.same_number(company_id, a, b, b_company_id=b_company))

    @routes.get("/api/v1/companies/{company_id}/bank/transactions")
    async def company_bank_transactions(
        request: Request,
        company_id: str,
        dir_key: str = Query("bank_flow_dir", min_length=1),
        view: Literal["flows", "receipts", "months", "sources"] = "flows",
        start: str = Query(""),
        end: str = Query(""),
        account_ref: str = Query(""),
        direction: Literal["all", "in", "out"] = "all",
        match_status: Literal["all", "matched", "unmatched", "ambiguous", "standalone", "undated"] = "all",
        source_ref: str = Query(""),
        q: str = Query("", max_length=200),
        sort: Literal["date_desc", "date_asc", "amount_desc", "amount_asc"] = "date_desc",
        page: int = Query(1, ge=1),
        page_size: int = Query(100, ge=1, le=200),
    ):
        expected_snapshot = (request.headers.get("X-InvoiceHub-Bank-Snapshot") or "").strip()
        return await _call(
            lambda: _state(request).company_views.bank_transactions.query(
                company_id,
                dir_key=dir_key,
                view=view,
                start=start,
                end=end,
                account_ref=account_ref,
                direction=direction,
                match_status=match_status,
                source_ref=source_ref,
                q=q,
                sort=sort,
                page=page,
                page_size=page_size,
                expected_snapshot=expected_snapshot,
            )
        )

    @routes.post("/api/v1/companies/{company_id}/bank/statement-preview-jobs")
    async def create_bank_statement_preview(request: Request, company_id: str):
        _require_same_origin_write(request)
        body = await _json_body(request)
        try:
            result = await run_in_threadpool(_state(request).company_views.bank_previews.create, company_id, body)
            return JSONResponse(result, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.get("/api/v1/companies/{company_id}/bank/statement-preview-jobs/{job_id}/pages/{page_number}")
    def bank_statement_preview_page(request: Request, company_id: str, job_id: str, page_number: int):
        try:
            page = _state(request).company_views.bank_previews.page(company_id, job_id, page_number)
            return Response(page.content, media_type="image/png", headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.get("/api/v1/companies/{company_id}/bank/statement-preview-jobs/{job_id}/pages/{page_number}/layer")
    def bank_statement_preview_layer(request: Request, company_id: str, job_id: str, page_number: int):
        try:
            layer = _state(request).company_views.bank_previews.text_layer(company_id, job_id, page_number)
            return JSONResponse(layer, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.post("/api/v1/companies/{company_id}/bank/statement-preview-jobs/{job_id}/keep-alive")
    def keep_bank_statement_preview(request: Request, company_id: str, job_id: str):
        _require_same_origin_write(request)
        try:
            result = _state(request).company_views.bank_previews.keep_alive(company_id, job_id)
            return JSONResponse(result, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.post("/api/v1/companies/{company_id}/receipt-preview-jobs")
    async def create_receipt_preview(request: Request, company_id: str):
        _require_same_origin_write(request)
        body = await _json_body(request)
        try:
            result = await run_in_threadpool(_state(request).company_views.receipts.create, company_id, body)
            return JSONResponse(result, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.get("/api/v1/companies/{company_id}/receipt-preview-jobs/{job_id}/pages/{page_number}")
    def receipt_preview_page(request: Request, company_id: str, job_id: str, page_number: int):
        try:
            page = _state(request).company_views.receipts.page(company_id, job_id, page_number)
            return Response(page.content, media_type="image/png", headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.get("/api/v1/companies/{company_id}/receipt-preview-jobs/{job_id}/pages/{page_number}/layer")
    def receipt_preview_layer(request: Request, company_id: str, job_id: str, page_number: int):
        try:
            layer = _state(request).company_views.receipts.text_layer(company_id, job_id, page_number)
            return JSONResponse(layer, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.post("/api/v1/companies/{company_id}/receipt-preview-jobs/{job_id}/keep-alive")
    def keep_receipt_preview(request: Request, company_id: str, job_id: str):
        _require_same_origin_write(request)
        try:
            result = _state(request).company_views.receipts.keep_alive(company_id, job_id)
            return JSONResponse(result, headers=PREVIEW_CONTENT_HEADERS)
        except FilePreviewError as exc:
            raise HTTPException(exc.status_code, detail=str(exc), headers=PREVIEW_CONTENT_HEADERS) from None
        except CompanyRegistryError as exc:
            return _error_response(exc)

    @routes.get("/api/v1/companies/{company_id}/projects")
    async def company_projects(
        request: Request,
        company_id: str,
        granularity: Literal["month", "quarter", "year"] = "month",
        start: str = Query("", pattern=r"^(|\d{4}-(0[1-9]|1[0-2]))$"),
        end: str = Query("", pattern=r"^(|\d{4}-(0[1-9]|1[0-2]))$"),
    ):
        return await _call(lambda: _state(request).company_views.company_projects(
            company_id, granularity=granularity, start=start, end=end,
        ))

    @routes.put("/api/v1/companies/{company_id}/projects/assignments")
    async def save_company_project_assignments(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.save_project_assignments(company_id, payload))

    @routes.post("/api/v1/companies/{company_id}/projects/rename/preview")
    async def preview_company_project_rename(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.preview_project_rename(company_id, payload))

    @routes.post("/api/v1/companies/{company_id}/projects/rename")
    async def rename_company_project(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.rename_project(company_id, payload))

    @routes.post("/api/v1/companies/{company_id}/projects/aliases/remove")
    async def remove_company_project_alias(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.remove_project_alias(company_id, payload))

    @routes.get("/api/v1/companies/{company_id}/month-review")
    async def month_review(request: Request, company_id: str):
        return await _call(lambda: company_month_review.overview(_state(request).company_views, company_id))

    @routes.get("/api/v1/companies/{company_id}/month-review/closing")
    async def month_close(request: Request, company_id: str, month: str, draft: str = ""):
        return await _call(lambda: company_month_close.check(_state(request).company_views, company_id, month, draft))

    @routes.put("/api/v1/companies/{company_id}/month-review")
    async def save_month_review(request: Request, company_id: str):
        _require_same_origin_write(request)
        # Duplicate ticket keys would silently discard one amount before validation.
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > STATE_LIMIT_BYTES:
                return _error_response(CompanyRegistryError("MONTH_REVIEW_INVALID", "核对请求过大。", status_code=413))
            raw.extend(chunk)
        try:
            payload = json.loads(raw, object_pairs_hook=unique_object)
        except (ValueError, RecursionError):
            return _error_response(CompanyRegistryError("MONTH_REVIEW_INVALID", "核对请求无效或含重复键。"))
        return await _call(lambda: company_month_review.save_review(_state(request).company_views, company_id, payload))

    @routes.get("/api/v1/companies/{company_id}/payroll")
    async def company_payroll(request: Request, company_id: str, reveal: bool = Query(False), dir_key: str = Query(""), local_only: bool = Query(False)):
        state = _state(request)
        reader = None if local_only else state.ocr.payroll_reader_for_company(company_id)
        return await _call(lambda: state.company_views.payroll(company_id, reveal=reveal, ocr_reader=reader, dir_key=dir_key))

    @routes.put("/api/v1/companies/{company_id}/payroll")
    async def save_company_payroll(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.save_payroll(company_id, payload))

    @routes.get("/api/v1/companies/{company_id}/period-folders")
    async def company_period_folders(request: Request, company_id: str, key: str = Query(..., min_length=1)):
        return await _call(lambda: _state(request).company_views.period_folders(company_id, key))

    @routes.post("/api/v1/companies/{company_id}/period-folders/moves")
    async def prepare_company_source_move(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.prepare_source_move(company_id, payload))

    @routes.post("/api/v1/companies/{company_id}/period-folders/moves/{job_id}/confirm")
    async def confirm_company_source_move(request: Request, company_id: str, job_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.confirm_source_move(company_id, job_id, payload))

    @routes.get("/api/v1/companies/{company_id}/period-folders/moves/{job_id}")
    async def company_source_move(request: Request, company_id: str, job_id: str):
        return await _call(lambda: _state(request).company_views.source_move(company_id, job_id))

    @routes.get("/api/v1/companies/{company_id}/voucher-archive")
    async def company_voucher_archive(request: Request, company_id: str, kind: Literal["metadata", "workbooks"] = "metadata",
                                      page: int = Query(1, ge=1)):
        return await _call(lambda: _state(request).company_views.voucher_archive(company_id, kind, page))

    @routes.get("/api/v1/companies/{company_id}/voucher-recovery")
    async def company_voucher_recovery(request: Request, company_id: str, batch: str = Query("", pattern="^(?:[0-9a-f]{64})?$")):
        return await _call(lambda: _state(request).company_views.voucher_recovery(company_id, batch=batch))

    @routes.post("/api/v1/companies/{company_id}/voucher-recovery")
    async def restore_company_voucher_metadata(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.voucher_recovery(
            company_id, command=payload if isinstance(payload, dict) else {}))

    @routes.get("/api/v1/companies/{company_id}/voucher-drafts")
    async def company_voucher_drafts(request: Request, company_id: str):
        return await _call(lambda: _state(request).company_views.voucher_drafts(company_id))

    @routes.post("/api/v1/companies/{company_id}/voucher-drafts")
    async def generate_company_voucher_draft(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.generate_voucher_draft(company_id, payload))

    @routes.get("/api/v1/companies/{company_id}/voucher-drafts/{name}")
    async def company_voucher_draft(request: Request, company_id: str, name: str, compact: bool = False):
        return await _call(lambda: _state(request).company_views.voucher_draft(company_id, name, compact=compact))

    @routes.get("/api/v1/companies/{company_id}/voucher-drafts/{name}/events")
    async def company_voucher_events(request: Request, company_id: str, name: str, revision: str,
                                     month: str, number: str, backup: str = "", page: int = Query(1, ge=1)):
        return await _call(lambda: _state(request).company_views.voucher_history(
            company_id, name, revision=revision, key=(month, number), page=page, backup=backup))

    @routes.get("/api/v1/companies/{company_id}/voucher-drafts/{name}/backups")
    async def company_voucher_backups(request: Request, company_id: str, name: str, backup: str = "",
                                      revision: str = "", keyword: str = "", page: int = Query(1, ge=1)):
        return await _call(lambda: _state(request).company_views.voucher_history(
            company_id, name, revision=revision, page=page, backup=backup, keyword=keyword))

    @routes.get("/api/v1/companies/{company_id}/voucher-drafts/{name}/versions")
    async def company_voucher_versions(request: Request, company_id: str, name: str, month: str, number: str,
                                       revision: str, history: bool = False, page: int = Query(1, ge=1)):
        return await _call(lambda: _state(request).company_views.voucher_versions(
            company_id, name, month, number, revision, history, page))

    @routes.put("/api/v1/companies/{company_id}/voucher-drafts/{name}")
    async def save_company_voucher_draft(request: Request, company_id: str, name: str, compact: bool = False):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.save_voucher_draft(company_id, name, payload, compact=compact))

    @routes.post("/api/v1/companies/{company_id}/voucher-drafts/{name}/rebook")
    async def rebook_company_voucher_invoice(request: Request, company_id: str, name: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.rebook_voucher_invoice(company_id, name, payload))

    @routes.get("/api/v1/companies/{company_id}/voucher-drafts/{name}/export-jobs/{token}")
    async def company_voucher_export_job(request: Request, company_id: str, name: str, token: str):
        return await _call(lambda: _state(request).company_views.voucher_export_job(company_id, name, token))

    @routes.post("/api/v1/companies/{company_id}/voucher-drafts/{name}/export")
    async def export_company_voucher_draft(request: Request, company_id: str, name: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.export_voucher_draft(company_id, name, payload))

    @routes.get("/api/v1/invoice-tags")
    async def invoice_tags(request: Request, include_usage: bool = Query(False)):
        return await _call(lambda: _state(request).company_views.invoice_tags(include_usage=include_usage))

    @routes.put("/api/v1/invoice-tags")
    async def save_invoice_tags(request: Request):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.save_invoice_tags(payload))

    @routes.get("/api/v1/companies/{company_id}/invoice-tags")
    async def company_invoice_tags(request: Request, company_id: str):
        return await _call(lambda: _state(request).company_views.company_invoice_tags(company_id))

    @routes.put("/api/v1/companies/{company_id}/invoice-tags")
    async def save_company_invoice_tags(request: Request, company_id: str):
        _require_same_origin_write(request)
        payload = await _json_body(request)
        return await _call(lambda: _state(request).company_views.save_company_invoice_tags(company_id, payload))

    return routes
