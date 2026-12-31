import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import App from "../src/App.vue";
import * as settingsHelpers from "../src/settingsHelpers";
import AgentActivityModal from "../src/components/AgentActivityModal.vue";
import AgentApprovalModal from "../src/components/AgentApprovalModal.vue";
import SettingsAgentPanel from "../src/components/SettingsAgentPanel.vue";
import { createAppRouter } from "../src/router";
import { useAgentsStore, type AgentRule } from "../src/stores/agents";
import { useCompaniesStore } from "../src/stores/companies";

interface RecordedCall {
  url: string;
  method: string;
  body: unknown;
}

function jsonResp(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
  document.body.innerHTML = "";
});

describe("N1-1: 5-pillar navigation, global Tools menu & legacy /bookkeeping workflow routes", () => {
  it("routes 5 pillars + Tools menu cleanly while preserving /bookkeeping?workflow=invoicing|etax-readonly|tax and retiring extensions", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/health") {
          return jsonResp({ ok: true, product_version: "1.0.0", platform: "macos", background_status: "ready", watch_dir: "/合成/目录", target_id: "t1" });
        }
        if (url === "/api/v1/companies") {
          return jsonResp({
            ok: true,
            revision: 1,
            monitored_company_id: "co_1",
            companies: [
              {
                id: "co_1",
                name: "甲示例公司",
                root_dir: "/合成/甲",
                root_path: "/合成/甲",
                root_status: "present",
                monitored: true,
                monitored_subdir_key: "cost_invoice_dir",
                current_taxpayer_type: "general",
                current_taxpayer_label: "一般纳税人",
                taxpayer_periods: [],
                subdirs: [
                  { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/合成/甲/成本发票", status: "present" },
                ],
              },
            ],
          });
        }
        if (url.includes("/directories") && !url.includes("/invoices")) {
          return jsonResp({
            ok: true,
            revision: 1,
            company: { id: "co_1", name: "甲示例公司", monitored: true },
            directories: [
              {
                key: "cost_invoice_dir",
                label: "成本发票",
                relative_path: "成本发票",
                path: "/合成/甲/成本发票",
                status: "present",
                target_id: "t1",
                active: true,
                read_only: false,
                projection: { summary_exists: false, summary_updated_at: "", cost_detail_exists: false, cost_detail_updated_at: "" },
                freshness: { state: "never_built", message: "" },
              },
            ],
          });
        }
        if (url.includes("/projects")) {
          return jsonResp({ ok: true, basis_label: "", assignments_revision: 0, projects: [], project_names: [], unassigned_invoices: [], manual_invoices: [], warnings: [], checks: [], checks_ok: true });
        }
        if (url.includes("/costs/")) {
          return jsonResp({ ok: true, complete: true, remote: false, pricing_date: new URL(url, "http://localhost").searchParams.get("pricing_date") || "", company_id: "co_1", warnings: [], sources: {}, items: [], total: 0, unacknowledged_alerts: [] });
        }
        if (url === "/api/v1/agents/approvals") return jsonResp([]);
        if (url.startsWith("/api/v1/tax-kb/status")) {
          return jsonResp({
            mode: "online_first",
            provider: "official_whitelist",
            online_search_configured: false,
            sources: [],
            cache: { budget_bytes: 67108864, used_bytes: 0, document_count: 0, pinned_count: 0, pinned_bytes: 0, path_hint: "" },
            settings: { revision: 1, cache_budget_mib: 64, online_enabled: true, default_region_code: "000000" },
          });
        }
        if (url.startsWith("/api/v1/tax-kb/documents")) return jsonResp({ items: [], total: 0 });
        if (url.startsWith("/api/v1/tax-kb/notes")) return jsonResp({ items: [], total: 0 });
        if (url === "/api/v1/notifications") return jsonResp({ ok: true, unread_count: 0, items: [] });
        return jsonResp({ ok: true, items: [] });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/");
    const wrapper = mount(App, {
      global: { plugins: [pinia, router], stubs: { Teleport: true } },
      attachTo: document.body,
    });
    await flushPromises();

    // Rail exposes the 5 business pillars + Settings and retires top-level 自动化 / caret.
    expect(wrapper.find(".rail-auto-caret").exists()).toBe(false);
    const bookLink = wrapper.get('.rail a[href="/bookkeeping"]');
    expect(bookLink.text()).toContain("做账");

    // Global Tools menu houses OCR, e-tax readonly and Agent utilities; temporary & sidebar shortcuts live at top level.
    expect(wrapper.get('.rail a[href="/temporary"]').text()).toContain("临时识别");
    const sidebarText = wrapper.get(".ws-sidebar").text();
    expect(sidebarText).toContain("全局搜索发票");
    expect(sidebarText).toContain("服务器链接（试验版）");
    expect(sidebarText).toContain("税务知识库 · 办税日历");
    await wrapper.findAll(".rail button").find((b) => b.text().includes("工具"))!.trigger("click");
    await flushPromises();
    const toolsItems = wrapper.findAll('.rail-tools-menu [role="menuitem"]');
    expect(toolsItems.map((item) => item.text())).toEqual(expect.arrayContaining([
      "单文件 OCR",
      "电税只读核对",
      "Agent 与 MCP",
    ]));

    // Clicking "电税只读核对" routes to /bookkeeping?workflow=etax-readonly with permanent no-auto-filing guard.
    await toolsItems.find((item) => item.text() === "电税只读核对")!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/bookkeeping?workflow=etax-readonly");
    const etaxView = wrapper.get('[aria-label="电税只读核对工作区"]');
    expect(etaxView.text()).toContain("本模块永久不做自动正式申报");

    // Switching to 经营 -> 开票草稿 routes to /bookkeeping?workflow=invoicing with zero-auto-issue redline.
    await router.push("/business");
    await flushPromises();
    await wrapper.findAll(".pillar-menu button").find((b) => b.text() === "开票草稿")!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/bookkeeping?workflow=invoicing");
    const invoicingView = wrapper.get('[aria-label="开票草稿工作区"]');
    expect(invoicingView.text()).toContain("绝不自动点击「发票开具」或「批量开具」");
    expect(invoicingView.text()).not.toContain("INV-B01");
    expect(invoicingView.text()).not.toContain("SKILL.md");

    // Switching to 做账 -> 税费记录 routes to /bookkeeping?workflow=tax with embedded Tax KB tabs.
    await router.push("/bookkeeping?workflow=tax");
    await flushPromises();
    const taxView = wrapper.get('[aria-label="税费记录工作区"]');
    await taxView.findAll('.tax-kb-subtabs [role="tab"]')[1]!.trigger("click");
    await flushPromises();
    expect(taxView.text()).toContain("税务公开知识库与 12366 实务问答");
    expect(taxView.text()).toContain("外部 Agent 税务提案");

    // Retired ?workflow=extensions gracefully falls back to the home overview pillar.
    await router.push("/bookkeeping?workflow=extensions");
    await flushPromises();
    expect(wrapper.get('.rail a[href="/"]').classes()).toContain("router-link-exact-active");

    wrapper.unmount();
  });
});

