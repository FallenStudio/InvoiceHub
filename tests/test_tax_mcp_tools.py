"""TAX-02 MCP contracts and globally stored proposal safeguards."""
from datetime import UTC, datetime

import pytest

from invoice_hub.mcp.tools import MODELS, catalogue
from invoice_hub.storage.tax_kb_cache import (
    TaxKnowledgeCache,
    TaxKnowledgeCacheError,
    clean_insight,
)
from invoice_hub.storage.tax_kb_notes import TaxKnowledgeNotes, TaxNoteError


class Companies:
    def list_companies(self):
        return {"companies": [{"name": "Synthetic Example LLC"}]}


def law(key, **changes):
    return {
        "raw_url": f"https://fgk.chinatax.gov.cn/synthetic/{key}",
        "authority_level": "A_STATUTE",
        "source_type": "REGULATION",
        "issuer": "Synthetic Tax Authority",
        "title": f"Synthetic law {key}",
        "doc_no": f"Synthetic Notice {key}",
        "content_md": "第一条 合成条款。\n\n第二条 合成例外。",
        "tax_tags": ["增值税"],
        "publish_date": "2026-01-01",
    } | changes


def make_notes(tmp_path):
    cache = TaxKnowledgeCache(tmp_path / "cache.sqlite", now=lambda: datetime(2026, 12, 9, tzinfo=UTC))
    return TaxKnowledgeNotes(tmp_path / "notes", companies=Companies(), cache=cache), cache


def test_tax_tool_catalogue_keeps_reading_separate_from_approval_writes():
    names = {item["name"]: item for item in catalogue()}
    assert {"invoicehub.search_tax_kb", "invoicehub.get_tax_policy_full", "invoicehub.get_tax_calendar",
            "invoicehub.get_company_tax_profile", "invoicehub.explain_tax_estimate",
            "invoicehub.list_tax_notes", "invoicehub.get_tax_note",
            "invoicehub.propose_tax_insight", "invoicehub.propose_tax_note"} <= names.keys()
    assert names["invoicehub.get_tax_policy_full"]["annotations"]["readOnlyHint"] is True
    assert names["invoicehub.get_tax_calendar"]["annotations"]["readOnlyHint"] is True
    assert names["invoicehub.propose_tax_note"]["annotations"]["readOnlyHint"] is False
    assert "approve" not in MODELS["invoicehub.propose_tax_note"].model_fields
    cal_fields = MODELS["invoicehub.get_tax_calendar"].model_fields
    assert cal_fields["month"].is_required()
    assert cal_fields["region_code"].default == "000000"
    assert cal_fields["local_only"].default is False


def test_long_policy_body_is_preserved_and_clause_refs_are_exactly_checked(tmp_path):
    notes, cache = make_notes(tmp_path)
    body = "第一条 " + ("合成原文。" * 40000)
    row = cache.upsert(law("long", content_md=body), "curated_seed")
    assert cache.document(row["doc_key"], touch=False)["document"]["content_md"] == body
    valid = {"one_sentence": "合成摘要", "model_version": "synthetic", "prompt_version": "synthetic", "action_steps": [{"text": "检查条款", "clause_ref": "第一条"}]}
    assert clean_insight(valid, body)["action_steps_json"]
    with pytest.raises(TaxKnowledgeCacheError) as missing:
        clean_insight({"one_sentence": "合成摘要", "model_version": "synthetic", "prompt_version": "synthetic", "action_steps": [{"text": "检查条款", "clause_ref": "第一条（改写）"}]}, body)
    assert missing.value.code == "TAX_KB_CLAUSE_REF_MISSING"
    assert notes.list()["items"] == []


