"""Private Tauri-host client; its credentials are never exposed to Web content."""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import MutableMapping
from enum import Enum
from typing import Any
from urllib import error, parse, request


HOST_RPC_URL_ENV = "INVOICE_HUB_HOST_RPC_URL"
HOST_RPC_TOKEN_ENV = "INVOICE_HUB_HOST_RPC_TOKEN"
HOST_RPC_EXPECTED_ORIGIN = "http://127.0.0.1:8766"
HOST_RPC_PATH = "/v1/host-rpc"
PICKER_DIALOG_TIMEOUT_SECONDS = 120
HOST_RPC_RESPONSE_MARGIN_SECONDS = 5
# Rust allows the native dialog to wait for 120 seconds; reserve time to return its response.
HOST_RPC_TIMEOUT_SECONDS = PICKER_DIALOG_TIMEOUT_SECONDS + HOST_RPC_RESPONSE_MARGIN_SECONDS
DESKTOP_HOST_SECRET_ENV = "INVOICE_HUB_DESKTOP_HOST_SECRET"
DESKTOP_HOST_MODE_ENV = "INVOICE_HUB_DESKTOP_HOST"
DESKTOP_UPDATER_ENABLED_ENV = "INVOICE_HUB_DESKTOP_UPDATER_ENABLED"
SFTP_ASKPASS_EXE_ENV = "INVOICE_HUB_SFTP_ASKPASS_EXE"
MAX_CREDENTIAL_BYTES = 8192
MAX_PASSWORD_BYTES = 1023
_TOKEN_PATTERN = re.compile(r"[0-9a-f]{64}")
_PRIVATE_HOST_ENV_NAMES = (
    HOST_RPC_URL_ENV,
    HOST_RPC_TOKEN_ENV,
    DESKTOP_HOST_SECRET_ENV,
    DESKTOP_HOST_MODE_ENV,
    DESKTOP_UPDATER_ENABLED_ENV,
    SFTP_ASKPASS_EXE_ENV,
)
_captured_configuration = ("", "")
_askpass_executable = ""


class HostRpcError(RuntimeError):
    """A deliberately redacted failure from the private desktop-host channel."""


class CredentialStoreUnavailable(HostRpcError):
    """The desktop credential store is not reachable or rejected the request."""


class HostRpcCommand(str, Enum):
    PICK_WATCH_DIRECTORY = "pick_watch_dir"
    PICK_COMPANY_DIRECTORY = "pick_company_directory"
    PICK_OUTBOUND_INVOICE_DIRECTORY = "pick_outbound_invoice_dir"
    PICK_OCR_DIRECTORY = "pick_ocr_directory"
    PICK_OCR_FILE = "pick_ocr_file"
    PICK_TEMPORARY_FILES = "pick_temporary_files"
    UPDATE_CHECK = "update_check"
    UPDATE_INSTALL = "update_install"
    SET_APP_ICON = "set_app_icon"
    SET_NOTIFICATION_BADGE = "set_notification_badge"
    CREDENTIAL_PUT = "credential_put"
    CREDENTIAL_GET = "credential_get"
    CREDENTIAL_DELETE = "credential_delete"
    CREDENTIAL_HAS = "credential_has"


_APP_ICON_IDS = frozenset({"website", "orange", "teal", "violet"})


def capture_environment() -> None:
    """Keep host-only picker credentials out of future child-process environments."""

    global _captured_configuration, _askpass_executable
    url = str(os.environ.pop(HOST_RPC_URL_ENV, "") or "").strip()
    token = str(os.environ.pop(HOST_RPC_TOKEN_ENV, "") or "").strip()
    _captured_configuration = (url, token)
    _askpass_executable = os.environ.pop(SFTP_ASKPASS_EXE_ENV, "")


def scrub_child_environment(environment: MutableMapping[str, str]) -> None:
    for name in _PRIVATE_HOST_ENV_NAMES:
        environment.pop(name, None)


def child_environment() -> dict[str, str]:
    environment = os.environ.copy()
    scrub_child_environment(environment)
    return environment


def _configured_values() -> tuple[str, str]:
    captured_url, captured_token = _captured_configuration
    if captured_url or captured_token:
        return captured_url, captured_token
    return (
        str(os.environ.get(HOST_RPC_URL_ENV) or "").strip(),
        str(os.environ.get(HOST_RPC_TOKEN_ENV) or "").strip(),
    )


