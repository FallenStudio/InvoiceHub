"""Read-only server source API; all connection I/O is dispatched to source workers."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    StrictInt,
    ValidationError,
)
from starlette.concurrency import run_in_threadpool

from invoice_hub.platform import host_rpc
from invoice_hub.platform.windows import pick_directory
from invoice_hub.services.file_preview import FilePreviewError
from invoice_hub.storage.source_adapters import SourceError


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Payload):
    protocol: Literal["mounted", "sftp"]
    name: str = Field(min_length=1, max_length=100)
    root: str = Field(min_length=1, max_length=2048)
    host: str = ""
    port: StrictInt = Field(default=22, ge=1, le=65535)
    username: str = ""


class Fingerprint(Payload):
    revision: StrictInt
    fingerprint: str = Field(max_length=100)


class CredentialWrite(Payload):
    revision: StrictInt = Field(ge=1)
    auth_mode: Literal["ssh_agent", "credential_password", "credential_key"]
    secret: SecretStr | None = None


class SourceRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request: Request):
            try:
                return await handle(request)
            except RequestValidationError:
                # A misplaced credential field on a related source route is
                # also sensitive. Do not echo the caller's validation input.
                raise HTTPException(status_code=422, detail="服务器来源请求格式无效。") from None

        return route


async def _credential_payload(request: Request) -> CredentialWrite:
    # FastAPI's normal validation response includes the rejected input. Bound
    # and validate this body here so even malformed secrets stay write-only.
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail={"code": "invalid_credential"})
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 24 * 1024:
            raise HTTPException(status_code=413, detail={"code": "invalid_credential"})
        body.extend(chunk)
    try:
        return CredentialWrite.model_validate_json(body)
    except ValidationError:
        raise HTTPException(status_code=422, detail={"code": "invalid_credential", "message": "SFTP 凭据格式无效。"}) from None


class Binding(Payload):
    company_id: str = Field(max_length=100)
    role: Literal["cost_invoice_dir", "issued_invoice_dir"]
    scope_parent_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")
    binding_revision: StrictInt | None = Field(default=None, ge=0)


class Settings(Payload):
    revision: StrictInt
    binding: Binding | None = None
    cache_budget: StrictInt = Field(ge=64*1024**2, le=10*1024**3)
    preview_hash: str = Field(default="", max_length=64)
    confirm: StrictBool = False


class Job(Payload):
    kind: Literal["probe", "scan", "download", "summary"]
    entry_id: str = Field(default="", max_length=32)
    entry_ids: list[str] = Field(default_factory=list, max_length=100)
    parent_id: str = Field(default="", max_length=32)
    full: StrictBool = False
    verify: StrictBool = False


class Preview(Payload):
    entry_id: str = Field(default="", max_length=32)
    entry_ids: list[str] = Field(default_factory=list, max_length=100)
    allow_stale: StrictBool = False


class SelectionSummary(Payload):
    entry_ids: list[str] = Field(min_length=1, max_length=1000)
    parent_id: str = Field(default="", max_length=32)
    generation: str = Field(default="", max_length=32)


def router(service, require_write, require_picker):
    routes = APIRouter(prefix="/api/v1/sources", tags=["server sources"], route_class=SourceRoute)

    def require_credential_write(request: Request):
        require_write(request)
        if host_rpc.credential_store_available():
            origin = request.headers.get("origin")
            expected = host_rpc.HOST_RPC_EXPECTED_ORIGIN
            if request.url.netloc != expected.removeprefix("http://") or origin not in (None, expected):
                raise HTTPException(status_code=403, detail="SFTP 凭据仅接受桌面宿主的本机请求。")

    def run(action):
        try:
            return action()
        except SourceError as exc:
            detail = ({"code": exc.code, "message": str(exc)}
                      if exc.code in {"binding_conflict", "invalid_binding", "cache_cleanup_failed"} else str(exc))
            raise HTTPException(status_code=404 if exc.code == "not_found" else 409, detail=detail) from None
        except FilePreviewError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
        except host_rpc.CredentialStoreUnavailable:
            raise HTTPException(status_code=503, detail={
                "code": "credential_store_unavailable",
                "message": "系统凭据库不可用，请在 InvoiceHub 桌面宿主中重查来源状态。",
            }) from None
        except OSError:
            raise HTTPException(status_code=503, detail={
                "code": "source_storage_unavailable",
                "message": "来源状态保存或读取失败，请重查来源状态。",
            }) from None

    @routes.get("")
    def sources():
        return run(service.list)

    @routes.get("/mounted-shares")
    def mounted_shares():
        return run(service.mounted_shares)

    @routes.post("")
    def add(payload: Profile, request: Request):
        require_write(request)
        return {"ok": True, "source": run(lambda: service.add(payload.model_dump()))}

    @routes.post("/pick")
    def pick(request: Request):
        require_picker(request)
        try:
            return pick_directory(service.root, "选择已挂载的服务器共享目录", host_command=host_rpc.HostRpcCommand.PICK_COMPANY_DIRECTORY)
        except (host_rpc.HostRpcError, OSError):
            raise HTTPException(status_code=503, detail="原生目录选择器不可用，可填写已挂载的目录路径。") from None

    @routes.get("/{sid}")
    def status(sid: str):
        return {"ok": True, "source": run(lambda: service.get(sid))}

    @routes.delete("/{sid}")
    def forget(sid: str, request: Request, revision: int = Query(ge=1)):
        require_credential_write(request)
        return run(lambda: service.forget(sid, revision))

    @routes.patch("/{sid}")
    def configure(sid: str, payload: Settings, request: Request):
        require_write(request)
        return {"ok": True, "source": run(lambda: service.configure(sid, payload.model_dump(exclude_unset=True)))}

    @routes.post("/{sid}/settings/preview")
    def preview_settings(sid: str, payload: Settings, request: Request):
        require_write(request)
        return {"ok": True, **run(lambda: service.preview_settings(sid, payload.model_dump(exclude_unset=True)))}

    @routes.put("/{sid}/credential", openapi_extra={"requestBody": {
        "required": True, "content": {"application/json": {"schema": CredentialWrite.model_json_schema()}},
    }})
    async def put_credential(sid: str, request: Request):
        require_credential_write(request)
        payload = await _credential_payload(request)
        secret = payload.secret.get_secret_value() if payload.secret is not None else None
        source = await run_in_threadpool(run, lambda: service.put_credential(sid, payload.revision, payload.auth_mode, secret))
        return {"ok": True, "source": source}

    @routes.delete("/{sid}/credential")
    def delete_credential(sid: str, request: Request, revision: int = Query(ge=1)):
        require_credential_write(request)
        return {"ok": True, "source": run(lambda: service.delete_credential(sid, revision))}

    @routes.post("/{sid}/fingerprint")
    def confirm(sid: str, payload: Fingerprint, request: Request):
        require_credential_write(request)
        return {"ok": True, "source": run(lambda: service.confirm(sid, payload.revision, payload.fingerprint))}

    @routes.post("/{sid}/tasks")
    def start(sid: str, payload: Job, request: Request):
        require_write(request)
        return {"ok": True, "source": run(lambda: service.start(sid, **payload.model_dump()))}

    @routes.post("/{sid}/cancel")
    def cancel(sid: str, request: Request):
        require_write(request)
        return {"ok": True, "source": run(lambda: service.cancel(sid))}

    @routes.post("/{sid}/disconnect")
    def disconnect(sid: str, request: Request):
        require_write(request)
        return {"ok": True, "source": run(lambda: service.cancel(sid, disconnect=True))}

    @routes.get("/{sid}/entries")
    def entries(sid: str, parent_id: str = Query(default="", max_length=32), page: int = Query(default=1, ge=1, le=1000), keyword: str = Query(default="", max_length=200)):
        return {"ok": True, **run(lambda: service.entries(sid, parent_id, page, keyword))}

    @routes.get("/{sid}/summary")
    def summary(
        sid: str,
        parent_id: str = Query(default="", max_length=32),
        page: int = Query(default=1, ge=1, le=1000),
        page_size: int = Query(default=200, ge=1, le=200),
        keyword: str = Query(default="", max_length=200),
        file_ext: str = Query(default="", max_length=16),
        status: str = Query(default="", max_length=32),
        invoice_type: str = Query(default="", max_length=64),
        date_sort: Literal["", "asc", "desc"] = Query(default=""),
    ):
        return {
            "ok": True,
            **run(
                lambda: service.summary(
                    sid,
                    parent_id,
                    page=page,
                    page_size=page_size,
                    keyword=keyword,
                    file_ext=file_ext,
                    status=status,
                    invoice_type=invoice_type,
                    date_sort=date_sort,
                )
            ),
        }

    @routes.post("/{sid}/selection-summary")
    def selection_summary(sid: str, payload: SelectionSummary, request: Request):
        require_write(request)
        return run(lambda: service.selection_summary(sid, **payload.model_dump()))

    @routes.delete("/{sid}/cache")
    def clear(sid: str, request: Request):
        require_write(request)
        return run(lambda: service.clear_cache(sid))

    @routes.post("/{sid}/previews")
    def preview(sid: str, payload: Preview, request: Request):
        require_write(request)
        return {"ok": True, **run(lambda: service.preview(sid, **payload.model_dump()))}

    @routes.post("/{sid}/previews/{job_id}/keep-alive")
    def keep_alive(sid: str, job_id: str, request: Request):
        require_write(request)
        return run(lambda: service.keep_alive_preview(sid, job_id))

    @routes.get("/{sid}/previews/{job_id}/text")
    def text(sid: str, job_id: str):
        return {"ok": True, "text": run(lambda: service.preview_content(sid, job_id))}

    @routes.get("/{sid}/previews/{job_id}/files/{file_number}/text")
    def file_text(sid: str, job_id: str, file_number: int):
        return Response(run(lambda: service.preview_content(sid, job_id, file_number=file_number)), media_type="text/plain; charset=utf-8", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @routes.delete("/{sid}/previews/{job_id}")
    def release(sid: str, job_id: str, request: Request):
        require_write(request)
        return run(lambda: service.release_preview(sid, job_id))

    @routes.get("/{sid}/previews/{job_id}/pages/{page}")
    def page(sid: str, job_id: str, page: int):
        return Response(run(lambda: service.preview_content(sid, job_id, page)), media_type="image/png", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @routes.get("/{sid}/previews/{job_id}/pages/{page}/layer")
    def page_layer(sid: str, job_id: str, page: int):
        return JSONResponse(run(lambda: service.preview_text_layer(sid, job_id, page)), headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @routes.get("/{sid}/previews/{job_id}/files/{file_number}/pages/{page}")
    def file_page(sid: str, job_id: str, file_number: int, page: int):
        return Response(run(lambda: service.preview_content(sid, job_id, page, file_number=file_number)), media_type="image/png", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @routes.get("/{sid}/previews/{job_id}/files/{file_number}/pages/{page}/layer")
    def file_page_layer(sid: str, job_id: str, file_number: int, page: int):
        return JSONResponse(run(lambda: service.preview_text_layer(sid, job_id, page, file_number=file_number)), headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    return routes
