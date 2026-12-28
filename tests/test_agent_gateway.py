import json
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.mcp.client import GatewayClient
from invoice_hub.services.agent_gateway import AgentGateway
from invoice_hub.services.agent_policy import AgentError
from invoice_hub.services.agent_store import SETTING, read_private


@pytest.fixture
def hub(monkeypatch):
    monkeypatch.setattr("invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics", lambda *a: None)
    # Keep AF_UNIX below the platform's sockaddr_un limit, independently of pytest's long test names.
    folder = Path(tempfile.gettempdir()).resolve() if os.name == "nt" else Path("/tmp").resolve()
    with tempfile.TemporaryDirectory(prefix="ih-", dir=folder) as root:
        app = create_app(Path(root))
        with TestClient(app) as http:
            yield app.state.agent_gateway, http, app.state.invoice_hub


def pair(gateway, level="full", source="codex"):
    plan = gateway.store.preview("pair", {"source": source, "target_id": gateway.state.active_profile.id, "detail_level": level})
    code = gateway.begin_pair(plan)["pair_code"]
    result = gateway.confirm_pair(code)
    credentials = read_private(gateway.store.root / (source + ".json"))
    session = gateway.open_session(credentials["agent_id"], credentials["token"], source)
    return session, credentials, result


def rules(gateway, values):
    return gateway.apply(gateway.store.preview("rules", {"rules": values}))


def call(gateway, session, tool="health", **args):
    return gateway.call(session, "invoicehub." + tool, {"target_id": gateway.state.active_profile.id, "detail_level": "full", **args})


def wait_pending(gateway):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        values = gateway.approvals()
        if values:
            return values[0]
        threading.Event().wait(.01)
    pytest.fail("approval did not appear")


def test_pair_cas_once_private_files_and_revoke(hub):
    gateway, http, state = hub
    session, credentials, result = pair(gateway)
    assert gateway.status == "running"
    assert credentials["token"] not in json.dumps(result)
    assert credentials["token"] not in state.repo.get_setting(SETTING)
    assert state.repo.get_setting(SETTING).count("token_hash") == 1
    if os.name != "nt":
        assert gateway.store.root.stat().st_mode & 0o777 == 0o700
        assert (gateway.store.root / "gateway.sock").stat().st_mode & 0o777 == 0o600
        assert (gateway.store.root / "codex.json").stat().st_mode & 0o777 == 0o600
    for token, source in (("wrong", "codex"), (credentials["token"], "workbuddy")):
        with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
            gateway.open_session(credentials["agent_id"], token, source)
    plan = gateway.store.preview("revoke", {"agent_id": session["agent_id"]})
    gateway.apply(plan)
    assert session["cancel"].is_set()
    with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
        call(gateway, session)
    with pytest.raises(AgentError, match="STALE_REVISION"):
        gateway.apply(plan)
    with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
        gateway.confirm_pair("unknown")
    assert http.post("/api/v1/agents/apply", headers={"Origin": "https://invalid.example"}, json=plan).status_code == 403
    assert "no-store" in http.get("/api/v1/agents").headers["cache-control"]


@pytest.mark.parametrize("choice", ["once", "session", "hour", "always", "deny"])
def test_five_approval_choices_and_persisted_status(hub, choice):
    gateway, http, state = hub
    session, _, _ = pair(gateway)
    rules(gateway, [])
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(call, gateway, session)
        task = wait_pending(gateway)
        assert set(task["detail"]) == {"agent_id", "target_id", "company_id", "period", "detail_level", "module", "tool"}
        rid = task["task_id"]
        assert http.post(f"/api/v1/agents/approvals/{rid}/resolve", json={"choice": choice}).status_code == 200
        if choice == "deny":
            with pytest.raises(AgentError, match="APPROVAL_DENIED"):
                future.result(3)
        else:
            assert future.result(3)["ok"]
        assert http.get(f"/api/v1/agents/approvals/{rid}").json()["status"] == ("approval_denied" if choice == "deny" else "approved")
        assert bool(gateway.store.read()["rules"]) == (choice in {"hour", "always"})
        if choice in {"session", "hour", "always"}:
            assert call(gateway, session)["ok"]
        if choice == "hour":
            assert 3590 < gateway.store.read()["rules"][0]["expires_at"] - time.time() <= 3600
        if choice == "once":
            gateway.approval_timeout = 0
            with pytest.raises(AgentError, match="APPROVAL_TIMEOUT"):
                call(gateway, session)


def test_tax_proposal_timeout_is_persisted_and_removed_from_pending(hub):
    gateway, _http, state = hub
    session, _credentials, _result = pair(gateway)
    context = {"tool": "invoicehub.propose_tax_note", "target_id": state.active_profile.id}
    result = gateway._create_tax_proposal(session, context, {"title": "synthetic"},
        lambda _approval_id: pytest.fail("expired proposal committed"), policy_revision=0)
    rid = result["request_id"]
    gateway.pending[rid]["deadline"] = time.monotonic() - 1

    assert gateway.approvals() == []
    assert state.get_task(rid)["status"] == "proposal_timeout"
    assert rid not in gateway.pending
    with pytest.raises(AgentError, match="APPROVAL_TIMEOUT"):
        gateway.resolve(rid, "approve")


