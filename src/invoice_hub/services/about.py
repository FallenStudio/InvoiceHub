"""About page and update lifecycle: build identity, public links, update checks and install.

Split out of ``AppState`` (ENG-03); routes call it as ``state.about`` (ENG-08). Feed fetching, caching and version approval stay in ``UpdateService``.

Inside a configured Tauri host every check is an install preflight: strict fresh metadata and
the host's own candidate must agree before a one-shot, process-local approval is recorded,
and ``install_update`` consumes it. ``_host_update_lock`` serialises that lifecycle without
blocking; a contended check returns the busy result immediately and writes no event. The
approval never reaches the Web API.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Callable
from urllib.parse import urlsplit

from invoice_hub.about_documents import (
    acknowledgements_payload,
    privacy_notice_payload,
    release_notes_payload,
)
from invoice_hub.platform import host_rpc, open_external_url
from invoice_hub.services.update_service import UpdateService, _validate_https_url
from invoice_hub.storage import SQLiteRepository
from invoice_hub.storage.repository import FIRST_OPENED_AT, valid_opened_at
from invoice_hub.version import (
    CHANGELOG_URL,
    DEVELOPER_NAME,
    DEVELOPER_URL,
    LOCAL_WEBSITE_PATH,
    NOTICES_URL,
    PRIVACY_URL,
    PRODUCT_DISPLAY_NAME,
    PRODUCT_NAME,
    PUBLIC_SOURCE_URL,
    RELEASES_URL,
    SPONSOR_URL,
    UPDATE_ALLOWED_HOSTS,
    WEBSITE_URL,
)

ABOUT_EXTERNAL_LINKS = {
    "github": PUBLIC_SOURCE_URL,
    "changelog": CHANGELOG_URL,
    "developer": DEVELOPER_URL,
    "website_online": WEBSITE_URL,
    "sponsor": SPONSOR_URL,
    "privacy": PRIVACY_URL,
    "notices": NOTICES_URL,
}


class AboutService:
    def __init__(
        self,
        *,
        lock: threading.RLock,
        repo: SQLiteRepository,
        update_service: UpdateService,
        build_manifest: dict,
        package_manifest: dict,
        preferences: Callable[[], dict],
    ) -> None:
        self._lock = lock
        self.repo = repo
        self._update_service = update_service
        self._build_manifest = build_manifest
        self._package_manifest = package_manifest
        self._preferences = preferences
        self._update_check_timer: threading.Timer | None = None
        self._host_update_lock = threading.Lock()
        self._host_update_approval_version = ""
        self._host_update_check_generation = 0

    def _tauri_desktop_host_enabled(self) -> bool:
        return host_rpc.desktop_host_mode_enabled()

    def preferences(self) -> dict:
        return self._preferences()

    def append_event(self, event_type: str, payload: dict | None = None, error: dict | None = None, task_id: str | None = None) -> dict:
        return self.repo.append_event(event_type, payload=payload, error=error, task_id=task_id)

    def _companion_summary(self) -> dict[str, int | str] | None:
        # About also feeds feedback configuration. Never initialize settings or report a made-up day.
        try:
            raw = self.repo.get_setting(FIRST_OPENED_AT)
            now = datetime.now(UTC)
            first = valid_opened_at(raw, now)
            if first is None:
                return None
            first_date = first.astimezone().date()
            days = (now.astimezone().date() - first_date).days + 1
            return {"days": days, "first_opened_date": first_date.isoformat()} if days > 0 else None
        except (sqlite3.Error, OSError, ValueError, OverflowError):
            return None

    def about(self) -> dict:
        package = self._package_manifest
        build = self._build_manifest
        return {
            "ok": True,
            "product": {
                "name": PRODUCT_NAME,
                "display_name": PRODUCT_DISPLAY_NAME,
                "version": package["product_version"],
            },
            "package": {
                "id": package["package_id"],
                "platform": package["platform"],
                "architecture": package["architecture"],
                "type": package["package_type"],
                "manifest_status": package["manifest_status"],
            },
            "build": {
                "id": build["build_id"],
                "source_commit": build["source_commit"],
                "built_at": build["built_at"],
                "api_contract_version": build["api_contract_version"],
            },
            "developer": {
                "name": DEVELOPER_NAME,
                "url": DEVELOPER_URL,
            },
            "companion": self._companion_summary(),
            "links": {
                "website": LOCAL_WEBSITE_PATH,
                "website_online": WEBSITE_URL,
                "sponsor": SPONSOR_URL,
                "developer": DEVELOPER_URL,
                "github": PUBLIC_SOURCE_URL,
                "release_notes": CHANGELOG_URL,
                "privacy": PRIVACY_URL,
                "notices": NOTICES_URL,
            },
            "update": self._decorate_update_state(self._update_service.state()),
        }

    def _safe_direct_download_url(self, state: dict) -> str:
        """Return the validated GitHub Release asset URL for browser download, or empty."""

        if state.get("status") != "available":
            return ""
        artifact = state.get("artifact")
        if not isinstance(artifact, dict):
            return ""
        candidate = str(artifact.get("url") or "").strip()
        if not candidate:
            return ""
        try:
            validated = _validate_https_url(candidate, UPDATE_ALLOWED_HOSTS)
        except Exception:
            return ""
        prefix = f"{RELEASES_URL}/download/"
        if not validated.startswith(prefix):
            return ""
        parsed = urlsplit(validated)
        parts = PurePosixPath(parsed.path).parts
        if ".." in parts or "." in parts or parsed.query or parsed.fragment:
            return ""
        # Expect /<owner>/<repo>/releases/download/<tag>/<filename>
        relative_suffix = validated[len(prefix) :]
        suffix_parts = [segment for segment in relative_suffix.split("/") if segment]
        if len(suffix_parts) != 2:
            return ""
        return validated

    def _decorate_update_state(self, state: dict) -> dict:
        """Attach UI capability flags without reading or exposing host approval state."""

        decorated = dict(state)
        decorated["can_direct_download"] = bool(self._safe_direct_download_url(state))
        # Advertise in-app auto-install only when the running Tauri host explicitly
        # enables updater delegation; the process-local approval stays private.
        decorated["can_auto_install"] = bool(
            state.get("status") == "available"
            and self._tauri_desktop_host_enabled()
            and host_rpc.is_configured()
            and host_rpc.updater_enabled()
        )
        return decorated

    def release_notes(self) -> dict:
        return release_notes_payload(str(self._package_manifest.get("product_version") or ""))

    def privacy_notice(self) -> dict:
        return privacy_notice_payload()

    def acknowledgements(self) -> dict:
        return acknowledgements_payload(str(self._package_manifest.get("product_version") or ""))

    def open_about_link(self, link_key: str) -> dict:
        """Open a fixed public project link through the operating system shell."""

        key = str(link_key or "").strip().casefold()
        if key == "download":
            # Hand the validated Release artifact HTTPS URL to the OS default
            # browser for user-controlled download; never execute installers in-app.
            url = self._safe_direct_download_url(self._update_service.state())
            if not url:
                raise ValueError("当前没有可直接下载的更新安装包")
            open_external_url(url)
            return {"ok": True, "link_key": key}
        if key == "releases":
            # Tauri denies non-print target=_blank popups; Windows update downloads
            # open the validated release notes URL (or fixed Releases root) via OS shell.
            candidate = str(self._update_service.state().get("release_notes_url") or "").strip()
            url = RELEASES_URL
            if candidate:
                try:
                    _validate_https_url(candidate, UPDATE_ALLOWED_HOSTS)
                    url = candidate
                except Exception:
                    url = RELEASES_URL
            open_external_url(url)
            return {"ok": True, "link_key": key}
        try:
            url = ABOUT_EXTERNAL_LINKS[key]
        except KeyError as exc:
            raise ValueError("公开链接不可用") from exc
        open_external_url(url)
        return {"ok": True, "link_key": key}

    def check_for_updates(self, *, force: bool = False) -> dict:
        # API, settings, and scheduled checks share this method. In a configured
        # Tauri host process they are all delegated-install preflight, not an
        # ordinary cache-only public check.
        host_approval_requested = (
            self._tauri_desktop_host_enabled()
            and host_rpc.is_configured()
            and host_rpc.updater_enabled()
        )
        if not host_approval_requested:
            # Only a non-host process has no delegated install preflight. Keep
            # its ordinary cache/ETag and independent nonblocking busy behavior.
            result = self._update_service.check(force=force)
        elif not self._host_update_lock.acquire(blocking=False):
            # Do not reset a valid approval, touch host metadata, or write an
            # event while an owned host check/install lifecycle is in progress.
            result = self._update_service.busy_result()
            return {"ok": bool(result.get("ok")), "update": result}
        else:
            # Keep the strict metadata approval and host-owned candidate in one
            # serialized session. The approval is process-local and never
            # reaches the Web API.
            try:
                with self._lock:
                    self._host_update_approval_version = ""
                    self._host_update_check_generation += 1
                    approval_generation = self._host_update_check_generation
                result = self._update_service.check(force=force, require_fresh_body=True)
                if (
                    result.get("ok") is True
                    and result.get("status") == "available"
                ):
                    latest_version = str(result.get("latest_version") or "").strip()
                    if latest_version:
                        try:
                            host_candidate_version = host_rpc.update_check()
                        except host_rpc.HostRpcError:
                            host_candidate_version = None
                        if host_candidate_version == latest_version:
                            with self._lock:
                                if approval_generation == self._host_update_check_generation:
                                    self._host_update_approval_version = latest_version
            finally:
                self._host_update_lock.release()
        self.append_event(
            "updates.checked",
            {
                "status": result.get("status"),
                "latest_version": result.get("latest_version"),
                "error_code": result.get("error_code"),
                "force": bool(force),
            },
        )
        return {"ok": bool(result.get("ok")), "update": self._decorate_update_state(result)}

    def install_update(self) -> dict:
        """Delegate an already metadata-approved update to the owned Tauri host."""

        if not self._host_update_lock.acquire(blocking=False):
            # A competing lifecycle operation owns the one-shot approval. Do
            # not consume it or make a second private RPC while it is active.
            raise host_rpc.HostRpcError("Tauri host updater is unavailable")
        try:
            with self._lock:
                approval = self._host_update_approval_version
                # Install is one-shot even if the host rejects a stale candidate.
                self._host_update_approval_version = ""
            if not (
                approval
                and self._tauri_desktop_host_enabled()
                and host_rpc.is_configured()
                and host_rpc.updater_enabled()
            ):
                raise host_rpc.HostRpcError("Tauri host updater is unavailable")
            host_rpc.update_install()
        finally:
            self._host_update_lock.release()
        self.append_event("updates.install_requested", {"version": approval})
        return {"ok": True}

    def schedule_background_update_check(self, delay_seconds: float = 15.0) -> bool:
        if not self._package_manifest.get("manifest_valid"):
            return False
        if not self.preferences()["preferences"].get("auto_check_updates", True):
            return False
        with self._lock:
            if self._update_check_timer is not None:
                return False

            def run() -> None:
                try:
                    self.check_for_updates(force=False)
                except Exception as exc:
                    self.append_event("updates.background_failed", error={"message": str(exc)})

            timer = threading.Timer(max(0.0, float(delay_seconds)), run)
            timer.daemon = True
            self._update_check_timer = timer
            timer.start()
        return True
