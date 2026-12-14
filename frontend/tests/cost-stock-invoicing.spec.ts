import { createPinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import CompanyCostsV2 from "../src/components/CompanyCostsV2.vue";
import CostQuote from "../src/components/CostQuote.vue";
import CostStockInvoicing from "../src/components/CostStockInvoicing.vue";
import type { CostSnapshot, QuoteRow, StockInvoicingRow, StockInvoicingView } from "../src/api/costV2";
import type { Company } from "../src/api/types";

const KEY_A = "a".repeat(40);
const KEY_B = "b".repeat(40);
const KEY_C = "c".repeat(40);
const FP_B = "1".repeat(64);
const company = { id: "co_cost", name: "合成公司", root_path: "/合成公司", subdirs: [] } as unknown as Company;
const stubs = { global: { stubs: { teleport: true } } };
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const button = (wrapper: ReturnType<typeof mount>, text: string) =>
  wrapper.findAll("button").find(node => node.text().includes(text))!;

type Call = { url: string; method: string; body?: Record<string, unknown> };
function backend(handler: (call: Call) => Response | Promise<Response>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const call = { url, method: init.method ?? "GET", body: init.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(call);
    return handler(call);
  }));
  return calls;
}

function makeRow(extra: Partial<StockInvoicingRow> = {}): StockInvoicingRow {
  return {
    key: KEY_A,
    name: "螺纹钢",
    spec: "12E",
    unit: "吨",
    purchase_quantity: "20",
    estimated_quantity: "8",
    has_sales_invoices: true,
    sales_invoice_count: 2,
    actual_issued_quantity: "8",
    effective_issued_quantity: "8",
    effective_source: "sales_invoices",
    remaining_quantity: "12",
    quantity_difference: "0",
    legacy_v1_invoiced_quantity: null,
    state: "auto_reconciled",
    state_label: "销项已核对",
    mismatch_reason: null,
    highlight_danger: false,
    diff_fingerprint: null,
    alert_acknowledged: false,
    alert_pending: false,
    closing_weighted_unit_cost: "172",
    output_tax_rate_percent: "13",
    warnings: [],
    ...extra,
  };
}

