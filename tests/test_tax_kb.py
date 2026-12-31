"""Public tax knowledge tests use synthetic official pages and block real sockets."""
import base64
import hashlib
import json
import os
import socket
import sqlite3
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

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
    extract_publish_date,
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


def test_search_sort_deduplicates_before_pagination_and_reuses_online_candidates(tmp_path):
    service, site, clock = build(tmp_path)
    service.document(service.search("小规模纳税人")["items"][0]["doc_id"])
    existing = doc_key_for(f"{FGK}/doc/1.html")
    service.import_seed(seed(
        doc("older", title="小规模纳税人合成法规", publish_date="2098-12-01", effective_from="2099-08-01"),
        doc("b", title="小规模纳税人合成指南", authority_level="B_INTERPRETATION",
            source_type="INTERPRETATION", publish_date="2099-02-15", effective_from="2099-03-01"),
        doc("undated", title="小规模纳税人合成早期文件", publish_date=None, effective_from=None),
    ))
    older, guide, undated = (doc_key_for(f"{FGK}/seed/{key}.html") for key in ("older", "b", "undated"))
    service.pin(older, True)
    remote_undated = doc_key_for(f"{FGK}/doc/2.html")
    calls = len(site.calls)

    def ids(sort_by, scope="auto"):
        result = service.search("小规模纳税人", sort_by=sort_by, scope=scope)
        assert result["sort_by"] == sort_by
        assert len({item["doc_id"] for item in result["items"]}) == result["total"]
        return [item["doc_id"] for item in result["items"]]

    assert ids("publish_date_desc")[:3] == [guide, existing, older]
    assert ids("publish_date_asc")[:3] == [older, existing, guide]
    assert ids("effective_from_desc")[:2] == [older, guide]
    assert ids("relevance")[:2] == [existing, remote_undated]
    assert ids("authority")[-2:] == [guide, remote_undated]
    assert ids("pinned_cached")[0] == older
    assert ids("publish_date_desc", "online") == [existing, remote_undated]
    combined = service.search("小规模纳税人", scope="online")
    assert combined["official_total"] is None and "仅汇总部分结果" in combined["notice"]
    assert "仅汇总部分结果" not in service.search("小规模纳税人", scope="local")["notice"]
    assert ids("publish_date_desc", "local") == [guide, existing, older, undated]
    second = service.search("小规模纳税人", sort_by="publish_date_asc", page=2, page_size=1)
    assert second["total"] == 5 and second["items"][0]["doc_id"] == existing
    assert len(site.calls) == calls

    clock.advance(days=8)
    assert service.document(existing, local_only=True)["stale"]
    assert len(site.calls) == calls
    site.down = True
    result = service.search("小规模纳税人", scope="online")
    assert result["mode"] == "online_unavailable" and result["items"] == []


def test_12366_specialized_sources_read_public_results_and_fail_closed(tmp_path):
    service, site, _clock = build(tmp_path)
    root = "https://12366.chinatax.gov.cn"
    guide_url = f"{root}/bsznBLH/getOneBszn?bh=synthetic-1"
    law_url = f"{root}/sscx/detail?code=synthetic-2&flag=1"
    requests = []

    def form_post(url, _headers, body):
        requests.append((url, parse_qs(body.decode())))
        if url.endswith("/sscx/toFjList"):
            result = {"fj_list_flag": "0"}
        elif url.endswith("/sscx/toDetail"):
            assert parse_qs(body.decode(), keep_blank_values=True) == {"code": ["synthetic-2"], "gjz": [""], "ip": [""]}
            result = {"bean": {"ZLCODE": "synthetic-2", "ZLFLAG": "1", "ZLTITLE": "合成法规",
                                "ZLWH": "国税函〔2099〕1号", "ZLBFRQ": "2098/2/28", "ZLFBRQ": "2099/1/8",
                                "ZLSXRQ": "2098/3/1", "ZLSFYX": "0", "ZLFWDW": "国家税务总局",
                                "ZLCLJNR": "<p>合成法条原文。</p><script>forbidden</script>"}}
        elif url.endswith("/bsznBLH/getbsznList"):
            result = {"json": {"searchResultVO": {"pageContent": [{
                "BH": "synthetic-1", "BT": "合成办税指南", "FBSJ": "2099-01-09 00:00:00",
            }, {"BH": "//foreign.invalid?x=1", "BT": "非法跳转"}]}}}
        else:
            result = {"pageContent": [{
                "ZLCODE": "synthetic-2", "ZLTITLE": "合成法规", "ZLWH": "国税函〔2099〕1号",
                "ZLFLAG": "1", "ZLFBRQ": "2099/1/8", "ZLBFRQ": "2098/2/28", "ZLSFYX": "0",
            }, {
                "ZLCODE": "synthetic-3", "ZLTITLE": "合成问答", "ZLFLAG": "2", "ZLFBRQ": "2099/1/8",
                "ZLBFRQ": "2098/2/28", "ZLSFYX": "9",
            }]}
        return Response(200, {"content-type": "application/json"}, json.dumps(result).encode())

    service.provider.post_transport = form_post
    site.pages[guide_url] = Response(200, {"content-type": "text/html"},
        '<div class="articletitle"><h1>合成办税指南</h1><div>打印</div></div><div class="articlecon">'
        '<p>【办理材料】合成资料清单</p><script>forbidden</script></div><p>门户导航</p>'.encode())
    guide = service.search("增值税", scope="online", source_id="chinatax_12366_guide")["items"]
    law = service.search("增值税", scope="online", source_id="chinatax_12366_law", sort_by="publish_date_asc")["items"]
    assert len(guide) == 1 and len(law) == 2
    assert guide[0]["official_url"] == guide_url and guide[0]["authority_level"] == "B_INTERPRETATION"
    assert law[0]["official_url"] == law_url and law[0]["authority_level"] == "A_STATUTE"
    assert law[0]["publish_date"] == "2098-02-28" and law[0]["effective_from"] is None
    assert law[0]["effective_status"] == "VALID"
    assert law[1]["publish_date"] == "2099-01-08" and law[1]["effective_status"] == "UNKNOWN"
    law_form = requests[1][1]
    assert base64.b64decode(law_form["keywords"][0]).decode() == "增值税"
    assert "sortField" not in law_form and "order" not in law_form
    guide_detail = service.document(guide[0]["doc_id"])["document"]
    assert guide_detail["title"] == "合成办税指南"
    assert guide_detail["publish_date"] == "2099-01-09"
    assert service.search(scope="local", source_id="chinatax_12366_guide")["items"][0]["publish_date"] == "2099-01-09"
    assert service.cache.search_publication_date(guide[0]["doc_id"], law_url) is None
    assert extract_publish_date("发布日期：2099年2月29日") is None
    assert "办理材料" in guide_detail["content_md"]
    assert "门户导航" not in guide_detail["content_md"] and "forbidden" not in guide_detail["content_md"]
    law_detail = service.document(law[0]["doc_id"])["document"]
    assert law_detail["content_md"] == "合成法条原文。"
    assert law_detail["authority_level"] == "A_STATUTE" and law_detail["publish_date"] == "2098-02-28"
    assert law_detail["effective_from"] == "2098-03-01" and law_detail["effective_status"] == "VALID"
    assert law_detail["issuer"] == "国家税务总局"
    assert [x["doc_id"] for x in service.search(scope="local", source_id="chinatax_12366_guide")["items"]] == [guide[0]["doc_id"]]
    with pytest.raises(TaxKnowledgeError, match="企业身份"):
        service.search("合成示例科技有限公司", scope="online", source_id="chinatax_12366_law")
    assert len(requests) == 4
    service.provider.post_transport = lambda *_: Response(302, {"location": "https://foreign.invalid"})
    degraded = service.search("印花税", scope="online", source_id="chinatax_12366_law")
    assert not degraded["items"] and degraded["degraded_reason"] == "TAX_KB_URL_BLOCKED"
    assert not any("foreign.invalid" in url for url, _ in site.calls)