describe("N1-2: SettingsAgentPanel (pairing, revoke, adapters, rules CAS, default redacted, no simulator, zero <code>)", () => {
  it("completes two-step pairing (default redacted), adapter dry-run diff/apply + recovery stop, rules 409 CAS reload, omits simulator, and revokes", async () => {
    const calls: RecordedCall[] = [];
    const state = {
      version: 1,
      revision: 2,
      status: "running" as const,
      agents: {
        ["a".repeat(32)]: {
          source: "codex" as const,
          revoked: false,
          target_id: "target_demo",
          level: "L0" as const,
          created_at: 1796000000,
        },
      } as Record<string, { source: "workbuddy" | "codex" | "claude"; revoked: boolean; target_id: string; level: "L0"; created_at: number }>,
      rules: [
        {
          agent_id: "*",
          target_id: "*",
          company_id: "*",
          period: "*",
          module: "invoices",
          detail_level: "redacted" as const,
          action: "allow" as const,
          denied_fields: ["buyer_tax_id"],
          max_rows: 100,
          daily_calls: 500,
          expires_at: null,
        },
      ] as AgentRule[],
    };
    const adapters = [
      { source: "workbuddy" as const, detected: true, transport: "stdio" as const, state: "idle" as const },
      { source: "codex" as const, detected: true, transport: "stdio" as const, state: "completed" as const, binding: "outdated" },
      { source: "claude" as const, detected: false, transport: "stdio" as const, state: "recovery_required" as const },
    ];
    let forceRules409Once = false;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = (init?.method ?? "GET").toUpperCase();
        const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
        calls.push({ url, method, body });

        if (url === "/api/v1/agents" && method === "GET") return jsonResp(state);
        if (url === "/api/v1/companies" && method === "GET") {
          return jsonResp({
            ok: true,
            revision: 1,
            monitored_company_id: "co_1",
            companies: [
              {
                id: "co_1",
                name: "示例商贸",
                root_dir: "/合成/示例商贸",
                root_path: "/合成/示例商贸",
                root_status: "present",
                monitored: true,
                monitored_subdir_key: "cost_invoice_dir",
                subdirs: [],
                taxpayer_periods: [],
                missing_subdir_count: 0,
              },
            ],
          });
        }
        if (url === "/api/v1/agents/adapters" && method === "GET") return jsonResp(adapters);
        if (url === "/api/v1/agents/approvals" && method === "GET") return jsonResp([]);
        if (url === "/api/v1/agents/preview" && method === "POST") {
          return jsonResp({
            action: body.action,
            args: body.args,
            revision: state.revision,
            preview_hash: `hash_${body.action}_${state.revision}`,
          });
        }
        if (url === "/api/v1/agents/pairings" && method === "POST") {
          return jsonResp({ pair_code: "PAIR-ONE-TIME-CODE", expires_in: 300 });
        }
        if (url === "/api/v1/agents/pairings/confirm" && method === "POST") {
          state.revision += 1;
          state.agents["b".repeat(32)] = {
            source: "workbuddy",
            revoked: false,
            target_id: "target_demo",
            level: "L0",
            created_at: 1796000500,
          };
          return jsonResp({ ok: true, revision: state.revision });
        }
        if (url === "/api/v1/agents/apply" && method === "POST") {
          if (body.action === "rules" && forceRules409Once) {
            forceRules409Once = false;
            return jsonResp({ ok: false, error: { code: "STALE_REVISION" } }, 409);
          }
          state.revision += 1;
          if (body.action === "rules") {
            state.rules = body.args.rules;
          } else if (body.action === "revoke") {
            const aid = String(body.args.agent_id);
            if (state.agents[aid]) state.agents[aid]!.revoked = true;
          }
          return jsonResp(state);
        }
        if (url === "/api/v1/agents/adapters/preview" && method === "POST") {
          return jsonResp({
            source: body.source,
            operation: body.operation,
            install_skill: body.install_skill,
            revision: 1,
            after_hash: "sha256_after",
            preview_hash: "sha256_preview",
            diff: "+ [mcp_servers.invoicehub]\n+ command = \"invoicehub-mcp\"",
          });
        }
        if (url === "/api/v1/agents/adapters/apply" && method === "POST") {
          const item = adapters.find((a) => a.source === body.source);
          if (item) item.state = "completed";
          return jsonResp({ ok: true, source: body.source, operation: body.operation, config_hash: "cfg_1", restart_client: true });
        }
        if (url.endsWith("/simulate") && method === "POST") {
          return jsonResp({
            action: "allow",
            detail_level: body.detail_level,
            denied_fields: ["buyer_tax_id"],
            max_rows: 100,
            daily_calls: 500,
          });
        }
        return jsonResp({ ok: true });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    await useCompaniesStore().load();

    const wrapper = mount(SettingsAgentPanel, {
      props: { active: true, activeTargetId: "target_demo" },
      global: { plugins: [pinia], stubs: { Teleport: true } },
      attachTo: document.body,
    });
    await flushPromises();

    // 0) Zero <code> & zero exposed <dl.settings-kv> / <pre>.
    expect(wrapper.findAll("code")).toHaveLength(0);
    for (const dl of wrapper.findAll("dl.settings-kv")) {
      expect(dl.element.closest("details")).not.toBeNull();
    }
    expect(wrapper.findAll("pre")).toHaveLength(0);

    // 1) Recovery-required adapter (Claude Code) disables install/remove buttons, shows desktop icons, and uses ChatGPT/Codex naming.
    const adapterCards = wrapper.findAll(".agent-adapter-card");
    expect(adapterCards.map((c) => c.get("strong").text())).toEqual(["WorkBuddy", "ChatGPT/Codex", "Claude Code"]);
    expect(wrapper.findAll(".agent-adapter-card .agent-brand-icon svg")).toHaveLength(3);
    expect(wrapper.text()).toContain("一键配置外部客户端");
    expect(wrapper.text()).not.toContain("一键配置外部客户端（");
    expect(adapterCards[2]!.text()).toContain("需要人工恢复");
    expect(adapterCards[2]!.findAll("button")[0]!.attributes("disabled")).toBeDefined();

    // 2) Two-step pairing flow: default detail_level is redacted; preview -> pairings -> confirm (never exposes raw token).
    await wrapper.findAll("button").find((b) => b.text() === "新建 Agent 配对")!.trigger("click");
    await flushPromises();
    const pairSelects = wrapper.get(".ws-modal").findAll("select");
    expect((pairSelects[1]!.element as HTMLSelectElement).value).toBe("redacted");
    expect((pairSelects[1]!.findAll("option")[0]!.element as HTMLOptionElement).value).toBe("redacted");
    await wrapper.findAll("button").find((b) => b.text() === "生成一次性配对码")!.trigger("click");
    await flushPromises();
    expect(calls).toContainEqual(expect.objectContaining({
      url: "/api/v1/agents/preview",
      body: expect.objectContaining({ action: "pair", args: expect.objectContaining({ detail_level: "redacted" }) }),
    }));
    expect(wrapper.text()).toContain("PAIR-ONE-TIME-CODE");
    await wrapper.findAll("button").find((b) => b.text() === "确认完成配对")!.trigger("click");
    await flushPromises();
    expect(calls.some((c) => c.url === "/api/v1/agents/pairings/confirm" && JSON.stringify(c.body) === JSON.stringify({ pair_code: "PAIR-ONE-TIME-CODE" }))).toBe(true);
    expect(wrapper.text()).toContain("WorkBuddy");

    // 3) One-click Adapter dry-run diff preview -> apply -> restart client banner.
    await adapterCards[0]!.findAll("button").find((b) => b.text() === "预览并配置")!.trigger("click");
    await flushPromises();
    expect(wrapper.get(".agent-diff-box").text()).toContain("[mcp_servers.invoicehub]");
    await wrapper.findAll("button").find((b) => b.text() === "确认应用变更")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("请重启 WorkBuddy 客户端");

    await adapterCards[1]!.findAll("button").find((b) => b.text() === "预览更新")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("配置更新预演");
    await wrapper.findAll("button").find((b) => b.text() === "确认应用变更")!.trigger("click");
    await flushPromises();
    expect(calls).toContainEqual(expect.objectContaining({ url: "/api/v1/agents/adapters/apply", body: expect.objectContaining({ operation: "refresh" }) }));

    // 4) Policy rule preset 409 CAS reload -> retry succeeds.
    forceRules409Once = true;
    await wrapper.findAll("button").find((b) => b.text() === "仅摘要只读")!.trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("已被其他窗口更新");
    await wrapper.findAll("button").find((b) => b.text() === "仅摘要只读")!.trigger("click");
    await flushPromises();
    expect(state.rules).toHaveLength(1);
    expect(state.rules[0]!.detail_level).toBe("summary_only");

    // 5) Permission simulator is omitted from the production SettingsAgentPanel UI.
    expect(wrapper.text()).not.toContain("权限模拟器");
    expect(wrapper.findAll("button").some((b) => b.text() === "运行权限模拟")).toBe(false);

    // 6) Two-step revoke confirmation.
    await wrapper.findAll("table button").find((b) => b.text() === "吊销")!.trigger("click");
    await flushPromises();
    await wrapper.findAll("button").find((b) => b.text() === "确认吊销")!.trigger("click");
    await flushPromises();
    expect(calls.some((c) => c.url === "/api/v1/agents/apply" && (c.body as { action?: string }).action === "revoke")).toBe(true);
    expect(wrapper.findAll("code")).toHaveLength(0);

    wrapper.unmount();
  });
});