def test_tax_proposal_approval_claims_task_before_commit_and_saves_once(hub):
    gateway, _http, state = hub
    session, _credentials, _result = pair(gateway)
    rules(gateway, [{"action": "allow", "detail_level": "full", "module": "tax_kb"}])
    context = {"tool": "invoicehub.propose_tax_note", "agent_id": session["agent_id"],
               "target_id": state.active_profile.id, "company_id": "", "period": "",
               "module": "tax_kb", "detail_level": "full"}
    proposal_state = {"writes": 0}

    def commit(_approval_id):
        proposal_state["writes"] += 1
        assert state.get_task(request_id)["status"] == "proposal_approving"
        return {"saved": True}

    policy_revision = gateway.store.read()["revision"]
    request_id = gateway._create_tax_proposal(session, context, {"title": "synthetic"},
        commit, policy_revision=policy_revision)["request_id"]
    result = gateway.resolve(request_id, "approve")
    assert result["status"] == "saved"
    assert state.get_task(request_id)["status"] == "proposal_saved"
    assert proposal_state["writes"] == 1



def test_tax_proposal_receipt_recovers_after_commit_exception_and_is_not_replayed(hub, monkeypatch):
    gateway, _http, state = hub
    session, _credentials, _result = pair(gateway)
    rules(gateway, [{"action": "allow", "detail_level": "full", "module": "tax_kb"}])
    context = {"tool": "invoicehub.propose_tax_note", "agent_id": session["agent_id"],
               "target_id": state.active_profile.id, "company_id": "", "period": "",
               "module": "tax_kb", "detail_level": "full"}
    receipts = set()
    writes = []

    def has_receipt(request_id, _detail):
        return request_id in receipts

    monkeypatch.setattr(gateway, "_tax_proposal_receipt", has_receipt)

    def commit(approval_id):
        writes.append(approval_id)
        receipts.add(approval_id)  # Models the destination's atomic approval receipt.
        raise RuntimeError("simulated failure after durable proposal write")

    request_id = gateway._create_tax_proposal(
        session, context, {"title": "synthetic"}, commit,
        policy_revision=gateway.store.read()["revision"],
    )["request_id"]
    result = gateway.resolve(request_id, "approve")

    assert result["status"] == "saved"
    assert result["result"]["recovered_from_receipt"] is True
    assert state.get_task(request_id)["status"] == "proposal_saved"
    assert writes == [request_id]
    with pytest.raises(AgentError, match="APPROVAL_TIMEOUT"):
        gateway.resolve(request_id, "approve")
    assert writes == [request_id]


def test_tax_proposal_restart_recovers_only_with_destination_receipt(hub, monkeypatch):
    gateway, _http, state = hub
    received_id, interrupted_id = "a" * 32, "b" * 32
    for request_id in (received_id, interrupted_id):
        state.repo.create_task(request_id, "agent_tax_proposal", "pending_approval", {
            "tool": "invoicehub.propose_tax_note", "proposal": {"title": "synthetic"},
        })
        state.repo.update_task(request_id, "proposal_approving", {"choice": "approve"})

    gateway.close()
    restarted = AgentGateway(state)
    restarted.tax_notes = gateway.tax_notes
    restarted.tax_kb = gateway.tax_kb
    monkeypatch.setattr(restarted, "_tax_proposal_receipt",
                        lambda request_id, _detail: request_id == received_id)
    restarted.start()
    try:
        assert state.get_task(received_id)["status"] == "proposal_saved"
        assert state.get_task(received_id)["detail"]["recovered_after_restart"] is True
        assert state.get_task(interrupted_id)["status"] == "approval_interrupted"
    finally:
        restarted.close()


def test_timeout_revoke_and_changed_policy_while_waiting(hub):
    gateway, http, state = hub
    session, _, _ = pair(gateway)
    rules(gateway, [])
    gateway.approval_timeout = .02
    with pytest.raises(AgentError, match="APPROVAL_TIMEOUT") as error:
        call(gateway, session)
    rid = error.value.request_id
    assert http.get(f"/api/v1/agents/approvals/{rid}").json()["status"] == "approval_timeout"
    assert not gateway.pending
    gateway.approval_timeout = 10
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(call, gateway, session)
        task = wait_pending(gateway)
        rules(gateway, [{"agent_id": session["agent_id"], "action": "deny"}])
        gateway.resolve(task["task_id"], "always")
        with pytest.raises(AgentError, match="SCOPE_DENIED"):
            future.result(3)
        rules(gateway, [])
        future = pool.submit(call, gateway, session)
        task = wait_pending(gateway)
        gateway.apply(gateway.store.preview("revoke", {"agent_id": session["agent_id"]}))
        with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
            future.result(3)
        assert state.get_task(task["task_id"])["status"] == "agent_not_paired"


