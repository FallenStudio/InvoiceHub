"""TAX-01 K1.5 global interpretation notes & put_insight verification. Zero real network or trash pollution."""
import json
import os
import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.services.tax_kb import TaxKnowledgeError, TaxKnowledgeService
from invoice_hub.services.tax_kb_providers import OfficialWhitelistProvider
from invoice_hub.storage.tax_kb_notes import (
    NOTE_SCHEMA,
    TaxKnowledgeNoteError,
    TaxKnowledgeNotesStore,
    parse_note_markdown,
)

FGK = "https://fgk.chinatax.gov.cn"


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    real_connect = socket.socket.connect

    def refuse(*_args, **_kwargs):
        raise AssertionError("tests must not touch the network")

    def refuse_connect(self, address):
        # Windows asyncio/anyio socketpair() connects loopback sockets internally.
        if os.name == "nt" and isinstance(address, tuple) and address and address[0] in {"127.0.0.1", "::1"}:
            return real_connect(self, address)
        raise AssertionError("tests must not touch the network")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse_connect)


class Companies:
    def __init__(self, broken=False):
        self.broken = broken

    def list_companies(self):
        if self.broken:
            raise OSError("registry broken")
        return {"companies": [{"name": "示例贸易有限公司"}]}


def _seed_doc(service: TaxKnowledgeService, key: str = "vat-19", content_md: str = "第一条 月销售额10万元以下免征增值税。"):
    row = service.cache.upsert(
        {
            "external_key": f"{FGK}/seed/{key}.html",
            "raw_url": f"{FGK}/seed/{key}.html",
            "authority_level": "A_STATUTE",
            "source_type": "REGULATION",
            "doc_no": "财政部 税务总局公告2099年第19号",
            "doc_no_norm": "财税2099第19号",
            "title": "关于小规模纳税人增值税政策的合成公告",
            "issuer": "财政部 税务总局",
            "publish_date": "2099-01-01",
            "effective_status": "VALID",
            "content_md": content_md,
            "tax_tags": ["增值税", "小规模纳税人"],
        },
        "curated_seed",
    )
    return row["doc_key"]


def test_notes_store_frontmatter_path_safety_and_cas(tmp_path):
    trashed = []
    store = TaxKnowledgeNotesStore(
        tmp_path / "notes",
        now=lambda: datetime(2099, 1, 10, 8, 0, tzinfo=UTC),
        trash_fn=lambda p: trashed.append(p.name) or "trashed",
    )

    with pytest.raises(TaxKnowledgeNoteError) as bad_id:
        store.create_note({"note_id": "../escape", "title": "t", "body_md": "b"})
    assert bad_id.value.code == "TAX_KB_NOTE_ID_INVALID"

    with pytest.raises(TaxKnowledgeNoteError) as bad_fm:
        parse_note_markdown("# no frontmatter")
    assert bad_fm.value.code == "TAX_KB_NOTE_INVALID"

    created = store.create_note({
        "note_id": "vat-rule-summary",
        "title": "小规模月度免税汇总",
        "body_md": "## 要点\n- 适用条件 [依据：第一条]",
        "tax_tags": ["增值税", "小规模纳税人"],
        "related_docs": [{"doc_id": "a" * 24, "doc_no": "公告2099年第19号"}],
    })
    assert created["schema"] == NOTE_SCHEMA and created["revision"] == 1
    assert (tmp_path / "notes" / "vat-rule-summary.md").is_file()

    # Duplicate note_id fails with 409.
    with pytest.raises(TaxKnowledgeNoteError) as dup:
        store.create_note({"note_id": "vat-rule-summary", "title": "dup", "body_md": "dup"})
    assert dup.value.status_code == 409

    # Wrong revision fails with 409; correct revision increments.
    with pytest.raises(TaxKnowledgeNoteError) as conflict:
        store.update_note("vat-rule-summary", {"revision": 99, "review_status": "human_reviewed"})
    assert conflict.value.code == "TAX_KB_NOTE_REVISION_CONFLICT" and conflict.value.status_code == 409

    updated = store.update_note("vat-rule-summary", {"revision": 1, "review_status": "human_reviewed"})
    assert updated["revision"] == 2 and updated["review_status"] == "human_reviewed"

    # Symlink escape rejected.
    outside = tmp_path / "outside.md"
    outside.write_text("---\nschema: invoicehub.tax_kb.note/1\ntitle: bad\n---\n\nx\n", encoding="utf-8")
    link_path = tmp_path / "notes" / "evil-link.md"
    os.symlink(outside, link_path)
    with pytest.raises(TaxKnowledgeNoteError) as sym_err:
        store.get_note("evil-link")
    assert sym_err.value.code == "TAX_KB_NOTE_PATH_UNSAFE"
    link_path.unlink()

    # Corrupt existing file must not be overwritten.
    (tmp_path / "notes" / "vat-rule-summary.md").write_text("corrupt-raw-without-frontmatter", encoding="utf-8")
    with pytest.raises(TaxKnowledgeNoteError) as corrupt_err:
        store.update_note("vat-rule-summary", {"revision": 2, "title": "overwrite"})
    assert corrupt_err.value.code == "TAX_KB_NOTE_CORRUPT"

    deleted = store.delete_note("vat-rule-summary")
    assert deleted == {"note_id": "vat-rule-summary", "method": "trashed"}
    assert trashed == ["vat-rule-summary.md"]