def test_12366_detail_checks_public_record_identity_and_rejects_empty_body(tmp_path):
    service, site, _clock = build(tmp_path)
    base = "https://12366.chinatax.gov.cn"
    guide = f"{base}/bsznBLH/getOneBszn?bh=test"
    site.pages[guide] = Response(200, {}, (
        '<div class="articletitle"><div><h1>合成标题</h1><span>发布日期：<b>2099-03-04 12:00:00.0</b></span>'
        '<a>打印</a></div></div><div class="articlecon">正文引用发文日期：2098-01-01</div>'
    ).encode())
    info = service.provider.fetch_document(guide)
    assert info["title"] == "合成标题" and info["publish_date"] == "2099-03-04"
    law = f"{base}/sscx/detail?code=sample&flag=2"
    bean = {"ZLCODE": "sample", "ZLFLAG": 2, "ZLTITLE": "合成答复", "ZLFBRQ": "2099-01-01",
            "ZLCLJNR": "<p>引用国税函〔2099〕1号</p>"}
    for invalid in [{"ZLCODE": "another"}, {"ZLFLAG": "1"}, {"ZLCLJNR": "<script>ignored</script>"}]:
        payload = json.dumps({"bean": bean | invalid}).encode()
        service.provider.post_transport = lambda *_, result=payload: Response(200, {}, result)
        with pytest.raises(ProviderUnavailable):
            service.provider.fetch_document(law)
    service.provider.post_transport = lambda *_: Response(200, {}, json.dumps({"bean": bean}).encode())
    answer = service.provider.fetch_document(law)
    assert answer["authority_level"] == "B_INTERPRETATION" and answer["doc_no"] is None
    assert answer["publish_date"] == "2099-01-01"
    assert answer["effective_status"] == "UNKNOWN" and answer["effective_from"] is None


def test_12366_answer_omits_cited_number_and_failed_read_retries_same_article(tmp_path):
    service, _, _ = build(tmp_path)
    row = {"ZLCODE": "test-qa", "ZLFLAG": "2", "ZLTITLE": "合成问题",
           "ZLWH": "国税函〔2099〕1号"}
    replies = iter([{"pageContent": [row]}, {"bean": row | {"ZLCLJNR": ""}},
                    {"bean": row | {"ZLCLJNR": "<p>合成答复正文</p>"}}])
    service.provider.post_transport = lambda *_: Response(200, {}, json.dumps(next(replies)).encode())
    result = service.search("增值税", source_id="chinatax_12366_law", scope="online")["items"][0]
    assert result["doc_no"] is None and result["authority_level"] == "B_INTERPRETATION"
    with pytest.raises(TaxKnowledgeError, match="未能核对") as caught:
        service.document(result["doc_id"])
    assert caught.value.code == "TAX_KB_OFFLINE_UNCACHED" and caught.value.status_code == 503
    assert service.cache.document(result["doc_id"]) is None
    article = service.document(result["doc_id"])["document"]
    assert article["official_url"] == result["official_url"] and article["doc_no"] is None
    assert article["content_md"] == "合成答复正文"


