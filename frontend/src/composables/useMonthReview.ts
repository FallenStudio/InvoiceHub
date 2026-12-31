import { reactive } from "vue";
import type { BankTransactionsPayload, CompareRecord } from "../api/types";

export const REVIEW_ROLES = {
  input: "cost_invoice_dir",
  output: "issued_invoice_dir",
  bank: "bank_flow_dir",
  receipt: "bank_flow_dir",
  deduction: "input_deduction_dir",
  payroll: "payroll_social_dir",
  expense: "expense_reimbursement_dir",
} as const;

export const REVIEW_LABELS = {
  input: "进项发票",
  output: "销项发票",
  bank: "银行流水",
  receipt: "匹配回单",
  deduction: "抵扣清单",
  payroll: "社保确认",
  expense: "费用报销",
} as const;

export type ReviewKind = keyof typeof REVIEW_LABELS;
export const REVIEW_KINDS = Object.keys(REVIEW_LABELS) as ReviewKind[];

export interface MonthReviewServerData {
  company_id: string;
  revision: number;
  scope: string;
  today: string;
  drafts: string[];
  empty: Record<string, string>;
  sources: Record<
    ReviewKind,
    {
      identity?: string;
      months?: string[];
      reason: string;
      statistics?: { file: string; period: string | null }[];
    }
  >;
}

export interface MonthReviewPayrollData {
  confirmed: Record<string, { 单位部分: string; 个人部分: string; 来源: string }>;
  months: { month: string }[];
}

export interface MonthReviewTodo {
  kind: ReviewKind;
  m: string;
  text: string;
  severity?: "warn" | "info";
}

export interface MonthReviewBankMonthStat {
  rows: number;
  matched: number;
  unmatched: number;
  ambiguous: number;
  standaloneReceipts: number;
  missing: boolean;
  complete: boolean;
  balanceChainOk: boolean;
  sourceConflict: boolean;
}

export interface MonthReviewViewState {
  companyId: string;
  until: string;
  selectedMonth: string;
  selectedKind: ReviewKind | "";
  scrollTop: number;
  scrollLeft: number;
  focusCell: string;
  keyword: string;
  draftRef: string;
  sourceRevision: string;
}

const MONTH_RE = /^\d{4}-(0[1-9]|1[012])$/;

export function isValidMonth(value: unknown): value is string {
  return typeof value === "string" && MONTH_RE.test(value);
}

export function isValidReviewKind(value: unknown): value is ReviewKind {
  return typeof value === "string" && value in REVIEW_LABELS;
}

export function monthOfCompareRecord(record: CompareRecord): string {
  return record.invoice_date.replace(/^(\d{4})[-/.年](\d{1,2}).*/, (_, y, m) => `${y}-${m.padStart(2, "0")}`);
}

export function formatMonthHeading(month: string): string {
  if (!isValidMonth(month)) return month;
  const [y, m] = month.split("-");
  return `${y} 年 ${Number(m)} 月`;
}

export function computeMonthWindow(until: string, fallbackMonth: string): string[] {
  const anchor = isValidMonth(until) ? until : fallbackMonth;
  return Array.from({ length: 6 }, (_, i) => {
    const date = new Date(`${anchor}-01T00:00:00Z`);
    date.setUTCMonth(date.getUTCMonth() - 5 + i);
    return date.toISOString().slice(0, 7);
  });
}

// Per-company runtime state for M3 monthly review navigation.
// Preserves matrix position, highlighted cell, filter keyword and draft selection across
// /review/monthly <-> /review/monthly/:month/:kind transitions without leaking across companies.
const reviewStateByCompany = reactive<Record<string, MonthReviewViewState>>({});

export function getReviewViewState(
  companyId: string,
  sourceRevision: string,
  defaultUntil: string,
): MonthReviewViewState {
  const existing = reviewStateByCompany[companyId];
  if (existing) {
    if (existing.sourceRevision !== sourceRevision) {
      // Source changed: keep the user's month window and cell anchor, but mark the new revision
      // so views refresh data instead of reusing stale preview tokens or counts.
      existing.sourceRevision = sourceRevision;
    }
    return existing;
  }
  const created: MonthReviewViewState = {
    companyId,
    until: defaultUntil,
    selectedMonth: "",
    selectedKind: "",
    scrollTop: 0,
    scrollLeft: 0,
    focusCell: "",
    keyword: "",
    draftRef: "",
    sourceRevision,
  };
  reviewStateByCompany[companyId] = created;
  return created;
}

export function saveReviewViewState(companyId: string, patch: Partial<MonthReviewViewState>): void {
  const current = reviewStateByCompany[companyId];
  if (!current) return;
  Object.assign(current, patch);
}

export function resetReviewViewStates(): void {
  for (const key of Object.keys(reviewStateByCompany)) delete reviewStateByCompany[key];
}

// Aggregate M2 /bank/transactions periods & standalone receipts into structured per-month stats.
// Decouples bank/receipt coverage from invoice /compare and eliminates display-string regex parsing.
export function aggregateBankMonthStats(
  payload: BankTransactionsPayload | null | undefined,
  standaloneByMonth: Record<string, number> = {},
): Record<string, MonthReviewBankMonthStat> {
  const result: Record<string, MonthReviewBankMonthStat> = {};
  if (!payload) return result;
  for (const p of payload.periods ?? []) {
    const prev = result[p.month];
    if (!prev) {
      result[p.month] = {
        rows: p.rows,
        matched: p.matched_rows,
        unmatched: p.unmatched_rows,
        ambiguous: p.ambiguous_rows,
        standaloneReceipts: standaloneByMonth[p.month] ?? 0,
        missing: p.missing,
        complete: p.ok && !p.missing && p.period_coverage_ok,
        balanceChainOk: p.balance_chain_ok,
        sourceConflict: p.source_conflict,
      };
    } else {
      prev.rows += p.rows;
      prev.matched += p.matched_rows;
      prev.unmatched += p.unmatched_rows;
      prev.ambiguous += p.ambiguous_rows;
      prev.missing = prev.missing || p.missing;
      prev.complete = prev.complete && p.ok && !p.missing && p.period_coverage_ok;
      prev.balanceChainOk = prev.balanceChainOk && p.balance_chain_ok;
      prev.sourceConflict = prev.sourceConflict || p.source_conflict;
    }
  }
  for (const [m, count] of Object.entries(standaloneByMonth)) {
    if (!result[m] && count > 0) {
      result[m] = {
        rows: 0,
        matched: 0,
        unmatched: 0,
        ambiguous: 0,
        standaloneReceipts: count,
        missing: false,
        complete: true,
        balanceChainOk: true,
        sourceConflict: false,
      };
    }
  }
  return result;
}
