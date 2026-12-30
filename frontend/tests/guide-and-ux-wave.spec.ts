import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import VisualAtlas from "../src/components/guide/VisualAtlas.vue";
import SpotlightTour from "../src/components/guide/SpotlightTour.vue";
import LedgerGuide from "../src/components/LedgerGuide.vue";
import CompanyDirectories from "../src/components/CompanyDirectories.vue";
import CompanyPayroll from "../src/components/CompanyPayroll.vue";
import HomeView from "../src/views/HomeView.vue";
import { useGuideTour } from "../src/composables/useGuideTour";
import { GUIDE_MODULES } from "../src/guides/guideRegistry";
import { createAppRouter } from "../src/router";
import { useCompaniesStore } from "../src/stores/companies";
import { useHomeTasksStore } from "../src/stores/homeTasks";
import { useWorkspaceStore } from "../src/stores/workspace";
import type { Company, LedgerPayload } from "../src/api/types";

const SUBDIRS = [
  { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/合成/甲/成本发票", status: "present" as const },
  { key: "issued_invoice_dir", label: "开具发票", relative_path: "开具发票", path: "/合成/甲/开具发票", status: "present" as const },
  { key: "expense_reimbursement_dir", label: "费用报销", relative_path: "费用报销", path: "/合成/甲/费用报销", status: "missing" as const },
  { key: "bank_flow_dir", label: "银行流水", relative_path: "银行流水", path: "/合成/甲/银行流水", status: "present" as const },
  { key: "input_deduction_dir", label: "进项抵扣", relative_path: "进项抵扣", path: "/合成/甲/进项抵扣", status: "present" as const },
  { key: "payroll_social_dir", label: "工资社保", relative_path: "工资社保", path: "/合成/甲/工资社保", status: "present" as const },
];

const COMPANY: Company = {
  id: "co_demo",
  name: "星河合成示例",
  root_dir: "/合成/甲",
  root_path: "/合成/甲",
  root_status: "present",
  subdirs: SUBDIRS,
  missing_subdir_count: 1,
  taxpayer_periods: [],
  current_taxpayer_type: "general",
  current_taxpayer_label: "一般纳税人",
  monitored: true,
  monitored_subdir_key: "cost_invoice_dir",
  bound_source_roles: ["issued_invoice_dir"],
};

afterEach(() => {
  useGuideTour().resetGuideStateForTests();
  useGuideTour().bindGuideNavigator(null);
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  localStorage.clear();
});

describe("Full-system VisualAtlas & SpotlightTour", () => {
  it("covers all 9 modules with schematic diagrams and live folder routing without network calls", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    const guide = useGuideTour();
    guide.openAtlas("overview");

    const wrapper = mount(VisualAtlas, {
      attachTo: document.body,
      props: { open: true, company: COMPANY },
    });
    await flushPromises();

    // All 9 modules present in blueprint tabs
    const tabs = document.body.querySelectorAll('.guide-blueprint [role="tab"]');
    expect(tabs.length).toBe(GUIDE_MODULES.length);
    expect(document.body.textContent).toContain("票面数字怎么来的");
    expect(document.body.textContent).toContain("销项不含税金额");

    // Switch to 资料 module -> live FolderRouteMap renders without triggering fetch
    const dataTab = Array.from(tabs).find((el) => el.textContent?.trim() === "资料") as HTMLButtonElement;
    dataTab.click();
    await flushPromises();
    expect(document.body.textContent).toContain("手里的文件放哪里？一眼对照 6 类目录");
    expect(document.body.textContent).toContain("服务器只读");
    expect(document.body.textContent).toContain("已连接");
    expect(fetcher).not.toHaveBeenCalled();

    // Switch to 经营 & 做账 modules
    for (const label of ["经营", "做账", "核对", "首页", "临时识别", "工具与 AI", "设置"]) {
      const btn = Array.from(tabs).find((el) => el.textContent?.trim() === label) as HTMLButtonElement;
      expect(btn).toBeTruthy();
      btn.click();
      await flushPromises();
      expect(document.body.querySelector(".guide-diagram svg")).not.toBeNull();
    }
    wrapper.unmount();
  });

  it("degrades SpotlightTour to schematic when dirty edits are active and exits cleanly on Escape", async () => {
    const dirty = document.createElement("div");
    dirty.setAttribute("data-guide-dirty", "true");
    document.body.appendChild(dirty);

    const navigateSpy = vi.fn();
    const guide = useGuideTour();
    guide.bindGuideNavigator({
      navigate: navigateSpy,
      getContext: () => ({
        companyId: COMPANY.id,
        contextGeneration: 1,
        sourceKey: "co_demo:v1",
        path: "/",
        tabId: "company:co_demo",
        hasCompanies: true,
        companyRemoteOnly: false,
      }),
    });

    const wrapper = mount(SpotlightTour, { attachTo: document.body });
    await guide.startCoreTour();
    await flushPromises();

    expect(guide.tourActive.value).toBe(true);
    // Must not navigate away while unsaved draft marker is present
    expect(navigateSpy).not.toHaveBeenCalled();
    expect(document.body.textContent).toContain("保持原页不动");
    expect(document.body.querySelector(".guide-spotlight-card .guide-diagram svg")).not.toBeNull();

    // Capture-phase Escape terminates tour immediately
    const esc = new KeyboardEvent("keydown", { key: "Escape", cancelable: true });
    window.dispatchEvent(esc);
    await flushPromises();
    expect(guide.tourActive.value).toBe(false);

    // Context generation change also exits stale tour
    await guide.startModuleTour("overview");
    expect(guide.tourActive.value).toBe(true);
    guide.handleWorkspaceContextChange(2, "co_other:v1");
    expect(guide.tourActive.value).toBe(false);
    wrapper.unmount();
  });
});

