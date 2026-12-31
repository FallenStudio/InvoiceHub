"""Client-facing presets exercise installed entries against a live, isolated gateway."""
import io
import json
import subprocess
import tomllib
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from invoice_hub.mcp.presets import CONSISTENCY, COSTS, HEALTH, INVOICES, PRESETS
from invoice_hub.mcp.protocol import serve
from invoice_hub.mcp.tools import catalogue
from invoice_hub.projections.summary import SUMMARY_HEADERS
from invoice_hub.services.agent_adapters import _LEGACY_SKILL, SKILL, AgentAdapters
from invoice_hub.services.agent_policy import AgentError
from invoice_hub.storage.files import write_csv_rows
from test_agent_gateway import hub as hub
from test_agent_gateway import pair, rules
from test_mcp_stdio import initialize, messages


def seed(state):
    projection = state.invoices.invoice_summary_csv()
    rows = []
    for index, (month, number, amount) in enumerate([("10", "A", "113.00"), ("10", "A", "113.00"),
                                                    ("10", "B", ""), ("11", "C", "5.00")]):
        rows.append({"文件名": f"private-{index}.pdf", "发票号码": number, "销售方": "不可返回的名称",
                     "开票金额": amount, "开票时间": f"2026-{month}-01"})
    write_csv_rows(projection, SUMMARY_HEADERS, rows)
    return projection


@pytest.mark.parametrize("source", ["workbuddy", "codex", "claude"])
def test_installed_presets_repeat_without_directory_identifiers(hub, tmp_path, source):
    g, _, state = hub
    pair(g, level="summary_only", source=source)
    projection = seed(state)
    before = projection.read_bytes()
    adapters = AgentAdapters(g.store.root / "adapters", Path(__file__).resolve().parents[1],
                             state.layout.runtime_dir, home=tmp_path / "home")
    config, skill = adapters._paths(source)
    config.parent.mkdir(parents=True)
    original = b'# keep\n[mcp_servers.other]\ncommand="other"\n' if source == "codex" else b'{"mcpServers":{"other":{"command":"other"}}}'
    config.write_bytes(original)
    adapters.apply(adapters.preview(source, "install"))
    raw = config.read_text(encoding="utf-8")
    entry = (tomllib.loads(raw)["mcp_servers"] if source == "codex" else json.loads(raw)["mcpServers"])["invoicehub"]
    assert all(key in skill.read_text(encoding="utf-8") for key in PRESETS)
    calls = [(HEALTH, {}), (INVOICES, {"period": "2026-10"}), (CONSISTENCY, {}), (COSTS, {})]
    payload = messages(*initialize(), *[{"jsonrpc": "2.0", "id": i, "method": "tools/call",
                        "params": {"name": tool, "arguments": args}} for i, (tool, args) in enumerate(calls, 2)])
    results = []
    for _ in range(2):
        p = subprocess.run([entry["command"], *entry["args"]], cwd=tmp_path, capture_output=True,
                           input=payload, check=True, timeout=15)
        assert not p.stderr
        results.append([json.loads(line)["result"]["structuredContent"] for line in p.stdout.splitlines()[1:]])
    assert results[0] == results[1]
    health, invoices, consistency, costs = results[0]
    assert health["summary"]["ready"]
    s = invoices["summary"]
    assert (s["total"], s["total_amount"], s["total_amount_valid_count"], s["total_amount_missing_count"]) == (3, "113.00", 1, 1)
    assert "inconsistent_groups" in consistency["summary"]
    assert costs["error"]["code"] == "PROJECTION_NOT_READY"
    text = json.dumps(results, ensure_ascii=False)
    assert not any(word in text for word in ("private-", "不可返回", "watch_dir", "target_id", "items", "source_path"))
    assert projection.read_bytes() == before
    adapters.apply(adapters.preview(source, "remove"))
    assert config.read_bytes() == original and not skill.exists()


