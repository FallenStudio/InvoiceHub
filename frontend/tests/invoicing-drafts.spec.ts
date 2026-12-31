import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, expect, it, vi } from "vitest";
import type { Company } from "../src/api/types";
import View from "../src/components/AutomationInvoicingView.vue";
import { today } from "../src/api/costV2";

const buyer_tax_id = "91320000000000001X", buyer_name = "合成购方";
const map = {tax_code:"1060201070000000000",official_short_cat:"材料",tax_rate:"0.13"};
const identity = {buyer_tax_id,buyer_name,invoice_type:"special",price_mode:"tax_exclusive"};
const row = {key:"x",name:"合成品",unit:"吨",spec:"A",remaining_quantity:"7.5",state:"auto_reconciled"};
const line = {...map,key:"x",item_name:row.name,unit:"吨",spec:"A",quantity:"3",unit_price:"100",amount:"300",tax_amount:"39"};
const actual = {...identity,total_with_tax:"339",lines:[{name:"*材料*合成品",unit:"吨",spec:"A",quantity:"3",unit_price:"100",
  amount:"300",tax_amount:"39",tax_code:map.tax_code,tax_rate:"0.13"}]};
const company = (id:string)=>({id,subdirs:[],root_path:id} as unknown as Company);
const json = (value:unknown,status=200)=>new Response(JSON.stringify(value),{status});
afterEach(()=>{vi.unstubAllGlobals();document.body.innerHTML="";});
function setup(id="",start=0) {
  let revision = start;
  let profile = {revision:0,buyers:{},items:{}};
  const calls:{path:string;method:string;body:any}[] = [];
  const faults = new Map<string,()=>Promise<Response>>();
  let creditQuota: unknown = null;
  let storagePayload: unknown = {ok:true,company_id:id,limit_bytes:2097152,warning_ratio:0.8,max_level:"normal",
    files:[],draft_volume_count:0};
  const fetch = vi.fn(async(url:string,opts:RequestInit)=>{
    if (url.includes("/etax/state")) {
      return json({version:1,revision:7,subject_fingerprint:null,
        snapshots:creditQuota ? {credit_quota:creditQuota} : {},applied_previews:[]});
    }
    const path = url.split("/invoicing/")[1] || "stock";
    const method = opts.method!;
    const body = opts.body && JSON.parse(String(opts.body));
    calls.push({path,method,body});
    if (path === "storage") return json(storagePayload);
    const fault = faults.get(method+" "+path);
    if (fault) return fault();
    const company_id = url.split("/")[4]!;
    const version = {company_id,revision:2,source_revision:"src",pricing_date:new URL(url,"http://localhost").searchParams.get("pricing_date")};
    if (path==="stock") return json({...version,complete:true,estimates:{},items:[row,
      {...row,key:"y",draft_confirmed:true},{...row,key:"z",state:"oversold",highlight_danger:true,state_label:"卖超"}]});
    if (path==="profile/preview") return json({previous:profile,profile:body,preview_hash:"ph"});
    if (path==="profile") {
      if (method==="PUT") profile={...body,revision:1};
      return json(profile);
    }
    if (path==="draft/preview") return json({...version,...body,stage:"selection_preview",lines:[{source_key:"x",item_name:row.name,quantity:"3"}]});
    const plan = {...identity,company_id,profile_revision:profile.revision,pricing_date:"2026-07-31",lines:[line],
      totals:{total_with_tax:"339",tax:"39",amount_without_tax:"300"},supplements:[{buyer_tax_id,buyer_name},{key:"x",...map}]};
    const plan_hash = "digest";
    if (path==="draft/plan/preview") return json({plan,plan_hash});
    if (method==="POST") revision++;
    const stage = {actual,invoice_number:"1".repeat(20),invoice_date:plan.pricing_date,gross_unit_prices:["113"]};
    const detail = {plan,plan_hash,draft_revision:revision,status:["","planned","verified","staged","confirmed"][revision],
      stage:revision>=3?stage:null,stage_hash:revision>=3?"stamp":null,receipt:revision===4?{stage_hash:"stamp",invoice_number:stage.invoice_number,quantities:{x:"3"}}:null};
    if (path.split("?")[0]==="draft/plans") return json({company_id,plans:revision?[{...plan,...detail}]:[]});
    return json(detail);
  });
  vi.stubGlobal("fetch",fetch);
  const w = mount(View,{props:{company:id?company(id):undefined},global:{plugins:[createPinia()],stubs:{Teleport:true}}});
  const btn = (name:string)=>w.findAll("button").find(b=>b.text()===name)!;
  async function click(name:string){await btn(name).trigger("click");await flushPromises();}
  async function fill(label:string,value:string){
    await w.findAll("label").find(l=>l.text()===label)!.get("input").setValue(value);
  }
  async function paste(){
    await w.get("textarea").setValue(JSON.stringify(actual));
    await click("填入表单");
  }
  return {w,btn,click,fill,paste,faults,calls,setQuota(value:unknown){creditQuota=value;},setStorage(value:unknown){storagePayload=value;}};
}