def test_global_notes_survive_cache_clear_enforce_zero_pii_and_detect_stale_refs(tmp_path):
    service = TaxKnowledgeService(
        tmp_path / "tax_kb" / "cache.sqlite",
        Companies(),
        now=lambda: datetime(2099, 1, 10, tzinfo=UTC),
        note_trash_fn=lambda path: path.unlink() or "deleted",
    )
    doc_id = _seed_doc(service)

    # PII guard rejects company name, tax ID, and business amount into global notes.
    for bad_body in ("给示例贸易做优惠梳理", "税号 91310000MA1FL0000X 适用口径", "月收入 ¥150000.00 免税"):
        with pytest.raises(TaxKnowledgeError) as caught:
            service.create_note({"title": "测试笔记", "body_md": bad_body})
        assert caught.value.code == "TAX_KB_QUERY_PII" and caught.value.status_code == 422

    broken = TaxKnowledgeService(
        tmp_path / "broken" / "cache.sqlite",
        Companies(broken=True),
        note_trash_fn=lambda path: path.unlink() or "deleted",
    )
    with pytest.raises(TaxKnowledgeError) as guard_err:
        broken.create_note({"title": "普通标题", "body_md": "普通正文"})
    assert guard_err.value.code == "TAX_KB_GUARD_UNAVAILABLE" and guard_err.value.status_code == 503

    # Create note by pasting raw Markdown with Frontmatter + pin_related_docs.
    raw_md = "\n".join([
        "---",
        "schema: invoicehub.tax_kb.note/1",
        "note_id: pasted-vat-note",
        "title: 粘贴的小规模免税口径笔记",
        "author_kind: external_agent",
        "agent_source: codex",
        "review_status: ai_draft",
        'tax_tags: ["增值税"]',
        "related_docs:",
        f"  - doc_id: {doc_id}",
        "---",
        "",
        "## 执行口诀",
        "",
        "- 月销售额不超 10 万免征 [依据：第一条]",
    ])
    created = service.create_note({"raw_markdown": raw_md, "pin_related_docs": True})
    assert created["note_id"] == "pasted-vat-note"
    assert created["stale_count"] == 0
    assert service.document(doc_id)["document"]["pinned"] is True

    # Clearing ALL cache (even keep_pinned=False) MUST preserve global .md notes.
    service.clear(keep_pinned=False)
    assert service.cache.stats()["document_count"] == 0
    assert service.list_notes()["total"] == 1
    assert service.get_note("pasted-vat-note")["title"] == "粘贴的小规模免税口径笔记"

    missing = service.get_note("pasted-vat-note")["stale_refs"][0]
    assert missing["current_effective_status"] is None and "无法核对" in missing["reasons"][0]

    # Re-seed with updated original text hash -> stale_refs triggers immediately.
    _seed_doc(service, content_md="第一条 月销售额20万元以下免征增值税（已修订）。")
    stale_note = service.get_note("pasted-vat-note")
    assert stale_note["stale_count"] == 1
    assert "正文内容哈希已更新" in stale_note["stale_refs"][0]["reasons"]
    assert service.list_notes(stale_only=True)["total"] == 1


