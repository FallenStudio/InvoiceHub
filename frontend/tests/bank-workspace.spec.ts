import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import BankWorkspace from "../src/components/BankWorkspace.vue";
import DirectoryPanel from "../src/components/DirectoryPanel.vue";
import type { BankTransactionsPayload, Company } from "../src/api/types";
import { useCompaniesStore } from "../src/stores/companies";

const COMPANY: Company = {
  id: "co_bank",
  name: "银行测试公司",
  root_dir: "/合成/银行测试公司",
  root_path: "/合成/银行测试公司",
  root_status: "present",
  subdirs: [
    {
      key: "bank_flow_dir",
      label: "银行流水",
      relative_path: "银行流水",
      path: "/合成/银行测试公司/银行流水",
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

function samplePayload(overrides: Partial<BankTransactionsPayload> = {}): BankTransactionsPayload {
  return {
    ok: true,
    company_id: "co_bank",
    dir_key: "bank_flow_dir",
    snapshot_id: "snap_v1",
    state: "ok",
    scope: {
      start: null,
      end: null,
      latest_month: "2026-07",
      complete: true,
      balance_chain_ok: true,
      period_coverage_ok: true,
      month_controls_verified: true,
      receipt_read_complete: true,
      source_conflict: false,
    },
    accounts: [
      {
        account_ref: "acct_1",
        label: "中国银行测试支行 尾号1234",
        account_name: "银行测试公司",
        bank_name: "中国银行测试支行",
        account_tail: "1234",
        currency: "CNY",
        first_month: "2026-07",
        last_month: "2026-08",
        missing_months: ["2026-08"],
        statement_count: 1,
        row_count: 2,
        balance_chain_ok: true,
        period_coverage_ok: false,
        month_controls_verified: true,
        source_conflict: false,
        ok: false,
      },
    ],
    periods: [
      {
        account_ref: "acct_1",
        account_label: "中国银行测试支行 尾号1234",
        currency: "CNY",
        month: "2026-07",
        opening: "10000.00",
        inflow: "100000.00",
        outflow: "16.00",
        closing: "109984.00",
        rows: 2,
        missing: false,
        balance_chain_ok: true,
        period_coverage_ok: true,
        month_controls_verified: true,
        source_conflict: false,
        ok: true,
        matched_rows: 1,
        unmatched_rows: 1,
        ambiguous_rows: 0,
      },
      {
        account_ref: "acct_1",
        account_label: "中国银行测试支行 尾号1234",
        currency: "CNY",
        month: "2026-08",
        opening: null,
        inflow: null,
        outflow: null,
        closing: null,
        rows: 0,
        missing: true,
        balance_chain_ok: false,
        period_coverage_ok: false,
        month_controls_verified: false,
        source_conflict: false,
        ok: false,
        matched_rows: 0,
        unmatched_rows: 0,
        ambiguous_rows: 0,
      },
    ],
    summary: {
      scope_totals: {
        opening: "10000.00",
        inflow: "100000.00",
        outflow: "16.00",
        closing: "109984.00",
        row_count: 2,
        currencies: ["CNY"],
        multi_currency: false,
        complete: true,
        trusted: true,
      },
      filtered_totals: {
        inflow: "100000.00",
        outflow: "16.00",
        row_count: 2,
        currencies: ["CNY"],
        multi_currency: false,
      },
    },
    coverage: {
      total_flows: 2,
      matched: 1,
      unmatched: 1,
      ambiguous: 0,
      standalone_receipts: 0,
      undated_receipts: 0,
      complete: true,
    },
    rows: [
      {
        id: "S1-001",
        account_ref: "acct_1",
        source_ref: "src_pdf",
        source_display_name: "2026-07/7月.pdf",
        month: "2026-07",
        booking_date: "2026-07-01",
        value_date: "2026-07-01",
        direction: "in",
        inflow: "100000.00",
        outflow: "0.00",
        balance: "110000.00",
        currency: "CNY",
        counterparty: "某某建筑劳务有限公司",
        counterparty_tail: "8888",
        counterparty_bank: "建设银行",
        txn_type: "国内汇款",
        details: "借款",
        reference: "BN0001",
        flow_no: "100000001",
        page: 2,
        source_row: null,
        match: { status: "matched", method: "流水号+金额", receipt_ref: "receipt:R1" },
        preview: {
          kind: "bank_statement",
          company_id: "co_bank",
          dir_key: "bank_flow_dir",
          source_ref: "src_pdf",
          snapshot_id: "snap_v1",
          token: "tok_stmt",
          page: 2,
        },
        issue_codes: [],
      },
      {
        id: "S1-002",
        account_ref: "acct_1",
        source_ref: "src_csv",
        source_display_name: "2026-07/补充.csv",
        month: "2026-07",
        booking_date: "2026-07-02",
        value_date: null,
        direction: "out",
        inflow: "0.00",
        outflow: "16.00",
        balance: "109984.00",
        currency: "CNY",
        counterparty: "银行手续费",
        counterparty_tail: null,
        counterparty_bank: "",
        txn_type: "代收费",
        details: "网银汇划费",
        reference: "",
        flow_no: "100000002",
        page: null,
        source_row: 4,
        match: { status: "unmatched", method: null, receipt_ref: null },
        preview: null,
        issue_codes: [],
      },
    ],
    receipts: [
      {
        id: "receipt:R1",
        receipt_id: "R1",
        source_ref: "src_rcpt",
        source_display_name: "回单/7月回单.pdf",
        txn_date: "2026-07-01",
        month: "2026-07",
        amount: "100000.00",
        direction: "in",
        payer_name: "某某建筑劳务有限公司",
        payer_tail: "8888",
        payee_name: "银行测试公司",
        payee_tail: "1234",
        title: "国内汇款回单",
        purpose: "借款",
        flow_no: "100000001",
        receipt_no: "RC001",
        page: 1,
        matched_flow_ids: ["S1-001"],
        match_status: "matched",
        account_refs: ["acct_1"],
        preview: {
          kind: "receipt",
          company_id: "co_bank",
          receipt_id: "R1",
          token: "tok_rcpt",
          page: 1,
        },
      },
    ],
    sources: [
      {
        source_ref: "src_pdf",
        display_name: "2026-07/7月.pdf",
        file_name: "7月.pdf",
        kind: "statement",
        kind_label: "对账单",
        status: "ok",
        adapter: "boc",
        period_start: "2026-07-01",
        period_end: "2026-07-31",
        row_count: 1,
        receipt_count: 0,
        previewable: true,
        preview: null,
        note: "",
      },
    ],
    issues: [],
    pagination: { page: 1, page_size: 100, total: 2, has_next: false },
    ...overrides,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("M2 BankWorkspace 4-tab view, drawer, snapshot 409 & DirectoryPanel wiring", () => {
  it("renders 4-tab BankWorkspace in DirectoryPanel, opens detail drawer, handles CSV row without PDF preview, and drills down from months", async () => {
    const calls: { url: string; headers?: Record<string, string> }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, headers: init?.headers as Record<string, string> | undefined });
        if (url.endsWith("/directories")) {
          return new Response(
            JSON.stringify({
              ok: true,
              revision: 1,
              company: COMPANY,
              directories: [
                {
                  ...COMPANY.subdirs[0],
                  target_id: "t_bank",
                  active: false,
                  read_only: true,
                  projection: { summary_exists: false, summary_updated_at: "", cost_detail_exists: false, cost_detail_updated_at: "" },
                  freshness: { state: "fresh", message: "" },
                },
              ],
            }),
            { status: 200 },
          );
        }
        if (url.includes("/bank/transactions")) {
          return new Response(JSON.stringify(samplePayload()), { status: 200 });
        }
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    useCompaniesStore().list = { ok: true, revision: 1, companies: [COMPANY], monitored_company_id: null, target_id: "", watch_dir: "" };

    const wrapper = mount(DirectoryPanel, {
      props: { company: COMPANY, dirKey: "bank_flow_dir" },
      global: { plugins: [pinia] },
      attachTo: document.body,
    });
    await flushPromises();

    // Primary surface is BankWorkspace (not the old always-on PeriodFolderCheck / BankLayouts walls).
    expect(wrapper.find("section.bank-workspace").exists()).toBe(true);
    expect(wrapper.text()).toContain("109,984.00");
    expect(wrapper.text()).toContain("回单 1/2 笔");
    expect(wrapper.text()).toContain("某某建筑劳务有限公司");
    expect(wrapper.text()).toContain("第 2 页");
    // CSV/XLSX row renders line number, not a PDF page preview button.
    expect(wrapper.text()).toContain("第 4 行");

    // Clicking a transaction row opens the right detail drawer with matched receipt + preview triggers.
    await wrapper.findAll("table.bank-flows-table tbody tr")[0]!.trigger("click");
    await flushPromises();
    const drawer = wrapper.get('[role="dialog"][aria-label*="流水详情"]');
    expect(drawer.text()).toContain("流水号+金额");
    expect(drawer.text()).toContain("查看对账单原件");
    expect(drawer.text()).toContain("查看回单原件");
    await drawer.get('[aria-label="关闭流水详情"]').trigger("click");
    await flushPromises();

    // Switch to 月度汇总 tab -> missing 2026-08 shows "缺 2026-08 对账单" and "—", never zero; drilldown works.
    await wrapper.findAll('.bank-workspace-tabs [role="tab"]')[2]!.trigger("click");
    await flushPromises();
    const monthsText = wrapper.get('table[aria-label="月度余额链汇总表"]').text();
    expect(monthsText).toContain("缺 2026-08 对账单");
    // Subsequent query must pin the snapshot header.
    const monthCall = calls.filter((c) => c.url.includes("/bank/transactions")).at(-1)!;
    expect(monthCall.headers?.["X-InvoiceHub-Bank-Snapshot"]).toBe("snap_v1");

    await wrapper.get('table[aria-label="月度余额链汇总表"] button.link').trigger("click");
    await flushPromises();
    expect(wrapper.find('table[aria-label="银行逐笔流水表"]').exists()).toBe(true);
    wrapper.unmount();
  });

  it("shows explicit stale-snapshot recovery banner on 409 BANK_SNAPSHOT_STALE, locks all stale interactions, and keeps locked if reload fails", async () => {
    let phase: "v1" | "stale" | "fail_reload" | "v2" = "v1";
    const calls: { url: string; snap?: string }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const snap = (init?.headers as Record<string, string> | undefined)?.["X-InvoiceHub-Bank-Snapshot"];
        calls.push({ url, snap });
        if (phase === "stale" && snap) {
          phase = "fail_reload";
          return new Response(
            JSON.stringify({ ok: false, detail: "来源变化", error: { code: "BANK_SNAPSHOT_STALE" } }),
            { status: 409 },
          );
        }
        if (phase === "fail_reload" && !snap) {
          phase = "v2";
          return new Response(JSON.stringify({ ok: false, detail: "临时网络异常" }), { status: 503 });
        }
        return new Response(JSON.stringify(samplePayload({ snapshot_id: phase === "v1" ? "snap_v1" : "snap_v2" })), { status: 200 });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(BankWorkspace, {
      props: { company: COMPANY, dirKey: "bank_flow_dir" },
      global: { plugins: [pinia] },
    });
    await flushPromises();
    expect(calls.map((c) => c.snap)).toEqual([undefined]);

    // Select an account, then hit 409 stale -> explicit reload must drop stale account_ref to prevent 422 deadlock.
    await wrapper.get('select[aria-label="选择银行账户"]').setValue("acct_1");
    await flushPromises();
    expect(calls.at(-1)?.url).toContain("account_ref=acct_1");

    // Triggering direction filter sends X-InvoiceHub-Bank-Snapshot -> 409 locks entire workspace.
    phase = "stale";
    await wrapper.get('select[aria-label="收支方向"]').setValue("in");
    await flushPromises();
    expect(wrapper.find(".bank-stale-banner").exists()).toBe(true);
    expect(wrapper.emitted("staleChange")?.at(-1)).toEqual([true]);
    // Stale rows, tabs, and drawers are completely cleared; scope selectors are disabled.
    expect(wrapper.find("table.bank-flows-table").exists()).toBe(false);
    expect(wrapper.find(".bank-workspace-tabs").exists()).toBe(false);
    expect((wrapper.get('select[aria-label="选择银行账户"]').element as HTMLSelectElement).disabled).toBe(true);
    expect((wrapper.get('select[aria-label="选择月份"]').element as HTMLSelectElement).disabled).toBe(true);

    const callsWhileStale = calls.length;
    await (wrapper.vm as unknown as { stageFilesForImport: (files: File[]) => Promise<void> }).stageFilesForImport([
      new File(["x"], "test.pdf", { type: "application/pdf" }),
    ]);
    await flushPromises();
    expect(calls.length).toBe(callsWhileStale);

    // Failed reload keeps stale lock active and shows error banner (and already dropped stale account_ref).
    await wrapper.get(".bank-stale-banner button.primary").trigger("click");
    await flushPromises();
    expect(wrapper.find(".bank-stale-banner").exists()).toBe(true);
    expect(wrapper.find("table.bank-flows-table").exists()).toBe(false);
    expect(wrapper.text()).toContain("临时网络异常");
    expect(calls.at(-1)?.url).not.toContain("account_ref=acct_1");

    // Subsequent explicit reload succeeds without stale header or stale account_ref and unlocks workspace.
    await wrapper.get(".bank-stale-banner button.primary").trigger("click");
    await flushPromises();
    expect(wrapper.find(".bank-stale-banner").exists()).toBe(false);
    expect(wrapper.emitted("staleChange")?.at(-1)).toEqual([false]);
    expect(wrapper.find("table.bank-flows-table").exists()).toBe(true);
    expect(calls.at(-1)?.snap).toBeUndefined();
    expect(calls.at(-1)?.url).not.toContain("account_ref=acct_1");
    wrapper.unmount();
  });

  it("paginates >100 receipts on server and uses backend receipt_counts instead of page-1 length", async () => {
    const urls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        urls.push(url);
        const parsed = new URL(url, "http://127.0.0.1");
        const view = parsed.searchParams.get("view") || "flows";
        const ms = parsed.searchParams.get("match_status") || "all";
        const pg = Number(parsed.searchParams.get("page") || "1");
        if (view === "receipts") {
          const total = ms === "undated" ? 2 : ms === "standalone" ? 3 : ms === "matched" ? 105 : 110;
          const makeReceipt = (idx: number) => ({
            id: `receipt:R-${ms}-${pg}-${idx}`,
            receipt_id: `R-${ms}-${pg}-${idx}`,
            source_ref: "src_rcpt",
            source_display_name: "回单/批量回单.pdf",
            txn_date: ms === "undated" ? null : "2026-07-02",
            month: ms === "undated" ? null : "2026-07",
            amount: "100.00",
            direction: "in" as const,
            payer_name: `付款方 ${idx}`,
            payer_tail: "9999",
            payee_name: "示例企业",
            payee_tail: "1234",
            title: "电子回单",
            purpose: `回单摘要 ${pg}-${idx}`,
            flow_no: `FN-${idx}`,
            receipt_no: `RC-${idx}`,
            page: idx,
            matched_flow_ids: ms === "standalone" || ms === "undated" ? [] : ["S1-001"],
            match_status: (ms === "standalone" || ms === "undated" ? "standalone" : "matched") as "matched" | "standalone",
            account_refs: ["acct_1"],
            preview: null,
          });
          return new Response(
            JSON.stringify(
              samplePayload({
                receipt_counts: { all: 110, matched: 105, standalone: 3, undated: 2 },
                coverage: {
                  total_flows: 105,
                  matched: 105,
                  unmatched: 0,
                  ambiguous: 0,
                  standalone_receipts: 3,
                  undated_receipts: 2,
                  complete: true,
                },
                receipts: [makeReceipt(pg === 1 ? 1 : 101)],
                pagination: { page: pg, page_size: 100, total, has_next: pg * 100 < total },
              }),
            ),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify(samplePayload()), { status: 200 });
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(BankWorkspace, {
      props: { company: COMPANY, dirKey: "bank_flow_dir" },
      global: { plugins: [pinia] },
    });
    await flushPromises();

    // Switch to 回单匹配 tab -> pill counts reflect full 110/105/3/2 backend totals, not 1-item page slice.
    await wrapper.findAll('.bank-workspace-tabs [role="tab"]')[1]!.trigger("click");
    await flushPromises();
    const pillsText = wrapper.get('[aria-label="回单状态筛选"]').text();
    expect(pillsText).toContain("全部回单（110）");
    expect(pillsText).toContain("已匹配流水（105）");
    expect(pillsText).toContain("无对应流水（3）");
    expect(pillsText).toContain("日期未知（2）");
    expect(wrapper.get(".bank-pager").text()).toContain("第 1 / 2 页（共 110 条）");

    // Click 下一页 -> requests page=2 from backend.
    await wrapper.get(".bank-pager").findAll("button")[1]!.trigger("click");
    await flushPromises();
    expect(urls.at(-1)).toContain("view=receipts");
    expect(urls.at(-1)).toContain("page=2");
    expect(wrapper.text()).toContain("回单摘要 2-101");

    // Click 日期未知 -> resets to page=1 with match_status=undated.
    await wrapper.get('[aria-label="回单状态筛选"]').findAll("button")[3]!.trigger("click");
    await flushPromises();
    expect(urls.at(-1)).toContain("match_status=undated");
    expect(urls.at(-1)).toContain("page=1");
    expect(wrapper.text()).toContain("未知日期");
    wrapper.unmount();
  });
});
