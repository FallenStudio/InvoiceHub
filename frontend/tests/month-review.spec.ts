import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, expect, it, vi } from "vitest";
import type { Company, CompareRecord, CompareResult, LedgerPayload } from "../src/api/types";
import OverviewDocuments from "../src/components/OverviewDocuments.vue";
import MonthReview from "../src/components/MonthReview.vue";
import PaymentAllocation from "../src/components/PaymentAllocation.vue";
import SalePlanLookup from "../src/components/invoicing/SalePlanLookup.vue";
import { companySourceKey } from "../src/stores/companies";

const company = { id:"co_month", root_path:"synthetic", root_status:"present", subdirs:[
  {key:"expense_reimbursement_dir",relative_path:"费用报销",status:"present"}
]} as unknown as Company;
const data = (value:unknown)=>new Response(JSON.stringify(value));
const button = (title:string)=>Array.from(document.querySelectorAll("button")).find(b=>b.textContent?.trim()===title)!;
afterEach(()=>{ vi.unstubAllGlobals(); document.body.innerHTML=""; });

it("queries after a lost save and flags a later expense conflict without resubmitting",async()=>{
  let puts = 0, reads = 0;
  vi.stubGlobal("fetch",vi.fn(async(url:string,init:RequestInit)=>{
    if (url.endsWith("detect")) return data({subdirs:[]});
    if (init.method==="PUT") {
      const body=JSON.parse(String(init.body));
      expect(body).toMatchObject({action:"empty",kind:"expense",month:"2026-07",revision:0,confirm:true});
      puts++;
      throw Error("lost");
    }
    reads++;
    return data({company_id:company.id,scope:"scope",today:"2026-08",revision:puts,drafts:[],
      sources:{expense:{identity:"directory",reason:reads>2 ? "新增附件" : "",months:[]}},
      empty:puts ? {"expense/2026-07":"directory"} : {}});
  }));
  const wrapper=mount(MonthReview,{attachTo:document.body,global:{plugins:[createPinia()]},
    props:{company,ledger:{} as LedgerPayload,end:"2026-07"}});
  const cell=wrapper.findAll("tbody tr").at(-1)!.findAll("button").at(-1)!;
  await cell.trigger("click"); await flushPromises();
  expect(cell.text()).toBe("空目录");
  button("确认无发生").click(); await flushPromises();
  button("确认保存").click(); await flushPromises();
  expect(cell.text()).toBe("已确认无发生");
  expect(wrapper.text()).toContain("不会自动重发");
  button("重新核对").click(); await flushPromises();
  expect(cell.text()).toContain("无发生待复核");
  expect(button("撤回无发生")).toBeTruthy();
  expect(puts).toBe(1);
  wrapper.unmount();
});

it("invalidates a local review when the directory is hidden or bound to a different source",()=>{
  const key=companySourceKey(company);
  expect(companySourceKey({...company,bound_source_roles:["expense_reimbursement_dir"]})).not.toBe(key);
  expect(companySourceKey({...company,subdirs:company.subdirs.map(s=>({...s,hidden:true}))})).not.toBe(key);
});

it("checks amount ceilings in cents and protects unsaved entries across payment choices",async()=>{
  const row=(id:string,party:string,date:string,remaining:string)=>({
    id,invoice_number:id,invoice_date:date,amount:"0.30",counterpart:party,source_file:id,
    allocation:{key:id,date,party,allocated:"0.00",remaining}
  } satisfies CompareRecord);
  const a=row("a","甲","2026-06-01","0.30"), b=row("b","甲","2026-06-02","0.50");
  const payment=row("p","甲","2026-07-01","0.30");
  const book={side:"receivable",allocation_token:"token",records:{
    a:[a,b,row("other","乙","2026-06-01","1.00"),row("later","甲","2026-08-02","1.00")],
    b:[payment,row("pre","甲","2026-05-01","0.30")]
  }} as unknown as CompareResult;
  const wrapper=mount(PaymentAllocation,{props:{book,row:a,fromInvoice:true,busy:false,error:""}});
  const select=document.querySelector("select")!;
  expect(select.options.length).toBe(2);
  select.value="p"; select.dispatchEvent(new Event("change")); await flushPromises();
  const inputs=document.querySelectorAll("input");
  expect(inputs).toHaveLength(2);
  const enter=async (i:number,value:string)=>{
    inputs[i]!.value=value; inputs[i]!.dispatchEvent(new Event("input")); await flushPromises();
  };
  await enter(0,"0.101");
  expect(button("确认保存分摊").disabled).toBe(true);
  await enter(0,"0.10"); await enter(1,"0.21");
  expect(document.body.textContent).toContain("合计超过本笔收款金额");
  expect(select.disabled).toBe(true);
  await enter(1,"0.20");
  expect(document.body.textContent).toContain("本笔剩余 0.00 元");
  button("确认保存分摊").click();
  expect(wrapper.emitted("save")).toEqual([[{side:"receivable",flow:"p",token:"token",action:"allocate",lines:{a:"0.10",b:"0.20"}}]]);
  wrapper.unmount();
});

