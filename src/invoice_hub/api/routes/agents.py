"""Same-origin local management only; never accepts an Agent token over HTTP."""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from invoice_hub.api.common import _require_same_origin_write
from invoice_hub.mcp.transport import decode
from invoice_hub.platform import host_rpc
from invoice_hub.services.agent_policy import AgentError


def router(gateway, adapters) -> APIRouter:
    routes = APIRouter(prefix="/api/v1/agents")

    async def body(request):
        _require_same_origin_write(request)
        if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
            raise HTTPException(415, "JSON required")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 128 * 1024:
                raise HTTPException(413, "Request too large")
        try:
            return decode(bytes(raw))
        except (ValueError, UnicodeError, RecursionError):
            raise HTTPException(422, "Invalid JSON") from None

    async def call(action):
        try:
            return await run_in_threadpool(action)
        except AgentError as exc:
            return JSONResponse(exc.payload(), status_code=exc.status_code)
        except (ValueError, KeyError, TypeError, OSError, ValidationError):
            return JSONResponse(AgentError("INVALID_ARGUMENTS").payload(), status_code=422)
        except Exception:
            return JSONResponse(AgentError("SERVICE_UNAVAILABLE").payload(), status_code=503)

    @routes.get("")
    async def status():
        return await call(lambda: {**gateway.store.public(), "status": gateway.status})

    @routes.get("/activity")
    async def activity(before_seq: int | None = Query(None, ge=1, le=2**63 - 1),
                       limit: int = Query(50, ge=1, le=200)):
        return await call(lambda: gateway.activity(before_seq, limit))

    @routes.post("/preview")
    async def preview(request: Request):
        data = await body(request)
        return await call(lambda: gateway.store.preview(data["action"], data["args"]))

    @routes.post("/apply")
    async def apply(request: Request):
        data = await body(request)
        return await call(lambda: gateway.apply(data))

    @routes.post("/pairings")
    async def pair(request: Request):
        data = await body(request)
        return await call(lambda: gateway.begin_pair(data))

    @routes.post("/pairings/confirm")
    async def confirm(request: Request):
        data = await body(request)
        return await call(lambda: gateway.confirm_pair(data["pair_code"]))

    @routes.get("/approvals")
    async def approvals():
        return await call(gateway.approvals)

    @routes.get("/approvals/{request_id}")
    async def approval(request_id: str):
        def read():
            result = gateway.state.get_task(request_id)
            if result["task_type"] not in {"agent_approval", "agent_tax_proposal"}:
                raise AgentError("NOT_FOUND", status_code=404)
            return result
        return await call(read)

    @routes.post("/approvals/{request_id}/resolve")
    async def resolve(request: Request, request_id: str):
        data = await body(request)
        return await call(lambda: gateway.resolve(request_id, data["choice"]))

    @routes.post("/{agent_id}/simulate")
    async def simulate(request: Request, agent_id: str):
        data = await body(request)
        return await call(lambda: gateway.simulate(agent_id, data))

    @routes.post("/presets/prepare")
    async def prepare_preset(request: Request):
        data = await body(request)
        return await call(lambda: gateway.presets.prepare(**data))

    @routes.post("/presets/launch")
    async def launch_preset(request: Request):
        # Opening a native client requires an explicit loopback Origin even for
        # callers which can use the other management routes without a browser.
        origin = request.headers.get("origin", "")
        if (not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?", origin)
                or (host_rpc.is_configured() and origin != host_rpc.HOST_RPC_EXPECTED_ORIGIN)):
            raise HTTPException(403, "客户端打开请求来源无效")
        data = await body(request)
        return await call(lambda: gateway.presets.launch(**data))

    @routes.post("/presets/receipt")
    async def read_preset(request: Request):
        data = await body(request)
        return await call(lambda: gateway.presets.read(**data))

    @routes.get("/adapters")
    async def detect():
        return await call(adapters.detect)

    @routes.post("/adapters/preview")
    async def adapter_preview(request: Request):
        data = await body(request)
        return await call(lambda: adapters.preview(**data))

    @routes.post("/adapters/apply")
    async def adapter_apply(request: Request):
        data = await body(request)
        return await call(lambda: adapters.apply(data))

    return routes
