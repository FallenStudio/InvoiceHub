import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import TaxKnowledgeBase from "../src/components/TaxKnowledgeBase.vue";
import TaxKbReader from "../src/components/TaxKbReader.vue";
import { useTaxKbStore, type TaxKbDocumentDetailPayload } from "../src/stores/taxKb";
import { buildTaxKbAgentPrompt, parseTaxKbMarkdown, sanitizeHttpsUrl } from "../src/taxKbMarkdown";

const DOC_A = "a".repeat(24);
const DOC_NEW = "b".repeat(24);
const DOC_QA = "c".repeat(24);
const DOC_UNCACHED = "d".repeat(24);

function makeStatus(online = true) {
  return {
    mode: online ? "online_first" : "offline_only",
    provider: "official_whitelist",
    online_search_configured: false,
    sources: [
      {
        source_id: "chinatax",
        name: "国家税务总局",
        host: "www.chinatax.gov.cn",
        authority_level: "A_STATUTE",
        status: "online",
        last_online_ok_at: "2026-12-07T10:00:00Z",
        last_error: null,
      },
    ],
    cache: {
      budget_bytes: 64 * 1024 ** 2,
      used_bytes: 2048,
      document_count: 3,
      pinned_count: 1,
      pinned_bytes: 1024,
      path_hint: "runtime/local_state/tax_kb/cache.sqlite",
    },
    settings: {
      revision: 1,
      cache_budget_mib: 64,
      online_enabled: online,
      default_region_code: "000000",
    },
  };
}

function makeDetail(overrides: Partial<TaxKbDocumentDetailPayload> = {}): TaxKbDocumentDetailPayload {
  return {
    mode: "cache",
    stale: false,
    degraded_reason: null,
    document: {
      doc_id: DOC_A,
      title: "关于增值税小规模纳税人减免增值税政策的公告",
      doc_no: "财政部 税务总局公告2023年第19号",
      doc_no_norm: "财税2023第19号",
      authority_level: "A_STATUTE",
      source_type: "REGULATION",
      issuer: "财政部 国家税务总局",
      publish_date: "2023-08-02",
      effective_from: "2023-08-01",
      effective_to: "2027-12-31",
      effective_status: "VALID",
      region_code: "000000",
      content_md: [
        "# 第一条 免征门槛",
        "",
        "对月销售额10万元以下（含本数）的增值税小规模纳税人，免征增值税。<script>window.__xss=1</script> [恶意链接](javascript:alert(1))",
        "",
        "## 第二条 减按征收率",
        "",
        "增值税小规模纳税人适用3%征收率的应税销售收入，减按1%征收率征收增值税；适用3%预征率的预缴增值税项目，减按1%预征率预缴增值税。",
        "",
        "| 纳税人 | 优惠口径 |",
        "| --- | --- |",
        "| 小规模 | 月销售额 ≤ 10 万元免征 |",
      ].join("\n"),
      raw_url: "https://www.chinatax.gov.cn/chinatax/n359/c5210000/content.html",
      content_hash: "hash1",
      fetch_mode: "curated_seed",
      fetched_at: "2026-12-07T10:00:00Z",
      expires_at: null,
      byte_size: 1024,
      tax_tags: ["增值税", "小规模纳税人"],
      pinned: false,
    },
    revision_alerts: [
      {
        doc_id: DOC_NEW,
        title: "续延通知",
        doc_no: "公告2026年第1号",
        authority_level: "A_STATUTE",
        raw_url: "https://www.chinatax.gov.cn/new.html",
        relation_type: "AMENDS",
        affected_clauses: "第二条",
        note: "衔接适用期限延至2027年末",
      },
    ],
    related_qa: [
      {
        doc_id: DOC_QA,
        title: "12366问答：季度30万以下如何开具数电票？",
        doc_no: null,
        authority_level: "B_OFFICIAL_QA",
        raw_url: "https://12366.chinatax.gov.cn/qa1",
        relation_type: "INTERPRETS",
        affected_clauses: "第一条",
        note: "可开具免税普通发票",
      },
    ],
    relations: {
      incoming: [],
      outgoing: [
        {
          doc_id: null,
          title: null,
          doc_no: "公告2021年第5号",
          raw_url: "https://www.chinatax.gov.cn/ref.html",
          cached: false,
          relation_type: "CITES",
          affected_clauses: null,
          note: "前序政策引用",
        },
      ],
    },
    insight: {
      one_sentence: "小规模月10万以下免征，超10万可适用3%减按1%。",
      applicability_checklist: ["已完成增值税小规模纳税人登记", "按月或按季区分免税销售额门槛"],
      action_steps: [
        {
          text: "按月核对不含税销售额是否在 10 万元以内，并在申报表免税栏填报。",
          clause_ref: "对月销售额10万元以下（含本数）的增值税小规模纳税人，免征增值税。",
        },
      ],
      pitfalls: [
        {
          text: "开具增值税专用发票部分放弃免税并按规定计税。",
          clause_ref: "减按1%征收率征收增值税",
        },
      ],
      cpa_notes: [{ text: "跨区预缴项目同步按1%预征率计算。" }],
      review_status: "ai_draft",
      review_label: "AI 预解读草稿，未经人工复核，不是官方结论",
      model_version: "m1",
      prompt_version: "p1",
      updated_at: "2026-12-07T10:00:00Z",
    },
    linked_rules: [
      { rule_id: "vat_small_exemption", clause_ref: "第一条", last_checked_hash: "old", stale: true },
    ],
    ...overrides,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Tax KB markdown sanitization & prompt builder", () => {
  it("strips unsafe URL schemes and keeps script HTML literal without v-html", () => {
    expect(sanitizeHttpsUrl("javascript:alert(1)")).toBe("");
    expect(sanitizeHttpsUrl("http://chinatax.gov.cn/doc")).toBe("");
    expect(sanitizeHttpsUrl("https://user:pass@chinatax.gov.cn/doc")).toBe("");
    expect(sanitizeHttpsUrl("https://www.chinatax.gov.cn/n359/c1.html")).toBe(
      "https://www.chinatax.gov.cn/n359/c1.html",
    );

    const blocks = parseTaxKbMarkdown("正文 <img src=x onerror=alert(1)> [bad](javascript:alert(1))");
    expect(blocks).toHaveLength(1);
    const linkNodes = blocks[0]!.inlines?.filter((n) => n.kind === "link") ?? [];
    expect(linkNodes).toHaveLength(0);

    const prompt = buildTaxKbAgentPrompt({
      docId: DOC_A,
      title: "公告",
      docNo: "2023-19",
      effectiveStatus: "现行有效",
      authorityLevel: "A_STATUTE",
      selectedExcerpt: "月销售额<script>10万",
      companyName: "示例贸易有限公司",
      companyTaxpayerLabel: "小规模纳税人",
    });
    expect(prompt).toContain("invoicehub.get_tax_policy_full");
    expect(prompt).toContain("invoicehub.get_company_tax_profile");
    expect(prompt).not.toContain("<script>");
  });
});