function makeView(extra: Partial<StockInvoicingView> = {}): StockInvoicingView {
  return {
    company_id: "co_cost",
    pricing_date: "2026-07-31",
    revision: 2,
    source_revision: "src_rev_1",
    complete: true,
    estimates: { [KEY_A]: "8", [KEY_B]: "6" },
    acknowledged_diffs: {},
    items: [
      makeRow(),
      makeRow({
        key: KEY_B,
        spec: "14E",
        purchase_quantity: "10",
        estimated_quantity: "6",
        has_sales_invoices: true,
        sales_invoice_count: 1,
        actual_issued_quantity: "4",
        effective_issued_quantity: "4",
        effective_source: "sales_invoices",
        remaining_quantity: "6",
        quantity_difference: "-2",
        state: "mismatch",
        state_label: "手填多于销项",
        mismatch_reason: "manual_more",
        highlight_danger: true,
        diff_fingerprint: FP_B,
        alert_acknowledged: false,
        alert_pending: true,
      }),
      makeRow({
        key: KEY_C,
        name: "盘螺",
        spec: "8E",
        purchase_quantity: "15",
        estimated_quantity: null,
        has_sales_invoices: false,
        sales_invoice_count: 0,
        actual_issued_quantity: null,
        effective_issued_quantity: "0",
        effective_source: "none",
        remaining_quantity: "15",
        quantity_difference: null,
        legacy_v1_invoiced_quantity: "5",
        state: "unissued",
        state_label: "未开票",
      }),
    ],
    unacknowledged_alerts: [{
      key: KEY_B,
      name: "螺纹钢",
      spec: "14E",
      unit: "吨",
      state: "mismatch",
      state_label: "手填多于销项",
      mismatch_reason: "manual_more",
      purchase_quantity: "10",
      estimated_quantity: "6",
      actual_issued_quantity: "4",
      quantity_difference: "-2",
      diff_fingerprint: FP_B,
      message: "螺纹钢（14E）：手填预估 6 吨 多于销项实票 4 吨（差额 -2 吨）。",
    }],
    summary: {
      total: 3, unissued: 1, estimate_only: 0, auto_reconciled: 1,
      actual_only: 0, mismatch: 1, oversold: 0, needs_review: 0,
      danger_count: 1, unacknowledged_count: 1,
    },
    sources: {},
    warnings: [],
    basis_label: "口径说明",
    ...extra,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("CostStockInvoicing (COST-08)", () => {
  it("pops up discrepancy alert once, acknowledges fingerprint, keeps red highlight, and clears red when reconciled", async () => {
    const initial = makeView();
    const acked: StockInvoicingView = {
      ...initial,
      revision: 3,
      acknowledged_diffs: { [KEY_B]: FP_B },
      unacknowledged_alerts: [],
      summary: { ...initial.summary, unacknowledged_count: 0 },
      items: initial.items.map(row => row.key === KEY_B ? { ...row, alert_acknowledged: true, alert_pending: false } : row),
    };
    const reconciled: StockInvoicingView = {
      ...acked,
      revision: 4,
      estimates: { [KEY_A]: "8", [KEY_B]: "4" },
      acknowledged_diffs: {},
      summary: { ...acked.summary, mismatch: 0, auto_reconciled: 2, danger_count: 0 },
      items: acked.items.map(row => row.key === KEY_B ? {
        ...row,
        estimated_quantity: "4",
        quantity_difference: "0",
        state: "auto_reconciled",
        state_label: "销项已核对",
        mismatch_reason: null,
        highlight_danger: false,
        diff_fingerprint: null,
        alert_acknowledged: false,
      } : row),
    };

    let currentView = initial;
    const calls = backend(call => {
      if (call.url.endsWith("/acknowledge")) {
        currentView = acked;
        return response({ ...acked, changed: true });
      }
      if (call.url.endsWith("/preview")) {
        return response({
          company_id: "co_cost",
          pricing_date: "2026-07-31",
          revision: 3,
          source_revision: "src_rev_1",
          preview_hash: "ph_reconcile",
          before_estimates: acked.estimates,
          after_estimates: { [KEY_A]: "8", [KEY_B]: "4" },
          changes: [{
            key: KEY_B, name: "螺纹钢", spec: "14E", unit: "吨",
            purchase_quantity: "10", before_estimated: "6", after_estimated: "4",
            actual_issued_quantity: "4", after_effective_quantity: "4", after_remaining_quantity: "6",
            after_state: "auto_reconciled", after_state_label: "销项已核对", highlight_danger: false,
          }],
          unacknowledged_alerts: [],
          summary: reconciled.summary,
        });
      }
      if (call.method === "PUT") {
        currentView = reconciled;
        return response({ ...reconciled, changed: true });
      }
      return response(currentView);
    });

    const wrapper = mount(CostStockInvoicing, {
      props: { company, pricingDate: "2026-07-31", saved: 0, active: true },
      ...stubs,
    });
    await flushPromises();

    // Unacknowledged mismatch triggers modal immediately.
    expect(wrapper.text()).toContain("库存与开票数量核对异常提醒");
    expect(wrapper.text()).toContain("手填预估 6 吨 多于销项实票 4 吨");

    await button(wrapper, "已知晓，标红保留").trigger("click");
    await flushPromises();

    const ackCall = calls.find(c => c.url.endsWith("/acknowledge"))!;
    expect(ackCall.body).toEqual({
      revision: 2,
      source_revision: "src_rev_1",
      pricing_date: "2026-07-31",
      fingerprints: { [KEY_B]: FP_B },
      confirm: true,
    });

    // Modal closed, row stays red and shows 已阅标红; subsequent reload does NOT pop modal again.
    expect(wrapper.text()).not.toContain("库存与开票数量核对异常提醒");
    expect(wrapper.text()).toContain("已阅标红");
    expect(wrapper.findAll(".cost-stock__row--danger")).toHaveLength(1);

    await wrapper.setProps({ saved: 1 });
    await flushPromises();
    expect(wrapper.text()).not.toContain("库存与开票数量核对异常提醒");
    expect(wrapper.findAll(".cost-stock__row--danger")).toHaveLength(1);

    // Align row B to actual sales (4) -> preview -> confirm save -> red highlight clears!
    await wrapper.get('[aria-label="按销项对齐 螺纹钢 14E"]').trigger("click");
    expect(wrapper.text()).toContain("已修改 1 行手填预估");
    await button(wrapper, "预览并保存").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("确认保存手填开票预估");
    await button(wrapper, "确认保存手填预估").trigger("click");
    await flushPromises();

    expect(calls.find(c => c.method === "PUT")!.body).toEqual({
      revision: 3,
      source_revision: "src_rev_1",
      pricing_date: "2026-07-31",
      estimates: { [KEY_A]: "8", [KEY_B]: "4" },
      preview_hash: "ph_reconcile",
      confirm: true,
    });
    expect(wrapper.findAll(".cost-stock__row--danger")).toHaveLength(0);
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  it("imports legacy v1 snapshot as draft, guards 409 conflict without replay, and locks unknown 503 writes", async () => {
    const cleanView = makeView({ unacknowledged_alerts: [], summary: { ...makeView().summary, unacknowledged_count: 0 } });
    let mode: "conflict" | "unknown" | "ok" = "conflict";
    let putCount = 0;

    backend(call => {
      if (call.url.endsWith("/preview")) {
        return response({
          company_id: "co_cost", pricing_date: "2026-07-31", revision: 2, source_revision: "src_rev_1",
          preview_hash: "ph_1", before_estimates: cleanView.estimates,
          after_estimates: { ...cleanView.estimates, [KEY_C]: "5" },
          changes: [], unacknowledged_alerts: [], summary: cleanView.summary,
        });
      }
      if (call.method === "PUT") {
        putCount += 1;
        if (mode === "conflict") return response({ detail: "来源已变化", error: { code: "COST_V2_CONFLICT" } }, 409);
        if (mode === "unknown") return response({}, 503);
        return response({ ...cleanView, changed: true });
      }
      return response(cleanView);
    });

    const wrapper = mount(CostStockInvoicing, {
      props: { company, pricingDate: "2026-07-31", saved: 0, active: true },
      ...stubs,
    });
    await flushPromises();

    // Bring legacy v1 snapshot (5 tons on 8E) into draft without touching disk.
    await button(wrapper, "带入经典表手填数").trigger("click");
    expect((wrapper.get('[aria-label="手填预估 盘螺 8E"]').element as HTMLInputElement).value).toBe("5");
    expect(putCount).toBe(0);

    // 409 conflict: reloads view while preserving unsaved draft, never replays PUT.
    await button(wrapper, "预览并保存").trigger("click");
    await flushPromises();
    await button(wrapper, "确认保存手填预估").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(putCount).toBe(1);
    expect(wrapper.text()).toContain("来源已变化");
    expect(wrapper.text()).toContain("未保存的 1 行手填草稿已保留");

    // 503 unknown write: locks save button and offers read-back query instead of auto-retrying.
    mode = "unknown";
    await button(wrapper, "预览并保存").trigger("click");
    await flushPromises();
    await button(wrapper, "确认保存手填预估").trigger("click");
    await flushPromises();
    expect(putCount).toBe(2);
    expect(wrapper.text()).toContain("不会自动重发");
    expect(button(wrapper, "预览并保存").attributes("disabled")).toBeDefined();

    await button(wrapper, "读取保存结果").trigger("click");
    await flushPromises();
    expect(putCount).toBe(2);
    expect(wrapper.text()).not.toContain("不会自动重发");
  });

  it("launches the compatible single-ticket bridge from the native cart", async () => {
    const urls: string[] = [];
    const calls: Call[] = [];
    const mockPackage = {
      ok: true,
      schema: "invoicehub.invoicing_task_package/1",
      package_hash: "e".repeat(64),
      company_id: "co_cost",
      company_name: "合成公司",
      pricing_date: "2026-07-31",
      source_revision: "src_rev_1",
      recommended_channel: "official_batch_template",
      recommended_channel_reason: "首选官方批量开票模板（pt:20260401）。",
      skill_ref: "docs/skills/etax-batch-invoice-template/SKILL.md",
      blocked: false,
      gate: { blocked: false, findings: [] },
      batch_findings: [],
      stock_warnings: [],
      totals: { total_with_tax: "2390.62", tax: "275.03", amount_without_tax: "2115.59" },
      invoice: { serial: "INV20260731001", lines: [] },
      safety_boundary: "严禁自动点击开具",
    };
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
      urls.push(url);
      const body = init.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init.method ?? "GET", body });
      if (url.includes("/invoicing-package/preview")) return response(mockPackage);
      if (url.includes("/ledger?")) return response({
        company_id:"co_cost", pricing_date:new URL(url, "http://test").searchParams.get("pricing_date"), view:"reference", remote:false,
        stock_revision:2, source_revision:"src_rev_1", total:1, complete:true, page:1, items:[{...makeRow(), sources:[],
          history:{invoices:[]}, reference_gross_price:"183.06"}] });
      if (url.includes("/buyers")) return response({buyers:[]});
      if (url.includes("/pending-batches")) return response({company_id:"co_cost",batches:[]});
      if (url.includes("/stock-invoicing")) return response(makeView({ unacknowledged_alerts: [] }));
      return response({
        company_id: "co_cost", pricing_date: "2026-07-31", revision: "r1", rules_revision: 0,
        rules: {}, legacy_migrated: [], customers: [], default_markup_percent: "8",
        items: [{
          key: KEY_A, name: "螺纹钢", spec: "12E", unit: "吨", quantity: "20", category_key: "钢材\u001f吨", account_code: "",
          closing_quantity: "12", closing_amount: "2064.00", closing_weighted_unit_cost: "172",
          historical_average_unit_cost: "150", latest_purchase_unit_cost: "200", latest_purchase_date: "2026-07-02",
          cost_tax_basis: "不含税", output_tax_rate_percent: "13", legacy_markup_percent: null, legacy_state: null,
          v1_reference: { cost_unit_price: "150.00", net_unit_price: "162.00", gross_unit_price: "183.06", markup_percent: "8", cost_basis: "不含税", basis: "historical_average" },
          manual_issued_snapshot: { source: "manual_snapshot", quantity: null, net_amount: null, tax_amount: null, gross_amount: null },
          actual_issued: null, issued: { source: "manual_snapshot", quantity: null, net_amount: null, tax_amount: null, gross_amount: null }, warnings: [],
        }],
        complete: true, warnings: [], basis_label: "", sources: {},
        book_reconciliation: { state: "needs_review", message: "", missing_months: [], items: [] },
      });
    }));

    const wrapper = mount(CompanyCostsV2, {
      props: { company },
      global: { plugins: [createPinia()], stubs: { teleport: true } },
    });
    await flushPromises();
    expect(wrapper.find('[aria-label="开票参考"]').exists()).toBe(true);
    expect(wrapper.text()).toContain("含税 183.06");
    // Secondary workflow groups remain lazy until opened.
    expect(wrapper.find('[aria-label="定价规则"]').exists()).toBe(false);
    expect(wrapper.find('[aria-label="毛利分析"]').exists()).toBe(false);

    // Select row A and launch AUTO-05 pre-issuance modal directly from main table.
    await wrapper.get('[aria-label="勾选开票 螺纹钢 12E"]').setValue(true);
    await button(wrapper, "待开票清单").trigger("click");
    await button(wrapper, "单票高级预检").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("开票合规预检、任务包与官方模板填充");
    await wrapper.get('[aria-label="购买方名称"]').setValue("合成买方甲");
    await wrapper.get('[aria-label="购买方纳税人识别号"]').setValue("91320000000000001X");
    await wrapper.get('[aria-label="当月可用发票额度"]').setValue("50000");
    await wrapper.get('[aria-label="税收分类编码 1"]').setValue("1060201070000000000");
    await button(wrapper, "运行合规预检 & 生成任务包").trigger("click");
    await flushPromises();
    const previewCall = calls.find(c => c.url.includes("/invoicing-package/preview"))!;
    expect(previewCall.body!.buyer_name).toBe("合成买方甲");
    expect(wrapper.text()).toContain("通过（可导出/交付）");
    expect(wrapper.text()).toContain("复制 Agent 任务包 JSON");
    expect(wrapper.text()).toContain("选择空白官方模板并填充下载");

    expect(wrapper.find("iframe").exists()).toBe(false);
  });
});