def desktop_host_mode_enabled() -> bool:
    """True when this backend runs inside the Tauri desktop host (set by the host at launch)."""
    return os.environ.get(DESKTOP_HOST_MODE_ENV) == "tauri"


def is_configured() -> bool:
    url, token = _configured_values()
    return bool(url or token)


def credential_store_available() -> bool:
    if sys.platform not in {"darwin", "win32"} or not desktop_host_mode_enabled():
        return False
    try:
        return _configuration() is not None
    except (HostRpcError, ValueError):
        return False


def source_askpass_executable() -> str:
    if os.path.isabs(_askpass_executable) and os.path.isfile(_askpass_executable):
        return _askpass_executable
    return ""


def updater_enabled() -> bool:
    """Development bundles explicitly disable updater delegation."""

    return os.environ.get(DESKTOP_UPDATER_ENABLED_ENV, "1") == "1"


def _configuration() -> tuple[str, str] | None:
    url, token = _configured_values()
    if not url and not token:
        return None
    if not url or not token:
        raise HostRpcError("Tauri host native picker is unavailable")

    parsed = parse.urlsplit(url)
    try:
        port = parsed.port
    except ValueError:
        raise HostRpcError("Tauri host native picker is unavailable") from None
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or port is None
        or not (1 <= port <= 65535)
        or parsed.path != HOST_RPC_PATH
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
        or not _TOKEN_PATTERN.fullmatch(token)
    ):
        raise HostRpcError("Tauri host native picker is unavailable")
    return url, token


def _validated_response(raw: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, TypeError):
        raise HostRpcError("Tauri host native picker is unavailable") from None
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise HostRpcError("Tauri host native picker is unavailable")
    selected = payload.get("selected")
    path = payload.get("path")
    if not isinstance(selected, bool) or not isinstance(path, str):
        raise HostRpcError("Tauri host native picker is unavailable")
    if not selected and path:
        raise HostRpcError("Tauri host native picker is unavailable")
    return {"ok": True, "selected": selected, "path": path}


class _RejectRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HostRpcError("Tauri host redirected a private request")


def _post(payload: bytes, *, credential: bool = False) -> bytes | None:
    """Send one prebuilt fixed payload over the credentialed loopback channel."""

    configuration = _configuration()
    if configuration is None:
        return None
    url, token = configuration
    rpc_request = request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Origin": HOST_RPC_EXPECTED_ORIGIN,
        },
    )
    try:
        # Host RPC carries a bearer token and is only valid on the private loopback listener.
        handlers = [request.ProxyHandler({})]
        if credential:
            handlers.append(_RejectRedirect())
        direct_opener = request.build_opener(*handlers)
        with direct_opener.open(rpc_request, timeout=6 if credential else HOST_RPC_TIMEOUT_SECONDS) as response:
            if credential:
                return response.read(16 * 1024 + 1)
            return response.read()
    except (HostRpcError, OSError, ValueError, error.URLError):
        # The token must not appear in a Python API error or diagnostic output.
        raise HostRpcError("Tauri host request is unavailable") from None


def _send(command: HostRpcCommand) -> bytes | None:
    """Submit one fixed enum command without accepting caller-controlled metadata."""

    return _post(json.dumps({"command": command.value}, separators=(",", ":")).encode("utf-8"))


def _credential_command(command: HostRpcCommand, credential_id: str, **fields: str) -> dict[str, Any]:
    if credential_store_available() and re.fullmatch(r"[a-f0-9]{32}", credential_id):
        try:
            payload = {"command": command.value, "credential_id": credential_id, **fields}
            raw = _post(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(), credential=True)
            result = json.loads(raw) if raw and len(raw) <= 16 * 1024 else None
            if isinstance(result, dict) and result.get("ok") is True:
                return result
        except (HostRpcError, ValueError):
            pass
    raise CredentialStoreUnavailable("系统凭据库不可用。")


def credential_put(credential_id: str, secret: str) -> None:
    _credential_command(HostRpcCommand.CREDENTIAL_PUT, credential_id, secret=secret)


def credential_delete(credential_id: str) -> None:
    _credential_command(HostRpcCommand.CREDENTIAL_DELETE, credential_id)


def credential_has(credential_id: str) -> bool:
    present = _credential_command(HostRpcCommand.CREDENTIAL_HAS, credential_id).get("present")
    if type(present) is not bool:
        raise CredentialStoreUnavailable("系统凭据库不可用。")
    return present


