import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import App from "../src/App.vue";
import { createAppRouter } from "../src/router";

const CO_A = {
  id: "co_a",
  name: "甲公司",
  root_dir: "/合成/甲",
  root_path: "/合成/甲",
  root_status: "present",
  subdirs: [
    { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/合成/甲/成本发票", status: "present" },
    { key: "payroll_social_dir", label: "工资社保", relative_path: "工资社保", path: "/合成/甲/工资社保", status: "present" },
  ],
  missing_subdir_count: 0,
  taxpayer_periods: [],
  current_taxpayer_type: "general",
  current_taxpayer_label: "一般纳税人",
  monitored: true,
  monitored_subdir_key: "cost_invoice_dir",
};

const DRAFT_NAME = "凭证草稿_2026-06_2026-06.xlsx";

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  localStorage.clear();
});

describe("M1 CompanyBusinessHost singleton mount guard", () => {
  it("mounts CompanyVouchers and CompanyPayroll at most once per company and preserves draft edits across pillar navigation", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        let body: unknown = { ok: true };
        if (url.endsWith("/health")) body = { ok: true, product_version: "1.2.0", watch_dir: "/合成/甲/成本发票", target_id: "t1" };
        else if (url.endsWith("/settings")) body = { ok: true, watch_dir: "/合成/甲/成本发票", active_target_id: "t1" };
        else if (url === "/api/v1/companies") body = { ok: true, revision: 1, companies: [CO_A], monitored_company_id: "co_a", target_id: "t1", watch_dir: "/合成/甲/成本发票" };
        else if (url.includes("/directories")) body = { ok: true, revision: 1, company: CO_A, directories: [] };
        else if (url.includes("/projects")) body = { ok: true, basis_label: "", assignments_revision: 0, projects: [], project_names: [], unassigned_invoices: [], manual_invoices: [], warnings: [], checks: [], checks_ok: true };
        else if (url.includes("/ledger")) body = { ok: true, basis_label: "", granularity: "month", periods: [], totals: { input: { count: 0, pretax: "0", tax: "0", total: "0" }, output: { count: 0, pretax: "0", tax: "0", total: "0" }, face_difference_pretax: "0", face_difference_tax: "0" }, undated: { input: { count: 0, pretax: "0", tax: "0", total: "0" }, output: { count: 0, pretax: "0", tax: "0", total: "0" } }, excluded: [], merged_copies: { input: 0, output: 0 }, out_of_range: { input: 0, output: 0 }, warnings: [], checks: [], checks_ok: true };
        else if (url.endsWith("/voucher-drafts")) body = { ok: true, drafts: [{ name: DRAFT_NAME }] };
        else if (url.includes("/voucher-drafts/")) {
          body = {
            ok: true,
            name: DRAFT_NAME,
            revision: "r1",
            books_error: "",
            approved: 0,
            blocked: 0,
            sheets: [],
            vouchers: [
              {
                month: "2026-06",
                number: "001",
                date: "2026-06-30",
                approval: "",
                debit_total: "100.00",
                credit_total: "100.00",
                errors: [],
                warnings: [],
                lines: [
                  { row: 2, summary: "原摘要", code: "2202", name: "应付账款", debit: "100.00", credit: null, supplier: "", qty: null, unit: "", todo: "", confidence: "高", basis: "" },
                  { row: 3, summary: "原摘要", code: "1002", name: "银行存款", debit: null, credit: "100.00", supplier: "", qty: null, unit: "", todo: "", confidence: "高", basis: "" },
                ],
              },
            ],
          };
        } else if (url.includes("/payroll")) {
          body = { ok: true, folder: "工资社保", folder_present: true, tax_file: true, tax_revision: "t1", people_masked: true, files: [], months: [], confirmed: {}, people: [] };
        } else if (url.includes("/salary")) {
          body = { ok: true, candidates: [], confirmed: {}, files: [], source_revision: "s1", tax_revision: "t1", tax_file: true, current_month: "2026-11" };
        } else if (url === "/api/v1/notifications") body = { ok: true, unread_count: 0, items: [] };
        else if (url === "/api/v1/agents/approvals") body = [];
        return new Response(JSON.stringify(body), { status: 200 });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/");
    const wrapper = mount(App, { global: { plugins: [pinia, router] }, attachTo: document.body });
    await flushPromises();

    // CompanyPanel must never mount .company-tools gear or duplicate CompanyVouchers/CompanyPayroll.
    expect(wrapper.find(".company-tools").exists()).toBe(false);
    expect(wrapper.findAll('section[aria-label="凭证草稿"]')).toHaveLength(0);
    expect(wrapper.findAll('section[aria-label="工资社保"]')).toHaveLength(0);

    // Open bookkeeping vouchers -> exactly 1 instance mounted.
    await router.push("/bookkeeping");
    await flushPromises();
    expect(wrapper.findAll('section[aria-label="凭证草稿"]')).toHaveLength(1);
    const summaryInput = wrapper.get('input[aria-label="第 2 行摘要"]');
    const originalEl = summaryInput.element;
    await summaryInput.setValue("手改未保存摘要");

    // Navigate to payroll -> still 1 vouchers instance (v-show hidden) + 1 payroll instance.
    await router.push("/bookkeeping?view=salary");
    await flushPromises();
    expect(wrapper.findAll('section[aria-label="凭证草稿"]')).toHaveLength(1);
    expect(wrapper.findAll('section[aria-label="工资社保"]')).toHaveLength(1);

    // Navigate to overview and back to bookkeeping -> same DOM element & unsaved edit survive.
    await router.push("/");
    await flushPromises();
    await router.push("/bookkeeping");
    await flushPromises();
    expect(wrapper.findAll('section[aria-label="凭证草稿"]')).toHaveLength(1);
    expect(wrapper.get('input[aria-label="第 2 行摘要"]').element).toBe(originalEl);
    expect((originalEl as HTMLInputElement).value).toBe("手改未保存摘要");
    wrapper.unmount();
  });
});
