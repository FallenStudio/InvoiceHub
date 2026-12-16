"""TAX-01 K1 public tax knowledge base. Synthetic official pages only; real sockets are blocked."""
import hashlib
import json
import socket
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.services.tax_kb import TaxKnowledgeError, TaxKnowledgeService
from invoice_hub.services.tax_kb_providers import (
    OfficialWhitelistProvider,
    ProviderUnavailable,
    Response,
    UrlBlocked,
    check_outbound_query,
    normalize_doc_no,
    parse_html,
    validate_url,
)
from invoice_hub.storage import tax_kb_cache
from invoice_hub.storage.tax_kb_cache import MIB, TaxKnowledgeCacheError, doc_key_for

FGK = "https://fgk.chinatax.gov.cn"
SEARCH_HTML = f"""<html><head><title>检索结果</title></head><body>
<a href="/doc/1.html">关于合成小规模纳税人减免增值税政策的公告</a>
<a href="https://evil.example.com/steal">外站链接应被丢弃</a>
<a href="{FGK}/doc/2.html">合成问答：小规模纳税人如何适用减免</a>
<a href="/x">短</a></body></html>"""
DOC_HTML = """<html><head><title>合成公告 &lt;b&gt;</title><script>alert('head')</script></head><body>
<nav>导航不应入库</nav>
<h1>关于合成小规模纳税人减免增值税政策的公告</h1>
<p>财政部 税务总局公告2099年第1号</p><p>发布日期：2099-01-05</p>
<script>document.write('x');alert(1)</script>
<p onclick="steal()">第一条 合成小规模纳税人适用减免政策。<img src=x onerror="alert(2)"></p>
<ul><li>第二条 本公告为测试夹具。<li>第三条 &lt;script&gt;alert(3)&lt;/script&gt;</ul>
<iframe src="https://evil.example.com"><p>iframe 内容</p></iframe>
<table><tr><td>项目</td><td>说明</td></tr></table>
</body></html>"""
PUBLIC_IP = "114.114.114.114"


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("tests must not touch the network")
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


class Site:
    """Local HTTP mock: maps URLs to synthetic responses and records every hop."""

    def __init__(self):
        self.pages = {f"{FGK}/search?q=%E5%B0%8F%E8%A7%84%E6%A8%A1%E7%BA%B3%E7%A8%8E%E4%BA%BA": Response(200, {"content-type": "text/html; charset=utf-8"}, SEARCH_HTML.encode()),
                      f"{FGK}/doc/1.html": Response(200, {"content-type": "text/html; charset=utf-8", "etag": '"v1"'}, DOC_HTML.encode()),
                      f"{FGK}/doc/2.html": Response(200, {"content-type": "text/html"}, "<h1>合成问答</h1><p>第一条 问答正文</p>".encode())}
        self.calls, self.down = [], False

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        if self.down:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "down")
        if headers.get("If-None-Match") == '"v1"' and url.endswith("/doc/1.html"):
            return Response(304, {})
        if url in self.pages:
            return self.pages[url]
        return Response(404, {})


class Companies:
    def __init__(self, broken=False):
        self.broken = broken

    def list_companies(self):
        if self.broken:
            raise OSError("registry unreadable")
        return {"companies": [{"name": "合成示例科技有限公司"}]}

    def get_company(self, company_id):
        if company_id != "c1":
            raise ValueError("missing")
        return {"company": {"id": "c1", "name": "合成示例科技有限公司", "current_taxpayer_type": "small_scale",
                            "current_taxpayer_label": "小规模纳税人"}}


class Clock:
    def __init__(self):
        self.value = datetime(2099, 1, 10, tzinfo=UTC)

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


def build(tmp_path, *, companies=None, resolver=None, znhd_enabled=False, fgk_enabled=False):
    site, clock = Site(), Clock()
    service = TaxKnowledgeService(
        tmp_path / "tax_kb" / "cache.sqlite",
        companies or Companies(),
        now=clock,
        note_trash_fn=lambda path: path.unlink() or "deleted",
    )
    service.provider = OfficialWhitelistProvider(
        transport=site,
        post_transport=site.post if hasattr(site, "post") else None,
        resolver=resolver or (lambda _host: [PUBLIC_IP]),
        search_endpoints={"chinatax_fgk": f"{FGK}/search?q={{q}}"},
        query_guard=service._guard,
        fgk_enabled=fgk_enabled,
        znhd_enabled=znhd_enabled,
    )
    return service, site, clock


def doc(key, **changes):
    base = {"raw_url": f"{FGK}/seed/{key}.html", "authority_level": "A_STATUTE", "source_type": "REGULATION", "issuer": "财政部 税务总局",
            "title": f"合成法规 {key}", "doc_no": f"财政部 税务总局公告2099年第{len(key)}号", "content_md": "第一条 合成条款。\n\n第二条 合成例外。",
            "tax_tags": ["增值税"], "publish_date": "2099-01-01"}
    return base | changes


