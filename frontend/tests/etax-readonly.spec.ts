import { DOMWrapper, flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../src/api/client";
import {
  etaxErrorMessage,
  hasDuplicateJsonKeys,
  parseOfflineSnapshotsJson,
  type EtaxSnapshots,
  type EtaxState,
} from "../src/api/etaxReadonly";
import type { Company } from "../src/api/types";
import AutomationEtaxReadonlyView from "../src/components/AutomationEtaxReadonlyView.vue";

const FP_A = "a".repeat(64);
const FP_B = "b".repeat(64);
const SELLER_HASH = "c".repeat(64);
const PREVIEW_HASH = "d".repeat(64);
const RECEIPT_KEY = "e".repeat(64);
const DECL_REV_1 = "1".repeat(64);
const DECL_REV_2 = "2".repeat(64);
const INV_NO = "10000000000000000001";

function jsonResp(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function localCompany(id = "co_local", name = "合成测试公司"): Company {
  return {
    id,
    name,
    root_dir: `/tmp/${id}`,
    root_path: `/tmp/${id}`,
    root_status: "present",
    monitored: true,
    monitored_subdir_key: "cost_invoice_dir",
    current_taxpayer_type: "general",
    current_taxpayer_label: "一般纳税人",
    taxpayer_periods: [],
    missing_subdir_count: 0,
    subdirs: [
      { key: "cost_invoice_dir", label: "成本发票", relative_path: "成本发票", path: `/tmp/${id}/成本发票`, status: "present" },
    ],
  };
}

function sampleSnapshots(): EtaxSnapshots {
  return {
    taxpayer_profile: {
      period: "2026-06",
      taxpayer_type: "general",
      tax_types: ["增值税"],
      qualifications: [],
      credit_grade: "B",
      filing_window: "2026年6月申报期",
      todos: [{ item: "本期应申报增值税", period: "2026-06", deadline: null }],
    },
    abnormal_invoices: [
      {
        period: "2026-06",
        invoice_number: INV_NO,
        invoice_date: "2026-06-30",
        seller_hash: SELLER_HASH,
        amount: "100.00",
        tax: "13.00",
        reason: "走逃失联企业开具异常凭证",
        resolved: false,
      },
    ],
    prefiling_form: {
      period: "2026-06",
      tax_type: "vat",
      output_sales: "100.00",
      output_tax: "13.01",
      input_amount: "100.00",
      input_tax: "13.00",
      deductible_tax: "13.00",
      transfer_out: null,
      opening_credit: "0",
      closing_credit: null,
      payable: null,
    },
    postfiling_receipts: {
      period: "2026-06",
      taxes: {
        vat: { declared: "5.10", paid: "0", refunded: "1.00", receipt_id: "R202606001" },
      },
      social: [
        {
          insurance: "合成养老保险",
          unit: { due: "1.25", rate: "0.01" },
          personal: { due: "0.50" },
          total: "1.75",
        },
      ],
      financial_receipts: ["2026-06 财务报表回执"],
      income_certificates: ["2026-06 企税计税凭证"],
    },
    credit_quota: {
      period: "2026-06",
      available: "19.99",
      total: "20.00",
    },
  };
}

function guardrailsPayload() {
  return {
    ok: true,
    matrix: {
      green: { "/loginb/": "信用、征期" },
      yellow: ["蓝红字草稿"],
      red: ["发件邮箱授权码", "税费缴纳"],
    },
    blacklist: ["确认", "提交", "申报"],
    forbidden: ["发件邮箱授权码", "开用票授权管理"],
  };
}

function activeDialog(): DOMWrapper<Element> {
  const el = document.body.querySelector('[role="dialog"]');
  if (!el) throw new Error("expected open WsModal dialog");
  return new DOMWrapper(el);
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("etaxReadonly offline parser and zero-echo error mapping", () => {
  it("detects duplicate keys, raw numbers, unknown kinds, and accepts strict decimal strings", () => {
    expect(hasDuplicateJsonKeys('{"a":"1","a":"2"}')).toBe(true);
    expect(hasDuplicateJsonKeys('{"a":"{\\"x\\":1,\\"x\\":2}","b":"ok"}')).toBe(false);

    expect(() => parseOfflineSnapshotsJson('{"credit_quota":{"period":"2026-06","available":10,"total":"20"}}')).toThrow(/十进制文本/);
    expect(() => parseOfflineSnapshotsJson('{"credit_quota":{"period":"2026-06","available":"10","available":"11"}}')).toThrow(/重复键/);
    expect(() => parseOfflineSnapshotsJson('{"unknown_kind":{}}')).toThrow(/不受支持的快照类别/);
    expect(() => parseOfflineSnapshotsJson('{"snapshots":{"credit_quota":{"period":"2026-06","available":"10","total":"20"}},"password":"x"}')).toThrow(/仅允许包含 snapshots/);

    const okDirect = parseOfflineSnapshotsJson(JSON.stringify({ credit_quota: { period: "2026-06", available: "10.00", total: "20.00" } }));
    expect(okDirect.kinds).toEqual(["credit_quota"]);
    const okWrapped = parseOfflineSnapshotsJson(JSON.stringify({ snapshots: { credit_quota: { period: "2026-06", available: "10.00", total: "20.00" } } }));
    expect(okWrapped.kinds).toEqual(["credit_quota"]);
  });

  it("maps backend error codes without echoing any submitted secret", () => {
    const err = new ApiError("raw-detail-PRIVATE-SECRET", 422, "ETAX_FORBIDDEN");
    const msg = etaxErrorMessage(err);
    expect(msg).toContain("安全护栏");
    expect(msg).not.toContain("PRIVATE-SECRET");
    expect(etaxErrorMessage(new ApiError("x", 409, "ETAX_IDENTITY_SWITCHED"))).toContain("身份已切换");
    expect(etaxErrorMessage(new ApiError("x", 409, "ETAX_RECOVERY_REQUIRED"))).toContain(".电税回写中.json");
  });
});

describe("BE-P4-06 / AUTO-04 local e-tax readonly frontend workbench", () => {
  it("shows selection notice without company, isolates company switches, and blocks remote server-bound company", async () => {
    let resolveA!: (r: Response) => void;
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/v1/etax/guardrails") return jsonResp(guardrailsPayload());
      if (url.includes("/companies/co_a/etax/state")) {
        return await new Promise<Response>((resolve) => { resolveA = resolve; });
      }
      if (url.includes("/companies/co_b/etax/state")) {
        return jsonResp({ ok: true, version: 1, revision: 3, subject_fingerprint: FP_B, snapshots: {}, applied_previews: [] });
      }
      throw new Error(`unexpected fetch: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const pinia = createPinia();
    setActivePinia(pinia);

    const view = mount(AutomationEtaxReadonlyView, {
      attachTo: document.body,
      global: { plugins: [pinia] },
    });
    await flushPromises();
    expect(view.text()).toContain("本模块永久不做自动正式申报");
    expect(view.text()).toContain("请从左侧选择一家本地公司");
    expect(view.text()).toContain("只读安全护栏说明");
    expect(view.text()).not.toContain("BE-P4-06");
    expect(view.text()).not.toContain("本地后端已接入");

    // Remote server-bound company never touches /etax/state.
    await view.setProps({ company: { ...localCompany("co_remote", "远程公司"), bound_source_roles: ["cost_invoice_dir"] } });
    await flushPromises();
    expect(view.text()).toContain("服务器来源只读");
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/companies/co_remote/etax"))).toBe(false);

    // Late response from company A must be discarded after switching to company B.
    await view.setProps({ company: localCompany("co_a", "公司甲") });
    await view.setProps({ company: localCompany("co_b", "公司乙") });
    await flushPromises();
    resolveA(jsonResp({ ok: true, version: 1, revision: 99, subject_fingerprint: FP_A, snapshots: {}, applied_previews: [] }));
    await flushPromises();
    expect(view.text()).toContain("已绑定 · 版本 3");
    expect(view.text()).not.toContain("版本 99");
    view.unmount();
  });

  it("supports subject binding, offline snapshot staging, null-safe prefiling diff with red-flag blocking, and identity-switch fuse", async () => {
    let serverState: EtaxState = {
      version: 1,
      revision: 0,
      subject_fingerprint: null,
      snapshots: {},
      applied_previews: [],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const body = init?.body ? JSON.parse(String(init.body)) : undefined;
        if (url === "/api/v1/etax/guardrails") return jsonResp(guardrailsPayload());
        if (url.endsWith("/etax/state")) return jsonResp({ ok: true, ...serverState });
        if (url.endsWith("/etax/subject/bind")) {
          if (body.identity_switched) return jsonResp({ ok: false, error: { code: "ETAX_IDENTITY_SWITCHED" } }, 409);
          const changed = serverState.subject_fingerprint !== body.subject_fingerprint;
          serverState = {
            ...serverState,
            revision: serverState.revision + 1,
            subject_fingerprint: body.subject_fingerprint,
            snapshots: changed ? {} : serverState.snapshots,
          };
          return jsonResp({ ok: true, ...serverState });
        }
        if (url.endsWith("/etax/snapshots")) {
          if (body.identity_switched) return jsonResp({ ok: false, error: { code: "ETAX_IDENTITY_SWITCHED" } }, 409);
          serverState = {
            ...serverState,
            revision: serverState.revision + 1,
            snapshots: { ...serverState.snapshots, ...body.snapshots },
          };
          return jsonResp({ ok: true, ...serverState });
        }
        if (url.endsWith("/etax/reconcile/prefiling")) {
          if (body.identity_switched) return jsonResp({ ok: false, error: { code: "ETAX_IDENTITY_SWITCHED" } }, 409);
          if (body.subject_fingerprint !== serverState.subject_fingerprint) {
            return jsonResp({ ok: false, error: { code: "ETAX_SUBJECT_FINGERPRINT_MISMATCH" } }, 409);
          }
          return jsonResp({
            ok: true,
            period: "2026-06",
            tax_type: "vat",
            fields: {
              output_sales: { prefiling_value: "100.00", book_value: "100.00", diff: "0.00", matched: true, status: "matched" },
              output_tax: { prefiling_value: "13.01", book_value: "13.00", diff: "0.01", matched: false, status: "different" },
              input_amount: { prefiling_value: "100.00", book_value: "100.00", diff: "0.00", matched: true, status: "matched" },
              input_tax: { prefiling_value: "13.00", book_value: "13.00", diff: "0.00", matched: true, status: "matched" },
              deductible_tax: { prefiling_value: "13.00", book_value: null, diff: null, matched: null, status: "needs_review" },
              transfer_out: { prefiling_value: null, book_value: null, diff: null, matched: null, status: "needs_review" },
              opening_credit: { prefiling_value: "0", book_value: null, diff: null, matched: null, status: "needs_review" },
              closing_credit: { prefiling_value: null, book_value: null, diff: null, matched: null, status: "needs_review" },
              payable: { prefiling_value: null, book_value: null, diff: null, matched: null, status: "needs_review" },
            },
            draft: null,
            draft_status: "未生成",
            deduction_blocked: true,
            risk_level: "red",
            flags: [
              {
                invoice_number: INV_NO,
                period: "2026-06",
                reason: "走逃失联企业开具异常凭证",
                cost_match: true,
                deduction_match: false,
              },
            ],
            blockers: [{ code: "ABNORMAL_INVOICE_RED_FLAG", message: "异常凭证未解除，阻断抵扣，请人工核实转出与留存证据。" }],
            warnings: [{ code: "source_stale", message: "成本发票投影已过期，请刷新后复核。" }],
            references: [
              { doc_key: "tax-abnormal-1", title: "合成异常凭证核对指引", authority_level: "A_STATUTE", effective_status: "EFFECTIVE" },
            ],
            cache_hint: "仅检索本地缓存",
            notice: "调表与正式申报完全由人工完成",
          });
        }
        return jsonResp({ ok: false, error: { code: "ETAX_INVALID" } }, 422);
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(AutomationEtaxReadonlyView, {
      props: { company: localCompany() },
      attachTo: document.body,
      global: { plugins: [pinia] },
    });
    await flushPromises();

    const abnormalKpi = () => wrapper.get(".etax-kpis").findAll(".overview-kpi")[2]!;
    expect(abnormalKpi().get("strong").text()).toBe("—");
    expect(abnormalKpi().text()).toContain("异常清单未暂存，待核对");

    // 1. Bind subject fingerprint through WsModal confirmation.
    await wrapper.get('input[placeholder*="64 位小写 hex"]').setValue(FP_A);
    await wrapper.findAll("button").find((b) => b.text() === "绑定主体指纹…")!.trigger("click");
    await flushPromises();
    const bindDlg = activeDialog();
    expect(bindDlg.text()).toContain(FP_A);
    await bindDlg.findAll("button").find((b) => b.text() === "确认绑定主体")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("已绑定 · 版本 1");

    // An explicitly staged empty list is evidence only about this snapshot.
    await wrapper.get('textarea[aria-label="离线只读快照 JSON"]').setValue('{"abnormal_invoices":[]}');
    await wrapper.findAll("button").find((b) => b.text() === "暂存离线快照")!.trigger("click");
    await flushPromises();
    expect(abnormalKpi().get("strong").text()).toBe("0");
    expect(abnormalKpi().text()).toContain("暂存清单中无未解除记录");

    // 2. Stage offline snapshots JSON.
    await wrapper.get('textarea[aria-label="离线只读快照 JSON"]').setValue(JSON.stringify(sampleSnapshots()));
    await flushPromises();
    expect(wrapper.text()).toContain("本地结构预检通过");
    await wrapper.findAll("button").find((b) => b.text() === "暂存离线快照")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("5 / 7");
    expect(wrapper.text()).toContain("未解除红灯 1 条");
    expect(abnormalKpi().get("strong").text()).toBe("1");
    expect(abnormalKpi().text()).toContain("阻断抵扣");

    // 3. Switch to Pre-filing tab and execute comparison.
    await wrapper.findAll('[role="tab"]').find((b) => b.text().includes("申报前逐栏分差"))!.trigger("click");
    await flushPromises();
    await wrapper.findAll("button").find((b) => b.text() === "执行申报前逐栏分差")!.trigger("click");
    await flushPromises();

    // Verify null-never-zero, cent diff, red flag unbypassable, local cache only, stale warning.
    const diffTable = wrapper.get('table[aria-label="申报前逐栏分差表"]').text();
    expect(diffTable).toContain("有效抵扣税额");
    expect(diffTable).toContain("未知 / 待核对");
    expect(diffTable).toContain("0.01");
    expect(diffTable).toContain("存在分差");
    expect(diffTable).toContain("红灯阻断抵扣");
    expect(wrapper.text()).toContain("异常凭证红灯阻断（不可绕过）");
    expect(wrapper.text()).toContain("合成异常凭证核对指引");
    expect(wrapper.text()).toContain("仅检索本地缓存");
    expect(wrapper.text()).toContain("成本发票投影已过期");

    // 4. Trigger identity_switched fuse -> backend returns 409, UI clears old diff & alerts.
    await wrapper.findAll('[role="tab"]').find((b) => b.text().includes("主体绑定与快照暂存"))!.trigger("click");
    const switchBox = wrapper.findAll('input[type="checkbox"]').find((cb) =>
      cb.element.parentElement?.textContent?.includes("您的身份已切换"),
    )!;
    await switchBox.setValue(true);
    await wrapper.findAll('[role="tab"]').find((b) => b.text().includes("申报前逐栏分差"))!.trigger("click");
    await wrapper.findAll("button").find((b) => b.text() === "执行申报前逐栏分差")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("主体身份已切换，已立即熔断");
    expect(wrapper.find('table[aria-label="申报前逐栏分差表"]').exists()).toBe(false);

    // 5. Rebinding subject requires warning checkbox & clears snapshots.
    await switchBox.setValue(false);
    await wrapper.findAll('[role="tab"]').find((b) => b.text().includes("主体绑定与快照暂存"))!.trigger("click");
    await wrapper.get('input[placeholder*="64 位小写 hex"]').setValue(FP_B);
    await wrapper.findAll("button").find((b) => b.text() === "更换绑定主体…")!.trigger("click");
    await flushPromises();
    const rebindDlg = activeDialog();
    const confirmBtn = rebindDlg.findAll("button").find((b) => b.text() === "确认绑定主体")!;
    expect((confirmBtn.element as HTMLButtonElement).disabled).toBe(true);
    await rebindDlg.get('input[type="checkbox"]').setValue(true);
    expect((confirmBtn.element as HTMLButtonElement).disabled).toBe(false);
    await confirmBtn.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("0 / 7");
    wrapper.unmount();
  });

  it("handles writeback preview invalidation, pure-social hint, timeout/409 read-only recovery via applied_previews, and ETAX_RECOVERY_REQUIRED lock", async () => {
    let serverState: EtaxState = {
      version: 1,
      revision: 2,
      subject_fingerprint: FP_A,
      snapshots: sampleSnapshots(),
      applied_previews: [],
    };
    let confirmMode: "timeout_applied" | "conflict_unapplied" | "recovery" = "timeout_applied";
    let socialOnlyPreview = false;
    let confirmCalls = 0;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/v1/etax/guardrails") return jsonResp(guardrailsPayload());
        if (url.endsWith("/etax/state")) {
          if (confirmMode === "recovery") {
            return jsonResp({ ok: false, error: { code: "ETAX_RECOVERY_REQUIRED" } }, 409);
          }
          return jsonResp({ ok: true, ...serverState });
        }
        if (url.endsWith("/etax/writeback/preview")) {
          return jsonResp({
            ok: true,
            tax_revision: 4,
            declaration_revision: DECL_REV_1,
            receipt: RECEIPT_KEY,
            preview_hash: PREVIEW_HASH,
            changes: socialOnlyPreview
              ? [
                  {
                    path: ["申报数据.json", "社保明细", "2026-06"],
                    before: null,
                    after: { 来源: "电税应缴明细", 单位部分: "1.25", 个人部分: "0.50", 险种明细: [{ insurance: "合成养老保险" }] },
                  },
                ]
              : [
                  { path: ["税费记录.json", "2026-06", "vat", "declared"], before: null, after: "5.10" },
                  {
                    path: ["申报数据.json", "社保明细", "2026-06"],
                    before: null,
                    after: { 来源: "电税应缴明细", 单位部分: "1.25", 个人部分: "0.50", 险种明细: [{ insurance: "合成养老保险" }] },
                  },
                ],
          });
        }
        if (url.endsWith("/etax/writeback/confirm")) {
          confirmCalls++;
          if (confirmMode === "timeout_applied") {
            serverState = { ...serverState, applied_previews: [PREVIEW_HASH] };
            throw new TypeError("network timeout");
          }
          if (confirmMode === "conflict_unapplied") {
            serverState = { ...serverState, applied_previews: [] };
            return jsonResp({ ok: false, error: { code: "ETAX_CONFLICT" } }, 409);
          }
          return jsonResp({ ok: true, receipt: RECEIPT_KEY, tax_revision: 5, declaration_revision: DECL_REV_2 });
        }
        if (url.endsWith("/etax/snapshots") && init?.method === "POST") {
          const body = JSON.parse(String(init.body));
          serverState = { ...serverState, revision: serverState.revision + 1, snapshots: { ...serverState.snapshots, ...body.snapshots } };
          return jsonResp({ ok: true, ...serverState });
        }
        return jsonResp({ ok: false, error: { code: "ETAX_INVALID" } }, 422);
      }),
    );

    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(AutomationEtaxReadonlyView, {
      props: { company: localCompany() },
      attachTo: document.body,
      global: { plugins: [pinia] },
    });
    await flushPromises();

    // Go to Writeback tab, preview, check refund disclaimer, and confirm.
    await wrapper.findAll('[role="tab"]').find((b) => b.text().includes("申报后回执回写"))!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("不会自动冲减本机记录的已缴税额");

    await wrapper.findAll("button").find((b) => b.text() === "预览本机回写变更")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).not.toContain(PREVIEW_HASH);
    expect(wrapper.text()).toContain("税费记录 · 2026-06 · 增值税 · 已申报税额");

    // Open confirm modal -> checkbox gates confirm button.
    await wrapper.findAll("button").find((b) => b.text() === "核对并确认回写…")!.trigger("click");
    await flushPromises();
    const dlg1 = activeDialog();
    const confirmBtn1 = dlg1.findAll("button").find((b) => b.text() === "确认回写本地记录")!;
    expect((confirmBtn1.element as HTMLButtonElement).disabled).toBe(true);
    await dlg1.get('input[type="checkbox"]').setValue(true);
    expect((confirmBtn1.element as HTMLButtonElement).disabled).toBe(false);
    await confirmBtn1.trigger("click");
    await flushPromises();

    // Must NOT auto-replay confirm; must lock writes and show applied_previews readback result.
    expect(confirmCalls).toBe(1);
    expect(wrapper.text()).toContain("发生冲突或结果未知，已锁定写入");
    expect(wrapper.text()).toContain("已出现在本地已应用回执中，说明回写已落盘，切勿重放");

    // Acknowledge recovery unlocks workspace.
    await wrapper.findAll("button").find((b) => b.text() === "已核对，解除写入锁定")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).not.toContain("只读恢复模式");

    // Pure-social preview discloses that 税费记录.json is untouched, then 409 conflict locks writes and reports unapplied hash.
    socialOnlyPreview = true;
    confirmMode = "conflict_unapplied";
    await wrapper.findAll("button").find((b) => b.text() === "预览本机回写变更")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("不会创建或改写税费记录.json");

    await wrapper.findAll("button").find((b) => b.text() === "核对并确认回写…")!.trigger("click");
    await flushPromises();
    const dlg2 = activeDialog();
    await dlg2.get('input[type="checkbox"]').setValue(true);
    await dlg2.findAll("button").find((b) => b.text() === "确认回写本地记录")!.trigger("click");
    await flushPromises();
    expect(confirmCalls).toBe(2);
    expect(wrapper.text()).toContain("本地已应用回执中未查到本次回写记录");
    await wrapper.findAll("button").find((b) => b.text() === "已核对，解除写入锁定")!.trigger("click");
    await flushPromises();

    // Preview then stage new snapshot -> old preview must be invalidated immediately.
    await wrapper.findAll("button").find((b) => b.text() === "预览本机回写变更")!.trigger("click");
    await flushPromises();
    expect(wrapper.find('table[aria-label="电税回写变更预演表"]').exists()).toBe(true);

    await wrapper.findAll('[role="tab"]').find((b) => b.text().includes("主体绑定与快照暂存"))!.trigger("click");
    await wrapper.get('textarea[aria-label="离线只读快照 JSON"]').setValue(
      JSON.stringify({ credit_quota: { period: "2026-06", available: "18.00", total: "20.00" } }),
    );
    await wrapper.findAll("button").find((b) => b.text() === "暂存离线快照")!.trigger("click");
    await flushPromises();
    await wrapper.findAll('[role="tab"]').find((b) => b.text().includes("申报后回执回写"))!.trigger("click");
    expect(wrapper.find('table[aria-label="电税回写变更预演表"]').exists()).toBe(false);

    // ETAX_RECOVERY_REQUIRED on GET /state locks all writes with file recovery instructions.
    confirmMode = "recovery";
    await wrapper.findAll("button").find((b) => b.text() === "刷新本地状态")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("检测到上次电税回写中断残留（已锁定全部写入）");
    expect(wrapper.text()).toContain("做账草稿/.电税回写中.json");
    expect(wrapper.text()).toContain(".电税原税费记录.bak");
    const previewBtn = wrapper.findAll("button").find((b) => b.text() === "预览本机回写变更")!;
    expect((previewBtn.element as HTMLButtonElement).disabled).toBe(true);
    wrapper.unmount();
  });
});
