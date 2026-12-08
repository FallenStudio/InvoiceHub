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

  it("renders WorkspaceDocuments batch handoff, existing-file modal, and outbound provisional guard", async () => {
    const calls: string[] = [];
    sessionStorage.setItem(
      "invoicehub.inbound-selection",
      JSON.stringify({ version: 1, created_at: Date.now(), target_id: "t1", items: [{ invoice_key: "0", source_path: "/synthetic/a.pdf" }] }),
    );
    useModulesStore().open("documents", "/documents?batch=inbound");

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

    const wrapper = mount(WorkspaceDocuments, { props: { active: true }, attachTo: document.body });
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
