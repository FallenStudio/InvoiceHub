import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, expect, it, vi } from "vitest";
import CompanyCostsV2 from "../src/components/CompanyCostsV2.vue";
import CostRules from "../src/components/CostRules.vue";
import type { Company } from "../src/api/types";
import type { CostSnapshot } from "../src/api/costV2";
import type { InvoiceInput } from "../src/api/costWorkbench";

const company = { id:"local", name:"合成公司", subdirs:[], root_path:"/合成" } as unknown as Company;
const row = { key:"A", name:"钢材", spec:"12E", unit:"吨", search_alias:"主筋", output_tax_rate_percent:"13",
  reference_net_price:"100", reference_gross_price:"113", below_cost:true, below_latest:true, markup_percent:"5",
  history:{ invoices:[], ranges:{net:{},gross:{}} },
  sources:[{invoice_number:"1",preview_ref:null},{invoice_number:"2",preview_ref:"opaque"}] };
const snap = { revision:"src", rules_revision:0, rules:{}, items:[row], warnings:[], sources:{}, complete:true };
const global = { stubs:{ teleport:true }, plugins:[createPinia()] };
const mounted: VueWrapper[] = [];
afterEach(() => { mounted.splice(0).forEach(w => w.unmount()); vi.unstubAllGlobals(); });
function button(w:VueWrapper, name:string) {
  const el = w.findAll("button").find(n => n.text().startsWith(name));
  if (!el) throw new Error("找不到 " + name);
  return el;
}
async function click(w:VueWrapper, name:string) {
  await button(w,name).trigger("click");
  await flushPromises();
}
const ok = (data:unknown,status=200) => new Response(JSON.stringify(data),{status});
async function start(failure = "") {
  const calls:{path:string; method:string; q:URLSearchParams; body:Record<string,unknown>}[] = [];
  vi.stubGlobal("fetch",vi.fn(async (url:string,init:RequestInit={}) => {
    const {pathname:path,searchParams:q} = new URL(url,"http://localhost");
    const body = JSON.parse(String(init.body ?? "{}"));
    const method = init.method ?? "GET";
    calls.push({path,method,q,body});
    const company_id = path.split("/")[4];
    const pricing_date = q.get("pricing_date");
    if (path.endsWith("/ledger")) {
      if (q.has("revision") && failure === "page") return ok({detail:"stale"},409);
      return ok({company_id,pricing_date,view:q.get("view"),basis:q.get("basis"),revision:"page",
        source_revision:"src",stock_revision:1,profile_revision:0,total:64,page:Number(q.get("page")),page_size:30,
        remote:company_id === "cloud",complete:true,items:[row],summary:{item_count:64,issued_count:2,
          unissued_count:62,source_counts:{sales_invoices:1,manual_estimate:1},danger_count:0,
          purchase_gross:"300",issued_gross:"111",remaining_gross:"189",unknown_count:3}});
    }
    if (path.endsWith("/stock-invoicing")) return ok({revision:1,source_revision:"src",items:[row],unacknowledged_alerts:[]});
    if (path.endsWith("/ledger/preview-jobs")) return ok({job_id:"j",files:[],idle_timeout_seconds:100});
    if (path.endsWith("/profile/preview")) return ok({previous:{items:{}},profile:{items:body.items},preview_hash:"signed"});
    if (path.endsWith("/rules/preview")) return ok({before:[{}],after:[{warnings:[],rule:{kind:"markup",value:"8"}}],preview_hash:"rule-hash"});
    if (path.endsWith("/buyers")) return ok({buyers:[{buyer_name:"合成购方",buyer_tax_id:null,invoice_count:2}]});
    if (path.endsWith("/tax-code-recommendations")) return ok({recommendations:[1,2,3].map(source_tier =>
      ({source_tier,tax_code:String(source_tier).repeat(19),tax_rate:"0.13",official_short_cat:"钢材"}))});
    if (path.endsWith("/invoicing-package/preview")) {
      const totals = {amount_without_tax:"100",tax:"13",total_with_tax:"113"};
      return ok({schema:"invoicehub.invoicing_task_package/2", package_hash:"pack",blocked:false,blocks:[],warnings:["混税率提示"],
        invoices:body.invoices.map((v:InvoiceInput,i:number) => ({...v,serial:String(i),gate:{findings:[]},batch_findings:[],totals,
          lines:v.lines.map(l => ({...l,below_cost:true,below_latest:true,amount:"100",tax_amount:"13"}))})),totals,can_reserve:true,
        reservation_preview:{A:{base:"0",increment:"5",target:"5"}}});
    }
    if (path.includes("/pending-batches")) {
      if (method === "POST" && failure === "network") throw new Error("lost");
      if (method === "POST" && failure === "409") return ok({detail:"stale"},409);
      return ok({company_id,source_revision:"src",revision:4,batches:[{package_hash:"pack",serials:["A"],status:"partial",
        items:{A:{buyers:["合成购方"],quantity:"5",reconciled_quantity:"2",pending_quantity:"3",cancelled_quantity:null}}}]});
    }
    return ok({...snap,company_id,pricing_date});
  }));
  const w = mount(CompanyCostsV2,{props:{company},global});
  mounted.push(w);
  await flushPromises();
  return {w,calls,field:(label:string) => w.get('[aria-label="'+label+'"]')};
}

