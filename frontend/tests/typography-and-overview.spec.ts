import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import CompanyOverview from "../src/components/CompanyOverview.vue";
import SettingsPreferencesPanel from "../src/components/SettingsPreferencesPanel.vue";
import {
  TYPOGRAPHY_STORAGE_KEY,
  applyTypographyPreferences,
  loadTypographyPreferences,
  sanitizeCustomFontName,
  saveTypographyPreferences,
} from "../src/typography";

function jsonResp(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
  document.documentElement.style.removeProperty("--ws-font-family");
  document.documentElement.style.removeProperty("--ws-font-size");
  delete document.documentElement.dataset.bodyFontPreset;
  delete document.documentElement.dataset.bodyFontSize;
});

describe("System body typography preferences", () => {
  it("sanitizes custom font names, persists to localStorage, and updates root CSS vars", () => {
    expect(sanitizeCustomFontName('MiSans"; } body { display:none')).toBe("MiSans  body  display:none");
    const saved = saveTypographyPreferences({ preset: "serif", customFont: "LXGW WenKai", size: 15 });
    expect(saved).toEqual({ preset: "serif", customFont: "LXGW WenKai", size: 15 });
    expect(loadTypographyPreferences()).toEqual(saved);
    expect(document.documentElement.style.getPropertyValue("--ws-font-size")).toBe("15px");
    expect(document.documentElement.style.getPropertyValue("--ws-font-family")).toContain('"LXGW WenKai"');
    expect(document.documentElement.dataset.bodyFontPreset).toBe("serif");
    expect(document.documentElement.dataset.bodyFontSize).toBe("15");

    // Malformed storage degrades cleanly to default 14px.
    localStorage.setItem(TYPOGRAPHY_STORAGE_KEY, "{broken");
    expect(loadTypographyPreferences()).toEqual({ preset: "default", customFont: "", size: 14 });
    applyTypographyPreferences({ preset: "default", customFont: "", size: 14 });
    expect(document.documentElement.style.getPropertyValue("--ws-font-size")).toBe("14px");
  });

  it("allows switching body font preset, size, custom font, and resetting inside SettingsPreferencesPanel", async () => {
    setActivePinia(createPinia());
    const wrapper = mount(SettingsPreferencesPanel, {
      props: { preferencesPayload: null, settings: null },
    });
    await flushPromises();

    const presetGroup = wrapper.get('[aria-label="系统正文字体预设"]');
    await presetGroup.findAll("button").find((b) => b.text() === "柔和圆体")!.trigger("click");
    expect(document.documentElement.dataset.bodyFontPreset).toBe("rounded");

    const sizeGroup = wrapper.get('[aria-label="系统正文字号"]');
    await sizeGroup.findAll("button").find((b) => b.text() === "舒适 15px")!.trigger("click");
    expect(document.documentElement.style.getPropertyValue("--ws-font-size")).toBe("15px");

    await wrapper.get('input[aria-label="自定义本机字体名称"]').setValue("MiSans");
    await wrapper.findAll("button").find((b) => b.text() === "应用")!.trigger("click");
    expect(document.documentElement.style.getPropertyValue("--ws-font-family")).toContain('"MiSans"');

    await wrapper.findAll("button").find((b) => b.text() === "恢复默认字体")!.trigger("click");
    expect(document.documentElement.dataset.bodyFontPreset).toBe("default");
    expect(document.documentElement.style.getPropertyValue("--ws-font-size")).toBe("14px");

    const previewText = wrapper.get('[aria-label="字体实时预览"]').text();
    expect(previewText).toContain("示例贸易有限公司");
    expect(previewText).toContain("¥128,450.00");

    wrapper.unmount();
  });
});

