import json
import os

import pytest

from invoice_hub.services.agent_adapters import SKILL, AgentAdapters
from invoice_hub.services.agent_policy import AgentError
from invoice_hub.services.agent_store import private_directory, private_json


@pytest.fixture
def adapters(tmp_path):
    return AgentAdapters(tmp_path / "private", tmp_path / "core", tmp_path / "runtime", home=tmp_path / "home")


@pytest.mark.parametrize("source", ["workbuddy", "codex", "claude"])
def test_preview_backup_install_remove_preserve_other_bytes(adapters, source):
    config, skill = adapters._paths(source)
    config.parent.mkdir(parents=True)
    original = (b'# synthetic comment\nmodel = "synthetic"\n[mcp_servers.other]\ncommand="other"\n' if source == "codex"
                else b'{\n "otherSetting" : {"nested": [1, 2]},\n "mcpServers": { "other" : { "command" : "synthetic" } }\n}\n')
    config.write_bytes(original)
    mode = config.parent.stat().st_mode
    plan = adapters.preview(source, "install")
    assert config.read_bytes() == original and not skill.exists() and not adapters.root.exists()
    assert "otherSetting" not in plan["diff"] and "otherSetting" not in json.dumps(plan)
    adapters.apply(plan)
    installed = config.read_bytes()
    assert installed.replace(plan["diff"][2:].encode(), b"", 1) == original
    assert config.parent.stat().st_mode == mode
    assert skill.read_text(encoding="utf-8") == SKILL
    assert adapters.detect()[["workbuddy", "codex", "claude"].index(source)]["detected"]
    backups = list(adapters.root.glob(source + ".backup.*"))
    assert any(path.read_bytes() == original for path in backups)
    if os.name != "nt":
        assert all(path.stat().st_mode & 0o777 == 0o600 for path in backups)
    adapters.apply(adapters.preview(source, "remove"))
    assert config.read_bytes() == original and not skill.exists()


@pytest.mark.parametrize("source", ["workbuddy", "codex", "claude"])
def test_created_config_and_existing_skill_ownership(adapters, source):
    config, skill = adapters._paths(source)
    skill.parent.mkdir(parents=True)
    skill.write_text(SKILL, encoding="utf-8", newline="\n")
    adapters.apply(adapters.preview(source, "install"))
    adapters.apply(adapters.preview(source, "remove"))
    assert not config.exists() and skill.read_text(encoding="utf-8") == SKILL


def test_cas_conflicts_invalid_originals_and_exact_removal(adapters):
    config, _ = adapters._paths("workbuddy")
    config.parent.mkdir(parents=True)
    config.write_bytes(b'{"mcpServers": {}}')
    plan = adapters.preview("workbuddy", "install", False)
    config.write_bytes(b'{"changed": true}')
    with pytest.raises(AgentError, match="STALE_REVISION"):
        adapters.apply(plan)
    assert config.read_bytes() == b'{"changed": true}'
    for bad in (b"{broken", b'{"mcpServers":{},"mcpServers":{}}', b'{"mcpServers": {"invoicehub": {}}}'):
        config.write_bytes(bad)
        with pytest.raises(AgentError):
            adapters.preview("workbuddy", "install")
        assert config.read_bytes() == bad
    config.write_bytes(b"{}")
    adapters.apply(adapters.preview("workbuddy", "install"))
    changed = config.read_bytes().replace(b'"mcp"', b'"changed"')
    config.write_bytes(changed)
    with pytest.raises(AgentError, match="ADAPTER_ENTRY_CONFLICT"):
        adapters.preview("workbuddy", "remove")
    assert config.read_bytes() == changed


