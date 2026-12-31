from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

CONFIG_KEYS = {
    "host",
    "port",
    "watch_dir",
    "outbound_invoice_dir",
    "bookkeeping_root",
    "reference_markup_rate",
    "recent_watch_dirs",
    "recent_outbound_invoice_dirs",
}
PREFERENCE_KEYS = {
    "cost_row_limit",
    "long_path_display",
    "document_export_existing_strategy",
    "system_shutdown_behavior",
    "ocr_candidate_dir",
    "startup_surface",
    "auto_check_updates",
    "allow_print_popups",
}


class SettingsMigrationError(ValueError):
    pass


def _read_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SettingsMigrationError(f"cannot read JSON object {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SettingsMigrationError(f"settings file must contain a JSON object: {path}")
    return payload


def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with path.open("rb") as source, NamedTemporaryFile(
        prefix=f"{path.name}.before-import-{stamp}-", suffix=".bak", dir=path.parent, delete=False
    ) as target:
        candidate = Path(target.name)
        try:
            shutil.copyfileobj(source, target)
            target.flush()
        except OSError:
            target.close()
            candidate.unlink(missing_ok=True)
            raise
    return candidate


def _runtime(root: Path, config: dict[str, Any]) -> Path:
    # Explicit packaged defaults can use 运行状态. An absent key follows
    # load_config and the Windows launcher, which both fall back to runtime.
    raw = str(config.get("runtime_dir") or "").strip() or "./runtime"
    return (root / raw).resolve()


def _check_file(path: Path) -> None:
    if path.is_symlink() or path.parent.is_symlink() or path.parent.is_junction():
        raise SettingsMigrationError(f"linked settings path: {path}")
    if path.exists() and not path.is_file():
        raise SettingsMigrationError(f"settings path is not a file: {path}")


def _publish(updates: dict[Path, dict[str, Any]]) -> dict[Path, Path | None]:
    # Validate both inputs and stage both outputs before replacing anything.
    # Preferences and config may live on different volumes, so each rename
    # needs a local temp file. This is recovery on I/O error, not crash atomicity.
    staged: dict[Path, Path] = {}
    backups: dict[Path, Path | None] = {}
    published: list[Path] = []
    try:
        for path, payload in updates.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                staged[path] = Path(tmp.name)
                text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
                tmp.write((text + "\n").encode("utf-8"))
            backups[path] = _backup(path)
        for path, candidate in staged.items():
            candidate.replace(path)
            published.append(path)
    except OSError as exc:
        for path in reversed(published):
            backup = backups[path]
            try:
                if backup is None:
                    path.unlink()
                else:
                    backup.replace(path)
            except OSError as recovery:
                raise SettingsMigrationError(
                    f"settings import interrupted; inspect {path} and backup {backup} before retry"
                ) from recovery
        raise SettingsMigrationError("settings import failed; changes rolled back") from exc
    finally:
        for candidate in staged.values():
            candidate.unlink(missing_ok=True)
    return backups


def import_settings(old_root: Path, new_root: Path) -> dict[str, Any]:
    old_root = Path(old_root).resolve()
    new_root = Path(new_root).resolve()
    if old_root.is_relative_to(new_root) or new_root.is_relative_to(old_root):
        raise SettingsMigrationError("old and new package roots must be different and disjoint")
    source_config = old_root / "config" / "app.local.json"
    target_config = new_root / "config" / "app.local.json"
    _check_file(source_config)
    _check_file(target_config)
    if not source_config.is_file():
        raise SettingsMigrationError(f"old local config is missing: {source_config}")
    source = _read_object(source_config)
    target = _read_object(target_config) if target_config.is_file() else {}
    imported_config = {key: source[key] for key in sorted(CONFIG_KEYS) if key in source}
    merged_config = {**target, **imported_config}
    old_runtime = _runtime(old_root, source)
    new_runtime = _runtime(new_root, merged_config)
    if (old_runtime.is_relative_to(new_runtime) or new_runtime.is_relative_to(old_runtime)
            or new_runtime.is_relative_to(old_root) or old_runtime.is_relative_to(new_root)):
        raise SettingsMigrationError("the old and new runtime directories must be separate")
    source_preferences = old_runtime / "local_state" / "preferences.json"
    target_preferences = new_runtime / "local_state" / "preferences.json"
    imported_preferences: dict[str, Any] = {}
    updates = {target_config: merged_config}
    _check_file(source_preferences)
    if source_preferences.is_file():
        _check_file(target_preferences)
        source_pref_payload = _read_object(source_preferences)
        target_pref_payload = _read_object(target_preferences) if target_preferences.is_file() else {}
        imported_preferences = {
            key: source_pref_payload[key]
            for key in sorted(PREFERENCE_KEYS)
            if key in source_pref_payload
        }
        updates[target_preferences] = {**target_pref_payload, **imported_preferences}

    backups = _publish(updates)
    config_backup = backups[target_config]
    preference_backup = backups.get(target_preferences)
    return {
        "ok": True,
        "old_root": str(old_root),
        "new_root": str(new_root),
        "config_path": str(target_config),
        "config_keys": sorted(imported_config),
        "config_backup": str(config_backup) if config_backup else "",
        "preferences_path": str(target_preferences),
        "preference_keys": sorted(imported_preferences),
        "preferences_backup": str(preference_backup) if preference_backup else "",
        "excluded": ["logs", "pid", "sqlite", "cache", "source invoices", "cost outputs", "skins"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import safe settings from an older InvoiceHub portable directory")
    parser.add_argument("--old-root", type=Path, required=True)
    parser.add_argument("--new-root", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(import_settings(args.old_root, args.new_root), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
