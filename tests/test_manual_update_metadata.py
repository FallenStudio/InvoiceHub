"""Tests for unsigned dual-platform manual update feeds, direct download links, and Pages staging."""

from __future__ import annotations

import hashlib
import json
import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from packaging.version import Version

from invoice_hub.api.app import create_app
from invoice_hub.release.manual_update_metadata import (
    MANUAL_UPDATE_FEED_SCOPE,
    build_legacy_windows_feed_from_manual,
    build_manual_update_feed,
    generate_manual_release_feeds,
    validate_manual_and_legacy_parity,
    validate_manual_update_feed,
)
from invoice_hub.release.manual_update_metadata import (
    main as manual_metadata_main,
)
from invoice_hub.release.update_metadata import UpdateMetadataError
from invoice_hub.services.update_service import UpdateFetchResult, UpdateService
from invoice_hub.version import (
    API_CONTRACT_VERSION,
    LEGACY_UPDATE_FEED_URL,
    MACOS_PUBLIC_PREVIEW_PACKAGE_ID,
    PRODUCT_VERSION,
    UPDATE_ALLOWED_HOSTS,
    UPDATE_FEED_URL,
    WINDOWS_NSIS_PREVIEW_PACKAGE_ID,
    WINDOWS_PACKAGE_ID,
)

