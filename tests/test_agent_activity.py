import json
import os
import queue
import subprocess
import sys
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from invoice_hub.mcp.tools import EVENT_URI
from invoice_hub.monitoring.sync import MonitorSynchronizer
from invoice_hub.services.agent_gateway import AUDIT_TYPES
from invoice_hub.services.agent_policy import AgentError
from test_agent_gateway import call, hub, pair, rules, wait_pending  # noqa: F401
from test_mcp_stdio import initialize, messages
from test_monitoring import _sample_xml


def test_wait_filters_and_pages_without_exposing_raw_rows(hub):  # noqa: F811
    gateway, _, state = hub
    session, _, _ = pair(gateway)
    rules(gateway, [{"module": "events", "action": "allow", "detail_level": "full", "max_rows": 1}])
    after = state.repo.event_bounds()["max_seq"]
    target = state.active_profile.id
    for scope in ("other-target", "", target, target):
        state.repo.append_event("invoice.changed", {"target_id": scope, "private": "fixture invoice body"})
    state.repo.append_event("agent.session_closed", {"target_id": target})
    params = {"timeout_seconds": 0, "types": ["invoice.changed"]}
    first = call(gateway, session, "wait_for_events", after_seq=after, **params)
    second = call(gateway, session, "wait_for_events", after_seq=first["next_seq"], **params)
    assert first["next_seq"] + 1 == second["next_seq"]
    assert first["next_seq"] > after + 2
    assert set(first["events"][0]) == {"seq", "event_type", "ts"}
    third = call(gateway, session, "wait_for_events", after_seq=second["next_seq"], **params)
    assert third == {"events": [], "next_seq": second["next_seq"], "timed_out": True}
    for invalid in ({"timeout_seconds": 61}, {"types": ["agent.session_closed"]}, {"after_seq": 2**63}):
        with pytest.raises(AgentError, match="INVALID_ARGUMENTS"):
            call(gateway, session, "wait_for_events", **({"after_seq": after} | invalid))
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        call(gateway, session, "wait_for_events", after_seq=after, period="2026-12")


def test_event_permissions_cover_snapshot_subscription_and_summary(hub):  # noqa: F811
    gateway, _, state = hub
    session, _, _ = pair(gateway)
    target = state.active_profile.id
    args = {"target_id": target, "after_seq": state.repo.event_bounds()["max_seq"], "timeout_seconds": 0}
    state.repo.append_event("invoice.changed", {"target_id": target})
    rules(gateway, [{"module": "events", "action": "allow", "detail_level": "summary_only"}])
    result = gateway.call(session, "invoicehub.wait_for_events", {**args, "detail_level": "summary_only"})
    assert result == {"event_count": 1, "next_seq": result["next_seq"], "timed_out": False}
    for mode in ({"snapshot": True}, {"subscribe": True}):
        with pytest.raises(AgentError, match="SCOPE_DENIED"):
            gateway.call(session, "invoicehub.wait_for_events", args, **mode)
    rules(gateway, [{"module": "events", "action": "allow", "denied_fields": ["event_type"]}])
    result = gateway.call(session, "invoicehub.wait_for_events", args, snapshot=True)
    assert set(result["events"][0]) == {"seq", "ts"}
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        gateway.call(session, "invoicehub.wait_for_events", args, subscribe=True)


@pytest.mark.parametrize("revoke", [False, True])
def test_session_and_policy_change_end_wait(hub, monkeypatch, revoke):  # noqa: F811
    gateway, _, state = hub
    session, _, _ = pair(gateway)
    rules(gateway, [{"module": "events", "action": "allow", "detail_level": "full"}])
    waiting = threading.Event()
    query = state.repo.scoped_event_headers

    def observed(*args, **kwargs):
        waiting.set()
        return query(*args, **kwargs)

    monkeypatch.setattr(state.repo, "scoped_event_headers", observed)
    after = state.repo.event_bounds()["max_seq"]
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(call, gateway, session, "wait_for_events", after_seq=after, timeout_seconds=60)
        assert waiting.wait(3)
        if revoke:
            gateway.apply(gateway.store.preview("revoke", {"agent_id": session["agent_id"]}))
        else:
            rules(gateway, [{"module": "events", "action": "deny"}])
        with pytest.raises(AgentError, match="AGENT_NOT_PAIRED" if revoke else "STALE_REVISION"):
            future.result(2)