describe("Independent per-tab scroll positions in HomeView", () => {
  it("isolates and restores .ws-content scrollTop independently across open tabs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ ok: true, tasks: [], companies: [COMPANY] }), { status: 200 })),
    );
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory("/workspace/"));
    await router.push("/");
    await router.isReady();

    const companies = useCompaniesStore();
    companies.list = {
      ok: true,
      revision: 1,
      companies: [COMPANY],
      monitored_company_id: COMPANY.id,
      target_id: "t1",
      watch_dir: "/合成/甲/成本发票",
      standard_subdirs: [],
    };
    companies.selectCompany(COMPANY.id);

    const workspace = useWorkspaceStore();
    const tabA = workspace.open({ kind: "company", companyId: COMPANY.id })!;
    const tabB = workspace.open({ kind: "directory", companyId: COMPANY.id, dirKey: "cost_invoice_dir" })!;

    const wrapper = mount(HomeView, {
      global: {
        plugins: [pinia, router],
        stubs: {
          CompanyPanel: { template: '<div style="height:1600px">CompanyPanel</div>' },
          DirectoryPanel: { template: '<div style="height:1600px">DirectoryPanel</div>' },
          HomeTaskBoard: true,
          TaxFilingCalendarCard: true,
        },
      },
    });
    await flushPromises();

    const scroller = wrapper.get(".ws-content").element as HTMLElement;
    // Active is tabB: scroll tabB to 420
    scroller.scrollTop = 420;
    await wrapper.get(".ws-content").trigger("scroll");

    // Switch to tabA -> fresh tabA must start at 0, NOT inherit 420
    workspace.activeId = tabA.id;
    await flushPromises();
    expect(scroller.scrollTop).toBe(0);

    // Scroll tabA to 180, then switch back to tabB -> restores 420
    scroller.scrollTop = 180;
    await wrapper.get(".ws-content").trigger("scroll");

    workspace.activeId = tabB.id;
    await flushPromises();
    expect(scroller.scrollTop).toBe(420);

    // Switch back to tabA -> restores 180
    workspace.activeId = tabA.id;
    await flushPromises();
    expect(scroller.scrollTop).toBe(180);

    wrapper.unmount();
  });
});

