// Company cost V2 contract (/api/v1/companies/{id}/cost-analysis/v2). Every amount is an exact
// decimal string and unknown stays null; views must show "—"/待核对 rather than coerce to 0.
// Writes are always preview → explicit confirm with the preview_hash the user saw; a 409
// means the sources moved and the view rereads instead of replaying the write.
import { ApiError } from "./client";
import { money } from "../format";

export type RuleScope = "company" | "item" | "customer" | "customer_item" | "line";
export type RuleKind = "markup" | "gross_margin" | "fixed_addition" | "fixed_price" | "tiered" | "market";
export type PriceBasis = "net" | "gross";
export interface Rounding { increment: string; ending: string; mode: "ceil" | "floor" | "half_up"; basis: PriceBasis }
export interface Tier { from: string; kind: Exclude<RuleKind, "tiered" | "market">; value: string; price_basis?: PriceBasis }
export interface PricingRule {
  scope: RuleScope; customer: string; item_key: string; kind: RuleKind; value?: string;
  valid_from: string; valid_to: string; price_basis: PriceBasis; tax_method: "ordinary" | "special";
  output_tax_rate_percent?: string; minimum_margin_percent?: string; rounding?: Rounding;
  tier_basis?: "quantity" | "amount"; tiers?: Tier[];
}
export interface AppliedRule extends PricingRule { id: string; source: "saved" | "legacy" | "manual" | "fallback" }
export interface IssuedFigures { source: string; quantity: string | null; net_amount: string | null; tax_amount: string | null; gross_amount: string | null; invoice_count?: number }
export interface V1Reference { cost_unit_price: string | null; net_unit_price: string | null; gross_unit_price: string | null; markup_percent: string; cost_basis: string; basis: string }
export interface CostItem {
  key: string; name: string; spec: string; unit: string; quantity: string; category_key: string; account_code: string;
  closing_quantity: string | null; closing_amount: string | null; closing_weighted_unit_cost: string | null;
  historical_average_unit_cost: string | null; latest_purchase_unit_cost: string | null; latest_purchase_date: string | null;
  cost_tax_basis: string; output_tax_rate_percent: string; legacy_markup_percent: string | null;
  legacy_state: "active" | "migrated" | null; v1_reference: V1Reference;
  manual_issued_snapshot: IssuedFigures; actual_issued: IssuedFigures | null; issued: IssuedFigures; warnings: string[];
}
export interface BookReconciliationRow {
  key?: string; account_code: string; name: string; unit: string; state: "matched" | "different" | "needs_review" | "unassigned";
  expected_quantity?: string; expected_amount?: string; book_quantity: string | null; book_amount: string | null;
  quantity_difference: string | null; amount_difference: string | null;
}
export interface CostInventoryOpening {
  source?: "zero" | "confirmed_snapshot" | "ledger" | string;
  month?: string | null;
  read_months?: string[];
  files?: string[];
  error?: string;
}
export interface CostInventoryItem {
  key: string;
  name: string;
  unit: string;
  account_code?: string;
  open_qty?: string | null;
  open_amount?: string | null;
  end_qty?: string | null;
  end_amount?: string | null;
}
export interface CostSnapshot {
  company_id: string; pricing_date: string; revision: string; rules_revision: number; rules: Record<string, PricingRule>;
  legacy_migrated: string[]; customers: string[]; default_markup_percent: string; items: CostItem[]; complete: boolean;
  warnings: CostWarning[]; basis_label: string;
  sources: Record<string, { freshness?: { state: string; message?: string } }>;
  book_reconciliation: { state: string; message: string; missing_months: string[]; items: BookReconciliationRow[] };
  inventory?: {
    opening?: CostInventoryOpening;
    first_month?: string | null;
    items?: CostInventoryItem[];
  };
}
export interface MarketReference { unit_price: string; price_basis: PriceBasis; observed_on: string; valid_to: string; source: string }
export interface ContractReference { unit_price: string; price_basis: PriceBasis }
export interface ContractComparison extends ContractReference {
  compared_unit_price: string | null; difference_unit_price: string | null; deviation_percent: string | null;
}
export interface QuoteLine {
  key: string; quantity: string; output_tax_rate_percent?: string; tier_amount?: string;
  market_reference?: MarketReference; contract_reference?: ContractReference;
}
export interface QuoteRow {
  key: string; name: string; spec: string; unit: string; cost_unit_price: string | null; rule: AppliedRule; overridden_rules: AppliedRule[];
  quantity: string; output_tax_rate_percent: string; net_unit_price: string | null; gross_unit_price: string | null;
  net_amount: string | null; tax_amount: string | null; gross_amount: string | null; markup_percent: string | null;
  gross_margin_percent: string | null; state: "priced" | "needs_review"; warnings: string[]; steps: string[];
  tier?: { basis: string; metric: string; from: string; to: string | null; kind: string; value: string };
  market_reference?: MarketReference | null; contract_reference?: ContractComparison | null; minimum_net_unit_price?: string;
}