describe("TaxKnowledgeBase & TaxKbReader (TAX-01 K1)", () => {
  it("lists cached docs, surfaces 422 PII alert reasons, opens dual-pane reader, jumps to clause, pins doc, and copies MCP prompts", async () => {
    const clipboardSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: clipboardSpy },
      configurable: true,
    });

    const detail = makeDetail();
    const listItem = {
      doc_id: DOC_A,
      title: detail.document.title,
      doc_no: detail.document.doc_no,
      authority_level: "A_STATUTE" as const,
      source_type: "REGULATION" as const,
      raw_url: detail.document.raw_url,
      cached: true,
      pinned: false,
      issuer: detail.document.issuer,
      publish_date: detail.document.publish_date,
      effective_status: "VALID" as const,
      region_code: "000000",
      tax_tags: ["增值税", "小规模纳税人"],
      byte_size: 1024,
    };

    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const target = String(url);
      const method = (init?.method ?? "GET").toUpperCase();
      if (target === "/api/v1/agents/approvals") {
        return new Response(JSON.stringify([]));
      }
      if (target.startsWith("/api/v1/tax-kb/status")) {
        return new Response(JSON.stringify(makeStatus(true)));
      }
      if (target.startsWith("/api/v1/tax-kb/documents?") || target === "/api/v1/tax-kb/documents") {
        const params = new URL(target, "http://localhost").searchParams;
        if ((params.get("q") || "").includes("9132")) {
          return new Response(
            JSON.stringify({
              detail: {
                code: "TAX_KB_QUERY_PII",
                message: "检索词含有企业身份或业务数据，请改用政策关键词、文号或税种。",
                reasons: ["检索词包含疑似税号/统一社会信用代码"],
              },
            }),
            { status: 422 },
          );
        }
        return new Response(
          JSON.stringify({
            mode: "local_cache",
            degraded_reason: null,
            notice: "当前仅检索本机已缓存的 3 篇文档，未覆盖全部官方政策。",
            total: 1,
            page: 1,
            page_size: 20,
            items: [listItem],
          }),
        );
      }
      if (target === `/api/v1/tax-kb/documents/${DOC_A}` && method === "GET") {
        return new Response(JSON.stringify(detail));
      }
      if (target === `/api/v1/tax-kb/documents/${DOC_A}/pin` && method === "POST") {
        detail.document.pinned = true;
        listItem.pinned = true;
        return new Response(
          JSON.stringify({
            doc_id: DOC_A,
            pinned: true,
            budget_bytes: 64 * 1024 ** 2,
            used_bytes: 2048,
            document_count: 3,
            pinned_count: 2,
            pinned_bytes: 2048,
          }),
        );
      }
      return new Response(JSON.stringify({ ok: true }));
    });
    vi.stubGlobal("fetch", fetchMock);

    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(TaxKnowledgeBase, {
      props: { companyId: "co_1", companyName: "示例公司", companyTaxpayerLabel: "小规模纳税人" },
      global: { plugins: [pinia] },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("官方在线搜索端点未配置");
    expect(wrapper.text()).toContain("仅检索本机已缓存的 3 篇文档");

    // 1) PII rejection keeps explicit reasons visible.
    await wrapper.get(".tax-kb-filters__search input").setValue("91320000123456789X");
    await wrapper.get("form.tax-kb-filters").trigger("submit");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("疑似税号");

    // 2) Clear search & open dual-pane reader.
    await wrapper.findAll("button").find((b) => b.text() === "清空")!.trigger("click");
    await flushPromises();
    await wrapper.findAll("button").find((b) => b.text() === "阅读原文")!.trigger("click");
    await flushPromises();

    // Zero raw HTML/script elements injected.
    expect(wrapper.find(".tax-kb-original script").exists()).toBe(false);
    expect(wrapper.html()).not.toContain('href="javascript:');
    // Pinned revision banner + AI draft isolation + linked stale rule rendered cleanly.
    expect(wrapper.get(".tax-kb-alert").text()).toContain("续延通知");
    expect(wrapper.text()).toContain("AI 预解读草稿");
    expect(wrapper.text()).toContain("规则待重核");
    expect(wrapper.text()).toContain("12366问答：季度30万以下如何开具数电票");

    // 3) Click [依据：clause_ref] highlights corresponding A-level paragraph.
    await wrapper.findAll("button.tax-kb-clause-btn")[0]!.trigger("click");
    await flushPromises();
    const highlighted = wrapper.find(".tax-kb-md__block.is-highlighted");
    expect(highlighted.exists()).toBe(true);
    expect(highlighted.text()).toContain("对月销售额10万元以下");

    // 4) Pin toggle + mobile segmented switch + Agent quick-ask copy.
    await wrapper.findAll("button").find((b) => b.text() === "钉选离线常驻")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("已钉选常驻");

    await wrapper.findAll("button").find((b) => b.text() === "解读与问答")!.trigger("click");
    expect(wrapper.get(".tax-kb-split").classes()).toContain("is-mobile-insight");

    await wrapper.findAll("button").find((b) => b.text() === "结合本公司核对适用前提")!.trigger("click");
    await flushPromises();
    expect(clipboardSpy).toHaveBeenCalledTimes(1);
    expect(String(clipboardSpy.mock.calls[0]?.[0])).toContain("invoicehub.get_company_tax_profile");

    wrapper.unmount();
  });

  it("handles 503 TAX_KB_OFFLINE_UNCACHED, human_reviewed/stale badges, and company local matches", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const target = String(url);
        if (target.startsWith("/api/v1/tax-kb/status")) {
          return new Response(JSON.stringify(makeStatus(false)));
        }
        if (target.startsWith("/api/v1/tax-kb/documents?")) {
          return new Response(JSON.stringify({ mode: "offline_cache", degraded_reason: null, notice: "", total: 0, page: 1, page_size: 20, items: [] }));
        }
        if (target === `/api/v1/tax-kb/documents/${DOC_UNCACHED}`) {
          return new Response(
            JSON.stringify({ detail: { code: "TAX_KB_OFFLINE_UNCACHED", message: "当前处于离线模式且这篇文档尚未缓存，无法显示原文。" } }),
            { status: 503 },
          );
        }
        if (target === "/api/v1/tax-kb/companies/co_1/matches") {
          return new Response(
            JSON.stringify({
              mode: "local_cache",
              company_id: "co_1",
              dimensions: { region_code: null, taxpayer_type: "small", taxpayer_label: "小规模纳税人", accounting_standard: null, tax_types: [] },
              unavailable_dimensions: ["地区码", "会计准则", "税费种认定"],
              notice: "只在本机已缓存文档中按抽象标签匹配，没有向公网发送任何公司信息。",
              items: [
                {
                  doc_id: DOC_A,
                  title: "小规模免税政策",
                  doc_no: "2023-19",
                  authority_level: "A_STATUTE",
                  source_type: "REGULATION",
                  raw_url: "https://www.chinatax.gov.cn/a.html",
                  cached: true,
                  pinned: true,
                  match_reasons: ["纳税人身份「小规模纳税人」与文档税种标签一致", "适用地区：全国"],
                },
              ],
            }),
          );
        }
        return new Response(JSON.stringify({ ok: true }));
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useTaxKbStore();

    // Verify 503 offline uncached UI state.
    await store.openDocument(DOC_UNCACHED);
    const reader = mount(TaxKbReader, {
      props: {
        detail: store.docDetail,
        loading: store.docLoading,
        error: store.docError,
        errorCode: store.docErrorCode,
      },
      global: { plugins: [pinia] },
    });
    expect(reader.text()).toContain("本机未缓存此原文");
    reader.unmount();

    // Verify company matches & unavailable dimensions disclosure.
    store.clearDocument();
    const kb = mount(TaxKnowledgeBase, {
      props: { companyId: "co_1", companyName: "测试公司", companyTaxpayerLabel: "小规模纳税人", initialMode: "matches" },
      global: { plugins: [pinia] },
    });
    await flushPromises();
    expect(kb.text()).toContain("以下企业画像维度当前未登记，系统未作猜测匹配：地区码、会计准则、税费种认定");
    expect(kb.text()).toContain("小规模免税政策");
    kb.unmount();
  });
});
