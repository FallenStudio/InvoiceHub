import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import App from "../src/App.vue";
import type { BankTransactionRow, BankTransactionsPayload, Company, LedgerPayload } from "../src/api/types";
import { resetReviewViewStates } from "../src/composables/useMonthReview";
import { createAppRouter } from "../src/router";

const BANK_ONLY_COMPANY: Company = {
  id: "co_bank_only",
  name: "纯银行流水公司",
  root_dir: "/合成/纯银行",
  root_path: "/合成/纯银行",
  root_status: "present",
  subdirs: [
    {
      key: "bank_flow_dir",
      label: "银行流水",
      relative_path: "银行流水",
      path: "/合成/纯银行/银行流水",
      status: "present",
      kind: "standard",
      role: "bank_flow_dir",
    },
  ],
  missing_subdir_count: 0,
  taxpayer_periods: [],
  current_taxpayer_type: "general",
  current_taxpayer_label: "一般纳税人",
  monitored: false,
  monitored_subdir_key: null,
};

const FULL_COMPANY: Company = {
  ...BANK_ONLY_COMPANY,
  id: "co_full",
  name: "示例企业甲",
  subdirs: [
    { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/合成/示例企业甲/成本发票", status: "present", kind: "standard", role: "cost_invoice_dir" },
    { key: "issued_invoice_dir", label: "开具发票", relative_path: "开具发票", path: "/合成/示例企业甲/开具发票", status: "present", kind: "standard", role: "issued_invoice_dir" },
    { key: "bank_flow_dir", label: "银行流水", relative_path: "银行流水", path: "/合成/示例企业甲/银行流水", status: "present", kind: "standard", role: "bank_flow_dir" },
  ],
};

function makeTwelveRows(): BankTransactionRow[] {
  return Array.from({ length: 12 }, (_, idx) => {
    const day = String(idx + 1).padStart(2, "0");
    const isIn = idx % 3 === 0;
    return {
      id: `FLOW-${day}`,
      account_ref: "acct_boc",
      source_ref: "src_jul",
      source_display_name: "2026-07/7月.pdf",
      month: "2026-07",
      booking_date: `2026-07-${day}`,
      value_date: `2026-07-${day}`,
      direction: isIn ? "in" : "out",
      inflow: isIn ? "10000.00" : "0.00",
      outflow: isIn ? "0.00" : "500.00",
      balance: "100000.00",
      currency: "CNY",
      counterparty: `往来单位 ${idx + 1}`,
      counterparty_tail: "8888",
      counterparty_bank: "中国银行",
      txn_type: "汇款",
      details: `7月流水摘要 ${idx + 1}`,
      reference: `REF${day}`,
      flow_no: `FN202607${day}`,
      page: 1,
      source_row: null,
      match: { status: "matched", method: "流水号+金额", receipt_ref: `receipt:R${day}` },
      preview: {
        kind: "bank_statement",
        company_id: "co_bank_only",
        dir_key: "bank_flow_dir",
        source_ref: "src_jul",
        snapshot_id: "snap_m3",
        token: `tok_${day}`,
        page: 1,
      },
      issue_codes: [],
    };
  });
}

function makeBankPayload(companyId: string, view: string): BankTransactionsPayload {
  const rows = makeTwelveRows();
  return {
    ok: true,
    company_id: companyId,
    dir_key: "bank_flow_dir",
    snapshot_id: "snap_m3",
    state: "ok",
    scope: {
      start: view === "flows" ? "2026-07" : null,
      end: view === "flows" ? "2026-07" : null,
      latest_month: "2026-09",
      complete: true,
      balance_chain_ok: true,
      period_coverage_ok: true,
      month_controls_verified: true,
      receipt_read_complete: true,
      source_conflict: false,
    },
    accounts: [
      {
        account_ref: "acct_boc",
        label: "示例银行测试支行 尾号1234",
        account_name: "示例企业甲",
        bank_name: "示例银行测试支行",
        account_tail: "1234",
        currency: "CNY",
        first_month: "2026-07",
        last_month: "2026-09",
        missing_months: [],
        statement_count: 3,
        row_count: 15,
        balance_chain_ok: true,
        period_coverage_ok: true,
        month_controls_verified: true,
        source_conflict: false,
        ok: true,
      },
    ],
    periods: [
      {
        account_ref: "acct_boc",
        account_label: "示例银行测试支行 尾号1234",
        currency: "CNY",
        month: "2026-07",
        opening: "60000.00",
        inflow: "40000.00",
        outflow: "4000.00",
        closing: "96000.00",
        rows: 12,
        missing: false,
        balance_chain_ok: true,
        period_coverage_ok: true,
        month_controls_verified: true,
        source_conflict: false,
        ok: true,
        matched_rows: 12,
        unmatched_rows: 0,
        ambiguous_rows: 0,
      },
      {
        account_ref: "acct_boc",
        account_label: "示例银行测试支行 尾号1234",
        currency: "CNY",
        month: "2026-08",
        opening: "96000.00",
        inflow: "20000.00",
        outflow: "5000.00",
        closing: "111000.00",
        rows: 3,
        missing: false,
        balance_chain_ok: true,
        period_coverage_ok: true,
        month_controls_verified: true,
        source_conflict: false,
        ok: true,
        matched_rows: 1,
        unmatched_rows: 2,
        ambiguous_rows: 0,
      },
    ],
    summary: {
      scope_totals: {
        opening: "60000.00",
        inflow: "40000.00",
        outflow: "4000.00",
        closing: "96000.00",
        row_count: 12,
        currencies: ["CNY"],
        multi_currency: false,
        complete: true,
        trusted: true,
      },
      filtered_totals: {
        inflow: "40000.00",
        outflow: "4000.00",
        row_count: 12,
        currencies: ["CNY"],
        multi_currency: false,
      },
    },
    coverage: {
      total_flows: 12,
      matched: 12,
      unmatched: 0,
      ambiguous: 0,
      standalone_receipts: 0,
      undated_receipts: 0,
      complete: true,
    },
    rows: view === "flows" ? rows : [],
    receipts: view === "flows"
      ? rows.map((r, i) => ({
          id: `receipt:R${String(i + 1).padStart(2, "0")}`,
          receipt_id: `R${String(i + 1).padStart(2, "0")}`,
          source_ref: "src_rcpt",
          source_display_name: "回单/7月回单.pdf",
          txn_date: r.booking_date,
          month: "2026-07",
          amount: r.direction === "in" ? r.inflow : r.outflow,
          direction: r.direction,
          payer_name: r.counterparty,
          payer_tail: "8888",
          payee_name: "示例企业甲",
          payee_tail: "1234",
          title: "电子回单",
          purpose: r.details,
          flow_no: r.flow_no,
          receipt_no: `RC${i + 1}`,
          page: i + 1,
          matched_flow_ids: [r.id],
          match_status: "matched",
          account_refs: ["acct_boc"],
          preview: {
            kind: "receipt",
            company_id: companyId,
            receipt_id: `R${String(i + 1).padStart(2, "0")}`,
            token: `rtok_${i}`,
            page: i + 1,
          },
        }))
      : [],
    sources: [],
    issues: [],
    pagination: { page: 1, page_size: 100, total: view === "flows" ? 12 : 2, has_next: false },
  };
}

function makeLedger(): LedgerPayload {
  const zero = { count: 0, pretax: "0.00", tax: "0.00", total: "0.00" };
  return {
    ok: true,
    basis_label: "票面口径",
    granularity: "month",
    periods: [],
    totals: { input: zero, output: zero, face_difference_pretax: "0.00", face_difference_tax: "0.00" },
    undated: { input: zero, output: zero },
    excluded: [],
    merged_copies: { input: 0, output: 0 },
    out_of_range: { input: 0, output: 0 },
    warnings: [],
    checks: [],
    checks_ok: true,
    bank: {
      path: "/合成/银行流水",
      status: "present",
      state: "ok",
      message: "",
      file_count: 2,
      cached: false,
      basis_label: "银行口径",
      accounts: [
        {
          account_no: "60001234",
          account_tail: "1234",
          account_name: "示例企业甲",
          bank_name: "示例银行测试支行",
          label: "示例银行测试支行 尾号1234",
          first_month: "2026-07",
          last_month: "2026-09",
          statement_files: ["7月.pdf", "8月.pdf"],
          periods: [],
          totals: { opening: "60000.00", inflow: "60000.00", outflow: "9000.00", closing: "111000.00", rows: 15, missing_months: [], ok: true },
        },
      ],
      periods: [
        { period: "2026-07", opening: "60000.00", inflow: "40000.00", outflow: "4000.00", closing: "96000.00", rows: 12, complete: true },
        { period: "2026-08", opening: "96000.00", inflow: "20000.00", outflow: "5000.00", closing: "111000.00", rows: 3, complete: true },
      ],
      totals: { inflow: "60000.00", outflow: "9000.00", rows: 15 },
      checks: [],
      checks_ok: true,
    },
  } as unknown as LedgerPayload;
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  localStorage.clear();
  resetReviewViewStates();
});