def test_k15_http_routes_put_insight_notes_crud_and_same_origin(tmp_path, monkeypatch):
    monkeypatch.setattr(BackgroundSyncService, "run_background_diagnostics", lambda *a, **k: None)
    config = tmp_path / "fixture.json"
    config.write_text(json.dumps({"watch_dir": "empty", "runtime_dir": "runtime"}), encoding="utf-8")
    app = create_app(tmp_path, config_path=str(config))
    service: TaxKnowledgeService = app.state.tax_kb
    service.notes._trash_fn = lambda path: path.unlink() or "deleted"
    service.provider = OfficialWhitelistProvider(znhd_enabled=False)

    doc_id = _seed_doc(service)
    evil = {"Origin": "https://evil.example"}

    with TestClient(app) as client:
        assert client.put(f"/api/v1/tax-kb/documents/{doc_id}/insight", json={}, headers=evil).status_code == 403
        assert client.post("/api/v1/tax-kb/notes", json={}, headers=evil).status_code == 403

        # Forged clause_ref rejected with 422.
        forged = {
            "one_sentence": "一句话要点",
            "applicability_checklist": ["前提一"],
            "action_steps": [{"text": "执行步骤", "clause_ref": "第九十九条不存在"}],
            "pitfalls": [],
            "cpa_notes": [],
            "review_status": "ai_draft",
            "model_version": "m",
            "prompt_version": "p",
        }
        bad = client.put(f"/api/v1/tax-kb/documents/{doc_id}/insight", json=forged)
        assert bad.status_code == 422 and bad.json()["detail"]["code"] == "TAX_KB_CLAUSE_REF_MISSING"

        valid = {
            **forged,
            "action_steps": [{"text": "核对免征门槛", "clause_ref": "第一条"}],
            "review_status": "human_reviewed",
            "pin_document": True,
        }
        ok = client.put(f"/api/v1/tax-kb/documents/{doc_id}/insight", json=valid)
        assert ok.status_code == 200
        assert ok.json()["insight"]["review_status"] == "human_reviewed"
        assert ok.json()["document"]["pinned"] is True

        # Notes CRUD over HTTP.
        res_post = client.post(
            "/api/v1/tax-kb/notes",
            json={
                "note_id": "http-note-1",
                "title": "HTTP 创建的实务笔记",
                "body_md": "结论 [依据：第一条]",
                "tax_tags": ["增值税"],
                "related_docs": [{"doc_id": doc_id}],
            },
        )
        assert res_post.status_code == 200
        assert res_post.json()["revision"] == 1
        assert client.get("/api/v1/tax-kb/notes", params={"doc_id": doc_id}).json()["total"] == 1

        res_put = client.put(
            "/api/v1/tax-kb/notes/http-note-1",
            json={"revision": 1, "review_status": "human_reviewed"},
        )
        assert res_put.status_code == 200 and res_put.json()["revision"] == 2
        assert client.put("/api/v1/tax-kb/notes/http-note-1", json={"revision": 1}).status_code == 409

        # Content-type / Origin checks on delete.
        assert client.delete("/api/v1/tax-kb/notes/http-note-1", headers=evil).status_code == 403
        res_del = client.delete("/api/v1/tax-kb/notes/http-note-1")
        assert res_del.status_code == 200 and res_del.json()["note_id"] == "http-note-1"
        assert client.get("/api/v1/tax-kb/notes/http-note-1").status_code == 404
        assert Path(tmp_path / "runtime" / "local_state" / "tax_kb" / "notes" / "http-note-1.md").exists() is False


