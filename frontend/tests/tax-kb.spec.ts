import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createMemoryHistory } from "vue-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import TaxFilingCalendarCard from "../src/components/TaxFilingCalendarCard.vue";
import TaxKnowledgeBase from "../src/components/TaxKnowledgeBase.vue";
import TaxKbReader from "../src/components/TaxKbReader.vue";
import { createAppRouter } from "../src/router";
import { useCompaniesStore } from "../src/stores/companies";
import { useTaxKbStore, type TaxKbDocumentDetailPayload } from "../src/stores/taxKb";
import { useWorkspaceStore } from "../src/stores/workspace";
import { buildTaxKbAgentPrompt, parseTaxKbMarkdown, sanitizeHttpsUrl } from "../src/taxKbMarkdown";
import HomeView from "../src/views/HomeView.vue";

const DOC_A = "a".repeat(24);
const DOC_NEW = "b".repeat(24);
const DOC_QA = "c".repeat(24);
const DOC_UNCACHED = "d".repeat(24);

function makeStatus(online = true, onlineSearchConfigured = true) {
  return {
    mode: online ? "online_first" : "offline_only",
    provider: "official_whitelist",
    online_search_configured: onlineSearchConfigured,
    znhd_province_count: 36,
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
    notes: {
      count: 1,
      stale_count: 0,
      corrupt_count: 0,
      path_hint: "runtime/local_state/tax_kb/notes/",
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

    const inlineNodes = parseTaxKbMarkdown("请核对门槛 [依据：第一条] 与[链接](https://www.chinatax.gov.cn/)")[0]!.inlines ?? [];
    const clauseNode = inlineNodes.find((n) => n.kind === "clause_ref");
    expect(clauseNode?.clauseRef).toBe("第一条");

    const fullPrompt = buildTaxKbAgentPrompt({
      docId: DOC_A,
      title: "公告",
      docNo: "2023-19",
      effectiveStatus: "现行有效",
      authorityLevel: "A_STATUTE",
      includeFullText: true,
      fullContentMd: "第一条 正文",
      contentHash: "hash1",
      includeReturnTemplate: true,
    });
    expect(fullPrompt).toContain("完整政策原文");
    expect(fullPrompt).toContain("schema: invoicehub.tax_kb.note/1");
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

    expect(wrapper.text()).toContain("免登录官方三源已接入");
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
        if (target === "/api/v1/tax-kb/documents" || target.startsWith("/api/v1/tax-kb/documents?")) {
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

  it("supports K1.5 global notes tab, dual-tab reader comparison, inline clause jump, and insight import validation", async () => {
    const detail = makeDetail();
    let noteRev = 1;
    const sampleNote = {
      schema: "invoicehub.tax_kb.note/1",
      note_id: "vat-note-1",
      title: "小规模月度免征与专票处理备忘",
      created_at: "2026-12-08T05:00:00Z",
      updated_at: "2026-12-08T05:10:00Z",
      revision: 1,
      author_kind: "external_agent" as const,
      agent_source: "workbuddy",
      model_version: "",
      review_status: "ai_draft" as const,
      review_label: "外部 Agent 解读草稿（仅供参考，以 A 级原文为准）",
      tax_tags: ["增值税", "小规模纳税人"],
      region_code: "000000",
      related_docs: [
        {
          doc_id: DOC_A,
          doc_no: detail.document.doc_no,
          authority_level: "A_STATUTE" as const,
          title: detail.document.title,
          source_content_hash: "old-hash",
          cached: true,
          current_effective_status: "VALID" as const,
          current_title: detail.document.title,
        },
      ],
      stale_refs: [
        {
          doc_id: DOC_A,
          doc_no: detail.document.doc_no,
          title: detail.document.title,
          current_effective_status: "VALID" as const,
          reasons: ["正文内容哈希已更新"],
        },
      ],
      stale_count: 1,
      byte_size: 512,
      excerpt: "对月销售额 10 万元以下免征增值税",
      body_md: "## 实操备忘\n\n- 核对免税口径 [依据：对月销售额10万元以下（含本数）的增值税小规模纳税人，免征增值税。]",
      raw_markdown: "---\nschema: invoicehub.tax_kb.note/1\n---\n正文",
    };

    const notesList = [sampleNote];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const target = String(url);
        const method = (init?.method ?? "GET").toUpperCase();
        if (target.startsWith("/api/v1/tax-kb/status")) {
          return new Response(JSON.stringify(makeStatus(true)));
        }
        if (target === "/api/v1/tax-kb/documents" || target.startsWith("/api/v1/tax-kb/documents?")) {
          return new Response(
            JSON.stringify({ mode: "local_cache", degraded_reason: null, notice: "", total: 0, page: 1, page_size: 20, items: [] }),
          );
        }
        if (target === `/api/v1/tax-kb/documents/${DOC_A}` && method === "GET") {
          return new Response(JSON.stringify(detail));
        }
        if (target === `/api/v1/tax-kb/documents/${DOC_A}/insight` && method === "PUT") {
          const body = JSON.parse(String(init?.body || "{}"));
          if (body.action_steps?.[0]?.clause_ref === "不存在条款") {
            return new Response(
              JSON.stringify({ detail: { code: "TAX_KB_CLAUSE_REF_MISSING", message: "action_steps 引用的条款在原文中不存在。" } }),
              { status: 422 },
            );
          }
          detail.insight!.review_status = body.review_status || "human_reviewed";
          detail.insight!.one_sentence = body.one_sentence;
          return new Response(JSON.stringify(detail));
        }
        if (target.startsWith("/api/v1/tax-kb/notes?")) {
          return new Response(JSON.stringify({ total: notesList.length, page: 1, page_size: 20, items: notesList }));
        }
        if (target === "/api/v1/tax-kb/notes" && method === "GET") {
          return new Response(JSON.stringify({ total: notesList.length, page: 1, page_size: 20, items: notesList }));
        }
        if (target === "/api/v1/tax-kb/notes/vat-note-1" && method === "GET") {
          return new Response(JSON.stringify({ ...sampleNote, revision: noteRev }));
        }
        if (target === "/api/v1/tax-kb/notes/vat-note-1" && method === "PUT") {
          const body = JSON.parse(String(init?.body || "{}"));
          noteRev += 1;
          sampleNote.revision = noteRev;
          sampleNote.review_status = body.review_status || "human_reviewed";
          return new Response(JSON.stringify({ ...sampleNote, revision: noteRev }));
        }
        if (target === "/api/v1/tax-kb/notes" && method === "POST") {
          const body = JSON.parse(String(init?.body || "{}"));
          const created = {
            ...sampleNote,
            note_id: body.note_id || "created-note",
            title: body.title || "新建笔记",
            body_md: body.body_md || "新建正文",
            stale_refs: [],
            stale_count: 0,
            revision: 1,
          };
          notesList.unshift(created);
          return new Response(JSON.stringify(created));
        }
        return new Response(JSON.stringify({ ok: true }));
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(TaxKnowledgeBase, {
      attachTo: document.body,
      global: { plugins: [pinia] },
    });
    await flushPromises();

    // 1) Switch to Tab 4 "解读笔记（全局）" and inspect note viewer + stale_refs banner.
    await wrapper.findAll('[role="tab"]').find((b) => b.text() === "解读笔记（全局）")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("小规模月度免征与专票处理备忘");
    expect(wrapper.text()).toContain("所引法规已变化");

    await wrapper.findAll("button").find((b) => b.text() === "阅读笔记")!.trigger("click");
    await flushPromises();
    expect(wrapper.get(".tax-kb-alert").text()).toContain("正文内容哈希已更新");

    // 2) Jump into dual-pane comparison ("对照阅读原文 + 本篇笔记"), verify right tab switches to notes & inline clause highlights left original!
    await wrapper.findAll("button").find((b) => b.text() === "对照阅读原文 + 本篇笔记")!.trigger("click");
    await flushPromises();
    const notesTab = wrapper.findAll('[role="tab"]').find((b) => b.text().includes("全局解读笔记"));
    expect(notesTab?.attributes("aria-selected")).toBe("true");
    expect(wrapper.text()).toContain("小规模月度免征与专票处理备忘");

    // Click [依据：...] inside the right-pane note -> highlights left original paragraph.
    await wrapper.get("button.tax-kb-clause-btn--inline").trigger("click");
    await flushPromises();
    expect(wrapper.get(".tax-kb-md__block.is-highlighted").text()).toContain("对月销售额10万元以下");

    // Mark note as human_reviewed in right pane.
    await wrapper.findAll("button").find((b) => b.text() === "标为已人工复核")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("改回 AI 草稿");

    // 3) Switch to insight tab and test clause_ref 422 rejection inside TaxKbInsightModal (teleported to body).
    await wrapper.findAll('[role="tab"]').find((b) => b.text() === "结构化导读与 12366")!.trigger("click");
    await flushPromises();
    await wrapper.findAll("button").find((b) => b.text() === "导入/更新 Agent 导读卡")!.trigger("click");
    await flushPromises();
    const dialog = document.body.querySelector('section.ws-modal[aria-label="导入 / 更新结构化导读卡"]') as HTMLElement;
    expect(dialog).toBeTruthy();
    const textarea = dialog.querySelector("textarea") as HTMLTextAreaElement;
    expect(textarea).toBeTruthy();
    textarea.value = JSON.stringify({
      one_sentence: "测试",
      applicability_checklist: ["条件"],
      action_steps: [{ text: "步骤", clause_ref: "不存在条款" }],
      pitfalls: [],
      cpa_notes: [],
      model_version: "m",
      prompt_version: "p",
    });
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
    await flushPromises();
    const saveBtn = Array.from(dialog.querySelectorAll("button")).find(
      (b) => b.textContent?.includes("机检并保存导读卡"),
    ) as HTMLButtonElement;
    saveBtn.click();
    await flushPromises();
    const modalAlert = dialog.querySelector('[role="alert"]');
    expect(modalAlert?.textContent).toContain("原文中不存在");

    wrapper.unmount();
  });
});

describe("TaxKnowledge company notes scope (TAX-01 K1.5)", () => {
  it("switches note requests to the company-scoped API and back to global", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useTaxKbStore();
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const target = String(url);
      urls.push(`${(init?.method ?? "GET").toUpperCase()} ${target}`);
      if (target.includes("/tax-kb/notes")) {
        return new Response(JSON.stringify({ total: 0, page: 1, page_size: 20, items: [] }));
      }
      return new Response(JSON.stringify(makeStatus(true)));
    }));
    store.setNotesCompany("co_1");
    await store.loadNotes({ q: "增值税" });
    expect(urls.at(-1)).toContain("/api/v1/companies/co_1/tax-kb/notes?q=");
    await store.createNote({ title: "公司笔记", body_md: "本公司内容" });
    expect(urls.some((item) => item.startsWith("POST /api/v1/companies/co_1/tax-kb/notes"))).toBe(true);
    store.setNotesCompany(null);
    await store.loadNotes();
    expect(urls.at(-1)).toBe("GET /api/v1/tax-kb/notes");
  });

  it("isolates company notes UI copy, clears stale state on switch/error, and blocks readonly companies", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    let failNotes = false;
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const target = String(url);
      calls.push(`${(init?.method ?? "GET").toUpperCase()} ${target}`);
      if (target.startsWith("/api/v1/tax-kb/status")) return new Response(JSON.stringify(makeStatus(true)));
      if (target.startsWith("/api/v1/tax-kb/documents")) {
        return new Response(JSON.stringify({ mode: "local_cache", total: 0, page: 1, page_size: 20, items: [] }));
      }
      if (target.includes("/tax-kb/notes")) {
        if (failNotes) {
          return new Response(JSON.stringify({ detail: { code: "TAX_KB_COMPANY_FOLDER_UNAVAILABLE", message: "目录不可用" } }), { status: 409 });
        }
        return new Response(JSON.stringify({
          total: 1,
          page: 1,
          page_size: 20,
          items: [{
            schema: "invoicehub.tax_kb.note/1",
            note_id: "co-note-1",
            title: "本公司涉税备忘",
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
            revision: 1,
            author_kind: "user",
            agent_source: "manual",
            model_version: "",
            review_status: "ai_draft",
            review_label: "外部 Agent 解读草稿",
            tax_tags: ["增值税"],
            region_code: "320000",
            related_docs: [],
            stale_refs: [],
            stale_count: 0,
            byte_size: 100,
            excerpt: "公司摘要",
          }],
        }));
      }
      return new Response(JSON.stringify({ ok: true }));
    }));

    const wrapper = mount(TaxKnowledgeBase, {
      props: { companyId: "co_a", companyName: "甲公司", embedded: true },
      global: { plugins: [pinia] },
    });
    await flushPromises();

    // Switch to notes tab and company scope -> badge says 本公司笔记, not 全局笔记.
    await wrapper.findAll('button[role="tab"]').find((b) => b.text().includes("解读笔记"))!.trigger("click");
    await flushPromises();
    await wrapper.findAll(".period-segment button").find((b) => b.text() === "本公司资料夹笔记")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("本公司笔记 · AI 草稿");
    expect(calls.some((c) => c.includes("/api/v1/companies/co_a/tax-kb/notes"))).toBe(true);

    // When next company fails to load notes, stale notes from co_a must be cleared.
    failNotes = true;
    await wrapper.setProps({ companyId: "co_b", companyName: "乙公司" });
    await flushPromises();
    expect(wrapper.text()).not.toContain("本公司涉税备忘");
    expect(wrapper.text()).toContain("目录不可用");

    // Server read-only company disables create button and shows readonly notice.
    failNotes = false;
    await wrapper.setProps({
      companyId: "co_remote",
      companyName: "远程公司",
      companyNotesReadonlyReason: "当前公司绑定了只读服务器来源，不支持本公司资料夹解读笔记",
    });
    await flushPromises();
    expect(wrapper.text()).toContain("只读服务器来源");
    const createBtn = wrapper.findAll("button").find((b) => b.text().includes("新建 / 粘贴解读笔记"))!;
    expect(createBtn.attributes("disabled")).toBeDefined();
    wrapper.unmount();
  });
});