def test_closed_tools_scope_limits_and_simulation(hub, monkeypatch):
    gateway, http, state = hub
    session, _, _ = pair(gateway)
    for name in ("open-file", "server/shutdown", "bookkeeping_generate", "update/check", "set_watch_dir"):
        with pytest.raises(AgentError, match="SCOPE_DENIED"):
            call(gateway, session, name)
    for args in ({"page_size": 201}, {"page_size": True}, {"unknown": "do something"}, {"period": "2026-13"}):
        with pytest.raises(AgentError, match="INVALID_ARGUMENTS"):
            call(gateway, session, "list_invoices", **args)
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        call(gateway, session, target_id="foreign")
    monkeypatch.setattr(state.companies, "get_company", lambda cid: {"company": {"monitored": False}})
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        call(gateway, session, company_id="unbound")
    context = dict(target_id=state.active_profile.id, company_id="", period="", module="system", detail_level="full")
    assert gateway.simulate(session["agent_id"], context)["action"] == "allow"
    rules(gateway, [{"action": "allow", "detail_level": "full", "daily_calls": 1, "max_rows": 2}])
    with pytest.raises(AgentError, match="AGENT_LIMIT_EXCEEDED"):
        call(gateway, session, "list_invoices", page_size=3)
    monkeypatch.setattr(state, "health", lambda: {"ok": True})
    call(gateway, session)
    with pytest.raises(AgentError, match="AGENT_LIMIT_EXCEEDED"):
        call(gateway, session)


def test_revision_changes_during_read_fail_closed(hub, monkeypatch):
    gateway, _, state = hub
    session, _, _ = pair(gateway)
    def read():
        rules(gateway, [{"action": "deny"}])
        return {"seller": "synthetic-private-party"}
    monkeypatch.setattr(state, "health", read)
    with pytest.raises(AgentError, match="STALE_REVISION"):
        call(gateway, session)


def test_domain_staleness_and_private_service_failures_are_structured(hub, monkeypatch):
    from invoice_hub.services.errors import StaleInvoiceSelectionError
    gateway, _, state = hub
    session, _, _ = pair(gateway)
    secret = "synthetic-private-business-path"
    for error, code in ((StaleInvoiceSelectionError(secret), "STALE_REVISION"), (RuntimeError(secret), "SERVICE_UNAVAILABLE")):
        def fail(*args, error=error):
            raise error
        monkeypatch.setattr(state.costs, "cost_view", fail)
        with pytest.raises(AgentError, match=code) as raised:
            call(gateway, session, "cost_view")
        assert secret not in json.dumps(raised.value.payload())


def test_corrupt_settings_credentials_and_links_are_preserved(hub):
    gateway, _, state = hub
    _, credentials, _ = pair(gateway)
    token_file = gateway.store.root / "codex.json"
    token_file.write_bytes(b"{broken")
    with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
        pair(gateway)
    assert token_file.read_bytes() == b"{broken"
    raw = '{"version":1,"version":1}'
    state.repo.set_setting(SETTING, raw)
    with pytest.raises(AgentError, match="AGENT_SETTINGS_CORRUPT"):
        gateway.store.preview("revoke", {"agent_id": credentials["agent_id"]})
    assert state.repo.get_setting(SETTING) == raw


def test_real_transport_hub_stopped_unpaired_and_no_secret_support_package(hub):
    gateway, _, state = hub
    client = GatewayClient("codex", str(state.layout.runtime_dir))
    with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
        client.call("invoicehub.health", {})
    _, credentials, _ = pair(gateway)
    assert client.call("invoicehub.health", {"target_id": state.active_profile.id, "detail_level": "full"}) == state.health()
    client.close()
    from zipfile import ZipFile
    package = state.diagnostics.export_support_package()
    with ZipFile(package["package_path"]) as archive:
        content = b"".join(archive.read(name) for name in archive.namelist())
        assert credentials["token"].encode() not in content
        assert b"token_hash" not in content
    gateway.close()
    with pytest.raises(AgentError, match="HUB_NOT_RUNNING"):
        client.call("invoicehub.health", {})


@pytest.mark.parametrize("tool,service,method,url,verb,args", [
    ("health", "", "health", "/health", "get", {}),
    ("list_invoices", "invoices", "list_invoices", "/invoices?page=1&page_size=100", "get", {}),
    ("invoice_detail", "invoices", "invoice_detail", "/invoices/0", "get", {"invoice_key": "0"}),
    ("selection_summary", "selection", "invoice_selection_summary", "/invoices/selection-summary", "post", {"items": [{"invoice_key": "0", "source_path": "synthetic.xml"}]}),
    ("cost_view", "costs", "cost_view", "/cost-analysis/view", "get", {}),
    ("consistency_report", "invoices", "consistency_report", "/consistency-report", "get", {}),
    ("document_preview", "documents", "document_inbound_preview", "/documents/inbound/preview?invoice_number=synthetic", "get", {"invoice_number": "synthetic"}),
    ("document_preview", "documents", "document_outbound_preview", "/documents/outbound/preview?invoice_number=synthetic", "get", {"invoice_number": "synthetic", "kind": "outbound"}),
    ("business_dossier", "dossier", "business_dossier", "/business-dossier", "get", {}),
    ("bookkeeping_state", "bookkeeping", "bookkeeping_state", "/bookkeeping/state", "get", {}),
    ("vouchers", "bookkeeping", "bookkeeping_vouchers", "/bookkeeping/vouchers", "get", {}),
    ("accounts", "bookkeeping", "bookkeeping_accounts", "/bookkeeping/accounts", "get", {}),
    ("mapping_rules_preview", "bookkeeping", "preview_mapping_rule", "/bookkeeping/mapping-rules/preview", "post", {"candidate": {}}),
    ("bridge_status", "monitor", "bridge_status", "/bridge/status", "get", {}),
    ("get_task", "", "get_task", "/tasks/synthetic", "get", {"task_id": "synthetic"}),
])
def test_all_l0_tools_use_same_http_services_and_exact_full_json(hub, monkeypatch, tool, service, method, url, verb, args):
    gateway, http, state = hub
    session, _, _ = pair(gateway)
    expected = {"ok": True, "amount": "1234567890123456789.01", "unknown": None,
                "detail": {"target_id": state.active_profile.id}, "task_type": "synthetic"}
    seen = []
    def read(*values, **keywords):
        seen.append((values, keywords))
        return expected.copy()
    monkeypatch.setattr(getattr(state, service) if service else state, method, read)
    if tool == "list_invoices":
        monkeypatch.setattr(state.company_views, "active_project_fields", lambda value, **kwargs: value)
    payload = args.get("candidate", args)
    response = getattr(http, verb)("/api/v1" + url, **({"json": payload} if verb == "post" else {}))
    assert response.status_code == 200, response.text
    assert call(gateway, session, tool, **args) == response.json() == expected
    assert len(seen) == 2


