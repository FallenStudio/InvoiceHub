import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import App from "../src/App.vue";
import WorkspaceSettings from "../src/components/WorkspaceSettings.vue";
import { createAppRouter } from "../src/router";
import { useCompaniesStore } from "../src/stores/companies";
import { useModulesStore } from "../src/stores/modules";
import { useSystemStore } from "../src/stores/system";
import { SIDEBAR_DEFAULT, useWorkspaceStore } from "../src/stores/workspace";

interface RecordedRequest {
  url: string;
  method: string;
  body: unknown;
  headers?: Record<string, string>;
}

function makeFixtures() {
  return {
    health: {
      ok: true,
      status: "ready",
      product_version: "1.0.0",
      platform: "macos",
      background_status: "ready",
      watch_dir: "/合成/当前目录",
      target_id: "target_demo",
    },
    settings: {
      ok: true,
      host: "127.0.0.1",
      port: 8766,
      config_path: "/合成/config/app.local.json",
      mode: { key: "v1-localhost-refactor", label: "重构版 localhost" },
      watch_dir: "/合成/当前目录",
      outbound_invoice_dir: "/合成/开具发票",
      active_target_id: "target_demo",
      active_target_paths: {
        id: "target_demo",
        watch_dir: "/合成/当前目录",
        workspace_dir: "/合成/runtime/targets/target_demo/workspace",
        state_dir: "/合成/runtime/targets/target_demo/state",
        localappdata_dir: "/合成/runtime/targets/target_demo/localappdata",
      },
      active_summary: {
        summary_path: "/合成/workspace/发票汇总.csv",
        summary_xlsx_path: "/合成/workspace/发票汇总.xlsx",
        source_exists: true,
        summary_xlsx_exists: false,
      },
      active_cost_analysis: {
        output_detail_csv_path: "/合成/当前目录/成本发票明细.csv",
        output_summary_xlsx_path: "/合成/当前目录/成本发票汇总.xlsx",
        reference_status_path: "/合成/当前目录/成本开票状态.json",
        output_detail_csv_exists: true,
        output_summary_xlsx_exists: true,
        reference_status_exists: true,
      },
      recent_watch_dirs: ["/合成/当前目录", "/合成/历史目录A"],
      preferences_path: "/合成/runtime/local_state/preferences.json",
      path_validation: { ok: true, can_monitor: true, summary: "目录可用，发现 3 个支持的发票文件。" },
      diagnostics: {
        runtime_dir: "/合成/runtime",
        db_path: "/合成/runtime/invoice_hub.db",
        server_state_path: "/合成/runtime/server_state.json",
        localappdata_dir: "/合成/runtime/targets/target_demo/localappdata",
        preferences_path: "/合成/runtime/local_state/preferences.json",
      },
    },
    bridge: {
      ok: true,
      running: true,
      ready: true,
      observer_active: true,
      pid: 4321,
      lock_exists: true,
      lock_path: "/合成/state/monitor.lock",
      stop_file_exists: false,
      stop_file_path: "/合成/state/monitor.stop",
      last_trigger: "event_sync",
      last_sync_at: "2026-12-01T12:00:00Z",
      last_heartbeat_at: "2026-12-01T12:01:00Z",
      last_event_at: "2026-12-01T12:00:01Z",
      log_path: "/合成/state/monitor.log",
      processed_path: "/合成/state/processed_files.json",
      manual_overrides_path: "/合成/state/manual_overrides.json",
      reason: "running",
    },
    documents: {
      ok: true,
      watch_dir: "/合成/当前目录",
      outbound_invoice_dir: "/合成/开具发票",
      outbound_dir_validation: { ok: true, can_use: true, summary: "开具发票目录可用。" },
      recent_outbound_invoice_dirs: ["/合成/开具发票", "/合成/历史出库"],
      defaults: {
        inbound: { 采购员: "张三", 负责人: "", 仓管员: "", 制表人: "李四" },
        outbound: { 收货单位: "甲单位", 地址: "", 电话: "", 联系人: "", 编辑人: "", 收货人: "", 项目负责人: "" },
      },
    },
    skins: {
      ok: true,
      enabled_skin_id: null as string | null,
      default_skin_id: null,
      active_skin: null as Record<string, unknown> | null,
      skins: [
        { id: "website-dark", name: "Dark 深色", description: "深色外观", stylesheet_url: "/api/v1/skins/website-dark/files/skin.css?v=1", builtin: true, read_only: true },
        { id: "ink-pulse", name: "Ink Pulse", description: "墨潮电波", stylesheet_url: "/api/v1/skins/ink-pulse/files/skin.css?v=1", builtin: true, read_only: true },
      ],
    },
    appIcons: {
      ok: true,
      icon: "website",
      default_icon: "website",
      icons: [
        { id: "website", name: "hi.（默认）", description: "默认图标", preview_url: "/static/app-icon/website/icon_256.png", favicon_url: "/static/app-icon/website/icon_32.png" },
        { id: "orange", name: "暖橙", description: "暖橙图标", preview_url: "/static/app-icon/orange/icon_256.png", favicon_url: "/static/app-icon/orange/icon_32.png" },
      ],
    },
    preferences: {
      ok: true,
      preferences_path: "/合成/runtime/local_state/preferences.json",
      allowed: { desktop_available: false },
      preferences: {
        cost_row_limit: 30,
        long_path_display: "truncate-hover-scroll",
        document_export_existing_strategy: "prompt",
        system_shutdown_behavior: "ask",
        startup_surface: "browser",
        auto_check_updates: true,
        allow_print_popups: true,
        ocr_candidate_dir: "",
      },
    },
    ocrSettings: {
      ok: true,
      provider_mode: "disabled",
      endpoint_url: "",
      default_paddle_api_url: "https://paddleocr.aistudio-app.com/ocr",
      timeout_seconds: 30,
      token_configured: false,
      cloud_consent_acknowledged: false,
      enabled_companies: [] as string[],
      ready: false,
      local_ocr_supported: false,
      message: "未配置",
    },
    ocrStatus: { ok: true, running: false, message: "未启用" },
    companies: {
      ok: true,
      revision: 1,
      monitored_company_id: "comp_a",
      companies: [
        {
          id: "comp_a",
          name: "示例商贸公司",
          root_path: "/合成/示例商贸公司",
          root_status: "present",
          monitored: true,
          monitored_subdir_key: "cost_invoice_dir",
          current_taxpayer_type: "general",
          current_taxpayer_label: "一般纳税人",
          taxpayer_periods: [{ effective_from: "2026-01", taxpayer_type: "general" }],
          subdirs: [
            { key: "cost_invoice_dir", label: "成本发票", default_label: "成本发票", relative_path: "成本发票", path: "/合成/示例商贸公司/成本发票", status: "present" },
            { key: "issued_invoice_dir", label: "开具发票", default_label: "开具发票", relative_path: "开具发票", path: "/合成/示例商贸公司/开具发票", status: "missing" },
          ],
        },
      ],
    },
    sources: {
      ok: true,
      capabilities: {
        mounted: true,
        sftp_agent: true,
        private_key: true,
        password: true,
        remote_write: false,
        change_cursor: false,
      },
      sources: [
        {
          id: "src_1",
          name: "办公室共享盘",
          protocol: "mounted" as const,
          root: "/Volumes/FinanceShare",
          revision: 2,
          connection: "online",
          sync: "idle",
          error: "",
          task_id: "",
          fingerprints: [],
          generation: "g1",
          snapshot: "current",
          last_complete_at: "2026-12-01 10:00",
          last_verified_at: "2026-12-01 10:05",
          coverage: "full",
          entry_count: 120,
          cached_count: 42,
          cache_budget: 512 * 1024 ** 2,
          cache_usage: { objects: 42, bytes: 12 * 1024 ** 2, files: 42 },
          summarized_scopes: [""],
          binding: null as { company_id: string; role: string; scope_parent_id?: string; binding_revision?: number } | null,
          modules: {
            company_directories: true,
            company_ledger: false,
            company_projects: false,
            company_costs_v2: false,
            company_inventory: false,
            company_compare: false,
          },
        },
      ],
    },
    diagnosticsSummary: { ok: true, text: "InvoiceHub 诊断摘要\ntarget_id: target_demo" },
    about: {
      ok: true,
      product: { name: "InvoiceHub", display_name: "InvoiceHub", version: "1.0.0" },
      companion: { days: 651 },
      package: { id: "pkg-mac", platform: "macos", architecture: "arm64", type: "preview-dmg" },
      build: { id: "build-1234", api_contract_version: "1.0" },
      links: { website: "/website/", github: "https://github.com/FallenStudio/InvoiceHub", release_notes: "https://github.com/FallenStudio/InvoiceHub/blob/main/CHANGELOG.md" },
      update: { status: "idle", message: "尚未检查更新。" },
    },
    temporary: { ok: true, settings: { batch_limit: 20, auto_open: true } },
    tags: { ok: true, revision: 1, tags: [] },
    taxKbStatus: {
      mode: "online_first",
      provider: "official_whitelist",
      online_search_configured: false,
      sources: [
        {
          source_id: "chinatax",
          name: "国家税务总局",
          host: "www.chinatax.gov.cn",
          authority_level: "A_STATUTE",
          status: "unknown",
          last_online_ok_at: null as string | null,
          last_error: null as string | null,
        },
      ],
      cache: {
        budget_bytes: 64 * 1024 ** 2,
        used_bytes: 4096,
        document_count: 2,
        pinned_count: 1,
        pinned_bytes: 2048,
        path_hint: "runtime/local_state/tax_kb/cache.sqlite",
      },
      settings: {
        revision: 1,
        cache_budget_mib: 64,
        online_enabled: true,
        default_region_code: "000000",
      },
    },
    agents: {
      version: 1,
      revision: 1,
      status: "running",
      agents: {},
      rules: [],
    },
    agentAdapters: [
      { source: "workbuddy", detected: true, transport: "stdio", state: "idle" },
      { source: "codex", detected: true, transport: "stdio", state: "completed" },
      { source: "claude", detected: false, transport: "stdio", state: "idle" },
    ],
  };
}