def test_symlink_corrupt_manifest_and_skill_conflicts_are_never_overwritten(adapters, tmp_path):
    config, skill = adapters._paths("workbuddy")
    config.parent.mkdir(parents=True)
    foreign = tmp_path / "foreign.json"
    foreign.write_bytes(b'{"preserve": true}')
    try:
        config.symlink_to(foreign)
    except OSError:
        pytest.skip("symlink privilege unavailable")
    with pytest.raises(AgentError, match="UNSAFE_AGENT_PATH"):
        adapters.preview("workbuddy", "install")
    assert foreign.read_bytes() == b'{"preserve": true}'
    config.unlink()
    skill.parent.mkdir(parents=True)
    skill.write_text("user owned instruction", encoding="utf-8")
    with pytest.raises(AgentError, match="ADAPTER_ENTRY_CONFLICT"):
        adapters.preview("workbuddy", "install")
    private_directory(adapters.root)
    manifest = adapters.root / "workbuddy.adapter.json"
    manifest.write_bytes(b"{broken")
    manifest.chmod(0o600)
    with pytest.raises(AgentError):
        adapters.preview("workbuddy", "install", False)
    assert manifest.read_bytes() == b"{broken"


def test_partial_write_rolls_back_and_crash_intent_blocks_new_edits(adapters, monkeypatch):
    from invoice_hub.services import agent_adapters as module
    config, skill = adapters._paths("codex")
    config.parent.mkdir(parents=True)
    original = b'model = "synthetic"\n'
    config.write_bytes(original)
    write = module._atomic
    def fail_skill(path, content):
        if path == skill:
            raise OSError("synthetic write failure")
        return write(path, content)
    monkeypatch.setattr(module, "_atomic", fail_skill)
    with pytest.raises(AgentError, match="ADAPTER_WRITE_FAILED"):
        adapters.apply(adapters.preview("codex", "install"))
    assert config.read_bytes() == original and not skill.exists()
    assert adapters.detect()[1]["state"] == "rolled_back"
    journal = adapters.root / "codex.transaction.json"
    private_json(journal, {"status": "pending"})
    with pytest.raises(AgentError, match="ADAPTER_RECOVERY_REQUIRED"):
        adapters.preview("codex", "install")
    assert config.read_bytes() == original


def test_whitespace_only_configuration_round_trip(adapters):
    config, _ = adapters._paths("workbuddy")
    config.parent.mkdir(parents=True)
    original = b" \n\t"
    config.write_bytes(original)
    adapters.apply(adapters.preview("workbuddy", "install", False))
    adapters.apply(adapters.preview("workbuddy", "remove", False))
    assert config.read_bytes() == original


def test_remove_keeps_later_unrelated_server_bytes(adapters):
    config, _ = adapters._paths("workbuddy")
    adapters.apply(adapters.preview("workbuddy", "install", False))
    text = config.read_text(encoding="utf-8")
    text = text.replace('"mcpServers": {', '"mcpServers": { "later" : {"command":"synthetic"}, ')
    config.write_text(text, encoding="utf-8")
    adapters.apply(adapters.preview("workbuddy", "remove", False))
    assert '"later" : {"command":"synthetic"}' in config.read_text(encoding="utf-8")
    assert json.loads(config.read_text(encoding="utf-8"))["mcpServers"] == {"later": {"command": "synthetic"}}


@pytest.mark.parametrize("source", ["workbuddy", "codex", "claude"])
def test_managed_refresh_is_atomic_and_preserves_other_clients(adapters, source, tmp_path):
    config, skill = adapters._paths(source)
    config.parent.mkdir(parents=True)
    original = (b'# keep\n[mcp_servers.other]\ncommand="other"\n' if source == "codex"
                else b'{"mcpServers": {"other": {"command": "other"}}}')
    config.write_bytes(original)

    def binding():
        return next(item["binding"] for item in adapters.detect() if item["source"] == source)

    assert binding() == "missing"
    adapters.apply(adapters.preview(source, "install", False))
    assert binding() == "current"
    adapters.core = tmp_path / "next-core"
    assert binding() == "outdated"
    before = config.read_bytes()
    plan = adapters.preview(source, "refresh")
    assert config.read_bytes() == before and "other" not in plan["diff"]
    config.write_bytes(before + b" ")
    with pytest.raises(AgentError, match="STALE_REVISION"):
        adapters.apply(plan)
    config.write_bytes(before)
    adapters.apply(plan)
    assert "next-core" in config.read_text(encoding="utf-8") and binding() == "current"
    assert not skill.exists()
    installed = config.read_bytes()
    config.write_bytes(installed.replace(b"next-core", b"custom"))
    assert binding() == "conflict"
    with pytest.raises(AgentError, match="ADAPTER_ENTRY_CONFLICT"):
        adapters.preview(source, "refresh")
    config.write_bytes(installed)
    adapters.apply(adapters.preview(source, "remove"))
    assert config.read_bytes() == original and binding() == "missing"