def test_real_invoices_period_selection_and_redaction_do_not_write_projections(hub):
    from invoice_hub.projections.summary import SUMMARY_HEADERS
    from invoice_hub.storage.files import write_csv_rows
    gateway, http, state = hub
    session, _, _ = pair(gateway)
    watch = Path(state.active_profile.watch_dir)
    source = watch / "synthetic.xml"
    source.write_text("synthetic source", encoding="utf-8")
    projection = state.invoices.invoice_summary_csv()
    write_csv_rows(projection, SUMMARY_HEADERS, [{"文件名": source.name, "文件路径": str(source), "发票号码": "SYNTHETIC-001",
        "销售方": "合成测试销售方有限公司", "购买方": "合成测试购买方有限公司", "开票金额": "113.00", "开票时间": "2026-12-01"}])
    before = {projection: projection.read_bytes(), source: source.read_bytes()}
    listed = call(gateway, session, "list_invoices")
    assert listed == http.get("/api/v1/invoices?page=1&page_size=100&keyword=&search_scope=all").json()
    assert call(gateway, session, "invoice_detail", invoice_key="0") == http.get("/api/v1/invoices/0").json()
    period = call(gateway, session, "list_invoices", period="2026-12")
    assert period == http.get("/api/v1/invoices?page=1&page_size=100&keyword=&search_scope=all&date_from=2026-12-01&date_to=2026-12-31").json()
    for level in ("redacted", "summary_only"):
        result = call(gateway, session, "list_invoices", detail_level=level)
        blob = json.dumps(result, ensure_ascii=False)
        assert str(source) not in blob and "合成测试销售方" not in blob and "合成测试购买方" not in blob
    redacted = call(gateway, session, "list_invoices", detail_level="redacted")
    item = redacted["items"][0]
    selected = {"invoice_key": item["invoice_key"], "source_path": item["source_path"]}
    expected = http.post("/api/v1/invoices/selection-summary", json={"target_id": state.active_profile.id,
        "items": [{"invoice_key": item["invoice_key"], "source_path": str(source)}]}).json()
    assert call(gateway, session, "selection_summary", items=[selected]) == expected
    assert all(path.read_bytes() == value for path, value in before.items())


def test_pair_code_is_single_use_and_expires(hub):
    gateway, _, _ = hub
    plan = gateway.store.preview("pair", {"source": "codex", "target_id": gateway.state.active_profile.id, "detail_level": "redacted"})
    code = gateway.begin_pair(plan)["pair_code"]
    gateway.confirm_pair(code)
    with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
        gateway.confirm_pair(code)


def test_expired_pair_code_is_rejected(hub):
    gateway, _, _ = hub
    plan = gateway.store.preview("pair", {"source": "codex", "target_id": gateway.state.active_profile.id, "detail_level": "redacted"})
    code = gateway.begin_pair(plan)["pair_code"]
    for pending in gateway.pairings.values():
        pending["expires"] = 0
    with pytest.raises(AgentError, match="AGENT_NOT_PAIRED"):
        gateway.confirm_pair(code)


