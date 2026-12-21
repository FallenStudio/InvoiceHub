import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, expect, it, vi } from "vitest";
import CompanyVouchers from "../src/components/CompanyVouchers.vue";
import CompanyInventoryResult from "../src/components/CompanyInventoryResult.vue";
import CompanyPayroll from "../src/components/CompanyPayroll.vue";
import BankLayouts from "../src/components/BankLayouts.vue";
import CompanyTax from "../src/components/CompanyTax.vue";
import type { Company, CompareResult } from "../src/api/types";
const company = { id: "co_synthetic", root_path: "synthetic", subdirs: [] } as unknown as Company;
const response = (body: unknown) => new Response(JSON.stringify(body));
const name = "凭证草稿_2026-06_2026-06.xlsx";
const line = (row: number) => ({ row, summary: "合成分录", code: "1002", name: "银行存款", debit: row === 2 ? "10.10" : null, credit: row === 3 ? "10.10" : null, supplier: "", qty: null, unit: "", todo: "", basis: "", confidence: "" });
const draft = { name, revision: "r1", approved: 1, blocked: 0, books_error: "", vouchers: [{ month: "2026-06", number: "001", date: "2026-06-30", approval: "通过", debit_total: "10.10", credit_total: "10.10", errors: [], warnings: [], lines: [line(2), line(3)] }] };
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ""; });

it("sends structural edits and keeps a failed unknown-result query locked", async () => {
  let puts = 0, lost = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (init.method === "PUT") { puts++; lost = true; throw Error("lost"); }
    if (url.endsWith("/voucher-drafts")) return response({ drafts: [{ name }], months: [] });
    if (lost) throw Error("query failed");
    return response(draft);
  }));
  const wrapper = mount(CompanyVouchers, { props: { company }, global: { plugins: [createPinia()] } }); await flushPromises();
  await wrapper.findAll("button").find(b => b.text() === "加一行")!.trigger("click");
  await wrapper.get('[aria-label="第 -1 行借方"]').setValue("0.20");
  await wrapper.get('[aria-label="删除第 2 行"]').trigger("click");
  expect(wrapper.get("tfoot").text()).toContain("0.20");
  expect(wrapper.get("tfoot").text()).toContain("借贷不平");
  await wrapper.findAll("button").find(b => b.text().startsWith("保存（"))!.trigger("click"); await flushPromises();
  const sent = JSON.parse(String(vi.mocked(fetch).mock.calls.find(([, init]) => init?.method === "PUT")![1]!.body));
  expect(sent.vouchers[0].delete_rows).toEqual([2]);
  expect(sent.vouchers[0].add_lines[0]).toMatchObject({ row: -1, debit: "0.20" });
  await wrapper.findAll("button").find(b => b.text() === "查询审核表")!.trigger("click"); await flushPromises();
  expect(wrapper.findAll("button").find(b => b.text().startsWith("保存（"))!.attributes("disabled")).toBeDefined();
  expect(wrapper.get('[aria-label="第 -1 行借方"]').attributes("disabled")).toBeDefined();
  expect(puts).toBe(1); wrapper.unmount();
});

it("requires revalidation after typing a fixed account and limits mapping actions to unknown files", async () => {
  let fixed = "";
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.endsWith("/preview")) { fixed = JSON.parse(String(init.body)).account_fixed ?? ""; return response({ columns: ["日期", "收入", "支出", "余额"], fields: [], guessed_mapping: {}, revision: 0, layout_hash: "h", account_fixed: fixed, balance_chain: { ok: true, breaks: [] }, save_blockers: fixed ? [] : ["缺账号"] }); }
    const recognition = (kind: string) => ({ kind, rows: 3, chain_ok: true, breaks: [], footer: { ok: null, message: "未提供" }, message: "" });
    return response({ revision: 0, layouts: {}, files: ["builtin", "confirmed", "unrecognized"].map(kind => ({ name: kind, file_ref: kind, recognition: recognition(kind) })) });
  }));
  const wrapper = mount(BankLayouts, { props: { company }, attachTo: document.body }); await flushPromises();
  expect(wrapper.findAll("button").filter(b => b.text() === "确认列映射")).toHaveLength(1);
  await wrapper.findAll("button").find(b => b.text() === "确认列映射")!.trigger("click"); await flushPromises();
  const account = document.querySelector<HTMLInputElement>('[aria-label="手填本方账号"]')!;
  account.value = "001234"; account.dispatchEvent(new Event("input", { bubbles: true })); await flushPromises();
  const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find(b => b.textContent === label)!;
  expect(button("确认并保存为版式档案").disabled).toBe(true);
  button("校验映射").click(); await flushPromises();
  expect(fixed).toBe("001234"); expect(button("确认并保存为版式档案").disabled).toBe(false); wrapper.unmount();
});