def test_invoice_text_uses_only_filtered_gateway_fields(hub):
    g, _, state = hub
    session, _, _ = pair(g)
    seed(state)

    class Client:
        def call(self, tool, args):
            return g.call(session, tool, args)

        def close(self):
            pass

    def blocks(period):
        stream = io.BytesIO()
        payload = messages(*initialize(), {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                           "params": {"name": INVOICES, "arguments": {"period": period}}})
        serve(io.BytesIO(payload), stream, Client())
        reply = json.loads(stream.getvalue().splitlines()[-1])["result"]
        raw, labelled = reply["content"]
        assert json.loads(raw["text"]) == reply["structuredContent"]
        return labelled["text"]

    text = blocks("2026-10")
    assert "重复文件数 1" in text and "去重计价票数 1" in text and "有效票价税合计（元） 113.00" in text
    single = blocks("2026-11")
    assert "重复文件数 0" in single and "去重计价票数 1" in single
    assert "有效票价税合计（元） 未知" in blocks("2026-09")
    rules(g, [{"module": "invoices", "action": "allow", "denied_fields": ["total_amount", "duplicates"]}])
    text = blocks("2026-10")
    assert "重复文件数" not in text and "价税合计" not in text and "113.00" not in text


def test_scope_month_limits_revocation_and_audit(hub):
    g, _, state = hub
    session, _, _ = pair(g)
    seed(state)
    for name in PRESETS:
        for args in ({"target_id": state.active_profile.id}, {"detail_level": "full"}, {"period": "2026-13"},
                     {"company_id": "x"}, {"page": 1}, {"period": ""}):
            with pytest.raises(AgentError, match="INVALID_ARGUMENTS"):
                g.call(session, name, args)
    with pytest.raises(AgentError, match="INVALID_ARGUMENTS"):
        g.call(session, CONSISTENCY, {"period": "2026-05"})
    rules(g, [{"module": "invoices", "action": "deny", "period": "2026-10"}])
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        g.call(session, INVOICES, {"period": "2026-10"})
    rules(g, [{"module": "invoices", "action": "allow", "denied_fields": ["total_amount", "duplicates"], "max_rows": 1}])
    s = g.call(session, INVOICES, {"period": "2026-10"})["summary"]
    assert s["total"] == 3 and "total_amount" not in s and "duplicates" not in s
    last = g.activity(None, 1)["items"][0]["payload"]
    assert last["tool"] == INVOICES and last["argument_summary"] == {"fields": ["period"]}
    g.apply(g.store.preview("revoke", {"agent_id": session["agent_id"]}))
    with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
        g.call(session, HEALTH, {})


def test_empty_partial_and_complete_sources(hub, monkeypatch):
    g, _, state = hub
    session, _, _ = pair(g)
    for name in (INVOICES, CONSISTENCY, COSTS):
        with pytest.raises(AgentError, match="PROJECTION_NOT_READY"):
            g.call(session, name, {})
    seed(state)
    assert g.call(session, INVOICES, {"period": "2026-09"})["summary"]["total_amount"] is None
    sync = dict(source_invoice_count=10, parsed_invoice_count=7, review_count=2, pending_count=1, not_parsed_count=2)
    result = {"sync": {"sync_state": "needs_review", **sync}, "private": "hidden"}
    monkeypatch.setattr(state.costs, "cost_view", lambda *a: result)
    assert g.call(session, COSTS, {}) == {"summary": sync}
    result["provisional"] = True
    with pytest.raises(AgentError, match="PROJECTION_NOT_READY"):
        g.call(session, COSTS, {})
    result["provisional"] = False
    result["sync"]["review_count"] = "private"
    with pytest.raises(AgentError, match="REDACTION_BLOCKED"):
        g.call(session, COSTS, {})


def test_old_owned_skill_is_still_removable(tmp_path, monkeypatch):
    adapter = AgentAdapters(tmp_path / "private", tmp_path / "core", tmp_path / "rt", home=tmp_path / "home")
    with monkeypatch.context() as legacy:
        legacy.setattr("invoice_hub.services.agent_adapters.SKILL", _LEGACY_SKILL)
        adapter.apply(adapter.preview("codex", "install"))
    manifest = adapter.root / "codex.adapter.json"
    owned = json.loads(manifest.read_bytes())
    del owned["skill_hash"]
    manifest.write_text(json.dumps(owned), encoding="utf-8")
    skill = adapter._paths("codex")[1]
    skill.write_text(SKILL, encoding="utf-8", newline="\n")
    with pytest.raises(AgentError, match="ADAPTER_ENTRY_CONFLICT"):
        adapter.preview("codex", "remove")
    skill.write_text(_LEGACY_SKILL, encoding="utf-8", newline="\n")
    adapter.apply(adapter.preview("codex", "remove"))
    assert not adapter._paths("codex")[1].exists()
    presets = [t for t in catalogue() if t["name"] in PRESETS]
    assert len(presets) == 4 and all(t["annotations"]["readOnlyHint"] and t["name"] in SKILL for t in presets)


