"""Strict unsigned dual-platform manual-download update Feed and lockstep generator.

This module serves public releases published without Apple Developer ID / Sparkle
or Windows Authenticode signing.  It keeps every non-certificate integrity check
intact (HTTPS allowlist, exact sizes, SHA-256 hashes, package IDs, receipt
binding, and cross-platform ``source_commit`` / ``core_build_id`` parity) while
explicitly forbidding fabricated ``macos-arm64-sparkle`` entries or auto-install
promises.  The generator also emits the legacy ``windows-only`` ``latest.json``
in lockstep so already-shipped ``v1.0.0`` Windows portable clients continue to
receive update notifications without breaking ``v1.0.0`` macOS clients.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlsplit

from packaging.version import InvalidVersion, Version

from invoice_hub.release.package_manifest import SHA256_PATTERN
from invoice_hub.release.update_metadata import (
    UPDATE_CHANNEL_PRE_RELEASE_KINDS,
    UpdateMetadataError,
    api_contract_date,
)
from invoice_hub.release.windows_alpha_metadata import (
    WINDOWS_ALPHA_ARTIFACT_KEY,
    WINDOWS_ALPHA_FEED_SCHEMA_VERSION,
    WINDOWS_ALPHA_FEED_SCOPE,
    validate_windows_alpha_feed,
)
from invoice_hub.version import (
    API_CONTRACT_VERSION,
    MACOS_DMG_PACKAGE_ID,
    MACOS_PUBLIC_PREVIEW_PACKAGE_ID,
    PRODUCT_VERSION,
    UPDATE_ALLOWED_HOSTS,
    UPDATE_CHANNEL,
    WINDOWS_NSIS_PREVIEW_PACKAGE_ID,
    WINDOWS_PACKAGE_ID,
)

MANUAL_UPDATE_FEED_SCHEMA_VERSION = 1
MANUAL_UPDATE_FEED_SCOPE = "dual-platform-manual"
RELEASES_ROOT = "https://github.com/FallenStudio/InvoiceHub"
_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")

# Unsigned manual downloads cover portable/NSIS Windows and preview/regular macOS
# DMG archives.  ``macos-arm64-sparkle`` is deliberately excluded here so an
# unsigned feed can never masquerade as a Sparkle-signed auto-update feed.
MANUAL_UPDATE_ARTIFACT_PACKAGE_IDS: dict[str, str] = {
    "windows-x86_64-portable": WINDOWS_PACKAGE_ID,
    "windows-x86_64-nsis": WINDOWS_NSIS_PREVIEW_PACKAGE_ID,
    "macos-arm64-preview-dmg": MACOS_PUBLIC_PREVIEW_PACKAGE_ID,
    "macos-arm64-dmg": MACOS_DMG_PACKAGE_ID,
}
_WINDOWS_ARTIFACT_KEYS = frozenset({"windows-x86_64-portable", "windows-x86_64-nsis"})
_MACOS_ARTIFACT_KEYS = frozenset({"macos-arm64-preview-dmg", "macos-arm64-dmg"})
_REQUIRED_ARTIFACT_FIELDS = frozenset({"url", "size_bytes", "sha256", "package_id", "core_build_id", "source_commit"})
_ALLOWED_ARTIFACT_FIELDS = _REQUIRED_ARTIFACT_FIELDS | {"receipt"}


def _default_url_validator(url: str, allowed_hosts: tuple[str, ...]) -> str:
    try:
        parsed = urlsplit(str(url or "").strip())
        port = parsed.port
    except ValueError as exc:
        raise UpdateMetadataError("UPDATE_HOST_REJECTED", "更新地址格式无效") from exc
    host = str(parsed.hostname or "").casefold()
    if (
        parsed.scheme.casefold() != "https"
        or not host
        or host not in allowed_hosts
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
    ):
        raise UpdateMetadataError("UPDATE_HOST_REJECTED", "更新地址不在发行白名单中")
    return parsed.geturl()


def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新元数据字段 {key!r} 必须是非空字符串")
    return value.strip()


def _published_at(value: object) -> str:
    text = str(value or "").strip()
    if not text.endswith("Z"):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "published_at 必须是 UTC RFC3339 时间")
    try:
        parsed = datetime.fromisoformat(text[:-1] + "+00:00")
    except ValueError as exc:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "published_at 不是有效时间") from exc
    if parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "published_at 必须使用 UTC")
    return text


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_version_for_channel(latest_text: str) -> str:
    try:
        parsed = Version(latest_text)
    except InvalidVersion as exc:
        raise UpdateMetadataError("UPDATE_VERSION_INVALID", "更新源版本号无效") from exc
    if UPDATE_CHANNEL == "stable":
        if parsed.is_prerelease or parsed.is_devrelease:
            raise UpdateMetadataError("UPDATE_VERSION_INVALID", "stable 更新通道只能发布正式版本")
    else:
        expected_pre_kind = UPDATE_CHANNEL_PRE_RELEASE_KINDS.get(UPDATE_CHANNEL)
        if expected_pre_kind is None:
            raise UpdateMetadataError("UPDATE_FEED_INVALID", "当前更新通道不支持预发布版本校验")
        if parsed.pre is None or parsed.pre[0] != expected_pre_kind:
            raise UpdateMetadataError(
                "UPDATE_VERSION_INVALID",
                f"{UPDATE_CHANNEL} 更新通道必须发布对应的预发布版本",
            )
    return latest_text


def _artifact(
    raw: object,
    key: str,
    *,
    allowed_hosts: tuple[str, ...],
    url_validator: Callable[[str, tuple[str, ...]], str],
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise UpdateMetadataError("UPDATE_ARTIFACT_NOT_FOUND", f"更新源缺少发行产物：{key}")
    keys = set(raw)
    if not _REQUIRED_ARTIFACT_FIELDS.issubset(keys) or not keys.issubset(_ALLOWED_ARTIFACT_FIELDS):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物字段集合无效：{key}")
    expected_package_id = MANUAL_UPDATE_ARTIFACT_PACKAGE_IDS[key]
    result: dict[str, Any] = {
        "url": url_validator(str(raw.get("url") or ""), allowed_hosts),
        "size_bytes": raw.get("size_bytes"),
        "sha256": str(raw.get("sha256") or "").casefold(),
        "package_id": str(raw.get("package_id") or ""),
        "core_build_id": str(raw.get("core_build_id") or "").casefold(),
        "source_commit": str(raw.get("source_commit") or "").casefold(),
    }
    if not isinstance(result["size_bytes"], int) or isinstance(result["size_bytes"], bool) or result["size_bytes"] <= 0:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物大小无效：{key}")
    if not SHA256_PATTERN.fullmatch(result["sha256"]):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物 SHA-256 无效：{key}")
    if result["package_id"] != expected_package_id:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物 package ID 无效：{key}")
    if not SHA256_PATTERN.fullmatch(result["core_build_id"]):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物 core build ID 无效：{key}")
    if not _COMMIT_PATTERN.fullmatch(result["source_commit"]):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物 source_commit 无效：{key}")
    if "receipt" in raw:
        receipt = raw.get("receipt")
        if not isinstance(receipt, dict) or set(receipt) != {"url", "sha256"}:
            raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物收据字段无效：{key}")
        receipt_sha = str(receipt.get("sha256") or "").casefold()
        if not SHA256_PATTERN.fullmatch(receipt_sha):
            raise UpdateMetadataError("UPDATE_FEED_INVALID", f"更新产物收据 SHA-256 无效：{key}")
        result["receipt"] = {
            "url": url_validator(str(receipt.get("url") or ""), allowed_hosts),
            "sha256": receipt_sha,
        }
    return result


def validate_manual_update_feed(
    payload: object,
    *,
    allowed_hosts: tuple[str, ...] = UPDATE_ALLOWED_HOSTS,
    url_validator: Callable[[str, tuple[str, ...]], str] = _default_url_validator,
) -> dict[str, Any]:
    """Validate an unsigned dual-platform manual-download Feed."""

    required_top_level = {
        "schema_version",
        "scope",
        "channel",
        "latest_version",
        "published_at",
        "minimum_api_contract",
        "release_notes_url",
        "source",
        "artifacts",
    }
    if not isinstance(payload, dict) or set(payload) != required_top_level:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "双平台手工更新元数据字段集合无效")
    if payload.get("schema_version") != MANUAL_UPDATE_FEED_SCHEMA_VERSION:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "更新元数据 schema_version 无效")
    if payload.get("scope") != MANUAL_UPDATE_FEED_SCOPE:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "更新元数据 scope 无效")
    channel = _required_text(payload, "channel")
    if channel != UPDATE_CHANNEL:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "更新通道与当前软件不一致")
    latest_text = _validate_version_for_channel(_required_text(payload, "latest_version"))
    published_at = _published_at(payload.get("published_at"))
    minimum_contract = _required_text(payload, "minimum_api_contract")
    api_contract_date(minimum_contract)
    release_notes_url = url_validator(_required_text(payload, "release_notes_url"), allowed_hosts)

    source = payload.get("source")
    if not isinstance(source, dict) or set(source) != {"tag", "url", "sha256", "source_commit", "core_build_id"}:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "更新源缺少有效源码信息")
    source_tag = _required_text(source, "tag")
    if source_tag != f"v{latest_text}":
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "源码 Tag 与 latest_version 不一致")
    normalized_source = {
        "tag": source_tag,
        "url": url_validator(_required_text(source, "url"), allowed_hosts),
        "sha256": _required_text(source, "sha256").casefold(),
        "source_commit": _required_text(source, "source_commit").casefold(),
        "core_build_id": _required_text(source, "core_build_id").casefold(),
    }
    if not SHA256_PATTERN.fullmatch(normalized_source["sha256"]):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "更新源的源码 SHA-256 无效")
    if not _COMMIT_PATTERN.fullmatch(normalized_source["source_commit"]):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "更新源的源码 source_commit 无效")
    if not SHA256_PATTERN.fullmatch(normalized_source["core_build_id"]):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "更新源的源码 core build ID 无效")

    raw_artifacts = payload.get("artifacts")
    if not isinstance(raw_artifacts, dict) or not raw_artifacts:
        raise UpdateMetadataError("UPDATE_ARTIFACT_NOT_FOUND", "更新源缺少 artifacts")
    unknown_keys = set(raw_artifacts) - set(MANUAL_UPDATE_ARTIFACT_PACKAGE_IDS)
    if unknown_keys:
        raise UpdateMetadataError(
            "UPDATE_FEED_INVALID",
            f"双平台手工更新元数据包含不支持的产物键：{', '.join(sorted(unknown_keys))}",
        )
    if not (set(raw_artifacts) & _WINDOWS_ARTIFACT_KEYS):
        raise UpdateMetadataError("UPDATE_ARTIFACT_NOT_FOUND", "双平台手工更新源缺少 Windows 安装包")
    if not (set(raw_artifacts) & _MACOS_ARTIFACT_KEYS):
        raise UpdateMetadataError("UPDATE_ARTIFACT_NOT_FOUND", "双平台手工更新源缺少 macOS 安装包")

    artifacts = {
        key: _artifact(raw_artifacts[key], key, allowed_hosts=allowed_hosts, url_validator=url_validator)
        for key in sorted(raw_artifacts)
    }
    core_build_ids = {artifact["core_build_id"] for artifact in artifacts.values()}
    if len(core_build_ids) != 1 or core_build_ids != {normalized_source["core_build_id"]}:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "双平台更新产物与源码的 core build ID 不一致")
    source_commits = {artifact["source_commit"] for artifact in artifacts.values()}
    if len(source_commits) != 1 or source_commits != {normalized_source["source_commit"]}:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "双平台更新产物与源码的 source_commit 不一致")

    return {
        "schema_version": MANUAL_UPDATE_FEED_SCHEMA_VERSION,
        "scope": MANUAL_UPDATE_FEED_SCOPE,
        "channel": channel,
        "latest_version": latest_text,
        "published_at": published_at,
        "minimum_api_contract": minimum_contract,
        "release_notes_url": release_notes_url,
        "source": normalized_source,
        "artifacts": artifacts,
    }


def _load_receipt_json(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"{label} 构建收据文件缺失：{path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"{label} 构建收据不是有效 JSON：{exc}") from exc
    if not isinstance(payload, dict):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", f"{label} 构建收据必须是 JSON 对象")
    return payload


def _verify_windows_portable_receipt(
    archive_path: Path,
    receipt_path: Path,
    *,
    actual_size: int,
    actual_sha256: str,
    expected_version: str,
    expected_commit: str,
    expected_core_build_id: str,
) -> None:
    receipt = _load_receipt_json(receipt_path, "Windows portable")
    archive_info = receipt.get("archive")
    if not isinstance(archive_info, dict):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "Windows portable 收据缺少 archive 字段")
    # Public update feeds must only be generated from finalized, verifier-passed receipts.
    verification_info = receipt.get("verification")
    checks = [
        (receipt.get("artifact_kind") == "tauri-windows-portable", "artifact_kind"),
        (receipt.get("product_version") == expected_version, "product_version"),
        (str(receipt.get("source_commit") or "").casefold() == expected_commit, "source_commit"),
        (str(receipt.get("core_build_id") or "").casefold() == expected_core_build_id, "core_build_id"),
        (receipt.get("package_id") == WINDOWS_PACKAGE_ID, "package_id"),
        (receipt.get("platform") == "windows", "platform"),
        (receipt.get("architecture") == "x86_64", "architecture"),
        (receipt.get("package_type") == "portable", "package_type"),
        (receipt.get("updater_enabled") is False, "updater_enabled"),
        (archive_info.get("name") == archive_path.name, "archive.name"),
        (archive_info.get("size_bytes") == actual_size, "archive.size_bytes"),
        (str(archive_info.get("sha256") or "").casefold() == actual_sha256, "archive.sha256"),
        (
            isinstance(verification_info, dict) and verification_info.get("complete") is True,
            "verification.complete",
        ),
    ]
    failed = [name for ok, name in checks if not ok]
    if failed:
        raise UpdateMetadataError(
            "UPDATE_FEED_INVALID",
            f"Windows portable 构建收据与实际产物不一致：{', '.join(failed)}",
        )


def _verify_macos_preview_receipt(
    dmg_path: Path,
    receipt_path: Path,
    *,
    actual_size: int,
    actual_sha256: str,
    expected_version: str,
    expected_commit: str,
    expected_core_build_id: str,
) -> None:
    receipt = _load_receipt_json(receipt_path, "macOS preview DMG")
    dmg_info = receipt.get("dmg")
    if not isinstance(dmg_info, dict):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "macOS preview 收据缺少 dmg 字段")
    # Reject pending preview receipts (verification.complete=false) before publishing.
    verification_info = receipt.get("verification")
    checks = [
        (receipt.get("artifact_kind") == "tauri-macos-public-preview", "artifact_kind"),
        (receipt.get("product_version") == expected_version, "product_version"),
        (str(receipt.get("source_commit") or "").casefold() == expected_commit, "source_commit"),
        (str(receipt.get("core_build_id") or "").casefold() == expected_core_build_id, "core_build_id"),
        (receipt.get("package_id") == MACOS_PUBLIC_PREVIEW_PACKAGE_ID, "package_id"),
        (receipt.get("platform") == "macos", "platform"),
        (receipt.get("architecture") == "arm64", "architecture"),
        (receipt.get("package_type") == "preview-dmg", "package_type"),
        (receipt.get("updater_enabled") is False, "updater_enabled"),
        (dmg_info.get("name") == dmg_path.name, "dmg.name"),
        (dmg_info.get("size_bytes") == actual_size, "dmg.size_bytes"),
        (str(dmg_info.get("sha256") or "").casefold() == actual_sha256, "dmg.sha256"),
        (
            isinstance(verification_info, dict) and verification_info.get("complete") is True,
            "verification.complete",
        ),
    ]
    failed = [name for ok, name in checks if not ok]
    if failed:
        raise UpdateMetadataError(
            "UPDATE_FEED_INVALID",
            f"macOS preview 构建收据与实际产物不一致：{', '.join(failed)}",
        )


def _verify_windows_nsis_receipt(
    installer_path: Path,
    receipt_path: Path,
    *,
    actual_size: int,
    actual_sha256: str,
    expected_version: str,
    expected_commit: str,
    expected_core_build_id: str,
) -> None:
    receipt = _load_receipt_json(receipt_path, "Windows NSIS")
    installer_info = receipt.get("installer") or receipt.get("archive")
    if not isinstance(installer_info, dict):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "Windows NSIS 收据缺少 installer/archive 字段")
    verification_info = receipt.get("verification")
    checks = [
        (receipt.get("product_version") == expected_version, "product_version"),
        (str(receipt.get("source_commit") or "").casefold() == expected_commit, "source_commit"),
        (str(receipt.get("core_build_id") or "").casefold() == expected_core_build_id, "core_build_id"),
        (receipt.get("package_id") == WINDOWS_NSIS_PREVIEW_PACKAGE_ID, "package_id"),
        (receipt.get("platform") == "windows", "platform"),
        (receipt.get("architecture") == "x86_64", "architecture"),
        (receipt.get("package_type") == "nsis", "package_type"),
        (receipt.get("updater_enabled") is False, "updater_enabled"),
        (installer_info.get("name") == installer_path.name, "installer.name"),
        (installer_info.get("size_bytes") == actual_size, "installer.size_bytes"),
        (str(installer_info.get("sha256") or "").casefold() == actual_sha256, "installer.sha256"),
        (
            isinstance(verification_info, dict) and verification_info.get("complete") is True,
            "verification.complete",
        ),
    ]
    failed = [name for ok, name in checks if not ok]
    if failed:
        raise UpdateMetadataError(
            "UPDATE_FEED_INVALID",
            f"Windows NSIS 构建收据与实际产物不一致：{', '.join(failed)}",
        )


def build_manual_update_feed(
    *,
    windows_zip: Path,
    windows_receipt: Path,
    macos_dmg: Path,
    macos_receipt: Path,
    source_archive: Path,
    source_commit: str,
    core_build_id: str,
    published_at: str,
    version: str = PRODUCT_VERSION,
    windows_nsis: Path | None = None,
    windows_nsis_receipt: Path | None = None,
    release_base_url: str | None = None,
    source_url: str | None = None,
) -> dict[str, Any]:
    """Generate and validate the unsigned dual-platform Feed from verified local assets."""

    version_text = _validate_version_for_channel(str(version or "").strip())
    release_tag = f"v{version_text}"
    normalized_commit = str(source_commit or "").strip()
    normalized_build_id = str(core_build_id or "").strip().casefold()
    if normalized_commit != normalized_commit.casefold() or not _COMMIT_PATTERN.fullmatch(normalized_commit):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "source_commit 必须是 40 位小写十六进制 SHA")
    if not SHA256_PATTERN.fullmatch(normalized_build_id):
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "core_build_id 必须是 64 位小写 SHA-256")

    windows_zip = Path(windows_zip).resolve()
    windows_receipt = Path(windows_receipt).resolve()
    macos_dmg = Path(macos_dmg).resolve()
    macos_receipt = Path(macos_receipt).resolve()
    source_archive = Path(source_archive).resolve()
    for label, path in (
        ("Windows ZIP", windows_zip),
        ("Windows receipt", windows_receipt),
        ("macOS DMG", macos_dmg),
        ("macOS receipt", macos_receipt),
        ("Source archive", source_archive),
    ):
        if not path.is_file():
            raise UpdateMetadataError("UPDATE_FEED_INVALID", f"{label} 输入文件缺失：{path}")

    for label, path in (("Windows ZIP", windows_zip), ("macOS DMG", macos_dmg)):
        if version_text not in path.name:
            raise UpdateMetadataError("UPDATE_FEED_INVALID", f"{label} 文件名与版本 {version_text} 不一致")

    win_size = windows_zip.stat().st_size
    win_sha = _sha256_file(windows_zip)
    _verify_windows_portable_receipt(
        windows_zip,
        windows_receipt,
        actual_size=win_size,
        actual_sha256=win_sha,
        expected_version=version_text,
        expected_commit=normalized_commit,
        expected_core_build_id=normalized_build_id,
    )

    mac_size = macos_dmg.stat().st_size
    mac_sha = _sha256_file(macos_dmg)
    _verify_macos_preview_receipt(
        macos_dmg,
        macos_receipt,
        actual_size=mac_size,
        actual_sha256=mac_sha,
        expected_version=version_text,
        expected_commit=normalized_commit,
        expected_core_build_id=normalized_build_id,
    )

    base_url = (release_base_url or f"{RELEASES_ROOT}/releases/download/{release_tag}").rstrip("/")

    def public_url(path: Path) -> str:
        return f"{base_url}/{quote(path.name)}"

    artifacts: dict[str, dict[str, Any]] = {
        "windows-x86_64-portable": {
            "url": public_url(windows_zip),
            "size_bytes": win_size,
            "sha256": win_sha,
            "package_id": WINDOWS_PACKAGE_ID,
            "core_build_id": normalized_build_id,
            "source_commit": normalized_commit,
            "receipt": {
                "url": public_url(windows_receipt),
                "sha256": _sha256_file(windows_receipt),
            },
        },
        "macos-arm64-preview-dmg": {
            "url": public_url(macos_dmg),
            "size_bytes": mac_size,
            "sha256": mac_sha,
            "package_id": MACOS_PUBLIC_PREVIEW_PACKAGE_ID,
            "core_build_id": normalized_build_id,
            "source_commit": normalized_commit,
            "receipt": {
                "url": public_url(macos_receipt),
                "sha256": _sha256_file(macos_receipt),
            },
        },
    }

    if windows_nsis is not None:
        nsis_path = Path(windows_nsis).resolve()
        if not nsis_path.is_file():
            raise UpdateMetadataError("UPDATE_FEED_INVALID", f"Windows NSIS 输入文件缺失：{nsis_path}")
        if version_text not in nsis_path.name:
            raise UpdateMetadataError("UPDATE_FEED_INVALID", f"Windows NSIS 文件名与版本 {version_text} 不一致")
        nsis_size = nsis_path.stat().st_size
        nsis_sha = _sha256_file(nsis_path)
        nsis_entry: dict[str, Any] = {
            "url": public_url(nsis_path),
            "size_bytes": nsis_size,
            "sha256": nsis_sha,
            "package_id": WINDOWS_NSIS_PREVIEW_PACKAGE_ID,
            "core_build_id": normalized_build_id,
            "source_commit": normalized_commit,
        }
        if windows_nsis_receipt is not None:
            nsis_receipt_path = Path(windows_nsis_receipt).resolve()
            _verify_windows_nsis_receipt(
                nsis_path,
                nsis_receipt_path,
                actual_size=nsis_size,
                actual_sha256=nsis_sha,
                expected_version=version_text,
                expected_commit=normalized_commit,
                expected_core_build_id=normalized_build_id,
            )
            nsis_entry["receipt"] = {
                "url": public_url(nsis_receipt_path),
                "sha256": _sha256_file(nsis_receipt_path),
            }
        artifacts["windows-x86_64-nsis"] = nsis_entry

    resolved_source_url = source_url.strip() if isinstance(source_url, str) and source_url.strip() else public_url(source_archive)
    feed = {
        "schema_version": MANUAL_UPDATE_FEED_SCHEMA_VERSION,
        "scope": MANUAL_UPDATE_FEED_SCOPE,
        "channel": UPDATE_CHANNEL,
        "latest_version": version_text,
        "published_at": published_at,
        "minimum_api_contract": API_CONTRACT_VERSION,
        "release_notes_url": f"{RELEASES_ROOT}/releases/tag/{release_tag}",
        "source": {
            "tag": release_tag,
            "url": resolved_source_url,
            "sha256": _sha256_file(source_archive),
            "source_commit": normalized_commit,
            "core_build_id": normalized_build_id,
        },
        "artifacts": artifacts,
    }
    return validate_manual_update_feed(feed)


def build_legacy_windows_feed_from_manual(manual_feed: dict[str, Any]) -> dict[str, Any]:
    """Derive the v1.0.0-compatible ``windows-only`` ``latest.json`` in lockstep."""

    normalized = validate_manual_update_feed(manual_feed)
    win_artifact = normalized["artifacts"].get(WINDOWS_ALPHA_ARTIFACT_KEY)
    if not isinstance(win_artifact, dict) or "receipt" not in win_artifact:
        raise UpdateMetadataError(
            "UPDATE_ARTIFACT_NOT_FOUND",
            "生成兼容旧版 latest.json 需要包含 receipt 的 windows-x86_64-portable 产物",
        )
    legacy = {
        "schema_version": WINDOWS_ALPHA_FEED_SCHEMA_VERSION,
        "scope": WINDOWS_ALPHA_FEED_SCOPE,
        "channel": normalized["channel"],
        "latest_version": normalized["latest_version"],
        "published_at": normalized["published_at"],
        "minimum_api_contract": normalized["minimum_api_contract"],
        "release_notes_url": normalized["release_notes_url"],
        "source": dict(normalized["source"]),
        "artifacts": {WINDOWS_ALPHA_ARTIFACT_KEY: dict(win_artifact)},
    }
    return validate_windows_alpha_feed(legacy)


def validate_manual_and_legacy_parity(manual_feed: object, legacy_feed: object) -> dict[str, Any]:
    """Verify ``manual.json`` and legacy ``latest.json`` match on every shared field."""

    manual = validate_manual_update_feed(manual_feed)
    legacy = validate_windows_alpha_feed(legacy_feed)
    shared_keys = ("channel", "latest_version", "published_at", "minimum_api_contract", "release_notes_url", "source")
    for key in shared_keys:
        if manual[key] != legacy[key]:
            raise UpdateMetadataError("UPDATE_FEED_INVALID", f"manual.json 与 latest.json 的 {key} 不一致")
    manual_win = manual["artifacts"].get(WINDOWS_ALPHA_ARTIFACT_KEY)
    legacy_win = legacy["artifacts"].get(WINDOWS_ALPHA_ARTIFACT_KEY)
    if manual_win != legacy_win:
        raise UpdateMetadataError("UPDATE_FEED_INVALID", "manual.json 与 latest.json 的 Windows portable 产物不一致")
    return {
        "ok": True,
        "latest_version": manual["latest_version"],
        "channel": manual["channel"],
        "core_build_id": manual["source"]["core_build_id"],
        "source_commit": manual["source"]["source_commit"],
        "artifacts": sorted(manual["artifacts"]),
    }


def generate_manual_release_feeds(
    *,
    windows_zip: Path,
    windows_receipt: Path,
    macos_dmg: Path,
    macos_receipt: Path,
    source_archive: Path,
    source_commit: str,
    core_build_id: str,
    published_at: str,
    output_dir: Path,
    version: str = PRODUCT_VERSION,
    windows_nsis: Path | None = None,
    windows_nsis_receipt: Path | None = None,
    release_base_url: str | None = None,
    source_url: str | None = None,
    write_legacy_latest: bool = True,
) -> tuple[Path, Path | None]:
    """Verify artifacts and receipts, then emit lockstep ``manual.json`` and ``latest.json``."""

    manual_feed = build_manual_update_feed(
        windows_zip=windows_zip,
        windows_receipt=windows_receipt,
        macos_dmg=macos_dmg,
        macos_receipt=macos_receipt,
        source_archive=source_archive,
        source_commit=source_commit,
        core_build_id=core_build_id,
        published_at=published_at,
        version=version,
        windows_nsis=windows_nsis,
        windows_nsis_receipt=windows_nsis_receipt,
        release_base_url=release_base_url,
        source_url=source_url,
    )
    legacy_feed: dict[str, Any] | None = None
    if write_legacy_latest:
        legacy_feed = build_legacy_windows_feed_from_manual(manual_feed)
        validate_manual_and_legacy_parity(manual_feed, legacy_feed)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    manual_path = output_dir / "manual.json"
    manual_path.write_text(json.dumps(manual_feed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    legacy_path: Path | None = None
    if legacy_feed is not None:
        legacy_path = output_dir / "latest.json"
        legacy_path.write_text(json.dumps(legacy_feed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manual_path, legacy_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify unsigned dual-platform manual.json and legacy windows-only latest.json",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate")
    generate.add_argument("--windows-zip", type=Path, required=True)
    generate.add_argument("--windows-receipt", type=Path, required=True)
    generate.add_argument("--windows-nsis", type=Path, default=None)
    generate.add_argument("--windows-nsis-receipt", type=Path, default=None)
    generate.add_argument("--macos-dmg", type=Path, required=True)
    generate.add_argument("--macos-receipt", type=Path, required=True)
    generate.add_argument("--source-archive", type=Path, required=True)
    generate.add_argument("--source-commit", required=True)
    generate.add_argument("--core-build-id", required=True)
    generate.add_argument("--published-at", required=True)
    generate.add_argument("--version", default=PRODUCT_VERSION)
    generate.add_argument("--release-base-url", default=None)
    generate.add_argument("--source-url", default=None)
    generate.add_argument("--output-dir", type=Path, required=True)
    generate.add_argument("--no-legacy", action="store_true", help="Skip emitting legacy v1.0.0 windows-only latest.json")

    verify = subparsers.add_parser("verify")
    verify.add_argument("--manual-json", type=Path, required=True)
    verify.add_argument("--legacy-json", type=Path, default=None)

    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            manual_path, legacy_path = generate_manual_release_feeds(
                windows_zip=args.windows_zip,
                windows_receipt=args.windows_receipt,
                windows_nsis=args.windows_nsis,
                windows_nsis_receipt=args.windows_nsis_receipt,
                macos_dmg=args.macos_dmg,
                macos_receipt=args.macos_receipt,
                source_archive=args.source_archive,
                source_commit=args.source_commit,
                core_build_id=args.core_build_id,
                published_at=args.published_at,
                version=args.version,
                release_base_url=args.release_base_url,
                source_url=args.source_url,
                output_dir=args.output_dir,
                write_legacy_latest=not args.no_legacy,
            )
            print(
                json.dumps(
                    {
                        "manual_json": str(manual_path),
                        "legacy_json": str(legacy_path) if legacy_path is not None else "",
                    },
                    sort_keys=True,
                )
            )
            return 0

        manual_payload = json.loads(args.manual_json.read_text(encoding="utf-8"))
        if args.legacy_json is not None:
            legacy_payload = json.loads(args.legacy_json.read_text(encoding="utf-8"))
            summary = validate_manual_and_legacy_parity(manual_payload, legacy_payload)
        else:
            normalized = validate_manual_update_feed(manual_payload)
            summary = {
                "ok": True,
                "latest_version": normalized["latest_version"],
                "channel": normalized["channel"],
                "core_build_id": normalized["source"]["core_build_id"],
                "source_commit": normalized["source"]["source_commit"],
                "artifacts": sorted(normalized["artifacts"]),
            }
        print(json.dumps(summary, sort_keys=True))
        return 0
    except (OSError, UnicodeError, json.JSONDecodeError, UpdateMetadataError) as exc:
        raise SystemExit(f"Manual update metadata error: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