it("keeps backend inventory numbers and exception evidence in the compact view", async () => {
  const item = { key: "s", name: "合成材料", unit: "吨", open_qty: "1", in_qty: "2", out_qty: "4", end_qty: "-1", end_amount: "-12.34", oversold: true, sold_never_bought: false, months: [], specs: [] };
  const wrapper = mount(CompanyInventoryResult, { props: { compact: true, result: { items: [item], totals: { end_amount: "-12.34" } } as unknown as CompareResult } });
  expect(wrapper.get('[aria-label="库存精简视图"]').text()).toContain("-12.34");
  expect(wrapper.text()).toContain("卖超");
  await wrapper.findAll("button").find(b => b.text() === "查看明细")!.trigger("click");
  expect(wrapper.find('[aria-label="进销存"]').exists()).toBe(true); wrapper.unmount();
});

it("highlights the selected social-insurance period without inventing wages", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => response(url.includes("/salary") ? { candidates: [], confirmed: {}, files: [], tax_file: false, current_month: "2026-11" } : { folder: "工资社保", folder_present: true, files: [], confirmed: {}, people: [], months: ["2026-05", "2026-06"].map(month => ({ month, rows: [], checks_ok: true, unit_total: "0.00", personal_total: "0.00", total: "0.00" })) })));
  const wrapper = mount(CompanyPayroll, { props: { company, month: "2026-06" } }); await flushPromises();
  expect(wrapper.findAll(".payroll-current")).toHaveLength(1);
  expect(wrapper.get(".payroll-current").text()).toContain("2026-06");
  await wrapper.setProps({ month: "2026-05" }); expect(wrapper.get(".payroll-current").text()).toContain("2026-05"); wrapper.unmount();
});

it("renders server tax basis and preserves an unknown full total", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => response({ revision: 0, totals: { estimated: "80.00", declared: null, paid: null }, tax_total: { amount: null, status: "needs_review" }, rows: [{ month: "2026-06", tax_type: "vat", label: "增值税", tax_basis: { amount: null, label: "未提供应税销售额" }, tax_rate: { value: null, label: "不适用（税额抵减）" }, declared: null, paid: null, source: "", estimate: { amount: "80.00", closing_credit: "0.00", blockers: [], explanation: "合成解释" } }] })));
  const wrapper = mount(CompanyTax, { props: { company, start: "2026-06", end: "2026-06" } }); await flushPromises();
  expect(wrapper.get(".tax-total").text()).toContain("待复核");
  expect(wrapper.findAll("th").map(th => th.text())).toContain("计税依据");
  expect(wrapper.get('td[title="未提供应税销售额"]').text()).toBe("待确认");
  expect(wrapper.text()).toContain("不适用（税额抵减）"); wrapper.unmount();
});