describe("N1-2: Global Ask-Card Modal & Agent Activity Audit Modal", () => {
  it("resolves 5-choice L0 scope prompt and enforces read-only GET recheck without auto-retry on unknown tax proposal errors", async () => {
    const calls: RecordedCall[] = [];
    const scopeTask = {
      task_id: "1".repeat(32),
      task_type: "agent_approval",
      status: "pending_approval",
      requested_at: new Date().toISOString(),
      detail: {
        agent_id: "a".repeat(32),
        tool: "invoicehub.list_invoices",
        module: "invoices",
        detail_level: "redacted",
        company_id: "co_1",
        period: "2026-06",
      },
    };
    const taxTask = {
      task_id: "2".repeat(32),
      task_type: "agent_tax_proposal",
      status: "pending_approval",
      requested_at: new Date().toISOString(),
      detail: {
        agent_id: "a".repeat(32),
        tool: "invoicehub.propose_tax_note",
        proposal: { title: "合成全局解读", content_md: "结论正文。<script>window.__xss=1</script>" },
      },
    };
    let pending = [scopeTask, taxTask];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = (init?.method ?? "GET").toUpperCase();
        const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
        calls.push({ url, method, body });

        if (url === "/api/v1/agents/approvals" && method === "GET") return jsonResp(pending);
        if (url === `/api/v1/agents/approvals/${scopeTask.task_id}/resolve` && method === "POST") {
          pending = [taxTask];
          return jsonResp({ request_id: scopeTask.task_id, choice: body.choice });
        }
        if (url === `/api/v1/agents/approvals/${taxTask.task_id}/resolve` && method === "POST") {
          return jsonResp({ ok: false, error: { code: "SERVICE_UNAVAILABLE" } }, 503);
        }
        if (url === `/api/v1/agents/approvals/${taxTask.task_id}` && method === "GET") {
          return jsonResp({ ...taxTask, status: "approval_interrupted" });
        }
        return jsonResp({ ok: true });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useAgentsStore();
    await store.loadApprovals(false);

    const wrapper = mount(
      { components: { AgentApprovalModal }, template: "<div><AgentApprovalModal /></div>" },
      { global: { plugins: [pinia], stubs: { Teleport: true } }, attachTo: document.body },
    );
    await flushPromises();

    // 1) Scope Ask-Card shows all 5 choices and submits "hour".
    expect(wrapper.text()).toContain("外部 Agent 权限询问");
    const choices = wrapper.findAll('.agent-ask-choices button').map((b) => b.text());
    expect(choices).toEqual(["仅这一次", "本会话允许", "允许 1 小时", "始终允许", "拒绝"]);
    await wrapper.findAll('.agent-ask-choices button').find((b) => b.text() === "允许 1 小时")!.trigger("click");
    await flushPromises();
    expect(calls.some((c) => c.url.endsWith(`/${scopeTask.task_id}/resolve`) && (c.body as { choice?: string }).choice === "hour")).toBe(true);

    // 2) Next pending item is the tax proposal rendered as plain text (zero <script> execution).
    expect(wrapper.text()).toContain("外部 Agent 税务提案审批");
    expect(wrapper.text()).toContain("合成全局解读");
    expect(wrapper.find("script").exists()).toBe(false);

    // 3) Ambiguous 503 triggers read-only GET recheck, locks buttons, and NEVER retries POST.
    await wrapper.findAll('.agent-ask-choices button').find((b) => b.text() === "批准并保存")!.trigger("click");
    await flushPromises();
    expect(calls.filter((c) => c.url.endsWith(`/${taxTask.task_id}/resolve`))).toHaveLength(1);
    expect(calls.some((c) => c.url === `/api/v1/agents/approvals/${taxTask.task_id}` && c.method === "GET")).toBe(true);
    expect(wrapper.text()).toContain("已终止");
    expect(wrapper.findAll('.agent-ask-choices button')[0]!.attributes("disabled")).toBeDefined();

    wrapper.unmount();
  });

  it("loads paginated Agent activity records with cursor before_seq and event filters", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        calls.push(url);
        if (url === "/api/v1/agents/activity?limit=50") {
          return jsonResp({
            items: [
              {
                seq: 102,
                event_type: "agent.tool_called",
                ts: "2026-12-09 21:00:00",
                payload: {
                  agent_id: "a".repeat(32),
                  tool: "invoicehub.list_invoices",
                  detail_level: "redacted",
                  argument_summary: { fields: ["company_id", "target_id"] },
                  duration_ms: 14,
                  status_code: "OK",
                },
              },
              {
                seq: 101,
                event_type: "agent.session_opened",
                ts: "2026-12-09 20:59:00",
                payload: { agent_id: "a".repeat(32) },
              },
            ],
            next_before_seq: 101,
          });
        }
        if (url === "/api/v1/agents/activity?limit=50&before_seq=101") {
          return jsonResp({
            items: [
              {
                seq: 100,
                event_type: "agent.prompt_resolved",
                ts: "2026-12-09 20:58:00",
                payload: { agent_id: "a".repeat(32), tool: "invoicehub.cost_view", status_code: "APPROVED", choice: "once" },
              },
            ],
            next_before_seq: null,
          });
        }
        return jsonResp({ version: 1, revision: 1, status: "running", agents: {}, rules: [] });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useAgentsStore();
    store.openActivity();

    const wrapper = mount(
      { components: { AgentActivityModal }, template: "<div><AgentActivityModal /></div>" },
      { global: { plugins: [pinia], stubs: { Teleport: true } }, attachTo: document.body },
    );
    await flushPromises();

    expect(wrapper.findAll("tbody tr")).toHaveLength(2);
    expect(wrapper.text()).toContain("invoicehub.list_invoices");
    expect(wrapper.text()).toContain("company_id, target_id");

    // Load next cursor page via before_seq=101.
    await wrapper.findAll("button").find((b) => b.text() === "加载更早记录")!.trigger("click");
    await flushPromises();
    expect(calls).toContain("/api/v1/agents/activity?limit=50&before_seq=101");
    expect(wrapper.findAll("tbody tr")).toHaveLength(3);
    expect(wrapper.text()).toContain("仅这一次");

    // Filter to prompts only.
    await wrapper.findAll('.period-segment button').find((b) => b.text() === "询问与审批")!.trigger("click");
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(1);

    wrapper.unmount();
  });
});