@pytest.mark.parametrize("source", ["chinatax_znhd", "chinatax_12366_guide", "chinatax_12366_law"])
def test_official_pages_reuse_only_same_source_page_and_size(tmp_path, source):
    service, _site, clock = build(tmp_path, znhd_enabled=True)
    calls = []

    def post(url, _headers, body):
        if source == "chinatax_znhd":
            req = json.loads(body)
            assert url.startswith("https://znhd.shanghai.chinatax.gov.cn:8443/")
            assert req["Zsqy"] == [12703, 12716] and req["Zssx"] == [[], []]
            assert req["Text"] == "增值税" and req["Field"] == "180"
            page, size = req["PageNumber"], req["PageSize"]
        else:
            form = parse_qs(body.decode())
            page = int(form["pageIndex" if source.endswith("guide") else "page"][0])
            size = int(form["pageSize"][0])
        calls.append((page, size))
        rows = []
        for i in range((page - 1) * size + 1, min(5, page * size) + 1):
            title = f"合成资料{i}"
            if source == "chinatax_znhd":
                rows.append({"id": i, "question": title, "field": "180", "zsqy": [12703],
                             "fwzh": f"国家税务总局公告2099年第{i}号", "fwrq": "2099-01-05"})
            elif source.endswith("guide"):
                rows.append({"BH": f"guide-{i}", "BT": title, "FBSJ": "2099-01-05 00:00:00.0"})
            else:
                rows.append({"ZLCODE": f"law-{i}", "ZLTITLE": title, "ZLFLAG": "1",
                             "ZLBFRQ": "2099/1/5", "ZLFBRQ": "2099/1/5"})
        if source == "chinatax_znhd":
            data = {"Response": {"Data": {"PageNumber": page, "PageSize": size, "Total": 5, "List": rows}}}
        else:
            data = {"cupage": str(page), "totalRow": "5", "pageContent": rows}
            if source.endswith("guide"):
                data = {"json": {"searchResultVO": data}}
        return Response(200, {}, json.dumps(data).encode(), url)

    service.provider.post_transport = post
    filters = {"source_id": source, "region_code": "310000", "page_size": 2, "scope": "online"}
    if source == "chinatax_znhd":
        filters["category"] = "180"
    first = service.search("增值税", **filters)
    assert first["official_total"] == first["total"] == 5 and len(first["items"]) == 2
    assert calls == [(1, 2)]
    third = service.search("增值税", **filters, page=3)
    assert third["page"] == 3 and [r["title"] for r in third["items"]] == ["合成资料5"]
    last = third["items"][0]
    assert last["publish_date"] == "2099-01-05"
    if source == "chinatax_znhd":
        assert last["official_url"] == "https://znhd.shanghai.chinatax.gov.cn:8443/znhdzsknsrd/detail?id=5"
        assert last["region_code"] == "000000" and last["doc_id"] == doc_key_for(last["raw_url"])
    again = service.search("增值税", **filters, page=3, sort_by="authority")
    assert again["mode"] == "cache_fresh" and again["total"] == 5 and "仅适用于本页" in again["notice"]
    assert service.search("增值税", **filters)["items"] == first["items"]
    assert service.search("增值税", **(filters | {"scope": "local"}), page=2)["items"] == []
    assert calls == [(1, 2), (3, 2)]
    service.search("增值税", **(filters | {"page_size": 3}))
    assert calls[-1] == (1, 3)
    published = service.search("增值税", **filters, page=3, sort_by="publish_date_desc")
    assert published["mode"] == "cache_fresh" and published["sort_scope"] == "page"
    assert calls == [(1, 2), (3, 2), (1, 3)]
    assert service.cache.search_publication_date(last["doc_id"], last["raw_url"]) == "2099-01-05"
    clock.advance(days=1)
    assert service.cache.search_metadata(last["doc_id"], last["raw_url"]) is None
    assert service.search("增值税", **filters, page=3)["mode"] == "online"


def test_inconsistent_official_page_is_retryable_and_skipped_rows_preserve_next_page(tmp_path):
    service, _site, _clock = build(tmp_path, znhd_enabled=True)
    replies = iter([(1, 5), (2, -1), (2, 5), (3, 5)])

    def post(url, _headers, body):
        assert url.startswith("https://znhd.beijing.chinatax.gov.cn:8443/")
        assert json.loads(body)["Zsqy"] == [12703]
        number, total = next(replies)
        rows = [{"id": "../invalid", "field": 181, "question": "合成条目"}] * 2 if number != 3 else [
            {"id": 12, "field": 181, "question": "末页可读"}]
        data = {"PageNumber": number, "Total": total, "PageSize": 2, "List": rows}
        return Response(200, {}, json.dumps({"Response": {"Data": data}}).encode(), url)

    service.provider.post_transport = post
    options = {"source_id": "chinatax_znhd", "scope": "online", "page_size": 2}
    for _ in range(2):
        failed = service.search("增值税", page=2, **options)
        assert failed["mode"] == "online_unavailable" and failed["degraded_reason"] == "TAX_KB_PAGE_MISMATCH"
    second = service.search("增值税", page=2, **options)
    assert not second["items"] and second["total"] == 5 and "2 条" in second["notice"]
    assert service.search("增值税", page=3, **options)["items"][0]["title"] == "末页可读"
    with pytest.raises(TaxKnowledgeError, match="分页"):
        service.search("增值税", page=2**32, **options)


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


def test_company_candidates_from_untagged_official_titles_are_local_only(tmp_path):
    service, site, _ = build(tmp_path)
    service.cache.upsert(doc("title", tax_tags=[], title="小规模纳税人办税指南"), "official_online")
    service.cache.upsert(doc("body", tax_tags=[], content_md="小规模纳税人"), "official_online")
    result = service.company_matches("c1")
    assert result["untagged_count"] == 2 and len(result["items"]) == 1
    assert "官网标题" in result["items"][0]["match_reasons"][0]
    assert not result["items"][0]["tax_tags"] and not site.calls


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
        assert client.get("/api/v1/tax-kb/status?region_code=320000").json()["region_code"] == "320000"
        directory = "/api/v1/tax-kb/catalog?source_id=chinatax_12366_guide"
        assert client.get(directory).status_code == 503
        assert client.get(directory + "&scope=auto").status_code == 422
        service.provider.post_transport = lambda *_: _public_json({"json": {"bxznMlList": [{"BH": "66", "MC": "1-合成"}]}})
        response = client.get(directory + "&scope=online")
        assert response.headers["cache-control"] == "private, no-store"
        assert response.json()["items"][0]["id"] == "66"
        assert client.get(directory).json()["mode"] == "cache_fresh"
        assert client.get("/api/v1/tax-kb/documents?scope=online&browse=true").status_code == 422
        assert client.get("/api/v1/tax-kb/documents?scope=local&topic_id=66").status_code == 422
        assert client.get("/api/v1/tax-kb/documents/" + "0" * 24 + "?referrer=" + "f" * 24).status_code == 404
        unconfigured = client.get("/api/v1/tax-kb/documents", params={"q": "小规模纳税人"}).json()
        assert unconfigured["mode"] == "offline_cache" and unconfigured["degraded_reason"] == "TAX_KB_ONLINE_SEARCH_UNCONFIGURED"
        assert client.get("/api/v1/tax-kb/documents", params={"q": "税号 91310000MA1FL0000X"}).json()["detail"]["code"] == "TAX_KB_QUERY_PII"
        assert client.get("/api/v1/tax-kb/documents", params={"authority_level": "C_MEDIA"}).status_code == 422
        invalid = client.get("/api/v1/tax-kb/documents", params={"sort_by": "random"})
        assert invalid.status_code == 422 and invalid.json()["detail"]["code"] == "TAX_KB_FILTER_INVALID"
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