it("isolates companies, ignores late responses and excludes remote bindings and profile conflicts",async()=>{
  const {w,calls,faults}=setup();
  expect(w.text()).toContain("从左侧选择一家本地公司");
  await w.setProps({company:{...company("server"),bound_source_roles:["cost_invoice_dir"]}});
  expect(w.text()).toContain("服务器来源只读");
  expect(calls).toHaveLength(0);
  let finish!:(r:Response)=>void;
  faults.set("GET profile",()=>new Promise(resolve=>{finish=resolve;}));
  await w.setProps({company:company("a")});
  faults.delete("GET profile");
  await w.setProps({company:company("b")});
  await flushPromises();
  finish(json({revision:30,buyers:{x:"旧公司"},items:{}}));
  await flushPromises();
  expect(w.text()).not.toContain("旧公司");
  await w.get("summary").trigger("click");
  await w.get(".draft-fields input").setValue("123");
  faults.set("GET profile",async()=>json({detail:"只读"},409));
  await w.setProps({company:company("c")});
  await flushPromises();
  expect(w.find(".draft-desk button").exists()).toBe(false);
  expect(w.text()).toContain("服务器来源只读");
  w.unmount();
});

it("requires profile diff confirmation with the original patch and preview hash",async()=>{
  const {w,calls,click,fill}=setup("a");
  await flushPromises();
  await fill("档案购方税号",buyer_tax_id);
  await fill("档案购方名称",buyer_name);
  await w.get("details select").setValue("x");
  await fill("19 位税收编码",map.tax_code);
  await fill("官方简称",map.official_short_cat);
  await fill("小数税率",map.tax_rate);
  await click("预览档案变更");
  expect(w.get('[role="dialog"]').text()).toContain("原映射");
  expect(w.get('[role="dialog"]').text()).toContain(map.tax_code);
  expect(calls.some(c=>c.method==="PUT")).toBe(false);
  const patch = calls.at(-1)!.body;
  await click("确认保存档案");
  expect(calls.find(c=>c.method==="PUT")?.body).toEqual({...patch,confirm:true,preview_hash:"ph"});
  expect(w.text()).toContain("版本 1");
  w.unmount();
});

