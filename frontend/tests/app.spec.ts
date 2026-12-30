import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import App from "../src/App.vue";
import { createAppRouter } from "../src/router";
import { useNotificationsStore } from "../src/stores/notifications";
import { useSystemStore } from "../src/stores/system";
import { CONTENT_MIN, SIDEBAR_MAX, SIDEBAR_MIN, clampSidebar } from "../src/stores/workspace";

const HEALTH = { ok: true, product_version: "0.3.0-alpha.2", platform: "macos", background_status: "ready", watch_dir: "/tmp/合成目录", target_id: "t1" };
const SETTINGS = { ok: true, watch_dir: "/tmp/合成目录", active_target_id: "t1" };
const SUBDIRS = [
  { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/合成/甲/成本发票", status: "present" },
  { key: "issued_invoice_dir", label: "开具发票", relative_path: "开具发票", path: "/合成/甲/开具发票", status: "present" },
  { key: "payroll_social_dir", label: "工资社保", relative_path: "工资社保", path: "/合成/甲/工资社保", status: "present" },
];
const COMPANY = {
  id: "co_1", name: "甲公司", root_dir: "/合成/甲", root_path: "/合成/甲", root_status: "present", subdirs: SUBDIRS,
  missing_subdir_count: 0, taxpayer_periods: [], current_taxpayer_type: "general", current_taxpayer_label: "一般纳税人",
  monitored: true, monitored_subdir_key: "cost_invoice_dir",
};
const OTHER = { ...COMPANY, id: "co_2", name: "乙公司有一个很长很长的名字", monitored: false, monitored_subdir_key: null };
const directories = (company: { monitored: boolean }) => SUBDIRS.map((item) => ({
  ...item, target_id: `t-${item.key}`, active: company.monitored && item.key === "cost_invoice_dir", read_only: item.key !== "cost_invoice_dir",
  projection: { summary_exists: false, summary_updated_at: "", cost_detail_exists: false, cost_detail_updated_at: "" },
  freshness: { state: "never_built", message: "" },
}));

let calls: string[] = [];
const family = (counterpart: string, total: string) => ({ number: "1".repeat(20), invoice_date: "2026-06-01", seller: "丙丁", buyer: "甲公司", counterpart, total, amount_issue: "", formats: ["PDF"], source_files: ["a.pdf"] });
const SAME_NUMBER_RESULT = {
  ok: true, relation: "same_number", state: "ok", message: "", basis_label: "只按发票号码检查。",
  sides: { a: { company_id: "co_1", company_name: "甲公司", key: "cost_invoice_dir", label: "甲公司 · 成本发票", source: { status: "present" } },
    b: { company_id: "co_2", company_name: "乙公司", key: "issued_invoice_dir", label: "乙公司 · 开具发票", source: { status: "present" } } },
  matches: [{ number: "1".repeat(20), kind: "duplicate", amount_differs: true, party_differs: false, a: family("丙丁", "1130.00"), b: family("甲公司", "1000.00"),
    record_ids: { a: ["number:1"], b: ["number:1"] }, steps: ["两边价税合计不同：1130.00 ≠ 1000.00"] }],
  counts: { a_invoices: 2, b_invoices: 1, a_unnumbered: 0, b_unnumbered: 0, matched: 1, duplicate: 1, pair: 0, amount_differs: 1 },
  records: { a: [{ id: "number:1", invoice_number: "1".repeat(20), invoice_date: "2026-06-01", counterpart: "丙丁", amount: "1130.00", source_file: "a.pdf" },
    { id: "number:2", invoice_number: "2".repeat(20), invoice_date: "2026-06-02", counterpart: "戊己", amount: "50.00", source_file: "b.pdf" }],
  b: [{ id: "number:1", invoice_number: "1".repeat(20), invoice_date: "2026-06-01", counterpart: "甲公司", amount: "1000.00", source_file: "s.pdf" }] },
  checks: [{ code: "a_families", ok: true, message: "ok" }], checks_ok: true, warnings: [],
};

function stubBackend({ fail = false, companies = [COMPANY, OTHER] } = {}) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      calls.push(url);
      if (fail) return new Response(JSON.stringify({ detail: "服务暂不可用" }), { status: 503 });
      let body: unknown = SETTINGS;
      if (url.endsWith("/health")) body = HEALTH;
      else if (url === "/api/v1/companies") body = { ok: true, revision: 1, companies, monitored_company_id: companies.length ? "co_1" : null, target_id: "t1", watch_dir: "" };
      else if (url.includes("/directories") && !url.includes("/invoices")) body = { ok: true, revision: 1, company: COMPANY, directories: directories(url.includes("co_2") ? OTHER : COMPANY) };
      else if (url.includes("/invoices")) body = { ok: true, count: 0, page: 1, page_size: 50, read_only: true, directory: directories(COMPANY)[1], items: [] };
      else if (url.includes("/projects")) body = { ok: true, basis_label: "", assignments_revision: 0, projects: [{ project: "滨江一期", unassigned: false, input: {}, output: {}, face_difference_pretax: "0.00", periods: [] }], project_names: [], unassigned_invoices: [], manual_invoices: [], warnings: [], checks: [], checks_ok: true };
      else if (url.includes("/costs/")) body = { ok: true, complete: true, remote: false, pricing_date: new URL(url, "http://localhost").searchParams.get("pricing_date") || "", company_id: "co_1", warnings: [], sources: {}, items: [], total: 0, unacknowledged_alerts: [] };
      else if (url.includes("/same-number")) body = SAME_NUMBER_RESULT;
      else if (url.includes("/compare")) body = { ok: true, relation: "inventory", state: "no_details", message: "两个目录都还没有成本明细。", warnings: [], checks: [], checks_ok: true };
      else if (url === "/api/v1/invoice-tags") body = { ok: true, revision: 1, tags: [] };
      else if (url === "/api/v1/ocr/settings") body = { ok: true, provider_mode: "disabled", endpoint_url: "", token_configured: false, cloud_consent_acknowledged: false, enabled_companies: [] };
      else if (url === "/api/v1/ocr/service-status") body = { ok: true, running: false, status: "disabled", message: "未启用" };
      else if (url === "/api/v1/ocr/list-files") body = { ok: true, items: [] };
      else if (url === "/api/v1/preferences") body = { ok: true, preferences: { ocr_candidate_dir: "", document_export_existing_strategy: "prompt" } };
      else if (url.startsWith("/api/v1/documents/state")) body = { ok: true, watch_dir: "/tmp/合成目录", target_id: "t1", inbound_invoices: [], outbound_invoices: [], recent_outbound_invoice_dirs: [], defaults: { inbound: {}, outbound: {} }, index: { state: "ready", total: 0 } };
      else if (url.startsWith("/api/v1/consistency-report")) body = { ok: true, stats: { total_groups: 0, consistent_groups: 0, inconsistent_groups: 0 }, groups: [] };
      return new Response(JSON.stringify(body), { status: 200 });
    }),
  );
}

