"""Tests for persisted notifications, SSE/Host RPC unread badge sync, and retention cap."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app

SAME_ORIGIN = {"Origin": "http://127.0.0.1:8766"}


@pytest.fixture
def notif_env(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda *args, **kwargs: None,
    )
    badge_calls: list[int] = []
    monkeypatch.setattr("invoice_hub.platform.host_rpc.desktop_host_mode_enabled", lambda: True)
    monkeypatch.setattr("invoice_hub.platform.host_rpc.set_notification_badge", lambda count: badge_calls.append(int(count)))
    app = create_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8766") as client:
        yield app, client, badge_calls


def test_notification_lifecycle_and_host_badge_sync(notif_env):
    app, client, badge_calls = notif_env
    # Lifespan startup syncs initial badge count (0).
    assert badge_calls[0] == 0

    repo = app.state.invoice_hub.repo
    created_items = [
        repo.create_notification(title="发票变化", message=f"第 {i} 条", category="info")
        for i in range(1, 5)
    ]
    app.state.notifications.sync_host_badge(force=True)
    assert badge_calls[-1] == 4

    listed = client.get("/api/v1/notifications").json()
    assert listed["ok"] is True
    assert listed["unread_count"] == 4
    assert len(listed["items"]) == 4

    # Single read decrements unread count and syncs badge.
    single = client.post(
        "/api/v1/notifications/read",
        json={"ids": [created_items[0]["id"]]},
        headers=SAME_ORIGIN,
    )
    assert single.status_code == 200
    assert single.json()["unread_count"] == 3
    assert badge_calls[-1] == 3

    # Mark all read zeroes unread count and hides badge (0).
    all_read = client.post("/api/v1/notifications/read", json={"all": True}, headers=SAME_ORIGIN)
    assert all_read.status_code == 200
    assert all_read.json()["unread_count"] == 0
    assert badge_calls[-1] == 0

    # New unread notifications past 99 pass raw integer count (Host/Frontend format "99+").
    for i in range(105):
        repo.create_notification(title="批量", message=f"item {i}")
    app.state.notifications.sync_host_badge(force=True)
    assert badge_calls[-1] == 105

    cleared = client.delete("/api/v1/notifications", headers=SAME_ORIGIN)
    assert cleared.status_code == 200
    assert cleared.json()["unread_count"] == 0
    assert badge_calls[-1] == 0
    assert client.get("/api/v1/notifications").json()["items"] == []


def test_workspace_load_reconciles_unread_after_startup_rpc_failure(notif_env, monkeypatch):
    from invoice_hub.platform import host_rpc

    app, client, calls = notif_env
    app.state.invoice_hub.repo.create_notification(title="测试", message="启动后恢复")
    with monkeypatch.context() as patch:
        def unavailable(count):
            raise host_rpc.HostRpcError("not ready")

        patch.setattr(host_rpc, "set_notification_badge", unavailable)
        app.state.notifications.sync_host_badge(force=True)
    for _ in range(2):
        assert client.get("/api/v1/notifications").json()["unread_count"] == 1
    assert calls == [0, 1]


def test_notifications_keep_bounded_200_item_cap(tmp_path):
    from invoice_hub.storage import SQLiteRepository

    repo = SQLiteRepository(tmp_path / "notif.db")
    repo.init_db()
    for i in range(215):
        repo.create_notification(title="通知", message=f"m-{i}")
    res = repo.list_notifications(limit=200)
    assert len(res["items"]) == 200
    assert res["unread_count"] == 200
    assert res["items"][0]["message"] == "m-214"
