"""首页待办 HTTP 接口。"""

import json
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from invoice_hub.services.home_tasks import HomeTaskError, HomeTaskService

MAX_JSON = 64 * 1024


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _reject_constant(value: str) -> None:
    raise ValueError(value)


async def _json(request: Request) -> dict:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, {"code": "HOME_TASK_BODY_INVALID", "message": "请求体必须是 JSON。"})
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_JSON:
            raise HTTPException(413, {"code": "HOME_TASK_BODY_TOO_LARGE", "message": "请求体过大。"})
        body.extend(chunk)
    try:
        value = json.loads(body, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise HTTPException(400, {"code": "HOME_TASK_BODY_INVALID", "message": "JSON 格式错误或包含重复键。"}) from None
    if not isinstance(value, dict):
        raise HTTPException(400, {"code": "HOME_TASK_BODY_INVALID", "message": "请求体必须是 JSON 对象。"})
    return value


async def _call(function, *args, **kwargs):
    try:
        return await run_in_threadpool(function, *args, **kwargs)
    except HomeTaskError as exc:
        raise HTTPException(exc.status_code, exc.detail()) from None


def router(service: HomeTaskService, require_write: Callable[[Request], None]) -> APIRouter:
    routes = APIRouter(prefix="/api/v1/workspace/tasks")

    @routes.get("")
    async def list_home_tasks(
        scope: str = "", period_key: str = "", month: str = "", date: str = "", include_completed: bool = True,
        deadline_limit: Annotated[int, Query(ge=0, le=50)] = 0,
        deadline_offset: Annotated[int, Query(ge=0)] = 0,
    ):
        return await _call(
            service.list_tasks, scope=scope, period_key=period_key, month=month,
            anchor_date=date, include_completed=include_completed,
            deadline_limit=deadline_limit, deadline_offset=deadline_offset,
        )

    @routes.post("", status_code=201, responses={200: {"description": "已恢复待办或已有同一来源的办税日历待办"}})
    async def create_home_tasks(request: Request, response: Response):
        require_write(request)
        result = await _call(service.create, await _json(request))
        if result.get("duplicate") or "restored_count" in result:
            response.status_code = 200
        return result

    @routes.post("/clear-completed")
    async def clear_completed_home_tasks(request: Request, with_undo: bool = False):
        require_write(request)
        return await _call(service.clear_completed, await _json(request), with_undo=with_undo)

    @routes.patch("/{task_id}")
    async def update_home_task(request: Request, task_id: str):
        require_write(request)
        return await _call(service.update, task_id, await _json(request))

    @routes.delete("/{task_id}")
    async def delete_home_task(request: Request, task_id: str, with_undo: bool = False):
        require_write(request)
        return await _call(service.delete, task_id, with_undo=with_undo)

    return routes