it("requests all bases, re-reads page one on conflicts and preserves the basket through filtering", async () => {
  const {w,field,calls} = await start("page");
  expect(w.findAll('[role="tab"]').map(n=>n.text())).toEqual(["开票参考","成本发票明细","项目规格汇总","发票校验","经营分析与规则"]);
  expect(w.findAll(".cost-metrics > *")).toHaveLength(6);
  for (const text of ["实票 1 项 · 预填 1 项","待核对 3 项","低于结存成本","低于最近进价"]) expect(w.text()).toContain(text);
  await click(w,"+ 待开票");
  await click(w,"下一页");
  const queries = () => calls.filter(c=>c.path.endsWith("/ledger")).map(c=>c.q);
  expect(queries()[1]?.get("revision")).toBe("page");
  expect(queries()[2]?.get("page")).toBe("1");
  expect(w.text()).toContain("已重新读取第一页");
  for (const mode of ["仅看人工预填","仅看已开实票","智能核销"]) await click(w,mode);
  expect(queries().slice(-3).map(q=>q.get("basis"))).toEqual(["manual_only","actual_only","smart"]);
  await field("每页条数").setValue("60");
  await field("检索台账").setValue("主筋 12E");
  await field("检索台账").trigger("keydown.enter");
  await flushPromises();
  expect(queries().at(-1)?.get("q")).toBe("主筋 12E");
  expect(queries().at(-1)?.get("page_size")).toBe("60");
  expect(w.text()).toContain("已选 1 项");
});

it("uses the profile and rule preview hashes and only submits opaque invoice references",async () => {
  const {w,field,calls} = await start();
  for (const [name,label,value] of [["编辑别名","检索别名","主梁"],["加价率","加价率","8"]] as const) {
    await click(w,name);
    await field(label).setValue(value);
    await w.get("form").trigger("submit");
    await flushPromises();
    await click(w,"确认保存");
  }
  const writes = calls.filter(c=>c.method==="PUT");
  expect(writes[0]?.body).toMatchObject({items:{A:{search_alias:"主梁"}},preview_hash:"signed",confirm:true});
  expect(writes[1]?.body).toMatchObject({preview_hash:"rule-hash",confirm:true});
  await click(w,"2 张来源");
  const buttons = w.findAll("button").filter(b=>b.text()==="预览原票");
  expect(buttons[0]?.attributes("disabled")).toBeDefined();
  expect(w.text()).toContain("需为当前活动目录");
  await buttons[1]!.trigger("click");
  await flushPromises();
  expect(calls.find(c=>c.path.endsWith("/ledger/preview-jobs"))?.body).toEqual({preview_ref:"opaque",pricing_date:expect.any(String)});
});

async function basket(failure="") {
  const instance = await start(failure);
  const {w,field} = instance;
  await click(w,"+ 待开票");
  await w.get(".cost-cart-open").trigger("click");
  await flushPromises();
  await field("常用购方 1").setValue("0");
  expect(w.text()).toContain("请补填购方税号");
  await field("购方税号 1").setValue("A".repeat(18));
  await field("数量 1").setValue("5");
  await field("当月可用发票额度").setValue("1000");
  await field("单张上限").setValue("500");
  await click(w,"查询商编推荐");
  for (const name of ["本公司核准","历史销项","其他公司 · 脱敏"]) expect(w.text()).toContain(name);
  await click(w,"其他公司 · 脱敏");
  return instance;
}

it("splits buyer groups, passes limits, displays server price signals and invalidates a stale preview",async () => {
  const {w,calls,field} = await basket();
  await click(w,"拆给另一购方");
  await field("数量 1").setValue("2");
  await field("数量 2").setValue("3");
  await field("购买方名称 2").setValue("第二购方");
  await field("开票单位 2").setValue("件");
  await click(w,"预检并预览拆票");
  const body = calls.find(c=>c.path.endsWith("/invoicing-package/preview"))!.body;
  expect(body).toMatchObject({limit:"500",limit_basis:"total_with_tax",invoices:[
    {buyer_name:"合成购方",lines:[{quantity:"2",tax_code:"3".repeat(19)}]},
    {buyer_name:"第二购方",lines:[{quantity:"3",unit:"件"}]}]});
  expect(calls.some(c=>c.method==="PUT")).toBe(false);
  for (const t of ["混税率提示","跨单位开票","低于最近进价","0 → +5 → 5","预检通过 · 2 张"]) expect(w.get(".cost-cart").text()).toContain(t);
  expect(button(w,"同步写入").attributes("disabled")).toBeDefined();
  await field("单价 2").setValue("200");
  expect(w.find('[aria-label="拆票结果"]').exists()).toBe(false);
});

