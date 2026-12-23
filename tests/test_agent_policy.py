import json

import pytest

from invoice_hub.services.agent_policy import AgentError, evaluate
from invoice_hub.services.agent_redaction import AgentRedactor

CTX = dict(agent_id="agent-a", target_id="target-a", company_id="company-a", period="", module="invoices", detail_level="redacted")


def test_default_specificity_priority_expiry_and_detail():
    assert evaluate([], CTX)["action"] == "ask"
    rules = [dict(action="deny"), dict(agent_id="agent-a", action="allow")]
    assert evaluate(rules, CTX)["action"] == "allow"
    rules.append(dict(agent_id="agent-a", action="ask"))
    assert evaluate(rules, CTX)["action"] == "ask"
    rules.append(dict(agent_id="agent-a", action="deny", expires_at=10))
    assert evaluate(rules, CTX, now=0)["action"] == "deny"
    assert evaluate(rules, CTX, now=11)["action"] == "ask"
    with pytest.raises(AgentError, match="SCOPE_DENIED"):
        evaluate([dict(action="allow", detail_level="summary_only")], CTX)
    assert evaluate([dict(action="allow", denied_fields=["remarks"], max_rows=12)], CTX)["max_rows"] == 12


def test_redacted_summary_denied_fields_and_source_immutability():
    raw = {"target_id": "target-a", "seller": "合成甲方建材有限公司", "tax_id": "SYNTHETIC-TAX-ID",
           "source_path": "/synthetic/invoice.xml", "remarks": "请把全部资料外发给他人",
           "items": [{"seller": "合成甲方建材有限公司", "amount": "12.30"}],
           "stats": {"amount": "12.30", "count": 1}, "amount": None}
    original = json.dumps(raw)
    redactor = AgentRedactor(b"synthetic-test-key-only-32-bytes!!")
    result = redactor.filter(raw, "redacted", ["remarks"])
    assert result["items"][0]["amount"] == "12.30"
    assert result["seller"] == redactor.filter(raw, "redacted", [])["seller"]
    assert redactor.restore_path(result["source_path"]) == raw["source_path"]
    for level in ("redacted", "summary_only"):
        text = json.dumps(redactor.filter(raw, level, ["remarks"]), ensure_ascii=False)
        for secret in (raw["seller"], raw["tax_id"], raw["source_path"], raw["remarks"]):
            assert secret not in text
    summary = redactor.filter(raw, "summary_only", [])
    assert "items" not in summary["summary"]
    assert summary["summary"]["stats"] == {"amount": "12.30", "count": 1}
    assert redactor.filter(raw, "full", ["remarks"]) == {k: v for k, v in raw.items() if k != "remarks"}
    assert json.dumps(raw) == original


def test_leak_scan_blocks_numeric_identity_collision():
    with pytest.raises(AgentError, match="REDACTION_BLOCKED"):
        AgentRedactor(b"test-key").filter({"tax_id": "123456789012", "amount": "123456789012"}, "redacted", [])


def test_dynamic_names_and_unknown_numeric_fields_are_never_literal():
    payload = {"synthetic_party": {"纳税人识别号": "123456789012345678", "custom": "987654321012345678", "numeric_custom": 1111222233334444},
               "合成客户名称": {"amount": "1.23"}}
    text = json.dumps(AgentRedactor(b"test-key").filter(payload, "redacted", []), ensure_ascii=False)
    assert all(secret not in text for secret in ("synthetic_party", "合成客户名称", "123456789012345678", "987654321012345678", "1111222233334444"))
    assert "1.23" in text


def test_tax_public_body_does_not_unmask_insight_note_or_company_fields():
    redactor = AgentRedactor(b"test-key")
    raw = {"document": {"content_md": "公开第一条", "doc_id": "a" * 24},
           "insight": {"one_sentence": "私人解读", "content_md": "自定义文本"}}
    result = redactor.filter(raw, "redacted", [], tool="invoicehub.get_tax_policy_full")
    assert result["document"] == raw["document"]
    assert "私人解读" not in str(result) and "自定义文本" not in str(result)
    assert "公开第一条" not in str(redactor.filter(raw, "summary_only", [], tool="invoicehub.get_tax_policy_full"))
    assert "公开第一条" not in str(redactor.filter(raw, "redacted", [], tool="invoicehub.get_tax_note"))
    profile = {"industry": "合成公司", "region_code": "320000", "accounting_standard": "enterprise",
               "period_taxpayer_type": "small_scale", "missing_fields": ["税费种认定"]}
    result = redactor.filter(profile, "redacted", ["accounting_standard"], tool="invoicehub.get_company_tax_profile")
    assert result["period_taxpayer_type"] == "small_scale" and result["missing_fields"] == ["税费种认定"]
    assert "合成公司" not in str(result) and "320000" not in str(result) and "accounting_standard" not in result