def test_rest_yaml_and_mcp_json_notes_are_mutually_interoperable_and_keep_receipts(tmp_path):
    from invoice_hub.storage.tax_kb_notes import TaxKnowledgeNotes

    service = TaxKnowledgeService(
        tmp_path / "tax_kb" / "cache.sqlite",
        companies=Companies(),
        provider=OfficialWhitelistProvider(znhd_enabled=False),
    )
    doc_id = _seed_doc(service)
    mcp_notes = TaxKnowledgeNotes(
        tmp_path / "tax_kb" / "notes",
        companies=Companies(),
        cache=service.cache,
    )

    # 1. Note committed via MCP JSON frontmatter is immediately readable & editable via REST/Vue YAML store,
    #    and preserves its approval receipt across UI edits.
    approval_id = "a" * 32
    proposal = mcp_notes.propose(
        note_id="interop-mcp-note",
        title="MCP 提案笔记",
        content_md="按第一条执行 [依据：第一条]",
        related_docs=[{"doc_id": doc_id}],
        tax_tags=["增值税"],
    )
    mcp_notes.commit(proposal, approval_id=approval_id)

    listed = service.list_notes(doc_id=doc_id)
    assert listed["total"] == 1 and listed["items"][0]["note_id"] == "interop-mcp-note"
    updated = service.update_note("interop-mcp-note", {"revision": 1, "review_status": "human_reviewed"})
    assert updated["revision"] == 2 and updated["review_status"] == "human_reviewed"
    assert mcp_notes.has_approval_receipt(approval_id) is True

    # 2. Note created via REST/Vue YAML frontmatter is immediately readable & searchable via MCP TaxKnowledgeNotes.
    service.create_note({
        "note_id": "interop-ui-note",
        "title": "页面手建笔记",
        "body_md": "页面手建正文 [依据：第一条]",
        "tax_tags": ["增值税"],
        "related_docs": [{"doc_id": doc_id}],
    })
    fetched = mcp_notes.get("interop-ui-note")
    assert fetched["metadata"]["title"] == "页面手建笔记"
    assert fetched["stale_refs"] == []
    assert any(item["note_id"] == "interop-ui-note" for item in mcp_notes.list(doc_id=doc_id)["items"])


def test_company_notes_are_archived_in_company_folder_and_isolated(tmp_path):
    roots = {"a": tmp_path / "公司甲", "b": tmp_path / "公司乙"}
    for root in roots.values():
        root.mkdir()

    class CompanyRoots:
        def list_companies(self):
            return {"companies": [{"name": "甲公司"}, {"name": "乙公司"}]}

        def get_company(self, company_id):
            if company_id not in roots:
                raise ValueError("missing")
            return {"company": {"id": company_id, "name": "甲公司" if company_id == "a" else "乙公司",
                                "root_path": str(roots[company_id]), "root_status": "present"}}

    service = TaxKnowledgeService(
        tmp_path / "tax_kb" / "cache.sqlite", CompanyRoots(),
        now=lambda: datetime(2099, 1, 10, tzinfo=UTC),
        note_trash_fn=lambda path: path.unlink() or "deleted",
    )
    doc_id = _seed_doc(service)

    # Company notes may carry that company's own name/tax id/amount; the global guard
    # must still reject the same text for the global notes directory.
    created = service.create_note({
        "note_id": "company-vat-rule",
        "title": "甲公司增值税口径备忘",
        "body_md": "甲公司税号 91310000MA1FL0000X，月收入 ¥150000.00 [依据：第一条]",
        "related_docs": [{"doc_id": doc_id}],
    }, company_id="a")
    assert created["note_id"] == "company-vat-rule" and created["related_docs"][0]["doc_id"] == doc_id
    assert (roots["a"] / "税务解读笔记" / "company-vat-rule.md").is_file()
    assert not (tmp_path / "tax_kb" / "notes" / "company-vat-rule.md").exists()
    assert service.list_notes(company_id="a")["total"] == 1
    assert service.list_notes()["total"] == 0

    with pytest.raises(TaxKnowledgeError) as other_company:
        service.get_note("company-vat-rule", company_id="b")
    assert other_company.value.status_code == 404
    with pytest.raises(TaxKnowledgeError) as pii:
        service.create_note({"title": "全局笔记", "body_md": "甲公司税号 91310000MA1FL0000X"})
    assert pii.value.code == "TAX_KB_QUERY_PII"

    updated = service.update_note("company-vat-rule", {"revision": 1, "review_status": "human_reviewed"}, company_id="a")
    assert updated["revision"] == 2
    with pytest.raises(TaxKnowledgeError) as conflict:
        service.update_note("company-vat-rule", {"revision": 1}, company_id="a")
    assert conflict.value.status_code == 409

    service.clear(keep_pinned=False)
    assert service.get_note("company-vat-rule", company_id="a")["review_status"] == "human_reviewed"

    with pytest.raises(TaxKnowledgeError):
        service.create_note({"note_id": "../escape", "title": "x", "body_md": "y"}, company_id="a")

    deleted = service.delete_note("company-vat-rule", company_id="a")
    assert deleted["note_id"] == "company-vat-rule"
    assert not (roots["a"] / "税务解读笔记" / "company-vat-rule.md").exists()