def credential_get(credential_id: str) -> str | None:
    result = _credential_command(HostRpcCommand.CREDENTIAL_GET, credential_id)
    if set(result) == {"ok", "secret"}:
        secret = result["secret"]
        if secret is None:
            return None
        try:
            if isinstance(secret, str) and secret and "\0" not in secret and len(secret.encode()) <= MAX_CREDENTIAL_BYTES:
                return secret
        except UnicodeError:
            pass
    raise CredentialStoreUnavailable("系统凭据库不可用。")


def pick(command: HostRpcCommand) -> dict[str, Any] | None:
    """Request one predefined native picker or return ``None`` outside Tauri."""

    try:
        raw = _send(command)
        if raw is None:
            return None
        return _validated_response(raw)
    except HostRpcError:
        raise HostRpcError("Tauri host native picker is unavailable") from None


def _validated_update_check_response(raw: bytes) -> str | None:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, TypeError):
        raise HostRpcError("Tauri host updater is unavailable") from None
    if not isinstance(payload, dict) or set(payload) != {"ok", "available", "version"}:
        raise HostRpcError("Tauri host updater is unavailable")
    available = payload.get("available")
    version = payload.get("version")
    if payload.get("ok") is not True or not isinstance(available, bool) or not isinstance(version, str):
        raise HostRpcError("Tauri host updater is unavailable")
    if available and version:
        return version
    if not available and not version:
        return None
    raise HostRpcError("Tauri host updater is unavailable")


def update_check() -> str | None:
    """Return the host-owned candidate version, never its URL or signature."""

    try:
        raw = _send(HostRpcCommand.UPDATE_CHECK)
        if raw is None:
            raise HostRpcError("Tauri host updater is unavailable")
        return _validated_update_check_response(raw)
    except HostRpcError:
        raise HostRpcError("Tauri host updater is unavailable") from None


def update_install() -> None:
    """Ask the host to install its single approved in-memory candidate."""

    try:
        raw = _send(HostRpcCommand.UPDATE_INSTALL)
        if raw is None:
            raise HostRpcError("Tauri host updater is unavailable")
        payload = json.loads(raw.decode("utf-8"))
    except (HostRpcError, UnicodeDecodeError, ValueError, TypeError):
        raise HostRpcError("Tauri host updater is unavailable") from None
    if payload != {"ok": True}:
        raise HostRpcError("Tauri host updater is unavailable")


def set_app_icon(icon_id: str) -> None:
    """Apply one bundled App icon in the Tauri host before Python persists it."""

    normalized = str(icon_id or "").strip()
    if normalized not in _APP_ICON_IDS:
        raise HostRpcError("Tauri host App icon is unavailable")
    try:
        raw = _post(
            json.dumps(
                {"command": HostRpcCommand.SET_APP_ICON.value, "icon": normalized},
                separators=(",", ":"),
            ).encode("utf-8")
        )
        if raw is None or json.loads(raw.decode("utf-8")) != {"ok": True}:
            raise HostRpcError("Tauri host App icon is unavailable")
    except (HostRpcError, UnicodeDecodeError, ValueError, TypeError):
        raise HostRpcError("Tauri host App icon is unavailable") from None


def set_notification_badge(count: int) -> None:
    """Sync the unread notification count badge to the Tauri tray/window icon."""

    if type(count) is not int or count < 0:
        raise HostRpcError("Tauri host notification badge count is invalid")
    normalized = min(count, 9999)
    try:
        raw = _post(
            json.dumps(
                {"command": HostRpcCommand.SET_NOTIFICATION_BADGE.value, "count": normalized},
                separators=(",", ":"),
            ).encode("utf-8")
        )
        if raw is None:
            return
        if json.loads(raw.decode("utf-8")) != {"ok": True}:
            raise HostRpcError("Tauri host notification badge is unavailable")
    except (HostRpcError, UnicodeDecodeError, ValueError, TypeError):
        raise HostRpcError("Tauri host notification badge is unavailable") from None


def pick_temporary_files() -> list[str]:
    raw = _send(HostRpcCommand.PICK_TEMPORARY_FILES)
    try:
        payload = json.loads(raw or b"{}")
        paths = payload["paths"]
        if payload.get("ok") is not True or not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
            raise ValueError()
        return paths
    except (ValueError, KeyError, TypeError):
        raise HostRpcError("Tauri host native picker is unavailable") from None
