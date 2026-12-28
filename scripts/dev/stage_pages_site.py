#!/usr/bin/env python3
"""Stage the allowlisted GitHub Pages site (`website/` + verified `updates/`)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path
from typing import Any

from invoice_hub.release.manual_update_metadata import (
    validate_manual_and_legacy_parity,
)
from invoice_hub.release.update_metadata import UpdateMetadataError
from invoice_hub.release.windows_alpha_metadata import validate_windows_alpha_feed
from invoice_hub.version import UPDATE_CHANNEL
from invoice_hub.website import WEBSITE_ASSETS, website_asset_path

ALLOWED_FEED_FILENAMES = frozenset({"manual.json", "latest.json"})
ALLOWED_IN_REPO_STAGING_ROOTS = frozenset({"_site", "dist", "runtime", "output"})


class PagesStagingError(ValueError):
    pass


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PagesStagingError(f"Update feed is not valid JSON: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise PagesStagingError(f"Update feed must be a JSON object: {path}")
    return payload


def _validate_output_dir(
    raw_output_dir: Path,
    *,
    root: Path,
    feed_root: Path,
    channel: str,
) -> Path:
    """Ensure output_dir is a dedicated staging directory before any cleanup/write.

    Refuses symlinks, filesystem/home roots, the repository root or any ancestor,
    source directories (``website/``, ``.git/``, ``updates_dir``), non-staging
    subdirectories inside the repo, and any pre-existing non-empty directory that
    contains files outside a prior staged Pages output.
    """

    raw_path = Path(raw_output_dir)
    if raw_path.is_symlink():
        raise PagesStagingError(f"Symlinked output_dir is forbidden: {raw_path}")
    output_dir = raw_path.resolve()
    home_dir = Path.home().resolve()
    website_dir = (root / "website").resolve()
    git_dir = (root / ".git").resolve()

    if output_dir == output_dir.parent or output_dir == home_dir:
        raise PagesStagingError(f"Refusing to stage into filesystem or home root: {output_dir}")
    if output_dir == root or output_dir in root.parents:
        raise PagesStagingError("output_dir must be a dedicated staging directory, not the repo root or its ancestor")
    for protected_name, protected_dir in (
        ("website", website_dir),
        (".git", git_dir),
        ("updates_dir", feed_root),
    ):
        if (
            output_dir == protected_dir
            or protected_dir in output_dir.parents
            or output_dir in protected_dir.parents
        ):
            raise PagesStagingError(f"output_dir overlaps protected {protected_name} path: {output_dir}")
    if root in output_dir.parents:
        top_part = output_dir.relative_to(root).parts[0]
        if top_part not in ALLOWED_IN_REPO_STAGING_ROOTS:
            raise PagesStagingError(
                f"In-repo output_dir must live under one of {sorted(ALLOWED_IN_REPO_STAGING_ROOTS)}: {output_dir}"
            )

    if output_dir.exists():
        if output_dir.is_symlink() or not output_dir.is_dir():
            raise PagesStagingError(f"output_dir exists and is not a plain directory: {output_dir}")
        if any(output_dir.iterdir()):
            nojekyll = output_dir / ".nojekyll"
            if nojekyll.is_symlink() or not nojekyll.is_file():
                raise PagesStagingError(
                    f"Refusing to clean non-empty output_dir that is not an existing staged Pages directory: {output_dir}"
                )
            allowed_files = {
                ".nojekyll",
                *WEBSITE_ASSETS,
                *(f"updates/{channel}/{name}" for name in ALLOWED_FEED_FILENAMES),
            }
            allowed_dirs: set[str] = set()
            for rel_file in allowed_files:
                parts = rel_file.split("/")
                for depth in range(1, len(parts)):
                    allowed_dirs.add("/".join(parts[:depth]))
            for dirpath, dirnames, filenames in os.walk(output_dir, followlinks=False):
                current = Path(dirpath)
                rel_dir = current.relative_to(output_dir).as_posix()
                if rel_dir != "." and rel_dir not in allowed_dirs:
                    raise PagesStagingError(
                        f"Refusing to clean non-empty output_dir containing unexpected directory {rel_dir!r}: {output_dir}"
                    )
                for dirname in dirnames:
                    child = current / dirname
                    if child.is_symlink():
                        raise PagesStagingError(
                            f"Refusing to clean output_dir containing symlinked directory {dirname!r}: {output_dir}"
                        )
                for filename in filenames:
                    child = current / filename
                    if child.is_symlink():
                        raise PagesStagingError(
                            f"Refusing to clean output_dir containing symlinked file {filename!r}: {output_dir}"
                        )
                    rel_file = child.relative_to(output_dir).as_posix()
                    if rel_file not in allowed_files:
                        raise PagesStagingError(
                            f"Refusing to clean non-empty output_dir containing unexpected file {rel_file!r}: {output_dir}"
                        )
    return output_dir


def stage_pages_site(
    root: Path,
    output_dir: Path,
    *,
    updates_dir: Path | None = None,
    channel: str = UPDATE_CHANNEL,
    require_paired_feeds: bool = False,
) -> dict[str, Any]:
    """Assemble a clean static directory for GitHub Pages deployment.

    Only allowlisted public ``website/`` assets and strictly validated update
    feed files under ``updates/<channel>/`` are copied.  Any malformed feed,
    cross-file parity drift between ``manual.json`` and ``latest.json``, or
    unexpected file inside ``updates/<channel>/`` fails closed before output
    is finalized.  When ``manual.json`` is present (or ``require_paired_feeds``
    is enabled and any feed exists), both ``manual.json`` and ``latest.json``
    must be present together so ``v1.0.0`` Windows clients are never stranded.
    """

    root = Path(root).resolve()
    feed_root = Path(updates_dir).resolve() if updates_dir is not None else (root / "updates")
    output_dir = _validate_output_dir(output_dir, root=root, feed_root=feed_root, channel=channel)

    # Validate website sources before touching output_dir.
    website_sources = [(name, website_asset_path(root / "website", name)) for name in WEBSITE_ASSETS]

    # Validate optional updates/<channel>/ feeds fail-closed before writing.
    staged_feeds: list[tuple[str, Path]] = []
    channel_dir = feed_root / channel
    if channel_dir.is_symlink():
        raise PagesStagingError(f"Symlinked update feed directory is forbidden: {channel_dir}")
    if channel_dir.exists():
        if not channel_dir.is_dir():
            raise PagesStagingError(f"Update feed path is not a directory: {channel_dir}")
        entries = sorted(channel_dir.iterdir(), key=lambda p: p.name)
        for entry in entries:
            if entry.is_symlink() or not entry.is_file():
                raise PagesStagingError(f"Only plain feed JSON files are allowed in {channel_dir}: {entry.name}")
            if entry.name not in ALLOWED_FEED_FILENAMES:
                raise PagesStagingError(f"Unexpected file in update feed directory: {entry.name}")
        manual_file = channel_dir / "manual.json"
        legacy_file = channel_dir / "latest.json"
        has_manual = manual_file.is_file()
        has_legacy = legacy_file.is_file()
        try:
            if has_manual and has_legacy:
                manual_payload = _read_json_object(manual_file)
                legacy_payload = _read_json_object(legacy_file)
                validate_manual_and_legacy_parity(manual_payload, legacy_payload)
                staged_feeds.extend([("manual.json", manual_file), ("latest.json", legacy_file)])
            elif has_manual:
                # Dual-platform manual.json must be a JSON object and always ship with lockstep latest.json.
                _read_json_object(manual_file)
                raise PagesStagingError(
                    "Dual-platform manual.json requires a lockstep latest.json feed in the same channel directory"
                )
            elif has_legacy:
                legacy_payload = _read_json_object(legacy_file)
                if require_paired_feeds:
                    raise PagesStagingError(
                        "Paired update feeds are required: latest.json is present without manual.json"
                    )
                validate_windows_alpha_feed(legacy_payload)
                staged_feeds.append(("latest.json", legacy_file))
        except UpdateMetadataError as exc:
            raise PagesStagingError(f"Update feed validation failed: {exc}") from exc

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / ".nojekyll").write_text("", encoding="ascii")

    for rel_name, source in website_sources:
        target = output_dir / rel_name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    staged_feed_paths: list[str] = []
    if staged_feeds:
        target_channel_dir = output_dir / "updates" / channel
        target_channel_dir.mkdir(parents=True, exist_ok=True)
        for filename, source in staged_feeds:
            shutil.copy2(source, target_channel_dir / filename)
            staged_feed_paths.append(f"updates/{channel}/{filename}")

    return {
        "ok": True,
        "output_dir": str(output_dir),
        "website_files": len(website_sources),
        "feeds": staged_feed_paths,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage InvoiceHub GitHub Pages site and verified update feeds")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--updates-dir", type=Path, default=None)
    parser.add_argument("--channel", default=UPDATE_CHANNEL)
    parser.add_argument(
        "--require-paired-feeds",
        action="store_true",
        help="Fail if updates/<channel>/ contains only one of manual.json or latest.json",
    )
    args = parser.parse_args(argv)
    try:
        summary = stage_pages_site(
            args.root,
            args.output,
            updates_dir=args.updates_dir,
            channel=args.channel,
            require_paired_feeds=args.require_paired_feeds,
        )
    except (OSError, ValueError, PagesStagingError) as exc:
        raise SystemExit(f"Pages staging failed: {exc}") from exc
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
