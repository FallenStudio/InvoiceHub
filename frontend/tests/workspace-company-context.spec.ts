import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import App from "../src/App.vue";
import { createAppRouter } from "../src/router";
import { useCompaniesStore } from "../src/stores/companies";
import { useModulesStore } from "../src/stores/modules";
import { useWorkspaceStore } from "../src/stores/workspace";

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
  monitored_subdir_key: "cost_invoice_dir" as string | null,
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

function stubBackend(listRef: { items: typeof CO_A[] }) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      let body: unknown = { ok: true };
      if (url.endsWith("/health")) body = { ok: true, product_version: "1.2.0", watch_dir: "/合成/甲/成本发票", target_id: "t1" };
      else if (url.endsWith("/settings")) body = { ok: true, watch_dir: "/合成/甲/成本发票", active_target_id: "t1" };
      else if (url === "/api/v1/companies") body = { ok: true, revision: 1, companies: listRef.items, monitored_company_id: "co_a", target_id: "t1", watch_dir: "/合成/甲/成本发票" };
      else if (url.includes("/directories") && !url.includes("/invoices")) {
        body = {
          ok: true,
          revision: 1,
          company: CO_A,
          directories: SUBDIRS.map((item) => ({
            ...item,
            target_id: `t-${item.key}`,
            active: item.key === "cost_invoice_dir",
            read_only: item.key !== "cost_invoice_dir",
            projection: { summary_exists: false, summary_updated_at: "", cost_detail_exists: false, cost_detail_updated_at: "" },
            freshness: { state: "never_built", message: "" },
          })),
        };
      } else if (url.includes("/invoices")) {
        body = {
          ok: true,
          count: 0,
          page: 1,
          page_size: 50,
          read_only: true,
          directory: {
            ...SUBDIRS[1],
            target_id: "t-issued",
            active: false,
            read_only: true,
            projection: { summary_exists: false, summary_updated_at: "", cost_detail_exists: false, cost_detail_updated_at: "" },
            freshness: { state: "never_built", message: "" },
          },
          items: [],
        };
      }
      else if (url.includes("/projects")) body = { ok: true, basis_label: "", assignments_revision: 0, projects: [], project_names: [], unassigned_invoices: [], manual_invoices: [], warnings: [], checks: [], checks_ok: true };
      else if (url.includes("/ledger")) body = { ok: true, basis_label: "", granularity: "month", periods: [], totals: { input: { count: 0, pretax: "0", tax: "0", total: "0" }, output: { count: 0, pretax: "0", tax: "0", total: "0" }, face_difference_pretax: "0", face_difference_tax: "0" }, undated: { input: { count: 0, pretax: "0", tax: "0", total: "0" }, output: { count: 0, pretax: "0", tax: "0", total: "0" } }, excluded: [], merged_copies: { input: 0, output: 0 }, out_of_range: { input: 0, output: 0 }, warnings: [], checks: [], checks_ok: true };
      else if (url === "/api/v1/invoice-tags") body = { ok: true, revision: 1, tags: [] };
      else if (url === "/api/v1/notifications") body = { ok: true, unread_count: 0, items: [] };
      else if (url === "/api/v1/agents/approvals") body = [];
      return new Response(JSON.stringify(body), { status: 200 });
    }),
  );
}

async function mountWorkspace(items: typeof CO_A[]) {
  const listRef = { items };
  stubBackend(listRef);
  const pinia = createPinia();
  setActivePinia(pinia);
  const router = createAppRouter(createMemoryHistory());
  await router.push("/");
  const wrapper = mount(App, { global: { plugins: [pinia, router] }, attachTo: document.body });
  await flushPromises();
  return { wrapper, router, listRef };
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  localStorage.clear();
  sessionStorage.clear();
});

describe("M1 single company context & per-company tab groups", () => {
  it("auto-enters a sole company, requires explicit selection for multi-company first launch, and never hijacks on refresh", async () => {
    const sole = await mountWorkspace([CO_A]);
    expect(useCompaniesStore().selectedId).toBe("co_a");
    expect(sole.wrapper.find(".company-wall").exists()).toBe(false);
    sole.wrapper.unmount();
    localStorage.clear();

    const multi = await mountWorkspace([CO_A, CO_B]);
    expect(useCompaniesStore().selectedId).toBeNull();
    expect(multi.wrapper.find(".company-wall").exists()).toBe(true);

    await multi.wrapper.findAll(".company-wall button").find((btn) => btn.text().includes("乙公司"))!.trigger("click");
    await flushPromises();
    expect(useCompaniesStore().selectedId).toBe("co_b");
    expect(JSON.parse(localStorage.getItem("invoicehub.workspace.context.v2")!).lastExplicitCompanyId).toBe("co_b");

    // Background companies.load() must never hijack selectedId back to monitored co_a.
    await useCompaniesStore().load();
    await flushPromises();
    expect(useCompaniesStore().selectedId).toBe("co_b");
    multi.wrapper.unmount();
  });

  it("isolates tabs per company group across A -> B -> A switches and revokes one-shot handoff cues synchronously", async () => {
    const { wrapper } = await mountWorkspace([CO_A, CO_B]);
    const companies = useCompaniesStore();
    const workspace = useWorkspaceStore();
    const modules = useModulesStore();

    companies.selectCompany("co_a");
    await flushPromises();
    workspace.open({ kind: "directory", companyId: "co_a", dirKey: "issued_invoice_dir" });
    await flushPromises();
    expect(wrapper.findAll(".ws-tab__title").map((el) => el.text())).toEqual(["甲公司", "甲公司 · 开具发票"]);

    // Seed one-shot cues for Company A, then switch A -> B -> A.
    workspace.locateInDirectory("co_a", "issued_invoice_dir", "INV-123");
    modules.inbound = { companyId: "co_a", targetId: "t1", generation: companies.contextGeneration, token: 1 };
    companies.selectCompany("co_b");
    expect(workspace.pendingLocate).toBeNull();
    expect(modules.inbound).toBeNull();
    await flushPromises();
    expect(wrapper.findAll(".ws-tab__title").map((el) => el.text())).toEqual(["乙公司"]);

    // Switching back to Company A restores Company A's tabs intact without replaying revoked cues.
    companies.selectCompany("co_a");
    await flushPromises();
    expect(wrapper.findAll(".ws-tab__title").map((el) => el.text())).toEqual(["甲公司", "甲公司 · 开具发票"]);
    expect(workspace.consumeLocate("co_a", "issued_invoice_dir")).toBeNull();
    wrapper.unmount();
  });

  it("clears selection cleanly when the active company is removed instead of jumping to another company", async () => {
    const { wrapper, listRef } = await mountWorkspace([CO_A, CO_B]);
    const companies = useCompaniesStore();
    companies.selectCompany("co_b");
    await flushPromises();
    expect(companies.selectedId).toBe("co_b");

    listRef.items = [CO_A];
    await companies.load();
    await flushPromises();
    expect(companies.selectedId).toBeNull();
    expect(wrapper.find(".company-wall").exists()).toBe(true);
    wrapper.unmount();
  });
});