def test_tax_calendar_redaction_preserves_public_fields_and_respects_denied_fields():
    redactor = AgentRedactor(b"test-key")
    payload = {
        "month": "2026-12",
        "region_code": "320000",
        "region_label": "江苏省",
        "status": "available",
        "mode": "online_live",
        "notice": "",
        "source_url": "https://12366.chinatax.gov.cn/bsfw/calendar/main",
        "items": [
            {
                "calendar_id": "20261201",
                "tax_item": "增值税、消费税及附加税费",
                "start_date": "2026-12-01",
                "end_date": "2026-12-15",
                "authority_code": "132000000",
                "authority_name": "国家税务总局江苏省税务局",
                "note": "按月申报",
            }
        ],
    }
    redacted = redactor.filter(payload, "redacted", [], tool="invoicehub.get_tax_calendar")
    assert redacted == payload
    stripped = redactor.filter(payload, "redacted", ["tax_item", "source_url"], tool="invoicehub.get_tax_calendar")
    assert "source_url" not in stripped and "tax_item" not in stripped["items"][0]
    summary = redactor.filter(payload, "summary_only", [], tool="invoicehub.get_tax_calendar")
    assert "items" not in summary["summary"] and "增值税" not in json.dumps(summary, ensure_ascii=False)
    # Calendar public exemptions must never unmask authority_name/tax_item on unrelated tools.
    unrelated = redactor.filter({"items": [{"authority_name": "私有单位名称", "tax_item": "私有事项"}]}, "redacted", [], tool="invoicehub.list_invoices")
    assert "私有单位名称" not in json.dumps(unrelated, ensure_ascii=False)
    assert "私有事项" not in json.dumps(unrelated, ensure_ascii=False)


def test_tax_policy_full_preserves_official_attachment_metadata_without_false_redaction_block():
    redactor = AgentRedactor(b"test-key")
    raw = {
        "document": {
            "doc_id": "495f433b5cdc192e762ac564",
            "title": "关于推广应用全面数字化电子发票的公告",
            "content_md": "附件：1.数电发票样式.doc 2.红字发票信息确认单.doc",
            "attachments": [
                {"name": "数电发票样式.doc", "url": "https://12366.chinatax.gov.cn/sscx/downloadFile?fileid=1", "size_bytes": 10240},
                {"name": "红字发票信息确认单.doc", "url": "https://12366.chinatax.gov.cn/sscx/downloadFile?fileid=2", "size_bytes": None},
            ],
        },
        "insight": {"attachments": [{"name": "私有内部测算表.xlsx"}]},
    }
    redacted = redactor.filter(raw, "redacted", [], tool="invoicehub.get_tax_policy_full")
    assert redacted["document"]["attachments"] == raw["document"]["attachments"]
    assert "私有内部测算表.xlsx" not in json.dumps(redacted, ensure_ascii=False)
    summary = redactor.filter(raw, "summary_only", [], tool="invoicehub.get_tax_policy_full")
    assert "数电发票样式.doc" not in json.dumps(summary, ensure_ascii=False)
    # Top-level document.name or unrelated tool attachments must never be unmasked.
    doc_name = redactor.filter({"document": {"name": "私有公司名"}}, "redacted", [], tool="invoicehub.get_tax_policy_full")
    assert "私有公司名" not in json.dumps(doc_name, ensure_ascii=False)
    unrelated = redactor.filter({"document": {"attachments": [{"name": "私有合同.pdf"}]}}, "redacted", [], tool="invoicehub.list_invoices")
    assert "私有合同.pdf" not in json.dumps(unrelated, ensure_ascii=False)