@pytest.mark.parametrize(("raw", "expected"), [
    ("0", "VALID"), (0, "VALID"), (False, "UNKNOWN"), ("1", "INVALID"), ("2", "PARTIAL"), ("9", "UNKNOWN"), (None, "UNKNOWN"),
])
def test_12366_effective_status_maps_only_known_codes(raw, expected):
    from invoice_hub.services.tax_kb_providers import _12366_effective_status

    assert _12366_effective_status(raw) == expected


@pytest.fixture
def tax_https_wire(monkeypatch):
    """Use real urllib handlers and HTTP framing without contacting a proxy or a tax office."""
    import io
    from http.client import HTTPSConnection
    from types import SimpleNamespace
    from urllib import request

    from invoice_hub.services import tax_kb_http

    wire = SimpleNamespace(sockets=[], replies=[], sent=[], proxy={}, readable=False, now=0.0)

    class Socket:
        def __init__(self, conn):
            self.closed = False
            self.route = (conn.host, conn.port, conn._tunnel_host, conn._tunnel_port)
            wire.sockets.append(self)

        def sendall(self, data):
            wire.sent.append(data)

        def makefile(self, *_args):
            return io.BytesIO(wire.replies.pop(0))

        def pending(self):
            return 0

        def close(self):
            self.closed = True

    class Connection(HTTPSConnection):
        def connect(self):
            self.sock = Socket(self)

    monkeypatch.setattr(request, "getproxies", lambda: wire.proxy)
    monkeypatch.setattr(request, "proxy_bypass", lambda _host: False)
    monkeypatch.setattr(tax_kb_http, "HTTPSConnection", Connection)
    monkeypatch.setattr(tax_kb_http, "select", SimpleNamespace(select=lambda r, *_: (r if wire.readable else [], [], [])))
    monkeypatch.setattr(tax_kb_http, "time", SimpleNamespace(monotonic=lambda: wire.now))
    wire.ok = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
    return wire


def test_connections_recheck_host_and_isolate_proxy_and_idle_tunnels(tax_https_wire):
    from invoice_hub.services.tax_kb_http import IDLE_SECONDS

    wire = tax_https_wire
    wire.replies = [wire.ok] * 7
    lookups = []
    provider = OfficialWhitelistProvider(resolver=lambda host: lookups.append(host) or [PUBLIC_IP])
    first = "https://znhd.jiangsu.chinatax.gov.cn:8443/one"
    second = first.replace("jiangsu", "shanghai")
    assert provider._post(first, b"{}").body == b"ok"
    assert provider._get(first).body == b"ok"
    assert len(wire.sockets) == 1
    assert len(lookups) == 2
    provider.resolver = lambda host: ["127.0.0.1"]
    with pytest.raises(UrlBlocked):
        provider._post(first, b"{}")
    assert len(wire.replies) == 5
    provider.resolver = lambda host: [PUBLIC_IP]
    wire.proxy = {"https": "http://proxy.invalid:8080"}
    provider._post(first, b"{}")
    provider._post(second, b"{}")
    provider._post(first, b"{}")
    assert len(wire.sockets) == 3
    assert wire.sockets[1].route == ("proxy.invalid", 8080, "znhd.jiangsu.chinatax.gov.cn", 8443)
    assert wire.sockets[2].route[2] == "znhd.shanghai.chinatax.gov.cn"
    wire.now += IDLE_SECONDS
    provider._get(first)
    assert all(s.closed for s in wire.sockets[:3])
    wire.readable = True
    provider._get(first)
    assert wire.sockets[3].closed and len(wire.sockets) == 5
    provider.close()
    assert all(s.closed for s in wire.sockets)


@pytest.mark.parametrize("reply", [
    b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nshort",
    b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\n\r\n",
    b"",
])
def test_incomplete_or_failed_response_closes_without_replaying(tax_https_wire, reply):
    wire = tax_https_wire
    wire.replies = [wire.ok, reply, wire.ok]
    provider = OfficialWhitelistProvider(resolver=lambda host: [PUBLIC_IP])
    url = f"{FGK}/tax"
    provider._get(url)
    with pytest.raises(ProviderUnavailable):
        provider._post(url, b"{}")
    assert wire.sockets[0].closed and wire.replies == [wire.ok]
    assert provider._get(url).body == b"ok"
    assert len(wire.sockets) == 2
    provider.close()


def test_pool_capacity_exclusive_borrow_and_shutdown(tax_https_wire):
    from invoice_hub.services.tax_kb_http import MAX_IDLE

    wire = tax_https_wire
    wire.replies = [wire.ok] * (MAX_IDLE + 1)
    provider = OfficialWhitelistProvider(resolver=lambda host: [PUBLIC_IP])
    for province in ("jiangsu", "shanghai", "beijing", "fujian", "guangxi"):
        provider._get(f"https://znhd.{province}.chinatax.gov.cn:8443/one")
    assert wire.sockets[0].closed
    assert sum(not sock.closed for sock in wire.sockets) == MAX_IDLE
    route = ("znhd.guangxi.chinatax.gov.cn:8443",) * 2
    pool = provider._connections
    borrowed = pool.take(route)
    assert borrowed and pool.take(route) is None
    provider.close()
    assert not wire.sockets[-1].closed
    pool.release(route, borrowed)
    assert all(s.closed for s in wire.sockets)


