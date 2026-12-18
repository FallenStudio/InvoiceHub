"""Isolated, synthetic localhost fixture for wave0_sources_taxkb_e2e.mjs. Never uses local config."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs

import uvicorn

from invoice_hub.api.app import create_app
from invoice_hub.monitoring.state import MonitorState
from invoice_hub.monitoring.sync import MonitorSynchronizer
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.services.tax_kb_providers import OfficialWhitelistProvider, Response
from invoice_hub.targets import target_profile_for
from invoice_hub.targets.companies import company_taxpayer_for

BASE_DOC_URL = "https://www.chinatax.gov.cn/chinatax/n359/c5210000/content.html"
AMEND_DOC_URL = "https://www.chinatax.gov.cn/chinatax/n359/c5260001/content.html"
QA_DOC_URL = "https://12366.chinatax.gov.cn/chinatax/n359/qa20260008.html"


def _build_synthetic_seed() -> dict:
    documents = [
        {
            "external_key": BASE_DOC_URL,
            "raw_url": BASE_DOC_URL,
            "authority_level": "A_STATUTE",
            "source_type": "REGULATION",
            "doc_no": "财税2023第19号",
            "doc_no_norm": "财税2023第19号",
            "title": "关于增值税小规模纳税人减免增值税政策的合成公告",
            "region_code": "000000",
            "tax_tags": ["增值税", "小规模纳税人"],
            "issuer": "财政部 国家税务总局",
            "publish_date": "2023-08-02",
            "effective_from": "2023-08-01",
            "effective_to": "2027-12-31",
            "effective_status": "VALID",
            "pinned": False,
            "content_md": "\n".join(
                [
                    "## 第一条 免征门槛",
                    "",
                    "对月销售额10万元以下（含本数）的增值税小规模纳税人，免征增值税。<script>window.__xss=1</script> [安全核验](https://www.chinatax.gov.cn/)",
                    "",
                    "## 第二条 减按征收率",
                    "",
                    "增值税小规模纳税人适用3%征收率的应税销售收入，减按1%征收率征收增值税；适用3%预征率的预缴增值税项目，减按1%预征率预缴增值税。",
                    "",
                    "| 适用口径 | 减免政策 |",
                    "| --- | --- |",
                    "| 月销 ≤ 10 万 | 免征增值税 |",
                ]
            ),
            "insight": {
                "one_sentence": "月销售额 10 万以下免征增值税，超门槛部分一般按 3% 减按 1% 执行。",
                "applicability_checklist": [
                    "已完成增值税小规模纳税人登记",
                    "按月/按季合并核对不含税销售额门槛",
                ],
                "action_steps": [
                    {
                        "text": "逐月核对不含税销售额是否在 10 万元以内，并在申报表免税栏填报。",
                        "clause_ref": "对月销售额10万元以下（含本数）的增值税小规模纳税人，免征增值税。",
                    }
                ],
                "pitfalls": [
                    {
                        "text": "开具增值税专用发票部分放弃免税并按规定计税。",
                        "clause_ref": "减按1%征收率征收增值税",
                    }
                ],
                "cpa_notes": [{"text": "跨区预缴项目同步按 1% 预征率计缴。"}],
                "review_status": "ai_draft",
                "model_version": "synthetic-wave0",
                "prompt_version": "k1-v1",
            },
        },
        {
            "external_key": AMEND_DOC_URL,
            "raw_url": AMEND_DOC_URL,
            "authority_level": "A_STATUTE",
            "source_type": "REGULATION",
            "doc_no": "财税2026第1号",
            "doc_no_norm": "财税2026第1号",
            "title": "小规模纳税人减免政策续延合成通知",
            "region_code": "000000",
            "tax_tags": ["增值税", "小规模纳税人"],
            "issuer": "财政部 国家税务总局",
            "publish_date": "2026-01-15",
            "effective_from": "2026-01-01",
            "effective_to": "2027-12-31",
            "effective_status": "VALID",
            "pinned": False,
            "content_md": "为继续支持小微企业发展，将现行小规模纳税人增值税减免政策延续执行至2027年12月31日。",
            "relations": [
                {
                    "relation_type": "AMENDS",
                    "to_raw_url": BASE_DOC_URL,
                    "to_external_key": BASE_DOC_URL,
                    "to_doc_no": "财税2023第19号",
                    "affected_clauses": "第二条",
                    "note": "减免期限延至 2027 年末",
                }
            ],
        },
        {
            "external_key": QA_DOC_URL,
            "raw_url": QA_DOC_URL,
            "authority_level": "B_OFFICIAL_QA",
            "source_type": "FAQ",
            "doc_no": "12366-2026-08",
            "doc_no_norm": "12366-2026-08",
            "title": "12366问答：季度 30 万以下小规模如何开具数电票？",
            "region_code": "000000",
            "tax_tags": ["数电票", "小规模纳税人"],
            "issuer": "国家税务总局 12366 纳税服务平台",
            "publish_date": "2026-02-10",
            "effective_from": "2026-02-10",
            "effective_to": None,
            "effective_status": "VALID",
            "pinned": False,
            "content_md": "答：按季申报的增值税小规模纳税人季度销售额未超过30万元的，可选择开具免税普通发票；如客户确需增值税专用发票，可就对应销售额放弃免税并按减按1%开具。",
            "relations": [
                {
                    "relation_type": "INTERPRETS",
                    "to_raw_url": BASE_DOC_URL,
                    "to_external_key": BASE_DOC_URL,
                    "to_doc_no": "财税2023第19号",
                    "affected_clauses": "第一条",
                    "note": "解释免征期间数电票与专票开具选择",
                }
            ],
        },
    ]
    canonical = json.dumps(documents, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "schema": "invoicehub.tax_kb.seed/1",
        "sha256": hashlib.sha256(canonical).hexdigest(),
        "documents": documents,
    }


def create_fixture(root: Path):
    company = root / "Wave0 测试商贸公司"
    watch = company / "成本发票"
    watch.mkdir(parents=True)
    share_dir = root / "合成共享盘"
    share_dir.mkdir(parents=True)

    xml = """<?xml version="1.0" encoding="UTF-8"?>
