"""Notification list, read acknowledgement, and clear routes."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, Request

from invoice_hub.api.common import _require_same_origin_write


def _notifications(request: Request):
    return request.app.state.notifications


def router() -> APIRouter:
    routes = APIRouter()

    @routes.get("/api/v1/notifications")
    def list_notifications(request: Request, limit: int = Query(50, ge=1, le=200)) -> dict:
        return _notifications(request).list_notifications(limit=limit)

    @routes.post("/api/v1/notifications/read")
    async def mark_notifications_read(request: Request) -> dict:
        _require_same_origin_write(request)
        raw = await request.body()
        if not raw.strip():
            payload: object = {}
        else:
            try:
                payload = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise HTTPException(status_code=400, detail="通知已读请求必须是合法 JSON。") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="通知已读请求体必须是对象。")
        raw_ids = payload.get("ids")
        ids: list[int] | None = None
        if raw_ids is not None and not payload.get("all"):
            if not isinstance(raw_ids, list):
                raise HTTPException(status_code=422, detail="ids 必须是整数列表。")
            parsed: list[int] = []
            for item in raw_ids:
                if type(item) is not int or item <= 0:
                    raise HTTPException(status_code=422, detail="通知 ID 必须是正整数。")
                parsed.append(item)
            ids = parsed
        return _notifications(request).mark_read(ids)

    @routes.delete("/api/v1/notifications")
    def clear_notifications(request: Request) -> dict:
        _require_same_origin_write(request)
        return _notifications(request).clear()

    return routes