def test_note_proposal_is_not_written_until_commit_and_uses_revision_cas(tmp_path):
    notes, cache = make_notes(tmp_path)
    row = cache.upsert(law("base"), "curated_seed")
    proposal = notes.propose(note_id="synthetic-notes", title="合成笔记", content_md="仅引用公开资料。",
                             related_docs=[{"doc_id": row["doc_key"]}], expected_revision=0)
    assert not list(notes.root.glob("*.md"))
    assert notes.commit(proposal)["metadata"]["revision"] == 1
    with pytest.raises(TaxNoteError) as stale:
        notes.propose(note_id="synthetic-notes", title="旧版", content_md="公开摘要。", related_docs=[], expected_revision=0)
    assert stale.value.code == "TAX_NOTE_STALE_REVISION"


def test_note_approval_rechecks_pii_and_revision_graph_and_rejects_unsafe_ids(tmp_path):
    notes, cache = make_notes(tmp_path)
    row = cache.upsert(law("base"), "curated_seed")
    with pytest.raises(TaxNoteError) as pii:
        notes.propose(note_id="synthetic-notes", title="合成笔记", content_md="Synthetic Example LLC 内部业务摘要。", related_docs=[])
    assert pii.value.code == "TAX_NOTE_PII_REJECTED"
    for note_id in ("../outside", "UPPER", "a"):
        with pytest.raises(TaxNoteError):
            notes.propose(note_id=note_id, title="标题", content_md="公开摘要。", related_docs=[])

    proposal = notes.propose(note_id="synthetic-notes", title="待审批", content_md="公开摘要。",
                             related_docs=[{"doc_id": row["doc_key"]}], expected_revision=0)
    cache.upsert(law("amendment", relations=[{"relation_type": "AMENDS",
        "to_raw_url": "https://fgk.chinatax.gov.cn/synthetic/base", "affected_clauses": "第一条"}]), "curated_seed")
    with pytest.raises(TaxNoteError) as stale_ref:
        notes.commit(proposal)
    assert stale_ref.value.code == "TAX_NOTE_STALE_REFERENCE"
    assert not list(notes.root.glob("*.md"))


def test_note_proposal_rejects_invalid_revision_and_tags(tmp_path):
    notes, _cache = make_notes(tmp_path)
    with pytest.raises(TaxNoteError, match="敏感"):
        notes.propose(note_id="synthetic-notes", title="标题", content_md="正文。", related_docs=[],
                      tax_tags=["Synthetic Example LLC"])
    for extras in ({"expected_revision": True}, {"tax_tags": [None]}):
        with pytest.raises(TaxNoteError):
            notes.propose(note_id="synthetic-notes", title="标题", content_md="正文。", related_docs=[], **extras)


def test_insight_approval_receipt_is_atomic_and_idempotent(tmp_path):
    _notes, cache = make_notes(tmp_path)
    row = cache.upsert(law("receipt"), "curated_seed")
    raw = {"one_sentence": "合成摘要", "model_version": "synthetic", "prompt_version": "synthetic",
           "action_steps": [{"text": "检查条款", "clause_ref": "第一条"}]}
    approval_id = "c" * 32

    saved = cache.put_insight_for_approval(row["doc_key"], raw,
        expected_content_hash=row["content_hash"], approval_id=approval_id)
    assert saved["saved"] is True and saved["replayed"] is False
    assert cache.has_approval_receipt(approval_id)
    replayed = cache.put_insight_for_approval(row["doc_key"], raw,
        expected_content_hash="stale-hash", approval_id=approval_id)
    assert replayed["saved"] is True and replayed["replayed"] is True


def test_note_approval_receipt_replay_does_not_increment_revision(tmp_path):
    notes, cache = make_notes(tmp_path)
    row = cache.upsert(law("note-receipt"), "curated_seed")
    proposal = notes.propose(note_id="receipt-note", title="合成笔记", content_md="公开内容。",
        related_docs=[{"doc_id": row["doc_key"]}], expected_revision=0)
    approval_id = "d" * 32

    saved = notes.commit(proposal, approval_id=approval_id)
    assert saved["metadata"]["revision"] == 1
    assert notes.has_approval_receipt(approval_id)
    replayed = notes.commit(proposal, approval_id=approval_id)
    assert replayed["metadata"]["revision"] == 1