def test_corrupt_authorization_is_rejected_with_python_optimization(tmp_path):
    import subprocess
    import sys
    script = """
import sys
from pathlib import Path
from invoice_hub.storage.repository import SQLiteRepository
from invoice_hub.services.agent_store import AgentStore, SETTING
from invoice_hub.services.agent_gateway import AgentGateway
from invoice_hub.services.agent_policy import AgentError
repo = SQLiteRepository(Path(sys.argv[1]) / 'settings.sqlite')
repo.init_db()
repo.set_setting(SETTING, '{"version":2,"revision":0,"agents":{},"rules":[]}')
try:
    AgentStore(Path(sys.argv[1]), repo).read()
except AgentError as error:
    print(error.code)
else:
    raise SystemExit(2)
"""
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    result = subprocess.run([sys.executable, "-O", "-c", script, str(tmp_path)], env=env, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0 and result.stdout.strip() == "AGENT_SETTINGS_CORRUPT"


@pytest.mark.skipif(os.name == "nt", reason="Unix socket lifecycle; Windows uses the pipe integration paths")
def test_active_endpoint_is_preserved_and_crash_leftovers_are_diagnosed(hub):
    import socket

    from invoice_hub.services.agent_gateway import AgentGateway
    gateway, _, state = hub
    state.repo.create_task("orphan", "agent_approval", "pending_approval", {"target_id": state.active_profile.id})
    second = AgentGateway(state)
    second.start()
    assert second.status == "unavailable"
    second.close()
    assert state.get_task("orphan")["status"] == "pending_approval"
    assert (gateway.store.root / "gateway.sock").exists()
    gateway.close()
    path = gateway.store.root / "gateway.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stale:
        stale.bind(str(path))
        path.chmod(0o600)
    replacement = AgentGateway(state)
    replacement.start()
    try:
        assert replacement.status == "running"
        assert state.get_task("orphan")["status"] == "approval_interrupted"
    finally:
        replacement.close()


@pytest.mark.parametrize("choice", ["once", "session"])
def test_tax_temporary_access_still_needs_explicit_approval(hub, choice):
    gateway, _, _ = hub
    session = pair(gateway)[0]
    rules(gateway, [{"module": "tax_kb", "action": "ask", "detail_level": "full"}])
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(call, gateway, session, "propose_tax_note", note_id="test-note",
                              title="合成笔记", content_md="仅供复核")
        gateway.resolve(wait_pending(gateway)["task_id"], choice)
        rid = pending.result()["request_id"]
    assert not gateway.tax_notes.list()["items"]
    assert gateway.resolve(rid, "approve")["status"] == "saved"
    assert gateway.tax_notes.get("test-note")["metadata"]["agent_source"] == "codex"


def test_redacted_tax_search_read_approve_and_deny_fields(hub, monkeypatch):
    gateway, _, _ = hub
    session = pair(gateway, level="redacted")[0]
    other = pair(gateway, level="redacted", source="claude")[0]
    rules(gateway, [{"module": "*", "action": "allow", "detail_level": "redacted"}])
    monkeypatch.setattr(gateway.tax_kb.provider, "search", lambda *a: pytest.fail("local read attempted network"))
    for n in (1, 2):
        gateway.tax_kb.cache.upsert({
            "raw_url": f"https://fgk.chinatax.gov.cn/synthetic/{n}", "source_type": "REGULATION",
            "authority_level": "A_STATUTE", "issuer": "合成机关", "title": f"测试公告{n}",
            "publish_date": f"2026-01-0{n}", "content_md": "第一条 " + "合成条款" * 5000,
        }, "curated_seed")
    args = {"detail_level": "redacted"}
    result = call(gateway, session, "search_tax_kb", query="公告", scope="local", page=2,
                  sort_by="publish_date_desc", limit=1, region_code="310000", **args)
    assert result["items"][0]["title"] == "测试公告1"
    assert any("shanghai" in row["host"] for row in result["source_status"])
    doc_id = result["items"][0]["doc_id"]
    doc = call(gateway, session, "get_tax_policy_full", doc_id=doc_id, local_only=True, **args)
    assert doc["document"]["content_md"] == "第一条 " + "合成条款" * 5000
    proposal = call(gateway, session, "propose_tax_note", title="合成标题", content_md="内部解读",
                    note_id="sample-note", related_docs=[{"doc_id": doc_id}], **args)
    assert "内部解读" not in json.dumps(proposal, ensure_ascii=False)
    rid = proposal["request_id"]
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        call(gateway, other, "get_task", task_id=rid, **args)
    assert gateway.resolve(rid, "approve")["status"] == "saved"
    assert gateway.tax_kb.get_note("sample-note")["agent_source"] == "codex"
    assert gateway.tax_kb.document(doc_id, local_only=True)["document"]["pinned"]
    rules(gateway, [{"module": "*", "action": "allow", "detail_level": "redacted", "denied_fields": ["content_md"]}])
    assert "content_md" not in call(gateway, session, "get_tax_policy_full", doc_id=doc_id, local_only=True, **args)["document"]
    with pytest.raises(AgentError, match="TAX_KB_FILTER_INVALID"):
        call(gateway, session, "search_tax_kb", query="公告", tax_type="增值税", **args)


def test_tax_proposal_rechecks_policy_and_registered_names(hub, monkeypatch):
    gateway, _, _ = hub
    session = pair(gateway)[0]
    rules(gateway, [{"module": "tax_kb", "action": "allow", "detail_level": "full"}])
    args = {"note_id": "test-note", "title": "合成笔记", "content_md": "公开资料", "tax_tags": ["合成商贸有限公司"]}
    rid = call(gateway, session, "propose_tax_note", **args)["request_id"]
    rules(gateway, [{"module": "tax_kb", "action": "deny"}])
    with pytest.raises(AgentError, match="STALE_REVISION"):
        gateway.resolve(rid, "approve")
    rules(gateway, [{"module": "tax_kb", "action": "allow", "detail_level": "full"}])
    rid = call(gateway, session, "propose_tax_note", **args)["request_id"]
    monkeypatch.setattr(gateway.tax_notes.companies, "list_companies", lambda: {"companies": [{"name": args["tax_tags"][0]}]})
    with pytest.raises(AgentError, match="TAX_NOTE_PII_REJECTED"):
        gateway.resolve(rid, "approve")
    assert not gateway.tax_notes.list()["items"]


def test_bank_preview_requires_ui_file_and_cannot_save(hub, tmp_path):
    from test_bank_pdf import monthly
    from test_company_views import _company

    gateway, http, state = hub
    root = tmp_path / "合成公司"
    folder = root / "银行流水"
    folder.mkdir(parents=True)
    (root / "成本发票").mkdir()
    monthly(folder / "private.pdf", header="结存数")
    cid = _company(http, root)
    state.update_settings({"watch_dir": str(root / "成本发票")})
    session, _, _ = pair(gateway)
    rules(gateway, [{"module": "bank", "action": "allow", "detail_level": "full"}])
    base = f"/api/v1/companies/{cid}/bank-layouts"
    ref = http.get(base+"?files=1").json()["files"][0]["file_ref"]
    options = dict(company_id=cid, file_ref=ref, detail_level="redacted")
    name = "bank_layout_preview"
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        call(gateway, session, name, file_ref=ref)
    with pytest.raises(AgentError, match="INVALID_ARGUMENTS"):
        call(gateway, session, name, **options, path="private.pdf")
    result = call(gateway, session, name, **options)
    assert not result["ok"] and "balance" in result["fields"]
    assert not any(word in json.dumps(result, ensure_ascii=False) for word in ("000123", "private", "合成", "结存数", "layout_hash"))
    assert "结存数" in json.dumps(call(gateway, session, name, file_ref=ref, company_id=cid), ensure_ascii=False)
    mapping = {**result["mapping"], "balance": 3}
    assert call(gateway, session, name, **options, mapping=mapping)["verified"]
    plan = next(key for key, p in state.company_views.bank_layouts.plans.items() if p["agent"])
    assert http.post(base, json=dict(mapping=mapping, layout_hash=plan, revision=0)).status_code == 409
    user = http.post(base+"/preview", json=dict(file_ref=ref, use_agent=True)).json()
    assert user["guessed_mapping"] == mapping and user["baseline"]["verified"]
    assert user["layout_hash"] != plan and not (root/"银行版式.json").exists()
    assert http.post(base, json=dict(mapping=mapping, layout_hash=user["layout_hash"], revision=0)).status_code == 200
    assert http.post(base+"/preview", json=dict(file_ref=ref, use_agent=True)).status_code == 422


def test_tax_calendar_tool_supports_online_cache_local_only_empty_month_and_policy(hub, monkeypatch):
    gateway, _, _ = hub
    session = pair(gateway, level="redacted")[0]
    rules(gateway, [{"module": "tax_kb", "action": "allow", "detail_level": "redacted"}])
    fetches = []

    def fake_calendar(month, region_code="000000"):
        fetches.append((month, region_code))
        if month == "2026-11":
            return {
                "month": month,
                "region_code": region_code,
                "region_label": "江苏省" if region_code == "320000" else "全国",
                "status": "unannounced",
                "notice": f"{month} 官方办税日历暂未公布或为空，请以主管税务机关当期通知为准（不可视作无需申报）。",
                "items": [],
                "source_url": "https://12366.chinatax.gov.cn/bsfw/calendar/main",
            }
        return {
            "month": month,
            "region_code": region_code,
            "region_label": "江苏省",
            "status": "available",
            "notice": "",
            "items": [{
                "calendar_id": "20261201",
                "tax_item": "增值税及附加税费",
                "start_date": "2026-12-01",
                "end_date": "2026-12-15",
                "authority_code": "132000000",
                "authority_name": "国家税务总局江苏省税务局",
                "note": "按月申报",
            }],
            "source_url": "https://12366.chinatax.gov.cn/bsfw/calendar/main",
        }

    monkeypatch.setattr(gateway.tax_kb.provider, "fetch_calendar", fake_calendar)

    # Uncached local_only never triggers outbound network and honestly states unknown deadline.
    local_miss = call(gateway, session, "get_tax_calendar", detail_level="redacted", month="2026-12", region_code="320000", local_only=True)
    assert local_miss["mode"] == "offline_cache" and local_miss["items"] == [] and "不可视作无需申报" in local_miss["notice"]
    assert fetches == []

    # Online call fetches and caches; subsequent call hits cache_fresh without re-fetching.
    live = call(gateway, session, "get_tax_calendar", detail_level="redacted", month="2026-12", region_code="320000")
    assert live["mode"] == "online_live" and live["status"] == "available" and live["region_label"] == "江苏省"
    assert live["items"][0]["tax_item"] == "增值税及附加税费" and live["items"][0]["authority_name"] == "国家税务总局江苏省税务局"
    cached = call(gateway, session, "get_tax_calendar", detail_level="redacted", month="2026-12", region_code="320000", local_only=True)
    assert cached["mode"] == "cache_fresh" and cached["items"] == live["items"] and len(fetches) == 1

    # Unannounced empty month preserves honest warning notice.
    empty = call(gateway, session, "get_tax_calendar", detail_level="redacted", month="2026-11", region_code="320000")
    assert empty["status"] == "unannounced" and empty["items"] == [] and "不可视作无需申报" in empty["notice"]

    # Conflicting period argument and denied tax_kb policy both fail closed.
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        call(gateway, session, "get_tax_calendar", detail_level="redacted", month="2026-12", period="2026-12")
    with pytest.raises(AgentError, match="INVALID_ARGUMENTS"):
        call(gateway, session, "get_tax_calendar", detail_level="redacted", month="2026-13")
    rules(gateway, [{"module": "tax_kb", "action": "deny"}])
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        call(gateway, session, "get_tax_calendar", detail_level="redacted", month="2026-12")


def test_tax_tools_bind_paired_target_when_target_id_omitted_without_weakening_scope(hub, monkeypatch, tmp_path):
    gateway, _, state = hub
    session = pair(gateway, level="redacted")[0]
    rules(gateway, [{"module": "tax_kb", "action": "allow", "detail_level": "redacted"},
                    {"module": "system", "action": "allow", "detail_level": "redacted"}])
    monkeypatch.setattr(gateway.tax_kb, "calendar", lambda month, region_code="000000", *, local_only=False: {
        "month": month, "region_code": region_code, "region_label": "江苏省",
        "mode": "online", "status": "available", "notice": "", "source_url": "https://12366.chinatax.gov.cn/",
        "items": [{"calendar_id": "c1", "tax_item": "增值税", "start_date": "2026-12-01", "end_date": "2026-12-15",
                   "authority_code": "132000000", "authority_name": "江苏省税务局", "note": ""}],
    })
    # Omitting target_id on tax tools binds the authenticated pairing target cleanly.
    cal = gateway.call(session, "invoicehub.get_tax_calendar", {"month": "2026-12", "region_code": "320000", "detail_level": "redacted"})
    assert cal["region_label"] == "江苏省" and cal["items"][0]["authority_name"] == "江苏省税务局"
    # Explicitly passing a wrong target_id still fails closed with SCOPE_DENIED.
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        gateway.call(session, "invoicehub.get_tax_calendar", {"target_id": "foreign", "month": "2026-12", "detail_level": "redacted"})
    # Base tools continue to require explicit target_id.
    with pytest.raises(AgentError, match="INVALID_ARGUMENTS"):
        gateway.call(session, "invoicehub.health", {"detail_level": "redacted"})
    # Switching active watch_dir invalidates omitted target_id too (never follows active switch blindly).
    other = tmp_path / "other_watch"
    other.mkdir()
    state.update_settings({"watch_dir": str(other)})
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        gateway.call(session, "invoicehub.get_tax_calendar", {"month": "2026-12", "region_code": "320000", "detail_level": "redacted"})


def test_windows_pipe_listener_close_is_race_free_and_rejects_aborted_accept(monkeypatch, tmp_path):
    import multiprocessing.connection as mp_conn
    import sys

    from invoice_hub.platform import agent_pipe

    closed_handles: list[int] = []
    set_events: set[int] = set()
    next_id = iter(range(100, 200))

    class FakeOverlap:
        def __init__(self, event_id: int, err: int = 0) -> None:
            self.event = event_id
            self.err = err
            self.cancelled = False
            self.drained = False

        def cancel(self) -> None:
            self.cancelled = True

        def GetOverlappedResult(self, _wait: bool) -> tuple[int, int]:  # noqa: N802 - winapi contract
            self.drained = True
            return (0, 995 if self.cancelled else self.err)

    overlaps: list[FakeOverlap] = []
    accept_mode = {"kind": "race_close"}

    class FakeWinApi:
        ERROR_NO_DATA = 232
        INFINITE = 0xFFFFFFFF
        WAIT_OBJECT_0 = 0

        @staticmethod
        def CreateEventW(attrs, manual, initial, name):
            assert attrs == 0 and manual is True and initial is False and name is None
            return next(next_id)

        @staticmethod
        def SetEvent(handle: int):
            set_events.add(handle)

        @staticmethod
        def CloseHandle(handle: int):
            closed_handles.append(handle)

        @staticmethod
        def ConnectNamedPipe(_handle: int, overlapped: bool = True):
            assert overlapped is True
            if accept_mode["kind"] == "race_close":
                # Simulate close() racing right before WaitForMultipleObjects begins.
                listener.close()
                ov = FakeOverlap(next(next_id))
            elif accept_mode["kind"] == "aborted":
                ov = FakeOverlap(next(next_id), err=995)
            else:
                ov = FakeOverlap(next(next_id), err=0)
            overlaps.append(ov)
            return ov

        @staticmethod
        def WaitForMultipleObjects(handles, _wait_all, _timeout):
            if handles[1] in set_events:
                return FakeWinApi.WAIT_OBJECT_0 + 1
            return FakeWinApi.WAIT_OBJECT_0

    created: list[int] = []

    def fake_create(self):
        h = next(next_id)
        created.append(h)
        self.first = False
        return h

    monkeypatch.setitem(sys.modules, "_winapi", FakeWinApi)
    monkeypatch.setattr(mp_conn, "PipeConnection", lambda h: ("pipe", h), raising=False)
    monkeypatch.setattr(agent_pipe, "address", lambda root: r"\\.\pipe\InvoiceHub.test")
    monkeypatch.setattr(agent_pipe.PipeListener, "_create", fake_create)

    # 1. close() racing between accept() lock release and WaitForMultipleObjects cancels & frees everything.
    listener = agent_pipe.PipeListener(tmp_path)
    close_event_1 = listener._close_event
    handle_1 = created[-1]
    with pytest.raises(OSError, match="closed"):
        listener.accept()
    assert overlaps[-1].cancelled and overlaps[-1].drained
    assert handle_1 in closed_handles and close_event_1 in closed_handles
    # Second close() is a safe idempotent no-op.
    listener.close()

    # 2. close() before accept() closes initial handle & event immediately.
    listener2 = agent_pipe.PipeListener(tmp_path)
    close_event_2 = listener2._close_event
    handle_2 = created[-1]
    listener2.close()
    assert handle_2 in closed_handles and close_event_2 in closed_handles
    with pytest.raises(OSError, match="closed"):
        listener2.accept()

    # 3. GetOverlappedResult returning non-zero winerror (995) never wraps handle as PipeConnection.
    accept_mode["kind"] = "aborted"
    listener3 = agent_pipe.PipeListener(tmp_path)
    handle_3 = created[-1]
    with pytest.raises(OSError, match="winerror 995"):
        listener3.accept()
    assert handle_3 in closed_handles
    listener3.close()

    # 4. Normal accept wraps connected handle, prepares standby instance, and close() frees standby & event.
    accept_mode["kind"] = "ok"
    listener4 = agent_pipe.PipeListener(tmp_path)
    close_event_4 = listener4._close_event
    handle_4 = created[-1]
    accepted = listener4.accept()
    assert accepted == ("pipe", handle_4)
    standby_4 = created[-1]
    assert standby_4 != handle_4
    listener4.close()
    assert standby_4 in closed_handles and close_event_4 in closed_handles


def test_pipe_channel_close_cancels_io_and_unblocks_receive(monkeypatch):
    from invoice_hub.mcp.transport import Channel
    from invoice_hub.platform import agent_pipe

    cancelled: list[int] = []
    closed = threading.Event()
    entered_poll = threading.Event()

    class FakePipeConnection:
        def fileno(self) -> int:
            return 777

        def poll(self, timeout: float) -> bool:
            assert timeout <= 0.25
            entered_poll.set()
            return closed.wait(timeout)

        def recv_bytes(self, _limit: int) -> bytes:
            raise AssertionError("recv_bytes must not run after close()")

        def close(self) -> None:
            closed.set()

    monkeypatch.setattr(agent_pipe, "cancel_io", cancelled.append)
    channel = Channel(FakePipeConnection(), pipe=True)
    outcome: list[BaseException] = []

    def reader() -> None:
        try:
            channel.receive()
        except BaseException as exc:  # noqa: BLE001
            outcome.append(exc)

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    assert entered_poll.wait(timeout=2)
    started = time.monotonic()
    channel.close()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert time.monotonic() - started < 1.0
    assert cancelled == [777]
    assert len(outcome) == 1 and isinstance(outcome[0], EOFError)


def test_windows_pipe_connect_uses_integer_null_and_retries_busy(monkeypatch, tmp_path):
    import sys
    from types import ModuleType, SimpleNamespace

    from invoice_hub.mcp import transport as transport_mod
    from invoice_hub.platform import agent_pipe

    calls: list[tuple] = []
    attempts = {"create": 0}

    def fake_wait(name: str, timeout: int) -> None:
        calls.append(("WaitNamedPipe", name, timeout))

    def fake_create(name, access, share, sa, disp, flags, template):
        assert isinstance(sa, int) and sa == 0
        assert isinstance(template, int) and template == 0
        attempts["create"] += 1
        if attempts["create"] == 1:
            err = OSError("pipe busy")
            err.winerror = 231
            raise err
        calls.append(("CreateFile", name, access, share, sa, disp, flags, template))
        return 888

    def fake_set_state(handle, mode, max_count, collect_timeout):
        calls.append(("SetNamedPipeHandleState", handle, mode, max_count, collect_timeout))

    fake_winapi = SimpleNamespace(
        GENERIC_READ=0x80000000,
        GENERIC_WRITE=0x40000000,
        NULL=0,
        OPEN_EXISTING=3,
        FILE_FLAG_OVERLAPPED=0x40000000,
        ERROR_SEM_TIMEOUT=121,
        ERROR_PIPE_BUSY=231,
        PIPE_READMODE_MESSAGE=2,
        WaitNamedPipe=fake_wait,
        CreateFile=fake_create,
        SetNamedPipeHandleState=fake_set_state,
    )

    class FakePipeConnection:
        def __init__(self, handle: int):
            self.handle = handle
            self.closed = False

        def close(self) -> None:
            self.closed = True

    fake_mp_conn = ModuleType("multiprocessing.connection")
    fake_mp_conn.PipeConnection = FakePipeConnection  # type: ignore[attr-defined]
    verified: list[tuple] = []

    monkeypatch.setattr(transport_mod.os, "name", "nt")
    monkeypatch.setitem(sys.modules, "_winapi", fake_winapi)
    monkeypatch.setitem(sys.modules, "multiprocessing.connection", fake_mp_conn)
    monkeypatch.setattr(agent_pipe, "address", lambda root: r"\\.\pipe\InvoiceHub.agent.test")
    monkeypatch.setattr(agent_pipe, "verify_peer", lambda conn, *, server: verified.append((conn.handle, server)))

    channel = transport_mod.connect(tmp_path)
    assert channel.pipe is True
    assert channel.connection.handle == 888
    assert attempts["create"] == 2
    assert verified == [(888, True)]
    assert ("SetNamedPipeHandleState", 888, 2, None, None) in calls