def test_default_https_transport_decompresses_gzip_once(monkeypatch):
    import gzip

    import invoice_hub.services.tax_kb_providers as providers

    url = f"{FGK}/gzip-contract"
    payload = b'{"Response":{"Error":null,"Data":"ok"}}'
    compressed = gzip.compress(payload)

    class WireResponse:
        code = 200
        headers = {
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
            "Content-Length": str(len(compressed)),
        }

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _limit):
            return compressed

    class FakeOpener:
        def open(self, request, timeout):
            assert request.full_url == url
            assert timeout == providers.HOP_TIMEOUT
            return WireResponse()

    monkeypatch.setattr(providers, "build_opener", lambda *_args, **_kwargs: FakeOpener())
    provider = OfficialWhitelistProvider(resolver=lambda _host: ["8.8.8.8"])

    response = provider._hop(url, {})

    assert response.body == payload
    assert "content-encoding" not in response.headers
    assert "content-length" not in response.headers
    assert json.loads(providers.decode_body(response))["Response"]["Data"] == "ok"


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
                            "answerList": [{"Answer": "<p>注释：参照国家税务总局公告2099年第9号</p><p>第一条 合成条款正文。</p>"}],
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
    primary = service.search("小规模纳税人", source_id="chinatax_znhd", category="181", scope="online", region_code="320000")
    assert primary["mode"] == "online"
    assert [item["authority_level"] for item in primary["items"]] == ["B_OFFICIAL_QA"]

    qa_id = found["items"][1]["doc_id"]
    statute_id = found["items"][0]["doc_id"]
    qa_detail = service.document(qa_id)
    assert "<script>" not in qa_detail["document"]["content_md"]
    assert qa_detail["document"]["authority_level"] == "B_OFFICIAL_QA"
    assert qa_detail["document"]["effective_status"] == "UNKNOWN"
    assert qa_detail["document"]["publish_date"] is None
    assert qa_detail["relations"]["outgoing"][0]["relation_type"] == "INTERPRETS"

    statute_detail = service.document(statute_id)
    assert statute_detail["document"]["authority_level"] == "A_STATUTE"
    assert statute_detail["document"]["doc_no"] == "国家税务总局公告2021年第5号"
    assert statute_detail["document"]["publish_date"] == "2021-03-31"
    assert statute_detail["document"]["official_url"] == f"{js_host}/znhdzsknsrd/detail?id=345158"
    assert qa_detail["relations"]["outgoing"][0]["official_url"] == statute_detail["document"]["official_url"]
    assert service.search(scope="local", source_id="chinatax_znhd", category="180")["items"][0]["doc_id"] == statute_id
    assert statute_detail["related_qa"][0]["doc_id"] == qa_id

    cal_ok = service.calendar("2099-04", "320000")
    assert cal_ok["status"] == "available" and cal_ok["items"][0]["end_date"] == "2099-04-15"
    assert service.calendar("2099-04", "320000")["mode"] == "cache_fresh"

    cal_empty = service.calendar("2099-12", "320000")
    assert cal_empty["status"] == "unannounced" and "不可视作无需申报" in cal_empty["notice"]
    assert any("getCalendarListForMonth" in c[0] for c in calls)


def test_znhd_empty_answer_never_becomes_a_cached_title(tmp_path):
    service, _, _ = build(tmp_path, znhd_enabled=True)
    url = "https://znhd.jiangsu.chinatax.gov.cn:8443/znhdzsknsrd/?id=88&field=181"

    def empty_answer(target, _headers, _body):
        data = {"knowledgeVO": {"Id": 88}, "questionList": [{"Question": "合成标题"}], "answerList": []}
        return Response(200, {}, json.dumps({"Response": {"Data": data, "Error": None}}).encode(), target)

    service.provider.post_transport = empty_answer
    with pytest.raises(ProviderUnavailable, match="正文"):
        service.provider.fetch_document(url)
    with pytest.raises(ProviderUnavailable, match="文档编号"):
        service.provider.fetch_document(url.replace("id=88", "id=89"))
    assert service.cache.document(doc_key_for(url)) is None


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


def _public_json(data):
    return Response(200, {}, json.dumps(data, ensure_ascii=False).encode())