it("resumes partial stock, checks each supplement, handles 422 and confirms staged evidence separately",async()=>{
  const {w,calls,click,btn,fill,paste,faults}=setup("a");
  await flushPromises();
  expect(w.text()).toContain("回执未核销");
  expect(w.text()).toContain("卖超");
  const boxes = w.findAll('table input[type="checkbox"]');
  expect(boxes.slice(1).every(b=>b.attributes("disabled")!==undefined)).toBe(true);
  await boxes[0]!.setValue(true);
  const qty = w.get("input[placeholder='上限 7.5']");
  await qty.setValue("3");
  await click("校验选行");
  expect(calls.at(-1)?.body).toMatchObject({revision:2,source_revision:"src",selections:[{key:"x",quantity:"3"}]});
  await fill("购方税号",buyer_tax_id);
  await fill("购方名称",buyer_name);
  await fill("可用额度","5000");
  await fill("单价","100");
  for(const [i,v] of Object.values(map).entries()) await w.findAll(".draft-row input")[i+1]!.setValue(v);
  await click("预演单票计划");
  const request = calls.at(-1)?.body;
  expect(request.lines).toEqual([{key:"x",quantity:"3",unit_price:"100",...map}]);
  const checks = w.findAll("label.overview-notice input");
  await checks[0]!.setValue(true);
  expect(btn("确认保存计划").attributes("disabled")).toBeDefined();
  await checks[1]!.setValue(true);
  await click("确认保存计划");
  expect(calls.find(c=>c.path==="draft/plan")?.body).toEqual({plan_hash:"digest",request,confirm:true,draft_revision:0,confirm_supplements:true});
  await w.get("textarea").setValue("<script>danger()</script>");
  await click("填入表单");
  expect(w.text()).toContain("不符合");
  expect(w.find("script").exists()).toBe(false);
  await paste();
  faults.set("POST draft/verify",async()=>json({detail:"第 1 行税额不符"},422));
  await click("核对草稿读回");
  expect(w.text()).toContain("第 1 行税额不符");
  faults.clear();
  await click("核对草稿读回");
  expect(w.text()).toContain("请由人工");
  await click("带入已核对数据");
  await fill("20 位发票号码","1".repeat(20));
  await click("暂存实票回采");
  expect(calls.find(c=>c.path==="draft/stage")?.body.issued.actual).toEqual(actual);
  expect(w.text()).toContain("尚未写入成本台账");
  await click("核对回写数量");
  expect(w.get('[role="dialog"]').text()).not.toContain("stamp");
  expect(w.get('[role="dialog"]').text()).toContain("票号");
  expect(w.text()).not.toContain("digest");
  expect(calls.some(c=>c.path==="draft/confirm")).toBe(false);
  await click("确认回写成本");
  expect(calls.find(c=>c.path==="draft/confirm")?.body).toEqual({draft_revision:3,plan_hash:"digest",stage_hash:"stamp",confirm:true});
  expect(w.text()).toContain("前往成本分析核对");
  await w.get(".draft-desk select").setValue("confirmed");
  expect(calls.at(-1)?.path).toBe("draft/plans?status=confirmed");
  w.unmount();
});

it.each([409,0,503])("locks unknown writes and queries the original digest without replay (%i)",async status=>{
  const {w,calls,click,paste,faults}=setup("a",1);
  await flushPromises();
  await click("查看计划");
  await paste();
  faults.set("POST draft/verify",async()=>{if(!status) throw Error();return json({},status);});
  await click("核对草稿读回");
  expect(w.text()).toContain("已锁定写入");
  expect(w.get("fieldset").attributes("disabled")).toBeDefined();
  expect(calls.slice(-2).map(c=>c.path)).toEqual(["draft/plans","draft/plans/digest"]);
  await click("重新查询结果");
  expect(calls.filter(c=>c.method!=="GET")).toHaveLength(1);
  w.unmount();
});

it("retains an unknown profile PUT across company switches and reads back the affected buyer",async()=>{
  const {w,calls,click,fill,faults}=setup("a");
  await flushPromises();
  await fill("档案购方税号",buyer_tax_id);
  await fill("档案购方名称",buyer_name);
  await click("预览档案变更");
  faults.set("PUT profile",async()=>json({},409));
  faults.set("GET profile",async()=>json({},503));
  await click("确认保存档案");
  expect(w.text()).toContain("锁定写入");
  expect(w.text()).not.toContain("已核对，返回工作台");
  faults.clear();
  await w.setProps({company:company("b")});
  await flushPromises();
  expect(w.text()).not.toContain("锁定写入");
  await w.setProps({company:company("a")});
  await flushPromises();
  expect(w.text()).toContain("读回购方");
  expect(w.text()).toContain("未登记");
  await click("已核对，返回工作台");
  expect(calls.filter(c=>c.method==="PUT")).toHaveLength(1);
  w.unmount();
});

it("uses the approved buyer and explicitly replaces all three code fields only for this plan",async()=>{
  const {w,calls,click,fill,faults}=setup();
  faults.set("GET profile",async()=>json({revision:0,buyers:{[buyer_tax_id]:buyer_name},items:{x:map}}));
  await w.setProps({company:company("a")});
  await flushPromises();
  await w.get('table input[type="checkbox"]').setValue(true);
  await w.get("input[placeholder='上限 7.5']").setValue("3");
  await click("校验选行");
  await fill("购方税号",buyer_tax_id);
  await fill("可用额度","5000");
  await fill("单价","100");
  await w.get(".draft-row input[type=checkbox]").setValue(true);
  const replacement = {tax_code:"1060201070000000001",official_short_cat:"新简称",tax_rate:"0.06"};
  for(const [i,v] of Object.values(replacement).entries()) await w.findAll(".draft-row .draft-fields input")[i+1]!.setValue(v);
  expect(w.text()).toContain(map.tax_code);
  expect(w.text()).toContain(replacement.tax_code);
  await click("预演单票计划");
  const input = calls.at(-1)?.body;
  expect(input.buyer_name).toBeUndefined();
  expect(input.lines[0]).toMatchObject({...replacement,override_tax_code:true});
  expect(calls.some(c=>c.method==="PUT")).toBe(false);
  w.unmount();
});

