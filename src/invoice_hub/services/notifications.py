"""In-app notification center service and Tauri host unread badge synchronization."""
from __future__ import annotations

import threading

from invoice_hub.platform import host_rpc
from invoice_hub.storage import SQLiteRepository


class NotificationService:
    """Manages persisted notifications and synchronizes unread counts to the Tauri host."""

    def __init__(self, *, repo: SQLiteRepository) -> None:
        self.repo = repo
        self._badge_lock = threading.Lock()
        self._last_synced_count: int | None = None

    def list_notifications(self, limit: int = 50) -> dict:
        bounded = max(1, min(200, int(limit or 50)))
        data = self.repo.list_notifications(limit=bounded)
        # Lifespan can precede host authorization and tray setup. Reconcile on
        # workspace load; successful identical counts are already deduplicated.
        self.sync_host_badge()
        return {"ok": True, **data}

    def mark_read(self, ids: list[int] | None = None) -> dict:
        unread_count = self.repo.mark_notifications_read(ids)
        self.repo.append_event("notifications.read", payload={"unread_count": unread_count})
        self.sync_host_badge()
        return {"ok": True, "unread_count": unread_count}

    def clear(self) -> dict:
        unread_count = self.repo.clear_notifications()
        self.repo.append_event("notifications.read", payload={"unread_count": 0, "cleared": True})
        self.sync_host_badge()
        return {"ok": True, "unread_count": unread_count}

    def sync_host_badge(self, count: int | None = None, *, force: bool = False) -> None:
        """Best-effort sync of unread count to the Tauri tray/window badge via private Host RPC."""
        if not host_rpc.desktop_host_mode_enabled():
            return
        with self._badge_lock:
            # Read after acquiring the lock so a delayed SSE cannot undo mark-read.
            target = self.repo.unread_notification_count() if count is None else max(0, int(count))
            if not force and self._last_synced_count == target:
                return
            try:
                host_rpc.set_notification_badge(target)
                self._last_synced_count = target
            except host_rpc.HostRpcError:
                # Tray badge sync is advisory; never fail API calls or SSE streams if the host is busy.
                pass