def test_settings_receipt_is_one_use_and_binds_pair_task_and_month(hub):
    g, http, state = hub
    session, _, _ = pair(g)
    other, _, _ = pair(g, source="workbuddy")
    seed(state)
    rules(g, [{"module": "invoices", "action": "allow", "denied_fields": ["total_amount"]}])
    base = "/api/v1/agents/presets/"
    request = dict(agent_id=session["agent_id"], tool=INVOICES, period="2026-10")
    for invalid in (dict(tool=HEALTH), dict(period="2026-00"), dict(target_id="x"), dict(tool="invoicehub.health")):
        assert http.post(base + "prepare", json={**request, **invalid}).status_code == 422
    assert http.post(base + "prepare", json=request, headers={"Origin": "https://invalid.example"}).status_code == 403
    prepared = http.post(base + "prepare", json=request).json()
    assert prepared["expires_in"] == 900
    receipt = {"receipt_id": prepared["receipt_id"]}
    args = {**receipt, "period": request["period"]}
    assert http.post(base + "receipt", json=receipt, headers={"Origin": "https://invalid.example"}).status_code == 403
    assert http.post(base + "receipt", json={**receipt, "summary": {"total": 100}}).status_code == 422
    for agent, tool, action in [(other, INVOICES, args), (session, COSTS, receipt), (session, INVOICES, receipt)]:
        with pytest.raises(AgentError, match="SCOPE_DENIED"):
            g.call(agent, tool, action)
    assert http.post(base + "receipt", json=receipt).json() == {"status": "waiting"}
    data = g.call(session, INVOICES, args)
    assert "total_amount" not in data["summary"]
    with pytest.raises(AgentError, match="PRESET_ALREADY_USED"):
        g.call(session, INVOICES, args)
    assert http.post(base + "receipt", json=receipt).json() == {"status": "completed", **data}
    assert prepared["receipt_id"] not in json.dumps(g.activity(None, 10))
    rules(g, [])
    assert http.post(base + "receipt", json=receipt).status_code == 409
    g.apply(g.store.preview("revoke", {"agent_id": session["agent_id"]}))
    assert http.post(base + "receipt", json=receipt).status_code == 403


def test_failed_expired_or_overflowed_receipts_do_not_replay(hub):
    g, _, _ = hub
    session, _, _ = pair(g)
    book = g.presets
    rid = book.prepare(session["agent_id"], INVOICES)["receipt_id"]
    with pytest.raises(AgentError, match="PROJECTION_NOT_READY"):
        g.call(session, INVOICES, {"receipt_id": rid})
    assert book.read(rid) == {"status": "failed", "error_code": "PROJECTION_NOT_READY"}
    book.entries[rid]["expires"] = 0
    with pytest.raises(AgentError, match="PRESET_EXPIRED"):
        g.call(session, INVOICES, {"receipt_id": rid})
    assert rid not in book.entries
    for _ in range(64):
        book.prepare(session["agent_id"], HEALTH)
    with pytest.raises(AgentError, match="AGENT_BUSY"):
        book.prepare(session["agent_id"], HEALTH)


