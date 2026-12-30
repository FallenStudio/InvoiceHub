import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import CompanyCreateForm from "../src/components/CompanyCreateForm.vue";
import CompanyDirectories from "../src/components/CompanyDirectories.vue";
import FolderGuide from "../src/components/FolderGuide.vue";
import CompanySettings from "../src/components/CompanySettings.vue";
import SourceCoverage from "../src/components/SourceCoverage.vue";
import CompanyProjects from "../src/components/CompanyProjects.vue";
import DirectoryPanel from "../src/components/DirectoryPanel.vue";
import DirectoryInvoices from "../src/components/DirectoryInvoices.vue";
import { useCompaniesStore } from "../src/stores/companies";
import { useWorkspaceStore } from "../src/stores/workspace";
import type { Company, CompanyDetection, CompanySetupJob } from "../src/api/types";

const standards = [
  ["cost_invoice_dir", "成本发票"], ["issued_invoice_dir", "开具发票"], ["bank_flow_dir", "银行流水"],
  ["input_deduction_dir", "进项抵扣"], ["payroll_social_dir", "工资社保"], ["expense_reimbursement_dir", "费用报销"],
].map(([key, label]) => ({ key: key!, label: label! }));
const COMPANY: Company = { id: "co_1", name: "合成公司", root_dir: "/合成/甲", root_path: "/合成/甲", root_status: "present",
  subdirs: standards.map((item) => ({ ...item, relative_path: item.label, path: `/合成/甲/${item.label}`, status: "present" })),
  missing_subdir_count: 0, taxpayer_periods: [], current_taxpayer_type: null, current_taxpayer_label: "未设置", monitored: false, monitored_subdir_key: null };
const JOB: CompanySetupJob = { ok: true, job_id: "a".repeat(32), state: "prepared", plan_hash: "h1", name: "合成新公司",
  root_path: "/合成父目录/合成新公司", items: standards.map((item) => ({ ...item, relative_path: item.label })), created: [], in_progress: "", message: "", company: null };
const respond = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const list = (companies: Company[] = []) => ({ ok: true, revision: 3, companies, monitored_company_id: null, target_id: "t1", watch_dir: "/合成监控", standard_subdirs: standards });
const changedCompany = () => ({ ...COMPANY, subdirs: COMPANY.subdirs.map((item, index) => index ? item : { ...item, relative_path: "新进项", path: "/合成/甲/新进项" }) });
const setup = () => {
  const pinia = createPinia();
  setActivePinia(pinia);
  useCompaniesStore().list = list();
  return { plugins: [pinia] };
};

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); document.body.innerHTML = ""; });

async function expandGuide(wrapper: ReturnType<typeof mount>) {
  const details = wrapper.get<HTMLDetailsElement>("details.folder-guide");
  details.element.open = true;
  await details.trigger("toggle");
  return details;
}