ROOT = Path(__file__).resolve().parents[1]
# Direct download is offered only for a feed newer than the running product.
_CURRENT = Version(PRODUCT_VERSION)
NEXT_VERSION = f"{_CURRENT.major}.{_CURRENT.minor}.{_CURRENT.micro + 1}"
CORE_BUILD_ID = "a" * 64
SOURCE_COMMIT = "b" * 40


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _create_release_inputs(
    tmp_path: Path,
    *,
    version: str = PRODUCT_VERSION,
    include_nsis: bool = False,
) -> dict[str, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    win_zip = tmp_path / f"InvoiceHub-v{version}-windows-x64-portable.zip"
    win_bytes = f"windows-portable-{version}".encode()
    win_zip.write_bytes(win_bytes)
    win_receipt = tmp_path / f"InvoiceHub-v{version}-windows-x64-portable.build-receipt.json"
    win_receipt.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "artifact_kind": "tauri-windows-portable",
                "product_version": version,
                "source_commit": SOURCE_COMMIT,
                "core_build_id": CORE_BUILD_ID,
                "package_id": WINDOWS_PACKAGE_ID,
                "platform": "windows",
                "architecture": "x86_64",
                "package_type": "portable",
                "signature_mode": "unsigned",
                "updater_enabled": False,
                "archive": {
                    "name": win_zip.name,
                    "size_bytes": len(win_bytes),
                    "sha256": _sha256(win_bytes),
                },
                "verification": {
                    "complete": True,
                    "verifier": "invoice_hub.release.verify_tauri_windows_portable",
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    mac_dmg = tmp_path / f"InvoiceHub-v{version}-macos-arm64-preview.dmg"
    mac_bytes = f"macos-preview-dmg-{version}".encode()
    mac_dmg.write_bytes(mac_bytes)
    mac_receipt = tmp_path / f"InvoiceHub-v{version}-macos-arm64-preview.build-receipt.json"
    mac_receipt.write_text(
        json.dumps(
            {
                "schema_version": 4,
                "artifact_kind": "tauri-macos-public-preview",
                "product_version": version,
                "source_commit": SOURCE_COMMIT,
                "core_build_id": CORE_BUILD_ID,
                "package_id": MACOS_PUBLIC_PREVIEW_PACKAGE_ID,
                "platform": "macos",
                "architecture": "arm64",
                "package_type": "preview-dmg",
                "signature_mode": "public-adhoc-preview",
                "updater_enabled": False,
                "dmg": {
                    "name": mac_dmg.name,
                    "size_bytes": len(mac_bytes),
                    "sha256": _sha256(mac_bytes),
                },
                "verification": {
                    "complete": True,
                    "verifier": "scripts/dev/verify_tauri_public_preview.py",
                    "output": json.dumps(
                        {
                            "ok": True,
                            "product_version": version,
                            "dmg_sha256": _sha256(mac_bytes),
                        },
                        sort_keys=True,
                    ),
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    source_archive = tmp_path / f"InvoiceHub-v{version}-source.tar.gz"
    source_archive.write_bytes(f"source-tarball-{version}".encode())

    result = {
        "windows_zip": win_zip,
        "windows_receipt": win_receipt,
        "macos_dmg": mac_dmg,
        "macos_receipt": mac_receipt,
        "source_archive": source_archive,
    }
    if include_nsis:
        nsis_exe = tmp_path / f"InvoiceHub-v{version}-windows-x64-setup.exe"
        nsis_bytes = f"windows-nsis-{version}".encode()
        nsis_exe.write_bytes(nsis_bytes)
        nsis_receipt = tmp_path / f"InvoiceHub-v{version}-windows-x64-setup.build-receipt.json"
        nsis_receipt.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "product_version": version,
                    "source_commit": SOURCE_COMMIT,
                    "core_build_id": CORE_BUILD_ID,
                    "package_id": WINDOWS_NSIS_PREVIEW_PACKAGE_ID,
                    "platform": "windows",
                    "architecture": "x86_64",
                    "package_type": "nsis",
                    "updater_enabled": False,
                    "installer": {
                        "name": nsis_exe.name,
                        "size_bytes": len(nsis_bytes),
                        "sha256": _sha256(nsis_bytes),
                    },
                    "verification": {
                        "complete": True,
                        "verifier": "scripts/dev/verify_tauri_windows_preview.py",
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result["windows_nsis"] = nsis_exe
        result["windows_nsis_receipt"] = nsis_receipt
    return result


def _pkg(platform: str, architecture: str, package_type: str) -> dict:
    return {
        "platform": platform,
        "architecture": architecture,
        "package_type": package_type,
        "allowed_update_hosts": list(UPDATE_ALLOWED_HOSTS),
    }


def test_manual_release_feeds_generate_lockstep_pair_and_cli_verifies(tmp_path: Path) -> None:
    inputs = _create_release_inputs(tmp_path, version="1.1.0", include_nsis=True)
    out_dir = tmp_path / "updates" / "stable"

    manual_path, legacy_path = generate_manual_release_feeds(
        windows_zip=inputs["windows_zip"],
        windows_receipt=inputs["windows_receipt"],
        windows_nsis=inputs["windows_nsis"],
        windows_nsis_receipt=inputs["windows_nsis_receipt"],
        macos_dmg=inputs["macos_dmg"],
        macos_receipt=inputs["macos_receipt"],
        source_archive=inputs["source_archive"],
        source_commit=SOURCE_COMMIT,
        core_build_id=CORE_BUILD_ID,
        published_at="2026-12-26T00:00:00Z",
        version="1.1.0",
        output_dir=out_dir,
    )

    assert manual_path == out_dir / "manual.json"
    assert legacy_path == out_dir / "latest.json"
    manual_payload = json.loads(manual_path.read_text(encoding="utf-8"))
    legacy_payload = json.loads(legacy_path.read_text(encoding="utf-8"))

    assert manual_payload["scope"] == MANUAL_UPDATE_FEED_SCOPE
    assert set(manual_payload["artifacts"]) == {
        "windows-x86_64-portable",
        "windows-x86_64-nsis",
        "macos-arm64-preview-dmg",
    }
    assert legacy_payload["scope"] == "windows-only"
    assert set(legacy_payload["artifacts"]) == {"windows-x86_64-portable"}
    assert manual_payload["minimum_api_contract"] == API_CONTRACT_VERSION

    parity = validate_manual_and_legacy_parity(manual_payload, legacy_payload)
    assert parity["ok"] is True
    assert parity["latest_version"] == "1.1.0"
    assert manual_metadata_main(["verify", "--manual-json", str(manual_path), "--legacy-json", str(legacy_path)]) == 0


def test_manual_feed_rejects_receipt_tampering_sparkle_key_and_parity_drift(tmp_path: Path) -> None:
    inputs = _create_release_inputs(tmp_path, version="1.1.0")
    feed = build_manual_update_feed(
        windows_zip=inputs["windows_zip"],
        windows_receipt=inputs["windows_receipt"],
        macos_dmg=inputs["macos_dmg"],
        macos_receipt=inputs["macos_receipt"],
        source_archive=inputs["source_archive"],
        source_commit=SOURCE_COMMIT,
        core_build_id=CORE_BUILD_ID,
        published_at="2026-12-26T00:00:00Z",
        version="1.1.0",
    )

    # Sparkle key is strictly forbidden in unsigned manual feeds.
    with_sparkle = json.loads(json.dumps(feed))
    with_sparkle["artifacts"]["macos-arm64-sparkle"] = dict(feed["artifacts"]["macos-arm64-preview-dmg"])
    with pytest.raises(UpdateMetadataError, match="不支持的产物键"):
        validate_manual_update_feed(with_sparkle)

    # Missing macOS asset fails closed.
    win_only = json.loads(json.dumps(feed))
    del win_only["artifacts"]["macos-arm64-preview-dmg"]
    with pytest.raises(UpdateMetadataError, match="缺少 macOS 安装包"):
        validate_manual_update_feed(win_only)

    # Cross-platform core_build_id drift fails closed.
    drifted = json.loads(json.dumps(feed))
    drifted["artifacts"]["macos-arm64-preview-dmg"]["core_build_id"] = "c" * 64
    with pytest.raises(UpdateMetadataError, match="core build ID 不一致"):
        validate_manual_update_feed(drifted)

    # Parity drift between manual.json and latest.json fails closed.
    legacy = build_legacy_windows_feed_from_manual(feed)
    legacy["published_at"] = "2026-12-27T00:00:00Z"
    with pytest.raises(UpdateMetadataError, match="published_at 不一致"):
        validate_manual_and_legacy_parity(feed, legacy)

    # Pending or unverified receipts (verification.complete != True) must fail closed.
    for key in ("windows_receipt", "macos_receipt"):
        original_text = inputs[key].read_text(encoding="utf-8")
        incomplete = json.loads(original_text)
        incomplete["verification"]["complete"] = False
        inputs[key].write_text(json.dumps(incomplete), encoding="utf-8")
        try:
            with pytest.raises(UpdateMetadataError, match="verification\\.complete"):
                build_manual_update_feed(
                    windows_zip=inputs["windows_zip"],
                    windows_receipt=inputs["windows_receipt"],
                    macos_dmg=inputs["macos_dmg"],
                    macos_receipt=inputs["macos_receipt"],
                    source_archive=inputs["source_archive"],
                    source_commit=SOURCE_COMMIT,
                    core_build_id=CORE_BUILD_ID,
                    published_at="2026-12-26T00:00:00Z",
                    version="1.1.0",
                )
        finally:
            inputs[key].write_text(original_text, encoding="utf-8")

    # Tampered receipt bytes fail closed before writing.
    inputs["macos_dmg"].write_bytes(b"tampered-dmg-bytes")
    with pytest.raises(UpdateMetadataError, match="dmg.size_bytes"):
        build_manual_update_feed(
            windows_zip=inputs["windows_zip"],
            windows_receipt=inputs["windows_receipt"],
            macos_dmg=inputs["macos_dmg"],
            macos_receipt=inputs["macos_receipt"],
            source_archive=inputs["source_archive"],
            source_commit=SOURCE_COMMIT,
            core_build_id=CORE_BUILD_ID,
            published_at="2026-12-26T00:00:00Z",
            version="1.1.0",
        )


def test_update_service_evaluates_manual_feed_across_all_package_types(tmp_path: Path) -> None:
    inputs = _create_release_inputs(tmp_path, version=NEXT_VERSION, include_nsis=True)
    feed_with_nsis = build_manual_update_feed(
        windows_zip=inputs["windows_zip"],
        windows_receipt=inputs["windows_receipt"],
        windows_nsis=inputs["windows_nsis"],
        windows_nsis_receipt=inputs["windows_nsis_receipt"],
        macos_dmg=inputs["macos_dmg"],
        macos_receipt=inputs["macos_receipt"],
        source_archive=inputs["source_archive"],
        source_commit=SOURCE_COMMIT,
        core_build_id=CORE_BUILD_ID,
        published_at="2026-12-26T00:00:00Z",
        version=NEXT_VERSION,
    )
    feed_portable_only = build_manual_update_feed(
        windows_zip=inputs["windows_zip"],
        windows_receipt=inputs["windows_receipt"],
        macos_dmg=inputs["macos_dmg"],
        macos_receipt=inputs["macos_receipt"],
        source_archive=inputs["source_archive"],
        source_commit=SOURCE_COMMIT,
        core_build_id=CORE_BUILD_ID,
        published_at="2026-12-26T00:00:00Z",
        version=NEXT_VERSION,
    )

    def make_transport(payload: dict):
        encoded = json.dumps(payload).encode("utf-8")

        def transport(url, *_args):
            assert url == UPDATE_FEED_URL
            return UpdateFetchResult(200, encoded, '"manual-v1"', url)

        return transport

    # 1) Windows portable gets portable ZIP.
    win_portable = UpdateService(
        cache_path=tmp_path / "win-portable.json",
        package_manifest=_pkg("windows", "x86_64", "portable"),
        build_manifest={},
        transport=make_transport(feed_with_nsis),
    ).check(force=True)
    assert win_portable["status"] == "available"
    assert win_portable["artifact"]["package_id"] == WINDOWS_PACKAGE_ID

    # 2) Windows NSIS prefers NSIS installer when present, and falls back to portable ZIP when absent.
    win_nsis = UpdateService(
        cache_path=tmp_path / "win-nsis.json",
        package_manifest=_pkg("windows", "x86_64", "nsis"),
        build_manifest={},
        transport=make_transport(feed_with_nsis),
    ).check(force=True)
    assert win_nsis["status"] == "available"
    assert win_nsis["artifact"]["package_id"] == WINDOWS_NSIS_PREVIEW_PACKAGE_ID

    win_nsis_fallback = UpdateService(
        cache_path=tmp_path / "win-nsis-fallback.json",
        package_manifest=_pkg("windows", "x86_64", "nsis"),
        build_manifest={},
        transport=make_transport(feed_portable_only),
    ).check(force=True)
    assert win_nsis_fallback["status"] == "available"
    assert win_nsis_fallback["artifact"]["package_id"] == WINDOWS_PACKAGE_ID

    # 3) macOS preview-dmg gets preview DMG with no sparkle_artifact.
    mac_preview = UpdateService(
        cache_path=tmp_path / "mac-preview.json",
        package_manifest=_pkg("macos", "arm64", "preview-dmg"),
        build_manifest={},
        transport=make_transport(feed_portable_only),
    ).check(force=True)
    assert mac_preview["status"] == "available"
    assert mac_preview["artifact"]["package_id"] == MACOS_PUBLIC_PREVIEW_PACKAGE_ID
    assert mac_preview["sparkle_artifact"] is None

    # 4) Signed macOS dmg target does not downgrade to unsigned preview-dmg.
    mac_signed = UpdateService(
        cache_path=tmp_path / "mac-signed.json",
        package_manifest=_pkg("macos", "arm64", "dmg"),
        build_manifest={},
        transport=make_transport(feed_portable_only),
    ).check(force=True)
    assert mac_signed["status"] == "unsupported"

    # 5) Source checkout remains unsupported.
    source_res = UpdateService(
        cache_path=tmp_path / "source.json",
        package_manifest=_pkg("macos", "arm64", "source"),
        build_manifest={},
        transport=make_transport(feed_portable_only),
    ).check(force=True)
    assert source_res["status"] == "unsupported"
    assert source_res["latest_version"] == NEXT_VERSION


def test_about_direct_download_link_validates_release_asset_and_exposes_capability_flags(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda self, trigger="startup_sync": None,
    )
    inputs = _create_release_inputs(tmp_path, version=NEXT_VERSION)
    feed = build_manual_update_feed(
        windows_zip=inputs["windows_zip"],
        windows_receipt=inputs["windows_receipt"],
        macos_dmg=inputs["macos_dmg"],
        macos_receipt=inputs["macos_receipt"],
        source_archive=inputs["source_archive"],
        source_commit=SOURCE_COMMIT,
        core_build_id=CORE_BUILD_ID,
        published_at="2026-12-26T00:00:00Z",
        version=NEXT_VERSION,
    )

    app = create_app(tmp_path)
    state = app.state.invoice_hub
    state._update_service.package_manifest.update(
        {"platform": "macos", "architecture": "arm64", "package_type": "preview-dmg"}
    )
    state._update_service.transport = lambda url, *_args: UpdateFetchResult(
        200, json.dumps(feed).encode("utf-8"), '"etag-manual"', url
    )

    opened: list[str] = []
    monkeypatch.setattr("invoice_hub.services.about.open_external_url", opened.append)
    client = TestClient(app)

    # Before update check: direct download must fail closed (HTTP 400).
    assert client.post("/api/v1/about/links/download", json={}).status_code == 400
    initial_about = client.get("/api/v1/about").json()
    assert initial_about["update"]["can_direct_download"] is False
    assert initial_about["update"]["can_auto_install"] is False

    # After update check: can_direct_download=True, can_auto_install=False (updater disabled).
    checked = client.post("/api/v1/update/check", json={"force": True}).json()
    assert checked["ok"] is True
    assert checked["update"]["status"] == "available"
    assert checked["update"]["can_direct_download"] is True
    assert checked["update"]["can_auto_install"] is False

    res_download = client.post("/api/v1/about/links/download", json={})
    assert res_download.status_code == 200
    assert res_download.json() == {"ok": True, "link_key": "download"}
    assert opened[-1] == feed["artifacts"]["macos-arm64-preview-dmg"]["url"]

    # Reject non-release-download URLs even if cached state were tampered in memory.
    state._update_service._state["artifact"]["url"] = f"https://github.com/evil/other/releases/download/v{NEXT_VERSION}/x.dmg"
    assert client.post("/api/v1/about/links/download", json={}).status_code == 400
    state._update_service._state["artifact"]["url"] = (
        f"https://github.com/FallenStudio/InvoiceHub/releases/download/v{NEXT_VERSION}/../x.dmg"
    )
    assert client.post("/api/v1/about/links/download", json={}).status_code == 400


def test_stage_pages_site_bundles_allowlisted_website_and_verified_feeds(tmp_path: Path) -> None:
    stage_module = runpy.run_path(str(ROOT / "scripts/dev/stage_pages_site.py"))
    stage_pages_site = stage_module["stage_pages_site"]
    PagesStagingError = stage_module["PagesStagingError"]

    inputs = _create_release_inputs(tmp_path / "release", version="1.1.0")
    updates_root = tmp_path / "updates"
    generate_manual_release_feeds(
        windows_zip=inputs["windows_zip"],
        windows_receipt=inputs["windows_receipt"],
        macos_dmg=inputs["macos_dmg"],
        macos_receipt=inputs["macos_receipt"],
        source_archive=inputs["source_archive"],
        source_commit=SOURCE_COMMIT,
        core_build_id=CORE_BUILD_ID,
        published_at="2026-12-26T00:00:00Z",
        version="1.1.0",
        output_dir=updates_root / "stable",
    )

    out_site = tmp_path / "_site"
    summary = stage_pages_site(ROOT, out_site, updates_dir=updates_root)
    assert summary["ok"] is True
    assert (out_site / ".nojekyll").is_file()
    assert (out_site / "index.html").is_file()
    assert not (out_site / "README.md").exists()
    assert not (out_site / "tests").exists()
    assert (out_site / "updates/stable/manual.json").is_file()
    assert (out_site / "updates/stable/latest.json").is_file()
    assert summary["feeds"] == ["updates/stable/manual.json", "updates/stable/latest.json"]
    assert UPDATE_FEED_URL.endswith("/updates/stable/manual.json")
    assert LEGACY_UPDATE_FEED_URL.endswith("/updates/stable/latest.json")

    # Reject unexpected extra files inside updates/stable/.
    (updates_root / "stable" / "extra.txt").write_text("oops", encoding="utf-8")
    with pytest.raises(PagesStagingError, match="Unexpected file"):
        stage_pages_site(ROOT, tmp_path / "_site_bad", updates_dir=updates_root)
    (updates_root / "stable" / "extra.txt").unlink()

    # Reject cross-file parity drift before staging.
    broken_legacy = json.loads((updates_root / "stable" / "latest.json").read_text(encoding="utf-8"))
    broken_legacy["published_at"] = "2026-12-28T00:00:00Z"
    (updates_root / "stable" / "latest.json").write_text(json.dumps(broken_legacy), encoding="utf-8")
    with pytest.raises(PagesStagingError, match="published_at 不一致"):
        stage_pages_site(ROOT, tmp_path / "_site_drift", updates_dir=updates_root)

    # Reject lone manual.json without lockstep latest.json (would strand v1.0.0 Windows clients).
    lone_manual_root = tmp_path / "updates_lone_manual"
    (lone_manual_root / "stable").mkdir(parents=True)
    (lone_manual_root / "stable" / "manual.json").write_bytes((updates_root / "stable" / "manual.json").read_bytes())
    with pytest.raises(PagesStagingError, match="lockstep latest\\.json"):
        stage_pages_site(ROOT, tmp_path / "_site_lone_manual", updates_dir=lone_manual_root)

    # Lone latest.json is allowed only when paired feeds are not required, and blocked under --require-paired-feeds.
    lone_legacy_root = tmp_path / "updates_lone_legacy"
    (lone_legacy_root / "stable").mkdir(parents=True)
    valid_legacy = build_legacy_windows_feed_from_manual(
        json.loads((updates_root / "stable" / "manual.json").read_text(encoding="utf-8"))
    )
    (lone_legacy_root / "stable" / "latest.json").write_text(json.dumps(valid_legacy), encoding="utf-8")
    legacy_only = stage_pages_site(ROOT, tmp_path / "_site_lone_legacy_ok", updates_dir=lone_legacy_root)
    assert legacy_only["feeds"] == ["updates/stable/latest.json"]
    with pytest.raises(PagesStagingError, match="Paired update feeds are required"):
        stage_pages_site(
            ROOT,
            tmp_path / "_site_lone_legacy_strict",
            updates_dir=lone_legacy_root,
            require_paired_feeds=True,
        )

    # Website-only staging (before any updates/ directory exists) stays green even with require_paired_feeds=True.
    website_only = stage_pages_site(
        ROOT,
        tmp_path / "_site_website_only",
        updates_dir=tmp_path / "no_updates_yet",
        require_paired_feeds=True,
    )
    assert website_only["feeds"] == []
    assert "--require-paired-feeds" in (ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")

    # Re-staging over an already-staged Pages output directory succeeds cleanly.
    restaged = stage_pages_site(
        ROOT,
        tmp_path / "_site_website_only",
        updates_dir=tmp_path / "no_updates_yet",
        require_paired_feeds=True,
    )
    assert restaged["ok"] is True

    # JSON null / non-object feeds must fail closed instead of bypassing file-presence checks.
    for filename, raw_content in (
        ("manual.json", "null"),
        ("latest.json", "null"),
        ("manual.json", "[]"),
    ):
        null_root = tmp_path / f"updates_null_{filename}_{len(raw_content)}"
        (null_root / "stable").mkdir(parents=True)
        (null_root / "stable" / filename).write_text(raw_content, encoding="utf-8")
        with pytest.raises(PagesStagingError, match="must be a JSON object"):
            stage_pages_site(
                ROOT,
                tmp_path / f"_site_null_{filename}_{len(raw_content)}",
                updates_dir=null_root,
                require_paired_feeds=True,
            )

    # Refuse to delete or overwrite pre-existing non-empty directories with arbitrary files.
    user_dir = tmp_path / "existing_user_dir"
    user_dir.mkdir()
    keep_file = user_dir / "keep-me.txt"
    keep_file.write_text("do not delete", encoding="utf-8")
    with pytest.raises(PagesStagingError, match="Refusing to clean non-empty output_dir"):
        stage_pages_site(ROOT, user_dir, updates_dir=tmp_path / "no_updates_yet")
    assert keep_file.read_text(encoding="utf-8") == "do not delete"

    # Even if .nojekyll exists, any unexpected file inside output_dir must block deletion.
    mixed_dir = tmp_path / "mixed_staging_dir"
    mixed_dir.mkdir()
    (mixed_dir / ".nojekyll").write_text("", encoding="ascii")
    extra_user_file = mixed_dir / "notes.txt"
    extra_user_file.write_text("preserve", encoding="utf-8")
    with pytest.raises(PagesStagingError, match="unexpected file"):
        stage_pages_site(ROOT, mixed_dir, updates_dir=tmp_path / "no_updates_yet")
    assert extra_user_file.read_text(encoding="utf-8") == "preserve"

    # Refuse repo root, repo parent, protected subtrees, non-staging repo paths, and overlapping updates_dir.
    for bad_target in (ROOT, ROOT.parent, ROOT / "website", ROOT / "src" / "tmp_stage", updates_root, updates_root.parent):
        with pytest.raises(PagesStagingError):
            stage_pages_site(ROOT, bad_target, updates_dir=updates_root)