def test_company_notes_http_routes_are_company_scoped(tmp_path, monkeypatch):
    monkeypatch.setattr(BackgroundSyncService, "run_background_diagnostics", lambda *a, **k: None)
    config = tmp_path / "fixture.json"
    config.write_text(json.dumps({"watch_dir": "empty", "runtime_dir": "runtime"}), encoding="utf-8")
    app = create_app(tmp_path, config_path=str(config))

    company_dir = tmp_path / "公司甲"
    company_dir.mkdir()
    with TestClient(app) as client:
        created = client.post("/api/v1/companies", json={"name": "公司甲", "root_dir": str(company_dir), "revision": 0})
        assert created.status_code == 200, created.text
        company_id = created.json()["company"]["id"]
        base = f"/api/v1/companies/{company_id}/tax-kb/notes"
        response = client.post(base, json={"note_id": "co-http-1", "title": "公司甲笔记", "body_md": "公司甲税号 91310000MA1FL0000X"})
        assert response.status_code == 200, response.text
        assert response.json()["note_id"] == "co-http-1"
        assert (company_dir / "税务解读笔记" / "co-http-1.md").is_file()
        assert client.get(base).json()["total"] == 1
        assert client.get(f"{base}/co-http-1").json()["title"] == "公司甲笔记"
        # The global notes list remains isolated from the company folder.
        assert client.get("/api/v1/tax-kb/notes").json()["total"] == 0
        assert client.post("/api/v1/companies/co_missing/tax-kb/notes", json={"title": "x", "body_md": "y"}).status_code == 404
        # Duplicate JSON keys are rejected on note write routes.
        dup = client.post(
            base,
            content=b'{"title":"a","title":"b","body_md":"ok"}',
            headers={"content-type": "application/json"},
        )
        assert dup.status_code == 400


