import json
from pathlib import Path

import pytest

from invoice_hub.release.settings_migration import (
    SettingsMigrationError,
    import_settings,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_import_settings_copies_only_the_allowlist_and_preserves_backups(tmp_path: Path) -> None:
    old_root = tmp_path / "old"
    new_root = tmp_path / "new"
    _write_json(
        old_root / "config" / "app.local.json",
        {
            "host": "127.0.0.1",
            "port": 9876,
            "watch_dir": "D:/synthetic-invoices",
            "runtime_dir": "./old-state",
            "recent_watch_dirs": ["D:/synthetic-invoices"],
            "private_extension": "must-not-cross-package-boundary",
        },
    )
    _write_json(
        old_root / "old-state" / "local_state" / "preferences.json",
        {
            "startup_surface": "desktop",
            "auto_check_updates": False,
            "allow_print_popups": False,
            "cost_row_limit": 100,
            "private_extension": "must-not-cross-package-boundary",
        },
    )
    _write_json(
        new_root / "config" / "app.local.json",
        {"runtime_dir": "./new-state", "new_package_only": True},
    )
    _write_json(
        new_root / "new-state" / "local_state" / "preferences.json",
        {"long_path_display": "marquee", "new_package_only": True},
    )
    (old_root / "old-state" / "server.pid").write_text("1234", encoding="ascii")
    (old_root / "invoice.pdf").write_bytes(b"synthetic")

    result = import_settings(old_root, new_root)

    config = json.loads((new_root / "config" / "app.local.json").read_text(encoding="utf-8"))
    assert config == {
        "host": "127.0.0.1",
        "new_package_only": True,
        "port": 9876,
        "recent_watch_dirs": ["D:/synthetic-invoices"],
        "runtime_dir": "./new-state",
        "watch_dir": "D:/synthetic-invoices",
    }
    preferences = json.loads(
        (new_root / "new-state" / "local_state" / "preferences.json").read_text(encoding="utf-8")
    )
    assert preferences == {
        "auto_check_updates": False,
        "allow_print_popups": False,
        "cost_row_limit": 100,
        "long_path_display": "marquee",
        "new_package_only": True,
        "startup_surface": "desktop",
    }
    assert Path(result["config_backup"]).is_file()
    assert Path(result["preferences_backup"]).is_file()
    assert not (new_root / "new-state" / "server.pid").exists()
    assert not (new_root / "invoice.pdf").exists()
    assert "private_extension" not in result["config_keys"]
    assert "private_extension" not in result["preference_keys"]


def test_import_settings_preserves_existing_browser_startup_surface(tmp_path: Path) -> None:
    old_root = tmp_path / "old"
    new_root = tmp_path / "new"
    _write_json(
        old_root / "config" / "app.local.json",
        {"runtime_dir": "./old-state"},
    )
    _write_json(
        old_root / "old-state" / "local_state" / "preferences.json",
        {"startup_surface": "browser"},
    )
    _write_json(
        new_root / "config" / "app.local.json",
        {"runtime_dir": "./new-state"},
    )

    result = import_settings(old_root, new_root)

    preferences = json.loads(
        (new_root / "new-state" / "local_state" / "preferences.json").read_text(encoding="utf-8")
    )
    assert preferences == {"startup_surface": "browser"}
    assert result["preference_keys"] == ["startup_surface"]


def test_import_settings_rejects_same_root_and_missing_config(tmp_path: Path) -> None:
    with pytest.raises(SettingsMigrationError, match="must be different"):
        import_settings(tmp_path, tmp_path)
    with pytest.raises(SettingsMigrationError, match="missing"):
        import_settings(tmp_path / "missing", tmp_path / "new")

@pytest.mark.parametrize("bad_side", ["old", "new"])
def test_bad_preferences_never_publish_half_an_import(tmp_path, bad_side):
    for side in ("old", "new"):
        _write_json(tmp_path / side / "config/app.local.json", {"watch_dir": "./" + side})
        _write_json(tmp_path / side / "runtime/local_state/preferences.json", {})
    (tmp_path / bad_side / "runtime/local_state/preferences.json").write_text("{", encoding="utf-8")
    before = _snapshot(tmp_path)
    with pytest.raises(SettingsMigrationError, match="cannot read"):
        import_settings(tmp_path / "old", tmp_path / "new")
    assert _snapshot(tmp_path) == before


def _snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("prior_config", [False, True])
def test_interrupted_second_replace_restores_config(tmp_path, monkeypatch, prior_config):
    old, new = tmp_path / "old", tmp_path / "new"
    config = new / "config/app.local.json"
    prefs = new / "runtime/local_state/preferences.json"
    _write_json(old / "config/app.local.json", {"port": 8766})
    _write_json(old / "runtime/local_state/preferences.json", {"cost_row_limit": 100})
    if prior_config:
        _write_json(config, {"port": 9999})
    _write_json(prefs, {"cost_row_limit": 50})
    original = _snapshot(tmp_path)
    replace = Path.replace

    def occupied(self, path):
        if path == prefs:
            assert json.loads(config.read_bytes()) == {"port": 8766}
            raise PermissionError("synthetic open file")
        return replace(self, path)

    monkeypatch.setattr(Path, "replace", occupied)
    with pytest.raises(SettingsMigrationError, match="rolled back"):
        import_settings(old, new)
    assert {k: v for k, v in _snapshot(tmp_path).items() if k.suffix != ".bak"} == original


def test_package_import_roundtrip_and_relative_paths(tmp_path):
    from invoice_hub.release.build_core import packaged_default_config
    from invoice_hub.targets.paths import load_config, target_profile_for

    old, new = tmp_path / "旧 目录", tmp_path / "新 目录"
    _write_json(old / "config/app.local.json", {"watch_dir": "./合成 发票", "port": 8766})
    _write_json(new / "config/app.local.json", packaged_default_config())
    source = load_config(old)
    _write_json(source.runtime_dir / "local_state/preferences.json", {"startup_surface": "browser"})
    _write_json(source.runtime_dir / "local_state/companies.json", {"revision": 1})
    _write_json(Path(target_profile_for(source).state_dir) / "manual_overrides.json", {"items": {}})
    source.watch_dir.mkdir()
    (source.watch_dir / "test.xml").write_text("<synthetic/>", encoding="utf-8")
    before = _snapshot(old)
    result = import_settings(old, new)
    target = load_config(new)
    assert target.runtime_dir == new / "运行状态"
    assert target.watch_dir == new / "合成 发票" and not target.watch_dir.exists()
    assert Path(result["preferences_path"]) == target.runtime_dir / "local_state/preferences.json"
    assert json.loads(Path(result["preferences_path"]).read_bytes()) == {"startup_surface": "browser"}
    assert len(_snapshot(target.runtime_dir)) == 1
    assert load_config(old) == source and _snapshot(old) == before


def test_shared_runtime_and_nested_packages_rejected_before_writing(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    for root in (old, new):
        _write_json(root / "config/app.local.json", {"runtime_dir": str(tmp_path / "shared")})
    before = _snapshot(tmp_path)
    with pytest.raises(SettingsMigrationError, match="separate"):
        import_settings(old, new)
    with pytest.raises(SettingsMigrationError, match="disjoint"):
        import_settings(old, old / "nested")
    assert _snapshot(tmp_path) == before


def test_settings_import_refuses_linked_destination(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    _write_json(old / "config/app.local.json", {"port": 8766})
    new.mkdir()
    try:
        (new / "config").symlink_to(old / "config", target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")
    before = _snapshot(old)
    with pytest.raises(SettingsMigrationError, match="linked"):
        import_settings(old, new)
    assert _snapshot(old) == before
