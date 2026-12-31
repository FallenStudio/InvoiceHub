"""Isolated, synthetic localhost fixture for n1_automation_agent_e2e.mjs. Never uses local config or real HOME."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from invoice_hub.api.app import create_app
from invoice_hub.monitoring.state import MonitorState
from invoice_hub.monitoring.sync import MonitorSynchronizer
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.targets import target_profile_for
from invoice_hub.targets.companies import company_taxpayer_for

BASE_DOC_URL = "https://www.chinatax.gov.cn/chinatax/n359/c5210000/n1-e2e.html"


def _build_seed() -> dict:
    documents = [
        {
            "external_key": BASE_DOC_URL,
            "raw_url": BASE_DOC_URL,
            "authority_level": "A_STATUTE",
            "source_type": "REGULATION",
            "doc_no": "财税2099第1号",
            "doc_no_norm": "财税2099第1号",
            "title": "N1 合成增值税一般政策测试公告",
            "region_code": "000000",
            "tax_tags": ["增值税"],
            "issuer": "财政部 国家税务总局",
            "publish_date": "2099-01-01",
            "effective_from": "2099-01-01",
            "effective_to": None,
            "effective_status": "VALID",
            "pinned": False,
            "content_md": "## 第一条\n\n合成政策原文用于验证 N1 税务提案审批与只读知识库。",
        }
    ]
    canonical = json.dumps(documents, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "schema": "invoicehub.tax_kb.seed/1",
        "sha256": hashlib.sha256(canonical).hexdigest(),
        "documents": documents,
    }


def create_fixture(root: Path, runtime_root: Path | None = None):
    # Isolate HOME / XDG_CONFIG_HOME inside temporary fixture root so adapter dry-run/apply
    # NEVER touches the developer's real ~/.codex, ~/.claude, or WorkBuddy files.
    fake_home = root / "fake_home"
    (fake_home / ".workbuddy").mkdir(parents=True)
    (fake_home / ".codex").mkdir(parents=True)
    os.environ["INVOICE_HUB_DISABLE_OPEN"] = "1"
    os.environ["HOME"] = str(fake_home)
    os.environ["XDG_CONFIG_HOME"] = str(fake_home / ".config")
    os.environ["USERPROFILE"] = str(fake_home)

    company = root / "N1 合成商贸公司"
    watch = company / "成本发票"
    watch.mkdir(parents=True)
    (company / "开具发票").mkdir(parents=True)

    xml = """<?xml version="1.0" encoding="UTF-8"?>