async function mountApp(path = "/", attach = true) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const router = createAppRouter(createMemoryHistory());
  await router.push(path);
  const wrapper = mount(App, { global: { plugins: [pinia, router] }, ...(attach ? { attachTo: document.body } : {}) });
  await flushPromises();
  return { wrapper, router };
}

const tabTitles = (wrapper: Awaited<ReturnType<typeof mountApp>>["wrapper"]) => wrapper.findAll(".ws-tab__title").map((item) => item.text());
const sidebarButton = (wrapper: Awaited<ReturnType<typeof mountApp>>["wrapper"], label: string) =>
  wrapper.findAll(".ws-sidebar .ws-node").find((item) => item.attributes("aria-label")?.startsWith(label))!;
async function chooseCompany(wrapper: Awaited<ReturnType<typeof mountApp>>["wrapper"], name = "甲公司") {
  const wallBtn = wrapper.findAll(".company-wall button").find((item) => item.text().includes(name));
  if (wallBtn) {
    await wallBtn.trigger("click");
    await flushPromises();
    return;
  }
  const favBtn = wrapper.findAll(".favorites .ws-node").find((item) => item.attributes("aria-label")?.startsWith(name));
  if (favBtn) {
    await favBtn.trigger("click");
    await flushPromises();
  }
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
  localStorage.clear();
  sessionStorage.clear();
});