describe("local folder guidance", () => {
  it("matches the six materials to saved paths and opens only an available local main folder", async () => {
    const folders = COMPANY.subdirs.map((item, i) => ({ ...item, relative_path: "原始资料/" + item.label,
      hidden: i === 5, status: i === 1 ? "missing" : "present", freshness: { state: "never_built" },
      projection: { summary_exists: false, summary_updated_at: "" } }));
    const fetcher = vi.fn(async () => respond({ directories: [
      { ...folders[2], key: "other_bank", role: "bank_flow_dir", kind: "custom", relative_path: "其他银行" }, ...folders,
    ] }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mount(CompanyDirectories, { global: setup(), props: { company: COMPANY } });
    const open = vi.spyOn(useWorkspaceStore(), "open");
    await flushPromises();
    const guide = await expandGuide(wrapper);
    const select = guide.get("select");
    expect(select.findAll("option")).toHaveLength(6);
    for (const [key, phrase] of [
      ["cost_invoice_dir", "开票日期"], ["issued_invoice_dir", "销售方"], ["bank_flow_dir", "期初余额"],
      ["input_deduction_dir", "勾选记录不能证明已申报"], ["payroll_social_dir", "公式先另存为值"],
      ["expense_reimbursement_dir", "不计入总览的进项票面"],
    ] as const) {
      await select.setValue(key);
      expect(guide.text()).toContain(phrase);
      expect(guide.text()).toContain("原始资料/");
      expect(guide.find("button").exists()).toBe(!["issued_invoice_dir", "expense_reimbursement_dir"].includes(key));
    }
    const deduction = wrapper.findAll("tbody tr").find(row => row.text().includes("查看抵扣资料"))!;
    expect(deduction.text()).toContain("打开核对清单属期");
    expect(deduction.text()).not.toMatch(/查看发票|未读取|设为监控目录/);
    await select.setValue("bank_flow_dir");
    expect(guide.text()).not.toContain("其他银行");
    await guide.get("button").trigger("click");
    expect(open).toHaveBeenCalledWith({ kind: "directory", companyId: COMPANY.id, dirKey: "bank_flow_dir" });
    expect(fetcher).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it("keeps a new workspace guide in step with partial creation and the edited name", async () => {
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.findAll("button").find(b => b.text() === "新建工作区")!.trigger("click");
    const guide = await expandGuide(wrapper);
    await wrapper.get('[aria-label="成本发票 子目录"]').setValue("采购/进项");
    expect(guide.text()).toContain("采购/进项");
    await wrapper.findAll("button").find(b => b.text() === "只建进销项")!.trigger("click");
    await guide.get("select").setValue("bank_flow_dir");
    expect(guide.text()).toContain("本次未勾选");
    expect(guide.find("button").exists()).toBe(false);
    wrapper.unmount();
  });

  it("distinguishes an unsaved path, a bound read-only source and an independent folder", async () => {
    const wrapper = mount(CompanySettings, { global: setup(), props: { company: { ...COMPANY, bound_source_roles: ["issued_invoice_dir"] } } });
    const guide = await expandGuide(wrapper);
    await wrapper.get('[aria-label="成本发票 映射"]').setValue("采购/原件");
    expect(guide.text()).toMatch(/设置草稿.*采购\/原件/);
    await guide.get("select").setValue("issued_invoice_dir");
    expect(guide.text()).toContain("只读服务器来源");
    expect(guide.text()).not.toContain("放入发票");
    expect(guide.find("button").exists()).toBe(false);
    wrapper.unmount();
    const custom = mount(FolderGuide, { props: { folder: { ...COMPANY.subdirs[0]!, key: "other", role: "cost_invoice_dir", kind: "custom" } } });
    const local = await expandGuide(custom);
    expect(local.text()).toContain("不会自动并入");
    expect(local.text()).not.toContain("发票账簿");
    custom.unmount();
  });

  it("flags missing formats only from a complete, nonempty count", async () => {
    vi.useFakeTimers();
    const formats = [{ XLSX: 1 }, {}, { JPG: 2 }, { PDF: 1 }, { 图片: 2 }, { OFD: 1 }];
    vi.stubGlobal("fetch", vi.fn(async () => respond({ root_status: "present", plan_hash: "h",
      subdirs: COMPANY.subdirs.map((item, i) => ({ ...item, file_count: i === 1 ? null : 1, formats: formats[i] })) })));
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.get('[aria-label="公司资料夹"]').setValue(COMPANY.root_path);
    await vi.advanceTimersByTimeAsync(310); await flushPromises();
    const rows = wrapper.findAll(".wz-mapping tbody tr");
    expect(rows[0]!.text()).toContain("未见 PDF、OFD 或 XML");
    expect(rows[1]!.text()).not.toContain("未见");
    expect(rows[2]!.text()).toContain("未见 PDF、XLSX 或 CSV");
    expect(rows[3]!.text()).toContain("未见 XLSX 勾选清单");
    expect(rows[4]!.text()).toContain("图片需另行识别");
    expect(rows[5]!.text()).not.toContain("未见");
    wrapper.unmount();
  });
});

describe("company setup and mapping", () => {
  it("shows the saved mapping instead of a second registration for an existing root", async () => {
    vi.useFakeTimers();
    const fetcher = vi.fn(async () => respond({
      root_status: "present", plan_hash: "existing", subdirs: COMPANY.subdirs,
      registered_company: { name: COMPANY.name, subdirs: { bank_flow_dir: "原始资料/甲行" } },
    }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.get('[aria-label="公司资料夹"]').setValue(COMPANY.root_path);
    await wrapper.get('input[value="later"]').setValue(true);
    await vi.advanceTimersByTimeAsync(310); await flushPromises();
    expect(wrapper.text()).toContain("已登记为「合成公司」");
    expect(wrapper.text()).toContain("原始资料/甲行");
    const guide = await expandGuide(wrapper);
    await guide.get("select").setValue("bank_flow_dir");
    expect(guide.text()).toContain("原始资料/甲行");
    expect(wrapper.find('button[type="submit"]').exists()).toBe(false);
    await wrapper.get("form").trigger("submit");
    expect(fetcher).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it("shows formats separately from an empty folder and resets obsolete choices on re-detection", async () => {
    vi.useFakeTimers();
    const calls: Record<string, string>[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
      calls.push(JSON.parse(String(init.body)).subdirs);
      return respond({ root_status: "present", plan_hash: "synthetic", internal_folders: ["银行流水整理"],
        subdirs: [
          { ...COMPANY.subdirs[0], file_count: 3, formats: { PDF: 2, XLSX: 1 } },
          { ...COMPANY.subdirs[1], file_count: 0 },
          { ...COMPANY.subdirs[2], file_count: null },
        ] });
    }));
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.get('[aria-label="公司资料夹"]').setValue("/合成文件");
    await vi.advanceTimersByTimeAsync(310); await flushPromises();
    const summary = wrapper.get(".wz-mapping").text();
    expect(summary).toContain("3 个文件 · PDF 2 · XLSX 1");
    expect(summary).toContain("空目录");
    expect(summary).toContain("文件数待核对");
    expect(wrapper.text()).toContain("不参与匹配（银行流水整理）");
    await wrapper.get(".wz-preview-head button").trigger("click");
    await vi.advanceTimersByTimeAsync(1); await flushPromises();
    expect(calls).toEqual([{}, {}]);
    wrapper.unmount();
  });

  it("compares candidate months before selection and ignores a response from the prior root", async () => {
    const detection: CompanyDetection = { root_status: "present", plan_hash: "a", subdirs: [{
      key: "input_deduction_dir", label: "进项抵扣", relative_path: "进项抵扣", path: "/合成/进项抵扣",
      status: "missing", file_count: null, suggested_action: "create", candidates: ["勾选甲", "勾选乙"], selection_required: true,
    }] };
    let finish!: (r: Response) => void;
    const fetcher = vi.fn()
      .mockResolvedValueOnce(respond({ files: 1, names: [], months: { "2025-01": 2 } }))
      .mockResolvedValueOnce(respond({ files: 2, names: [], months: { "2025-02": 1 }, unrecognized: 1 }))
      .mockReturnValueOnce(new Promise<Response>(resolve => { finish = resolve; }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mount(SourceCoverage, { props: { root: "/合成", detection } });
    for (const button of wrapper.findAll("button")) { await button.trigger("click"); await flushPromises(); }
    expect(wrapper.text()).toContain("其他已检查目录还覆盖 2025-01");
    expect(wrapper.text()).toContain("未识别表格 1 份");
    await wrapper.get("button").trigger("click");
    await wrapper.setProps({ root: "/合成新目录" });
    finish(respond({ files: 1, names: ["迟到主体"], months: { "2025-03": 1 } }));
    await flushPromises();
    expect(wrapper.text()).not.toMatch(/迟到主体|2025-/);
    wrapper.unmount();
  });

  it("fills only the settings draft on request and leaves a manual path and custom folder alone", async () => {
    const company: Company = { ...COMPANY, subdirs: [...COMPANY.subdirs, {
      key: "dir_000000000001", kind: "custom", label: "历史勾选", relative_path: "历史勾选A",
      path: "/合成/甲/历史勾选A", status: "present", location: "inside_root",
    }] };
    const fetcher = vi.fn(async (url: string) => url.endsWith("/detect")
      ? respond({ subdirs: [{ ...company.subdirs[3], candidates: ["新勾选", "历史勾选a"] }] })
      : respond({ files: 1, names: [], months: { "2025-02": 1 } }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mount(CompanySettings, { global: setup(), props: { company } });
    await wrapper.get(".coverage button").trigger("click"); await flushPromises();
    for (const button of wrapper.findAll(".coverage-row button")) { await button.trigger("click"); await flushPromises(); }
    const input = wrapper.get<HTMLInputElement>('[aria-label="进项抵扣 映射"]');
    expect(input.element.value).toBe("进项抵扣");
    expect(wrapper.find('[aria-label="将历史勾选a填入进项抵扣映射"]').exists()).toBe(false);
    const action = '[aria-label="将新勾选填入进项抵扣映射"]';
    await input.setValue("手工路径");
    expect(wrapper.find(action).exists()).toBe(false);
    await input.setValue("进项抵扣");
    await wrapper.get(action).trigger("click");
    expect(input.element.value).toBe("新勾选");
    expect(wrapper.text()).toContain("已填入，保存后生效");
    await wrapper.findAll("button").find(b => b.text() === "放弃修改")!.trigger("click");
    expect(input.element.value).toBe("进项抵扣");
    expect(fetcher).toHaveBeenCalledTimes(3);
    wrapper.unmount();
  });

  it("requires each ambiguous choice, omits empty selections and binds registration to the latest preview", async () => {
    vi.useFakeTimers();
    const calls: Record<string, unknown>[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
      const body = init.body ? JSON.parse(String(init.body)) : {};
      calls.push(body);
      if (url.endsWith("/detect")) return respond({ root_status: "present", plan_hash: JSON.stringify(body.subdirs),
        subdirs: standards.map(item => {
          const names = item.key === "cost_invoice_dir" ? ["进项甲", "进项乙"] : item.key === "payroll_social_dir" ? ["工资甲", "工资乙"] : [];
          return { ...item, relative_path: body.subdirs?.[item.key] || item.label, status: "present", file_count: 0,
            candidates: names, selection_required: names.length > 1 && !body.subdirs?.[item.key], suggested_action: "keep" };
        }) });
      return respond(url === "/api/v1/companies" && init.method === "POST" ? { company: COMPANY } : list([COMPANY]));
    }));
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.get('[aria-label="公司资料夹"]').setValue("/合成候选");
    await wrapper.get('input[value="later"]').setValue(true);
    await vi.advanceTimersByTimeAsync(310); await flushPromises();
    expect(wrapper.text()).toContain("请先选择，不自动猜测");
    expect(wrapper.text()).toContain("2 个候选目录");
    await wrapper.get('[aria-label="成本发票 候选目录"]').setValue("进项乙");
    await vi.advanceTimersByTimeAsync(1); await flushPromises();
    expect(calls.at(-1)!.subdirs).toMatchObject({ cost_invoice_dir: "进项乙" });
    expect(calls.at(-1)!.subdirs).not.toHaveProperty("payroll_social_dir");
    await wrapper.get("form").trigger("submit"); await flushPromises();
    expect(wrapper.emitted("created")).toBeUndefined();
    await wrapper.get('[aria-label="工资社保 候选目录"]').setValue("工资乙");
    await vi.advanceTimersByTimeAsync(1); await flushPromises();
    await wrapper.get("form").trigger("submit"); await flushPromises();
    expect(calls.find(call => call.plan_hash)).toMatchObject({ subdirs: { cost_invoice_dir: "进项乙", payroll_social_dir: "工资乙" } });
    expect(wrapper.emitted("created")).toEqual([["existing", standards.length]]);
    wrapper.unmount();
  });

  it("drops late detection results after the root changes", async () => {
    vi.useFakeTimers();
    let finish!: (value: Response) => void;
    const pending = new Promise<Response>(resolve => { finish = resolve; });
    let calls = 0;
    vi.stubGlobal("fetch", vi.fn(async () => ++calls === 1 ? pending : respond({ root_status: "present", plan_hash: "new", subdirs: [] })));
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.get('[aria-label="公司资料夹"]').setValue("/旧根");
    await vi.advanceTimersByTimeAsync(310);
    await wrapper.get('[aria-label="公司资料夹"]').setValue("/新根");
    await vi.advanceTimersByTimeAsync(310);
    finish(respond({ root_status: "present", plan_hash: "old", subdirs: [{ key: "old", label: "迟到候选", candidates: ["甲", "乙"] }] }));
    await flushPromises();
    expect(wrapper.text()).not.toContain("迟到候选");
    wrapper.unmount();
  });

  it("does not save a picker result, rejects duplicate clicks and preserves a manually edited draft", async () => {
    let finish!: (value: Response) => void;
    const pending = new Promise<Response>((resolve) => { finish = resolve; });
    let cancel = false;
    const fetcher = vi.fn(async (_url: string) => cancel ? respond({ selected: false, path: "" }) : pending);
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.get('[aria-label="公司资料夹"]').setValue("/合成旧草稿");
    const picker = wrapper.findAll("button").find((button) => button.text() === "选择公司资料夹…")!;
    await picker.trigger("click");
    await picker.trigger("click");
    expect(fetcher).toHaveBeenCalledTimes(1);
    await wrapper.get('[aria-label="公司资料夹"]').setValue("/手工修改草稿");
    finish(respond({ selected: true, path: "/迟到选择" }));
    await flushPromises();
    expect((wrapper.get('[aria-label="公司资料夹"]').element as HTMLInputElement).value).toBe("/手工修改草稿");
    expect(wrapper.text()).toContain("未采用选择器的迟到结果");
    cancel = true;
    await wrapper.findAll("button").find((button) => button.text() === "选择公司资料夹…")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("原路径草稿保留");
    expect(fetcher.mock.calls.every(([url]) => url === "/api/v1/companies/pick-directory")).toBe(true);
    wrapper.unmount();
  });

  it("previews a new workspace then reads a lost confirmation result instead of confirming twice", async () => {
    const calls: { url: string; body: unknown }[] = [];
    const completed: CompanySetupJob = { ...JOB, state: "completed", created: [".", ...standards.map((item) => item.label)], company: { ...COMPANY, id: "co_new", name: JOB.name } };
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
      calls.push({ url, body: init.body ? JSON.parse(String(init.body)) : undefined });
      if (url.endsWith("/confirm")) return respond({ detail: "synthetic lost response" }, 503);
      if (url.endsWith(`/setup-jobs/${JOB.job_id}`)) return respond(completed);
      if (url.endsWith("/setup-jobs")) return respond(JOB);
      return respond(list([completed.company!]));
    }));
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.findAll("button").find((button) => button.text() === "新建工作区")!.trigger("click");
    await wrapper.get('[aria-label="公司名称"]').setValue(JOB.name);
    await wrapper.get('[aria-label="上级文件夹"]').setValue("/合成父目录");
    await wrapper.get('[aria-label="成本发票 子目录"]').setValue("财务/进项");
    await wrapper.get('input[value="later"]').setValue(true);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(calls).toHaveLength(1);
    expect(calls[0]!.body).toMatchObject({ revision: 3, name: JOB.name, folder_name: JOB.name, subdirs: { cost_invoice_dir: "财务/进项" }, taxpayer_periods: [] });
    expect(wrapper.get('[aria-label="新建工作区计划"]').text()).toContain(JOB.root_path);
    await wrapper.findAll("button").find((button) => button.text() === "确认创建并登记")!.trigger("click");
    await flushPromises();
    expect(calls.filter((call) => call.url.endsWith("/confirm"))).toHaveLength(1);
    expect(calls.some((call) => call.url.endsWith(`/setup-jobs/${JOB.job_id}`))).toBe(true);
    expect(wrapper.emitted("created")).toEqual([["new", JOB.items.length]]);
    expect(calls.some((call) => call.url.includes("/settings"))).toBe(false);
    wrapper.unmount();
  });

  it("keeps an interrupted creation query-only", async () => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      calls.push(url);
      if (url.endsWith("/confirm")) return respond({ detail: "synthetic timeout" }, 503);
      return respond(url.endsWith("/setup-jobs") ? JOB : { ...JOB, state: "unknown", message: "创建结果待核对" });
    }));
    const wrapper = mount(CompanyCreateForm, { global: setup() });
    await wrapper.findAll("button").find((button) => button.text() === "新建工作区")!.trigger("click");
    await wrapper.get('input[value="later"]').setValue(true);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    await wrapper.findAll("button").find((button) => button.text() === "确认创建并登记")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("创建结果待核对");
    await wrapper.findAll("button").find((button) => button.text() === "读取执行结果")!.trigger("click");
    await flushPromises();
    expect(calls.filter((url) => url.endsWith("/confirm"))).toHaveLength(1);
    expect(wrapper.emitted("created")).toBeUndefined();
    wrapper.unmount();
  });

  it("preserves mapping drafts on a company refresh and only sends changed references", async () => {
    const calls: { url: string; body: unknown }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
      calls.push({ url, body: init.body ? JSON.parse(String(init.body)) : undefined });
      return respond(init.method === "PATCH" ? { ok: true, revision: 4, company: changedCompany() } : list([changedCompany()]));
    }));
    const wrapper = mount(CompanySettings, { props: { company: COMPANY }, global: setup() });
    await wrapper.get('[aria-label="成本发票 映射"]').setValue("新进项");
    await wrapper.setProps({ company: { ...COMPANY, missing_subdir_count: 1 } });
    expect((wrapper.get('[aria-label="成本发票 映射"]').element as HTMLInputElement).value).toBe("新进项");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(calls.find((call) => call.body)!.body).toEqual({ name: COMPANY.name, taxpayer_periods: [], region_code: "", accounting_standard: "", industry: "", subdirs: { cost_invoice_dir: "新进项" }, revision: 3 });
    expect(calls.every((call) => !call.url.includes("/moves") && !call.url.includes("/settings"))).toBe(true);
    wrapper.unmount();
  });

  it("drops old invoice selections when the mapped source changes", async () => {
    let mapped = false;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.includes("/invoices?")) return respond({ count: 1, read_only: mapped, directory: { label: "成本发票", target_id: mapped ? "t2" : "t1", projection: { summary_exists: true } },
        snapshot: { provisional: false, revision: mapped ? "r2" : "r1" }, items: [{ invoice_key: "0", source_path: "/合成/a.xml", source_file: "a.xml", file_format: "XML", invoice_number: "11" }] });
      return respond({ revision: 0, tags: [] });
    }));
    const wrapper = mount(DirectoryInvoices, { props: { company: COMPANY, dirKey: "cost_invoice_dir" }, global: setup() });
    await flushPromises();
    await wrapper.get('[aria-label="勾选本页"]').setValue(true);
    expect(wrapper.find('[aria-label="已勾选发票"]').exists()).toBe(true);
    mapped = true;
    await wrapper.setProps({ company: changedCompany() });
    await flushPromises();
    expect(wrapper.find('[aria-label="已勾选发票"]').exists()).toBe(false);
    expect(wrapper.find('[aria-label="勾选本页"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="批量标签"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it("keeps unsaved project assignments visible and blocks saving stale source results", async () => {
    const totals = { count: 0, pretax: "0.00", tax: "0.00", total: "0.00" };
    vi.stubGlobal("fetch", vi.fn(async () => respond({ basis_label: "票面口径", assignments_revision: 1, projects: [], project_names: [],
      unassigned_invoices: [{ direction: "input", invoice_number: "11", invoice_date: "2026-06-01", counterpart: "合成销售方", total: "113.00", project: "", source: "none", remark_projects: [], assignable: true, source_files: [] }],
      manual_invoices: [], warnings: [], checks: [], checks_ok: true, totals })));
    const wrapper = mount(CompanyProjects, { props: { company: COMPANY }, global: setup() });
    await flushPromises();
    await wrapper.get('[aria-label="11 项目"]').setValue("未保存项目");
    await wrapper.setProps({ company: changedCompany() });
    expect(wrapper.text()).toContain("未保存的项目归属已保留");
    expect((wrapper.get('[aria-label="11 项目"]').element as HTMLInputElement).value).toBe("未保存项目");
    expect(wrapper.get('form[aria-label="项目归属"] button.primary').attributes("disabled")).toBeDefined();
    wrapper.unmount();
  });

  it("hides an old directory and switch confirmation while a new mapping loads", async () => {
    const directory = (path: string) => ({ key: "cost_invoice_dir", label: "成本发票", path, status: "present", active: false,
      freshness: { state: "current", message: "" }, projection: { summary_updated_at: "" } });
    let finish!: (value: Response) => void;
    let count = 0;
    vi.stubGlobal("fetch", vi.fn(async () => ++count === 1
      ? respond({ directories: [directory("/合成/甲/旧进项")] })
      : new Promise<Response>((resolve) => { finish = resolve; })));
    const wrapper = mount(DirectoryPanel, { props: { company: COMPANY, dirKey: "cost_invoice_dir" },
      global: { ...setup(), stubs: { DirectoryInvoices: true, WatchSwitchConfirm: true } } });
    await flushPromises();
    await wrapper.findAll("button").find((button) => button.text() === "设为监控目录")!.trigger("click");
    expect(wrapper.find("watch-switch-confirm-stub").exists()).toBe(true);
    await wrapper.setProps({ company: changedCompany() });
    expect(wrapper.text()).not.toContain("/合成/甲/旧进项");
    expect(wrapper.find("watch-switch-confirm-stub").exists()).toBe(false);
    expect(wrapper.findAll("button").some((button) => button.text() === "设为监控目录")).toBe(false);
    finish(respond({ directories: [directory("/合成/甲/新进项")] }));
    await flushPromises();
    expect(wrapper.text()).toContain("/合成/甲/新进项");
    wrapper.unmount();
  });
});