describe("预制任务交接", () => {
  it("仅移交当前回执，分开显示系统和复制结果，忽略切换目录前的回执", async () => {
    const { default: AgentPresetTasks } = await import("../src/components/AgentPresetTasks.vue");
    setActivePinia(createPinia());
    const store = useAgentsStore();
    store.state = {
      status: "running", revision: 1, version: 1, rules: [],
      agents: {
        a: { source: "codex", target_id: "one", revoked: false, created_at: 1, level: "L0" },
        b: { source: "claude", target_id: "one", revoked: false, created_at: 1, level: "L0" },
      },
    };
    let finish!: (res: Response) => void;
    const pending = new Promise<Response>(resolve => { finish = resolve; });
    const receipt_id = "a".repeat(32);
    const prompt = "连接自检 " + receipt_id;
    let launches = 0;
    const fetch = vi.fn((url: string, options: RequestInit) => {
      if (url.endsWith("/prepare")) return Promise.resolve(jsonResp({ receipt_id, prompt }));
      if (url.endsWith("/launch")) {
        expect(JSON.parse(options.body as string)).toEqual({ receipt_id });
        return Promise.resolve(jsonResp({ launch_status: ++launches === 1 ? "submitted" : "unavailable" }));
      }
      return pending;
    });
    vi.stubGlobal("fetch", fetch);
    const clipboard = vi.spyOn(settingsHelpers, "copyTextToClipboard")
      .mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error("blocked"));
    const view = mount(AgentPresetTasks, { props: { active: true, target: "one" } });
    try {
      expect(view.get("button").attributes("disabled")).toBeDefined();
      store.adapters = [{ source: "codex", detected: true, binding: "missing", transport: "stdio", state: "idle" }];
      await view.get("select").setValue("codex");
      expect(view.text()).toContain("缺少 InvoiceHub 条目");
      expect(view.get("button").attributes("disabled")).toBeDefined();
      store.adapters[0]!.binding = "current";
      for (const client of ["codex", "claude"]) {
        await view.get("select").setValue(client);
        await view.get("button").trigger("click");
        await flushPromises();
        expect(view.find("a").exists()).toBe(false);
        expect((view.get("textarea").element as HTMLTextAreaElement).value).toBe(prompt);
        const open = view.findAll("button").find(btn => btn.text().startsWith("复制并打开"))!;
        await open.trigger("click");
        await flushPromises();
        expect(open.attributes("disabled")).toBeDefined();
        expect(clipboard).toHaveBeenLastCalledWith(prompt);
        expect(view.text()).toContain(client === "codex" ? "系统已接受打开请求" : "系统未能打开 Claude Code");
        expect(view.text()).toContain(client === "codex" ? "指令已复制" : "自动复制失败");
        if (client === "claude") expect(view.text()).toContain("HUB_ACCESS_DENIED");
        expect(view.text()).not.toContain("已收到网关摘要");
        expect(view.text()).toContain("等待客户端调用");
      }
      await view.findAll("button").find(btn => btn.text() === "查询回执")!.trigger("click");
      await view.setProps({ target: "two" });
      finish(jsonResp({ status: "completed", summary: { ok: true } }));
      await flushPromises();
      expect(view.text()).toContain("请先为当前目录配对");
      expect(view.text()).not.toContain("已收到网关摘要");
      expect(fetch).toHaveBeenCalledTimes(5);
      expect(launches).toBe(2);
    } finally {
      view.unmount();
    }
  });

  it("在 Agent 设置面板挂载「试试这样用」财税固定提问卡并保持零 <code>、模式切换与手动复制兜底", async () => {
    setActivePinia(createPinia());
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/v1/agents") {
          return jsonResp({ version: 1, revision: 1, status: "running", agents: {}, rules: [] });
        }
        if (url === "/api/v1/agents/adapters") {
          return jsonResp([
            { source: "workbuddy", detected: true, binding: "current", transport: "stdio", state: "completed" },
            { source: "codex", detected: false, binding: "missing", transport: "stdio", state: "idle" },
            { source: "claude", detected: false, binding: "missing", transport: "stdio", state: "idle" },
          ]);
        }
        return jsonResp({ ok: true });
      }),
    );
    const clipboard = vi
      .spyOn(settingsHelpers, "copyTextToClipboard")
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce(new Error("clipboard blocked"));

    const wrapper = mount(SettingsAgentPanel, {
      props: { active: true, activeTargetId: "target_demo" },
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();
    try {
      expect(wrapper.findAll("code")).toHaveLength(0);
      expect(wrapper.findAll("pre")).toHaveLength(0);
      const card = wrapper.get(".tax-prompt-examples");
      expect(card.text()).toContain("试试这样用 · 财税固定提问示例");
      expect(card.findAll(".tax-prompt-examples__item")).toHaveLength(5);

      await card.get('[data-prompt-id="tax_policy_compare"] button').trigger("click");
      await flushPromises();
      expect(clipboard).toHaveBeenCalledTimes(1);
      expect(String(clipboard.mock.calls[0]?.[0] || "")).toContain("get_tax_policy_full");
      expect(card.text()).toContain("已复制「对比新旧政策变化」提问模板");

      await card.findAll('[role="group"] button').find((b) => b.text() === "简洁问法")!.trigger("click");
      await card.get('[data-prompt-id="tax_filing_deadline_check"] button').trigger("click");
      await flushPromises();
      expect(card.text()).toContain("自动复制失败");
      const textarea = card.get('textarea[aria-label="手动复制提问内容"]');
      expect((textarea.element as HTMLTextAreaElement).value).toContain("12366 办税日历");
    } finally {
      wrapper.unmount();
    }
  });
});