function stubSettings(customHandler?: (req: RecordedRequest) => Response | Promise<Response> | undefined) {
  const fixtures = makeFixtures();
  const requests: RecordedRequest[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      let parsedBody: unknown = undefined;
      if (typeof init?.body === "string") {
        try { parsedBody = JSON.parse(init.body); } catch { parsedBody = init.body; }
      } else if (init?.body !== undefined) {
        parsedBody = init.body;
      }
      const headers = init?.headers as Record<string, string> | undefined;
      const recorded: RecordedRequest = { url, method, body: parsedBody, headers };
      requests.push(recorded);
      if (customHandler) {
        const overridden = await customHandler(recorded);
        if (overridden) return overridden;
      }
      if (url === "/api/v1/health") return new Response(JSON.stringify(fixtures.health));
      if (url === "/api/v1/settings" && method === "GET") return new Response(JSON.stringify(fixtures.settings));
      if (url === "/api/v1/settings" && method === "PUT") {
        fixtures.settings.watch_dir = String((parsedBody as { watch_dir?: string })?.watch_dir ?? fixtures.settings.watch_dir);
        return new Response(JSON.stringify(fixtures.settings));
      }
      if (url === "/api/v1/bridge/status") return new Response(JSON.stringify(fixtures.bridge));
      if (url.startsWith("/api/v1/documents/state")) return new Response(JSON.stringify(fixtures.documents));
      if (url === "/api/v1/skins") return new Response(JSON.stringify(fixtures.skins));
      if (url === "/api/v1/app-icon" && method === "GET") return new Response(JSON.stringify(fixtures.appIcons));
      if (url === "/api/v1/app-icon" && method === "PUT") {
        fixtures.appIcons.icon = String((parsedBody as { icon?: string })?.icon ?? "website");
        return new Response(JSON.stringify({ ...fixtures.appIcons, updated: true }));
      }
      if (url === "/api/v1/preferences" && method === "GET") return new Response(JSON.stringify(fixtures.preferences));
      if (url === "/api/v1/preferences" && method === "PUT") {
        Object.assign(fixtures.preferences.preferences, parsedBody ?? {});
        return new Response(JSON.stringify(fixtures.preferences));
      }
      if (url === "/api/v1/ocr/settings" && method === "GET") return new Response(JSON.stringify(fixtures.ocrSettings));
      if (url === "/api/v1/ocr/settings" && method === "PUT") {
        const patch = (parsedBody ?? {}) as Record<string, unknown>;
        Object.assign(fixtures.ocrSettings, {
          provider_mode: patch.provider_mode ?? fixtures.ocrSettings.provider_mode,
          endpoint_url: patch.endpoint_url ?? fixtures.ocrSettings.endpoint_url,
          timeout_seconds: patch.timeout_seconds ?? fixtures.ocrSettings.timeout_seconds,
          cloud_consent_acknowledged: patch.cloud_consent_acknowledged ?? fixtures.ocrSettings.cloud_consent_acknowledged,
          enabled_companies: patch.enabled_companies ?? fixtures.ocrSettings.enabled_companies,
          token_configured: patch.clear_token ? false : (Boolean(patch.access_token) || fixtures.ocrSettings.token_configured),
          ready: patch.provider_mode === "paddle_api" && Boolean(patch.cloud_consent_acknowledged) && (Boolean(patch.access_token) || fixtures.ocrSettings.token_configured),
          message: "OCR 配置已更新。",
        });
        return new Response(JSON.stringify(fixtures.ocrSettings));
      }
      if (url === "/api/v1/ocr/service-status") return new Response(JSON.stringify(fixtures.ocrStatus));
      if (url === "/api/v1/companies") return new Response(JSON.stringify(fixtures.companies));
      if (url === "/api/v1/sources" && method === "GET") return new Response(JSON.stringify(fixtures.sources));
      if (url === "/api/v1/sources/src_1" && method === "GET") {
        return new Response(JSON.stringify({ ok: true, source: fixtures.sources.sources[0] }));
      }
      if (url === "/api/v1/sources/src_1/settings/preview" && method === "POST") {
        return new Response(JSON.stringify({ ok: true, preview_hash: "plan_src_1" }));
      }
      if (url === "/api/v1/sources/src_1" && method === "PATCH") {
        const patch = (parsedBody ?? {}) as { cache_budget?: number; binding?: { company_id: string; role: string; scope_parent_id?: string; binding_revision?: number } | null };
        const item = fixtures.sources.sources[0]!;
        item.cache_budget = patch.cache_budget ?? item.cache_budget;
        item.binding = patch.binding ? { ...patch.binding, binding_revision: (item.binding?.binding_revision ?? 0) + 1 } : null;
        item.revision += 1;
        return new Response(JSON.stringify({ ok: true, source: { ...item } }));
      }
      if (url === "/api/v1/sources/src_1/tasks" && method === "POST") {
        return new Response(JSON.stringify({ ok: true, source: { ...fixtures.sources.sources[0] } }));
      }
      if (url === "/api/v1/sources/src_1/cache" && method === "DELETE") {
        fixtures.sources.sources[0]!.cached_count = 0;
        return new Response(JSON.stringify({ ok: true }));
      }
      if (url.startsWith("/api/v1/sources/src_1?") && method === "DELETE") {
        fixtures.sources.sources = [];
        return new Response(JSON.stringify({ ok: true }));
      }
      if (url === "/api/v1/diagnostics/summary") return new Response(JSON.stringify(fixtures.diagnosticsSummary));
      if (url === "/api/v1/about") return new Response(JSON.stringify(fixtures.about));
      if (url === "/api/v1/about/release-notes") {
        return new Response(JSON.stringify({
          ok: true,
          version: "1.0.0",
          tag: "v1.0.0",
          title: "InvoiceHub v1.0.0 版本更新要点",
          subtitle: "一站式发票汇总系统",
          highlights: [{ category: "成本分析 V2", items: ["新增「库存与开票」视图"] }],
        }));
      }
      if (url === "/api/v1/about/privacy") {
        return new Response(JSON.stringify({
          ok: true,
          title: "InvoiceHub 隐私政策与数据边界说明",
          updated_at: "2026-12-02",
          summary: "本地优先架构，零产品遥测。",
          sections: [{ heading: "1. 本地优先", body: "源发票仅保存在本机。" }],
        }));
      }
      if (url === "/api/v1/about/acknowledgements") {
        return new Response(JSON.stringify({
          ok: true,
          product_version: "1.0.0",
          release_tag: "v1.0.0",
          project_license: "AGPL-3.0-or-later",
          stack_summary: "Vue 3, FastAPI, Tauri 2",
          data_sovereignty_notice: "用户业务数据不受 AGPL 传染约束。",
          groups: [{ category: "桌面宿主", items: [{ name: "Tauri", version: "2.11.5", license: "Apache-2.0 OR MIT", role: "桌面宿主" }] }],
          public_data_sources: [
            {
              name: "国家税务总局税收政策法规库",
              source: "fgk.chinatax.gov.cn",
              authority: "A 级法规公文",
              role: "税务知识库与行业财税图谱引用的公开法规原文",
            },
          ],
          learning_disclaimer: {
            title: "财税学习与辅助自查免责声明",
            summary: "税务工作台、知识库与行业财税图谱均以学习与内部自查辅助为目的。",
            points: ["具体税费种与税率一律以电子税务局有效《税费种认定》及现行有效原文为准。"],
          },
        }));
      }
      if (url === "/api/v1/temporary-recognition/settings" && method === "GET") return new Response(JSON.stringify(fixtures.temporary));
      if (url === "/api/v1/temporary-recognition/settings" && method === "PUT") {
        fixtures.temporary.settings = parsedBody as { batch_limit: number; auto_open: boolean };
        return new Response(JSON.stringify(fixtures.temporary));
      }
      if (url.startsWith("/api/v1/invoice-tags")) return new Response(JSON.stringify(fixtures.tags));
      if (url.startsWith("/api/v1/tax-kb/status")) {
        if (url.includes("probe=true")) {
          fixtures.taxKbStatus.sources[0]!.status = "online";
          fixtures.taxKbStatus.sources[0]!.last_online_ok_at = "2026-12-07T11:00:00Z";
        }
        return new Response(JSON.stringify(fixtures.taxKbStatus));
      }
      if (url === "/api/v1/tax-kb/cache/settings" && method === "PUT") {
        const body = parsedBody as { revision: number; cache_budget_mib: number; online_enabled: boolean; default_region_code: string };
        fixtures.taxKbStatus.settings = {
          revision: body.revision + 1,
          cache_budget_mib: body.cache_budget_mib,
          online_enabled: body.online_enabled,
          default_region_code: body.default_region_code,
        };
        fixtures.taxKbStatus.mode = body.online_enabled ? "online_first" : "offline_only";
        fixtures.taxKbStatus.cache.budget_bytes = body.cache_budget_mib * 1024 ** 2;
        return new Response(JSON.stringify({ settings: fixtures.taxKbStatus.settings, evicted: 0, cache: fixtures.taxKbStatus.cache }));
      }
      if (url === "/api/v1/tax-kb/cache/clear" && method === "POST") {
        const keepPinned = Boolean((parsedBody as { keep_pinned?: boolean })?.keep_pinned);
        fixtures.taxKbStatus.cache.document_count = keepPinned ? fixtures.taxKbStatus.cache.pinned_count : 0;
        fixtures.taxKbStatus.cache.used_bytes = keepPinned ? fixtures.taxKbStatus.cache.pinned_bytes : 0;
        if (!keepPinned) {
          fixtures.taxKbStatus.cache.pinned_count = 0;
          fixtures.taxKbStatus.cache.pinned_bytes = 0;
        }
        return new Response(JSON.stringify({ removed: 1, ...fixtures.taxKbStatus.cache }));
      }
      if (url === "/api/v1/tax-kb/seed/import" && method === "POST") {
        fixtures.taxKbStatus.cache.document_count += 1;
        return new Response(JSON.stringify({ imported: 1, ...fixtures.taxKbStatus.cache }));
      }
      if (url === "/api/v1/agents" && method === "GET") return new Response(JSON.stringify(fixtures.agents));
      if (url === "/api/v1/agents/adapters" && method === "GET") return new Response(JSON.stringify(fixtures.agentAdapters));
      if (url === "/api/v1/agents/approvals" && method === "GET") return new Response(JSON.stringify([]));
      if (url.startsWith("/api/v1/agents/activity") && method === "GET") return new Response(JSON.stringify({ items: [], next_before_seq: null }));
      return new Response(JSON.stringify({ ok: true }));
    }),
  );

  return { fixtures, requests };
}

