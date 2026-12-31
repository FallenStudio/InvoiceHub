#!/usr/bin/env python3
"""Synchronize Tauri-facing product identity from version.py."""

from __future__ import annotations

import argparse
import json
import re
import runpy
import tomllib
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
SEMVER_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
CARGO_VERSION_PATTERN = re.compile(
    r"(?ms)(^\[package\][^\[]*?^version\s*=\s*)\"[^\"]*\""
)


class VersionSyncError(ValueError):
    pass


def _required_text(source: dict[str, Any], name: str) -> str:
    value = source.get(name)
    if not isinstance(value, str) or not value.strip():
        raise VersionSyncError(f"version.py {name} must be a non-empty string")
    return value.strip()


def load_identity(root: Path) -> dict[str, str]:
    source = root / "src" / "invoice_hub" / "version.py"
    if not source.is_file() or source.resolve() != source:
        raise VersionSyncError(f"version source is missing: {source}")
    namespace = runpy.run_path(str(source))
    product_version = _required_text(namespace, "PRODUCT_VERSION")
    if not SEMVER_PATTERN.fullmatch(product_version):
        raise VersionSyncError(f"PRODUCT_VERSION is not valid Tauri semver: {product_version}")
    if "-" not in product_version and namespace.get("PYTHON_PACKAGE_VERSION") != product_version:
        raise VersionSyncError("version.py stable Python package version differs from PRODUCT_VERSION")
    return {
        "product_name": _required_text(namespace, "PRODUCT_NAME"),
        "product_version": product_version,
        "bundle_identifier": _required_text(namespace, "TAURI_BUNDLE_IDENTIFIER"),
    }