describe("M3 independent monthly review routes, bank-only 12/12 single-render & voucher round-trip", () => {
  it("renders bank-only company monthly review without /compare, shows 12 unique rows ONCE in full-width focus detail, and restores state on back", async () => {
    const seenUrls: string[] = [];
    const scrollToSpy = vi.spyOn(window, "scrollTo").mockImplementation(() => {});

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        seenUrls.push(url);
        if (url.endsWith("/health")) return new Response(JSON.stringify({ ok: true, product_version: "1.2.0", watch_dir: "", target_id: "" }), { status: 200 });
        if (url.endsWith("/settings")) return new Response(JSON.stringify({ ok: true, watch_dir: "", active_target_id: "" }), { status: 200 });
        if (url === "/api/v1/companies") {
          return new Response(JSON.stringify({ ok: true, revision: 1, companies: [BANK_ONLY_COMPANY], monitored_company_id: null, target_id: "", watch_dir: "" }), { status: 200 });
        }
        if (url.endsWith("/companies/detect")) return new Response(JSON.stringify({ ok: true, subdirs: [] }), { status: 200 });
        if (url.endsWith("/directories")) return new Response(JSON.stringify({ ok: true, revision: 1, company: BANK_ONLY_COMPANY, directories: [] }), { status: 200 });
        if (url.includes("/ledger")) return new Response(JSON.stringify(makeLedger()), { status: 200 });
        if (url.includes("/vat-filing")) return new Response(JSON.stringify({ totals: { estimated: null, declared: null, paid: null } }), { status: 200 });
        if (url.endsWith("/month-review")) {
          return new Response(JSON.stringify({
            company_id: BANK_ONLY_COMPANY.id,
            revision: 1,
            scope: "s1",
            today: "2026-09",
            drafts: [],
            empty: {},
            sources: {
              input: { reason: "" },
              output: { reason: "" },
              bank: { identity: "b1", months: ["2026-07", "2026-08"], reason: "" },
              receipt: { identity: "r1", months: ["2026-07", "2026-08"], reason: "" },
              deduction: { reason: "" },
              payroll: { reason: "" },
              expense: { reason: "" },
            },
          }), { status: 200 });
        }
        if (url.includes("/bank/transactions")) {
          const parsed = new URL(url, "http://localhost");
          return new Response(JSON.stringify(makeBankPayload(BANK_ONLY_COMPANY.id, parsed.searchParams.get("view") || "flows")), { status: 200 });
        }
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }),
    );

    setActivePinia(createPinia());
    const router = createAppRouter(createMemoryHistory());
    await router.push("/");
    const wrapper = mount(App, { global: { plugins: [router] }, attachTo: document.body });
    await flushPromises();

    // Slim CompanyOverview does NOT embed MonthReview, full monthly table, or OverviewDocuments.
    expect(wrapper.find(".company-overview").exists()).toBe(true);
    expect(wrapper.find(".company-overview .month-review").exists()).toBe(false);
    expect(wrapper.find('table[aria-label="按月票面汇总"]').exists()).toBe(false);
    expect(wrapper.find('[aria-label="银行流水摘要"]').text()).toContain("111,000.00");

    // Click primary CTA "月度资料核对 →" to enter /review/monthly.
    await wrapper.findAll(".company-overview button").find((b) => b.text().includes("月度资料核对"))!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/review/monthly");

    // Bank-only company must NOT call /compare at all!
    expect(seenUrls.some((u) => u.includes("/compare"))).toBe(false);

    // Structured matrix displays 12/12 笔 for 2026-07 and generates structured todo for 2026-08 (2 unmatched).
    const matrix = wrapper.get(".month-review-matrix");
    const julyReceiptBtn = matrix.get('button[data-cell-key="receipt:2026-07"]');
    expect(julyReceiptBtn.text()).toBe("12/12 笔");
    expect(matrix.get('[aria-label="月度核对待办"]').text()).toContain("2026-08 · 2 笔流水待查回单");

    // Click 2026-07 receipt cell -> full-width /review/monthly/2026-07/receipt detail.
    await julyReceiptBtn.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/review/monthly/2026-07/receipt");
    expect(router.currentRoute.value.query.until).toBe("2026-08");
    expect((matrix.element as HTMLElement).style.display).toBe("none");

    // Fig 4 solved: 12 unique rows rendered ONCE in BankTransactionTable, zero dual CompareSources!
    const detail = wrapper.get(".review-detail--full");
    expect(detail.findAll("table.bank-flows-table tbody tr")).toHaveLength(12);
    expect(detail.find(".compare-sources").exists()).toBe(false);
    expect(detail.text()).toContain("已匹配 12 / 12 笔");

    // Clicking a row opens the M2 BankTransactionDrawer with matched receipt.
    await detail.findAll("table.bank-flows-table tbody tr")[0]!.trigger("click");
    await flushPromises();
    const drawer = wrapper.get('[role="dialog"][aria-label*="流水详情"]');
    expect(drawer.text()).toContain("查看对账单原件");
    expect(drawer.text()).toContain("查看回单原件");
    await drawer.get('[aria-label="关闭流水详情"]').trigger("click");
    await flushPromises();

    // Return via "← 返回月度核对" -> matrix becomes visible again, restoring focus cell & scroll.
    await detail.findAll("button").find((b) => b.text() === "← 返回月度核对")!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/review/monthly");
    expect(router.currentRoute.value.query.until).toBe("2026-08");
    expect((matrix.element as HTMLElement).style.display).not.toBe("none");
    expect(matrix.get('button[data-cell-key="receipt:2026-07"]').attributes("aria-pressed")).toBe("true");
    expect(scrollToSpy).toHaveBeenCalled();

    // Direct deep link /review/monthly/2026-07/receipt?until=2026-09 preserves explicit until across back.
    await router.push("/review/monthly/2026-07/receipt?until=2026-09");
    await flushPromises();
    await wrapper.findAll(".review-detail--full button").find((b) => b.text() === "← 返回月度核对")!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/review/monthly");
    expect(router.currentRoute.value.query.until).toBe("2026-09");

    scrollToSpy.mockRestore();
    wrapper.unmount();
  });

  it("navigates from CompanyVouchers to /review/monthly without losing selected voucher or unsaved draft edits on return", async () => {
    const draftName = "凭证草稿_2026-07.xlsx";
    const draftPayload = {
      ok: true,
      name: draftName,
      revision: "r1",
      books_error: "",
      approved: 0,
      blocked: 0,
      months: [{ month: "2026-07", vouchers: 2, approved: 0, blocked: 0, exported: 0 }],
      vouchers: [
        {
          month: "2026-07",
          number: "001",
          date: "2026-07-31",
          approval: "",
          debit_total: "100.00",
          credit_total: "100.00",
          errors: [],
          warnings: [],
          lines: [
            { row: 2, summary: "原摘要一", code: "1405", name: "库存商品", debit: "100.00", credit: null, supplier: "", qty: null, unit: "", todo: "", confidence: "高", basis: "" },
            { row: 3, summary: "原摘要一", code: "2202", name: "应付账款", debit: null, credit: "100.00", supplier: "供应商甲", qty: null, unit: "", todo: "", confidence: "高", basis: "" },
          ],
        },
        {
          month: "2026-07",
          number: "002",
          date: "2026-07-31",
          approval: "",
          debit_total: "200.00",
          credit_total: "200.00",
          errors: [],
          warnings: [],
          lines: [
            { row: 4, summary: "第二张凭证摘要", code: "1405", name: "库存商品", debit: "200.00", credit: null, supplier: "", qty: null, unit: "", todo: "", confidence: "高", basis: "" },
            { row: 5, summary: "第二张凭证摘要", code: "2202", name: "应付账款", debit: null, credit: "200.00", supplier: "供应商乙", qty: null, unit: "", todo: "", confidence: "高", basis: "" },
          ],
        },
      ],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/health")) return new Response(JSON.stringify({ ok: true, product_version: "1.2.0", watch_dir: "", target_id: "" }), { status: 200 });
        if (url.endsWith("/settings")) return new Response(JSON.stringify({ ok: true, watch_dir: "", active_target_id: "" }), { status: 200 });
        if (url === "/api/v1/companies") {
          return new Response(JSON.stringify({ ok: true, revision: 1, companies: [FULL_COMPANY], monitored_company_id: null, target_id: "", watch_dir: "" }), { status: 200 });
        }
        if (url.endsWith("/voucher-drafts")) {
          return new Response(JSON.stringify({ ok: true, drafts: [{ name: draftName, months: draftPayload.months }], months: draftPayload.months }), { status: 200 });
        }
        if (url.includes("/voucher-drafts/")) return new Response(JSON.stringify(draftPayload), { status: 200 });
        if (url.includes("/ledger")) return new Response(JSON.stringify(makeLedger()), { status: 200 });
        if (url.endsWith("/month-review")) {
          return new Response(JSON.stringify({
            company_id: FULL_COMPANY.id,
            revision: 1,
            scope: "s1",
            today: "2026-09",
            drafts: [draftName],
            empty: {},
            sources: {
              input: { identity: "i1", months: ["2026-07"], reason: "" },
              output: { identity: "o1", months: ["2026-07"], reason: "" },
              bank: { identity: "b1", months: ["2026-07"], reason: "" },
              receipt: { identity: "r1", months: ["2026-07"], reason: "" },
              deduction: { reason: "" },
              payroll: { reason: "" },
              expense: { reason: "" },
            },
          }), { status: 200 });
        }
        if (url.includes("/bank/transactions")) {
          const parsed = new URL(url, "http://localhost");
          return new Response(JSON.stringify(makeBankPayload(FULL_COMPANY.id, parsed.searchParams.get("view") || "flows")), { status: 200 });
        }
        if (url.includes("/compare")) return new Response(JSON.stringify({ ok: true, state: "ok", records: { a: [], b: [] }, checks: [], checks_ok: true }), { status: 200 });
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }),
    );

    setActivePinia(createPinia());
    const router = createAppRouter(createMemoryHistory());
    await router.push("/bookkeeping");
    const wrapper = mount(App, { global: { plugins: [router] }, attachTo: document.body });
    await flushPromises();

    // Select voucher #002 and type an unsaved summary edit.
    const v2Btn = wrapper.findAll(".voucher-list button").find((b) => b.text().includes("002"))!;
    await v2Btn.trigger("click");
    await flushPromises();
    const summaryInput = wrapper.get<HTMLInputElement>('[aria-label="第 4 行摘要"]');
    await summaryInput.setValue("未保存手工修订摘要");
    expect(wrapper.findAll("button").find((b) => b.text().startsWith("保存（"))?.text()).toContain("保存（1 张）");

    // Click coverage chip "银行流水" -> navigates to /review/monthly/2026-07/bank?from=voucher (no embedded WsModal!).
    const bankChip = wrapper.findAll(".voucher-coverage button").find((b) => b.text().includes("银行流水"))!;
    await bankChip.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/review/monthly/2026-07/bank");
    expect(router.currentRoute.value.query.from).toBe("voucher");
    expect(document.body.querySelector('[role="dialog"][aria-label="核对资料"]')).toBeNull();

    // Click "← 返回凭证草稿" -> returns to /bookkeeping with voucher #002 STILL selected and unsaved edit intact!
    await wrapper.findAll(".review-detail__nav button").find((b) => b.text() === "← 返回凭证草稿")!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/bookkeeping");
    expect(wrapper.get(".voucher-list button[aria-pressed='true']").text()).toContain("002");
    expect(wrapper.get<HTMLInputElement>('[aria-label="第 4 行摘要"]').element.value).toBe("未保存手工修订摘要");
    expect(wrapper.findAll("button").find((b) => b.text().startsWith("保存（"))?.text()).toContain("保存（1 张）");

    wrapper.unmount();
  });
});