it("keeps net and gross drafts separate and splits lines by rate within a buyer",async () => {
  const {w,calls,field} = await basket();
  await field("单价 1").setValue("99");
  await field("单价口径").setValue("tax_inclusive");
  expect((field("单价 1").element as HTMLInputElement).value).toBe("113");
  await field("单价 1").setValue("108");
  await field("单价口径").setValue("tax_exclusive");
  expect((field("单价 1").element as HTMLInputElement).value).toBe("99");
  await field("单价口径").setValue("tax_inclusive");
  await click(w,"拆给另一购方");
  await field("票组 2").setValue("0");
  await field("税率 2").setValue("0.09");
  await field("数量 1").setValue("2");
  await field("数量 2").setValue("3");
  await field("按税率分票").setValue(true);
  await click(w,"预检并预览拆票");
  expect(calls.find(c=>c.path.endsWith("/invoicing-package/preview"))?.body).toMatchObject({invoices:[
    {price_mode:"tax_inclusive",lines:[{unit_price:"108",tax_rate:"0.13"}]},
    {price_mode:"tax_inclusive",lines:[{unit_price:"108",tax_rate:"0.09"}]}]});
});

it("submits only one reservation for repeated confirmation clicks",async () => {
  const {w,calls} = await basket();
  await click(w,"预检并预览拆票");
  await click(w,"同步写入");
  const confirm = button(w,"确认占位");
  await Promise.all([confirm.trigger("click"),confirm.trigger("click")]);
  await flushPromises();
  expect(calls.filter(c=>c.method==="POST" && c.path.endsWith("/pending-batches"))).toHaveLength(1);
  expect(w.text()).toContain("已选 0 项");
});

it.each(["409","network"])("queries after %s without replaying reservation",async failure => {
  const {w,calls} = await basket(failure);
  await click(w,"预检并预览拆票");
  await click(w,"同步写入");
  await click(w,"确认占位");
  const actions = calls.filter(c=>c.path.endsWith("/pending-batches"));
  expect(actions.map(c=>c.method)).toEqual(["GET","POST","GET"]);
  expect(actions[1]?.body).toMatchObject({package_hash:"pack",confirm:true});
  expect(w.text()).toContain("未重复提交");
});

it("cancels only after confirming a partial batch with the listing revision",async () => {
  const {w,calls} = await basket();
  expect(w.text()).toContain("已核销 2 · 待核销 3");
  await click(w,"撤销占位");
  expect(calls.some(c=>c.path.endsWith("/cancel"))).toBe(false);
  await click(w,"确认撤销");
  expect(calls.filter(c=>c.path.endsWith("/cancel")).map(c=>c.body)).toEqual([
    {package_hash:"pack",revision:4,source_revision:"src",confirm:true}]);
});

it("retains inactive company drafts but never exposes them or write controls to a remote source",async () => {
  const {w,calls} = await basket();
  await w.setProps({active:false});
  expect(w.find('[aria-label="数量 1"]').exists()).toBe(false);
  await w.setProps({active:true});
  await flushPromises();
  await w.get(".cost-cart-open").trigger("click");
  await flushPromises();
  expect((w.get('[aria-label="数量 1"]').element as HTMLInputElement).value).toBe("5");
  await w.setProps({company:{...company,id:"cloud"}});
  await flushPromises();
  expect(w.text()).toContain("只读服务器来源");
  expect(w.text()).toContain("已选 0 项");
  expect(w.get(".cost-cart-open").attributes("disabled")).toBeDefined();
  for (const t of ["编辑预填","编辑别名","+ 待开票","同步写入"]) expect(w.text()).not.toContain(t);
  expect(calls.filter(c=>c.path.includes("/cloud/")).every(c=>c.method==="GET")).toBe(true);
});

it("fills five pricing skeletons without saving",async () => {
  const w = mount(CostRules,{props:{company,snapshot:snap as unknown as CostSnapshot,busy:false},global});
  mounted.push(w);
  for (const [name,kind,scope] of [["标准加价","markup","company"],["目标毛利率","gross_margin","company"],
    ["老客户固定含税价","fixed_price","customer"],["大单阶梯折扣","tiered","company"],["合同价对照","markup","item"]] as const) {
    await click(w,name+"模板");
    const value = (label:string) => (w.get('[aria-label="'+label+'"]').element as HTMLSelectElement).value;
    expect(value("规则类型")).toBe(kind);
    expect(value("规则范围")).toBe(scope);
    if (kind==="fixed_price") expect(value("价格口径")).toBe("gross");
    if (name==="合同价对照") expect(w.text()).toContain("仅本次试算对照");
    await click(w,"取消");
  }
  expect(w.text()).not.toContain("有未保存的修改");
  await click(w,"标准加价模板");
  await click(w,"放入草稿");
  await w.setProps({snapshot:{...snap,rules_revision:1} as unknown as CostSnapshot});
  expect(button(w,"试算").attributes("disabled")).toBeDefined();
  expect(w.text()).toContain("定价规则已由其他入口更新");
  await click(w,"放弃修改");
  expect(button(w,"试算").attributes("disabled")).toBeUndefined();
});