it("distinguishes an exact staged number from historical candidates and displays server differences read-only",async()=>{
  const totals={total_with_tax:"113.00",amount_without_tax:"100.00",tax:"13.00"};
  const calls:string[]=[];
  vi.stubGlobal("fetch",vi.fn(async(url:string,init:RequestInit)=>{
    calls.push(init.method || "GET");
    if (url.endsWith("with_sales=true")) return data({company_id:company.id,plans:[
      {plan_hash:"exact",invoice_number:"123",status:"staged",totals},
      {plan_hash:"test",candidate_numbers:["123"],status:"planned",totals},
      {plan_hash:"skip",candidate_numbers:["234"],status:"planned",totals}
    ]});
    if (url.endsWith("test/candidates")) return data({company_id:company.id,plan_hash:"test",
      items:[{number:"123",buyer:"客户",differences:["数量"],lines:[{内部项目名称:"材料"}]}]});
    return data({plan_hash:"test",draft_revision:1,status:"planned",plan:{company_id:company.id,totals,lines:[{key:"1",item_name:"材料"}]}});
  }));
  const wrapper=mount(SalePlanLookup,{props:{companyId:company.id,number:"123"}});
  await flushPromises();
  expect(button("票号一致 · 第 1 份")).toBeTruthy();
  expect(document.body.textContent).not.toContain("skip");
  expect(document.body.textContent).not.toContain("exact");
  expect(document.body.textContent).not.toContain("test");
  button("候选计划 · 第 2 份").click(); await flushPromises();
  expect(document.body.textContent).toContain("差异待核对 · 数量");
  expect(calls).toEqual(["GET","GET","GET","GET"]);
  wrapper.unmount();
});

it("retains the sales invoice trace when both comparisons return the same receipt",async()=>{
  vi.stubGlobal("IntersectionObserver",undefined);
  vi.stubGlobal("fetch",vi.fn(async(url:string)=>{
    const sales=url.includes("issued_invoice_dir");
    return data({state:"ok",records:{a:[]},receipts:[{
      id:"receipt:1",amount:"60.00",invoice_date:"2026-07-02",source_file:"合成回单.pdf",
      detail:{label:"回单",record_ids:{a:sales ? ["inv:1"] : [],b:["flow:1"]},steps:sales ? ["关联发票 · 123"] : []}
    }]});
  }));
  const wrapper=mount(OverviewDocuments,{attachTo:document.body,props:{company,start:"",end:"",active:true}});
  await flushPromises();
  expect(wrapper.findAll(".overview-doc")).toHaveLength(1);
  button("识别字段与流水 ›").click(); await flushPromises();
  const drawer=wrapper.get('[role="dialog"]');
  expect(drawer.text()).toContain("销项发票 1 条");
  expect(drawer.text()).toContain("关联发票 · 123");
  expect(drawer.text()).not.toContain("下方并排");
  wrapper.unmount();
});

it("rechecks close items from saved data and shows only a matching voucher revision",async()=>{
  const draft="凭证草稿_2026-07_2026-07.xlsx";
  const item={group:"correction",code:"correcting",title:"更正中",number:"009",kind:"",keyword:"",detail:"复核原导出"};
  let reads=0, revision="r1";
  vi.stubGlobal("fetch",vi.fn(async(url:string,init:RequestInit)=>{
    expect(init.method).toBe("GET");
    if (url.includes("/month-review/closing?")) {
      expect(url).toContain("month=2026-07");
      const items = reads++===0 ? [item] : [];
      return data({company_id:company.id,month:"2026-07",draft,drafts:[draft],revision:"r1",
        items,counts:{missing:0,difference:0,correction:items.length,review:0},voucher_count:1,closed_corrections:1-items.length});
    }
    return data({name:draft,revision,vouchers:[{month:"2026-07",number:"009",source:"已保存的原始凭证",lines:[]}]});
  }));
  const wrapper=mount(MonthReview,{attachTo:document.body,global:{plugins:[createPinia()]},
    props:{company,ledger:{} as LedgerPayload,end:"2026-07"}});
  button("结账前核查").click(); await flushPromises();
  button("查看分录").click(); await flushPromises();
  expect(document.body.textContent).toContain("已保存的原始凭证");
  button("收起分录").click(); await flushPromises();
  revision="r2";
  button("查看分录").click(); await flushPromises();
  expect(document.body.textContent).toContain("审核表已变化");
  expect(document.body.textContent).not.toContain("已保存的原始凭证");
  button("重新核验").click(); await flushPromises();
  expect(document.body.textContent).toContain("已记录更正结果 1 张");
  expect(document.body.textContent).not.toContain("复核原导出");
  wrapper.unmount();
});

it("drops an outdated closing response after the user changes the month",async()=>{
  let resolveOld!:(r:Response)=>void;
  const old=new Promise<Response>(resolve=>{resolveOld=resolve;});
  const result=(month:string)=>data({company_id:company.id,month,drafts:[],draft:"",items:[],counts:{}});
  vi.stubGlobal("fetch",vi.fn(async(url:string)=>url.includes("month=2026-07") ? old : result("2026-06")));
  const wrapper=mount(MonthReview,{attachTo:document.body,global:{plugins:[createPinia()]},
    props:{company,ledger:{} as LedgerPayload,end:"2026-07"}});
  button("结账前核查").click(); await flushPromises();
  const month=document.querySelector<HTMLInputElement>('.close-check input[type=month]')!;
  month.value="2026-06"; month.dispatchEvent(new Event("input")); await flushPromises();
  resolveOld(result("2026-07")); await flushPromises();
  expect(document.querySelector(".close-check .scope")?.textContent).toContain("2026-06");
  expect(document.querySelector(".close-check .scope")?.textContent).not.toContain("2026-07");
  wrapper.unmount();
});