it("loads an Agent receipt suggestion into a fresh preview and requires explicit confirmation", async () => {
  const calls: Record<string, unknown>[] = [];
  const file = {file_ref: "slip", name: "电子回单.pdf"};
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (!url.endsWith("/preview")) return response({revision: 0, files: [file], layouts: {}});
    const body = JSON.parse(String(init.body)); calls.push(body);
    const mapped = { date: 0, amount: 1, payer_account: 2 };
    return response({kind: "receipt", agent_target: "active", columns: ["日期","金额","付款账号","入账卡号"],
      row_count: 1, fields: [...Object.keys(mapped), "payee_account"], dictionary: mapped,
      guessed_mapping: body.use_agent ? {...mapped, payee_account: 3} : mapped,
      sample_rows: [{row: 1, page: 2, values: ["20260801","10.00","001","002"]}],
      layout_hash: "preview", revision: 0, balance_chain: {ok: !!body.use_agent, breaks: []}});
  }));
  const wrapper = mount(BankLayouts, {props: {company}, attachTo: document.body});
  await flushPromises();
  const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find(b => b.textContent === label)!;
  button("确认列映射").click(); await flushPromises();
  expect(button("确认并保存为版式档案").disabled).toBe(true);
  expect(document.querySelector('[aria-label="手填本方账号"]')).toBeNull();
  expect(document.body.textContent).toContain("第2页");
  button("带入 Agent 建议").click(); await flushPromises();
  expect(calls).toEqual([{file_ref:"slip"}, {file_ref:"slip", use_agent:true}]);
  expect(document.querySelector<HTMLSelectElement>('[aria-label="入账卡号 映射"]')?.value).toBe("payee_account");
  expect(button("确认并保存为版式档案").disabled).toBe(false);
  expect(document.body.textContent).toContain("回单字段校验通过");
  expect(document.body.textContent).not.toContain("余额链全部成立");
  wrapper.unmount();
});

it("keeps an unresolved flag visible and never submits the other voucher's pending change", async () => {
  const review = {flag:"金额或税额", reason:"检查进项税", correction:"", result:"", events:[],
    auto_changes:[], undo_changes:[], modified:false, can_undo:false};
  const payload = {...draft, vouchers:[
    {...draft.vouchers[0], approval:"", review},
    {...draft.vouchers[0], number:"002", approval:"不导入", lines:[line(4), line(5)], review:{...review,flag:"",reason:""}},
  ]};
  const writes: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (init.method === "PUT") writes.push(JSON.parse(String(init.body)));
    if (url.endsWith("/voucher-drafts")) return response({ drafts: [{ name }], months: [] });
    return response(payload);
  }));
  const wrapper = mount(CompanyVouchers, { props:{company}, attachTo:document.body, global:{plugins:[createPinia()]} });
  await flushPromises();
  const button = (label:string) => wrapper.findAll("button").find(b=>b.text()===label)!;
  expect(wrapper.get('[aria-label="2026-06 第 001 号凭证审核"]').attributes("disabled")).toBeDefined();
  await wrapper.get('[aria-label="第 4 行摘要"]').setValue("未保存");
  expect(button("解除标记").element.closest("fieldset")?.disabled).toBe(true);
  await button("解除标记").trigger("click");
  expect(document.querySelector(".review-panel")).toBeNull();
  await button("放弃本张改动").trigger("click");
  await wrapper.get('[aria-label="异常处理与审核状态"]').setValue("人工标记");
  expect(wrapper.findAll("article.voucher")).toHaveLength(1);
  await button("解除标记").trigger("click");
  const note = document.querySelector<HTMLTextAreaElement>('[aria-label="核对结果"]')!;
  note.value = "已核对税额";
  note.dispatchEvent(new Event("input"));
  await flushPromises();
  document.querySelector<HTMLButtonElement>(".review-panel button.primary")!.click();
  await flushPromises();
  expect(writes).toEqual([{revision:"r1",vouchers:[{month:"2026-06",number:"001",action:"resolve",note:"已核对税额"}]}]);
  wrapper.unmount();
});