export type StockInvoicingState = "unissued" | "estimate_only" | "auto_reconciled" | "actual_only" | "mismatch" | "oversold" | "needs_review";
export interface StockInvoicingRow {
  key: string; name: string; spec: string; unit: string;
  purchase_quantity: string; estimated_quantity: string | null;
  has_sales_invoices: boolean; sales_invoice_count: number; actual_issued_quantity: string | null;
  effective_issued_quantity: string | null; effective_source: "none" | "manual_estimate" | "sales_invoices" | "unknown";
  remaining_quantity: string | null; quantity_difference: string | null; legacy_v1_invoiced_quantity: string | null;
  state: StockInvoicingState; state_label: string; mismatch_reason: string | null;
  highlight_danger: boolean; diff_fingerprint: string | null; alert_acknowledged: boolean; alert_pending: boolean;
  closing_weighted_unit_cost: string | null; output_tax_rate_percent: string; warnings: string[];
}
export interface StockInvoicingAlert {
  key: string; name: string; spec: string; unit: string;
  state: StockInvoicingState; state_label: string; mismatch_reason: string | null;
  purchase_quantity: string; estimated_quantity: string | null; actual_issued_quantity: string | null;
  quantity_difference: string | null; diff_fingerprint: string; message: string;
}
export interface StockInvoicingSummary {
  total: number; unissued: number; estimate_only: number; auto_reconciled: number;
  actual_only: number; mismatch: number; oversold: number; needs_review: number;
  danger_count: number; unacknowledged_count: number;
}
export interface StockInvoicingView {
  company_id: string; pricing_date: string; revision: number; source_revision: string; complete: boolean;
  estimates: Record<string, string>; acknowledged_diffs: Record<string, string>;
  items: StockInvoicingRow[]; unacknowledged_alerts: StockInvoicingAlert[];
  summary: StockInvoicingSummary; sources: CostSnapshot["sources"]; warnings: CostWarning[]; basis_label: string;
}
export interface StockInvoicingChange {
  key: string; name: string; spec: string; unit: string;
  purchase_quantity: string; before_estimated: string | null; after_estimated: string | null;
  actual_issued_quantity: string | null; after_effective_quantity: string | null;
  after_remaining_quantity: string | null; after_state: StockInvoicingState;
  after_state_label: string; highlight_danger: boolean;
}
export interface StockInvoicingPreview {
  company_id: string; pricing_date: string; revision: number; source_revision: string; preview_hash: string;
  before_estimates: Record<string, string>; after_estimates: Record<string, string>;
  changes: StockInvoicingChange[]; unacknowledged_alerts: StockInvoicingAlert[]; summary: StockInvoicingSummary;
}

export interface InvoicingFindingExplanation {
  title: string; beginner: string; intermediate: string; reference: string; policy_reviewed: boolean;
}
export interface InvoicingFinding {
  code: string; severity: "block" | "warn" | "info"; message: string;
  line_no: number | null; facts: Record<string, unknown>; explanation: InvoicingFindingExplanation;
}
export interface InvoicingStockWarning {
  key: string; name: string; spec: string; requested_quantity: string; remaining_quantity: string; message: string;
}
export interface InvoicingPackageLineInput {
  key: string; item_name?: string; spec?: string; unit?: string; tax_code: string;
  rate_kind: "taxable" | "exempt" | "non_taxable" | "zero_rate";
  quantity: string; unit_price: string; tax_rate?: string; discount_amount?: string;
  preferential_policy?: string; coal_type?: string;
}
export interface InvoicingTaskPackage {
  ok: boolean; schema: string; package_hash: string; company_id: string; company_name: string;
  pricing_date: string; source_revision: string; recommended_channel: string;
  recommended_channel_reason: string; skill_ref: string; blocked: boolean;
  gate: { blocked: boolean; findings: InvoicingFinding[] };
  batch_findings: InvoicingFinding[];
  stock_warnings: InvoicingStockWarning[];
  totals: { total_with_tax: string; tax: string; amount_without_tax: string };
  invoice: Record<string, unknown>;
  safety_boundary: string;
}
export interface QuoteRequest { revision: string; pricing_date: string; customer: string; lines: QuoteLine[] }
export interface RulesPreviewRequest extends QuoteRequest { rules_revision: number; rules: Record<string, PricingRule>; legacy_migrated?: string[] }
export interface RulesPreview { revision: string; rules_revision: number; preview_hash: string; before: QuoteRow[]; after: QuoteRow[]; rules: Record<string, PricingRule>; legacy_migrated: string[] }
export interface MigrationRow {
  key: string; name: string; spec: string; unit: string; output_tax_rate_percent: string;
  legacy_markup_percent: string | null; legacy_state: "active" | "migrated" | null; v1: V1Reference;
  v2: { cost_unit_price: string | null; historical_average_unit_cost: string | null; latest_purchase_unit_cost: string | null;
    rule: { id: string; source: AppliedRule["source"]; scope: RuleScope; kind: RuleKind; value?: string; price_basis: PriceBasis };
    net_unit_price: string | null; gross_unit_price: string | null; state: string; warnings: string[]; steps: string[] };
  v2_without_legacy: { rule: { id: string; source: string; kind: RuleKind; value?: string }; net_unit_price: string | null; gross_unit_price: string | null; state: string } | null;
  difference_net_unit_price: string | null; state: "same" | "different" | "needs_review"; warnings: string[];
}
export interface MigrationView {
  pricing_date: string; revision: string; rules_revision: number; legacy_migrated: string[]; complete: boolean; rows: MigrationRow[];
  summary: Record<"same" | "different" | "needs_review" | "legacy_active" | "legacy_migrated" | "legacy_none", number>; basis_label: string;
}