@pytest.mark.parametrize(("source", "bundle", "prefix"), [
    ("workbuddy", "com.tencent.workbuddy.mac", "workbuddy://"),
    ("codex", "com.openai.codex", "codex://new?prompt="),
    ("claude", "com.anthropic.claude-code-url-handler", "claude-cli://open?q="),
])
def test_native_handoff_only_opens_the_paired_draft_once(hub, monkeypatch, source, bundle, prefix):
    from invoice_hub.platform import windows

    g, http, state = hub
    session, _, _ = pair(g, source=source)
    seed(state)
    prepared = g.presets.prepare(session["agent_id"], INVOICES, "2026-10")
    receipt = {"receipt_id": prepared["receipt_id"]}
    route = "/api/v1/agents/presets/launch"
    headers = {"Host": "127.0.0.1:8766", "Origin": "http://127.0.0.1:8766"}
    calls = []
    monkeypatch.setattr(windows, "os", SimpleNamespace(environ={}, name="posix"))
    monkeypatch.setattr(windows, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(windows.subprocess, "run", lambda command, **opts: calls.append(command))
    for bad in [{}, {"Origin": "http://testserver"}, {**headers, "Origin": "http://localhost:8766"}]:
        assert http.post(route, json=receipt, headers=bad).status_code == 403
    for key in ("url", "prompt", "source", "path", "tool"):
        assert http.post(route, json={**receipt, key: "other"}, headers=headers).status_code == 422
    assert not calls
    assert http.post(route, json=receipt, headers=headers).json() == {"launch_status": "submitted"}
    assert http.post(route, json=receipt, headers=headers).status_code == 409
    assert len(calls) == 1 and calls[0][:3] == ["/usr/bin/open", "-b", bundle]
    url = calls[0][3]
    assert len(calls[0]) == 4 and url.startswith(prefix)
    if source == "workbuddy":
        assert url == prefix
    else:
        assert list(parse_qs(urlsplit(url).query).values()) == [[prepared["prompt"]]]
    args = {**receipt, "period": "2026-10"}
    assert json.dumps(args, separators=(",", ":")) in prepared["prompt"]
    assert INVOICES in prepared["prompt"] and session["agent_id"] not in prepared["prompt"]
    assert g.presets.read(**receipt) == {"status": "waiting"}
    result = g.call(session, INVOICES, args)
    assert g.presets.read(**receipt) == {"status": "completed", **result}


def test_launch_revalidates_receipt_and_never_retries_unknown_dispatch(hub, monkeypatch):
    g, _, _ = hub
    session, _, _ = pair(g)
    book = g.presets

    def prepare():
        return book.prepare(session["agent_id"], HEALTH)["receipt_id"]

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("private", 5)

    monkeypatch.setenv("INVOICE_HUB_DISABLE_OPEN", "1")
    assert book.launch(prepare()) == {"launch_status": "disabled"}
    monkeypatch.setattr("invoice_hub.platform.windows.os", SimpleNamespace(environ={}, name="posix"))
    monkeypatch.setattr(subprocess, "run", timeout)
    rid = prepare()
    assert book.launch(rid) == {"launch_status": "unknown"}
    with pytest.raises(AgentError, match="PRESET_ALREADY_USED"):
        book.launch(rid)
    expired = prepare()
    book.entries[expired]["expires"] = 0
    with pytest.raises(AgentError, match="PRESET_EXPIRED"):
        book.launch(expired)
    called = prepare()
    g.call(session, HEALTH, {"receipt_id": called})
    with pytest.raises(AgentError, match="PRESET_ALREADY_USED"):
        book.launch(called)
    unused = prepare()
    g.apply(g.store.preview("revoke", {"agent_id": session["agent_id"]}))
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        book.launch(unused)


def test_windows_client_protocol_and_missing_handler(monkeypatch):
    from invoice_hub.platform import windows

    opened = []
    shell = SimpleNamespace(environ={}, name="nt", startfile=opened.append)
    monkeypatch.setattr(windows, "os", shell)
    assert windows.open_preset_client("claude", "测试 &a=1") == "submitted"
    assert parse_qs(urlsplit(opened[0]).query) == {"q": ["测试 &a=1"]}

    def missing_handler(url):
        raise OSError("private detail")

    shell.startfile = missing_handler
    assert windows.open_preset_client("workbuddy", "private") == "unavailable"
    with pytest.raises(ValueError, match="Unknown preset client"):
        windows.open_preset_client("other", "private")


def test_launch_reservation_releases_lock_before_os_dispatch(hub, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    g, _, _ = hub
    session, _, _ = pair(g)
    rid = g.presets.prepare(session["agent_id"], HEALTH)["receipt_id"]
    entered, release = Event(), Event()

    def slow_dispatch(source, prompt):
        entered.set()
        assert release.wait(5)
        return "submitted"

    monkeypatch.setattr("invoice_hub.services.agent_presets.open_preset_client", slow_dispatch)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(g.presets.launch, rid)
        try:
            assert entered.wait(3)
            with pytest.raises(AgentError, match="PRESET_ALREADY_USED"):
                g.presets.launch(rid)
            g.call(session, HEALTH, {"receipt_id": rid})
            assert g.presets.read(rid)["status"] == "completed"
        finally:
            release.set()
        assert future.result(3) == {"launch_status": "submitted"}
    assert g.presets.read(rid)["status"] == "completed"