describe("Tax KB three-source UX & HomeView filing calendar layout (TAX-01)", () => {
  it("mounts TaxFilingCalendarCard above the welcome block on HomeView, supports compact expand, region switch, and one-click online recovery", async () => {
    let online = false;
    let rev = 1;
    const calendarUrls: string[] = [];
    const curYm = `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, "0")}`;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const target = String(url);
        const method = (init?.method ?? "GET").toUpperCase();
        if (target === "/api/v1/companies") {
          return new Response(JSON.stringify({ companies: [], monitored_company_id: null, revision: 1 }));
        }
        if (target.startsWith("/api/v1/tax-kb/status")) {
          return new Response(JSON.stringify({
            ...makeStatus(online, true),
            fgk_search_enabled: true,
            znhd_search_enabled: true,
            calendar_enabled: true,
            settings: { revision: rev, cache_budget_mib: 64, online_enabled: online, default_region_code: "320000" },
          }));
        }
        if (target === "/api/v1/tax-kb/cache/settings" && method === "PUT") {
          const body = JSON.parse(String(init?.body || "{}"));
          online = Boolean(body.online_enabled);
          rev += 1;
          return new Response(JSON.stringify({
            settings: { revision: rev, cache_budget_mib: 64, online_enabled: online, default_region_code: "320000" },
            evicted: 0,
            cache: makeStatus(online, true).cache,
          }));
        }
        if (target.startsWith("/api/v1/tax-kb/calendar")) {
          calendarUrls.push(target);
          return new Response(JSON.stringify({
            month: curYm,
            region_code: "320000",
            region_label: "江苏省",
            status: "available",
            mode: "online",
            notice: "",
            source_url: "https://12366.chinatax.gov.cn/bsfw/calendar/main",
            items: [
              { calendar_id: "1", tax_item: "增值税及附加税费申报", start_date: `${curYm}-01`, end_date: `${curYm}-15`, authority_code: "132000000", authority_name: "江苏省税务局", note: "" },
              { calendar_id: "2", tax_item: "企业所得税预缴申报", start_date: `${curYm}-01`, end_date: `${curYm}-15`, authority_code: "132000000", authority_name: "江苏省税务局", note: "" },
              { calendar_id: "3", tax_item: "个人所得税扣缴申报", start_date: `${curYm}-01`, end_date: `${curYm}-15`, authority_code: "132000000", authority_name: "江苏省税务局", note: "" },
              { calendar_id: "4", tax_item: "社会保险费申报缴纳", start_date: `${curYm}-01`, end_date: `${curYm}-25`, authority_code: "132000000", authority_name: "江苏省税务局", note: "" },
              { calendar_id: "5", tax_item: "跨年常年办税事项", start_date: "2019-01-01", end_date: "2029-12-31", authority_code: "132000000", authority_name: "江苏省税务局", note: "" },
            ],
          }));
        }
        return new Response(JSON.stringify({ ok: true }));
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/");
    await router.isReady();

    const companies = useCompaniesStore();
    companies.list = { ok: true, target_id: "", watch_dir: "", companies: [], monitored_company_id: null, revision: 1 };
    const workspace = useWorkspaceStore();
    workspace.tabs = [];
    workspace.seeded = true;

    const wrapper = mount(HomeView, {
      global: { plugins: [pinia, router] },
    });
    await flushPromises();

    // Blue-box calendar must appear strictly BEFORE the moved-down red-box welcome block in DOM order.
    const calEl = wrapper.get("section.tax-cal-card").element;
    const welcomeEl = wrapper.get(".ws-start-welcome").element;
    expect(Boolean(calEl.compareDocumentPosition(welcomeEl) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    expect(wrapper.text()).toContain("仅离线模式");
    expect(calendarUrls).toHaveLength(0);

    // One-click enable online loads the 12366 monthly calendar immediately.
    await wrapper.findAll("button").find((b) => b.text() === "开启联网查看办税日历")!.trigger("click");
    await flushPromises();
    expect(calendarUrls.some((u) => u.includes("region_code=320000"))).toBe(true);
    expect(wrapper.findAll(".tax-cal-item")).toHaveLength(4); // compact limit = 4
    expect(wrapper.text()).toContain("展开全部（共 5 项）");

    await wrapper.findAll("button").find((b) => b.text().includes("展开全部"))!.trigger("click");
    expect(wrapper.findAll(".tax-cal-item")).toHaveLength(5);

    wrapper.unmount();
  });

  it("defaults to 全部 tab, supports scope=local toggle, inline online/offline toggle, quick-search chips, Calendar tab, and full-text AI copy by default", async () => {
    const clipboardSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: clipboardSpy },
      configurable: true,
    });

    let online = true;
    let rev = 1;
    const seenSearchUrls: string[] = [];
    const seenCalendarUrls: string[] = [];
    const detail = makeDetail();

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const target = String(url);
        const method = (init?.method ?? "GET").toUpperCase();
        if (target === "/api/v1/agents/approvals") return new Response(JSON.stringify([]));
        if (target.startsWith("/api/v1/tax-kb/status")) {
          return new Response(JSON.stringify({
            ...makeStatus(online, true),
            fgk_search_enabled: true,
            znhd_search_enabled: true,
            calendar_enabled: true,
            settings: { revision: rev, cache_budget_mib: 64, online_enabled: online, default_region_code: "000000" },
          }));
        }
        if (target === "/api/v1/tax-kb/cache/settings" && method === "PUT") {
          const body = JSON.parse(String(init?.body || "{}"));
          online = Boolean(body.online_enabled);
          rev += 1;
          return new Response(JSON.stringify({
            settings: { revision: rev, cache_budget_mib: 64, online_enabled: online, default_region_code: "000000" },
            evicted: 0,
            cache: makeStatus(online, true).cache,
          }));
        }
        if (target === "/api/v1/tax-kb/documents" || target.startsWith("/api/v1/tax-kb/documents?")) {
          seenSearchUrls.push(target);
          const params = new URL(target, "http://localhost").searchParams;
          const isLocal = params.get("scope") === "local" || !online || !params.get("q");
          return new Response(JSON.stringify({
            mode: isLocal ? "local_cache" : "online",
            scope: params.get("scope") || "auto",
            degraded_reason: null,
            notice: "",
            total: 1,
            page: 1,
            page_size: 20,
            items: [{
              doc_id: DOC_A,
              title: detail.document.title,
              doc_no: detail.document.doc_no,
              authority_level: "A_STATUTE",
              source_type: "REGULATION",
              source_id: "chinatax_fgk",
              raw_url: "https://fgk.chinatax.gov.cn/zcfgk/c102416/c5210457/content.html",
              cached: true,
              pinned: false,
            }],
          }));
        }
        if (target === `/api/v1/tax-kb/documents/${DOC_A}`) {
          return new Response(JSON.stringify(detail));
        }
        if (target.startsWith("/api/v1/tax-kb/calendar")) {
          seenCalendarUrls.push(target);
          return new Response(JSON.stringify({
            month: "2026-12",
            region_code: "000000",
            region_label: "全国",
            status: "available",
            mode: "online",
            notice: "",
            source_url: "https://12366.chinatax.gov.cn/bsfw/calendar/main",
            items: [],
          }));
        }
        return new Response(JSON.stringify({ ok: true }));
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(TaxKnowledgeBase, { global: { plugins: [pinia] } });
    await flushPromises();

    // 1) Default tab is "全部（法规 + 问答）" -> does not restrict initial query to A_STATUTE.
    const allTab = wrapper.findAll('[role="tab"]').find((b) => b.text() === "全部（法规 + 问答）");
    expect(allTab?.attributes("aria-selected")).toBe("true");
    expect(seenSearchUrls[0]).toBe("/api/v1/tax-kb/documents");
    expect(wrapper.text()).toContain("总局法规库");

    // 2) Clicking a hot-search chip runs an online search immediately.
    await wrapper.findAll("button.tax-kb-quick-chip").find((b) => b.text() === "增值税")!.trigger("click");
    await flushPromises();
    expect(seenSearchUrls.at(-1)).toContain("q=%E5%A2%9E%E5%80%BC%E7%A8%8E");
    expect(wrapper.text()).toContain("实时联网结果");

    // 3) Switching query scope to "仅查本机" sends scope=local even while online mode stays enabled.
    await wrapper.findAll('[aria-label="查询范围"] button').find((b) => b.text().includes("仅查本机"))!.trigger("click");
    await flushPromises();
    expect(seenSearchUrls.at(-1)).toContain("scope=local");
    expect(wrapper.text()).toContain("仅查本机缓存");

    // 4) Inline one-click "切到仅离线" updates settings directly from the top bar.
    await wrapper.findAll("button").find((b) => b.text() === "切到仅离线")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("仅离线缓存模式");
    await wrapper.findAll("button").find((b) => b.text() === "开启联网")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("联网优先 + 本机缓存");

    // 5) "月度办税日历" tab mounts TaxFilingCalendarCard.
    await wrapper.findAll('[role="tab"]').find((b) => b.text() === "月度办税日历")!.trigger("click");
    await flushPromises();
    expect(wrapper.findComponent(TaxFilingCalendarCard).exists()).toBe(true);
    expect(seenCalendarUrls.length).toBeGreaterThan(0);

    // 6) Return to All tab, open reader -> default copy includes full policy text + return template (zero MCP setup needed).
    await wrapper.findAll('[role="tab"]').find((b) => b.text() === "全部（法规 + 问答）")!.trigger("click");
    await flushPromises();
    await wrapper.findAll("button").find((b) => b.text() === "阅读原文")!.trigger("click");
    await flushPromises();
    await wrapper.findAll("button").find((b) => b.text().includes("复制给 AI / Agent 解读"))!.trigger("click");
    await flushPromises();
    expect(clipboardSpy).toHaveBeenCalledTimes(1);
    const copied = String(clipboardSpy.mock.calls[0]?.[0] || "");
    expect(copied).toContain("完整政策原文");
    expect(copied).toContain("对月销售额10万元以下");
    expect(copied).toContain("invoicehub.get_tax_policy_full");

    wrapper.unmount();
  });
});