<EInvoice><Header><InvoiceNumber>25322000000043426901</InvoiceNumber><IssueDate>2026-12-01</IssueDate>
<SellerName>合成供应商</SellerName><BuyerName>Wave0 测试商贸公司</BuyerName>
<TotalAmWithoutTax>100.00</TotalAmWithoutTax><TotalTaxAm>1.00</TotalTaxAm>
<TotalTaxIncludedAmount>101.00</TotalTaxIncludedAmount></Header>
<IssuItemInformation><ItemName>*服务*技术咨询</ItemName><SpecMod>标准</SpecMod><MeaUnits>项</MeaUnits>
<Quantity>1</Quantity><UnPrice>100.00</UnPrice><Amount>100.00</Amount><TaxRate>0.01</TaxRate><ComTaxAm>1.00</ComTaxAm>
<TotalTaxIncludedAmount>101.00</TotalTaxIncludedAmount></IssuItemInformation></EInvoice>"""
    (watch / "25322000000043426901.xml").write_text(xml, encoding="utf-8")
    (share_dir / "25322000000043426902.xml").write_text(xml, encoding="utf-8")

    config = root / "fixture.json"
    config.write_text(json.dumps({"watch_dir": "Wave0 测试商贸公司/成本发票", "runtime_dir": "runtime"}), encoding="utf-8")
    BackgroundSyncService.run_background_diagnostics = lambda *args, **kwargs: None

    app = create_app(root, config_path=str(config))
    state = app.state.invoice_hub
    created = state.companies.create_company(
        {
            "revision": 0,
            "name": "Wave0 测试商贸公司",
            "root_dir": str(company),
            "taxpayer_periods": [{"effective_from": "2026-01", "taxpayer_type": "small_scale"}],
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

    # Register isolated synthetic mounted + SFTP sources for W0-2 UI inspection.
    state_sources = app.state.server_sources
    state_sources.add({"protocol": "mounted", "name": "合成财务共享盘", "root": str(share_dir)})
    sftp_source = state_sources.add(
        {
            "protocol": "sftp",
            "name": "远端SFTP资料库",
            "root": "/invoices",
            "host": "files.example.test",
            "port": 22,
            "username": "reader",
        }
    )
    with state_sources.lock:
        raw_profile = state_sources.profiles[sftp_source["id"]]
        state_sources._replace(raw_profile, connection="auth_required", error_code="auth_required", error="需要配置 SFTP 认证凭据")

    # Seed public tax knowledge base documents cleanly with canonical SHA-256 verification.
    app.state.tax_kb.import_seed(_build_synthetic_seed())
    # Prevent DELETE /notes from sending synthetic E2E artifacts to the user's real OS Trash.
    app.state.tax_kb.notes._trash_fn = lambda path: path.unlink() or "deleted"
    # Install deterministic offline synthetic transports for the three login-free sources so real
    # Chrome E2E validates calendar + online/local search without touching external internet hosts.
    incomplete_articles = {99016}

    def _knowledge_row(n: int) -> dict:
        row = {"id": 99000 + n, "question": f"合成增值税办理事项（第 {n} 项）", "field": 184, "zsqy": [12703]}
        samples = {
            1: {"question": "关于增值税申报资料的公告（合成示例）", "field": 180,
                "fwzh": "国税函〔2099〕1号", "fwrq": "2099-01-09"},
            2: {"question": "如何查看已提交的增值税申报表？（合成示例）", "field": 181},
            3: {"question": "增值税申报资料清单（合成示例）", "field": 182},
            4: {"question": "增值税申报表及附列资料（合成示例）", "field": 183},
        }
        return row | samples.get(n, {})

    def _synthetic_get(url: str, _headers: dict) -> Response:
        if "/bsznBLH/getOneBszn?" in url:
            body = ('<div class="articletitle"><h1>合成增值税办税指南</h1></div>'
                    '<div class="articlecon"><p>【办理材料】</p><p>合成正文与办理资料。</p>'
                    '<a href="/sscx/detail?code=law-synthetic&amp;flag=1">合成法条依据</a></div>')
            return Response(200, {"content-type": "text/html; charset=utf-8"}, body.encode(), url)
        if url.startswith("https://www.chinatax.gov.cn/search5/search/s?"):
            payload = {
                "searchResultAll": {
                    "searchTotal": [
                        {
                            "title": "关于增值税小规模纳税人减免增值税政策的合成公告",
                            "url": "http://fgk.chinatax.gov.cn/zcfgk/c102416/c5210457/content.html",
                            "column": "政策法规",
                            "pubName": "财政部 国家税务总局",
                            "cwrq": "2023-08-02 00:00:00",
                            "content": "财政部 税务总局公告2023年第19号 合成在线政策摘要",
                        }
                    ]
                }
            }
            return Response(200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8"), url)
        return Response(200, {"content-type": "text/html; charset=utf-8"}, b"<html><title>ok</title></html>", url)

    def _synthetic_post(url: str, _headers: dict, body: bytes) -> Response:
        form = parse_qs(body.decode("utf-8"))
        if url.endswith("/getAllGroupList"):
            return Response(200, {}, b'{"Response":{"Data":[{"children":[{"value":12704},{"value":12745}]}]}}', url)
        if url.endswith("/queryCLassesTree"):
            tree = [{"label": "业务主题", "value": 37290, "parentId": 0, "children": [
                {"label": "政策法规", "value": 123, "parentId": 37290, "children": [
                    {"label": "增值税", "value": 456, "parentId": 123}]}]}]
            return Response(200, {}, json.dumps({"Response": {"Data": tree}}).encode(), url)
        if url.endswith("/bsznBLH/getbxznMlList"):
            return Response(200, {}, json.dumps({"json": {"bxznMlList": [{"BH": "505", "MC": "1-申报纳税"}]}}).encode(), url)
        if url.endswith("/sscx/toFjList"):
            entry = {"fileid": "555", "fileglid": "law-synthetic", "filename": "合成说明.pdf"}
            return Response(200, {}, json.dumps({"fj_list_flag": 1, "fj_list": [entry]}).encode(), url)
        if url == "https://12366.chinatax.gov.cn/sscx/toDetail":
            bean = {"ZLCODE": "law-synthetic", "ZLFLAG": "1", "ZLTITLE": "增值税合成法条",
                    "ZLWH": "国税函〔2026〕1号", "ZLBFRQ": "2026-06-01", "ZLDQMC": "合成地区", "ZLCLJNR": "<p>合成正文与办理资料。</p>"}
            return Response(200, {}, json.dumps({"bean": bean}).encode(), url)
        if url == "https://12366.chinatax.gov.cn/bsznBLH/getbsznList":
            row = {"MLMC": "申报纳税-增值税申报", "BH": "guide-synthetic", "BT": "合成增值税办税指南", "FBSJ": "2026-05-01"}
            payload = {"json": {"searchResultVO": {"pageContent": [row]}}}
            return Response(200, {"content-type": "application/json"}, json.dumps(payload).encode(), url)
        if url == "https://12366.chinatax.gov.cn/sscx/search":
            row = {"ZLCODE": "law-synthetic", "ZLFLAG": "1", "ZLTITLE": "增值税合成法条",
                   "ZLWH": "国税函〔2026〕1号", "ZLBFRQ": "2026/6/1"}
            return Response(200, {"content-type": "application/json"}, json.dumps({"pageContent": [row]}).encode(), url)
        if url == "https://12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth":
            month_raw = (form.get("ny") or ["202612"])[0]
            ym = f"{month_raw[:4]}-{month_raw[4:6]}" if len(month_raw) == 6 else "2026-12"
            ssjg = (form.get("ssjg") or [""])[0]
            authority = "江苏省税务局" if ssjg == "132000000" else "国家税务总局"
            payload = {
                "statusCode": "200",
                "json": {
                    "list": [
                        {"rlid": "c1", "bssz": "增值税、消费税及附加税费申报", "bskssj": f"{ym}-01 00:00:00", "bsjssj": f"{ym}-15 00:00:00", "ssjg": ssjg or "000000000", "ssjgmc": authority, "bz": "按月/按季申报纳税人"},
                        {"rlid": "c2", "bssz": "企业所得税预缴申报", "bskssj": f"{ym}-01 00:00:00", "bsjssj": f"{ym}-15 00:00:00", "ssjg": ssjg or "000000000", "ssjgmc": authority, "bz": ""},
                        {"rlid": "c3", "bssz": "个人所得税扣缴申报", "bskssj": f"{ym}-01 00:00:00", "bsjssj": f"{ym}-15 00:00:00", "ssjg": ssjg or "000000000", "ssjgmc": authority, "bz": ""},
                        {"rlid": "c4", "bssz": "用人单位社会保险费申报缴纳", "bskssj": f"{ym}-01 00:00:00", "bsjssj": f"{ym}-25 00:00:00", "ssjg": ssjg or "000000000", "ssjgmc": authority, "bz": ""},
                        {"rlid": "c5", "bssz": "数电票蓝字发票开具与红字确认常年提醒", "bskssj": "2024-01-01 00:00:00", "bsjssj": "2029-12-31 00:00:00", "ssjg": ssjg or "000000000", "ssjgmc": authority, "bz": "常年办税事项"},
                    ]
                },
            }
            return Response(200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8"), url)
        if "znhd." in url and url.endswith("/search/v1/listKnowledge"):
            request = json.loads(body)
            if request["Field"] == "180":
                data = {"PageNumber": 1, "Total": 1, "List": [_knowledge_row(1) | {"ztfl": [456], "yxx": 964}]}
                return Response(200, {}, json.dumps({"Response": {"Data": data}}).encode(), url)
            if request["PageSize"] == 10 and not request["Field"]:
                page = request["PageNumber"]
                rows = [_knowledge_row(n) for n in range((page - 1) * 10 + 1, min(page * 10, 23) + 1)]
                data = {"PageNumber": page, "PageSize": 10, "Total": 23, "List": rows}
                return Response(200, {}, json.dumps({"Response": {"Data": data}}).encode(), url)
            payload = {
                "Response": {"Error": None, "Data": {"List": [{
                    "id": "99001", "question": "12366问答：增值税小规模纳税人免税优惠如何适用？",
                    "field": "181",
                }]}},
            }
            return Response(200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8"), url)
        if "znhd." in url and url.endswith("/getAnswerAndQuestionByDomainId"):
            kid = json.loads(body)["KnowledgeId"]
            article = _knowledge_row(kid - 99000)
            data = {
                "knowledgeVO": {"Id": kid, "OpenToField": f",{article['field']},"},
                "questionList": [{"Question": article["question"]}],
                "answerList": [{"Answer": "<p>本页为合成的办理流程与申请材料说明。</p>"}],
            }
            if kid == 99001:
                data["materialList"] = [{"Name": "合成附件.xlsx", "FileSize": 2048, "Del": False,
                                         "Path": "https://static.tpass.chinatax.gov.cn/znhd/znzsNsrd/gy/v1/download/"
                                                 "upload/material/1/20261201/" + "a" * 32 + ".xlsx"}]
            if kid in incomplete_articles:
                incomplete_articles.remove(kid)
                data["answerList"] = []
            return Response(200, {}, json.dumps({"Response": {"Data": data}}).encode(), url)
        if "znhd." in url and url.endswith("/getAnnotationById"):
            return Response(200, {}, b'{"Response":{"Data":[]}}', url)
        return Response(404, {}, b"", url)

    app.state.tax_kb.provider = OfficialWhitelistProvider(
        transport=_synthetic_get,
        post_transport=_synthetic_post,
        resolver=lambda _host: ["114.114.114.114"],
        query_guard=app.state.tax_kb._guard,
        fgk_enabled=True,
        znhd_enabled=True,
    )
    from invoice_hub.storage.tax_kb_cache import doc_key_for

    base_doc_id = doc_key_for(BASE_DOC_URL)
    app.state.tax_kb.create_note({
        "note_id": "wave0-small-scale-guide",
        "title": "小规模纳税人免征增值税与开票实务备忘",
        "body_md": "## 实务操作口径\n\n- 确认月销售额是否未超过 10 万元免税门槛 [依据：对月销售额10万元以下（含本数）的增值税小规模纳税人，免征增值税。]\n- 超门槛部分开具普通发票与专用发票分开归集 [依据：减按1%征收率征收增值税]",
        "author_kind": "external_agent",
        "agent_source": "workbuddy",
        "review_status": "ai_draft",
        "tax_tags": ["增值税", "小规模纳税人"],
        "region_code": "000000",
        "related_docs": [{"doc_id": base_doc_id}],
    })
    return app, company_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="invoicehub-wave0-taxkb-") as temporary:
        root = args.root or Path(temporary)
        if any(root.iterdir()):
            parser.error("Fixture root must be an empty temporary directory")
        app, company_id = create_fixture(root)
        print(json.dumps({"company_id": company_id, "port": args.port}), flush=True)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