describe("workspace shell", () => {
  it("shows the redesigned start workbench (tasks + filing calendar) and inline onboarding strip when no company is registered", async () => {
    stubBackend({ companies: [] });
    const { wrapper, router } = await mountApp();
    const start = wrapper.get('[aria-label="起始页"]');
    expect(start.find('[aria-label="周期任务清单"]').exists()).toBe(true);
    expect(start.find('[aria-label="月度办税日历"]').exists()).toBe(true);
    expect(start.text()).toContain("尚未登记公司资料夹");
    expect(start.text()).toContain("0.3.0-alpha.2");
    expect(wrapper.text()).toContain("/tmp/合成目录");
    expect(wrapper.find(".ws-tab").exists()).toBe(false);
    // Global OCR configuration must stay directly accessible even before registering any company (native Vue).
    await router.push("/ocr");
    await flushPromises();
    const ocrSection = wrapper.get('[aria-label="OCR工作区"]');
    expect(ocrSection.find("iframe").exists()).toBe(false);
    expect(ocrSection.text()).toContain("全局 PaddleOCR 服务配置");
    expect(ocrSection.text()).toContain("单文件识别");
  });

  it("sends earlier module paths to the home module", async () => {
    stubBackend();
    const { router } = await mountApp("/companies");
    expect(router.currentRoute.value.name).toBe("home");
  });

  it("opens all 5 business pillars, temporary rail entry, sidebar shortcuts and global tools menu", async () => {
    stubBackend();
    const { wrapper } = await mountApp();
    const hrefs = wrapper.findAll(".rail a").map((item) => item.attributes("href"));
    expect(hrefs).toEqual(["/", "/temporary", "/data", "/business", "/bookkeeping", "/review", "/settings"]);
    const sidebarText = wrapper.get(".ws-sidebar").text();
    expect(sidebarText).toContain("全局搜索发票");
    expect(sidebarText).toContain("服务器链接（试验版）");
    expect(sidebarText).toContain("税务知识库 · 办税日历");
    await wrapper.findAll(".rail button").find((item) => item.text().includes("工具"))!.trigger("click");
    await flushPromises();
    const toolsText = document.body.querySelector(".rail-tools-menu")?.textContent ?? "";
    expect(toolsText).toContain("单文件 OCR");
    expect(toolsText).toContain("电税只读核对");
    expect(toolsText).toContain("Agent 与 MCP");
    expect(toolsText).not.toContain("临时识别");
    expect(toolsText).not.toContain("全局搜索发票");
    wrapper.unmount();
  });

  it.each(["/companies", "/directory", "/unknown/path"])("preserves skin recovery through %s and every module link", async (path) => {
    stubBackend();
    const { wrapper, router } = await mountApp(`${path}?no_skin=YES`);
    expect(router.currentRoute.value.query.no_skin).toBe("YES");
    expect(wrapper.get(".appearance-toggle").attributes("disabled")).toBeDefined();
    for (const link of wrapper.findAll(".rail a")) expect(link.attributes("href")).toContain("no_skin=1");
    wrapper.unmount();
  });

  it("keeps an unsaved company form and cached tabs when changing appearance", async () => {
    stubBackend();
    const append = document.head.appendChild.bind(document.head);
    vi.spyOn(document.head, "appendChild").mockImplementation(<T extends Node>(node: T): T => {
      if (node instanceof HTMLLinkElement) node.removeAttribute("rel");
      return append(node);
    });
    const previousFetch = fetch;
    const dark = { id: "website-dark", stylesheet_url: "/api/v1/skins/website-dark/files/skin.css?v=test" };
    vi.stubGlobal("fetch", vi.fn(async (url: string, options?: RequestInit) => {
      if (url.startsWith("/api/v1/skins")) return new Response(JSON.stringify({ ok: true, skins: [dark], enabled_skin_id: options?.method === "POST" ? dark.id : null, active_skin: options?.method === "POST" ? dark : null }));
      return previousFetch(url, options);
    }));
    const { wrapper } = await mountApp();
    await chooseCompany(wrapper, "甲公司");
    await wrapper.get(".company-settings-action").trigger("click");
    const input = wrapper.get('[aria-label="公司设置"] input');
    await input.setValue("尚未保存的合成名称");
    const element = input.element;
    const count = calls.length;
    await wrapper.get(".appearance-toggle").trigger("click");
    await flushPromises();
    document.querySelector('link[data-workspace-appearance="pending"]')!.dispatchEvent(new Event("load"));
    await flushPromises();
    expect(wrapper.get('[aria-label="公司设置"] input').element).toBe(element);
    expect((element as HTMLInputElement).value).toBe("尚未保存的合成名称");
    expect(tabTitles(wrapper)).toEqual(["甲公司"]);
    expect(calls).toHaveLength(count);
    wrapper.unmount();
    document.getElementById("activeSkinStylesheet")?.remove();
    delete document.documentElement.dataset.activeSkin;
    document.body.classList.remove("skin-website-dark");
    delete document.body.dataset.skinClass;
    delete document.body.dataset.activeSkin;
  });

  it("keeps the last good snapshot when a refresh fails", async () => {
    stubBackend({ companies: [] });
    const { wrapper } = await mountApp();
    stubBackend({ fail: true });
    await useSystemStore().refresh();
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toBe("服务暂不可用");
    expect(wrapper.text()).toContain("0.3.0-alpha.2");
  });

  it("caches home and each module, hands off a new batch, and refreshes only the active view", async () => {
    stubBackend();
    sessionStorage.setItem(
      "invoicehub.inbound-selection",
      JSON.stringify({ version: 1, created_at: Date.now(), target_id: "t1", items: [{ invoice_key: "0", source_path: "/合成/甲/成本发票/a.pdf" }] }),
    );
    const { wrapper, router } = await mountApp("/", false);
    await chooseCompany(wrapper, "甲公司");
    await wrapper.get(".company-settings-action").trigger("click");
    const input = wrapper.get('[aria-label="公司设置"] input'); await input.setValue("未保存公司草稿");
    await router.push("/costs"); await flushPromises(); const cost = wrapper.get('[aria-label="甲公司 成本分析"]').element;
    expect((wrapper.get(".ws-home").element as HTMLElement).style.display).toBe("none");
    expect(wrapper.find('iframe[title="成本分析"]').exists()).toBe(false);
    await router.push("/ocr"); await flushPromises();
    expect(wrapper.find('iframe[title="OCR"]').exists()).toBe(false);
    expect(wrapper.get('[aria-label="OCR工作区"]').text()).toContain("单文件识别");
    expect(wrapper.get('[aria-label="甲公司 成本分析"]').element).toBe(cost);
    await wrapper.get(".rail .brand").trigger("dblclick"); await flushPromises();
    expect(wrapper.get('[aria-label="甲公司 成本分析"]').element).toBe(cost);
    window.dispatchEvent(new CustomEvent("workspace:navigate", { detail: { path: "/documents?batch=inbound&batch_token=synthetic", refresh: true } }));
    await flushPromises(); expect(router.currentRoute.value.name).toBe("documents");
    expect(wrapper.find('iframe[title="单据"]').exists()).toBe(false);
    expect(wrapper.get('[aria-label="入库单与出库单工作区"]').text()).toContain("批量开具入库单");
    await router.push("/"); await flushPromises();
    expect(wrapper.get('[aria-label="公司设置"] input').element).toBe(input.element);
    expect((input.element as HTMLInputElement).value).toBe("未保存公司草稿");
    expect(wrapper.get(".ws-status").text()).toContain("当前监控目录");
    expect(wrapper.get(".ws-status").text()).not.toContain("实时监控中"); wrapper.unmount();
  });
});