it("shows the e-tax credit quota read-only beside the draft credit without writing it into the request",async()=>{
  const {w,calls,click,fill,setQuota}=setup("a");
  await flushPromises();
  setQuota({period:today().slice(0,7),available:"5000.00",total:"20000.00"});
  await w.get('table input[type="checkbox"]').setValue(true);
  await w.get("input[placeholder='上限 7.5']").setValue("3");
  await click("校验选行");
  await flushPromises();

  const creditBlock = w.get('[data-testid="etax-credit-quota"]').text();
  expect(creditBlock).toContain("电税只读暂存参考");
  expect(creditBlock).toContain("5000.00");
  expect(creditBlock).toContain("20000.00");
  expect(creditBlock).toContain("版本 7");
  expect(creditBlock).toContain("与计划开票日同月");
  const credit = w.findAll("label").find(l=>l.text()==="可用额度")!.get("input").element as HTMLInputElement;
  expect(credit.value).toBe("");

  await fill("购方税号",buyer_tax_id);
  await fill("购方名称",buyer_name);
  await fill("可用额度","4321");
  await fill("单价","100");
  for(const [i,v] of Object.values(map).entries()) await w.findAll(".draft-row input")[i+1]!.setValue(v);
  await click("预演单票计划");
  expect(calls.at(-1)?.body.available_credit).toBe("4321");
  w.unmount();

  const missing = setup("b");
  await flushPromises();
  await missing.w.get('table input[type="checkbox"]').setValue(true);
  await missing.w.get("input[placeholder='上限 7.5']").setValue("3");
  await missing.click("校验选行");
  await flushPromises();
  expect(missing.w.text()).toContain("暂无电税只读暂存可用额度，可手动填写");
  missing.w.unmount();
});

it("shows the invoicing state-file capacity warning from the storage report",async()=>{
  const {w,click,setStorage}=setup("a");
  await flushPromises();
  expect(w.text()).not.toContain("容量预警");
  setStorage({ok:true,company_id:"a",limit_bytes:2097152,warning_ratio:0.8,max_level:"warning",
    files:[{key:"draft",label:"开票草稿暂存",name:"开票草稿暂存.json",used_bytes:1782579,limit_bytes:2097152,
      ratio:0.85,level:"warning"}],draft_volume_count:1});
  await click("新建单票 / 重读数据");
  expect(w.text()).toContain("容量预警");
  expect(w.text()).toContain("开票草稿暂存 85%");
  expect(w.text()).toContain("已确认草稿可自动归档至历史分卷");

  setStorage({ok:true,company_id:"a",limit_bytes:2097152,warning_ratio:0.8,max_level:"blocked",
    files:[{key:"profile",label:"开票核准档案",name:"开票核准档案.json",used_bytes:2097152,limit_bytes:2097152,
      ratio:1,level:"blocked"}],draft_volume_count:1});
  await click("新建单票 / 重读数据");
  const alertEl = w.get('[data-testid="invoicing-storage-notice"]');
  expect(alertEl.attributes("role")).toBe("alert");
  expect(alertEl.text()).toContain("已达 2 MiB 上限，写入已被拒绝");
  expect(alertEl.text()).toContain("不支持自动分卷");
  w.unmount();
});

it("shows non-current credit quota warning and null amounts without failing manual entry",async()=>{
  const {w,click,setQuota}=setup("a");
  await flushPromises();
  setQuota({period:"2025-01",available:null,total:null});
  await w.get('table input[type="checkbox"]').setValue(true);
  await w.get("input[placeholder='上限 7.5']").setValue("3");
  await click("校验选行");
  await flushPromises();
  const block = w.get('[data-testid="etax-credit-quota"]');
  expect(block.classes()).toContain("overview-notice--warn");
  expect(block.text()).toContain("可用额度 未知 / 授信总额度 未知");
  expect(block.text()).toContain("非本期，仅参考");
  w.unmount();
});