def seed(*documents):
    return {"schema": "invoicehub.tax_kb.seed/1", "documents": list(documents),
            "sha256": hashlib.sha256(json.dumps(list(documents), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}


def test_allowlist_rejects_foreign_hosts_lookalikes_credentials_ports_and_plain_http():
    assert validate_url("https://FGK.chinatax.gov.cn/a?b=1#frag") == "https://fgk.chinatax.gov.cn/a?b=1"
    for url in ("http://fgk.chinatax.gov.cn/", "https://fgk.chinatax.gov.cn.evil.example/", "https://evil.example/",
                "https://user:pw@fgk.chinatax.gov.cn/", "https://fgk.chinatax.gov.cn:8443/", "https://127.0.0.1/",
                "https://chinatax.gov.cn/", "file:///etc/passwd", "https://[::1]/"):
        with pytest.raises(UrlBlocked):
            validate_url(url)


def test_every_redirect_hop_is_revalidated_and_private_resolution_is_blocked(tmp_path):
    service, site, _clock = build(tmp_path)
    provider = service.provider
    site.pages[f"{FGK}/r1"] = Response(302, {"location": "https://evil.example.com/x"})
    site.pages[f"{FGK}/r2"] = Response(301, {"location": "http://fgk.chinatax.gov.cn/doc/1.html"})
    site.pages[f"{FGK}/r3"] = Response(307, {"location": "/doc/1.html"})
    for path in ("/r1", "/r2"):
        with pytest.raises(UrlBlocked):
            provider.fetch_document(FGK + path)
    assert all("evil" not in url and url.startswith("https://") for url, _headers in site.calls)
    assert provider.fetch_document(FGK + "/r3")["raw_url"] == f"{FGK}/doc/1.html"
    site.pages[f"{FGK}/loop"] = Response(302, {"location": "/loop"})
    with pytest.raises(UrlBlocked):
        provider.fetch_document(FGK + "/loop")
    internal, internal_site, _ = build(tmp_path / "internal", resolver=lambda _host: ["127.0.0.1"])
    with pytest.raises(UrlBlocked):
        internal.provider.fetch_document(f"{FGK}/doc/1.html")
    assert internal_site.calls == []  # resolution is checked before the transport opens any connection


def test_query_with_company_identity_tax_id_invoice_number_or_amount_never_leaves(tmp_path):
    service, site, _clock = build(tmp_path)
    for query in ("合成示例科技 增值税", "合成示例 科技有限公司", "91310000MA1FL0000X 优惠", "发票 24312000000012345678", "收入 ¥1200", "1200.00 免税"):
        with pytest.raises(TaxKnowledgeError) as caught:
            service.search(query)
        assert caught.value.code == "TAX_KB_QUERY_PII"
        assert query not in json.dumps(caught.value.detail(), ensure_ascii=False)
    assert site.calls == []
    check_outbound_query("财政部 税务总局公告2099年第1号 小规模纳税人 月销售额10万元", ["合成示例科技有限公司"])
    broken, broken_site, _ = build(tmp_path / "broken", companies=Companies(broken=True))
    result = broken.search("小规模纳税人")
    assert result["mode"] == "offline_cache" and result["degraded_reason"] == "TAX_KB_GUARD_UNAVAILABLE"
    assert broken_site.calls == []  # an unreadable registry disables the guard, so nothing goes online


def test_sanitizer_strips_scripts_handlers_iframes_and_escapes_decoded_markup():
    title, markdown, _links = parse_html(DOC_HTML)
    assert "alert(1)" not in markdown and "alert(2)" not in markdown and "onerror" not in markdown and "onclick" not in markdown
    assert "iframe 内容" not in markdown and "导航不应入库" not in markdown and "<" not in markdown
    assert "&lt;script&gt;alert(3)&lt;/script&gt;" in markdown
    assert markdown.startswith("# 关于合成小规模纳税人减免增值税政策的公告")
    assert "- 第二条 本公告为测试夹具。" in markdown and "| 项目 | 说明" in markdown
    assert title == "合成公告 &lt;b&gt;"
    assert normalize_doc_no("财税［2099］１号") == "财税〔2099〕1号"


def test_online_write_through_then_offline_cache_degrade(tmp_path):
    service, site, clock = build(tmp_path)
    found = service.search("小规模纳税人")
    assert found["mode"] == "online" and [item["cached"] for item in found["items"]] == [False, False]
    assert all("evil" not in item["raw_url"] for item in found["items"])
    first, second = (item["doc_id"] for item in found["items"])
    assert first == doc_key_for(f"{FGK}/doc/1.html")
    opened = service.document(first)
    document = opened["document"]
    assert opened["mode"] == "online" and document["authority_level"] == "A_STATUTE"
    assert document["doc_no_norm"] == "财政部税务总局公告2099年第1号" and document["issuer"] == "财政部 税务总局"
    assert document["publish_date"] == "2099-01-05" and document["effective_status"] == "UNKNOWN" and "<script" not in document["content_md"]
    assert service.search("小规模纳税人")["mode"] == "cache_fresh"
    assert service.status()["sources"][0]["status"] == "online"

    site.down = True
    clock.advance(hours=1)
    offline = service.search("小规模纳税人")
    assert offline["mode"] == "offline_cache" and offline["degraded_reason"] == "TAX_KB_UPSTREAM_UNREACHABLE"
    assert [item["doc_id"] for item in offline["items"]] == [first] and "未覆盖全部官方政策" in offline["notice"]
    assert service.search("减免")["items"][0]["doc_id"] == first  # two-character terms fall back to LIKE
    assert service.document(first)["mode"] == "cache"
    clock.advance(days=8)
    stale = service.document(first)
    assert stale["mode"] == "offline_cache" and stale["stale"] and "第一条" in stale["document"]["content_md"]
    with pytest.raises(TaxKnowledgeError) as caught:
        service.document(second)
    assert caught.value.code == "TAX_KB_OFFLINE_UNCACHED" and caught.value.status_code == 503
    assert service.status()["sources"][0]["status"] == "offline"

    site.down = False
    site.calls.clear()
    renewed = service.document(first)
    assert renewed["mode"] == "online" and site.calls[0][1] == {"If-None-Match": '"v1"'}
    assert renewed["document"]["expires_at"] > clock().isoformat()
    with pytest.raises(TaxKnowledgeError) as missing:
        service.document("0" * 24)
    assert missing.value.status_code == 404


def test_lru_evicts_oldest_unpinned_and_never_pinned(tmp_path, monkeypatch):
    service, _site, clock = build(tmp_path)
    cache = service.cache
    rows = []
    for index in range(4):
        rows.append(cache.upsert(doc(f"k{index}", content_md="第一条 " + "税" * 300), "curated_seed"))
        clock.advance(seconds=1)
    size = rows[0]["byte_size"]
    cache.set_pinned(rows[0]["doc_key"], True)
    cache.set_meta({"budget_bytes": str(size * 3)})
    cache.upsert(doc("k4", content_md="第一条 " + "税" * 300), "curated_seed")
    remaining = {row["doc_key"] for row in cache.search("", filters={}, limit=50)}
    assert rows[0]["doc_key"] in remaining  # oldest but pinned
    assert rows[1]["doc_key"] not in remaining and rows[2]["doc_key"] not in remaining
    assert cache.stats()["used_bytes"] <= size * 3
    cache.set_meta({"budget_bytes": str(size)})
    with pytest.raises(TaxKnowledgeCacheError) as pin_over:
        cache.set_pinned(rows[3]["doc_key"], True)
    assert pin_over.value.code == "TAX_KB_PIN_BUDGET"
    with pytest.raises(TaxKnowledgeCacheError) as invalid:
        cache.set_budget(8 * MIB)
    assert invalid.value.code == "TAX_KB_BUDGET_INVALID"
    monkeypatch.setattr(tax_kb_cache, "MIN_BUDGET", 1)
    with pytest.raises(TaxKnowledgeCacheError) as below:
        cache.set_budget(size - 1)
    assert below.value.code == "TAX_KB_BUDGET_BELOW_PINNED" and below.value.status_code == 409
    cleared = service.clear(True)
    assert cleared["document_count"] == 1 and cleared["pinned_count"] == 1
    assert service.clear(False)["document_count"] == 0


def test_seed_relations_put_repeals_and_amendments_on_top_and_attach_qa(tmp_path):
    service, _site, _clock = build(tmp_path)
    base_url = f"{FGK}/seed/base.html"
    package = seed(
        doc("repeal", title="合成废止公告", relations=[{"relation_type": "REPEALS_FULL", "to_raw_url": base_url, "note": "全文废止"}]),
        doc("base", content_md="第一条 合成基础条款。\n\n第二条 但书例外。"),
        doc("amend", title="合成修订公告", relations=[{"relation_type": "AMENDS", "to_raw_url": base_url, "affected_clauses": "第二条"}]),
        doc("qa", authority_level="B_OFFICIAL_QA", source_type="FAQ", raw_url="https://12366.chinatax.gov.cn/qa/1", issuer="12366",
            doc_no=None, relations=[{"relation_type": "INTERPRETS", "to_raw_url": base_url}]) | {"pinned": True},
    )
    assert service.import_seed(package)["imported"] == 4
    detail = service.document(doc_key_for(base_url))
    assert [item["relation_type"] for item in detail["revision_alerts"]] == ["REPEALS_FULL", "AMENDS"]
    assert detail["revision_alerts"][1]["affected_clauses"] == "第二条"
    assert [item["authority_level"] for item in detail["related_qa"]] == ["B_OFFICIAL_QA"]
    assert detail["mode"] == "cache" and detail["document"]["expires_at"] is None

    tampered = dict(package, sha256="0" * 64)
    with pytest.raises(TaxKnowledgeError, match="校验值"):
        service.import_seed(tampered)
    for bad in (doc("media", authority_level="C_MEDIA"), doc("foreign", raw_url="https://example.com/x")):
        before = service.cache.stats()["document_count"]
        with pytest.raises(TaxKnowledgeError):
            service.import_seed(seed(doc("ok-new"), bad))
        assert service.cache.stats()["document_count"] == before  # all-or-nothing


def test_insight_clause_refs_are_machine_checked_and_go_stale_on_text_change(tmp_path):
    service, _site, _clock = build(tmp_path)
    cache = service.cache
    row = cache.upsert(doc("base"), "curated_seed")
    good = {"one_sentence": "合成要点", "applicability_checklist": ["合成前提"], "action_steps": [{"text": "按条执行", "clause_ref": "第一条"}],
            "pitfalls": [{"text": "注意但书", "clause_ref": "第 二 条"}], "cpa_notes": [], "model_version": "m", "prompt_version": "p"}
    cache.put_insight(row["doc_key"], good)
    assert service.document(row["doc_key"])["insight"]["review_status"] == "ai_draft"
    for forged in ({**good, "action_steps": [{"text": "伪造", "clause_ref": "第九十九条"}]}, {**good, "action_steps": [{"text": "缺引用"}]}):
        with pytest.raises(TaxKnowledgeCacheError) as caught:
            cache.put_insight(row["doc_key"], forged)
        assert caught.value.code == "TAX_KB_CLAUSE_REF_MISSING"
    assert service.document(row["doc_key"])["insight"]["review_status"] == "stale"
    cache.put_insight(row["doc_key"], good | {"review_status": "human_reviewed"})
    cache.link_rule(row["doc_key"], "vat.small_scale.exemption", "第一条")
    assert service.document(row["doc_key"])["linked_rules"] == [
        {"rule_id": "vat.small_scale.exemption", "clause_ref": "第一条", "last_checked_hash": row["content_hash"], "stale": False}]
    cache.upsert(doc("base", content_md="第一条 合成条款已修改。\n\n第二条 合成例外。"), "curated_seed")
    changed = service.document(row["doc_key"])
    assert changed["insight"]["review_status"] == "stale" and changed["linked_rules"][0]["stale"] is True
    qa = cache.upsert(doc("qa", authority_level="B_OFFICIAL_QA", source_type="FAQ"), "curated_seed")
    with pytest.raises(TaxKnowledgeCacheError) as advisory:
        cache.link_rule(qa["doc_key"], "rule", None)
    assert advisory.value.code == "TAX_KB_AUTHORITY_REJECTED"
    with pytest.raises(TaxKnowledgeCacheError):
        cache.upsert(doc("mixed", authority_level="A_STATUTE", source_type="FAQ"), "curated_seed")


def test_company_matches_use_abstract_labels_locally_and_never_go_online(tmp_path):
    service, site, _clock = build(tmp_path)
    service.import_seed(seed(doc("small", tax_tags=["增值税", "小规模纳税人"]), doc("general", tax_tags=["一般纳税人"])))
    result = service.company_matches("c1")
    assert result["mode"] == "local_cache" and [item["title"] for item in result["items"]] == ["合成法规 small"]
    assert "纳税人身份「小规模纳税人」" in result["items"][0]["match_reasons"][0]
    assert {"地区码", "会计准则", "税费种认定"} <= set(result["unavailable_dimensions"])
    assert "合成示例科技" not in json.dumps(result["dimensions"], ensure_ascii=False)
    assert site.calls == []
    with pytest.raises(TaxKnowledgeError) as missing:
        service.company_matches("nope")
    assert missing.value.status_code == 404


def test_company_matches_use_region_accounting_standard_and_industry(tmp_path):
    class DimensionCompanies(Companies):
        def get_company(self, company_id):
            company = super().get_company(company_id)["company"]
            return {"company": {**company, "region_code": "320000", "accounting_standard": "small_business",
                                "accounting_standard_label": "小企业会计准则", "industry": "制造业"}}

    service, site, _clock = build(tmp_path, companies=DimensionCompanies())
    service.import_seed(seed(
        doc("small", tax_tags=["小规模纳税人"]),
        doc("standard", tax_tags=["小企业会计准则"], region_code="320000"),
        doc("outside", tax_tags=["小企业会计准则"], region_code="110000"),
        doc("industry", tax_tags=["制造业"]),
        doc("unrelated", tax_tags=["增值税"]),
    ))

    result = service.company_matches("c1")
    by_title = {item["title"]: item for item in result["items"]}

    assert {"合成法规 small", "合成法规 standard", "合成法规 industry"} <= set(by_title)
    assert "合成法规 outside" not in by_title and "合成法规 unrelated" not in by_title
    assert result["dimensions"]["region_code"] == "320000"
    assert result["dimensions"]["accounting_standard"] == "small_business"
    assert result["dimensions"]["industry"] == "制造业"
    assert {"地区码", "会计准则", "行业"} & set(result["unavailable_dimensions"]) == set()
    assert any("小企业会计准则" in reason for reason in by_title["合成法规 standard"]["match_reasons"])
    assert any("本省（320000）" in reason for reason in by_title["合成法规 standard"]["match_reasons"])
    assert any("制造业" in reason for reason in by_title["合成法规 industry"]["match_reasons"])
    assert any("全国" in reason for reason in by_title["合成法规 small"]["match_reasons"])
    assert site.calls == []


def test_http_routes_same_origin_cas_bounds_and_no_unattended_network(tmp_path, monkeypatch):
    monkeypatch.setattr(BackgroundSyncService, "run_background_diagnostics", lambda *a, **k: None)
    config = tmp_path / "fixture.json"
    config.write_text(json.dumps({"watch_dir": "empty", "runtime_dir": "runtime"}), encoding="utf-8")
    app = create_app(tmp_path, config_path=str(config))
    service = app.state.tax_kb
    assert service.cache.path == tmp_path / "runtime" / "local_state" / "tax_kb" / "cache.sqlite"
    site = Site()
    service.provider = OfficialWhitelistProvider(
        transport=site,
        resolver=lambda _host: [PUBLIC_IP],
        query_guard=service._guard,
        fgk_enabled=False,
        znhd_enabled=False,
    )
    with TestClient(app) as client:
        status = client.get("/api/v1/tax-kb/status")
        body = status.json()
        assert status.headers["cache-control"] == "private, no-store"
        assert body["mode"] == "online_first" and body["online_search_configured"] is False
        assert body["cache"]["budget_bytes"] == 64 * MIB and {item["status"] for item in body["sources"]} == {"unknown"}
        assert site.calls == []  # reading status never probes; only ?probe=true does
        unconfigured = client.get("/api/v1/tax-kb/documents", params={"q": "小规模纳税人"}).json()
        assert unconfigured["mode"] == "offline_cache" and unconfigured["degraded_reason"] == "TAX_KB_ONLINE_SEARCH_UNCONFIGURED"
        assert client.get("/api/v1/tax-kb/documents", params={"q": "税号 91310000MA1FL0000X"}).json()["detail"]["code"] == "TAX_KB_QUERY_PII"
        assert client.get("/api/v1/tax-kb/documents", params={"authority_level": "C_MEDIA"}).status_code == 422
        assert site.calls == []

        settings = body["settings"]
        evil = {"Origin": "https://evil.example"}
        assert client.put("/api/v1/tax-kb/cache/settings", json=settings, headers=evil).status_code == 403
        assert client.put("/api/v1/tax-kb/cache/settings", json=settings | {"cache_budget_mib": 8}).json()["detail"]["code"] == "TAX_KB_BUDGET_INVALID"
        updated = client.put("/api/v1/tax-kb/cache/settings", json=settings | {"cache_budget_mib": 32, "online_enabled": False})
        assert updated.status_code == 200 and updated.json()["settings"]["revision"] == settings["revision"] + 1
        assert client.put("/api/v1/tax-kb/cache/settings", json=settings).status_code == 409
        assert client.get("/api/v1/tax-kb/status").json()["mode"] == "offline_only"

        package = seed(doc("one"), doc("two"))
        assert client.post("/api/v1/tax-kb/seed/import", content=json.dumps(package), headers={"content-type": "text/plain"}).status_code == 415
        assert client.post("/api/v1/tax-kb/seed/import", json=package, headers=evil).status_code == 403
        assert client.post("/api/v1/tax-kb/seed/import", json=package).json()["imported"] == 2
        one = doc_key_for(f"{FGK}/seed/one.html")
        assert client.post(f"/api/v1/tax-kb/documents/{one}/pin", json={"pinned": "yes"}).status_code == 422
        assert client.post(f"/api/v1/tax-kb/documents/{one}/pin", json={"pinned": True}).json()["pinned_count"] == 1
        detail = client.get(f"/api/v1/tax-kb/documents/{one}").json()
        assert detail["document"]["pinned"] and detail["document"]["content_md"].startswith("第一条")
        assert client.get("/api/v1/tax-kb/documents/not-an-id").status_code == 404
        assert client.get("/api/v1/tax-kb/companies/unknown/matches").status_code == 404
        assert client.post("/api/v1/tax-kb/cache/clear", json={"keep_pinned": True}).json()["document_count"] == 1
        assert site.calls == []


def test_znhd_36_province_allowlist_ports_and_gzip_bomb_guard():
    import gzip

    from invoice_hub.services.tax_kb_providers import (
        ZNHD_HOSTS,
        decompress_response_body,
    )

    assert len(ZNHD_HOSTS) == 36
    assert validate_url("https://znhd.jiangsu.chinatax.gov.cn:8443/znhdzsknsrd/?id=1") == (
        "https://znhd.jiangsu.chinatax.gov.cn:8443/znhdzsknsrd/?id=1"
    )
    for bad in (
        "https://znhd.jiangsu.chinatax.gov.cn/znhdzsknsrd/",
        "https://znhd.evil.chinatax.gov.cn:8443/znhdzsknsrd/",
        "https://fgk.chinatax.gov.cn:8443/",
    ):
        with pytest.raises(UrlBlocked):
            validate_url(bad)

    compressed = gzip.compress(b'{"Response":{"Error":null,"Data":"ok"}}')
    assert decompress_response_body(compressed, {}) == b'{"Response":{"Error":null,"Data":"ok"}}'

    bomb = gzip.compress(b"A" * 4096)
    with pytest.raises(ProviderUnavailable) as caught:
        decompress_response_body(bomb, {"content-encoding": "gzip"}, limit=1024)
    assert caught.value.code == "TAX_KB_UPSTREAM_TOO_LARGE"


def test_znhd_online_search_detail_relations_and_12366_calendar(tmp_path):
    import gzip

    calls = []
    js_host = "https://znhd.jiangsu.chinatax.gov.cn:8443"
    base_api = f"{js_host}/zsknsrd/api/zsknsrdsjjsService"

    def post_mock(url, headers, body):
        calls.append((url, dict(headers), body.decode("utf-8")))
        if url == f"{base_api}/search/v1/listKnowledge":
            req = json.loads(body)
            assert req["Range"] == [1, 2, 6]
            assert 12703 in req["Zsqy"] and 12717 in req["Zsqy"]
            assert req["Text"] == "小规模纳税人"
            payload = {
                "Response": {
                    "RequestId": "r1",
                    "Error": None,
                    "Data": {
                        "Total": 2,
                        "List": [
                            {
                                "id": "345158",
                                "question": "国家税务总局关于小规模纳税人免征增值税征管问题的公告",
                                "field": "180",
                                "fwzh": "国家税务总局公告2021年第5号",
                                "fwrq": "2021-03-31",
                            },
                            {
                                "id": "686081",
                                "question": "小规模纳税人增值税征收率是多少？",
                                "field": "181",
                                "fwzh": "",
                                "fwrq": "2024-12-26",
                            },
                        ],
                    },
                }
            }
            return Response(200, {"content-encoding": "gzip"}, gzip.compress(json.dumps(payload).encode("utf-8")), url)
        if url == f"{base_api}/knKnowledge/v1/getAnswerAndQuestionByDomainId":
            kid = json.loads(body)["KnowledgeId"]
            if kid == 686081:
                payload = {
                    "Response": {
                        "RequestId": "r2",
                        "Error": None,
                        "Data": {
                            "knowledgeVO": {"Id": 686081, "OpenToField": ",181,", "CreateTime": "2024-12-26 10:00:00"},
                            "questionList": [{"Question": "小规模纳税人增值税征收率是多少？"}],
                            "answerList": [{"Answer": "<p>第一条 适用简易计税方法计算缴纳增值税的征收率为3%。<script>alert(1)</script></p>"}],
                            "localSupplementList": [],
                        },
                    }
                }
            else:
                payload = {
                    "Response": {
                        "RequestId": "r3",
                        "Error": None,
                        "Data": {
                            "knowledgeVO": {"Id": 345158, "OpenToField": ",180,", "CreateTime": "2021-03-31 10:00:00"},
                            "questionList": [{"Question": "国家税务总局关于小规模纳税人免征增值税征管问题的公告"}],
                            "answerList": [{"Answer": "<p>国家税务总局公告2021年第5号</p><p>第一条 合成条款正文。</p>"}],
                            "localSupplementList": [],
                        },
                    }
                }
            return Response(200, {}, json.dumps(payload).encode("utf-8"), url)
        if url == f"{base_api}/knKnowledge/v1/getAnnotationById":
            kid = json.loads(body)["KnowledgeId"]
            if kid == 686081:
                payload = {
                    "Response": {
                        "RequestId": "r4",
                        "Error": None,
                        "Data": [
                            {
                                "knowledgeId": 345158,
                                "question": "国家税务总局关于小规模纳税人免征增值税征管问题的公告",
                                "content": json.dumps({"k1": {"selectedText": "第一条 合成条款正文。"}}),
                            }
                        ],
                    }
                }
            else:
                payload = {"Response": {"RequestId": "r4b", "Error": None, "Data": []}}
            return Response(200, {}, json.dumps(payload).encode("utf-8"), url)
        if url == "https://12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth":
            form = body.decode("utf-8")
            if "bssj=2099-04" in form:
                payload = {
                    "statusCode": "200",
                    "json": {
                        "list": [
                            {
                                "rlid": "cal-1",
                                "bssz": "增值税、消费税及附加税费申报",
                                "bskssj": "2099-04-01 00:00:00",
                                "bsjssj": "2099-04-15 23:59:59",
                                "ssjg": "13200000000",
                                "ssjgmc": "江苏省税务局",
                                "bz": "遇节假日顺延",
                            }
                        ]
                    },
                }
            else:
                payload = {"statusCode": "200", "json": {"list": []}}
            return Response(200, {}, json.dumps(payload).encode("utf-8"), url)
        return Response(404, {}, b"", url)

    clock = Clock()
    service = TaxKnowledgeService(
        tmp_path / "tax_kb" / "cache.sqlite",
        Companies(),
        now=clock,
        note_trash_fn=lambda path: path.unlink() or "deleted",
    )
    service.provider = OfficialWhitelistProvider(
        transport=Site(),
        post_transport=post_mock,
        resolver=lambda _host: [PUBLIC_IP],
        query_guard=service._guard,
        fgk_enabled=False,
        znhd_enabled=True,
    )

    assert service.status()["online_search_configured"] is True
    assert service.status()["znhd_province_count"] == 36
    found = service.search("小规模纳税人", region_code="320000")
    assert found["mode"] == "online"
    assert [item["authority_level"] for item in found["items"]] == ["A_STATUTE", "B_OFFICIAL_QA"]

    qa_id = found["items"][1]["doc_id"]
    statute_id = found["items"][0]["doc_id"]
    qa_detail = service.document(qa_id)
    assert "<script>" not in qa_detail["document"]["content_md"]
    assert qa_detail["document"]["authority_level"] == "B_OFFICIAL_QA"
    assert qa_detail["document"]["effective_status"] == "UNKNOWN"
    assert qa_detail["relations"]["outgoing"][0]["relation_type"] == "INTERPRETS"

    statute_detail = service.document(statute_id)
    assert statute_detail["document"]["authority_level"] == "A_STATUTE"
    assert statute_detail["related_qa"][0]["doc_id"] == qa_id

    cal_ok = service.calendar("2099-04", "320000")
    assert cal_ok["status"] == "available" and cal_ok["items"][0]["end_date"] == "2099-04-15"
    assert service.calendar("2099-04", "320000")["mode"] == "cache_fresh"

    cal_empty = service.calendar("2099-12", "320000")
    assert cal_empty["status"] == "unannounced" and "不可视作无需申报" in cal_empty["notice"]
    assert any("getCalendarListForMonth" in c[0] for c in calls)


def test_company_profile_dimensions_strict_validation_and_provincial_fallback(tmp_path):
    from invoice_hub.services.company_registry import (
        CompanyRegistryError,
        clean_accounting_standard,
        clean_industry,
        clean_region_code,
    )

    with pytest.raises(CompanyRegistryError):
        clean_region_code("３２００００")  # fullwidth digits rejected
    with pytest.raises(CompanyRegistryError):
        clean_region_code(320000)
    with pytest.raises(CompanyRegistryError):
        clean_accounting_standard(123)
    with pytest.raises(CompanyRegistryError):
        clean_industry(["制造业"])
    with pytest.raises(CompanyRegistryError):
        clean_industry("制造业\x7f")

    class MunicipalCompany:
        def list_companies(self):
            return {"companies": [{"id": "c_city", "name": "合成市级公司"}]}

        def get_company(self, company_id):
            return {
                "company": {
                    "id": company_id,
                    "name": "合成市级公司",
                    "current_taxpayer_type": "general",
                    "current_taxpayer_label": "一般纳税人",
                    "region_code": "320500",
                    "accounting_standard": "small_business",
                    "industry": "制造业",
                }
            }

    service = TaxKnowledgeService(tmp_path / "tax_kb" / "cache.sqlite", MunicipalCompany())
    service.import_seed(seed(
        doc("prov", region_code="320000", tax_tags=["一般纳税人"]),
        doc("city", region_code="320500", tax_tags=["一般纳税人"]),
        doc("other", region_code="310000", tax_tags=["一般纳税人"]),
    ))
    matched = service.company_matches("c_city")
    regions = {item["region_code"] for item in matched["items"]}
    assert regions == {"320000", "320500"}


def test_fgk_online_search_clean_arc_cont_parse_local_scope_and_9digit_calendar(tmp_path):
    from invoice_hub.services.tax_kb_providers import ZNHD_PROVINCES

    # All 36 provincial 12366 unitcodes must be exact 9-digit strings ("1" + 6-digit code + "00").
    assert all(len(p.ssjg_code) == 9 and p.ssjg_code.startswith("1") and p.ssjg_code.isdigit() for p in ZNHD_PROVINCES)

    fgk_article_url = "https://fgk.chinatax.gov.cn/zcfgk/c102416/c5210457/content.html"
    fgk_article_html = """<html><head>
      <title>国家税务总局政策法规库</title>
      <meta name="ArticleTitle" content="财政部 税务总局关于增值税小规模纳税人减免增值税政策的公告"/>
    </head><body>
      <div class="header">简 繁 登录 EN 收藏 分享</div>
      <div class="arc_cont">
        <p>财政部 税务总局公告2023年第19号</p>
        <p>成文日期：2023-08-01</p>
        <p>一、对月销售额10万元以下（含本数）的增值税小规模纳税人，免征增值税。</p>
      </div>
    </body></html>"""

    seen_gets: list[str] = []
    seen_posts: list[tuple[str, str]] = []

    def get_mock(url: str, _headers: dict) -> Response:
        seen_gets.append(url)
        if url.startswith("https://www.chinatax.gov.cn/search5/search/s?"):
            payload = {
                "searchResultAll": {
                    "searchTotal": [
                        {
                            "title": "财政部 <span>税</span>务总局关于<span>增值税</span>小规模纳税人减免政策的公告",
                            "url": "http://fgk.chinatax.gov.cn/zcfgk/c102416/c5210457/content.html",
                            "column": "政策法规",
                            "pubName": "财政部,国家税务总局",
                            "cwrq": "2023-08-01 00:00:00",
                            "content": "财政部 税务总局公告2023年第19号 对月销售额10万元以下免征<span>增值税</span>",
                        },
                        {
                            "title": "外站恶意链接应被过滤",
                            "url": "https://evil.example.com/fake.html",
                            "column": "政策法规",
                        },
                        {
                            "title": "无关新闻稿件应被过滤",
                            "url": "http://www.chinatax.gov.cn/news/1.html",
                            "column": "新闻发布",
                        },
                    ]
                }
            }
            return Response(200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8"), url)
        if url == fgk_article_url:
            return Response(200, {"content-type": "text/html; charset=utf-8"}, fgk_article_html.encode("utf-8"), url)
        return Response(404, {}, b"", url)

    def post_mock(url: str, _headers: dict, body: bytes) -> Response:
        form = body.decode("utf-8")
        seen_posts.append((url, form))
        if url == "https://12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth":
            assert "ssjg=132000000" in form  # exact 9-digit Jiangsu ssjg resolved from city code 320500
            payload = {
                "statusCode": "200",
                "json": {
                    "list": [
                        {"rlid": "long", "bssz": "跨年长期事项", "bskssj": "2019-01-01 00:00:00", "bsjssj": "2029-12-31 00:00:00", "ssjg": "132000000", "ssjgmc": "江苏省税务局", "bz": ""},
                        {"rlid": "cur2", "bssz": "用人单位社会保险费", "bskssj": "2026-04-01 00:00:00", "bsjssj": "2026-04-27 00:00:00", "ssjg": "132000000", "ssjgmc": "江苏省税务局", "bz": ""},
                        {"rlid": "cur1", "bssz": "增值税、企业所得税月季申报", "bskssj": "2026-04-01 00:00:00", "bsjssj": "2026-04-20 00:00:00", "ssjg": "132000000", "ssjgmc": "江苏省税务局", "bz": ""},
                    ]
                },
            }
            return Response(200, {}, json.dumps(payload).encode("utf-8"), url)
        return Response(404, {}, b"", url)

    service = TaxKnowledgeService(tmp_path / "tax_kb" / "cache.sqlite", Companies(), now=Clock())
    service.provider = OfficialWhitelistProvider(
        transport=get_mock,
        post_transport=post_mock,
        resolver=lambda _host: [PUBLIC_IP],
        query_guard=service._guard,
        fgk_enabled=True,
        znhd_enabled=False,
    )
    status = service.status()
    assert status["fgk_search_enabled"] is True and status["calendar_enabled"] is True

    # scope=local must not hit upstream even when online_enabled=True.
    local_only = service.search("增值税", scope="local")
    assert local_only["mode"] == "local_cache" and local_only["scope"] == "local" and seen_gets == []

    # invalid scope rejected with 422.
    with pytest.raises(TaxKnowledgeError) as bad_scope:
        service.search("增值税", scope="bogus")
    assert bad_scope.value.code == "TAX_KB_FILTER_INVALID"

    # Online search hits fgk search5, upgrades http->https on allowlisted host, strips <span>, skips evil/news.
    found = service.search("增值税", scope="online")
    assert found["mode"] == "online" and len(found["items"]) == 1
    item = found["items"][0]
    assert item["raw_url"] == fgk_article_url
    assert item["source_id"] == "chinatax_fgk"
    assert item["authority_level"] == "A_STATUTE"
    assert "<span>" not in item["title"] and item["publish_date"] == "2023-08-01"
    assert item["issuer"] == "财政部 国家税务总局"

    # Opening fgk article extracts ArticleTitle & clean .arc_cont without site chrome.
    detail = service.document(item["doc_id"])
    assert detail["document"]["title"] == "财政部 税务总局关于增值税小规模纳税人减免增值税政策的公告"
    assert "简 繁 登录" not in detail["document"]["content_md"]
    assert "月销售额10万元以下" in detail["document"]["content_md"]

    # 12366 calendar resolves 6-digit city code 320500 -> Jiangsu 320000 (9-digit ssjg=132000000) and sorts current-month deadlines first.
    cal = service.calendar("2026-04", "320500")
    assert cal["status"] == "available" and cal["region_code"] == "320000" and cal["region_label"] == "江苏省"
    assert [row["calendar_id"] for row in cal["items"]] == ["cur1", "cur2", "long"]