it("discards late comparison pages and only restores the explicitly selected backup", async () => {
  const review = {flag:"", reason:"", correction:"", result:"", events:[],
    auto_changes:[], undo_changes:[], modified:false, can_undo:false};
  const current = {...draft, vouchers:[{...draft.vouchers[0], review}]};
  const writes: unknown[] = [];
  const page = (file: string) => response({page:1, total:1, more:false, warnings:[], items:[
    { file, revision:"source", modified:"2026-07-01", month:"2026-06", number:"002", approval:"", recent:[],
      changes:[{field:"摘要",before:"备份摘要",after:"当前摘要"}], count:0, restriction:"" }]});
  let complete!: (value: Response) => void;
  vi.stubGlobal("fetch", vi.fn(async (url:string, init:RequestInit={}) => {
    if (url.includes("/versions?")) return url.includes("history=true") ? page("备份表.xlsx")
      : new Promise<Response>(resolve => { complete = resolve; });
    if (init.method === "PUT") writes.push(JSON.parse(String(init.body)));
    if (url.endsWith("/voucher-drafts")) return response({drafts:[{name,version_revision:"r1",
      version_issues:{"2026-06#001":["分录"]}}],months:[]});
    return response(current);
  }));
  const wrapper = mount(CompanyVouchers,{props:{company},attachTo:document.body,global:{plugins:[createPinia()]}});
  await flushPromises();
  const button = (text:string) => [...document.querySelectorAll("button")].find(el=>el.textContent?.trim() === text)!;
  expect(wrapper.text()).toContain("其他草稿的分录不同");
  button("版本对照").click(); await flushPromises();
  button("历史备份").click(); await flushPromises();
  complete(page("迟到的表.xlsx")); await flushPromises();
  expect(document.querySelector(".versions")!.textContent).not.toContain("迟到的表");
  document.querySelector<HTMLButtonElement>(".versions nav button")!.click(); await flushPromises();
  button("采用所选分录").click(); await flushPromises();
  expect(button("确认恢复本张").disabled).toBe(true);
  expect(writes).toHaveLength(0);
  const note = document.querySelector<HTMLTextAreaElement>('[aria-label="恢复说明"]')!;
  note.value = "核对完成"; note.dispatchEvent(new Event("input")); await flushPromises();
  button("确认恢复本张").click(); await flushPromises();
  expect(writes).toEqual([{revision:"r1",vouchers:[{month:"2026-06",number:"001",action:"restore",note:"核对完成",
    version:{file:"备份表.xlsx",revision:"source",history:true,confirm:true}}]}]);
  wrapper.unmount();
});

it("opens history on demand, pages by file revision and removes old rows on conflict", async () => {
  const review = {flag:"",reason:"",correction:"",result:"",events:[],event_count:21,
    auto_changes:[],undo_changes:[],modified:false,can_undo:false};
  const queries: URLSearchParams[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("/voucher-drafts")) return response({drafts:[{name}]});
    if (url.includes("/events?")) {
      const params = new URLSearchParams(url.split("?")[1]);
      queries.push(params);
      if (queries.length === 3) return new Response(JSON.stringify({detail:"文件已变化"}),{status:409});
      const first = params.get("page") === "1";
      return response({page:first ? 1 : 2,total:21,more:first,
        items:[{time:"2026-12-21",action:"备注",note:first ? "本次核对" : "首次检查",changes:[]}]});
    }
    return response({...draft,vouchers:[{...draft.vouchers[0],review}]});
  }));
  const wrapper = mount(CompanyVouchers,{props:{company},attachTo:document.body,global:{plugins:[createPinia()]}});
  await flushPromises();
  expect(queries).toHaveLength(0);
  await wrapper.findAll("button").find(b=>b.text()==="修改历史 (21)")!.trigger("click");
  await flushPromises();
  const history = document.querySelector(".event-history")!;
  expect(history.textContent).toContain("本次核对");
  expect(Object.fromEntries(queries[0]!)).toEqual({revision:"r1",page:"1",month:"2026-06",number:"001"});
  history.querySelector("button")!.click();
  await flushPromises();
  expect(history.textContent).toContain("首次检查");
  expect(history.textContent).not.toContain("本次核对");
  history.querySelector("button")!.click();
  await flushPromises();
  expect(history.textContent).toContain("文件已变化");
  expect(history.textContent).not.toContain("首次检查");
  wrapper.unmount();
});