describe("workspace home", () => {
  it("opens sidebar nodes as tabs once, keeps them mounted and returns to the start page after the last close", async () => {
    stubBackend();
    const { wrapper } = await mountApp();
    // Multi-company first visit asks the user to choose explicitly rather than guessing.
    expect(wrapper.find(".company-wall").exists()).toBe(true);
    await chooseCompany(wrapper, "甲公司");
    expect(tabTitles(wrapper)).toEqual(["甲公司"]);
    await wrapper.get('.ws-toggle[aria-label="展开 甲公司"]').trigger("click");
    await flushPromises();
    await sidebarButton(wrapper, "开具发票").trigger("click");
    await flushPromises();
    await sidebarButton(wrapper, "开具发票").trigger("click"); // same node: no second tab
    await flushPromises();
    expect(tabTitles(wrapper)).toEqual(["甲公司", "甲公司 · 开具发票"]);
    expect(wrapper.text()).toContain("只读 · 上次汇总");
    // The company tab is hidden, not destroyed: its directory table is still in the DOM.
    const panels = wrapper.findAll('[role="tabpanel"][id^="ws-panel-"]');
    expect(panels).toHaveLength(2);
    expect((panels[0]!.element as HTMLElement).style.display).toBe("none");
    for (const close of wrapper.findAll(".ws-tab__close")) await close.trigger("click");
    await flushPromises();
    expect(wrapper.find('[aria-label="起始页"]').exists()).toBe(true);
    // The start page stays empty after a list reload instead of reopening the monitored company.
    await wrapper.get(".ws-brand").trigger("click");
    await wrapper.findAll(".ws-menu--head button")[0]!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".ws-tab").exists()).toBe(false);
  });

  it("loads sidebar projects only when expanded, and slim overview avoids eager project fetch", async () => {
    stubBackend();
    const { wrapper } = await mountApp();
    await chooseCompany(wrapper, "甲公司");
    expect(calls.some((url) => url.includes("/projects?granularity=year"))).toBe(false);
    expect(calls.some((url) => url.includes("/projects?granularity=month"))).toBe(false);
    await wrapper.get('.ws-toggle[aria-label="展开 甲公司"]').trigger("click");
    await flushPromises();
    expect(calls.some((url) => url.includes("/projects?granularity=year"))).toBe(true);
    await sidebarButton(wrapper, "项目 滨江一期").trigger("click");
    await flushPromises();
    expect(tabTitles(wrapper)).toContain("甲公司 · 滨江一期");
  });

  it("pins a node from the keyboard menu and remembers it", async () => {
    stubBackend();
    const { wrapper } = await mountApp();
    await chooseCompany(wrapper, "甲公司");
    const node = sidebarButton(wrapper, "乙公司");
    await node.trigger("keydown", { key: "F10", shiftKey: true });
    const menu = wrapper.get('.ws-sidebar [role="menu"]');
    expect(document.activeElement?.textContent).toBe("在标签中打开");
    await menu.findAll("button").find((item) => item.text() === "置顶")!.trigger("click");
    await flushPromises();
    expect(wrapper.find('.ws-sidebar [role="menu"]').exists()).toBe(false);
    expect(wrapper.findAll(".ws-section").map((item) => item.text())).toContain("置顶");
    expect(JSON.parse(localStorage.getItem("invoicehub.workspace.v1")!).pins).toEqual(["company:co_2"]);
  });

  it("compares two folders of one company and refuses unrelated pairs", async () => {
    stubBackend();
    const { wrapper, router } = await mountApp();
    await chooseCompany(wrapper, "甲公司");
    await wrapper.get('.ws-toggle[aria-label="展开 甲公司"]').trigger("click");
    await flushPromises();
    const rows = wrapper.findAll(".ws-children .ws-node");
    const cost = rows.find((item) => item.attributes("aria-label") === "成本发票（当前监控目录）")!;
    await cost.trigger("contextmenu");
    await wrapper.findAll('.ws-sidebar [role="menu"] button').find((item) => item.text() === "选择以进行比较")!.trigger("click");
    expect(wrapper.get(".ws-compare-hint").text()).toContain("成本发票");
    // Payroll has no reconciliation relation with cost invoices; another company's folder is never linked.
    const payroll = rows.find((item) => item.attributes("aria-label") === "工资社保")!;
    await payroll.trigger("contextmenu");
    let compare = wrapper.findAll('.ws-sidebar [role="menu"] button').find((item) => item.text() === "与已选项进行比较")!;
    expect(compare.attributes("disabled")).toBeDefined();
    expect(wrapper.get(".ws-menu__note").text()).toBe("这两类资料不能直接配对核对");
    await wrapper.get('.ws-sidebar [role="menu"]').trigger("keydown", { key: "Escape" });
    // Switching to another company keeps compareBase so invoice folders only get same-number check while others refuse.
    await chooseCompany(wrapper, "乙公司");
    await wrapper.get('.ws-toggle[aria-label^="展开 乙公司"]').trigger("click");
    await flushPromises();
    const otherIssued = wrapper.findAll(".ws-children .ws-node").find((item) => item.attributes("aria-label") === "开具发票")!;
    await otherIssued.trigger("contextmenu");
    compare = wrapper.findAll('.ws-sidebar [role="menu"] button').find((item) => item.text() === "与已选项进行比较")!;
    expect(compare.attributes("disabled")).toBeUndefined();
    expect(compare.attributes("data-tooltip")).toBe("检查两个目录是否有相同发票号");
    await wrapper.get('.ws-sidebar [role="menu"]').trigger("keydown", { key: "Escape" });
    const otherPayroll = wrapper.findAll(".ws-children .ws-node").find((item) => item.attributes("aria-label") === "工资社保")!;
    await otherPayroll.trigger("contextmenu");
    expect(wrapper.get(".ws-menu__note").text()).toBe("不同公司之间只能核对发票目录的相同票号");
    await wrapper.get('.ws-sidebar [role="menu"]').trigger("keydown", { key: "Escape" });
    // Back on Company A, same-company related pair offers ⇄ directly and navigates to the review pillar.
    await chooseCompany(wrapper, "甲公司");
    const issued = wrapper.findAll(".ws-children .ws-row").find((item) => item.find('.ws-node[aria-label="开具发票"]').exists())!;
    await issued.get(".ws-compare").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/review?view=inventory");
    expect(calls.some((url) => url.includes("/compare?a=cost_invoice_dir&b=issued_invoice_dir"))).toBe(true);
    expect(wrapper.find(".ws-compare-hint").exists()).toBe(false);
  });

  it("opens a same-number check for invoice folders of two companies and explains a shared number", async () => {
    stubBackend();
    const { wrapper } = await mountApp();
    await chooseCompany(wrapper, "甲公司");
    await wrapper.get('.ws-toggle[aria-label="展开 甲公司"]').trigger("click");
    await flushPromises();
    const cost = wrapper.findAll(".ws-children .ws-node").find((item) => item.attributes("aria-label") === "成本发票（当前监控目录）")!;
    await cost.trigger("contextmenu");
    await wrapper.findAll('.ws-sidebar [role="menu"] button').find((item) => item.text() === "选择以进行比较")!.trigger("click");
    await chooseCompany(wrapper, "乙公司");
    await wrapper.get('.ws-toggle[aria-label^="展开 乙公司"]').trigger("click");
    await flushPromises();
    const otherIssuedRow = wrapper.findAll(".ws-children .ws-row").find((item) => item.find('.ws-node[aria-label="开具发票"]').exists())!;
    await otherIssuedRow.get(".ws-compare").trigger("click");
    await flushPromises();
    expect(tabTitles(wrapper)).toContain("甲公司 · 成本发票 ⇄ 乙公司有一个很长很长的名字 · 开具发票");
    expect(calls.some((url) => url.includes("/companies/co_1/same-number?a=cost_invoice_dir&b=issued_invoice_dir&b_company=co_2"))).toBe(true);
    const check = wrapper.get('[aria-label="同号检查"]');
    expect(check.text()).toContain("疑似重复 1 张");
    expect(check.get('[aria-label="同号发票"] tbody tr').classes()).toContain("row--failed");
    expect(check.get('[aria-label="甲公司 · 成本发票 原始记录"]').findAll("tbody tr")).toHaveLength(2);
    await check.get('[aria-label="同号发票"] button').trigger("click");
    expect(check.get('[role="dialog"]').text()).toContain("1130.00 ≠ 1000.00");
    expect(check.get('[aria-label="甲公司 · 成本发票 原始记录"]').findAll("tbody tr")).toHaveLength(1); // narrowed to the number
  });

  it("clears workspace tabs to the redesigned Home Start screen via hi. click or tabbar clear with Undo, without breaking double-click refresh", async () => {
    stubBackend();
    const { wrapper } = await mountApp();
    await chooseCompany(wrapper, "甲公司");
    await wrapper.get('.ws-toggle[aria-label="展开 甲公司"]').trigger("click");
    await flushPromises();
    await sidebarButton(wrapper, "开具发票").trigger("click");
    await flushPromises();
    expect(tabTitles(wrapper)).toEqual(["甲公司", "甲公司 · 开具发票"]);

    // Tabbar clear button closes all open tabs and reveals the start workbench immediately.
    await wrapper.get(".ws-tabs-clear").trigger("click");
    await flushPromises();
    expect(tabTitles(wrapper)).toEqual([]);
    expect(wrapper.find(".home-workbench").exists()).toBe(true);
    expect(wrapper.get(".ws-snackbar__text").text()).toContain("已清空 2 个标签页");

    // Clicking Undo restores both tabs cleanly.
    await wrapper.get(".ws-snackbar__undo").trigger("click");
    await flushPromises();
    expect(tabTitles(wrapper)).toEqual(["甲公司", "甲公司 · 开具发票"]);

    // Single-clicking top-left "hi." clears tabs after debounce, while double-click cancels clear.
    vi.useFakeTimers();
    try {
      await wrapper.get(".rail .brand").trigger("click");
      await vi.advanceTimersByTimeAsync(250);
      await flushPromises();
      expect(tabTitles(wrapper)).toEqual([]);
      expect(wrapper.find(".home-workbench").exists()).toBe(true);

      await wrapper.get(".ws-snackbar__undo").trigger("click");
      await flushPromises();
      expect(tabTitles(wrapper)).toEqual(["甲公司", "甲公司 · 开具发票"]);

      // Fast double click refreshes in place and keeps all tabs intact.
      await wrapper.get(".rail .brand").trigger("click");
      await wrapper.get(".rail .brand").trigger("dblclick");
      await vi.advanceTimersByTimeAsync(300);
      await flushPromises();
      expect(tabTitles(wrapper)).toEqual(["甲公司", "甲公司 · 开具发票"]);
    } finally {
      vi.useRealTimers();
    }
    wrapper.unmount();
  });

  it("refreshes only the active tab on a double click of hi.", async () => {
    stubBackend();
    const { wrapper } = await mountApp();
    await chooseCompany(wrapper, "甲公司");
    await wrapper.get('.ws-toggle[aria-label="展开 甲公司"]').trigger("click");
    await flushPromises();
    await sidebarButton(wrapper, "开具发票").trigger("click");
    await flushPromises();
    const companyLoads = () => calls.filter((url) => url === "/api/v1/companies/co_1/directories").length;
    const invoiceLoads = () => calls.filter((url) => url.includes("/directories/issued_invoice_dir/invoices")).length;
    const [companyBefore, invoicesBefore] = [companyLoads(), invoiceLoads()];
    await wrapper.get(".brand").trigger("dblclick");
    await flushPromises();
    expect(invoiceLoads()).toBe(invoicesBefore + 1); // the active directory tab reloads
    // The directory tab's own header read counts here; the hidden company tab did not reload.
    expect(companyLoads()).toBe(companyBefore + 1);
    expect(tabTitles(wrapper)).toEqual(["甲公司", "甲公司 · 开具发票"]);
  });

  it("shows the green rail update circle only when an update is available and re-activates #about on repeated clicks", async () => {
    stubBackend();
    const previousFetch = fetch;
    let status = "up_to_date";
    vi.stubGlobal("fetch", vi.fn(async (url: string, options?: RequestInit) => {
      if (url === "/api/v1/about") {
        return new Response(JSON.stringify({
          ok: true,
          product: { version: "1.0.0" },
          update: { status, latest_version: status === "available" ? "1.1.0" : "1.0.0" },
        }));
      }
      return previousFetch(url, options);
    }));
    const { wrapper, router } = await mountApp();
    await useSystemStore().refresh();
    await flushPromises();
    expect(wrapper.find(".rail-link--update").exists()).toBe(false);

    status = "available";
    await useSystemStore().refresh();
    await flushPromises();
    expect(wrapper.get(".rail-link--update").classes()).toContain("rail-link--update-available");
    expect(wrapper.get(".rail-link--update").attributes("data-tooltip")).toContain("v1.1.0");

    await wrapper.get(".rail-link--update").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/settings#about");
    // WS-13: native Vue Settings renders zero iframes and activates #about directly.
    expect(wrapper.find('[aria-label="设置工作区"] iframe').exists()).toBe(false);
    expect(wrapper.get("#ws-settings-tab-about").attributes("aria-selected")).toBe("true");
    // Switching locally to another section and clicking ↑ again must immediately re-activate #about.
    await wrapper.get("#ws-settings-tab-overview").trigger("click");
    await flushPromises();
    expect(wrapper.get("#ws-settings-tab-overview").attributes("aria-selected")).toBe("true");
    await wrapper.get(".rail-link--update").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/settings#about");
    expect(wrapper.get("#ws-settings-tab-about").attributes("aria-selected")).toBe("true");
    // Clicking ↑ while already at /settings#about still keeps #about active without breaking.
    await wrapper.get(".rail-link--update").trigger("click");
    await flushPromises();
    expect(wrapper.get("#ws-settings-tab-about").attributes("aria-selected")).toBe("true");
  });

  it("syncs only the workspace top-left rail brand icon with selected desktop app icons", async () => {
    document.getElementById("appIconLink")?.remove();
    stubBackend();
    const previousFetch = fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, options?: RequestInit) => {
      if (url === "/api/v1/app-icon") {
        return new Response(JSON.stringify({
          ok: true,
          icon: "orange",
          default_icon: "website",
          icons: [
            { id: "website", name: "hi.（默认）", description: "", preview_url: "/static/app-icon/website/icon_256.png", favicon_url: "/static/app-icon/website/icon_32.png" },
            { id: "orange", name: "暖橙", description: "", preview_url: "/static/app-icon/orange/icon_256.png", favicon_url: "/static/app-icon/orange/icon_32.png" },
          ],
        }));
      }
      return previousFetch(url, options);
    }));
    try {
      const { wrapper } = await mountApp();
      await chooseCompany(wrapper, "甲公司");
      const railBrand = wrapper.get(".rail .brand");
      expect(railBrand.classes()).toContain("brand--custom-icon");
      expect(railBrand.get("img.brand__img").attributes("src")).toBe("/static/app-icon/orange/icon_256.png");
      // Close the initial company tab to reveal the redesigned start workbench cleanly.
      await wrapper.get(".ws-tab__close").trigger("click");
      await flushPromises();
      expect(wrapper.find(".home-workbench").exists()).toBe(true);

      useNotificationsStore().applyAppIcon({
        id: "website",
        preview_url: "/static/app-icon/website/icon_256.png",
        favicon_url: "/static/app-icon/website/icon_32.png",
      });
      await flushPromises();
      expect(railBrand.classes()).not.toContain("brand--custom-icon");
      expect(railBrand.find("img.brand__img").exists()).toBe(false);
      expect(railBrand.text()).toBe("hi.");
    } finally {
      document.getElementById("appIconLink")?.remove();
    }
  });
});

describe("sidebar width", () => {
  it("stays within 220—460 px and leaves the content at least 620 px", () => {
    expect(clampSidebar(100, 1600, 72)).toEqual({ width: SIDEBAR_MIN, limited: "min" });
    expect(clampSidebar(900, 1600, 72)).toEqual({ width: SIDEBAR_MAX, limited: "max" });
    expect(clampSidebar(400, 1000, 72)).toEqual({ width: 1000 - 72 - CONTENT_MIN, limited: "max" });
    expect(clampSidebar(300.4, 1600, 72)).toEqual({ width: 300, limited: "" });
  });
});