<EInvoice><Header><InvoiceNumber>25322000000099900001</InvoiceNumber><IssueDate>2026-12-01</IssueDate>
<SellerName>合成甲供应商</SellerName><BuyerName>N1 合成商贸公司</BuyerName>
<TotalAmWithoutTax>1000.00</TotalAmWithoutTax><TotalTaxAm>130.00</TotalTaxAm>
<TotalTaxIncludedAmount>1130.00</TotalTaxIncludedAmount></Header>
<IssuItemInformation><ItemName>*金属制品*合成紧固件</ItemName><SpecMod>M8</SpecMod><MeaUnits>个</MeaUnits>
<Quantity>10</Quantity><UnPrice>100.00</UnPrice><Amount>1000.00</Amount><TaxRate>0.13</TaxRate><ComTaxAm>130.00</ComTaxAm>
<TotalTaxIncludedAmount>1130.00</TotalTaxIncludedAmount></IssuItemInformation></EInvoice>"""
    (watch / "25322000000099900001.xml").write_text(xml, encoding="utf-8")

    config = root / "fixture.json"
    config.write_text(
        json.dumps(
            {
                "watch_dir": "N1 合成商贸公司/成本发票",
                "runtime_dir": str(runtime_root.resolve()) if runtime_root else "runtime",
            }
        ),
        encoding="utf-8",
    )
    BackgroundSyncService.run_background_diagnostics = lambda *args, **kwargs: None

    app = create_app(root, config_path=str(config))
    # The temporary data root contains no launcher. Use the tested checkout for stdio only.
    app.state.agent_adapters.core = Path(__file__).resolve().parents[2]
    state = app.state.invoice_hub
    created = state.companies.create_company(
        {
            "revision": 0,
            "name": "N1 合成商贸公司",
            "root_dir": str(company),
            "taxpayer_periods": [{"effective_from": "2026-01", "taxpayer_type": "general"}],
        }
    )
    company_id = created["company"]["id"]

    profile = target_profile_for(state.config, watch)
    MonitorSynchronizer(
        MonitorState(profile, state.layout.db_path),
        repo=state.repo,
        company_taxpayer=lambda: company_taxpayer_for(state.config, watch),
        company_outbound=lambda: None,
    ).run_sync("E2E", force=True, emit_events=False, notify=False)

    app.state.tax_kb.import_seed(_build_seed())
    app.state.tax_kb.notes._trash_fn = lambda path: path.unlink() or "deleted"

    # Seed realistic Agent audit events so AgentActivityModal renders real SQLite records immediately.
    state.repo.append_event("agent.session_opened", {"agent_id": "a" * 32, "session_id": "sess_e2e_1"})
    state.repo.append_event(
        "agent.tool_called",
        {
            "agent_id": "a" * 32,
            "session_id": "sess_e2e_1",
            "tool": "invoicehub.list_invoices",
            "detail_level": "redacted",
            "argument_summary": {"fields": ["company_id", "target_id"]},
            "duration_ms": 11,
            "status_code": "OK",
        },
    )

    from invoice_hub.storage.tax_kb_cache import doc_key_for

    base_doc_id = doc_key_for(BASE_DOC_URL)

    # Fixture-only endpoint that enqueues a real agent_tax_proposal via AgentGateway so the
    # real SSE stream (agent.prompt_requested) wakes the Global Ask-Card modal in Chrome.
    @app.post("/__n1_fixture__/enqueue_tax_proposal")
    def enqueue_tax_proposal():
        gw = app.state.agent_gateway
        data = gw.store.read()
        active_agents = [aid for aid, rec in data["agents"].items() if not rec["revoked"]]
        if not active_agents:
            return {"ok": False, "error": "no paired agent"}
        aid = active_agents[0]
        rec = data["agents"][aid]
        session = {
            "id": "sess_e2e_proposal",
            "agent_id": aid,
            "token_hash": rec["token_hash"],
            "cancel": threading.Event(),
        }
        context = {
            "agent_id": aid,
            "target_id": rec["target_id"],
            "company_id": "",
            "period": "",
            "module": "tax_kb",
            "detail_level": "redacted",
            "tool": "invoicehub.propose_tax_note",
        }
        proposal = gw.tax_notes.propose(
            note_id="n1-e2e-agent-note",
            title="E2E 外部 Agent 合成税务解读",
            content_md="按第一条执行 [依据：第一条]。<script>window.__xss=1</script>",
            related_docs=[{"doc_id": base_doc_id}],
            tax_tags=["增值税"],
        )
        res = gw._create_tax_proposal(
            session,
            context,
            proposal,
            lambda rid: gw.tax_notes.commit(proposal, approval_id=rid),
            policy_revision=data["revision"],
        )
        return {"ok": True, **res}

    return app, company_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    # On macOS, /var and /tmp are symlinks and /var/folders/... exceeds the 104-byte AF_UNIX limit.
    # Use real /private/tmp with a short prefix so AgentGateway binds gateway.sock cleanly.
    temp_base = "/private/tmp" if Path("/private/tmp").is_dir() else None
    with TemporaryDirectory(prefix="ih-n1-", dir=temp_base) as temporary, TemporaryDirectory(
        prefix="ih-rt-", dir=temp_base
    ) as short_runtime:
        root = (args.root or Path(temporary)).resolve()
        if any(root.iterdir()):
            parser.error("Fixture root must be an empty temporary directory")
        app, company_id = create_fixture(root, runtime_root=Path(short_runtime))
        print(json.dumps({"company_id": company_id, "port": args.port}), flush=True)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
