import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import App from "../src/App.vue";
import { createAppRouter } from "../src/router";
import { useCompaniesStore } from "../src/stores/companies";

const SUBDIRS = [
  { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/合成/成本发票", status: "present" },
  { key: "issued_invoice_dir", label: "开具发票", relative_path: "开具发票", path: "/合成/开具发票", status: "present" },
];
const CO_A = {
  id: "co_a",
  name: "甲公司",
  root_dir: "/合成/甲",
  root_path: "/合成/甲",
  root_status: "present",
  subdirs: SUBDIRS,
  missing_subdir_count: 0,
  taxpayer_periods: [],
  current_taxpayer_type: "general",
  current_taxpayer_label: "一般纳税人",
  monitored: true,
  monitored_subdir_key: "cost_invoice_dir",
};
const CO_B = {
  ...CO_A,
  id: "co_b",
  name: "乙公司",
  root_dir: "/合成/乙",
  root_path: "/合成/乙",
  monitored: false,
  monitored_subdir_key: null,
};

function stubBackend() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      let body: unknown = { ok: true };
      if (url.endsWith("/health")) body = { ok: true, product_version: "1.2.0", watch_dir: "/合成/甲/成本发票", target_id: "t1" };
      else if (url.endsWith("/settings")) body = { ok: true, watch_dir: "/合成/甲/成本发票", active_target_id: "t1" };
      else if (url === "/api/v1/companies") body = { ok: true, revision: 1, companies: [CO_A, CO_B], monitored_company_id: "co_a", target_id: "t1", watch_dir: "/合成/甲/成本发票" };
      else if (url.includes("/directories") && !url.includes("/invoices")) body = { ok: true, revision: 1, company: CO_A, directories: [] };
      else if (url.includes("/projects")) body = { ok: true, basis_label: "", assignments_revision: 0, projects: [], project_names: [], unassigned_invoices: [], manual_invoices: [], warnings: [], checks: [], checks_ok: true };
      else if (url.includes("/ledger")) body = { ok: true, basis_label: "", granularity: "month", periods: [], totals: { input: { count: 0, pretax: "0", tax: "0", total: "0" }, output: { count: 0, pretax: "0", tax: "0", total: "0" }, face_difference_pretax: "0", face_difference_tax: "0" }, undated: { input: { count: 0, pretax: "0", tax: "0", total: "0" }, output: { count: 0, pretax: "0", tax: "0", total: "0" } }, excluded: [], merged_copies: { input: 0, output: 0 }, out_of_range: { input: 0, output: 0 }, warnings: [], checks: [], checks_ok: true };
      else if (url.includes("/costs/")) body = { ok: true, complete: true, remote: false, pricing_date: new URL(url, "http://localhost").searchParams.get("pricing_date") || "", company_id: "co_a", warnings: [], sources: {}, items: [], total: 0, unacknowledged_alerts: [] };
      else if (url.includes("/consistency")) body = { ok: true, company_id: "co_a", summary: { pending_invoice_count: 0, format_mismatch_count: 0, bank_error_count: 0, bank_warning_count: 0, bank_unrecognized_count: 0, misfiled_period_count: 0, stale_directory_count: 0 }, pending_invoices: [], format_mismatches: [], directory_health: [], bank_consistency: { state: "ok", issues: [], accounts: [], period_summary: [], unrecognized_files: [], unavailable_files: [], broken_chain_files: [], stats: { issue_count: 0, error_count: 0, warning_count: 0, notice_count: 0, unrecognized_count: 0, account_count: 0 } }, period_checks: [] };
      else if (url.endsWith("/voucher-drafts")) body = { ok: true, drafts: [] };
      else if (url.startsWith("/api/v1/documents/state")) body = { ok: true, watch_dir: "/合成/甲/成本发票", target_id: "t1", inbound_invoices: [], outbound_invoices: [], recent_outbound_invoice_dirs: [], defaults: { inbound: {}, outbound: {} }, index: { state: "ready", total: 0 } };
      else if (url === "/api/v1/preferences") body = { ok: true, preferences: { ocr_candidate_dir: "", document_export_existing_strategy: "prompt" } };
      else if (url === "/api/v1/ocr/settings") body = { ok: true, provider_mode: "disabled", endpoint_url: "", token_configured: false, cloud_consent_acknowledged: false, enabled_companies: [] };
      else if (url === "/api/v1/ocr/service-status") body = { ok: true, running: false, status: "disabled", message: "未启用" };
      else if (url === "/api/v1/ocr/list-files") body = { ok: true, items: [] };
      else if (url === "/api/v1/notifications") body = { ok: true, unread_count: 0, items: [] };
      else if (url === "/api/v1/agents/approvals") body = [];
      return new Response(JSON.stringify(body), { status: 200 });
    }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  localStorage.clear();
  sessionStorage.clear();
});

describe("M1 route compatibility, ?no_skin=1 persistence & Documents monitored boundary", () => {
  it("resolves legacy and new pillar routes cleanly and preserves ?no_skin=1 across router pushes", async () => {
    stubBackend();
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/?no_skin=1");
    const wrapper = mount(App, { global: { plugins: [pinia, router] }, attachTo: document.body });
    await flushPromises();
    useCompaniesStore().selectCompany("co_a");
    await flushPromises();

    for (const [path, pillarHref] of [
      ["/data", "/data"],
      ["/review", "/review"],
      ["/consistency", "/review"],
      ["/bookkeeping", "/bookkeeping"],
      ["/bookkeeping?workflow=tax", "/bookkeeping"],
      ["/business", "/business"],
      ["/costs", "/business"],
      ["/bookkeeping?workflow=invoicing", "/business"],
      ["/bookkeeping?workflow=extensions", "/"],
    ] as const) {
      await router.push(path);
      await flushPromises();
      expect(router.currentRoute.value.query.no_skin).toBe("1");
      expect(wrapper.get(`.rail a[href^="${pillarHref}"]`).classes()).toContain("router-link-exact-active");
    }

    // Legacy redirects stay intact with ?no_skin=1.
    await router.push("/companies");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/");
    expect(router.currentRoute.value.query.no_skin).toBe("1");
    wrapper.unmount();
  });

  it("blocks WorkspaceDocuments when active company is not the monitored company and offers explicit switch", async () => {
    stubBackend();
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/documents");
    const wrapper = mount(App, { global: { plugins: [pinia, router] }, attachTo: document.body });
    await flushPromises();

    const companies = useCompaniesStore();
    companies.selectCompany("co_b");
    await flushPromises();
    expect(wrapper.text()).toContain("单据仅支持当前监控目录");
    expect(wrapper.find('[aria-label="入库单发票选择"]').exists()).toBe(false);

    // Switching explicitly to the monitored company unlocks WorkspaceDocuments cleanly.
    await wrapper.findAll("button").find((btn) => btn.text().includes("切回监控公司"))!.trigger("click");
    await flushPromises();
    expect(companies.selectedId).toBe("co_a");
    expect(wrapper.find('[aria-label="入库单发票选择"]').exists()).toBe(true);
    wrapper.unmount();
  });
});
