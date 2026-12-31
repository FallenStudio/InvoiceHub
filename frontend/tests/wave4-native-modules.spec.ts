import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import BookkeepingMapping from "../src/components/BookkeepingMapping.vue";
import BookkeepingSetup from "../src/components/BookkeepingSetup.vue";
import CompanyProjects from "../src/components/CompanyProjects.vue";
import WorkspaceConsistency from "../src/components/WorkspaceConsistency.vue";
import WorkspaceDocuments from "../src/components/WorkspaceDocuments.vue";
import WorkspaceOcr from "../src/components/WorkspaceOcr.vue";
import type { Company } from "../src/api/types";
import { useCompaniesStore } from "../src/stores/companies";
import { useModulesStore } from "../src/stores/modules";

const COMPANY: Company = {
  id: "co_1",
  name: "测试公司",
  root_dir: "/synthetic/co_1",
  root_path: "/synthetic/co_1",
  root_status: "present",
  subdirs: [
    { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/synthetic/co_1/成本发票", status: "present" },
  ],
  missing_subdir_count: 0,
  taxpayer_periods: [],
  current_taxpayer_type: "general",
  current_taxpayer_label: "一般纳税人",
  monitored: true,
  monitored_subdir_key: "cost_invoice_dir",
};

function jsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}

let cleanups: (() => void)[] = [];

beforeEach(() => {
  setActivePinia(createPinia());
  cleanups = [];
  sessionStorage.clear();
  localStorage.clear();
});