def test_refresh_skill_only_if_owned_and_unchanged(adapters, monkeypatch):
    from invoice_hub.services import agent_adapters as module
    adapters.apply(adapters.preview("codex", "install"))
    _, skill = adapters._paths("codex")
    monkeypatch.setattr(module, "SKILL", SKILL + "new release")
    assert adapters.detect()[1]["binding"] == "outdated"
    adapters.apply(adapters.preview("codex", "refresh"))
    assert skill.read_text(encoding="utf-8") == module.SKILL
    skill.write_text("user edit", encoding="utf-8")
    with pytest.raises(AgentError, match="ADAPTER_ENTRY_CONFLICT"):
        adapters.preview("codex", "refresh")
    assert skill.read_text(encoding="utf-8") == "user edit"


def test_skill_upgrade_preserves_legacy_v1_and_v2_compatibility_while_protecting_user_edits(adapters, monkeypatch):
    from invoice_hub.services import agent_adapters as module
    from invoice_hub.services.agent_adapters import (
        _LEGACY_SKILL,
        _PRESET_SKILL,
        OFFICIAL_SKILL_HASHES,
    )

    assert len(OFFICIAL_SKILL_HASHES) == 3
    assert 'category="181"' in SKILL and "invoicehub.get_tax_calendar" in SKILL and "严禁口算税额" in SKILL

    # 1. Legacy v1 install (without skill_hash in manifest) -> outdated -> clean refresh to v3.
    with monkeypatch.context() as old:
        old.setattr(module, "SKILL", _LEGACY_SKILL)
        adapters.apply(adapters.preview("workbuddy", "install"))
    manifest = adapters.root / "workbuddy.adapter.json"
    owned = json.loads(manifest.read_bytes())
    del owned["skill_hash"]
    private_json(manifest, owned)
    _, wb_skill = adapters._paths("workbuddy")
    assert adapters.detect()[0]["binding"] == "outdated"
    adapters.apply(adapters.preview("workbuddy", "refresh"))
    assert wb_skill.read_text(encoding="utf-8") == SKILL and adapters.detect()[0]["binding"] == "current"
    with pytest.raises(AgentError, match="ADAPTER_ALREADY_CURRENT"):
        adapters.preview("workbuddy", "refresh")

    # 2. v2 preset-skill install (with skill_hash in manifest) -> outdated -> refresh or remove cleanly,
    #    while any user edit fails closed with 409 ADAPTER_ENTRY_CONFLICT.
    with monkeypatch.context() as prev:
        prev.setattr(module, "SKILL", _PRESET_SKILL)
        adapters.apply(adapters.preview("claude", "install"))
    _, claude_skill = adapters._paths("claude")
    assert adapters.detect()[2]["binding"] == "outdated"
    claude_skill.write_text(_PRESET_SKILL + "\n# user local tweak\n", encoding="utf-8", newline="\n")
    assert adapters.detect()[2]["binding"] == "conflict"
    for op in ("refresh", "remove"):
        with pytest.raises(AgentError, match="ADAPTER_ENTRY_CONFLICT"):
            adapters.preview("claude", op)
    claude_skill.write_text(_PRESET_SKILL, encoding="utf-8", newline="\n")
    assert adapters.detect()[2]["binding"] == "outdated"
    adapters.apply(adapters.preview("claude", "refresh"))
    assert claude_skill.read_text(encoding="utf-8") == SKILL and adapters.detect()[2]["binding"] == "current"
    adapters.apply(adapters.preview("claude", "remove"))
    assert not claude_skill.exists()
