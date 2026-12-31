import { request } from "./client";
import { invoiceBase, type Buyer, type Mapping, type Recommendation } from "./costWorkbench";
import type { StockInvoicingView, StockInvoicingRow, InvoicingTaskPackage } from "./costV2";

export const states = { planned: "待核对", verified: "已核对", staged: "已暂存", confirmed: "已回写" };
export type Status = keyof typeof states;
export type StockRow = StockInvoicingRow & { draft_confirmed?: boolean; batch_pending?: boolean };
export type Stock = Omit<StockInvoicingView, "items"> & { items: StockRow[] };
export type Version = Pick<Stock, "pricing_date" | "source_revision" | "revision">;
export type CartTransfer = Version & {
  company_id:string; invoice:import("./costWorkbench").InvoiceInput; categories:Record<string,string>;
};
export interface Entries { buyers: Record<string,string>; items: Record<string,Partial<Mapping>> }
export interface Profile extends Entries { revision: number }
export type Patch = Entries & Omit<Version,"revision"> & { profile_revision: number };
export interface Selection { key: string; quantity: string }
export interface Bound extends Version {
  company_id: string; stage: string;
  lines: { source_key: string; item_name: string; spec: string; unit: string; quantity: string; available_quantity: string }[];
}
interface Identity { buyer_tax_id: string; buyer_name: string; invoice_type: string; price_mode: string }
export type PlanRequest = Version & Omit<Identity,"buyer_name"> & {
  buyer_name?: string; available_credit: string; credit_basis: string;
  lines: (Selection & Partial<Mapping> & { unit_price: string; override_tax_code?: true })[];
};
export interface ActualLine {
  name: string; spec: string; unit: string; tax_code: string; tax_rate: string;
  quantity: string; unit_price: string; amount: string; tax_amount: string;
}
export interface Actual extends Identity { total_with_tax: string; lines: ActualLine[] }
export interface Issued { actual: Actual; invoice_number: string; invoice_date: string }
export interface Plan extends Identity, Version {
  company_id: string; profile_revision: number;
  lines: (Omit<ActualLine,"name"> & Mapping & { key:string; item_name:string })[];
  totals: InvoicingTaskPackage["totals"];
  supplements: (Partial<Mapping & Pick<Identity,"buyer_tax_id"|"buyer_name">> & {
    key?:string; previous?:Partial<Mapping>; override?:Mapping;
  })[];
}
export interface Preview { plan_hash: string; plan: Plan }
export interface Summary extends Identity {
  candidate_numbers?:string[]|null;
  pricing_date: string; status: Status; plan_hash: string; draft_revision: number;
  invoice_number: string | null; totals: Plan["totals"];
}
export interface Detail extends Preview {
  status: Status; draft_revision: number; stage_hash: string | null;
  stage: (Issued & { gross_unit_prices: string[] }) | null;
  receipt: { quantities: Record<string,string>; stage_hash: string; invoice_number: string } | null;
}
export interface InvoicingStorageFile {
  key: "profile" | "draft" | "stock_estimate"; label: string; name: string;
  used_bytes: number; limit_bytes: number; ratio: number; level: "normal" | "warning" | "blocked";
}
export interface InvoicingStorage {
  ok: true; company_id: string; limit_bytes: number; warning_ratio: number;
  max_level: "normal" | "warning" | "blocked"; files: InvoicingStorageFile[]; draft_volume_count: number;
}
export type Command =
  | { action:"plan"; request:PlanRequest; confirm:true; confirm_supplements?:true }
  | { action:"verify"; actual:Actual }
  | { action:"stage"; issued:Issued }
  | { action:"confirm"; stage_hash:string; confirm:true };

export function drafts(id: string) {
  const base = invoiceBase(id);
  const plans = base + "/draft/plans";
  function profile(value: Profile) {
    if (!Number.isInteger(value?.revision) || !value.buyers || !value.items) throw Error("档案响应不完整");
    return value;
  }
  // A truncated success response cannot authorize the next write. Recover by GET.
  function detail(hash: string, value: Detail, minimum = 1) {
    if (!Number.isInteger(value?.draft_revision) || !value.status || value.plan_hash !== hash || value.plan?.company_id !== id || !value.plan.lines?.length ||
        Object.keys(states)[value.draft_revision - 1] !== value.status || value.draft_revision < minimum ||
        (value.draft_revision >= 3 && (!value.stage_hash || !value.stage?.invoice_number || !value.stage.actual?.lines?.length || !value.stage.gross_unit_prices)) ||
        (value.status === "confirmed" && (!value.receipt || value.receipt.stage_hash !== value.stage_hash || value.receipt.invoice_number !== value.stage?.invoice_number)))
      throw Error("计划响应不完整，请查询原计划");
    return value;
  }
  return {
    profile: async () => profile(await request<Profile>(base + "/profile")),
    previewProfile: (body:Patch) => request<{ previous:Profile; profile:Entries; preview_hash:string }>(
      base + "/profile/preview", {method:"POST", body}),
    save: async (patch:Patch, preview_hash:string) => profile(await request<Profile>(base+"/profile",
      {method:"PUT", body:{...patch, preview_hash, confirm:true}})),
    buyers: (date:string) => request<{buyers:Buyer[]}>(base+"/buyers?pricing_date="+date),
    codes: (pricing_date:string,key:string) => request<{recommendations:Recommendation[]}>(
      base+"/tax-code-recommendations?"+new URLSearchParams({pricing_date,key})),
    stock: (date:string) => request<Stock>("/api/v1/companies/"+encodeURIComponent(id)+"/cost-analysis/v2/stock-invoicing?pricing_date="+date),
    select: (body: Version & { selections:Selection[] }) => request<Bound>(base+"/draft/preview",{method:"POST",body}),
    preview: (body:PlanRequest) => request<Preview>(base+"/draft/plan/preview",{method:"POST",body}),
    candidates: (hash:string)=>request<{company_id:string;plan_hash:string;items:{
      number:string;date:string;buyer:string;differences:string[];lines:Record<string,string>[]
    }[]}>(plans+"/"+encodeURIComponent(hash)+"/candidates"),
    async list(status:Status|"", withSales=false) {
      const result = await request<{company_id:string;plans:Summary[]}>(plans+(status ? "?status="+status : withSales ? "?with_sales=true" : ""));
      if (result?.company_id !== id || !Array.isArray(result.plans)) throw Error("计划列表响应异常");
      return result.plans;
    },
    storage: async () => {
      const data = await request<InvoicingStorage>(base + "/storage");
      if (!data || data.company_id !== id || !Array.isArray(data.files) || !["normal", "warning", "blocked"].includes(data.max_level))
        throw Error("容量响应不完整");
      return data;
    },
    read: async (hash:string) => detail(hash,await request<Detail>(plans+"/"+encodeURIComponent(hash))),
    async advance(plan_hash:string, {action,...payload}:Command) {
      const draft_revision = {plan:0,verify:1,stage:2,confirm:3}[action];
      return detail(plan_hash,await request<Detail>(base+"/draft/"+action,
        {method:"POST",body:{plan_hash,draft_revision,...payload}}),draft_revision+1);
    },
  };
}
export type DraftApi = ReturnType<typeof drafts>;
export const mappingFields = { tax_code:"19 位税收编码", official_short_cat:"官方简称", tax_rate:"小数税率" };
export function mappingText(m?:Partial<Mapping>) {
  return [m?.tax_code,m?.official_short_cat,m?.tax_rate].map(x=>x || "—").join(" / ");
}