describe("Slim LedgerGuide, single-row CompanyDirectories, WS-20/21 & BK-02", () => {
  it("deduplicates identical source labels and hides zero noise in LedgerGuide", () => {
    const ledger = {
      basis_label: "票面口径",
      granularity: "month",
      start: "",
      end: "",
      periods: [],
      totals: {
        input: { count: 4, pretax: "400.00", tax: "52.00", total: "452.00" },
        output: { count: 2, pretax: "600.00", tax: "78.00", total: "678.00" },
        face_difference_pretax: "200.00",
        face_difference_tax: "26.00",
      },
      undated: {
        input: { count: 0, pretax: "0.00", tax: "0.00", total: "0.00" },
        output: { count: 0, pretax: "0.00", tax: "0.00", total: "0.00" },
      },
      excluded: [],
      merged_copies: { input: 0, output: 0 },
      out_of_range: { input: 0, output: 0 },
      warnings: [],
      checks: [],
      checks_ok: true,
      sources: {
        input: { relative_path: "成本发票", freshness: { state: "monitored", message: "" }, projection: { summary_exists: true, summary_updated_at: "2026-12-30" } },
        output: { relative_path: "开具发票", freshness: { state: "fresh", message: "" }, projection: { summary_exists: true, summary_updated_at: "2026-12-30" } },
      },
    } as unknown as LedgerPayload;

    const wrapper = mount(LedgerGuide, { props: { ledger } });
    const text = wrapper.get(".ledger-guide").text();
    expect(text).not.toContain("成本发票 · 成本发票");
    expect(text).not.toContain("金额待核 0 张");
    expect(text).not.toContain("全目录已合并副本 0 份");
    expect(text).toContain("本次合计 4 张");
    wrapper.unmount();
  });

  it("keeps CompanyDirectories row actions single-line with overflow menu", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({
        directories: [
          {
            ...SUBDIRS[0],
            active: false,
            read_only: true,
            freshness: { state: "fresh", message: "" },
            projection: { summary_exists: true, summary_updated_at: "2026-12-30" },
          },
        ],
      }), { status: 200 })),
    );

    const wrapper = mount(CompanyDirectories, { attachTo: document.body, global: { plugins: [pinia] }, props: { company: COMPANY } });
    await flushPromises();

    // Primary + sync buttons visible inline; secondary actions moved into overflow menu
    const rowBtns = wrapper.findAll("tbody .row-actions button").map((b) => b.text());
    expect(rowBtns).toEqual(["查看发票", "增量更新", "重新汇总", "⋯"]);
    await wrapper.get("tbody .row-actions__more").trigger("click");
    await flushPromises();
    const menuItems = Array.from(document.body.querySelectorAll('.dir-row-menu [role="menuitem"]')).map((b) => b.textContent?.trim());
    expect(menuItems).toEqual(["设为监控目录", "重命名 / 指向", "移除 / 删除"]);
    wrapper.unmount();
  });

  it("clears WS-21 returnContext when switching company", () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const companies = useCompaniesStore();
    companies.list = {
      ok: true,
      revision: 1,
      companies: [COMPANY, { ...COMPANY, id: "co_two", name: "第二示例公司" }],
      monitored_company_id: COMPANY.id,
      target_id: "t1",
      watch_dir: "/合成/甲/成本发票",
      standard_subdirs: [],
    };
    companies.selectCompany(COMPANY.id);
    const workspace = useWorkspaceStore();
    workspace.setReturnContext({ companyId: COMPANY.id, path: "/consistency", label: "异常与一致性" });
    expect(workspace.returnContext?.label).toBe("异常与一致性");

    companies.selectCompany("co_two");
    expect(workspace.returnContext).toBeNull();
  });

  it("independently paginates WS-20 overdue reminders without losing upcoming reminders", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useHomeTasksStore();
    const makeTask = (id: string, content_md: string, deadline_date: string, sort_order: number) => ({
      id,
      scope: "day" as const,
      period_key: deadline_date,
      linked_date: deadline_date,
      content_md,
      note_md: "",
      completed: false,
      completed_date: null,
      completed_at: null,
      deadline_date,
      source_kind: "manual" as const,
      source_ref: "",
      sort_order,
      created_at: "2026-12-01T00:00:00Z",
      updated_at: "2026-12-01T00:00:00Z",
    });
    store.deadlineReminders = {
      as_of: "2026-12-30T10:00:00",
      overdue: {
        total: 52,
        items: Array.from({ length: 50 }, (_, i) => makeTask(`ov_${i}`, `逾期 ${i}`, "2026-12-01", i)),
      },
      upcoming: {
        total: 1,
        items: [makeTask("up_1", "即将截止 1", "2026-12-31", 0)],
      },
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        expect(url).toContain("deadline_offset=50");
        return new Response(JSON.stringify({
          ok: true,
          deadline_reminders: {
            as_of: "2026-12-30T10:01:00",
            overdue: {
              total: 52,
              items: [
                { id: "ov_50", scope: "day", period_key: "2026-12-01", content_md: "逾期 50", completed: false, deadline_date: "2026-12-01", sort_order: 50, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z" },
                { id: "ov_51", scope: "day", period_key: "2026-12-01", content_md: "逾期 51", completed: false, deadline_date: "2026-12-01", sort_order: 51, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z" },
              ],
            },
            upcoming: { total: 1, items: [] },
          },
        }), { status: 200 });
      }),
    );

    await store.loadMoreReminders("overdue");
    expect(store.deadlineReminders?.overdue.items).toHaveLength(52);
    // Upcoming group preserved intact
    expect(store.deadlineReminders?.upcoming.items).toHaveLength(1);
    expect(store.deadlineReminders?.upcoming.items[0]?.id).toBe("up_1");
  });

  it("previews and initializes BK-02 payroll template independently without creating vouchers", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    let taxFileCreated = false;
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit = {}) => {
        const method = init.method ?? "GET";
        calls.push(`${method} ${url}`);
        if (url.endsWith("/payroll-template/preview")) {
          return new Response(JSON.stringify({
            ok: true,
            company_id: COMPANY.id,
            relative_path: "做账草稿/申报数据.json",
            action: "create",
            tax_file: false,
            tax_revision: null,
            salary_months: [],
            social_months: [],
            preview_hash: "ph_tpl_1",
          }), { status: 200 });
        }
        if (url.endsWith("/payroll-template/initialize")) {
          taxFileCreated = true;
          return new Response(JSON.stringify({
            ok: true,
            created: true,
            tax_file: true,
            tax_revision: "rev_new",
            salary_months: [],
            social_months: [],
            voucher_created: false,
          }), { status: 200 });
        }
        if (url.includes("/salary")) {
          return new Response(JSON.stringify({
            candidates: [],
            confirmed: {},
            files: [],
            source_revision: "sr1",
            tax_revision: taxFileCreated ? "rev_new" : null,
            tax_file: taxFileCreated,
            current_month: "2026-12",
          }), { status: 200 });
        }
        return new Response(JSON.stringify({
          folder: "工资社保",
          folder_present: true,
          tax_file: taxFileCreated,
          tax_revision: taxFileCreated ? "rev_new" : null,
          people_masked: true,
          files: [],
          months: [],
          confirmed: {},
          people: [],
        }), { status: 200 });
      }),
    );

    const wrapper = mount(CompanyPayroll, { attachTo: document.body, global: { plugins: [pinia] }, props: { company: COMPANY } });
    await flushPromises();
    expect(wrapper.text()).toContain("初始化申报数据模板");

    await wrapper.findAll("button").find((b) => b.text().includes("初始化申报数据模板"))!.trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("做账草稿/申报数据.json");
    const confirmBtn = Array.from(document.body.querySelectorAll("button")).find((b) => b.textContent?.includes("确认初始化模板")) as HTMLButtonElement;
    confirmBtn.click();
    await flushPromises();

    expect(calls.some((c) => c.startsWith("POST ") && c.includes("/payroll-template/initialize"))).toBe(true);
    expect(wrapper.text()).toContain("已独立初始化 申报数据.json");
    wrapper.unmount();
  });
});