@pytest.mark.parametrize(("region", "slug", "areas"), [
    ("000000", "beijing", [12703]), ("320000", "jiangsu", [12703, 12717]), ("310000", "shanghai", [12703, 12716]),
])
def test_regional_catalog_browse_page_identity_and_observations(tmp_path, region, slug, areas):
    service, site, clock = build(tmp_path, znhd_enabled=True)
    calls = []
    source = "chinatax_znhd"
    tree = [
        {"value": 37290, "parentId": 0, "label": "业务主题", "children": [
            {"value": 111, "parentId": 37290, "label": "政策法规", "children": [
                {"value": 112, "parentId": 111, "label": "合成业务"}]}]},
        {"value": 37291, "parentId": 0, "label": "场景主题", "children": [
            {"value": 211, "parentId": 37291, "label": "合成场景"}]},
    ]

    def post(url, _headers, body):
        calls.append((url, json.loads(body)))
        assert url.startswith(f"https://znhd.{slug}.chinatax.gov.cn:8443/")
        if url.endswith("getAllGroupList"):
            data = [{"children": [{"value": n} for n in (12704, 12716, 12717)]}]
        elif url.endswith("queryCLassesTree"):
            assert json.loads(body) == {}
            data = tree
        else:
            args = json.loads(body)
            assert args["Zsqy"] == areas and args["Text"] == "" and args["Field"] == "180"
            assert args["Ztfl"] in ([[112], []], [[], [211]], [])
            n = args["PageNumber"]
            data = {"List": [{"id": 100 + n, "question": "合成条目", "field": 180, "ztfl": [112, 211],
                              "yxx": 964, "zsqy": areas, "fwrq": "2099-01-01"}],
                    "Total": 2, "PageSize": 1, "PageNumber": n}
        return _public_json({"Response": {"Data": data}})

    service.provider.post_transport = post
    opts = dict(scope="online", source_id=source, region_code=region, category="180", page_size=1)
    assert service.search(**opts)["mode"] == "online_query_required"
    for changes in ({"topic_id": "112", "browse": True}, {"browse": True, "category": ""}, {"scope": "local", "browse": True}):
        with pytest.raises(TaxKnowledgeError):
            service.search(**(opts | changes))
    assert not calls and not site.calls
    assert len(service.catalog(source, region)["items"]) == 5
    assert service.catalog(source, region, local_only=True)["mode"] == "cache_fresh"
    for changes in ({"topic_id": "111", "category": "181"}, {"topic_id": "999"}, {"topic_id": "37291"},
                    {"topic_id": "112", "region_code": "440300"}):
        with pytest.raises(TaxKnowledgeError):
            service.search(**(opts | changes), browse=True)
    assert len(calls) == 1
    for page in [1, 2]:
        result = service.search(**opts, page=page, topic_id="112", browse=True)
        assert result["total"] == 2 and result["page"] == page and result["sort_scope"] == "page"
        row = result["items"][0]
        assert row["region_code"] == region and row["validity_label"] == "已修改" and row["effective_status"] == "UNKNOWN"
        assert row["official_url"] == f"https://znhd.{slug}.chinatax.gov.cn:8443/znhdzsknsrd/detail?id={100 + page}"
        assert calls[-1][1]["Ztfl"] == [[112], []]
    service.search(**opts, topic_id="211", browse=True)
    assert calls[-1][1]["Ztfl"] == [[], [211]]
    service.search(**opts, browse=True)
    assert calls[-1][1]["Ztfl"] == []
    clock.advance(minutes=31)
    with pytest.raises(TaxKnowledgeError) as expired:
        service.search(**opts, topic_id="112", browse=True)
    assert expired.value.code == "TAX_KB_OFFLINE_UNCACHED" and len(calls) == 5

    def station(**kwargs):
        return next(x for x in service.status(**kwargs)["sources"] if x["source_id"] == source)

    observed = station(region_code=region, probe=True)
    assert observed["host"] == f"znhd.{slug}.chinatax.gov.cn:8443" and observed["last_checked_at"] == service.cache.stamp()
    assert observed["status"] == "online" and station(region_code="440300")["status"] == "unknown"
    count = len(site.calls), len(calls)
    service.update_settings(service.settings() | {"online_enabled": False})
    station(region_code="440300", probe=True)
    assert (len(site.calls), len(calls)) == count


def test_guide_directory_matches_real_path_shape_and_follows_only_an_explicit_official_reference(tmp_path):
    service, site, _ = build(tmp_path)
    source = "chinatax_12366_guide"
    root = "https://12366.chinatax.gov.cn"
    requests = []
    row = {"BH": "g1", "BT": "合成指南", "MLBH": "", "MLMC": "发票办理-合成报送"}
    guide = f"{root}/bsznBLH/getOneBszn?bh=g1"
    law = f"{root}/sscx/detail?code=d1&flag=1"
    site.pages[guide] = Response(200, {}, (
        '<div class="articletitle"><h1>合成指南</h1></div><div class="articlecon">'
        '<p>【申请条件】请核对</p><p>【办理材料】合成文字</p>'
        '<a href="/sscx/detail?code=d1&amp;flag=1">合成引文</a>'
        '<a href="/sscx/detail?code=d1&amp;flag=1&amp;extra=123">无效参数</a>'
        '<a href="https://example.invalid/doc">非法链接</a><script>ignore()</script></div>'
        '<a href="/sscx/detail?code=d2&amp;flag=1">页脚</a>').encode())

    def post(url, _headers, body):
        requests.append(url)
        if url.endswith("getbxznMlList"):
            return _public_json({"json": {"bxznMlList": [{"BH": "11", "MC": "2-发票办理"}]}})
        if url.endswith("getbsznList"):
            assert parse_qs(body.decode()) == {"mlbh": ["11"], "pageIndex": ["1"], "pageSize": ["20"]}
            return _public_json({"json": {"searchResultVO": {"totalRow": 1, "cupage": 1, "pageContent": [row]}}})
        if url.endswith("/toFjList"):
            return Response(503, {})
        assert url.endswith("toDetail") and parse_qs(body.decode()) == {"code": ["d1"]}
        return _public_json({"bean": {"ZLCODE": "d1", "ZLFLAG": "1", "ZLTITLE": "合成法规", "ZLCLJNR": "<p>条款</p>",
                                       "ZLDQMC": "合成地区", "ZLSZ": "999", "ZLSFYX": "2", "ZLWXYY": "调整第一条"}})

    service.provider.post_transport = post
    assert service.catalog(source)["items"][0]["id"] == "11"
    options = dict(source_id=source, topic_id="11", scope="online", browse=True)
    for number, path in (("22", "发票办理-合成报送"), ("", "发票办理其他-合成报送")):
        row.update(MLBH=number, MLMC=path)
        assert service.search(**options)["degraded_reason"] == "TAX_KB_PAGE_MISMATCH"
    row.update(MLBH="", MLMC="发票办理-合成报送")
    parent = service.search(**options)["items"][0]["doc_id"]
    detail = service.document(parent)
    text = detail["document"]["content_md"]
    assert "## 【申请条件】" in text and "## 【办理材料】" in text and "ignore()" not in text
    links = detail["relations"]["outgoing"]
    assert len(links) == 1 and links[0]["official_url"] == law and not links[0]["cached"]
    child = links[0]["doc_id"]
    assert child == doc_key_for(law) and not service.cache.candidate(child)
    for target, flags in [(child, {"referrer": parent, "local_only": True}), (child, {"referrer": "f"*24}),
                          (child, {}), ("0"*24, {"referrer": parent})]:
        with pytest.raises(TaxKnowledgeError):
            service.document(target, **flags)
    assert len(requests) == 4 and len(site.calls) == 1
    article = service.document(child, referrer=parent)["document"]
    assert article["attachments_unavailable"] and article["attachments"] == []
    assert article["region_label"] == "合成地区" and article["tax_tags"] == [] and article["validity_note"] == "调整第一条"
    assert service.document(parent, local_only=True)["relations"]["outgoing"][0]["cached"]
    assert service.document(child, local_only=True)["document"] == article and len(requests) == 6