def test_company_notes_block_readonly_source_share_lock_and_forbid_unlink_fallback(tmp_path, monkeypatch):
    from invoice_hub.services.company_registry import CompanyRegistryError

    root = tmp_path / "公司甲"
    root.mkdir()

    class Companies:
        def list_companies(self):
            return {"companies": [{"id": "a", "name": "甲公司"}]}

        def get_company(self, company_id):
            if company_id != "a":
                raise ValueError("missing")
            return {"company": {"id": "a", "name": "甲公司", "root_path": str(root), "root_status": "present"}}

    class ReadonlyViews:
        def __init__(self):
            self.remote = True

        def require_local_source(self, company_id):
            if self.remote:
                raise CompanyRegistryError("COMPANY_SOURCE_READ_ONLY", "只读服务器来源禁止写入。", status_code=409)

    views = ReadonlyViews()
    service = TaxKnowledgeService(
        tmp_path / "tax_kb" / "cache.sqlite",
        Companies(),
        company_views=views,
        now=lambda: datetime(2099, 1, 10, tzinfo=UTC),
    )
    doc_id = _seed_doc(service)

    # Server read-only bound company must be rejected even when local root_status == present.
    with pytest.raises(TaxKnowledgeError) as ro:
        service.create_note({"title": "t", "body_md": "b", "related_docs": [{"doc_id": doc_id}], "pin_related_docs": True}, company_id="a")
    assert ro.value.status_code == 409 and ro.value.code == "TAX_KB_COMPANY_SOURCE_READONLY"
    assert not (root / "税务解读笔记").exists()
    # Failed write must not prematurely pin related_docs in global cache.
    assert not service.cache.by_doc_keys([doc_id])[doc_id]["cache_pinned"]

    # Empty string company_id must never fall back to global while skipping PII checks.
    with pytest.raises(TaxKnowledgeError) as empty_cid:
        service.create_note({"title": "甲公司", "body_md": "甲公司税号 91310000MA1FL0000X"}, company_id="")
    assert empty_cid.value.status_code == 404

    views.remote = False
    # Repeated lookups reuse the same store instance (shared RLock).
    assert service._company_notes_store("a") is service._company_notes_store("a")

    created = service.create_note({
        "note_id": "co-lock-note",
        "title": "甲公司笔记",
        "body_md": "甲公司内部记录",
        "review_status": "human_reviewed",
        "related_docs": [{"doc_id": doc_id}],
        "pin_related_docs": True,
    }, company_id="a")
    assert "本公司解读笔记" in created["review_label"]
    assert service.cache.by_doc_keys([doc_id])[doc_id]["cache_pinned"]

    # Delete CAS rejects stale revision.
    with pytest.raises(TaxKnowledgeError) as stale_del:
        service.delete_note("co-lock-note", company_id="a", expected_revision=99)
    assert stale_del.value.status_code == 409 and stale_del.value.code == "TAX_KB_NOTE_REVISION_CONFLICT"

    # Company-folder deletion must refuse permanent unlink fallback when OS trash fails.
    import invoice_hub.storage.tax_kb_notes as notes_mod

    monkeypatch.setattr(notes_mod, "move_to_trash", lambda _p: (_ for _ in ()).throw(OSError("no trash")))
    with pytest.raises(TaxKnowledgeError) as no_trash:
        service.delete_note("co-lock-note", company_id="a", expected_revision=1)
    assert no_trash.value.status_code == 409 and no_trash.value.code == "TAX_KB_NOTE_TRASH_UNAVAILABLE"
    assert (root / "税务解读笔记" / "co-lock-note.md").is_file()


def test_company_notes_reject_dangling_symlink_dir(tmp_path):
    root = tmp_path / "公司乙"
    root.mkdir()
    (root / "税务解读笔记").symlink_to(tmp_path / "nonexistent-target")

    class Companies:
        def list_companies(self):
            return {"companies": [{"id": "b", "name": "乙公司"}]}

        def get_company(self, company_id):
            return {"company": {"id": company_id, "name": "乙公司", "root_path": str(root), "root_status": "present"}}

    service = TaxKnowledgeService(tmp_path / "tax_kb" / "cache.sqlite", Companies())
    with pytest.raises(TaxKnowledgeError) as read_err:
        service.list_notes(company_id="b")
    assert read_err.value.code == "TAX_KB_NOTE_PATH_UNSAFE"
    with pytest.raises(TaxKnowledgeError) as write_err:
        service.create_note({"title": "x", "body_md": "y"}, company_id="b")
    assert write_err.value.code == "TAX_KB_NOTE_PATH_UNSAFE"