describe("Refined CompanyOverview ledger layout", () => {
  it("renders a single primary CTA, 6-month rhythm bars, and navigates to /review/monthly on bar click", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 30, 12));
    setActivePinia(createPinia());
    let failed = false;
    let unavailable = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/vat-filing")) {
          return jsonResp({ ok: true, totals: { estimated: null, declared: null, paid: null } });
        }
        if (url.includes("/ledger")) {
          if (unavailable) return jsonResp({ ok: false, detail: "读取失败" }, 503);
          return jsonResp({
            ok: true,
            basis_label: "按开票日期",
            granularity: "month",
            checks_ok: true,
            checks: [],
            warnings: [],
            excluded: [],
            merged_copies: { input: 0, output: 0 },
            out_of_range: { input: 0, output: 0 },
            undated: {
              input: { count: 0, pretax: "0.00", tax: "0.00", total: "0.00" },
              output: { count: 0, pretax: "0.00", tax: "0.00", total: "0.00" },
            },
            totals: {
              input: { count: 3, pretax: "300.00", tax: "39.00", total: "339.00" },
              output: { count: 2, pretax: "500.00", tax: "65.00", total: "565.00" },
              face_difference_pretax: "200.00",
              face_difference_tax: "26.00",
            },
            periods: [
              {
                period: "2026-06",
                input: { count: 1, pretax: "100.00", tax: "13.00", total: "113.00" },
                output: { count: 1, pretax: "200.00", tax: "26.00", total: "226.00" },
                face_difference_pretax: "100.00",
                face_difference_tax: "13.00",
                taxpayer_types: ["general"],
              },
              {
                period: "2026-07",
                input: { count: 2, pretax: "200.00", tax: "26.00", total: "226.00" },
                output: { count: 1, pretax: "300.00", tax: "39.00", total: "339.00" },
                face_difference_pretax: "100.00",
                face_difference_tax: "13.00",
                taxpayer_types: ["general"],
              },
            ],
            sources: {},
            bank: {
              state: "ok",
              checks_ok: !failed,
              issues: [
                { level: "提示", code: "MONTH_CONTROLS_INCOMPLETE", message: "缺少完整自然月起止日期" },
                ...(failed ? [{ level: "错误", code: "BALANCE", message: "逐笔余额不符" }] : []),
              ],
              periods: [{ period: "2026-07" }],
              accounts: [
                {
                  account_no: "622200001234",
                  account_tail: "1234",
                  account_name: "测试基本户",
                  bank_name: "示例银行",
                  label: "示例银行 尾号1234",
                  first_month: "2026-07",
                  last_month: "2026-07",
                  statement_files: [],
                  totals: { opening: "1000.00", inflow: "300.00", outflow: "110.00", closing: "1190.00", rows: 3, missing_months: [], ok: true },
                },
              ],
            },
          });
        }
        return jsonResp({ ok: true });
      }),
    );

    const navigated: string[] = [];
    const onNav = (event: Event) => {
      const path = (event as CustomEvent).detail?.path;
      if (typeof path === "string") navigated.push(path);
    };
    window.addEventListener("workspace:navigate", onNav);

    const wrapper = mount(CompanyOverview, {
      props: {
        company: {
          id: "co_1",
          name: "测试公司",
          root_path: "/tmp/test",
          root_status: "present",
          monitored: true,
          monitored_subdir_key: "cost_invoice_dir",
          missing_subdir_count: 0,
          current_taxpayer_type: "small_scale",
          current_taxpayer_label: "小规模纳税人",
          taxpayer_periods: [],
          subdirs: [
            { key: "cost_invoice_dir", label: "成本发票", role: "cost_invoice_dir", relative_path: "成本发票", path: "/tmp/test/成本发票", status: "present" },
            { key: "bank_flow_dir", label: "银行流水", role: "bank_flow_dir", relative_path: "银行流水", path: "/tmp/test/银行流水", status: "present" },
          ],
        } as any,
      },
    });
    await flushPromises();

    // Only one primary button in the entire overview.
    expect(wrapper.findAll("button.primary")).toHaveLength(1);
    expect(wrapper.get("button.primary").text()).toContain("月度资料核对");
    // VAT contract preserved for workspace-p2.
    expect(wrapper.findAll(".overview-vat strong").map((el) => el.text())).toEqual(["未测算", "未录入", "未录入"]);

    // 6-month rhythm strip renders backend months and routes to /review/monthly?until=...
    const rhythmItems = wrapper.findAll(".overview-rhythm__item");
    expect(rhythmItems).toHaveLength(2);
    await rhythmItems[0]!.trigger("click");
    expect(navigated.at(-1)).toBe("/review/monthly?until=2026-06");
    expect(wrapper.get(".overview-action-list").text()).toContain("整月资料待核实");
    expect(wrapper.get(".overview-bank-entry").text()).toContain("期间余额相符");
    expect(wrapper.text()).not.toContain("缺月或余额链异常");
    expect(wrapper.get(".overview-tax-col").text()).not.toContain("不适用");
    await wrapper.get(".overview-kv-row button").trigger("click");
    expect(navigated.at(-1)).toBe("/review?view=deduction");
    await wrapper.get("button.primary").trigger("click");
    expect(navigated.at(-1)).toBe("/review/monthly?until=2026-07");

    failed = true;
    await wrapper.findAll(".period-segment button")[1]!.trigger("click");
    await flushPromises();
    expect(wrapper.get(".overview-action-list").text()).toContain("校验未通过");
    expect(wrapper.get(".overview-action-list").text()).toContain("逐笔余额不符");
    expect(wrapper.get(".overview-bank-entry__meta").text()).toContain("2026-10 至 2026-12");
    await wrapper.get("button.primary").trigger("click");
    expect(navigated.at(-1)).toBe("/review/monthly?until=2026-12");

    unavailable = true;
    await wrapper.findAll(".period-segment button")[2]!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("待核对事项尚未确定");
    expect(wrapper.text()).toContain("银行流水摘要暂不可用");
    expect(wrapper.text()).not.toContain("当前摘要暂无待办");

    window.removeEventListener("workspace:navigate", onNav);
    wrapper.unmount();
  });
});