it("drops the stale draft on read failure and discards late backup details after returning", async () => {
  let damaged = false;
  let complete!: (value:Response) => void;
  const writes: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url:string, init:RequestInit={}) => {
    if (init.method !== "GET") writes.push(url);
    if (url.endsWith("/voucher-drafts")) return response({drafts:[{name}]});
    if (url.includes("/backups?")) {
      if (url.includes("backup=")) return new Promise<Response>(resolve=>{complete=resolve;});
      return response({page:1,total:1,more:false,items:[{file:"历史.xlsx",revision:"v1",modified:"2026-07-01"}]});
    }
    return damaged ? new Response(JSON.stringify({detail:"损坏",error:{code:"VOUCHER_DRAFT_UNREADABLE"}}),{status:422})
      : response(draft);
  }));
  const wrapper = mount(CompanyVouchers,{props:{company},attachTo:document.body,global:{plugins:[createPinia()]}});
  await flushPromises();
  expect(wrapper.findAll("article.voucher")).toHaveLength(1);
  damaged = true;
  await wrapper.findAll("button").find(b=>b.text()==="重新读取")!.trigger("click");
  await flushPromises();
  expect(wrapper.findAll("article.voucher")).toHaveLength(0);
  await wrapper.findAll("button").find(b=>b.text()==="核查历史备份")!.trigger("click");
  await flushPromises();
  document.querySelector<HTMLButtonElement>(".backup-option")!.click();
  await flushPromises();
  document.querySelector<HTMLButtonElement>(".backups .toolbar button")!.click();
  complete(response({page:1,total:1,more:false,items:[{month:"2026-07",number:"002",source:"过期数据"}]}));
  await flushPromises();
  expect(document.querySelector(".backups")!.textContent).not.toContain("过期数据");
  expect(document.querySelector(".backup-option")).not.toBeNull();
  expect(writes).toEqual([]);
  wrapper.unmount();
});

it("unlocks after a conflicting save, retaining edits and the backup entry when refresh fails", async () => {
  let writes = 0, broken = false;
  const review = {flag:"",reason:"",correction:"",result:"",events:[],event_count:0,
    auto_changes:[],undo_changes:[],modified:false,can_undo:false};
  vi.stubGlobal("fetch", vi.fn(async (url:string, init:RequestInit={}) => {
    if (url.endsWith("/voucher-drafts")) return response({drafts:[{name}]});
    if (init.method === "PUT") {
      writes++;
      broken = true;
      return new Response(JSON.stringify({error:{code:"VOUCHER_DRAFT_CONFLICT"}}),{status:409});
    }
    if (broken) return new Response(JSON.stringify({error:{code:"VOUCHER_DRAFT_UNREADABLE"},detail:"文件损坏"}),{status:422});
    return response({...draft,vouchers:[{...draft.vouchers[0],review}]});
  }));
  const wrapper = mount(CompanyVouchers,{props:{company},global:{plugins:[createPinia()]}});
  await flushPromises();
  const button = (label:string) => wrapper.findAll("button").find(b=>b.text()===label)!;
  const entry = () => wrapper.get<HTMLInputElement>('[aria-label="第 2 行摘要"]');
  await entry().setValue("需要保留的人工修改");
  await button("保存（1 张）").trigger("click");
  await flushPromises();
  expect(wrapper.text()).toContain("文件损坏");
  expect(wrapper.text()).not.toContain("已刷新");
  expect(button("核查历史备份")).toBeDefined();
  expect(entry().element.value).toBe("需要保留的人工修改");
  expect(button("保存（1 张）").attributes("disabled")).toBeDefined();
  await button("放弃本张改动").trigger("click");
  broken = false;
  await button("重新读取").trigger("click");
  await flushPromises();
  expect(entry().element.disabled).toBe(false);
  expect(writes).toBe(1);
  wrapper.unmount();
});