def test_mixed_law_sort_preserves_page_boundaries_without_native_release_order(tmp_path):
    service, _, _ = build(tmp_path)
    pages = []

    def post(_url, _headers, body):
        form = parse_qs(body.decode())
        assert not {"sortField", "order"} & form.keys()
        n = int(form["page"][0])
        pages.append(n)
        rows = [{"ZLCODE": f"law{n}", "ZLTITLE": f"法规{n}", "ZLFLAG": "1",
                 "ZLBFRQ": f"209{n}-01-01", "ZLFBRQ": "2099-01-01"},
                {"ZLCODE": f"qa{n}", "ZLTITLE": f"问答{n}", "ZLFLAG": "2",
                 "ZLBFRQ": "2080-01-01", "ZLFBRQ": f"209{n}-02-01"}]
        return _public_json({"pageContent": rows, "cupage": n, "totalRow": 4})

    service.provider.post_transport = post
    for n in (1, 2):
        opts = dict(scope="online", source_id="chinatax_12366_law", page=n, page_size=2)
        page = service.search("增值税", sort_by="publish_date_desc", **opts)
        assert page["sort_scope"] == "page" and "仅适用于本页" in page["notice"]
        assert [r["title"] for r in page["items"]] == [f"问答{n}", f"法规{n}"]
        asc = service.search("增值税", sort_by="publish_date_asc", **opts)
        assert asc["items"] == page["items"][::-1] and asc["mode"] == "cache_fresh"
    assert pages == [1, 2]


def test_forms_require_matching_title_and_real_table_and_keep_only_verified_files(tmp_path):
    service, site, _ = build(tmp_path)
    calls = []
    item = {"ZLFLAG": "5", "ZLCODE": "form1", "ZLTITLE": "合成申报表（附表）", "ZLSFYX": "0", "ZLWH": "国税函〔2099〕2号"}
    body = "<table><tr><td>合成申报表</td><td>栏次</td></tr></table><iframe>禁止</iframe>"
    bean = {**item, "ZLCLJNR": body, "ZLTYPEMC": "表证单书-申报类"}

    def post(url, _headers, payload):
        calls.append(url)
        if url.endswith("/search"):
            return _public_json({"pageContent": [item]})
        if url.endswith("toDetail"):
            return _public_json({"bean": bean})
        assert url.endswith("/toFjList") and parse_qs(payload.decode()) == {"code": ["form1"]}
        good = {"fileglid": "form1", "fileid": "001", "filename": "合成附件.xls"}
        return _public_json({"fj_list_flag": 1, "fj_list": [good, good, good | {"fileglid": "other", "fileid": "002"},
                                                           good | {"fileid": "5#unsafe"}, good | {"filename": "<b>"}]})

    service.provider.post_transport = post
    hit = service.search("申报表", source_id="chinatax_12366_law", scope="online")["items"][0]
    assert hit["official_url"].endswith("/sscx/bzdsDetail?code=form1&flag=5")
    assert hit["authority_level"] == "B_INTERPRETATION" and hit["doc_no"] is None and hit["effective_status"] == "UNKNOWN"
    for bad in ({"ZLCODE": "other"}, {"ZLFLAG": "1"}, {"ZLTITLE": "合成申报表（错误）"}, {"ZLTYPEMC": "其它"},
                {"ZLCLJNR": "<p>合成申报表</p>"}, {"ZLCLJNR": "<table><td>别的表</td></table>"}):
        original = bean.copy()
        bean.update(bad)
        with pytest.raises(TaxKnowledgeError):
            service.document(hit["doc_id"])
        bean.update(original)
        assert service.cache.stats()["document_count"] == 0 and not any(url.endswith("toFjList") for url in calls)
    result = service.document(hit["doc_id"])["document"]
    assert "合成申报表" in result["content_md"] and "禁止" not in result["content_md"]
    assert result["attachments"] == [{"name": "合成附件.xls", "size_bytes": None,
                                      "url": "https://12366.chinatax.gov.cn/sscx/downloadFile?fileid=001"}]
    assert service.document(hit["doc_id"], local_only=True)["document"] == result
    assert len(calls) == 9 and not site.calls