async function mountSettings(initialHash = "", customHandler?: Parameters<typeof stubSettings>[0]) {
  const { fixtures, requests } = stubSettings(customHandler);
  const pinia = createPinia();
  setActivePinia(pinia);
  const router = createAppRouter(createMemoryHistory());
  await router.push(`/settings${initialHash}`);
  const wrapper = mount(WorkspaceSettings, {
    props: { active: true, recovery: false },
    global: { plugins: [pinia, router], stubs: { Teleport: true } },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, router, requests, fixtures };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
  document.body.innerHTML = "";
  document.getElementById("appIconLink")?.remove();
  delete document.documentElement.dataset.workspaceIsolatedSkins;
  delete document.documentElement.dataset.longPathDisplay;
});

describe("native Vue WorkspaceSettings (WS-13)", () => {
  it("renders all 15 grouped categories with zero iframes, no exposed code blocks, keyword filter, and keyboard navigation", async () => {
    const { wrapper, requests } = await mountSettings();
    expect(wrapper.find("iframe").exists()).toBe(false);
    const tabs = wrapper.findAll('[role="tab"]');
    expect(tabs).toHaveLength(15);
    expect(tabs[0]!.attributes("aria-selected")).toBe("true");
    // Primary settings screens must never expose developer <code> blocks or top-level KV tables outside <details>.
    expect(wrapper.findAll("code")).toHaveLength(0);
    for (const dl of wrapper.findAll("dl.settings-kv")) {
      expect(dl.element.closest("details")).not.toBeNull();
    }
    for (const pre of wrapper.findAll("pre")) {
      expect(pre.element.closest("details")).not.toBeNull();
      expect(pre.element.closest("details")?.hasAttribute("open")).toBe(false);
    }
    // Settings reads documents state with selection_only=true to avoid triggering an outbound scan.
    expect(requests.some((req) => req.url === "/api/v1/documents/state?selection_only=true")).toBe(true);

    await tabs[0]!.trigger("keydown", { key: "ArrowDown" });
    await flushPromises();
    expect(wrapper.get("#ws-settings-tab-appearance").attributes("aria-selected")).toBe("true");

    await tabs[1]!.trigger("keydown", { key: "End" });
    await flushPromises();
    expect(wrapper.get("#ws-settings-tab-about").attributes("aria-selected")).toBe("true");

    // Declarative registry keyword filter (N1-1): English/Chinese synonyms narrow sidebar cleanly.
    const filterInput = wrapper.get('input[aria-label="筛选设置分类"]');
    await filterInput.setValue("MCP");
    await flushPromises();
    const mcpTabs = wrapper.findAll('[role="tab"]');
    expect(mcpTabs.map((t) => t.attributes("id"))).toEqual(["ws-settings-tab-agent"]);

    await filterInput.setValue("滚动条");
    await flushPromises();
    expect(wrapper.findAll('[role="tab"]').map((t) => t.attributes("id"))).toEqual(["ws-settings-tab-preferences"]);

    await filterInput.setValue("不存在的关键词xyz");
    await flushPromises();
    expect(wrapper.findAll('[role="tab"]')).toHaveLength(0);
    expect(wrapper.text()).toContain("未找到匹配的设置分类");
    await wrapper.findAll(".settings-nav__empty button").find((b) => b.text() === "清空筛选")!.trigger("click");
    await flushPromises();
    expect(wrapper.findAll('[role="tab"]')).toHaveLength(15);
  });

  it("protects unsaved watch_dir and document default drafts across SSE refreshes and formats rename reasons", async () => {
    const { wrapper, requests } = await mountSettings("#paths", (req) => {
      if (req.url === "/api/v1/settings/pick-watch-dir") {
        return new Response(JSON.stringify({
          ok: true,
          selected: true,
          watch_dir: "/合成/新选择的草稿目录",
          validation: { ok: true, can_monitor: true, summary: "目录可用，发现 8 个支持的发票文件。" },
        }));
      }
      if (req.url === "/api/v1/settings/rename-invoice-files") {
        return new Response(JSON.stringify({
          ok: true,
          renamed: 2,
          skipped: 1,
          skipped_by_reason: { invalid_seller: 1 },
          message: "已重命名 2 个文件，跳过 1 个。",
        }));
      }
      return undefined;
    });

    const pathsPanel = wrapper.get("#ws-settings-panel-paths");
    await pathsPanel.findAll("button").find((b) => b.text() === "选择文件夹")!.trigger("click");
    await flushPromises();
    const watchInput = pathsPanel.get('input[type="text"]').element as HTMLInputElement;
    expect(watchInput.value).toBe("/合成/新选择的草稿目录");
    expect(pathsPanel.text()).toContain("待保存目录");
    expect(requests.some((req) => req.url === "/api/v1/settings" && req.method === "PUT")).toBe(false);

    // Simulate background SSE refresh: unsaved draft must survive untouched.
    window.dispatchEvent(new Event("workspace:invoices-updated"));
    await flushPromises();
    expect((pathsPanel.get('input[type="text"]').element as HTMLInputElement).value).toBe("/合成/新选择的草稿目录");

    // One-click rename surfaces skipped reason labels cleanly.
    await pathsPanel.findAll("button").find((b) => b.text() === "一键修改")!.trigger("click");
    await flushPromises();
    expect(pathsPanel.text()).toContain("销售方缺失或无效 1");

    // Saving commits PUT /api/v1/settings and emits stateChanged.
    await pathsPanel.findAll("button").find((b) => b.text() === "保存目录")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/settings" && req.method === "PUT")).toBe(true);
    expect(wrapper.emitted("stateChanged")).toBeTruthy();

    // Document defaults draft survives background reload until saved.
    await wrapper.get("#ws-settings-tab-documents").trigger("click");
    const docsPanel = wrapper.get("#ws-settings-panel-documents");
    const buyerInput = docsPanel.findAll('section[aria-label="入库单默认信息"] input')[0]!;
    await buyerInput.setValue("王五草稿");
    window.dispatchEvent(new Event("workspace:invoices-updated"));
    await flushPromises();
    expect((buyerInput.element as HTMLInputElement).value).toBe("王五草稿");
    await docsPanel.findAll("button").find((b) => b.text() === "保存入库默认信息")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/documents/defaults" && req.method === "PUT")).toBe(true);
  });

  it("handles runtime monitor controls, preference sync, and remembered direct shutdown contract", async () => {
    const { wrapper, requests } = await mountSettings("#preferences", (req) => {
      if (req.url === "/api/v1/server/shutdown") {
        return new Response(JSON.stringify({ ok: true, scheduled: true, shutdown_behavior: "keep_monitor", message: "正在关闭 WebUI。" }));
      }
      return undefined;
    });

    const prefPanel = wrapper.get("#ws-settings-panel-preferences");
    // Desktop startup surface button stays disabled when desktop_available is false.
    const desktopBtn = prefPanel.findAll("button").find((b) => b.text() === "桌面窗口")!;
    expect(desktopBtn.attributes("disabled")).toBeDefined();

    // Switching shutdown preference to keep_monitor updates Runtime panel immediately.
    await prefPanel.findAll("button").find((b) => b.text() === "保留监控")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/preferences" && req.method === "PUT")).toBe(true);

    // Changing long_path_display updates root dataset immediately.
    await prefPanel.findAll("button").find((b) => b.text() === "自动换行")!.trigger("click");
    await flushPromises();
    expect(document.documentElement.dataset.longPathDisplay).toBe("wrap");

    // Runtime tab now shows remembered keep_monitor button and executes one shutdown POST inside modal.
    await wrapper.get("#ws-settings-tab-runtime").trigger("click");
    const runtimePanel = wrapper.get("#ws-settings-panel-runtime");
    const shutdownBtn = runtimePanel.findAll("button").find((b) => b.text() === "关闭 WebUI")!;
    await shutdownBtn.trigger("click");
    await flushPromises();
    const shutdownCalls = requests.filter((req) => req.url === "/api/v1/server/shutdown");
    expect(shutdownCalls).toHaveLength(1);
    expect(shutdownCalls[0]!.body).toEqual({ shutdown_behavior: "keep_monitor", remember: false });
    expect(runtimePanel.text()).toContain("关闭命令已提交");
  });

  it("handles app icon update, skin isolation notice, ZIP import modal, and About/Diagnostics actions", async () => {
    document.documentElement.dataset.workspaceIsolatedSkins = "animal-island ink-pulse";
    const { wrapper, requests } = await mountSettings("#appearance", (req) => {
      if (req.url === "/api/v1/skins/ink-pulse/enable") {
        return new Response(JSON.stringify({ ok: true, enabled_skin_id: "ink-pulse", active_skin: { id: "ink-pulse", name: "Ink Pulse" }, skins: [] }));
      }
      if (req.url === "/api/v1/skins/import") {
        return new Response(JSON.stringify({ ok: true, message: "皮肤已导入", skin_id: "custom-zip" }));
      }
      if (req.url === "/api/v1/diagnostics/config-health") {
        return new Response(JSON.stringify({
          ok: true,
          overall: "warning",
          counts: { ok: 1, warning: 1, danger: 0 },
          checks: [{ key: "watch_dir", label: "当前发票目录", severity: "ok", summary: "目录可用。" }],
        }));
      }
      if (req.url === "/api/v1/diagnostics/support-package") {
        return new Response(JSON.stringify({
          ok: true,
          package_path: "/合成/runtime/local_state/support_packages/support.zip",
          manifest: { contains_source_invoices: false, contains_projection_files: false },
        }));
      }
      if (req.url === "/api/v1/update/check") {
        return new Response(JSON.stringify({
          ok: true,
          update: {
            status: "available",
            latest_version: "1.2.0",
            published_at: "2026-12-01",
            release_notes_url: "https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.2.0",
            can_direct_download: true,
            can_auto_install: false,
            artifact: {
              url: "https://github.com/FallenStudio/InvoiceHub/releases/download/v1.2.0/InvoiceHub-v1.2.0-macos-arm64-preview.dmg",
              size_bytes: 2 * 1024 * 1024,
              sha256: "abc123",
            },
            message: "发现新版本 v1.2.0。",
          },
        }));
      }
      if (req.url === "/api/v1/update/install") {
        return new Response(JSON.stringify({ detail: "Update installation unavailable" }), { status: 503 });
      }
      return undefined;
    });

    const appearancePanel = wrapper.get("#ws-settings-panel-appearance");
    // Switch app icon updates favicon link.
    await appearancePanel.get('input[name="workspaceAppIconChoice"][value="orange"]').trigger("change");
    await flushPromises();
    expect(document.getElementById("appIconLink")?.getAttribute("href")).toBe("/static/app-icon/orange/icon_32.png");

    // Enabling isolated skin saves preference and discloses workspace isolation without loading broken CSS.
    await appearancePanel.get('input[name="workspaceSkinChoice"][value="ink-pulse"]').setValue(true);
    await appearancePanel.findAll("button").find((b) => b.text() === "启用选中皮肤")!.trigger("click");
    await flushPromises();
    expect(appearancePanel.text()).toContain("工作区当前暂停应用该皮肤");
    expect(wrapper.emitted("appearance")).toBeTruthy();

    // Open skin import WsModal and upload a synthetic ZIP file.
    await appearancePanel.findAll("button").find((b) => b.text() === "皮肤管理与导入…")!.trigger("click");
    await flushPromises();
    const fileInput = appearancePanel.get('input[type="file"]');
    const syntheticZip = new File([new Uint8Array([80, 75, 5, 6])], "custom.zip", { type: "application/zip" });
    Object.defineProperty(fileInput.element, "files", { value: [syntheticZip], configurable: true });
    await fileInput.trigger("change");
    await appearancePanel.findAll("button").find((b) => b.text() === "导入皮肤包")!.trigger("click");
    await flushPromises();
    const importCall = requests.find((req) => req.url === "/api/v1/skins/import");
    expect(importCall?.headers?.["X-Skin-Filename"]).toBe("custom.zip");

    // Diagnostics: open /backend in OS browser, run health check, export support package.
    await wrapper.get("#ws-settings-tab-diagnostics").trigger("click");
    const diagPanel = wrapper.get("#ws-settings-panel-diagnostics");
    await diagPanel.findAll("button").find((b) => b.text() === "打开高级诊断")!.trigger("click");
    await flushPromises();
    await diagPanel.findAll("button").find((b) => b.text() === "配置健康检查")!.trigger("click");
    await flushPromises();
    await diagPanel.findAll("button").find((b) => b.text() === "导出支持包")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/settings/open-local-page" && JSON.stringify(req.body) === JSON.stringify({ page: "backend" }))).toBe(true);
    expect(diagPanel.text()).toContain("当前发票目录");
    expect(diagPanel.text()).toContain("support.zip");

    // About (WS-14): 4 grouped cards, technical details collapsed, separated bug/feature feedback,
    // inline auto-check toggle, diagnostic export with share-review notice, and 3 offline modals.
    await wrapper.get("#ws-settings-tab-about").trigger("click");
    const aboutPanel = wrapper.get("#ws-settings-panel-about");
    expect(aboutPanel.get("details").attributes("open")).toBeUndefined();
    expect(aboutPanel.text()).toContain("分享前请检查内容");

    await aboutPanel.findAll("button").find((b) => b.text() === "报告问题")!.trigger("click");
    await aboutPanel.findAll("button").find((b) => b.text() === "功能建议")!.trigger("click");
    expect(wrapper.emitted("openFeedback")).toEqual([["bug"], ["feature"]]);

    await aboutPanel.findAll("button").find((b) => b.text() === "官方网站")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/settings/open-local-page" && JSON.stringify(req.body) === JSON.stringify({ page: "website" }))).toBe(true);

    await aboutPanel.findAll("button").find((b) => b.text().includes("手冻僵的Fallen"))!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/about/links/developer")).toBe(true);

    await aboutPanel.findAll("button").find((b) => b.text() === "仅手工检查")!.trigger("click");
    await flushPromises();
    expect(
      requests.some(
        (req) => req.url === "/api/v1/preferences" && req.method === "PUT" && JSON.stringify(req.body) === JSON.stringify({ auto_check_updates: false }),
      ),
    ).toBe(true);

    await aboutPanel.findAll("button").find((b) => b.text() === "导出诊断报告")!.trigger("click");
    await flushPromises();
    expect(aboutPanel.text()).toContain("support.zip");

    await aboutPanel.findAll("button").find((b) => b.text().startsWith("查看更新日志"))!.trigger("click");
    await flushPromises();
    expect(aboutPanel.text()).toContain("InvoiceHub v1.0.0 版本更新要点");
    await aboutPanel.findAll("button").find((b) => b.text() === "关闭")!.trigger("click");

    await aboutPanel.findAll("button").find((b) => b.text() === "隐私政策")!.trigger("click");
    await flushPromises();
    expect(aboutPanel.text()).toContain("本地优先架构，零产品遥测");
    await aboutPanel.findAll("button").find((b) => b.text() === "关闭")!.trigger("click");

    await aboutPanel.findAll("button").find((b) => b.text() === "致谢")!.trigger("click");
    await flushPromises();
    expect(aboutPanel.text()).toContain("用户业务数据不受 AGPL 传染约束");
    expect(aboutPanel.text()).toContain("财税学习与辅助自查免责声明");
    expect(aboutPanel.text()).toContain("国家税务总局税收政策法规库");
    expect(aboutPanel.text()).toContain("fgk.chinatax.gov.cn");
    expect(aboutPanel.text()).toContain("税费种认定");
    expect(wrapper.findAll("code")).toHaveLength(0);
    await aboutPanel.findAll("button").find((b) => b.text() === "关闭")!.trigger("click");

    await aboutPanel.findAll("button").find((b) => b.text() === "检查更新")!.trigger("click");
    await flushPromises();
    expect(useSystemStore().updateAvailable).toBe(true);
    expect(aboutPanel.text()).toContain("1.2.0");
    expect(aboutPanel.text()).toContain("2.0 MB");
    // Even after updateAvailable expands version metadata, zero <code> or exposed dl.settings-kv exist!
    expect(wrapper.findAll("code")).toHaveLength(0);
    for (const dl of wrapper.findAll("dl.settings-kv")) {
      expect(dl.element.closest("details")).not.toBeNull();
    }

    // Unsigned manual download hides broken auto-install and offers direct browser download + release page.
    expect(aboutPanel.findAll("button").find((b) => b.text() === "安装更新")).toBeUndefined();
    expect(aboutPanel.text()).toContain("下载 DMG 后将应用拖入");

    await aboutPanel.findAll("button").find((b) => b.text() === "直接下载安装包")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/about/links/download")).toBe(true);

    await aboutPanel.findAll("button").find((b) => b.text() === "查看发布页")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/about/links/releases")).toBe(true);
  });

  it("opens one App-owned sponsor dialog from either entry without sending a request", async () => {
    const { requests } = stubSettings(({ url }) => url === "/api/v1/companies"
      ? Response.json({ ok: true, revision: 1, companies: [], monitored_company_id: null })
      : undefined);
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/settings#about");
    const app = mount(App, { global: { plugins: [pinia, router] }, attachTo: document.body });
    try {
      await flushPromises();
      expect(document.querySelector(".sponsor-modal")).toBeNull();
      expect(app.find(".rail-sponsor + .appearance-toggle").exists()).toBe(true);
      expect(app.findAll(".sponsor-cta-btn")).toHaveLength(1);
      const before = requests.length;
      for (const selector of [".rail-sponsor", ".sponsor-cta-btn"]) {
        await app.get(selector).trigger("click");
        await flushPromises();
        expect(document.querySelectorAll(".sponsor-modal")).toHaveLength(1);
        expect(document.querySelector(".sponsor-companion")?.textContent).toContain("651 天");
        document.querySelector<HTMLButtonElement>(".sponsor-close-btn")!.click();
        await flushPromises();
        expect(document.querySelector(".sponsor-modal")).toBeNull();
      }
      expect(requests).toHaveLength(before);
    } finally {
      app.unmount();
    }
  });

  it("consolidates full OCR editing, server source cache controls, workspace UI resets, and company overview navigation", async () => {
    const { wrapper, requests } = await mountSettings("#ocr");
    const workspace = useWorkspaceStore();
    const modules = useModulesStore();

    // 1) Full OCR editing + moved OCR candidate directory.
    const ocrPanel = wrapper.get("#ws-settings-panel-ocr");
    await ocrPanel.findAll("button").find((b) => b.text() === "PaddleOCR 官方 API")!.trigger("click");
    await ocrPanel.get('input[type="password"]').setValue("secret-demo-token");
    const checkboxes = ocrPanel.findAll('input[type="checkbox"]');
    await checkboxes[0]!.setValue(true); // cloud consent
    await checkboxes[1]!.setValue(true); // company opt-in (comp_a)
    await ocrPanel.findAll("button").find((b) => b.text() === "保存 OCR 配置")!.trigger("click");
    await flushPromises();
    const ocrSave = requests.find((req) => req.url === "/api/v1/ocr/settings" && req.method === "PUT");
    expect(ocrSave?.body).toMatchObject({
      provider_mode: "paddle_api",
      access_token: "secret-demo-token",
      cloud_consent_acknowledged: true,
      enabled_companies: ["comp_a"],
    });

    await ocrPanel.get('input[placeholder="留空则跟随当前活动发票目录"]').setValue("/合成/OCR目录");
    await ocrPanel.findAll("button").find((b) => b.text() === "保存目录")!.trigger("click");
    await flushPromises();
    expect(
      requests.some(
        (req) => req.url === "/api/v1/preferences" && req.method === "PUT" && JSON.stringify(req.body) === JSON.stringify({ ocr_candidate_dir: "/合成/OCR目录" }),
      ),
    ).toBe(true);

    // 2) Server sources & offline cache settings (two-step preview CAS + tasks + binding status).
    await wrapper.get("#ws-settings-tab-sources").trigger("click");
    const sourcesPanel = wrapper.get("#ws-settings-panel-sources");
    expect(sourcesPanel.text()).toContain("办公室共享盘");
    expect(sourcesPanel.text()).toContain("目录轻量核对");
    expect(sourcesPanel.text()).toContain("目录：只读已接");
    await sourcesPanel.findAll("button").find((b) => b.text() === "1 GiB")!.trigger("click");
    await sourcesPanel.get("select").setValue("comp_a");
    await sourcesPanel.findAll("button").find((b) => b.text() === "保存来源设置")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/sources/src_1/settings/preview" && req.method === "POST")).toBe(true);
    const patchCall = requests.find((req) => req.url === "/api/v1/sources/src_1" && req.method === "PATCH");
    expect(patchCall?.body).toMatchObject({
      cache_budget: 1024 * 1024 ** 2,
      confirm: true,
      preview_hash: "plan_src_1",
      binding: { company_id: "comp_a", role: "cost_invoice_dir" },
    });

    await sourcesPanel.findAll("button").find((b) => b.text() === "校验全部内容")!.trigger("click");
    await flushPromises();
    const verifyCall = requests.find((req) => req.url === "/api/v1/sources/src_1/tasks" && req.method === "POST");
    expect(verifyCall?.body).toEqual({ kind: "summary", verify: true });

    await sourcesPanel.findAll("button").find((b) => b.text() === "强制完整重建")!.trigger("click");
    await flushPromises();
    const fullCall = requests.filter((req) => req.url === "/api/v1/sources/src_1/tasks" && req.method === "POST").at(-1);
    expect(fullCall?.body).toEqual({ kind: "summary", full: true });

    await sourcesPanel.findAll("button").find((b) => b.text() === "清空离线缓存")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/sources/src_1/cache" && req.method === "DELETE")).toBe(true);

    await sourcesPanel.findAll("button").find((b) => b.text() === "移除来源")!.trigger("click");
    await flushPromises();
    await sourcesPanel.findAll("button").find((b) => b.text() === "确认移除")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url.startsWith("/api/v1/sources/src_1?") && req.method === "DELETE")).toBe(true);

    // 3) Workspace local UI preferences: sticky horizontal scrollbars, hidden invoice columns, sidebar layout.
    workspace.sidebarWidth = 360;
    workspace.pins = ["company:comp_a"];
    workspace.hiddenInvoiceColumns = { cost_invoice_dir: ["buyer", "format"] };
    await wrapper.get("#ws-settings-tab-preferences").trigger("click");
    await flushPromises();
    const prefPanel = wrapper.get("#ws-settings-panel-preferences");
    expect(prefPanel.text()).toContain("成本发票");
    expect(prefPanel.text()).toContain("购买方、格式");

    await prefPanel.findAll("button").find((b) => b.text() === "关闭")!.trigger("click");
    expect(workspace.stickyHScroll).toBe(false);
    await prefPanel.findAll("button").find((b) => b.text() === "恢复全部隐藏列")!.trigger("click");
    expect(Object.keys(workspace.hiddenInvoiceColumns)).toHaveLength(0);
    await prefPanel.findAll("button").find((b) => b.text() === "恢复默认侧栏布局")!.trigger("click");
    expect(workspace.sidebarWidth).toBe(SIDEBAR_DEFAULT);
    expect(workspace.pins).toHaveLength(0);

    // 4) Companies configuration overview jumps cleanly without cross-company mutation.
    await wrapper.get("#ws-settings-tab-companies").trigger("click");
    await flushPromises();
    const companiesPanel = wrapper.get("#ws-settings-panel-companies");
    expect(companiesPanel.text()).toContain("示例商贸公司");
    expect(useCompaniesStore().companies).toHaveLength(1);
    await companiesPanel.findAll("button").find((b) => b.text() === "公司档案与目录")!.trigger("click");
    expect(workspace.consumeCompanySection("comp_a")).toBe("settings");
    expect(wrapper.emitted("navigate")?.some((args) => args[0] === "/")).toBe(true);

    await companiesPanel.findAll("button").find((b) => b.text() === "成本 V2 规则")!.trigger("click");
    expect(useCompaniesStore().selectedId).toBe("comp_a");
    expect(wrapper.emitted("navigate")?.some((args) => args[0] === "/costs")).toBe(true);
  });

  it("manages SFTP write-only credentials, handles 503 store unavailability, and locks unknown PATCH writes without <code> leakage", async () => {
    const sftpSource = {
      id: "src_sftp",
      name: "远端SFTP资料库",
      protocol: "sftp" as const,
      root: "/invoices",
      host: "files.example.test",
      port: 22,
      username: "reader",
      revision: 3,
      connection: "auth_required",
      sync: "idle",
      error: "",
      error_code: "auth_required",
      task_id: "",
      auth_mode: "ssh_agent" as "ssh_agent" | "credential_password" | "credential_key",
      has_credential: false,
      fingerprints: [],
      generation: "g1",
      snapshot: "unknown",
      last_complete_at: "2026-12-01 09:00",
      last_verified_at: "2026-12-01 09:10",
      coverage: "full",
      entry_count: 10,
      cached_count: 2,
      cache_budget: 512 * 1024 ** 2,
      cache_usage: { objects: 2, bytes: 1024 * 1024, files: 2 },
      summarized_scopes: [],
      binding: null,
      modules: { company_directories: false },
    };
    let failNextCredentialUnavailable = false;
    let failNextPatchUnknown = true;

    const { wrapper, requests } = await mountSettings("#sources", (req) => {
      if (req.url === "/api/v1/sources" && req.method === "GET") {
        return new Response(
          JSON.stringify({
            ok: true,
            capabilities: {
              mounted: true,
              sftp_agent: true,
              private_key: true,
              password: true,
              remote_write: false,
              change_cursor: true,
            },
            sources: [sftpSource],
          }),
        );
      }
      if (req.url === "/api/v1/sources/src_sftp" && req.method === "GET") {
        return new Response(JSON.stringify({ ok: true, source: { ...sftpSource } }));
      }
      if (req.url === "/api/v1/sources/src_sftp/credential" && req.method === "PUT") {
        if (failNextCredentialUnavailable) {
          failNextCredentialUnavailable = false;
          return new Response(
            JSON.stringify({ detail: { code: "credential_store_unavailable", message: "当前未检测到系统凭据库" } }),
            { status: 503 },
          );
        }
        const payload = req.body as { auth_mode: "ssh_agent" | "credential_password" | "credential_key" };
        sftpSource.auth_mode = payload.auth_mode;
        sftpSource.has_credential = payload.auth_mode !== "ssh_agent";
        sftpSource.connection = "online";
        sftpSource.error_code = "";
        sftpSource.revision += 1;
        return new Response(JSON.stringify({ ok: true, source: { ...sftpSource } }));
      }
      if (req.url.startsWith("/api/v1/sources/src_sftp/credential?") && req.method === "DELETE") {
        sftpSource.has_credential = false;
        sftpSource.connection = "auth_required";
        sftpSource.revision += 1;
        return new Response(JSON.stringify({ ok: true, source: { ...sftpSource } }));
      }
      if (req.url === "/api/v1/sources/src_sftp/settings/preview" && req.method === "POST") {
        return new Response(JSON.stringify({ ok: true, preview_hash: "plan_sftp" }));
      }
      if (req.url === "/api/v1/sources/src_sftp" && req.method === "PATCH" && failNextPatchUnknown) {
        failNextPatchUnknown = false;
        return new Response(JSON.stringify({ detail: "写入超时" }), { status: 500 });
      }
      return undefined;
    });

    const panel = wrapper.get("#ws-settings-panel-sources");
    expect(panel.text()).toContain("可靠变更游标");
    expect(panel.text()).toContain("需要配置或重新保存 SFTP 认证凭据");

    // 1) Save password credential -> input wiped from DOM immediately & sent cleanly.
    await panel.findAll("button").find((b) => b.text() === "系统凭据 · 密码")!.trigger("click");
    const pwInput = panel.get('input[type="password"]');
    await pwInput.setValue("demo-sftp-pass");
    await panel.findAll("button").find((b) => b.text() === "保存系统凭据")!.trigger("click");
    await flushPromises();
    expect((pwInput.element as HTMLInputElement).value).toBe("");
    const credPut = requests.find((req) => req.url === "/api/v1/sources/src_sftp/credential" && req.method === "PUT");
    expect(credPut?.body).toEqual({
      revision: 3,
      auth_mode: "credential_password",
      secret: "demo-sftp-pass",
    });

    // 2) Revoke stored credential via DELETE.
    await panel.findAll("button").find((b) => b.text() === "撤销已存凭据")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/sources/src_sftp/credential?revision=4" && req.method === "DELETE")).toBe(true);

    // 3) 503 credential_store_unavailable surfaces desktop Keychain/Credential Manager notice cleanly.
    failNextCredentialUnavailable = true;
    await panel.findAll("button").find((b) => b.text() === "系统凭据 · 密码")!.trigger("click");
    await panel.get('input[type="password"]').setValue("another-secret");
    await panel.findAll("button").find((b) => b.text() === "保存系统凭据")!.trigger("click");
    await flushPromises();
    expect(panel.text()).toContain("未检测到桌面宿主系统凭据库");

    // 4) Switch back to ssh_agent omits secret field.
    await panel.findAll("button").find((b) => b.text() === "SSH Agent")!.trigger("click");
    sftpSource.auth_mode = "credential_password";
    await flushPromises();
    await panel.findAll("button").find((b) => b.text() === "系统凭据 · 密码")!.trigger("click");
    await panel.findAll("button").find((b) => b.text() === "SSH Agent")!.trigger("click");
    await panel.findAll("button").find((b) => b.text() === "切回 SSH Agent")!.trigger("click");
    await flushPromises();
    const agentPut = requests.filter((req) => req.url === "/api/v1/sources/src_sftp/credential" && req.method === "PUT").at(-1);
    expect(agentPut?.body).toMatchObject({ auth_mode: "ssh_agent" });
    expect((agentPut?.body as Record<string, unknown>).secret).toBeUndefined();

    // 5) Unknown 5xx PATCH triggers read-only GET recheck without replaying PATCH.
    await panel.findAll("button").find((b) => b.text() === "1 GiB")!.trigger("click");
    await panel.findAll("button").find((b) => b.text() === "保存来源设置")!.trigger("click");
    await flushPromises();
    expect(requests.filter((req) => req.url === "/api/v1/sources/src_sftp" && req.method === "PATCH")).toHaveLength(1);
    expect(requests.some((req) => req.url === "/api/v1/sources/src_sftp" && req.method === "GET")).toBe(true);

    // De-noise guard remains unbroken.
    expect(wrapper.findAll("code")).toHaveLength(0);
    for (const dl of wrapper.findAll("dl.settings-kv")) {
      expect(dl.element.closest("details")).not.toBeNull();
    }
  });

  it("hides unsupported knowledge stations without overwriting the original calendar preference", async () => {
    const status = makeFixtures().taxKbStatus;
    status.settings.default_region_code = "510000";
    const { wrapper, requests } = await mountSettings("#tax-kb", req =>
      req.url === "/api/v1/tax-kb/status" ? Response.json(status) : undefined);
    const panel = wrapper.get("#ws-settings-panel-tax-kb");
    const select = panel.get("select");
    expect(select.findAll("option:not([disabled])")).toHaveLength(15);
    expect(select.text()).not.toContain("四川");
    expect(panel.text()).toContain("原默认地区四川省");
    await panel.findAll("button").find(b => b.text() === "128 MiB")!.trigger("click");
    await panel.findAll("button").find(b => b.text() === "保存知识库设置")!.trigger("click");
    await flushPromises();
    expect(requests.find(req => req.url === "/api/v1/tax-kb/cache/settings" && req.method === "PUT")?.body)
      .toMatchObject({ default_region_code: "510000", cache_budget_mib: 128 });
    wrapper.unmount();
  });

  it("manages tax-kb cache settings, 409 CAS reload, clear/seed import, and probe without <code> leakage", async () => {
    let return409Once = false;
    const { wrapper, requests, fixtures } = await mountSettings("#tax-kb", (req) => {
      if (req.url === "/api/v1/tax-kb/cache/settings" && req.method === "PUT" && return409Once) {
        return409Once = false;
        return new Response(
          JSON.stringify({ detail: { code: "TAX_KB_REVISION_CONFLICT", message: "设置已被其他窗口修改，请刷新后重试。", revision: 2 } }),
          { status: 409 },
        );
      }
      return undefined;
    });

    const panel = wrapper.get("#ws-settings-panel-tax-kb");
    expect(panel.text()).toContain("国家税务总局");
    expect(panel.text()).toContain("综合联网检索暂不可用");

    // 1) Toggle offline + budget preset + save CAS.
    await panel.findAll("button").find((b) => b.text() === "本地缓存")!.trigger("click");
    await panel.findAll("button").find((b) => b.text() === "128 MiB")!.trigger("click");
    await panel.findAll("button").find((b) => b.text() === "保存知识库设置")!.trigger("click");
    await flushPromises();
    const putCall = requests.find((req) => req.url === "/api/v1/tax-kb/cache/settings" && req.method === "PUT");
    expect(putCall?.body).toMatchObject({ revision: 1, cache_budget_mib: 128, online_enabled: false });

    // 2) 409 conflict triggers status reload cleanly.
    return409Once = true;
    await panel.findAll("button").find((b) => b.text() === "256 MiB")!.trigger("click");
    await panel.findAll("button").find((b) => b.text() === "保存知识库设置")!.trigger("click");
    await flushPromises();
    expect(panel.get('[role="alert"]').text()).toContain("已被其他窗口修改");

    // 3) Clear unpinned & modal-confirmed clear all.
    await panel.findAll("button").find((b) => b.text() === "清理未钉选缓存")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/tax-kb/cache/clear" && (req.body as { keep_pinned?: boolean }).keep_pinned === true)).toBe(true);

    await panel.findAll("button").find((b) => b.text() === "清空全部缓存…")!.trigger("click");
    await flushPromises();
    await panel.findAll("button").find((b) => b.text() === "确认清空全部")!.trigger("click");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/tax-kb/cache/clear" && (req.body as { keep_pinned?: boolean }).keep_pinned === false)).toBe(true);

    // 4) Seed JSON import + source probe + open reader jump.
    const fileInput = panel.get('input[type="file"]');
    const seedFile = {
      name: "seed.json",
      text: async () => JSON.stringify({ schema: "invoicehub.tax_kb.seed/1", sha256: "abc", documents: [] }),
    };
    Object.defineProperty(fileInput.element, "files", { value: [seedFile], configurable: true });
    await fileInput.trigger("change");
    await flushPromises();
    expect(requests.some((req) => req.url === "/api/v1/tax-kb/seed/import" && req.method === "POST")).toBe(true);

    const probe = () => panel.findAll("button").find((b) => b.text() === "探测官方源状态")!;
    expect(probe().attributes("disabled")).toBeDefined();
    expect(requests.some((req) => req.url.includes("probe=true"))).toBe(false);
    await panel.findAll("button").find((b) => b.text() === "联网查询")!.trigger("click");
    await panel.findAll("button").find((b) => b.text() === "保存知识库设置")!.trigger("click");
    await flushPromises();
    await panel.get("select").setValue("440300");
    await flushPromises();
    expect(panel.text()).toContain("深圳电子税务局");
    expect(requests.some((req) => req.url.includes("probe=true"))).toBe(false);
    await probe().trigger("click");
    expect(requests.some((req) => req.url.endsWith("probe=true&region_code=440300"))).toBe(true);
    await flushPromises();
    expect(fixtures.taxKbStatus.sources[0]!.status).toBe("online");

    await panel.findAll("button").find((b) => b.text() === "打开知识库阅读器")!.trigger("click");
    expect(wrapper.emitted("navigate")?.some((args) => args[0] === "/tax-kb")).toBe(true);

    // Zero <code> and zero exposed <dl class="settings-kv"> across the entire Settings panel.
    expect(wrapper.findAll("code")).toHaveLength(0);
    for (const dl of wrapper.findAll("dl.settings-kv")) {
      expect(dl.element.closest("details")).not.toBeNull();
    }
  });

  it("shows in-app install button only when can_auto_install is true and maps 503 to fallback notice", async () => {
    const { wrapper } = await mountSettings("#about", (req) => {
      if (req.url === "/api/v1/update/check") {
        return new Response(JSON.stringify({
          ok: true,
          update: {
            status: "available",
            latest_version: "1.2.0",
            published_at: "2026-12-01T00:00:00Z",
            release_notes_url: "https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.2.0",
            can_direct_download: true,
            can_auto_install: true,
            artifact: {
              url: "https://github.com/FallenStudio/InvoiceHub/releases/download/v1.2.0/InvoiceHub-v1.2.0-macos-arm64.dmg",
              size_bytes: 2 * 1024 * 1024,
              sha256: "abc123",
            },
            message: "发现新版本 v1.2.0。",
          },
        }));
      }
      if (req.url === "/api/v1/update/install") {
        return new Response(JSON.stringify({ detail: "Update installation unavailable" }), { status: 503 });
      }
      return undefined;
    });

    const aboutPanel = wrapper.get("#ws-settings-panel-about");
    await aboutPanel.findAll("button").find((b) => b.text() === "检查更新")!.trigger("click");
    await flushPromises();

    const installBtn = aboutPanel.findAll("button").find((b) => b.text() === "安装更新");
    expect(installBtn).toBeDefined();
    await installBtn!.trigger("click");
    await flushPromises();
    expect(aboutPanel.text()).toContain("当前窗口未启用自动安装更新");
  });
});