def test_sync_reaches_wait_and_real_stdio_subscription(hub):  # noqa: F811
    gateway, _, state = hub
    session, _, _ = pair(gateway)
    rules(gateway, [{"module": "events", "action": "allow", "detail_level": "full"}])
    after = state.repo.event_bounds()["max_seq"]
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    proc = subprocess.Popen([sys.executable, "-m", "invoice_hub.cli", "mcp", "--source", "codex",
        "--runtime-dir", str(state.layout.runtime_dir)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, env=env)
    frames = queue.Queue()

    def collect():
        for line in proc.stdout:
            frames.put(json.loads(line))

    def send(*requests):
        proc.stdin.write(messages(*requests))
        proc.stdin.flush()

    def rpc(method, rid):
        send({"jsonrpc": "2.0", "id": rid, "method": method, "params": {"uri": EVENT_URI}})
        while (frame := frames.get(timeout=5)).get("id") != rid:
            assert frame["method"] == "notifications/resources/updated"
        return frame

    threading.Thread(target=collect, daemon=True).start()
    try:
        send(*initialize())
        assert frames.get(timeout=5)["result"]["capabilities"]["resources"]["subscribe"]
        assert rpc("resources/subscribe", 2)["result"] == {}
        monitor = state.monitor.monitor_state()
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(call, gateway, session, "wait_for_events", after_seq=after,
                                 types=["invoice.changed"], timeout_seconds=5)
            (monitor.watch_dir / "synthetic.xml").write_text(_sample_xml(), encoding="utf-8")
            assert MonitorSynchronizer(monitor, state.repo).run_sync("event_sync", notify=False)["ok"]
            assert future.result(5)["events"][0]["event_type"] == "invoice.changed"
        assert frames.get(timeout=5) == {"jsonrpc": "2.0", "method": "notifications/resources/updated",
                                        "params": {"uri": EVENT_URI}}
        snapshot = json.loads(rpc("resources/read", 3)["result"]["contents"][0]["text"])
        assert snapshot["events"][0]["event_type"] == "monitor.sync_completed"
        assert rpc("resources/unsubscribe", 4)["result"] == {}
        state.repo.append_event("invoice.changed", {"target_id": state.active_profile.id})
        with pytest.raises(queue.Empty):
            frames.get(timeout=.4)
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=8)
            assert not proc.stderr.read()
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
            raise
        finally:
            proc.stdout.close()
            proc.stderr.close()


def test_activity_lifecycle_pagination_and_support_package(hub, monkeypatch):  # noqa: F811
    gateway, http, state = hub
    session, credentials, _ = pair(gateway)
    rules(gateway, [])
    private = "synthetic private invoice /fake/customer/source.xml"
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(call, gateway, session, "list_invoices", keyword=private)
        pending = wait_pending(gateway)
        gateway.resolve(pending["task_id"], "deny")
        with pytest.raises(AgentError, match="APPROVAL_DENIED"):
            future.result(3)
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        gateway.call(session, private, {private: private})
    rules(gateway, [{"module": "system", "action": "allow", "detail_level": "full"}])
    monkeypatch.setattr(state, "health", lambda: {"private": private})
    assert call(gateway, session) == {"private": private}
    gateway.close_session(session)
    result = http.get("/api/v1/agents/activity", params={"limit": 2})
    assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
    first = result.json()
    second = http.get("/api/v1/agents/activity", params={"before_seq": first["next_before_seq"]}).json()
    rows = first["items"] + second["items"]
    by_type = {event["event_type"]: event for event in rows}
    assert set(by_type) == set(AUDIT_TYPES)
    denied = next(row["payload"] for row in rows if row["payload"].get("status_code") == "APPROVAL_DENIED"
                  and row["event_type"] == "agent.tool_called")
    assert denied["argument_summary"] == {
        "fields": ["detail_level", "keyword", "target_id"]}
    assert by_type["agent.prompt_resolved"]["payload"]["status_code"] == "APPROVAL_DENIED"
    assert private not in json.dumps(rows) and credentials["token"] not in json.dumps(rows)
    raw = state.repo.list_events_after(0, 200)
    assert private not in json.dumps([row for row in raw if row["event_type"].startswith("agent.")])
    package = state.diagnostics.export_support_package()
    with zipfile.ZipFile(package["package_path"]) as archive:
        audit = json.loads(archive.read("events_tail.json"))["events"]
    exported = [row for row in audit if row["event_type"].startswith("agent.")]
    assert exported and all(not row["payload"] and row["task_id"] is None for row in exported)
    assert session["id"] not in json.dumps(exported)