export const RULE_KIND_LABELS: Record<RuleKind, string> = {
  markup: "加价率", gross_margin: "目标毛利率", fixed_addition: "固定加价额", fixed_price: "固定价", tiered: "阶梯", market: "市场参照",
};
export const RULE_SCOPE_LABELS: Record<RuleScope, string> = {
  line: "单行", customer_item: "客户 × 品目", customer: "客户", item: "品目", company: "公司默认",
};
export const RULE_SOURCE_LABELS: Record<AppliedRule["source"], string> = {
  saved: "已保存规则", legacy: "旧行级加价率", manual: "单行临时", fallback: "默认加价率",
};

export function costBase(companyId: string): string {
  return `/api/v1/companies/${encodeURIComponent(companyId)}/cost-analysis/v2`;
}

export function today(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

// Same 0–8 decimal, ≤15 integer digit shape the backend enforces; the view rejects before posting.
export function decimalText(value: string): boolean {
  return /^(?:0|[1-9]\d{0,14})(?:\.\d{1,8})?$/.test(value.trim());
}

// Weighted unit costs arrive at 50-digit precision. Display them half-up to 4 decimals on the
// string (no float); callers keep the exact value in a title and never post the shortened text.
export function unitCost(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "未知";
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value);
  if (!match) return value;
  const [, sign = "", whole = "", fraction = ""] = match;
  if (fraction.length <= 4) return money(value);
  const scaled = BigInt(whole + fraction.slice(0, 4)) + (Number(fraction[4]) >= 5 ? 1n : 0n);
  const text = scaled.toString().padStart(5, "0");
  return money(`${sign}${text.slice(0, -4)}.${text.slice(-4)}`.replace(/\.?0+$/, "") || "0");
}

export type CostWarning = string | { code?: string; message: string };
export function warningText(warning: CostWarning): string {
  return typeof warning === "string" ? warning : warning.message;
}

export function ruleSummary(rule: Pick<PricingRule, "kind" | "value" | "price_basis" | "tier_basis" | "tiers">): string {
  if (rule.kind === "tiered") return `阶梯（按${rule.tier_basis === "amount" ? "金额" : "数量"}，${rule.tiers?.length ?? 0} 档）`;
  if (rule.kind === "fixed_price") return `固定${rule.price_basis === "gross" ? "含税" : "除税"}价 ${rule.value}`;
  if (rule.kind === "fixed_addition") return `成本 + ${rule.value}`;
  if (rule.kind === "market") return `市场价，底线加价 ${rule.value}%`;
  return `${RULE_KIND_LABELS[rule.kind]} ${rule.value}%`;
}

// V2 exports are in-memory attachments (never written beside v1 workbooks). The response is
// read as a blob and saved through a temporary link; JSON errors surface as ApiError.
export async function downloadPost(path: string, body: unknown, filename: string): Promise<void> {
  const response = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), credentials: "same-origin" })
    .catch(() => { throw new ApiError("无法连接本机服务", 0); });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string; error?: { code?: string } } | null;
    throw new ApiError(payload?.detail ?? `导出失败（HTTP ${response.status}）`, response.status, payload?.error?.code ?? "");
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export interface TemplateExportMeta {
  version: string;
  kind: string;
  sha256: string;
}

export async function exportInvoicingTemplatePost(path: string, body: unknown, fallbackFilename: string): Promise<TemplateExportMeta> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    credentials: "same-origin",
  }).catch(() => { throw new ApiError("无法连接本机服务", 0); });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string; error?: { code?: string }; findings?: InvoicingFinding[] } | null;
    throw new ApiError(payload?.detail ?? `官方模板填充失败（HTTP ${response.status}）`, response.status, payload?.error?.code ?? "", payload?.findings);
  }
  const version = response.headers.get("X-InvoiceHub-Template-Version") ?? "";
  const kind = response.headers.get("X-InvoiceHub-Template-Kind") ?? "";
  const sha256 = response.headers.get("X-InvoiceHub-Output-Sha256") ?? "";
  const filename = version ? `etax-${kind || "template"}-${version.replace(/[:;]/g, "_")}-ready.xlsx` : fallbackFilename;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return { version, kind, sha256 };
}