describe("CostQuote contract price deviation (COST-05)", () => {
  it("sends optional contract_reference and displays deviation percentage without altering quote totals", async () => {
    const snap: CostSnapshot = {
      company_id: "co_cost", pricing_date: "2026-07-31", revision: "rev1", rules_revision: 1,
      rules: {}, legacy_migrated: [], customers: [], default_markup_percent: "8",
      items: [{
        key: KEY_A, name: "螺纹钢", spec: "12E", unit: "吨", quantity: "20", category_key: "钢材\u001f吨", account_code: "",
        closing_quantity: "12", closing_amount: "2064.00", closing_weighted_unit_cost: "172",
        historical_average_unit_cost: "150", latest_purchase_unit_cost: "200", latest_purchase_date: "2026-07-02",
        cost_tax_basis: "不含税", output_tax_rate_percent: "13", legacy_markup_percent: null, legacy_state: null,
        v1_reference: { cost_unit_price: "150.00", net_unit_price: "162.00", gross_unit_price: "183.06", markup_percent: "8", cost_basis: "不含税", basis: "historical_average" },
        manual_issued_snapshot: { source: "manual_snapshot", quantity: null, net_amount: null, tax_amount: null, gross_amount: null },
        actual_issued: null,
        issued: { source: "manual_snapshot", quantity: null, net_amount: null, tax_amount: null, gross_amount: null },
        warnings: [],
      }],
      complete: true, warnings: [], basis_label: "", sources: {},
      book_reconciliation: { state: "needs_review", message: "", missing_months: [], items: [] },
    };
    const quotedRow: QuoteRow = {
      key: KEY_A, name: "螺纹钢", spec: "12E", unit: "吨", cost_unit_price: "172", quantity: "2", output_tax_rate_percent: "13",
      rule: { id: "fallback", source: "fallback", scope: "company", customer: "", item_key: "", kind: "markup", value: "8", valid_from: "", valid_to: "", price_basis: "net", tax_method: "ordinary" },
      overridden_rules: [], net_unit_price: "185.76", gross_unit_price: "209.91",
      net_amount: "371.52", tax_amount: "48.30", gross_amount: "419.82",
      markup_percent: "8", gross_margin_percent: "7.407407", state: "priced", warnings: [],
      steps: ["合同含税单价对照：当前含税单价 209.91 vs 合同价 200.00，差额 +9.91（偏差 +4.96%，仅作核对提示，不改报价金额）"],
      contract_reference: { unit_price: "200.00", price_basis: "gross", compared_unit_price: "209.91", difference_unit_price: "9.91", deviation_percent: "4.96" },
    };

    const calls = backend(() => response({ items: [quotedRow] }));
    const wrapper = mount(CostQuote, { props: { company, snapshot: snap, busy: false }, ...stubs });
    await wrapper.get('[aria-label="搜索品目"]').setValue("螺纹");
    await button(wrapper, "螺纹钢").trigger("click");
    await wrapper.get('[aria-label="数量 1"]').setValue("2");
    await wrapper.get('[aria-label="启用合同价对照 1"]').setValue(true);
    await wrapper.get('[aria-label="合同单价 1"]').setValue("200");
    await button(wrapper, "试算报价").trigger("click");
    await flushPromises();

    expect(calls[0]!.body).toEqual({
      revision: "rev1",
      pricing_date: "2026-07-31",
      customer: "",
      lines: [{ key: KEY_A, quantity: "2", contract_reference: { unit_price: "200", price_basis: "gross" } }],
    });
    expect(wrapper.text()).toContain("合同含税 200.00 · 偏差 +4.96%");
  });
});