def test_znhd_material_links_dates_and_same_site_citations(tmp_path):
    service, site, clock = build(tmp_path, znhd_enabled=True)
    path = "https://static.tpass.chinatax.gov.cn/znhd/znzsNsrd/gy/v1/download/upload/material/1/20990101/" + "a"*32 + ".pdf"
    good = {"Name": "测试附件.pdf", "Path": path, "FileSize": 1920}
    material = [good, good | {"Path": path + "?redirect=bad"}, good | {"Path": path.replace(".pdf", ".exe")},
                good | {"Path": path.replace("static.tpass.", "evil.")}, good | {"Name": "已删除", "Del": True}]
    seen = []
    row = {"id": 9, "question": "合成政策", "field": 180, "yxx": 963, "zsqy": [12703]}

    def post(url, _headers, payload):
        seen.append(url)
        if url.endswith("listKnowledge"):
            data = {"List": [row]}
        elif url.endswith("getAnnotationById"):
            data = []
        else:
            kid = json.loads(payload)["KnowledgeId"]
            article = ('<p>阅读正文</p><a href="/templateUrl?id=8">条款</a><a href="/templateUrl?id=9">自身</a>'
                       '<a href="/templateUrl?id=8&amp;other=bad">额外参数</a>'
                       '<a href="https://znhd.shanghai.chinatax.gov.cn:8443/templateUrl?id=7">其它站点</a>')
            data = {"knowledgeVO": {"Id": kid, "PublishTime": "2099-01-01", "OpenToField": ",180,"},
                    "questionList": [{"Question": "合成政策"}], "answerList": [{"Answer": article}],
                    "materialList": material if kid == 9 else []}
        return _public_json({"Response": {"Data": data}})

    service.provider.post_transport = post
    opts = dict(scope="online", source_id="chinatax_znhd", region_code="320000", category="180")
    hit = service.search("增值税", **opts)["items"][0]
    parent = service.document(hit["doc_id"])
    article = parent["document"]
    assert article["publish_date"] is None and article["effective_status"] == "VALID"
    assert article["attachments"] == [{"name": "测试附件.pdf", "size_bytes": 1920, "url": path}]
    assert service.document(hit["doc_id"], local_only=True)["document"] == article
    assert len(seen) == 3 and not site.calls
    assert len(parent["relations"]["outgoing"]) == 1
    link = parent["relations"]["outgoing"][0]
    assert link["official_url"].endswith("/znhdzsknsrd/detail?id=8")
    child = service.document(link["doc_id"], referrer=hit["doc_id"])
    assert child["document"]["raw_url"].endswith("/znhdzsknsrd/?id=8")
    assert not any("static.tpass" in url for url in seen)
    with pytest.raises(UrlBlocked):
        validate_url(path)
    clock.advance(minutes=31)
    row.update(yxx=966, fwrq="2098-01-02")
    changed = service.search("增值税", **opts)["items"][0]
    assert changed["cached"] and changed["validity_label"] == "全文废止" and changed["effective_status"] == "INVALID"
    assert changed["publish_date"] == "2098-01-02"
    assert service.document(hit["doc_id"], local_only=True)["stale"]
    refreshed = service.document(hit["doc_id"])["document"]
    assert refreshed["validity_label"] == "全文废止" and refreshed["effective_status"] == "INVALID"
    assert not service.document(hit["doc_id"], local_only=True)["stale"]
    # Even a same-second change must remain visible after the page snapshot expires.
    row.update(yxx=964)
    service.search("政策", **opts)
    clock.advance(minutes=31)
    assert service.cache.search_metadata(hit["doc_id"], hit["raw_url"]) is None
    assert service.document(hit["doc_id"], local_only=True)["stale"]


def test_cache_migration_rolls_back_new_columns_and_retries_cleanly(tmp_path):
    service, _, _ = build(tmp_path)
    cache = service.cache
    saved = cache.upsert(doc("legacy"), "curated_seed", pinned=True)
    with sqlite3.connect(cache.path) as db:
        db.executescript("""
            ALTER TABLE tax_kb_documents DROP COLUMN extras_json;
            ALTER TABLE tax_kb_source_status DROP COLUMN last_checked_at;
            UPDATE tax_kb_meta SET value='2' WHERE key='schema_version';
            CREATE TRIGGER refuse_upgrade BEFORE UPDATE OF value ON tax_kb_meta
            WHEN OLD.key='schema_version' BEGIN SELECT RAISE(ABORT, 'blocked'); END;
        """)
    reopened = tax_kb_cache.TaxKnowledgeCache(cache.path)
    with pytest.raises(sqlite3.IntegrityError, match="blocked"):
        reopened.meta("schema_version")
    with db:
        assert db.execute("SELECT value FROM tax_kb_meta WHERE key='schema_version'").fetchone()[0] == "2"
        assert "extras_json" not in {r[1] for r in db.execute("PRAGMA table_info(tax_kb_documents)")}
        assert "last_checked_at" not in {r[1] for r in db.execute("PRAGMA table_info(tax_kb_source_status)")}
        db.execute("DROP TRIGGER refuse_upgrade")
    db.close()
    assert reopened.meta("schema_version") == "3"
    assert reopened.document(saved["doc_key"])["document"]["cache_pinned"]


def test_cache_v2_readonly_is_byte_stable_then_v3_accounts_for_extras(tmp_path):
    service, _, _ = build(tmp_path)
    cache = service.cache
    row = cache.upsert(doc("legacy"), "curated_seed", pinned=True)
    with sqlite3.connect(cache.path) as db:
        db.execute("ALTER TABLE tax_kb_documents DROP COLUMN extras_json")
        db.execute("ALTER TABLE tax_kb_source_status DROP COLUMN last_checked_at")
        db.execute("UPDATE tax_kb_meta SET value='2' WHERE key='schema_version'")
    db.close()
    before = {p.name: p.read_bytes() for p in cache.path.parent.iterdir() if p.is_file()}
    reopened = tax_kb_cache.TaxKnowledgeCache(cache.path)
    assert reopened.search("", filters={}, limit=1, readonly=True)[0]["doc_key"] == row["doc_key"]
    assert before == {p.name: p.read_bytes() for p in cache.path.parent.iterdir() if p.is_file()}
    assert reopened.meta("schema_version") == "3"
    saved = reopened.document(row["doc_key"])["document"]
    assert saved["cache_pinned"] and saved["extras_json"] == "{}"
    augmented = doc("legacy", validity_note="失效说明", attachments=[{"url": "https://bad.invalid/a"}])
    assert reopened.upsert(augmented, "curated_seed")["extras_json"] == "{}"
    with_meta = reopened.upsert(augmented, "official_online")
    assert with_meta["byte_size"] - row["byte_size"] == len(with_meta["extras_json"].encode()) - 2
    assert reopened.stats()["pinned_bytes"] == with_meta["byte_size"]
    assert service.document(row["doc_key"], local_only=True)["document"]["attachments"] == []