def _read_json(path: Path) -> dict[str, Any]:
    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise VersionSyncError(f"duplicate JSON key in {path}")
        return result

    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise VersionSyncError(f"invalid JSON at {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise VersionSyncError(f"JSON object required at {path}")
    return value


def _replace_cargo_version(text: str, version: str, path: Path) -> str:
    # Reject duplicate keys/tables before the targeted edit can mask a corrupt manifest.
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise VersionSyncError(f"invalid Cargo manifest at {path}: {exc}") from exc
    updated, count = CARGO_VERSION_PATTERN.subn(rf'\g<1>"{version}"', text, count=1)
    if count != 1:
        raise VersionSyncError(f"expected one [package] version field in {path}")
    return updated


# Standalone verifiers cannot import an untrusted package being verified. Match
# only their release pins, never dependency versions, fixtures or old release notes.
VERSION_PINS = {
    "src-tauri/Cargo.lock": ('[[package]]\nname = "invoicehub-desktop"\nversion = "@"',),
    "scripts/dev/build_windows_portable.ps1": ('[string]$Version = "@",',),
    "scripts/dev/verify_release_source.ps1": ('[string]$Version = "@",',),
    "scripts/dev/tauri_windows_public_preview.ps1": ('$config.product_version -ne "@"',),
    "scripts/dev/verify_tauri_alpha.py": ('PRODUCT_VERSION = "@"',),
    "scripts/dev/verify_tauri_public_preview.py": ('PRODUCT_VERSION = "@"',),
    "scripts/dev/tauri_public_preview_smoke.py": ('PRODUCT_VERSION = "@"',),
    "macos/InvoiceHubMac/script/build_release.sh": ('VERSION="@"',),
    "macos/InvoiceHubMac/script/verify_macos_release.sh": ('CFBundleShortVersionString\' "$plist")" == "@"',),
    "THIRD_PARTY_NOTICES.md": ("InvoiceHub `@` is distributed", "Formal `@`\ndesktop packages"),
    ".github/workflows/windows-public-preview.yml": (
        "inputs.tag }}' -ne 'v@'",
        "throw 'Only v@ is accepted.'",
        "bundle/nsis/InvoiceHub_@_x64-setup.exe",
        "output-artifact-path: dist/InvoiceHub-v@-windows-x64-setup.exe",
        "name: InvoiceHub-v@-windows-x64-setup",
        "\n            dist/InvoiceHub-v@-windows-x64-setup.exe\n",
        "\n            dist/InvoiceHub-v@-windows-x64-setup.exe.sha256\n",
        "\n            dist/InvoiceHub-v@-windows-x64-setup.build-receipt.json\n",
    ),
}


def _sync_pins(path: Path, templates: tuple[str, ...], version: str) -> str:
    text = path.read_text(encoding="utf-8")
    for template in templates:
        before, after = template.split("@")
        boundary = r"(?<![A-Za-z0-9_])" if before[0].isalpha() else ""
        marker = boundary + re.escape(before) + r"(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)" + re.escape(after)
        matches = list(re.finditer(marker, text))
        if len(matches) != 1:
            raise VersionSyncError(f"expected one release pin in {path}: {template!r}")
        start, end = matches[0].span(1)
        text = text[:start] + version + text[end:]
    return text


def _sync_json(path: Path, expected: dict[str, str]) -> str:
    payload = _read_json(path)
    text = path.read_text(encoding="utf-8")
    for key, value in expected.items():
        # Only replace the top-level value. Re-serializing the whole object
        # would reformat unrelated inline arrays in the Windows overlay.
        old = payload.get(key)
        if not isinstance(old, str):
            raise VersionSyncError(f"missing or invalid {key} in {path}")
        marker = rf'("{re.escape(key)}"\s*:\s*){re.escape(json.dumps(old, ensure_ascii=False))}'
        text, count = re.subn(marker, lambda m, v=value: m[1] + json.dumps(v, ensure_ascii=False), text)
        if count != 1:
            raise VersionSyncError(f"expected one {key} in {path}")
    if json.loads(text) != {**payload, **expected}:
        raise VersionSyncError(f"unexpected identity changes in {path}")
    return text


def synchronize(root: Path, *, write: bool) -> dict[str, str]:
    root = root.resolve()
    identity = load_identity(root)
    version = identity["product_version"]
    targets = {
        "package.json": {"version": version},
        "docs/release/WINDOWS_REPACKAGE_CONFIG.json": {
            "product_version": version,
            "artifact_name": f"InvoiceHub-v{version}-windows-x64-portable.zip",
            "build_receipt": f"dist/InvoiceHub-v{version}-windows-x64-portable.build-receipt.json",
            "evidence_root": f"dist/evidence/windows-v{version}",
        },
        "docs/release/WINDOWS_PUBLIC_PREVIEW_CONFIG.json": {
            "product_version": version,
            "artifact_name": f"InvoiceHub-v{version}-windows-x64-setup.exe",
            "sha256_name": f"InvoiceHub-v{version}-windows-x64-setup.exe.sha256",
            "receipt_name": f"InvoiceHub-v{version}-windows-x64-setup.build-receipt.json",
        },
    }
    for suffix in ("", ".alpha", ".public-preview", ".windows-preview", ".windows"):
        targets[f"src-tauri/tauri{suffix}.conf.json"] = {
            "productName": identity["product_name"],
            "version": version,
            "identifier": identity["bundle_identifier"],
        }

    # Preflight all inputs before changing any file. A missing verifier must not
    # leave the package at a newer version than the scripts used to validate it.
    cargo = root / "src-tauri/Cargo.toml"
    for name in (*targets, *VERSION_PINS, "src-tauri/Cargo.toml"):
        path = root / name
        if not path.is_file() or path.resolve() != path:
            raise VersionSyncError(f"missing or linked derived identity target: {name}")
    planned = {root / name: _sync_json(root / name, fields) for name, fields in targets.items()}
    planned[cargo] = _replace_cargo_version(cargo.read_text(encoding="utf-8"), version, cargo)
    for name, templates in VERSION_PINS.items():
        planned[root / name] = _sync_pins(root / name, templates, version)

    changes = {path: body for path, body in planned.items() if path.read_text(encoding="utf-8") != body}
    if changes and not write:
        names = ", ".join(str(path.relative_to(root)) for path in changes)
        raise VersionSyncError(f"derived identity drift in {names}")
    for path, body in changes.items():
        # Preserve the checkout's CRLF in PowerShell and LF in Git archives.
        newline = "\r\n" if b"\r\n" in path.read_bytes() else "\n"
        path.write_bytes(body.replace("\n", newline).encode("utf-8"))
    return identity


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synchronize InvoiceHub Tauri product identity.")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="fail if a derived target drifts")
    mode.add_argument("--write", action="store_true", help="write derived product identity")
    args = parser.parse_args(argv)
    try:
        identity = synchronize(args.root, write=bool(args.write))
    except (VersionSyncError, OSError, UnicodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"ok": True, **identity}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
