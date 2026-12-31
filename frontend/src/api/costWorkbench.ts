import type { CostSnapshot, StockInvoicingRow, InvoicingTaskPackage, InvoicingFinding, InvoicingPackageLineInput } from "./costV2";

// A price rounded to cents can imply a different markup. Keep the saved
// parameter for editing, and show the ledger's effective rate separately.
export function lineRules(snapshot: CostSnapshot) {
  return new Map(Object.entries(snapshot.rules).filter(([,r]) => r.scope === "line" &&
    (!r.valid_from || r.valid_from <= snapshot.pricing_date) && (!r.valid_to || r.valid_to >= snapshot.pricing_date))
    .map(entry => [entry[1].item_key, entry] as const));
}

export type LedgerView = "reference" | "details" | "project" | "checks";
export type Basis = "smart" | "actual_only" | "manual_only";
type Amount = string | null;
export interface Evidence { invoice_number: string | null; preview_ref: string | null }
interface HistoryInvoice extends Evidence {
  invoice_date: string | null; buyer_name: string | null; quantity: Amount;
  net_unit_price: Amount; gross_unit_price: Amount; net_amount: Amount; gross_amount: Amount;
}
interface PriceRange { min: Amount; max: Amount; recent: Amount }
export interface Reference extends StockInvoicingRow {
  search_alias: string | null; sources: Evidence[]; batch_pending?: boolean; draft_confirmed?: boolean;
  display_issued_quantity: Amount; display_remaining_quantity: Amount; display_source: StockInvoicingRow["effective_source"];
  reference_net_price: Amount; reference_gross_price: Amount; markup_percent: Amount;
  below_cost: boolean | null; below_latest: boolean | null; latest_purchase_unit_cost: Amount;
  issued_gross?: Amount; remaining_gross?: Amount; actual_gross?: Amount;
  estimated_gross?: Amount; estimated_gross_unit_price?: Amount;
  history: { net_average: Amount; gross_average: Amount; actual_markup_percent: Amount; invoices: HistoryInvoice[];
    red_invoice_count: number; needs_review: boolean; ranges: { net: PriceRange; gross: PriceRange } };
}
export interface Ledger {
  company_id: string; pricing_date: string; view: LedgerView; basis: Basis; revision: string; stock_revision: number;
  source_revision: string; profile_revision: number; remote: boolean; complete: boolean;
  total: number; page: number; page_size: number; items: (Reference | Record<string, unknown>)[];
  summary: null | { item_count: number; issued_count: number; unissued_count: number; purchase_gross: Amount;
    issued_gross: Amount; remaining_gross: Amount; unknown_count: number; danger_count: number; source_counts: Record<string, number>;
    issued_actual_gross?: Amount; issued_estimated_gross?: Amount };
}
export interface Mapping { tax_code: string; official_short_cat: string; tax_rate: string }
export interface Buyer { buyer_name: string; buyer_tax_id: Amount; invoice_count: number }
export interface Recommendation { tax_code: string; tax_rate: Amount; official_short_cat: Amount; source_tier: 1 | 2 | 3 }
export interface Selection extends Mapping {
  row: Reference; unit: string; quantity: string; netPrice: string; grossPrice: string; group: number;
}
export interface InvoiceInput {
  buyer_name: string; buyer_tax_id: string; invoice_type: "special" | "ordinary"; price_mode: "tax_exclusive" | "tax_inclusive";
  available_credit: string; credit_basis: string; lines: InvoicingPackageLineInput[];
}
export interface BatchRequest {
  pricing_date: string; revision: number; source_revision: string; invoices: InvoiceInput[]; limit?: string; limit_basis?: string;
}
export interface BatchPackage {
  schema: "invoicehub.invoicing_task_package/2"; package_hash: string; blocked: boolean; blocks: string[]; warnings: string[];
  invoices: (Omit<InvoiceInput, "lines"> & { serial: string; gate: InvoicingTaskPackage["gate"]; batch_findings: InvoicingFinding[];
    totals: InvoicingTaskPackage["totals"]; lines: (InvoicingPackageLineInput & { below_cost?: boolean; below_latest?: boolean; amount: string; tax_amount: string })[] })[];
  totals: InvoicingTaskPackage["totals"]; can_reserve: boolean;
  reservation_preview: Record<string, { base: string; increment: string; target: string }>;
}
export interface Batch {
  package_hash: string; status: "pending" | "partial" | "reconciled" | "cancelled" | "needs_review";
  pricing_date: string; serials: string[]; items: Record<string, { buyers: string[]; quantity: string;
    reconciled_quantity: Amount; pending_quantity: Amount; cancelled_quantity: Amount }>;
}
export interface Batches { company_id: string; revision: number; source_revision: string; batches: Batch[] }
export const invoiceBase = (id: string) => `/api/v1/companies/${encodeURIComponent(id)}/invoicing`;
export const stockVersion = (l: Ledger) => ({ pricing_date: l.pricing_date, revision: l.stock_revision, source_revision: l.source_revision });