afterEach(() => {
  cleanups.forEach((fn) => fn());
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("Wave 4 native Vue modules", () => {
  it("renders WorkspaceOcr, selects candidate file, extracts text, and navigates to #ocr", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        if (url === "/api/v1/preferences") return jsonResponse({ ok: true, preferences: { ocr_candidate_dir: "/synthetic/ocr" } });
        if (url === "/api/v1/ocr/settings" && (init?.method ?? "GET") === "GET") {
          return jsonResponse({ ok: true, provider_mode: "paddle_self_hosted", endpoint_url: "http://127.0.0.1:8866/ocr", token_configured: true, cloud_consent_acknowledged: false, enabled_companies: [] });
        }
        if (url === "/api/v1/ocr/settings" && init?.method === "PUT") {
          return jsonResponse({ ok: true, ready: true, token_configured: true, message: "OCR 已保存" });
        }
        if (url === "/api/v1/ocr/service-status") return jsonResponse({ ok: true, running: true, status: "ready", message: "服务就绪" });
        if (url === "/api/v1/companies") return jsonResponse({ ok: true, companies: [COMPANY] });
        if (url === "/api/v1/ocr/list-files") return jsonResponse({ ok: true, items: [{ name: "scan.png", path: "/synthetic/ocr/scan.png", suffix: ".png", size: "12 KB" }] });
        if (url === "/api/v1/ocr/extract-text") {
          return jsonResponse({
            ok: true,
            text: "发票号码 12345678",
            confidence: 0.96,
            invoice_fields: { invoice_number: "12345678", amount: "113.00" },
          });
        }
        return jsonResponse({});
      }),
    );

    const wrapper = mount(WorkspaceOcr, { props: { active: true } });
    cleanups.push(() => wrapper.unmount());
    await flushPromises();

    expect(wrapper.text()).toContain("scan.png");
    await wrapper.get("tbody tr").trigger("click");
    const extractBtn = wrapper.findAll("button").find((b) => b.text() === "识别")!;
    await extractBtn.trigger("click");
    await flushPromises();
    expect((wrapper.get("textarea").element as HTMLTextAreaElement).value).toContain("发票号码 12345678");
    expect(wrapper.text()).toContain("96.0%");

    const navBtn = wrapper.findAll("button").find((b) => b.text().includes("前往设置"))!;
    await navBtn.trigger("click");
    expect(wrapper.emitted("navigate")).toEqual([["/settings#ocr"]]);
  });

  it("renders WorkspaceConsistency, filters mismatches, and opens detail modal", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.startsWith("/api/v1/consistency-report")) {
          const only = url.includes("only_mismatch=true");
          return jsonResponse({
            ok: true,
            stats: { total_groups: 2, consistent_groups: 1, inconsistent_groups: 1 },
            groups: only
              ? [{
                  invoice_number: "99990000",
                  formats: ["PDF", "OFD"],
                  file_count: 2,
                  consistent: false,
                  mismatch_fields: [{ field: "金额", values: ["100.00", "200.00"] }],
                  items: [{ invoice_key: "0", file_type: "PDF", file_name: "inv.pdf", invoice_number: "99990000", classification_status: "ok", amount: "100.00" }],
                }]
              : [{ invoice_number: "11110000", formats: ["PDF"], file_count: 2, consistent: true, mismatch_fields: [], items: [] }],
          });
        }
        if (url === "/api/v1/invoices/0") {
          return jsonResponse({ item: { invoice_key: "0", invoice_number: "99990000", amount: "100.00", source_file: "inv.pdf" } });
        }
        return jsonResponse({});
      }),
    );

    const wrapper = mount(WorkspaceConsistency, { props: { active: true, recovery: false }, attachTo: document.body });
    cleanups.push(() => wrapper.unmount());
    await flushPromises();
    expect(wrapper.text()).toContain("11110000");

    await wrapper.get('input[type="checkbox"]').setValue(true);
    await flushPromises();
    expect(wrapper.text()).toContain("99990000");
    await wrapper.get("tbody button.link").trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("发票详情 · inv.pdf");
  });

  it("renders company-wide WorkspaceConsistency with pending invoice review and bank consistency checks", async () => {
    let bankOverride: (Record<string, unknown> & { issues: unknown[] }) | undefined;
    const company = {
      id: "co_1",
      name: "一致性测试公司",
      root_dir: "/synthetic/co_1",
      root_path: "/synthetic/co_1",
      root_status: "present" as const,
      subdirs: [],
      missing_subdir_count: 0,
      taxpayer_periods: [],
      current_taxpayer_type: "general" as const,
      current_taxpayer_label: "一般纳税人",
      monitored: false,
      monitored_subdir_key: null,
    };
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        if (url.startsWith("/api/v1/companies/co_2/consistency")) return jsonResponse({ detail: "报告暂不可用" }, 503);
        if (url.startsWith("/api/v1/companies/co_1/consistency")) {
          return jsonResponse({
            ok: true,
            company_id: "co_1",
            company_name: "一致性测试公司",
            only_issues: false,
            summary: {
              pending_invoice_count: 1,
              needs_review_invoice_count: 1,
              ledger_incomplete_count: 1,
              format_group_total: 1,
              format_consistent_count: 0,
              format_mismatch_count: 1,
              bank_state: "ok",
              bank_checks_ok: false,
              bank_issue_count: bankOverride?.issues.length ?? 2,
              bank_error_count: bankOverride ? 0 : 1,
              bank_warning_count: bankOverride ? 0 : 1,
              bank_unrecognized_count: bankOverride ? 0 : 1,
              misfiled_period_count: 0,
              stale_directory_count: 1,
              total_attention_count: 4,
            },
            pending_invoices: [
              {
                dir_key: "issued_invoice_dir",
                dir_label: "开具发票",
                target_id: "t_out",
                remote: false,
                editable: true,
                severity: "error",
                invoice_key: "0",
                source_file: "out.xml",
                source_path: "/synthetic/co_1/开具发票/out.xml",
                file_type: "xml",
                invoice_number: "253220000000077700002",
                invoice_date: "2026-11-15",
                seller: "一致性测试公司",
                buyer: "客户B",
                amount: "1130.00",
                pretax_amount: "",
                tax_amount: "",
                tax_rate: "13%",
                invoice_type: "",
                business_type: "",
                classification_status: "needs_review",
                classification_issue: "未识别发票大类",
                status: "待核对",
                has_manual_override: false,
                review_reasons: ["未识别发票大类"],
                ledger_warnings: ["缺少除税价或税金（公司总览与账簿暂不计入）"],
                detail_url: "",
              },
            ],
            format_groups: [],
            directory_health: [],
            bank_consistency: {
              dir_key: "bank_flow_dir",
              dir_label: "银行流水",
              remote: false,
              state: "ok",
              message: "",
              checks_ok: false,
              checks: [{ code: "continuity", ok: false, message: "2026-10 缺少对账单" }],
              accounts: [
                {
                  account_no: "622200001234",
                  account_name: "一致性测试公司",
                  bank_name: "测试银行",
                  label: "测试银行 尾号1234",
                  first_month: "2026-09",
                  last_month: "2026-11",
                  periods: [
                    { period: "2026-10", opening: null, inflow: "0.00", outflow: "0.00", closing: null, rows: 0, missing_months: ["2026-10"], ok: false },
                  ],
                  totals: { opening: "1000.00", inflow: "500.00", outflow: "0.00", closing: "1500.00", rows: 1, missing_months: ["2026-10"], ok: false },
                },
              ],
              sources: { statements: 2, receipts: 0, unrecognized: [{ file: "未知.csv", reason: "未识别版式" }] },
              file_count: 3,
              recognition_complete: true,
              layout_error: "",
              unrecognized_files: [{ name: "未知.csv", file_ref: "ref1", message: "未识别版式" }],
              unavailable_files: [],
              broken_chain_files: [],
              issues: [
                { level: "错误", code: "ROW_BALANCE_MISMATCH", category: "balance", message: "第 1 行余额不符", dir_key: "bank_flow_dir", file_name: "2026-09.pdf" },
                { level: "警告", code: "UNRECOGNIZED_FILE", category: "unrecognized", message: "未知.csv：未识别银行版式", dir_key: "bank_flow_dir", file_name: "未知.csv" },
              ],
              stats: { issue_count: 2, error_count: 1, warning_count: 1, notice_count: 0, unrecognized_count: 1, account_count: 1 },
              ...bankOverride,
            },
            period_checks: [{ dir_key: "bank_flow_dir", dir_label: "银行流水", mismatched: 0, outside: 1, items: [], error: "" }],
          });
        }
        return jsonResponse({ ok: true });
      }),
    );

    const wrapper = mount(WorkspaceConsistency, {
      props: { active: true, recovery: false, company },
      attachTo: document.body,
    });
    cleanups.push(() => wrapper.unmount());
    await flushPromises();

    // Default tab lands on pending invoices and shows exact missing reason
    expect(wrapper.text()).toContain("253220000000077700002");
    expect(wrapper.text()).toContain("未识别发票大类");
    const directories = wrapper.get(".consistency-kpi-btn:last-child");
    expect(directories.classes()).toContain("is-alert");
    expect(directories.findAll(".consistency-dir-counts > span").map((item) => item.text())).toEqual(["0错放属期文件", "1待核实目录"]);
    await directories.trigger("click");
    expect(wrapper.text()).toContain("1 个文件所在目录未标明属期");
    expect(wrapper.text()).not.toContain("未发现放错属期文件");
    await wrapper.get(".consistency-kpi-btn:first-child").trigger("click");

    // Clicking "核对" opens the split-pane InvoiceManualEditModal
    await wrapper.get("button.consistency-act-btn").trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("发票核对与手工修订");
    const closeBtn = document.body.querySelector<HTMLButtonElement>('[role="dialog"] button.ws-modal__x');
    closeBtn?.click();
    await flushPromises();

    // Switching to "银行流水一致性" shows categorized issues & monthly conservation gap
    const bankTab = wrapper.findAll('[role="tab"]').find((b) => b.text().includes("银行流水一致性"))!;
    await bankTab.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("余额断链");
    expect(wrapper.text()).toContain("第 1 行余额不符");
    expect(wrapper.text()).toContain("缺 2026-10 对账单");
    expect(wrapper.text()).toContain("未知.csv");
    expect(calls.some((c) => c.startsWith("GET /api/v1/companies/co_1/consistency"))).toBe(true);
    const bankPanel = () => wrapper.get('[aria-label="银行流水一致性核查"]');
    expect(bankPanel().text()).toContain("校验未通过");
    const reloadBank = async (overrides: Record<string, unknown>) => {
      bankOverride = {
        checks_ok: true, checks: [], issues: [], unrecognized_files: [], accounts: [],
        stats: { error_count: 0, warning_count: 0, notice_count: 0 },
        ...overrides,
      };
      await wrapper.get(".ws-row-actions button").trigger("click");
      await flushPromises();
    };
    await reloadBank({ state: "no_statements" });
    expect(bankPanel().text()).toContain("尚未识别到对账单");
    expect(wrapper.text()).not.toContain("校验一致");
    await reloadBank({ recognition_complete: false });
    expect(bankPanel().text()).toContain("部分文件待识别");
    expect(bankPanel().find(".banner--ok").exists()).toBe(false);
    await reloadBank({ stats: { notice_count: 1 }, issues: [{ level: "提示", message: "整月资料待确认" }] });
    expect(bankTab.text()).toContain("（1）");
    await wrapper.get('input[type="checkbox"]').setValue(true);
    await flushPromises();
    expect(bankPanel().text()).toContain("取消“仅看异常与差异”可查看提示");
    expect(bankPanel().find(".banner--ok").exists()).toBe(false);
    await reloadBank({});
    expect(bankPanel().get(".banner--ok").text()).toContain("已识别对账单未发现校验异常");
    await wrapper.setProps({ company: { ...company, id: "co_2" } });
    await flushPromises();
    expect(wrapper.find(".consistency-kpis").exists()).toBe(false);
    expect(wrapper.find('[role="alert"]').exists()).toBe(true);
  });

  it("renders WorkspaceDocuments batch handoff, existing-file modal, and outbound provisional guard", async () => {
    const calls: string[] = [];
    const companies = useCompaniesStore();
    companies.list = {
      ok: true,
      revision: 1,
      monitored_company_id: "co_1",
      target_id: "t1",
      watch_dir: "/synthetic/co_1/成本发票",
      companies: [
        {
          id: "co_1",
          name: "测试公司",
          root_dir: "/synthetic/co_1",
          root_path: "/synthetic/co_1",
          root_status: "present",
          monitored: true,
          monitored_subdir_key: "cost_invoice_dir",
          missing_subdir_count: 0,
          taxpayer_periods: [],
          current_taxpayer_type: "general",
          current_taxpayer_label: "一般纳税人",
          subdirs: [
            { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: "/synthetic/co_1/成本发票", status: "present" },
          ],
        },
      ],
    };
    companies.selectCompany("co_1");
    sessionStorage.setItem(
      "invoicehub.inbound-selection",
      JSON.stringify({ version: 1, created_at: Date.now(), target_id: "t1", items: [{ invoice_key: "0", source_path: "/synthetic/a.pdf" }] }),
    );
    useModulesStore().inbound = { companyId: "co_1", targetId: "t1", generation: companies.contextGeneration, token: 1 };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        if (url === "/api/v1/preferences") return jsonResponse({ ok: true, preferences: { document_export_existing_strategy: "prompt" } });
        if (url.startsWith("/api/v1/documents/state")) {
          return jsonResponse({
            ok: true,
            target_id: "t1",
            watch_dir: "/synthetic/co_1/成本发票",
            selection_only: true,
            outbound_invoice_dir: "/synthetic/co_1/开具发票",
            recent_outbound_invoice_dirs: [],
            defaults: { inbound: { 采购员: "张三" }, outbound: { 收货单位: "乙客户" } },
            inbound_invoices: [{ invoice_number: "12345678", seller: "甲供" }],
            outbound_invoices: [{ invoice_number: "87654321", seller: "测试公司" }],
            index: { state: "ready", total: 2 },
          });
        }
        if (url === "/api/v1/documents/inbound/selection") {
          return jsonResponse({
            ok: true,
            record_count: 1,
            invoice_count: 1,
            items: [{ invoice_number: "12345678", seller: "甲供", row_count: 1, total_with_tax: "113.00", ready: true, selection: {} }],
          });
        }
        if (url.startsWith("/api/v1/documents/inbound/preview")) {
          return jsonResponse({
            invoice_number: "12345678",
            invoice_date: "2026-06-01",
            supplier: "甲供",
            total_with_tax: "113.00",
            total_with_tax_upper: "壹佰壹拾叁元整",
            layout: { column_widths: [8, 18, 12, 8, 10, 10, 12, 10, 8, 10], minimum_rows: 1 },
            rows: [{ item_name: "测试品", amount: "100.00" }],
          });
        }
        if (url === "/api/v1/documents/inbound/export-status") {
          return jsonResponse({ ok: true, exists: true, folder_path: "/synthetic/out", path: "/synthetic/out/12345678.xlsx" });
        }
        if (url.startsWith("/api/v1/documents/outbound/preview")) {
          return jsonResponse({
            invoice_number: "87654321",
            provisional: true,
            layout: { column_widths: [8, 18, 12, 8, 10, 10, 12, 10], minimum_rows: 1 },
            rows: [{ index: 1, item_name: "销项品" }],
          });
        }
        if (url === "/api/v1/documents/outbound/export-status") return jsonResponse({ ok: true, exists: false });
        return jsonResponse({});
      }),
    );

    const wrapper = mount(WorkspaceDocuments, {
      props: { active: true, companyId: "co_1", dirKey: "cost_invoice_dir", targetId: "t1" },
      attachTo: document.body,
    });
    cleanups.push(() => wrapper.unmount());
    await flushPromises();
    expect(wrapper.text()).toContain("批量开具入库单");
    expect(wrapper.text()).toContain("12345678");

    // Select inbound invoice and click export -> should open existing-file WsModal
    await wrapper.get('[aria-label="入库单发票选择"] select').setValue("12345678");
    await flushPromises();
    const exportBtn = wrapper.findAll("button").find((b) => b.text() === "导出入库单")!;
    await exportBtn.trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("入库单已导出");
    await (document.body.querySelector(".ws-modal button.ghost") as HTMLButtonElement).click();
    await flushPromises();

    // Switch to outbound tab -> provisional preview disables export button
    await wrapper.findAll('[role="tab"]')[1]!.trigger("click");
    await flushPromises();
    await wrapper.get('[aria-label="出库单发票选择"] select').setValue("87654321");
    await flushPromises();
    const outExportBtn = wrapper.findAll("button").find((b) => b.text() === "导出出库单")!;
    expect(outExportBtn.attributes("disabled")).toBeDefined();
  });

  it("enforces preview-before-save in BookkeepingMapping and WsModal migration confirm in BookkeepingSetup", async () => {
    const calls: { url: string; body?: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const body = init?.body ? JSON.parse(String(init.body)) : undefined;
        calls.push({ url, body });
        if (url === "/api/v1/bookkeeping/mapping-rules" && (init?.method ?? "GET") === "GET") {
          return jsonResponse({ ok: true, mapping_revision: 3, rules_version: "v2", items: [] });
        }
        if (url === "/api/v1/bookkeeping/mapping-rules/preview") {
          return jsonResponse({ ok: true, impact_hash: "imp_123", affected_posting_keys: ["k1"], locked_posting_keys: [] });
        }
        if (url === "/api/v1/bookkeeping/mapping-rules" && init?.method === "POST") {
          return jsonResponse({ ok: true, recompute: { changed: ["k1"], locked_conflicts: [] } });
        }
        if (url.startsWith("/api/v1/bookkeeping/accounts")) {
          return jsonResponse({ items: [{ code: "1405", name: "库存商品", required_aux_dimensions: ["project"] }, { code: "2202", name: "应付账款", required_aux_dimensions: [] }] });
        }
        if (url.startsWith("/api/v1/bookkeeping/aux-values")) {
          return jsonResponse({ items: [{ value_id: "p1", code: "P1", name: "滨江项目", dimension: "project", enabled: true }] });
        }
        if (url === "/api/v1/bookkeeping/setup") {
          return jsonResponse({
            ok: true,
            company_id: "co_1",
            profile_revision: 1,
            profile_sha256: "psha",
            mapping_revision: 3,
            store_revision: 4,
            rules_version: "v2",
            account_catalog: { count: 2, sha256: "asha" },
            aux_catalog: { count: 1, sha256: "xsha" },
            migration: { migration_required: true, source_sha256: "oldsha", source_revision: 2 },
            mapping_migration: { migration_required: false },
          });
        }
        if (url === "/api/v1/bookkeeping/state") {
          return jsonResponse({ ok: true, available: true, company_dir: "/synthetic/co_1" });
        }
        if (url === "/api/v1/bookkeeping/migration/preview") {
          return jsonResponse({ ok: true, migration_required: true, source_sha256: "oldsha", source_revision: 2, preview_hash: "ph_1", mappings: [1], conflicts: [] });
        }
        if (url === "/api/v1/bookkeeping/migration/apply") {
          return jsonResponse({ ok: true, store_revision: 5 });
        }
        return jsonResponse({});
      }),
    );

    const mapWrap = mount(BookkeepingMapping, { props: { company: COMPANY, active: true } });
    cleanups.push(() => mapWrap.unmount());
    await flushPromises();

    // Select debit account -> aux field for "project" appears dynamically
    const selects = mapWrap.findAll("select");
    await selects[2]!.setValue("1405");
    await selects[3]!.setValue("2202");
    await flushPromises();
    expect(mapWrap.find('[aria-label="辅助核算 project"]').exists()).toBe(true);

    const saveRuleBtn = mapWrap.findAll("button").find((b) => b.text() === "保存规则")!;
    expect(saveRuleBtn.attributes("disabled")).toBeDefined();
    await mapWrap.findAll("button").find((b) => b.text() === "预览影响")!.trigger("click");
    await flushPromises();
    expect(saveRuleBtn.attributes("disabled")).toBeUndefined();

    // Editing seller invalidates preview_hash and disables save again
    await mapWrap.find('input[type="text"]').setValue("新销方");
    await flushPromises();
    expect(saveRuleBtn.attributes("disabled")).toBeDefined();

    // Re-preview and submit
    await mapWrap.findAll("button").find((b) => b.text() === "预览影响")!.trigger("click");
    await flushPromises();
    await mapWrap.get("form").trigger("submit.prevent");
    await flushPromises();
    const postCall = calls.find((c) => c.url === "/api/v1/bookkeeping/mapping-rules" && c.body);
    expect((postCall?.body as { impact_hash?: string }).impact_hash).toBe("imp_123");

    // Setup view: migration preview -> WsModal confirm -> apply
    const setupWrap = mount(BookkeepingSetup, { props: { company: COMPANY, active: true }, attachTo: document.body });
    cleanups.push(() => setupWrap.unmount());
    await flushPromises();
    await setupWrap.findAll("button").find((b) => b.text() === "预览")!.trigger("click");
    await flushPromises();
    await setupWrap.findAll("button").find((b) => b.text() === "执行迁移")!.trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("确认执行凭证状态迁移");
    await (document.body.querySelector(".ws-modal button.primary") as HTMLButtonElement).click();
    await flushPromises();
    const applyCall = calls.find((c) => c.url === "/api/v1/bookkeeping/migration/apply");
    expect((applyCall?.body as { preview_hash?: string; confirm?: boolean }).preview_hash).toBe("ph_1");
  });

  it("opens Project Rename History & Alias Removal modal in CompanyProjects", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        if (url.includes("/aliases/remove")) {
          return jsonResponse({ ok: true, from_name: "旧项", to_name: "新项", assignments_revision: 4, aliases: {}, rename_history: [] });
        }
        return jsonResponse({
          ok: true,
          basis_label: "票面口径",
          assignments_revision: 3,
          projects: [],
          project_names: ["新项"],
          aliases: { 旧项: "新项" },
          rename_history: [{ id: "h1", action: "rename", from_name: "旧项", to_name: "新项", renamed_at: "2026-12-08T10:00:00", manual_updated: 1, remark_count: 2, service_costs_updated: 0 }],
          unassigned_invoices: [],
          manual_invoices: [],
          warnings: [],
          checks: [],
          checks_ok: true,
        });
      }),
    );

    const wrapper = mount(CompanyProjects, { props: { company: COMPANY }, attachTo: document.body });
    cleanups.push(() => wrapper.unmount());
    await flushPromises();

    const histBtn = wrapper.findAll("button").find((b) => b.text().includes("重命名历史与映射"))!;
    expect(histBtn.text()).toContain("1");
    await histBtn.trigger("click");
    await flushPromises();
    expect(document.body.textContent).toContain("旧项");
    expect(document.body.textContent).toContain("2026-12-08T10:00:00");

    await (document.body.querySelector('.ws-modal button.ghost') as HTMLButtonElement).click();
    await flushPromises();
    expect(calls.some((c) => c.includes("/aliases/remove"))).toBe(true);
  });
});
