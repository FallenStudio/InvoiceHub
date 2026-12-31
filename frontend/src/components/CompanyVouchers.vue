<script setup lang="ts">
import WsModal from "./WsModal.vue";
import { useModulesStore } from "../stores/modules";
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import VoucherEvidence, { type Evidence, type Trace } from "./VoucherEvidence.vue";
import VoucherArchive from "./VoucherArchive.vue";
import VoucherRecovery from "./VoucherRecovery.vue";
import { toast } from "../toast";
import VoucherBackups from "./VoucherBackups.vue";
import VoucherVersions from "./VoucherVersions.vue";
import VoucherReview, { type Action, type Command, type Review } from "./VoucherReview.vue";
import MonthClose, {type CloseTarget} from "./MonthClose.vue";
import { companySourceKey } from "../stores/companies";
import type { Company } from "../api/types";
import { errorText, money } from "../format";
import MonthPicker from "./MonthPicker.vue";

// Voucher drafts (WS-05 stage 1): the CLI's review workbook in 做账草稿/, edited cell by cell.
// The page only shows a live debit/credit total while typing; the backend re-checks every
// voucher with the export rules on save and refuses to approve one that fails.
interface AccountOption {
  code:string; name:string; count:number; month:string; number:string; before:string; note:string; needs_supplier:boolean;
}
interface DraftLine {
  advice?: { status:"suggested"|"conflict"; party:string; reason:string; options:AccountOption[] };
  row: number; summary: string; code: string; name: string; debit: string | null; credit: string | null;
  supplier: string; qty: string | null; unit: string; todo: string; confidence: string; basis: string;
}
interface SourceDocument {
  kind: string; number: string; issue_date: string; book_month: string; cross: boolean; movable: boolean;
  override: { month: string; reason: string } | null;
}
interface DraftVoucher {
  month: string; number: string; date: string; approval: string; debit_total: string; credit_total: string;
  review?: Review; source?: string; evidence?: Evidence[]; source_errors?: string[]; errors: string[]; warnings: string[]; lines: DraftLine[]; source_documents?: SourceDocument[];
}
interface DraftSheet { name: string; columns: (string | number)[]; rows: (string | number)[][]; truncated: boolean }
interface MonthStat { month: string; vouchers: number; approved: number; blocked: number; exported: number }
interface ExportPreview { plan?: { month:string; count:number; first:number; last:number; total:string; numbers:string[] }[]; duplicates?:string[]; format: string; columns: string[]; unmatched: string[]; sample_rows: (string | number | null)[][]; months: { month: string; approved: number; pending: number; excluded: number; duplicates: number; blocked_reason: string }[] }
interface DraftPayload {
  source_error?: string; months?: MonthStat[];
  excluded_invoices?: { number:string; kind:string; month:string; amount:string; reason:string }[];
  name: string; revision: string; books_error: string; books_source?: string; vouchers: DraftVoucher[]; approved: number; blocked: number;
  sheets?: DraftSheet[]; current_month?: string;
  periods_revision?: number | null; periods_error?: string; cross_period_hint?: string;
}
interface Moved { from: { month: string; number: string }; to: { month: string; number: string } }
interface ExportFormat {
  key: string; label: string; status: "standard" | "verified" | "experimental" | "custom"; note: string; file_suffix: string;
  usable?: boolean; unmatched?: string[]; missing?: string[];
}
interface DraftInputs { booked: string[]; ledgers: string[]; tax_file: boolean; current_month: string }
interface Carried { kept: string[]; review_again: string[]; new: string[]; gone: string[]; summaries_kept: number }
interface GenerateResult {
  name: string; tax_file_created: boolean; vouchers: number; low_confidence: number; missing_accounts: number; backup: string; carried: Carried | null;
}
interface ExportResult {
  files: string[]; exported: number; skipped: number; blocked_months: string[]; duplicates: string[]; learned: number;
  errors: { voucher: string; errors: string[] }[]; warnings: { voucher: string; warnings: string[] }[];
}
type Editable = "summary" | "code" | "debit" | "credit" | "supplier";

const props = withDefaults(defineProps<{ company: Company; active?: boolean; layout?: "cards" | "split" }>(), { layout: "cards", active:true });
const selectedVoucher = ref("");
const list = ref<HTMLElement>();
const companyUrl = computed(() => `/api/v1/companies/${encodeURIComponent(props.company.id)}`);
const base = computed(() => companyUrl.value + "/voucher-drafts");
interface DraftFile { name: string; months?: MonthStat[]; version_revision?: string; version_issues?: Record<string,string[]> }
const files = ref<DraftFile[] | null>(null);
const versionIssues = computed(() => {
  const file = files.value?.find(item => item.name === draft.value?.name);
  return file?.version_revision === draft.value?.revision ? file?.version_issues : undefined;
});
function differences(v: DraftVoucher) { return versionIssues.value?.[keyOf(v)]?.join("、") || ""; }
const monthIndex = ref<MonthStat[]>([]);
// Generate (stage 2): voucher_cli draft from the page, with only the read-backs the backend listed.
const inputs = ref<DraftInputs | null>(null);
// Export formats (BK-01): built-in profiles plus the user's templates in 做账草稿/导出模板/.
const formats = ref<ExportFormat[]>([]);
const templateFolder = ref("");
const exportFormat = ref("generic");
const chosenFormat = computed(() => formats.value.find((item) => item.key === exportFormat.value) ?? null);
const generateOpen = ref(false);
const generating = ref(false);
const generateResult = ref<GenerateResult | null>(null);
const plan = reactive({ from: "", to: "", monthEnd: true, booked: [] as string[], ledger: "" });
const selectedFile = ref("");
const locating = ref(false);
const archiveOpen = ref(false);
const backupName = ref("");
const recoveryOpen = ref(false);
const pendingRecovery = ref("");
const unreadable = ref(false);
const indexErrors = ref<{name: string; message: string}[]>([]);
const endpoint = computed(() => base.value + "/" + encodeURIComponent(selectedFile.value));
function historyUrl(v: DraftVoucher, revision: string) {
  return endpoint.value + "/events?" + new URLSearchParams({month:v.month, number:v.number, revision});
}
const draft = ref<DraftPayload | null>(null);
const loading = ref(false);
const saving = ref(false);
const error = ref("");
const notice = ref("");
const refused = ref<Record<string, string[]>>({});
const month = ref("");
const onlyProblems = ref(false);
const reviewFilter = ref("");
const keyword = ref("");
function clearFilters() {
  keyword.value = reviewFilter.value = "";
  onlyProblems.value = false;
}
const reviewDialog = ref<{ voucher: DraftVoucher; action: Action | "restore" }>();
const editNotes = reactive<Record<string, string>>({});
// Unsaved edits: row → field → text, and voucher key → approval.
const edits = reactive<Record<number, Partial<Record<Editable, string>>>>({});
const added = reactive<Record<string, DraftLine[]>>({});
const removed = reactive<Record<string, number[]>>({});
const saveUnknown = ref(false);
const unknownFile = ref("");
function uncertain(cause: unknown) {
  return !(cause instanceof ApiError && cause.status >= 400 && cause.status < 500);
}
const writeLocked = computed(() => locating.value || !!exportJob.value || saveUnknown.value || !!pendingRecovery.value || unreadable.value || loading.value || generating.value || rebookBusy.value);
let nextRow = -1;
function linesOf(voucher: DraftVoucher): DraftLine[] {
  return [...voucher.lines.filter(line => !removed[keyOf(voucher)]?.includes(line.row)), ...(added[keyOf(voucher)] ?? [])];
}
function addLine(voucher: DraftVoucher): void {
  (added[keyOf(voucher)] ??= []).push({ row: nextRow--, summary: "", code: "", name: "", debit: null, credit: null, supplier: "", qty: null, unit: "", todo: "新增分录，保存后校验", confidence: "", basis: "" });
}
function removeLine(voucher: DraftVoucher, line: DraftLine): void {
  if (linesOf(voucher).length <= 1) return;
  if (line.row < 0) added[keyOf(voucher)] = (added[keyOf(voucher)] ?? []).filter(item => item.row !== line.row);
  else (removed[keyOf(voucher)] ??= []).push(line.row);
  delete edits[line.row];
}
const approvals = reactive<Record<string, string>>({});
// 所属期 / 记账日期 (stage 2), by voucher key. The backend renumbers a voucher moved to another month.
const periods = reactive<Record<string, { month: string; date: string }>>({});
// Export (stage 2): the same jierui.export the CLI runs, on an explicit confirm, for the saved file.
const exportOpen = ref(false);
const exporting = ref(false);
const preparer = ref("");
// v-model on a number input yields a number once typed, "" when cleared.
const afterNumbers = reactive<Record<string, string | number>>({});
const exportResult = ref<ExportResult | null>(null);
// 公司面板可复用同一个组件。未收回的导出回执只允许在原公司查询。
const exportJobs = reactive(new Map<string, { url: string; token: string; file: string }>());
const exportJob = computed(() => exportJobs.get(companySourceKey(props.company)));
const approvedByMonth = computed(() => (draft.value?.months ?? [])
  .filter(item => item.approved > item.exported && (!month.value || item.month === month.value))
  .map(item => [item.month, item.approved - item.exported] as const));
const awaitingExport = computed(() => approvedByMonth.value.reduce((n, p) => n + p[1], 0));
const preview = ref<ExportPreview | null>(null);
const previewing = ref(false);
const previewError = ref("");
let previewGeneration = 0;
let previewTimer: ReturnType<typeof setTimeout> | undefined;
const previewInput = () => JSON.stringify([companySourceKey(props.company), exportJob.value?.token, exportOpen.value, draft.value?.name, draft.value?.revision, preparer.value, exportFormat.value, afterNumbers, month.value]);
function afterInput(): Record<string, number> {
  return Object.fromEntries(Object.entries(afterNumbers).filter(([period, value]) => approvedByMonth.value.some(([m]) => m === period) && String(value ?? "").trim() !== "").map(([month, value]) => [month, Number(value)]));
}
watch(previewInput, () => {
  const mine = ++previewGeneration;
  clearTimeout(previewTimer);
  preview.value = null;
  previewError.value = "";
  previewing.value = false;
  if (!exportOpen.value || exportJob.value || !draft.value || !preparer.value.trim()) return;
  previewing.value = true;
  previewTimer = setTimeout(async () => {
    try {
      const result = await request<ExportPreview>(`${base.value}/${encodeURIComponent(draft.value!.name)}/export`, {
        method: "POST", body: { revision: draft.value!.revision, preparer: preparer.value, after: afterInput(), format: exportFormat.value, month: month.value, dry_run: true },
      });
      if (mine === previewGeneration) preview.value = result;
    } catch (cause) { if (mine === previewGeneration) previewError.value = errorText(cause); }
    finally { if (mine === previewGeneration) previewing.value = false; }
  }, 300);
});
onBeforeUnmount(() => { clearTimeout(previewTimer); previewGeneration += 1; filesGeneration += 1; draftGeneration += 1; });
// 改记入期 (stage 2a): corrects generated data only; the invoice file stays where it is.
const REBOOK_REASONS = ["次月到票", "补记漏记", "月末暂估", "开票日期有误", "其他"];
const rebooking = ref<{ key: string; number: string; issueMonth: string; month: string; reason: string; override: boolean } | null>(null);
const rebookBusy = ref(false);
const numberFormat = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 3 });
const cellText = (value: string | number) => (typeof value === "number" ? numberFormat.format(value) : value);

const labels = {input:"进项发票",output:"销项发票",bank:"银行流水",receipt:"银行回单",deduction:"抵扣清单",payroll:"工资社保",expense:"费用报销"};
type Kind = keyof typeof labels;
type Coverage = { today:string; empty:Record<string,string>; sources:Record<Kind,{ identity?:string; months?:string[]; reason?:string }> };
const coverage = ref<Coverage>();
const available = computed(() => Object.values(coverage.value?.sources ?? {}).flatMap(s => s.months ?? []).filter(m => m <= coverage.value!.today));
const suggested = computed(() => [...available.value].sort().at(-1));
const closing = ref(false);
const checkPeriod = computed(()=>month.value || draft.value?.months?.at(-1)?.month || draft.value?.vouchers.at(-1)?.month
  || suggested.value || inputs.value?.current_month || new Date().toISOString().slice(0,7));
function locateSource(kind:Kind,period:string,term:string) {
  closing.value = false;
  review(kind,period,term);
}
function checkOriginal(v: DraftVoucher) {
  const doc = v.source_documents?.[0];
  if (doc?.kind === "进项发票" || doc?.kind === "销项发票") {
    review(doc.kind === "进项发票" ? "input" : "output", doc.issue_date.slice(0,7) || v.month, doc.number);
  } else {
    const kind = v.source?.startsWith("银行流水") ? "bank" : v.evidence?.some(d => ["工资明细","社保明细"].includes(d.kind)) ? "payroll" : undefined;
    review(kind, v.month);
  }
}
const trace = ref<Trace>();
const editing = ref("");
let coverageId = 0;
async function refreshCoverage() {
  if (props.layout !== "split" || props.company.bound_source_roles?.length || !props.active) return;
  const id = ++coverageId;
  try {
    const result = await request<Coverage>(`/api/v1/companies/${encodeURIComponent(props.company.id)}/month-review`);
    if (id !== coverageId || !result.sources) return;
    coverage.value = result;
    if (!files.value?.length && !month.value && suggested.value && !generateOpen.value) month.value = suggested.value;
  } catch (cause) { if (id === coverageId) error.value = errorText(cause); }
}
function status(kind:Kind) {
  const src = coverage.value?.sources[kind];
  const m = month.value || suggested.value;
  if (kind === "expense") return "未纳入制单";
  if (src?.reason) return "待核对";
  if (m && src?.identity && coverage.value?.empty[kind+"/"+m] === src.identity)
    return src.months?.includes(m) ? "确认冲突" : "已确认无发生";
  return m && src?.months?.includes(m) ? "有资料" : "未见资料";
}
// M3 unified navigation: jump directly to /review/monthly (or /review/monthly/:month/:kind)
// instead of mounting an embedded MonthReview modal inside vouchers. Because CompanyBusinessHost
// keeps CompanyVouchers mounted via v-show, selected voucher, filters and unsaved edits survive return.
function review(kind?:Kind, period = "", number = "") {
  const targetMonth = period || month.value || suggested.value || checkPeriod.value;
  const query = new URLSearchParams({ from: "voucher" });
  if (targetMonth) query.set("until", targetMonth);
  if (number) query.set("q", number);
  const path = kind && targetMonth
    ? `/review/monthly/${encodeURIComponent(targetMonth)}/${encodeURIComponent(kind)}?${query.toString()}`
    : `/review/monthly?${query.toString()}`;
  window.dispatchEvent(new CustomEvent("workspace:navigate", { detail: { path } }));
}
function closeTrace() { trace.value = undefined; }
async function inspect(v:DraftVoucher, line?:DraftLine, side?: "debit" | "credit", index = 0) {
  if (!draft.value) return;
  const selected = line ? [line.name || line.code, side ? (side === "debit" ? "借方 " : "贷方 ") + money(value(line,side)) : value(line,"summary")].join(" · ") : v.source ?? "";
  trace.value = { title: `${v.month} · 记-${v.number} · 原始资料`, selected, basis:v.lines[0]?.basis || "", documents:[], error:"", loading:true };
  const dialog = trace.value;
  // 弹窗只读复核，不能覆盖仍在编辑的审核表或用迟到响应填充下一张凭证。
  try {
    const current = await request<DraftPayload>(`${base.value}/${encodeURIComponent(draft.value.name)}`);
    if (trace.value !== dialog) return;
    const fresh = current.vouchers.find(item => keyOf(item) === keyOf(v));
    if (current.revision !== draft.value?.revision || !fresh) dialog.error = "审核表已变化，请重新读取后再核对。";
    else if (fresh.evidence?.length) dialog.documents = [fresh.evidence[index], ...fresh.evidence.filter((_, i) => i !== index)].filter(item => item !== undefined);
    else dialog.error = current.source_error || "";
  } catch (cause) { dialog.error = errorText(cause); }
  finally { dialog.loading = false; }
}
const keyOf = (voucher: DraftVoucher) => `${voucher.month}#${voucher.number}`;
const months = computed(() => [...new Set([...monthIndex.value.map(item => item.month), ...available.value])].sort());
function hasError(v: DraftVoucher) { return !!(v.errors.length || refused.value[keyOf(v)]); }
function needsCorrection(v: DraftVoucher) {
  return !v.review?.correction && !!v.review?.exported?.changed;
}
function issue(v: DraftVoucher) {
  return hasError(v) || !!differences(v) || !!v.review?.flag || needsCorrection(v) || v.review?.correction === "open";
}
function frozen(v: DraftVoucher) { return !!(v.review?.exported || v.review?.correction) && v.review?.correction !== "open"; }
function held(v: DraftVoucher) { return !!(v.review?.flag || v.review?.correction || v.review?.exported); }
function stateOf(v: DraftVoucher) {
  if (v.review?.correction === "open") return "更正中";
  if (v.review?.correction === "closed") return "更正已记录";
  if (needsCorrection(v)) return "待更正";
  if (v.review?.flag) return "人工标记";
  if (hasError(v)) return "有误";
  if (v.review?.exported) return "已导出";
  // 下拉框尚未保存时保留原来的队列位置，避免选择审核结果后编辑区立即消失。
  if (v.approval) return v.approval === "通过" ? "已通过" : "不导入";
  return v.review?.modified ? "待复核" : "待审核";
}
const filters = ["有误", "待核实", "科目建议", "科目分歧", "人工标记", "跨表差异", "待复核", "待审核", "已通过", "不导入", "已导出", "待更正", "更正中", "更正已记录"];
function matches(v: DraftVoucher, name: string) {
  if (name === "科目建议") return v.lines.some(line => !!line.advice);
  if (name === "科目分歧") return v.lines.some(line => line.advice?.status === "conflict");
  if (name === "待核实") return !v.approval && !held(v) && !hasError(v)
    && (v.warnings.length > 0 || v.lines.some(line => line.confidence === "低" || !!line.todo || !!line.advice));
  return name === "跨表差异" ? !!differences(v) : name === "有误" ? hasError(v) : stateOf(v) === name;
}
const shown = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  return periodItems.value.filter(v => (!onlyProblems.value || issue(v))
    && (!reviewFilter.value || matches(v, reviewFilter.value))
    && (!query || [v.number, "记-" + v.number, v.source, ...v.lines.flatMap(l => [l.summary, l.name, l.code, l.supplier]),
      ...(v.evidence ?? []).flatMap(d => [d.party, d.number])].some(s => s?.toLowerCase().includes(query))));
});
// 分栏只挂载选中的编辑器，切换时输入仍按行号留在 edits 中。
const selected = computed(() => shown.value.find(v => keyOf(v) === selectedVoucher.value) ?? shown.value[0]);
const editors = computed(() => props.layout === "split" && selected.value ? [selected.value] : shown.value);
function startReview() {
  clearFilters();
  const next = periodItems.value.find(issue) ?? periodItems.value.find(v => !v.approval && !held(v));
  selectedVoucher.value = next ? keyOf(next) : "";
  void nextTick(() => list.value?.querySelector<HTMLElement>('button[aria-pressed="true"]')?.focus());
}
function openReview(v: DraftVoucher, action: Action | "restore") {
  if (saving.value || dirtyCount.value || writeLocked.value || exportJob.value) return;
  error.value = "";
  reviewDialog.value = {voucher:v, action};
}
function dirty(v: DraftVoucher) {
  const k = keyOf(v);
  return approvals[k] !== undefined || !!periods[k] || !!added[k]?.length || !!removed[k]?.length ||
    !!editNotes[k]?.trim() || v.lines.some(line => !!edits[line.row]);
}
function discard(v: DraftVoucher) {
  const k = keyOf(v);
  for (const line of [...v.lines, ...(added[k] ?? [])]) delete edits[line.row];
  delete added[k]; delete removed[k]; delete approvals[k]; delete periods[k]; delete editNotes[k];
  delete refused.value[k];
  editing.value = "";
}
const excludedInvoices = computed(() => (draft.value?.excluded_invoices ?? [])
  .filter(item => (!month.value || item.month === month.value) && item.number.includes(keyword.value.trim())));
const periodItems = computed(() => draft.value?.vouchers.filter(v => !month.value || month.value === v.month) ?? []);
// 预览按服务端将实际写出的顺序展开。格式自定义时也不从单元格内容猜票号。
const voucherIndex = computed(() => new Map(draft.value?.vouchers.map(v => [keyOf(v), v])));
const sampleSources = computed(() => {
  const rows: DraftVoucher[] = [];
  for (const part of preview.value?.plan ?? []) {
    for (const number of part.numbers) {
      const voucher = voucherIndex.value.get(part.month + "#" + number);
      if (!voucher) return [];
      for (const _ of voucher.lines) {
        rows.push(voucher);
        if (rows.length === 5) return rows;
      }
    }
  }
  return rows;
});
function bankSource(sheet: DraftSheet, row: (string | number)[]) {
  if (sheet.name !== "银行对账" || !["本次凭证", "补记（账套漏记）"].includes(String(row[7]))) return;
  const voucher = voucherIndex.value.get(row[0] + "#" + row[6]);
  if (voucher?.evidence?.some(d => d.kind === "银行流水")) return voucher;
}
const pendingCount = computed(() => periodItems.value.filter(v => !v.approval && !held(v) && !issue(v)).length);
const problemCount = computed(() => periodItems.value.filter(issue).length);
const ready = computed(() => !writeLocked.value && !saving.value && !exportJob.value && !exporting.value && !dirtyCount.value && awaitingExport.value > 0 && !draft.value?.source_error && !draft.value?.books_error);
const dirtyCount = computed(() => {
  const keys = new Set([...Object.keys(editNotes).filter(k => editNotes[k]?.trim()), ...Object.keys(approvals), ...Object.keys(periods), ...Object.keys(added).filter(key => added[key]?.length), ...Object.keys(removed).filter(key => removed[key]?.length)]);
  for (const voucher of draft.value?.vouchers ?? []) if (voucher.lines.some((line) => edits[line.row])) keys.add(keyOf(voucher));
  return keys.size;
});
// Split layout lives under the bookkeeping page head; mirror month / export state into the
// shared module store so the head can drive them (prototype bkView head).
const modulesStore = useModulesStore();
function bookEntry() {
  if (props.layout !== "split") return null;
  return (modulesStore.book[props.company.id] ??= { month: "", months: [], approved: 0, exportable: false, exportTick: 0 });
}
watch(() => [props.company.id, months.value.join(","), month.value, awaitingExport.value, ready.value] as const, () => {
  const state = bookEntry();
  if (!state) return;
  state.months = months.value; state.month = month.value;
  state.approved = awaitingExport.value;
  state.exportable = ready.value;
}, { immediate: true });
watch(() => props.layout === "split" ? modulesStore.book[props.company.id]?.month : undefined, value => { if (value !== undefined && value !== month.value) month.value = value; });
watch(() => props.layout === "split" ? modulesStore.book[props.company.id]?.exportTick : undefined, (tick, old) => {
  if (tick && tick !== old && bookEntry()?.exportable) { exportOpen.value = true; exportResult.value = null; }
});

function value(line: DraftLine, field: Editable): string {
  return edits[line.row]?.[field] ?? line[field] ?? "";
}

function edit(line: DraftLine, field: Editable, text: string): void {
  if (saving.value || saveUnknown.value) return;
  const next = { ...edits[line.row], [field]: text };
  if (text === (line[field] ?? "")) delete next[field];
  if (Object.keys(next).length) edits[line.row] = next;
  else delete edits[line.row];
}

function invoiceNumber(v: DraftVoucher): string {
  if (held(v) || draft.value?.source_error || v.source_errors?.length) return "";
  const tickets = v.evidence?.filter(e => e.kind === "进项发票" || e.kind === "销项发票");
  const ticket = tickets?.[0];
  if (tickets?.length !== 1 || !ticket?.number || v.source !== ticket.kind + " " + ticket.number) return "";
  return /^[0-9]{8,20}$/.test(ticket.number) ? ticket.number : "";
}

function missingNumber(v: DraftVoucher) {
  const number = invoiceNumber(v);
  return number ? linesOf(v).filter(l => !(value(l, "summary").match(/[0-9]+/g) ?? []).some(n => n === number)) : [];
}

function appendNumber(v: DraftVoucher) {
  const number = invoiceNumber(v);
  if (!number || saving.value || writeLocked.value) return;
  // 读回会分别核对税额行或价税合计行。保留各行人工摘要，票号只进入待保存编辑。
  for (const line of missingNumber(v)) edit(line, "summary", (value(line, "summary").trimEnd() + " " + number).trimStart());
}

function canFill(v: DraftVoucher, line: DraftLine) {
  return line.advice?.status === "suggested" && line.advice.options.length === 1 && !approvalOf(v)
    && !saving.value && !writeLocked.value && !held(v) && !edits[line.row] && !draft.value?.source_error;
}

function fillAccount(v: DraftVoucher, line: DraftLine, option: AccountOption) {
  if (!canFill(v, line)) return;
  // 建议只进入当前行的待保存编辑。辅助核算不复制历史值，审核仍由用户单独选择。
  edit(line, "code", option.code);
  if (!option.needs_supplier && line.supplier) edit(line, "supplier", "");
  editing.value = keyOf(v);
}

function cents(text: string): bigint | null {
  const cleaned = text.replace(/,/g, "").trim();
  if (!cleaned) return 0n;
  if (!/^-?\d{1,18}(\.\d{1,2})?$/.test(cleaned)) return null;
  const [whole = "0", fraction = ""] = cleaned.replace(/^-/, "").split(".");
  return (BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"))) * (cleaned.startsWith("-") ? -1n : 1n);
}

// Display only: the live totals while typing. The backend's check on save is what counts.
function totals(voucher: DraftVoucher): { debit: string; credit: string; balanced: boolean; readable: boolean } {
  let debit = 0n;
  let credit = 0n;
  let readable = true;
  for (const line of linesOf(voucher)) {
    const d = cents(value(line, "debit"));
    const c = cents(value(line, "credit"));
    if (d === null || c === null) readable = false;
    debit += d ?? 0n;
    credit += c ?? 0n;
  }
  const show = (amount: bigint) => {
    const digits = (amount < 0n ? -amount : amount).toString().padStart(3, "0");
    return `${amount < 0n ? '-' : ''}${digits.slice(0, -2).replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${digits.slice(-2)}`;
  };
  return { debit: show(debit), credit: show(credit), balanced: readable && debit === credit, readable };
}

function approvalOf(voucher: DraftVoucher): string {
  return approvals[keyOf(voucher)] ?? voucher.approval;
}

function resetEdits(): void {
  for (const key of Object.keys(editNotes)) delete editNotes[key];
  for (const key of Object.keys(edits)) delete edits[Number(key)];
  for (const key of Object.keys(approvals)) delete approvals[key];
  for (const key of Object.keys(periods)) delete periods[key];
  for (const key of Object.keys(added)) delete added[key];
  for (const key of Object.keys(removed)) delete removed[key];
}

function periodOf(voucher: DraftVoucher): { month: string; date: string } {
  return periods[keyOf(voucher)] ?? { month: voucher.month, date: voucher.date };
}

function lastDay(month: string): string {
  const [year, number] = month.split("-").map(Number);
  return `${month}-${String(new Date(year!, number!, 0).getDate()).padStart(2, "0")}`;
}

function setPeriod(voucher: DraftVoucher, field: "month" | "date", value: string): void {
  if (!value || saving.value || saveUnknown.value) return;
  const next = { ...periodOf(voucher), [field]: value };
  // A new month moves the date to its last day (the draft's month-end convention) unless it already fits.
  if (field === "month" && !next.date.startsWith(`${value}-`)) next.date = lastDay(value);
  if (next.month === voucher.month && next.date === voucher.date) delete periods[keyOf(voucher)];
  else periods[keyOf(voucher)] = next;
}

let filesGeneration = 0;
let draftGeneration = 0;
async function loadFiles(): Promise<void> {
  const mine = ++filesGeneration;
  error.value = "";
  try {
    const listing = await request<{ drafts: DraftFile[]; months?: MonthStat[]; index_errors?: { name: string; message: string }[]; inputs: DraftInputs; formats?: ExportFormat[]; template_folder?: string }>(base.value);
    if (mine !== filesGeneration) return;
    files.value = listing.drafts;
    if (!files.value.length) unreadable.value = false;
    monthIndex.value = listing.months ?? [];
    indexErrors.value = listing.index_errors ?? [];
    inputs.value = listing.inputs;
    formats.value = listing.formats ?? [];
    templateFolder.value = listing.template_folder ?? "";
    if (!formats.value.some((item) => item.key === exportFormat.value)) exportFormat.value = formats.value[0]?.key ?? "generic";
    if (!files.value.some((item) => item.name === selectedFile.value)) selectedFile.value = files.value.at(-1)?.name ?? "";
  } catch (cause) {
    if (mine === filesGeneration) {
      error.value = errorText(cause);
      // 首次生成中断时没有审核表，恢复入口不能依赖文件选择器。
      if (cause instanceof ApiError && cause.code === "VOUCHER_DRAFT_UNREADABLE") unreadable.value = true;
    }
  }
}

async function loadDraft(): Promise<boolean> {
  const mine = ++draftGeneration;
  backupName.value = "";
  if (!selectedFile.value) {
    loading.value = false;
    draft.value = null;
    return false;
  }
  unreadable.value = false;
  loading.value = true;
  if (draft.value?.name !== selectedFile.value) draft.value = null;
  error.value = "";
  try {
    const result = await request<DraftPayload>(endpoint.value + "?compact=true");
    if (mine !== draftGeneration) return false;
    draft.value = result;
    const file = files.value?.find(item => item.name === draft.value?.name);
    if (file && draft.value.months) file.months = draft.value.months;
    resetEdits();
    refused.value = {};
    if (month.value && !months.value.includes(month.value)) month.value = "";
    return true;
  } catch (cause) {
    if (mine === draftGeneration) {
      error.value = errorText(cause);
      unreadable.value = cause instanceof ApiError && cause.code === "VOUCHER_DRAFT_UNREADABLE";
      // 保存结果未知时保留锁定的手工输入。普通重读失败则收起失效的审核与导出视图。
      if (!saveUnknown.value && !dirtyCount.value) {
        draft.value = null;
        exportOpen.value = false;
        reviewDialog.value = undefined;
      }
    }
    return false;
  } finally {
    if (mine === draftGeneration) loading.value = false;
  }
}

async function afterRecovery(name: string, absent: boolean) {
  const source = companySourceKey(props.company);
  recoveryOpen.value = false;
  if (dirtyCount.value || (unknownFile.value && unknownFile.value !== name)) {
    pendingRecovery.value = "";
    error.value = "配套文件已核对，请另行核实先前的改动。";
    return;
  }
  loading.value = true;
  await loadFiles();
  if (source !== companySourceKey(props.company)) return;
  loading.value = false;
  if (error.value) return;
  if (!absent) {
    if (!files.value?.some(file => file.name === name)) {
      error.value = "找不到刚核对的审核表，请重新核查。";
      return;
    }
    selectedFile.value = name;
    if (!await loadDraft()) return;
  } else {
    if (files.value?.some(file => file.name === name)) {
      error.value = "目标审核表已变化，请重新核查。";
      return;
    }
    unreadable.value = false;
    if (selectedFile.value && !await loadDraft()) return;
  }
  if (source !== companySourceKey(props.company)) return;
  pendingRecovery.value = "";
  unknownFile.value = "";
  saveUnknown.value = false;
  if (!error.value) toast(absent ? "配套文件已核对，本次未生成审核表。" : "配套文件已核对，已重新读取审核表。");
}

async function querySaved(): Promise<void> {
  // 生成可能针对另一期间。只查本次目标，不能因当前打开的旧表可读就放开重复提交。
  const target = unknownFile.value;
  if (target) {
    loading.value = true;
    await loadFiles();
    if (target !== unknownFile.value) return;
    loading.value = false;
    if (error.value) return;
    if (!files.value?.some(file => file.name === target)) {
      error.value = "暂未找到本次审核表，请检查连接和草稿目录后再次查询。";
      return;
    }
    selectedFile.value = target;
  }
  if (await loadDraft()) {
    unknownFile.value = "";
    saveUnknown.value = false;
    notice.value = "已重新读取审核表，请核对保存结果；未重放改动。";
  }
}

const sides = ["debit","credit"] as const;
async function approveNext(v:DraftVoucher) {
  if (dirtyCount.value || writeLocked.value || saving.value || hasError(v) || held(v)) return;
  // 保存后“待审核”列表会缩短。先记下后续凭证的业务位置，避免跳过紧邻的一张。
  const i = shown.value.indexOf(v);
  const order = [...shown.value.slice(i+1), ...shown.value.slice(0,i)].map(keyOf);
  approvals[keyOf(v)] = "通过";
  await save();
  if (!dirtyCount.value && !error.value && !saveUnknown.value) {
    const remaining = new Set(shown.value.filter(item => !item.approval && !held(item)).map(keyOf));
    const next = order.find(key => remaining.has(key));
    if (next) {
      selectedVoucher.value = next;
      await nextTick();
      list.value?.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:"nearest"});
    }
  }
}

async function save(command?: Command): Promise<void> {
  const dialog = reviewDialog.value;
  if (!draft.value || writeLocked.value || saving.value || exportJob.value) return;
  if (command ? (!dialog || dirtyCount.value || command.action !== dialog.action) : !dirtyCount.value) return;
  saving.value = true;
  let mine = draftGeneration;
  error.value = "";
  notice.value = "";
  // 弹窗只处理选中的一张，不把其他凭证的未保存内容一起提交。
  const changes = command && dialog
    ? [{ month:dialog.voucher.month, number:dialog.voucher.number, ...command }]
    : draft.value.vouchers
    .map((voucher) => {
      const lines = voucher.lines.filter((line) => edits[line.row]).map((line) => ({ row: line.row, ...edits[line.row] }));
      const approval = approvals[keyOf(voucher)];
      const period = periods[keyOf(voucher)];
      const addLines = (added[keyOf(voucher)] ?? []).map(line => ({ row: line.row, ...Object.fromEntries((["summary", "code", "debit", "credit", "supplier"] as Editable[]).map(field => [field, value(line, field)])) }));
      const deleteRows = removed[keyOf(voucher)] ?? [];
      const note = editNotes[keyOf(voucher)]?.trim();
      if (!note && !lines.length && approval === undefined && !period && !addLines.length && !deleteRows.length) return null;
      return {
        month: voucher.month, number: voucher.number, ...(note ? {note} : {}), ...(approval !== undefined ? { approval } : {}),
        ...(period ? { move_month: period.month, date: period.date } : {}), lines, ...(addLines.length ? { add_lines: addLines } : {}), ...(deleteRows.length ? { delete_rows: deleteRows } : {}),
      };
    })
    .filter((item) => item !== null);
  try {
    const saved = await request<DraftPayload & { saved_rows: number; saved_approvals: number; moved: Moved[]; restore_backup?: string }>(
      endpoint.value + "?compact=true",
      { method: "PUT", body: { revision: draft.value.revision, vouchers: changes } },
    );
    if (mine !== draftGeneration) return;
    reviewDialog.value = undefined;
    editing.value = "";
    draft.value = saved;
    await loadFiles();
    if (mine !== draftGeneration) return;
    resetEdits();
    refused.value = {};
    const movedAll = saved.moved ?? [];
    const moved = movedAll.filter((item) => item.from.month !== item.to.month || item.from.number !== item.to.number)
      .map((item) => `${item.from.month} 第 ${item.from.number} 号 → ${item.to.month} 第 ${item.to.number} 号`);
    notice.value = saved.restore_backup ? `已恢复本张分录，请重新审核。恢复前备份位于 做账草稿/历史/${saved.restore_backup}`
      : command ? "已保存复核记录。" : `已保存：改动 ${saved.saved_rows} 行、审核状态 ${saved.saved_approvals} 张${movedAll.length ? `、所属期 / 日期 ${movedAll.length} 张` : ""}。`
      + (moved.length ? `移动后重新编号：${moved.join("；")}。` : "");
  } catch (cause) {
    if (mine !== draftGeneration) return;
    if (cause instanceof ApiError && cause.code === "VOUCHER_DRAFT_CONFLICT") {
      reviewDialog.value = undefined;
      // 重读也会递增请求序号。保存锁跟到这次重读结束，失败时保留原始诊断与未保存内容。
      const refreshed = loadDraft();
      mine = draftGeneration;
      if (await refreshed) error.value = "审核表已在别处修改（或重新生成），已刷新，请重新编辑。";
    } else if (cause instanceof ApiError && cause.code === "VOUCHER_DRAFT_NOT_APPROVABLE") {
      // Nothing was written; the edits stay on the page next to the reasons.
      refused.value = Object.fromEntries((cause.details as { month: string; number: string; errors: string[] }[]).map((item) => [`${item.month}#${item.number}`, item.errors]));
      error.value = "有凭证未通过校验，不能审核通过；未保存任何改动。";
    } else {
      error.value = errorText(cause);
      saveUnknown.value = uncertain(cause);
    }
  } finally {
    if (mine === draftGeneration) saving.value = false;
  }
}

function openGenerate(): void {
  generateOpen.value = !generateOpen.value;
  generateResult.value = null;
  if (!generateOpen.value || !inputs.value) return;
  // Defaults: the open table's range, every 序时账 read-back, the newest 科目表 snapshot.
  const match = /^凭证草稿_(\d{4}-\d{2})_(\d{4}-\d{2})\.xlsx$/.exec(selectedFile.value);
  plan.from = month.value || match?.[1] || suggested.value || inputs.value.current_month;
  plan.to = month.value || match?.[2] || plan.from;
  plan.booked = [...inputs.value.booked];
  plan.ledger = inputs.value.ledgers.at(-1) ?? "";
}

const replaces = computed(() => files.value?.some((item) => item.name === `凭证草稿_${plan.from}_${plan.to}.xlsx`) ?? false);

async function runGenerate(): Promise<void> {
  if (writeLocked.value || dirtyCount.value) return;
  const target = '凭证草稿_' + plan.from + '_' + plan.to + '.xlsx';
  const source = companySourceKey(props.company);
  generating.value = true;
  notice.value = "";
  error.value = "";
  try {
    const result = await request<GenerateResult>(base.value, {
      method: "POST", timeoutMs: 180_000,
      body: { from: plan.from, to: plan.to, month_end: plan.monthEnd, booked: plan.booked, ledger: plan.ledger || null, confirm: true },
    });
    if (source !== companySourceKey(props.company)) return;
    clearFilters();
    selectedVoucher.value = "";
    if (month.value && (month.value < plan.from || month.value > plan.to)) month.value = plan.from;
    generateResult.value = result;
    generateOpen.value = false;
    await loadFiles();
    // Same name as before: the watcher would not fire, so read it explicitly.
    if (selectedFile.value === result.name) await loadDraft();
    else selectedFile.value = result.name;
  } catch (cause) {
    if (source !== companySourceKey(props.company)) return;
    error.value = errorText(cause);
    if (uncertain(cause)) {
      unknownFile.value = target;
      saveUnknown.value = true;
      generateOpen.value = false;
    }
  } finally {
    generating.value = false;
  }
}

function startRebook(voucher: DraftVoucher, doc: SourceDocument): void {
  rebooking.value = { key: keyOf(voucher), number: doc.number, issueMonth: doc.issue_date.slice(0, 7), month: voucher.month,
    reason: doc.override?.reason || REBOOK_REASONS[0]!, override: !!doc.override };
}

async function runRebook(back = false): Promise<void> {
  if (!draft.value || !rebooking.value || writeLocked.value) return;
  const source = companySourceKey(props.company);
  const file = draft.value.name;
  rebookBusy.value = true;
  error.value = "";
  notice.value = "";
  const target = back ? "" : rebooking.value.month;
  try {
    const result = await request<{ out_of_range: boolean; generation_remembered: boolean; generated: GenerateResult }>(
      `${base.value}/${encodeURIComponent(draft.value.name)}/rebook`,
      { method: "POST", timeoutMs: 180_000,
        body: { ...(props.layout === "split" ? {draft_revision: draft.value.revision} : {}), revision: draft.value.periods_revision ?? 0, number: rebooking.value.number, month: target, reason: back ? "" : rebooking.value.reason } },
    );
    if (source !== companySourceKey(props.company)) return;
    const where = target || rebooking.value.issueMonth;
    notice.value = `发票 …${rebooking.value.number.slice(-8)} 已${back ? "恢复为开票月" : "改记入"} ${where}，草稿已重新生成。`
      + (result.out_of_range ? `${where} 不在本表范围内，生成该月草稿后会出现在那里。` : "")
      + (result.generation_remembered ? "" : "（本表不是在页面生成的，已按文件名的起止月、统一记月末与全部读回重新生成。）");
    generateResult.value = result.generated;
    rebooking.value = null;
    await loadFiles();
    await loadDraft();
  } catch (cause) {
    if (source !== companySourceKey(props.company)) return;
    if (uncertain(cause)) {
      unknownFile.value = file;
      saveUnknown.value = true;
      rebooking.value = null;
      error.value = errorText(cause);
    } else if (cause instanceof ApiError && cause.code === "VOUCHER_PERIODS_CONFLICT") {
      if (await loadDraft()) error.value = "记入期调整已在别处修改，已刷新，请重新操作。";
    } else {
      error.value = errorText(cause);
    }
  } finally {
    rebookBusy.value = false;
  }
}

async function runExport(): Promise<void> {
  if (!ready.value || !draft.value || !preview.value?.plan?.length || previewing.value || draft.value.name !== selectedFile.value) return;
  exporting.value = true;
  error.value = "";
  exportResult.value = null;
  const after = afterInput();
  const token = crypto.randomUUID();
  const url = `${base.value}/${encodeURIComponent(draft.value.name)}`;
  const source = companySourceKey(props.company);
  exportJobs.set(source, { url, token, file:draft.value.name });
  try {
    const result = await request<ExportResult>(`${base.value}/${encodeURIComponent(draft.value.name)}/export`, {
      method: "POST", body: { revision: draft.value.revision, preparer: preparer.value, after, format: exportFormat.value, month: month.value, request_id: token, confirm: true }, timeoutMs: 60_000,
    });
    if (source !== companySourceKey(props.company)) return;
    exportResult.value = result;
    exportJobs.delete(source);
    exportOpen.value = false;
    await loadFiles();
    await loadDraft();
  } catch (cause) {
    if (source !== companySourceKey(props.company)) return;
    if (cause instanceof ApiError && cause.code === "VOUCHER_DRAFT_CONFLICT") {
      exportJobs.delete(source);
      exportOpen.value = false;
      if (await loadDraft()) error.value = "审核表或原始资料已变化，请重新核对后再导出。";
    } else {
      error.value = errorText(cause);
      // One GET, never a re-POST: a receipt the server marked "rejected" proves nothing was
      // written and releases the button; unknown/unreachable keeps the query-only state.
      exporting.value = false;
      await readExportResult(true);
    }
  } finally {
    exporting.value = false;
  }
}

async function readExportResult(quiet = false): Promise<void> {
  if (!exportJob.value || exporting.value) return;
  const source = companySourceKey(props.company);
  exporting.value = true;
  try {
    const result = await request<ExportResult & { state: string; message: string }>(`${exportJob.value.url}/export-jobs/${exportJob.value.token}`);
    if (source !== companySourceKey(props.company)) return;
    if (result.state === "completed") {
      exportResult.value = result;
      exportJobs.delete(source);
      exportOpen.value = false;
      await loadFiles();
      await loadDraft();
    } else if (result.state === "rejected") {
      exportJobs.delete(source);
      error.value = result.message;
    } else if (!quiet) error.value = result.message;
  } catch (cause) { if (!quiet && source === companySourceKey(props.company)) error.value = errorText(cause); }
  finally { exporting.value = false; }
}

async function locateVoucher(target:CloseTarget) {
  if (dirtyCount.value || saveUnknown.value || pendingRecovery.value || saving.value || exportJob.value || locating.value) return;
  closing.value = false;
  const source = companySourceKey(props.company);
  locating.value = true;
  try {
    // 月末清单按保存版本定位。换表后必须重读并核对修订，避免跳到重生成后的同号凭证。
    if (!files.value?.some(item => item.name === target.name)) await loadFiles();
    if (source !== companySourceKey(props.company) || !props.active) return;
    if (!files.value?.some(item => item.name === target.name)) {
      error.value ||= "审核表列表已变化，请重新核验。";
      return;
    }
    selectedFile.value = target.name;
    if (!(await loadDraft())) return;
    if (source !== companySourceKey(props.company) || !props.active) return;
    const key = target.month+"#"+target.number;
    if (draft.value?.name !== target.name || draft.value?.revision !== target.revision || !voucherIndex.value.has(key)) {
      error.value = "审核表已变化，请重新核验。";
      return;
    }
    month.value = target.month;
    await nextTick();
    if (source !== companySourceKey(props.company) || !props.active || month.value !== target.month) return;
    clearFilters();
    selectedVoucher.value = key;
    await nextTick();
    const article = editorArea.value?.querySelector<HTMLElement>('[data-review-current="true"]');
    article?.focus();
  } finally { locating.value = false; }
}
const editorArea = ref<HTMLElement>();
watch(selectedFile, () => { if (!locating.value && !unknownFile.value && !pendingRecovery.value) void loadDraft(); });
watch([selectedFile, month, () => companySourceKey(props.company)], () => {
  closing.value = archiveOpen.value = recoveryOpen.value = false;
  backupName.value = "";
  reviewDialog.value = undefined; clearFilters();
  closeTrace();
  editing.value = ""; selectedVoucher.value = "";
  exportOpen.value = false;
  if (!generating.value) generateOpen.value = false;
  for (const key of Object.keys(afterNumbers)) delete afterNumbers[key];
});
// Hiding CompanyVouchers (e.g. navigating to /review/monthly and returning) closes only
// transient dialogs while preserving selectedVoucher, editing state, filters and unsaved edits.
watch(() => props.active, active => {
  if (active) {
    void refreshCoverage();
    return;
  }
  coverageId++;
  closing.value = archiveOpen.value = recoveryOpen.value = false;
  backupName.value = "";
  reviewDialog.value = undefined;
  closeTrace();
  exportOpen.value = false;
});
watch(month, value => {
  if (!value || saving.value || writeLocked.value || dirtyCount.value || files.value?.find(item => item.name === selectedFile.value)?.months?.some(item => item.month === value)) return;
  const file = files.value?.find(item => item.months?.some(item => item.month === value));
  if (file) selectedFile.value = file.name;
});
watch(
  () => companySourceKey(props.company),
  () => {
    filesGeneration += 1; draftGeneration += 1; locating.value = false;
    pendingRecovery.value = "";
    exportResult.value = null;
    preparer.value = notice.value = month.value = "";
    unreadable.value = loading.value = false;
    indexErrors.value = [];
    files.value = null;
    selectedFile.value = "";
    draft.value = null;
    unknownFile.value = ""; saveUnknown.value = false; saving.value = false; resetEdits();
    coverageId++; coverage.value = undefined; generateResult.value = null;
    void loadFiles().then(refreshCoverage);
  },
  { immediate: true },
);
</script>

<template>
  <section aria-label="凭证草稿">
    <div v-if="layout === 'split'" class="voucher-steps" aria-label="做账流程">
      <button type="button" @click="review()">
        <b>1　核对资料</b><small>{{ (month || suggested || "选择月份") + " · 前往月度核对" }}</small>
      </button>
      <button type="button" :class="{current: draft && !exportOpen}" :disabled="!draft" @click="startReview">
        <b>2　审核草稿</b><small>{{ !draft ? "请先生成草稿" : pendingCount + " 张待审 · " + problemCount + " 张待处理" }}</small>
      </button>
      <button type="button" :disabled="!ready && !exportJob" :class="{current: exportOpen}" @click="exportOpen = true; exportResult = null">
        <b>3　确认导出</b><small>{{ exportJob ? '查询结果' : dirtyCount ? '请先保存' : draft?.source_error || draft?.books_error ? '请先核对资料' : '待导出 ' + awaitingExport + ' 张' }}</small>
      </button>
    </div>
    <div v-if="coverage && (month || suggested)" class="voucher-coverage">
      <button v-for="(label,k) in labels" :key="k" type="button" :title="coverage.sources[k]?.reason" @click="review(k)">
        {{ label }} <small>{{ status(k) }}</small>
      </button>
    </div>
    <MonthClose v-if="closing && active" :company="company" :month="checkPeriod" :draft="selectedFile" editor
      @close="closing=false" @source="locateSource" @voucher="locateVoucher"/>
    <VoucherArchive v-if="archiveOpen && active" :key="companySourceKey(company)"
      :endpoint="companyUrl + '/voucher-archive'"
      :title="company.name" :files="files ?? []" @close="archiveOpen = false"
      @history="archiveOpen = false; backupName = $event" />
    <VoucherRecovery v-if="recoveryOpen && active" :key="companySourceKey(company)" :endpoint="companyUrl + '/voucher-recovery'"
      :title="company.name" :pending="pendingRecovery" :dirty="dirtyCount > 0"
      @pending="pendingRecovery = $event" @refresh="afterRecovery" @close="recoveryOpen = false" />
    <VoucherBackups v-if="backupName && active" :key="backupName" :endpoint="base + '/' + encodeURIComponent(backupName)"
      :title="company.name + ' · ' + backupName" @close="backupName = ''" />
    <VoucherVersions v-if="reviewDialog?.action === 'restore' && reviewDialog.voucher.review && draft && active"
      :endpoint="base + '/' + encodeURIComponent(draft.name)" :file="draft.name" :revision="draft.revision"
      :title="company.name + ' · ' + reviewDialog.voucher.month + ' · 记-' + reviewDialog.voucher.number"
      :month="reviewDialog.voucher.month" :number="reviewDialog.voucher.number" :approval="reviewDialog.voucher.approval"
      :review="reviewDialog.voucher.review" :error="error" :saving="saving" :locked="saveUnknown"
      @clear="error = ''" @close="reviewDialog = undefined" @submit="save" />
    <VoucherReview v-else-if="draft && reviewDialog?.voucher.review && reviewDialog.action !== 'restore' && active" :review="reviewDialog.voucher.review" :action="reviewDialog.action" :history-url="historyUrl(reviewDialog.voucher,draft.revision)"
      :title="company.name + ' · ' + reviewDialog.voucher.month + ' · 记-' + reviewDialog.voucher.number"
      :error="error" :saving="saving" :locked="saveUnknown" @close="reviewDialog = undefined" @submit="save" />
    <VoucherEvidence v-if="trace && active" :trace="trace" :company="company.name" @close="closeTrace" />
    <div class="toolbar">
      <select v-if="files?.length" :disabled="locating || saving || saveUnknown || !!exportJob || dirtyCount > 0" v-model="selectedFile" aria-label="审核表">
        <option v-for="file in files ?? []" :key="file.name" :value="file.name">{{ file.name }}</option>
      </select>
      <select v-if="layout !== 'split' && months.length > 1" v-model="month" aria-label="月份">
        <option value="">全部月份</option>
        <option v-for="item in months" :key="item" :value="item">{{ item }}</option>
      </select>
      <input v-if="draft" v-model="keyword" type="search" class="voucher-search" aria-label="查找凭证" placeholder="票号、凭证号、科目、摘要或往来单位">
      <label v-if="files?.length" class="nowrap"><input v-model="onlyProblems" type="checkbox" @change="reviewFilter = ''"> 只看有问题的</label>
      <select v-if="draft" v-model="reviewFilter" aria-label="异常处理与审核状态" @change="onlyProblems = false">
        <option value="">全部状态 · {{ periodItems.length }}</option>
        <option v-for="state in filters" :key="state" :value="state">{{ state }} · {{ periodItems.filter(v => matches(v,state)).length }}</option>
      </select>
      <button type="button" :disabled="loading || saving || saveUnknown || dirtyCount > 0" @click="loadFiles().then(loadDraft)">重新读取</button>
      <button v-if="!company.bound_source_roles?.length" type="button"
        :disabled="loading || locating || saving || generating || rebookBusy || !!exportJob || saveUnknown || !!pendingRecovery || dirtyCount > 0"
        :title="dirtyCount ? '请先保存或放弃改动' : ''" @click="closing=true">结账前核查</button>
      <button type="button" :disabled="loading || saving || generating || rebookBusy" @click="archiveOpen = true">备份空间与历史</button>
      <button v-if="files?.length" type="button" class="primary" :disabled="writeLocked || saving || !dirtyCount" :aria-busy="saving" @click="save()">
        {{ saving ? "保存中…" : `保存（${dirtyCount} 张）` }}
      </button>
      <button v-if="exportJob && !draft" type="button" :disabled="exporting" @click="readExportResult()">读取导出结果</button>
      <button v-if="saveUnknown" type="button" :disabled="loading" @click="querySaved">查询审核表</button>
      <button v-if="files?.length" type="button" :disabled="!inputs || writeLocked || saving || dirtyCount > 0" :title="dirtyCount ? '先保存改动再生成' : ''" @click="openGenerate">生成草稿…</button>
      <button
        v-if="files?.length && layout !== 'split'"
        type="button"
        :disabled="!ready && !exportJob"
        :title="dirtyCount ? '先保存改动再导出' : !awaitingExport ? '没有待导出的已通过凭证' : ''"
        @click="exportOpen = !exportOpen; exportResult = null"
      >{{ exportJob ? "查询导出结果" : "导出已审核…" }}</button>
    </div>
    <component :is="layout === 'split' ? WsModal : 'section'" v-if="generateOpen && inputs" title="生成凭证草稿" :aria-label="layout === 'split' ? undefined : '生成凭证草稿'" :closable="!generating" @close="generateOpen = false">
      <p v-if="layout === 'split' && error" class="banner banner--error" role="alert">{{ error }}</p>
      <p>
        核对进销项、银行流水和已确认的工资社保后生成参考凭证。费用报销需另行处理。
        <template v-if="replaces">已有同期审核表：先备份到 做账草稿/历史/，内容没变的凭证沿用审核与改过的摘要，变了的列出来重新审核。</template>
      </p>
      <p v-if="month && (month !== plan.from || month !== plan.to)" class="banner banner--note">当前查看 {{ month }}，本次按下方起止月份生成。</p>
      <p v-if="!inputs.tax_file" class="banner banner--note">首次生成会写出申报数据.json 模板，请按申报表补填后再生成。缴款回单仅用于核对付款。</p>
      <details class="voucher__readback">
        <summary>多账户、跨期抵扣与红字发票怎么核对？</summary>
        <p>在公司资料夹的「做账草稿/申报数据.json」中填写对应关系，账号、科目编码和票号都用双引号保留前导零。</p>
        <ul>
          <li>多账户在「银行科目」中为每个完整账号填写不同的银行存款末级编码。</li>
          <li>跨期抵扣请包含开票月和抵扣月，或选择含完整票号和待认证金额的前期序时账。</li>
          <li>在「红字原票」中为每张红票填写原蓝票号。一起生成两票，核对退货数量、价税和成本，再按先蓝后红或同批导出。</li>
        </ul>
      </details>
      <div class="toolbar">
        <label class="nowrap">从 <input v-model="plan.from" type="month" :max="inputs.current_month" aria-label="起始月份"></label>
        <label class="nowrap">到 <input v-model="plan.to" type="month" :max="inputs.current_month" aria-label="结束月份"></label>
        <label class="nowrap"><input v-model="plan.monthEnd" type="checkbox"> 凭证统一记在月末（收付款摘要前写实际日期）</label>
      </div>
      <fieldset v-if="inputs.booked.length" class="voucher__readback">
        <legend>已入账月份的序时账读回（做账草稿/账套读回/）</legend>
        <label v-for="item in inputs.booked" :key="item" class="nowrap"><input v-model="plan.booked" type="checkbox" :value="item"> {{ item }}</label>
      </fieldset>
      <label v-if="inputs.ledgers.length" class="nowrap">科目表
        <select v-model="plan.ledger" aria-label="科目表">
          <option value="">凭证/科目表.json</option>
          <option v-for="item in inputs.ledgers" :key="item" :value="item">账套读回/{{ item }}</option>
        </select>
      </label>
      <div class="toolbar">
        <button type="button" class="primary" :disabled="generating || saveUnknown || rebookBusy || dirtyCount > 0 || !plan.from || !plan.to || plan.from > plan.to" :aria-busy="generating" @click="runGenerate">
          {{ generating ? "生成中…" : replaces ? "备份并重新生成" : "生成" }}
        </button>
        <button type="button" :disabled="generating" @click="generateOpen = false">取消</button>
      </div>
    </component>
    <section v-if="generateResult" class="voucher-result" role="status" aria-label="生成结果">
      <button v-if="layout === 'split'" type="button" class="source-link" @click="generateResult = null">收起结果</button>
      <p>
        已生成 {{ generateResult.name }}：{{ generateResult.vouchers }} 张凭证（建议重点核实 {{ generateResult.low_confidence }} 张），待补科目 {{ generateResult.missing_accounts }} 项。
        <template v-if="generateResult.backup">旧表已备份到 做账草稿/{{ generateResult.backup }}。</template>
      </p>
      <p v-if="generateResult.tax_file_created" class="banner banner--note">已写出 申报数据.json 模板：请按申报表补填已申报 / 未申报与税额后重新生成。</p>
      <template v-if="generateResult.carried">
        <p>沿用审核 {{ generateResult.carried.kept.length }} 张、沿用改过的摘要 {{ generateResult.carried.summaries_kept }} 行。</p>
        <details v-if="generateResult.carried.review_again.length" open>
          <summary class="check--failed">内容变了、需要重新审核 {{ generateResult.carried.review_again.length }} 张</summary>
          <ul class="warnings warnings--compact"><li v-for="item in generateResult.carried.review_again" :key="item">{{ item }}</li></ul>
        </details>
        <details v-if="generateResult.carried.new.length">
          <summary>新增 {{ generateResult.carried.new.length }} 张</summary>
          <ul class="warnings warnings--compact"><li v-for="item in generateResult.carried.new" :key="item">{{ item }}</li></ul>
        </details>
        <details v-if="generateResult.carried.gone.length">
          <summary>旧表有、新表没有 {{ generateResult.carried.gone.length }} 张</summary>
          <ul class="warnings warnings--compact"><li v-for="item in generateResult.carried.gone" :key="item">{{ item }}</li></ul>
        </details>
      </template>
    </section>
    <!-- Prototype openExport(): a wide dialog; the confirm / unknown-result rules are unchanged. -->
    <WsModal v-if="exportOpen && draft && active" :escape="!trace" title="导出凭证" subtitle="只导出审核通过的凭证，写到公司资料夹 做账草稿/，不连接账套。" :wide="true" @close="exportOpen = false">
    <section role="group" aria-label="导出已审核凭证">
      <p>
        <strong>{{ company.name }} · {{ month || "本审核表全部月份" }}</strong> · {{ draft.name }}
        <br>将生成{{ chosenFormat?.label ?? "账套" }}文件。列表搜索和状态筛选不影响导出范围。已通过的凭证有误时，暂停该月导出。
      </p>
      <fieldset class="entry-edit" :disabled="!!exportJob || exporting">
      <div class="overview-table-wrap export-setup-table"><table class="grid">
        <thead><tr><th>月份</th><th class="num">待导出</th><th>账套该月已用到的凭证号（没有可空）</th></tr></thead>
        <tbody>
          <tr v-for="[month, count] in approvedByMonth" :key="month">
            <td>{{ month }}</td>
            <td class="num">{{ count }}</td>
            <td><input v-model="afterNumbers[month]" type="number" min="0" max="999" inputmode="numeric" :aria-label="`${month} 账套已用到的凭证号`"></td>
          </tr>
        </tbody>
      </table></div>
      <div class="toolbar">
        <label class="nowrap">制单人 <input v-model="preparer" maxlength="20" aria-label="制单人" placeholder="与账套里的制单人一致"></label>
        <label v-if="formats.length" class="nowrap">导出格式
          <select v-model="exportFormat" aria-label="导出格式">
            <option v-for="item in formats" :key="item.key" :value="item.key" :disabled="item.usable === false">
              {{ item.label }}{{ item.status === "standard" ? "（默认推荐）" : item.status === "verified" ? "（已实测）" : item.status === "experimental" ? "（实验，未经实际导入验证）" : "（自定义模板）" }}{{ item.usable === false ? " - 缺列不可用" : "" }}
            </option>
          </select>
        </label>
        <span v-if="formats.length" class="muted">其他软件可将空白导入模板放进 {{ templateFolder }}/，按表头自动对列。</span>
      </div>
      <p v-if="chosenFormat && chosenFormat.status !== 'verified' && chosenFormat.status !== 'standard'" class="banner banner--error" role="note">
        {{ chosenFormat.status === "experimental" ? "实验格式，未经实际导入验证：" : "自定义模板：" }}{{ chosenFormat.note }}
        <template v-if="chosenFormat.unmatched?.length">对不上、将留空的列：{{ chosenFormat.unmatched.join("、") }}。</template>
        请先只把一张凭证标“通过”导入核对。
      </p>
      </fieldset>
      <p v-if="error" role="alert" class="banner banner--error">{{ error }}</p>
      <p v-if="previewError" class="banner banner--error" role="alert">{{ previewError }}</p>
      <p v-if="previewing" class="muted" aria-busy="true">正在预览导出…</p>
      <section v-if="preview" aria-label="导出预览">
        <p v-for="item in preview.months" :key="item.month" class="export-breakdown">
          {{ item.month }} · 待审核 {{ item.pending }} 张 · 不导入 {{ item.excluded }} 张 · 已导出跳过 {{ item.duplicates }} 张
          <strong v-if="item.blocked_reason" class="check--failed">该月暂停导出，{{ item.blocked_reason }}</strong>
        </p>
        <p v-for="part in preview.plan" :key="part.month" class="export-plan">
          <strong>{{ part.month }} · 将导出 {{ part.count }} 张 · 借贷各 {{ money(part.total) }}</strong> · 编号 {{ part.first }}–{{ part.last }}
          <template v-for="v in periodItems.filter(v => v.month === part.month && part.numbers.includes(v.number))" :key="v.number">
            <button class="source-link" type="button" @click="inspect(v)">草稿 记-{{ v.number }} · {{ money(v.debit_total) }}</button>
          </template>
        </p>
        <p v-if="preview.plan?.length === 0" class="muted">没有可导出的凭证，请核对审核状态、重复记录和阻断原因。</p>
        <p v-if="preview.duplicates?.length">将跳过已导出凭证 {{ preview.duplicates.length }} 张</p>
        <div class="export-cols"><span v-for="column in preview.columns" :key="column" class="tag">{{ column }}</span></div>
        <p v-if="preview.unmatched.length" class="muted">未匹配列（留空）：{{ preview.unmatched.join('、') }}</p>
        <div class="overview-table-wrap"><table class="grid"><thead><tr><th v-for="(column, index) in preview.columns" :key="index">{{ column }}</th></tr></thead>
          <tbody><tr v-for="(row, index) in preview.sample_rows" :key="index"><td v-for="(cell, col) in row" :key="col">
            <button v-if="sampleSources[index]?.evidence?.length && cell != null && cell !== ''" type="button" class="source-link" @click="inspect(sampleSources[index]!)">{{ cell }}</button>
            <template v-else>{{ cell ?? '' }}</template>
          </td></tr></tbody>
        </table></div>
        <p class="muted">最多预览 5 行，不写文件、不标记已导出；确认时重新校验。</p>
      </section>
      <p v-if="exportJob" role="status">{{ exportJob.file }} 已请求导出。请读取结果，不要重复提交。</p>
      <div class="toolbar">
        <button v-if="exportJob" type="button" :disabled="exporting" @click="readExportResult()">读取导出结果</button>
        <button type="button" class="primary" :disabled="exporting || !!exportJob || !preparer.trim() || !ready || !preview?.plan?.length || previewing" :aria-busy="exporting" @click="runExport">{{ exporting ? "导出中…" : "确认导出" }}</button>
        <button type="button" class="ghost" @click="exportOpen = false">{{ exportJob ? "关闭" : "取消" }}</button>
      </div>
    </section>
    </WsModal>
    <section v-if="exportResult" class="panel" role="status" aria-label="导出结果">
      <p :class="{ 'check--failed': exportResult.blocked_months.length }">
        已导出 {{ exportResult.exported }} 张，未导出 {{ exportResult.skipped }} 张<template v-if="exportResult.learned">；记录 {{ exportResult.learned }} 条科目选择供后续核对</template>。
      </p>
      <p v-if="exportResult.files.length">文件已生成，请在记账软件中手工导入并核对入账结果。</p>
      <ul v-if="exportResult.files.length" class="warnings warnings--compact">
        <li v-for="file in exportResult.files" :key="file">做账草稿/{{ file }}</li>
      </ul>
      <p v-for="month in exportResult.blocked_months" :key="month" class="check--failed">{{ month }} 整月未导出：该月有凭证未通过校验，修正后整月一起导出，避免只导入半个月。</p>
      <ul v-if="exportResult.errors.length" class="warnings warnings--compact">
        <li v-for="item in exportResult.errors" :key="item.voucher" class="check--failed">{{ item.voucher }}：{{ item.errors.join("；") }}</li>
      </ul>
      <ul v-if="exportResult.duplicates.length" class="warnings warnings--compact">
        <li v-for="item in exportResult.duplicates" :key="item">已导出过，跳过：{{ item }}</li>
      </ul>
      <ul v-if="exportResult.warnings.length" class="warnings warnings--compact">
        <li v-for="item in exportResult.warnings" :key="item.voucher">提醒 {{ item.voucher }}：{{ item.warnings.join("；") }}</li>
      </ul>
    </section>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <p v-if="unknownFile" class="banner banner--note" role="status">{{ unknownFile }} 的写入结果待核对。请点“查询审核表”，确认记入期和分录后再操作。</p>
    <p v-if="unreadable && draft" class="banner banner--note" role="status">当前文件无法读取。下方保留的是上次读取的内容和本地修改，请先留存修改，再核查备份。</p>
    <div v-if="unreadable || pendingRecovery || unknownFile" class="toolbar">
      <button type="button" :disabled="loading || saving" @click="recoveryOpen = true">{{ pendingRecovery ? "查询恢复结果" : "核对配套文件" }}</button>
      <span v-if="pendingRecovery" class="muted">恢复结果待确认，请先查询本批次。</span>
    </div>
    <div v-if="unreadable && selectedFile" class="toolbar">
      <button type="button" class="primary" @click="backupName = selectedFile">核查历史备份</button>
      <span class="muted">只读查看同名审核表的备份，保留当前文件。</span>
    </div>
    <p v-for="item in indexErrors.filter(i => i.name !== selectedFile)" :key="item.name" class="banner banner--note">
      {{ item.name }} 未计入月份统计。
      <button type="button" :disabled="saving || saveUnknown || dirtyCount > 0" @click="selectedFile = item.name">检查审核表</button>
    </p>
    <p v-if="notice && !unreadable" class="banner banner--ok" role="status">{{ notice }}</p>
    <div v-if="files && !files.length && !unknownFile && !unreadable" class="empty-state">
      <b>还没有凭证草稿</b>
      <span>公司资料夹 做账草稿/ 里还没有凭证审核表。点“生成草稿…”生成，再在这里审核和修改。</span>
      <button type="button" class="primary" :disabled="!inputs || writeLocked" @click="openGenerate">生成草稿…</button>
    </div>
    <template v-if="draft">
      <details class="voucher-info"><summary>审核说明与科目表</summary><p>
        参考凭证需要人工核对（共 {{ draft.vouchers.length }} 张，已通过 {{ draft.approved }} 张，有问题 {{ draft.blocked }} 张）。
        修改内容或日期后需要重新审核；借贷不平、科目有误或记账日期不在所属期内时不能点“通过”。保存和导出都只写在 做账草稿/ 中，不会改动记账软件。
        <template v-if="draft.books_source">科目按生成时使用的 {{ draft.books_source }} 核对。</template>
      </p>
      </details>
      <p v-if="draft.source_error" class="banner banner--error" role="alert">{{ draft.source_error }}</p>
      <p v-if="draft.books_error" class="banner banner--error" role="alert">{{ draft.books_error }}</p>
      <p v-if="draft.periods_error" class="banner banner--error" role="alert">{{ draft.periods_error }}</p>
      <details v-if="excludedInvoices.length" class="review-info">
        <summary>未在本表生成的发票 · {{ excludedInvoices.length }} 张（按开票月）</summary>
        <p v-for="item in excludedInvoices" :key="item.number">
          <button v-if="layout === 'split'" type="button" class="source-link"
            @click="review(item.kind === '进项发票' ? 'input' : 'output',item.month,item.number)">{{ item.kind }} {{ item.number }}</button>
          <span v-else>{{ item.kind }} {{ item.number }}</span>
          · {{ item.month }} · {{ money(item.amount) }} 元 · {{ item.reason }}
        </p>
      </details>
      <div class="voucher-checks"><details v-for="sheet in draft.source_error ? [] : draft.sheets ?? []" :key="sheet.name" class="checks">
        <summary><strong>{{ sheet.name }}</strong> <span class="muted">{{ sheet.rows.length }} 行{{ sheet.truncated ? "（只显示前 2000 行）" : "" }} · 自动生成，只读</span></summary>
        <table class="grid" :aria-label="sheet.name">
          <thead><tr><th v-for="(column, index) in sheet.columns" :key="index">{{ column }}</th></tr></thead>
          <tbody>
            <tr v-for="(row, index) in sheet.rows" :key="index">
              <td v-for="(value, column) in row" :key="column" :class="{ num: typeof value === 'number' }">
                <button v-if="value && [3,4,5,6,8,9,10].includes(column) && bankSource(sheet,row)" type="button" class="source-link"
                  @click="inspect(bankSource(sheet,row)!)">{{ cellText(value) }}</button>
                <template v-else>{{ cellText(value) }}</template>
              </td>
            </tr>
          </tbody>
        </table>
      </details></div>

      <div v-if="layout === 'split' && periodItems.length" class="review-queue" aria-label="异常处理中心">
        <strong>优先核对</strong>
        <button v-for="name in ['有误','人工标记','跨表差异','待核实','待复核','待更正','更正中', ...(periodItems.some(v => matches(v, '科目建议')) ? ['科目建议','科目分歧'] : [])]" :key="name" type="button"
          :aria-pressed="reviewFilter === name" @click="onlyProblems = false; reviewFilter = reviewFilter === name ? '' : name">
          {{ name }} <b>{{ periodItems.filter(v => matches(v,name)).length }}</b>
        </button>
      </div>
      <div v-if="reviewFilter || onlyProblems || keyword" class="toolbar">
        <span role="status">找到 {{ shown.length }} / {{ periodItems.length }} 张{{ reviewFilter === '待核实' ? '，请查看待处理说明和核对提醒' : '' }}</span>
        <button type="button" @click="clearFilters">清除筛选</button>
      </div>
      <div :class="{ 'voucher-workbench': layout === 'split' }">
      <nav v-if="layout === 'split'" ref="list" class="voucher-list" aria-label="选择凭证草稿">
        <button v-for="voucher in shown" :key="keyOf(voucher)" type="button" :aria-pressed="voucher === selected" @click="selectedVoucher = keyOf(voucher)">
          <span class="voucher-list__number">记-{{ voucher.number }}</span><strong>{{ voucher.lines[0]?.summary || '凭证草稿' }}{{ dirty(voucher) ? ' · 未保存' : '' }}</strong>
          <span class="tag" :class="issue(voucher) ? 'tag--danger' : approvalOf(voucher) === '通过' ? 'pill-ok' : 'pill-warn'">{{ stateOf(voucher) }}</span>
          <small>{{ voucher.month }} · {{ money(voucher.debit_total) }}</small>
        </button>
      </nav>
      <div class="voucher-editor" ref="editorArea">
      <article
        v-for="voucher in editors"
        :key="keyOf(voucher)"
        class="voucher" tabindex="-1" :data-review-current="selected === voucher"
        :class="{ 'voucher--failed': voucher.errors.length || refused[keyOf(voucher)] }"
        :aria-label="`${voucher.month} 第 ${voucher.number} 号凭证`"
      >
        <header class="voucher__head">
          <strong>{{ voucher.month }} · 记-{{ voucher.number }}</strong>
          <span class="muted">{{ dirty(voucher) ? "尚未保存，保存后重新校验" : stateOf(voucher) }}</span>
          <select
            :value="approvalOf(voucher)"
            :disabled="saving || writeLocked || held(voucher)"
            :aria-label="`${voucher.month} 第 ${voucher.number} 号凭证审核`"
            @change="approvals[keyOf(voucher)] = ($event.target as HTMLSelectElement).value"
          ><option value="">待审核</option><option value="通过">通过</option><option value="不导入">不导入</option></select>
        </header>
        <div v-if="voucher.review" class="review-tools">
          <div v-if="differences(voucher)" class="review-info">
            <strong>跨表差异</strong>　其他草稿的{{ differences(voucher) }}不同，请查看版本对照。
          </div>
          <div v-if="voucher.review.flag || voucher.review.correction || voucher.review.exported" class="review-info">
            <strong>{{ voucher.review.flag || stateOf(voucher) }}</strong>　{{ voucher.review.reason }}
            <p v-if="needsCorrection(voucher)">当前来源或分录与原导出有差异，请核对修改历史并登记更正。</p>
            <p v-if="voucher.review.result">{{ voucher.review.result }}</p>
            <p v-if="voucher.review.exported">{{ voucher.review.exported.file }}　{{ voucher.review.exported.number ? '记-' + voucher.review.exported.number : '' }} · 请对照原导出，勿重复导入</p>
            <p v-if="voucher.review.flag === '原始资料'">先点来源核对。原票数量、单位有误时，请更正来源并更新数据后重新生成。</p>
          </div>
          <fieldset :disabled="saving || writeLocked || dirtyCount > 0 || !!exportJob">
            <button v-if="voucher.review.correction === 'open'" type="button" @click="openReview(voucher,'finish')">记录更正结果</button>
            <button v-else-if="voucher.review.exported" type="button" @click="openReview(voucher,'correct')">登记更正</button>
            <button v-else-if="voucher.review.flag" type="button" @click="openReview(voucher,'resolve')">解除标记</button>
            <button v-else type="button" @click="openReview(voucher,'flag')">标记问题</button>
            <button v-if="(voucher.review.flag || voucher.source_errors?.length || voucher.review.correction === 'open' || needsCorrection(voucher)) && !company.bound_source_roles?.length"
              type="button" @click="checkOriginal(voucher)">核对原始资料</button>
            <button type="button" @click="openReview(voucher,'note')">补充备注</button>
            <button type="button" @click="openReview(voucher,'history')">修改历史 ({{ voucher.review.event_count ?? voucher.review.events.length }})</button>
            <button type="button" @click="openReview(voucher,'restore')">版本对照</button>
            <button v-if="voucher.review.can_undo && !frozen(voucher)" type="button" @click="openReview(voucher,'undo')">撤销上次修改</button>
            <button v-if="voucher.review.auto_changes.length && !frozen(voucher)" type="button" @click="openReview(voucher,'reset')">恢复自动生成值</button>
          </fieldset>
          <div v-if="dirty(voucher)" class="toolbar">
            <button type="button" :disabled="saving || saveUnknown" @click="discard(voucher)">放弃本张改动</button>
            <small>保存后可查看修改历史</small>
          </div>
        </div>
        <fieldset class="voucher-period-row" :disabled="saving || writeLocked || frozen(voucher)">
          <label class="nowrap">所属期
            <MonthPicker
              v-if="!voucher.evidence?.length && !voucher.source_errors?.length"
              :model-value="periodOf(voucher).month"
              :max="draft.current_month"
              :label="`${voucher.month} 第 ${voucher.number} 号凭证所属期`"
              @update:model-value="setPeriod(voucher, 'month', $event)"
            />
            <strong v-else>{{ voucher.month }}</strong>
          </label>
          <label class="nowrap">记账日期
            <input
              type="date"
              :value="periodOf(voucher).date"
              :min="`${periodOf(voucher).month}-01`"
              :max="lastDay(periodOf(voucher).month)"
              :aria-label="`${voucher.month} 第 ${voucher.number} 号凭证记账日期`"
              @change="setPeriod(voucher, 'date', ($event.target as HTMLInputElement).value)"
            >
          </label>
          <span :class="periodOf(voucher).date.startsWith(periodOf(voucher).month) ? 'muted' : 'check--failed'">{{ periodOf(voucher).date.startsWith(periodOf(voucher).month) ? '记账日期在所属期内' : '记账日期不在所属期内，不能审核' }}</span>
        </fieldset>
        <p v-for="doc in voucher.source_documents ?? []" :key="doc.kind + doc.number" class="voucher__source">
          <button type="button" class="source-link" @click="inspect(voucher)">{{ doc.kind }} {{ doc.number || voucher.evidence?.[0]?.number }}<template v-if="doc.issue_date"> · 开票 {{ doc.issue_date }}</template></button>
          <span class="tag" :class="{ 'tag--danger': doc.cross }" :title="doc.cross ? draft.cross_period_hint : '单据日期与记入期在同一个月'">{{ doc.cross ? "跨期" : "同期" }}</span>
          <span v-if="doc.override" class="muted">人工调整记入期{{ doc.override.reason ? `（${doc.override.reason}）` : "" }}</span>
          <button v-if="doc.movable && doc.number" type="button" class="link" :disabled="writeLocked || !!dirtyCount || !!voucher.review?.exported" :title="dirtyCount ? '先保存改动' : ''" @click="startRebook(voucher, doc)">改记入期</button>
          <span v-else-if="!doc.movable" class="muted">按对账单入账日记账，不能单独改记入期</span>
        </p>
        <div v-if="rebooking?.key === keyOf(voucher)" class="toolbar" role="group" :aria-label="`改记入期 ${voucher.month} 第 ${voucher.number} 号凭证`">
          <label class="nowrap">记入期 <input v-model="rebooking.month" type="month" :max="draft.current_month" aria-label="记入期"></label>
          <label class="nowrap">原因
            <select v-model="rebooking.reason" aria-label="改记入期原因"><option v-for="item in REBOOK_REASONS" :key="item" :value="item">{{ item }}</option></select>
          </label>
          <button type="button" class="primary" :disabled="rebookBusy || !rebooking.month" :aria-busy="rebookBusy" @click="runRebook()">{{ rebookBusy ? "重新生成中…" : "保存并重新生成" }}</button>
          <button v-if="rebooking.override" type="button" :disabled="rebookBusy" @click="runRebook(true)">恢复为开票月</button>
          <button type="button" :disabled="rebookBusy" @click="rebooking = null">取消</button>
          <span class="muted">只改凭证的记入期，不移动发票文件；改动过的凭证需要重新审核。</span>
        </div>
        <p v-if="periods[keyOf(voucher)] && periods[keyOf(voucher)]!.month !== voucher.month" class="muted voucher__stale">
          保存后移到 {{ periods[keyOf(voucher)]!.month }}，并接在该月已有凭证号之后重新编号；需要重新审核。
        </p>
        <p v-if="!refused[keyOf(voucher)] && voucher.errors.length && (voucher.lines.some((line) => edits[line.row]) || added[keyOf(voucher)]?.length || removed[keyOf(voucher)]?.length)" class="muted voucher__stale">
          下面是上次保存时的校验结果，保存后重新校验。
        </p>
        <ul v-if="refused[keyOf(voucher)] || voucher.errors.length" class="warnings warnings--compact">
          <li v-for="text in refused[keyOf(voucher)] ?? voucher.errors" :key="text" class="check--failed">{{ text }}</li>
        </ul>
        <ul v-if="voucher.warnings.length" class="warnings warnings--compact">
          <li v-for="text in voucher.warnings" :key="text">{{ text }}</li>
        </ul>
        <div v-if="voucher.source || voucher.evidence?.length" class="voucher-origin">
          <button v-if="!voucher.source_documents?.length" type="button" class="source-link" @click="inspect(voucher)">{{ voucher.source }} · 查看来源</button>
          <template v-if="voucher.evidence?.length">
            <button v-for="(doc,i) in voucher.evidence.slice(0,3)" :key="i" type="button" class="source-link" @click="inspect(voucher, undefined, undefined, i)">
              {{ doc.party || doc.kind }} · {{ doc.direction || (doc.net ? '价税合计' : doc.date) }} {{ doc.amount ? money(doc.amount) : '' }}
            </button>
            <button v-if="voucher.evidence.length > 3" class="source-link" type="button" @click="inspect(voucher)">查看全部 {{ voucher.evidence.length }} 项</button>
          </template>
          <small v-else-if="!draft.source_error">旧表未绑定原始资料，请重新生成后核对。</small>
        </div>
        <template v-for="line in linesOf(voucher)" :key="'advice-' + line.row">
          <section v-if="line.advice" class="review-info account-advice" :aria-label="`第 ${line.row} 行科目建议`">
            <strong>{{ line.advice.status === "conflict" ? "科目待核对" : "科目建议" }}</strong>
            <span> · 第 {{ line.row }} 行 {{ line.debit ? "借方" : "贷方" }} · {{ line.advice.party }}</span>
            <p v-if="line.advice.reason">{{ line.advice.reason }}</p>
            <div v-for="option in line.advice.options" :key="option.code" class="account-example">
              <div>
                <b>{{ option.code }} {{ option.name }}</b>
                <p>本公司同类业务人工改用 {{ option.count }} 次，最近见 {{ option.month }} 导出凭证 记-{{ option.number }}（原科目 {{ option.before || "未指定" }}）。</p>
                <p v-if="option.note">当时的修改说明　{{ option.note }}</p>
                <p v-if="option.needs_supplier && !line.supplier">该科目还需填写本次业务的供应商。</p>
              </div>
              <button v-if="line.advice.status === 'suggested'" type="button" :disabled="!canFill(voucher,line)"
                @click="fillAccount(voucher,line,option)">{{ value(line,'code') === option.code ? "已填入，待保存" : line.supplier && !option.needs_supplier ? "填入科目并清空供应商" : "填入科目" }}</button>
            </div>
          </section>
        </template>
        <template v-if="layout === 'split' && voucher.source && editing !== keyOf(voucher)">
          <p v-if="voucher.lines[0]?.todo" class="voucher-todo">{{ voucher.lines[0].todo }}</p>
          <table class="grid review-lines" aria-label="核对分录">
            <thead><tr><th>科目 / 摘要</th><th class="num">借方</th><th class="num">贷方</th></tr></thead>
            <tbody>
              <tr v-for="line in linesOf(voucher)" :key="line.row">
                <td>
                  <button type="button" class="source-link" @click="inspect(voucher, line)">{{ edits[line.row]?.code ?? (line.name || line.code || "待补科目") }}</button>
                  <small><button type="button" class="source-link" @click="inspect(voucher, line)">{{ value(line,"summary") }}<template v-if="line.qty"> · {{ line.qty }} {{ line.unit }}</template></button></small>
                  <small v-if="value(line,'supplier')">{{ value(line,'supplier') }}</small>
                </td>
                <td v-for="side in sides" :key="side" class="num">
                  <button v-if="value(line,side)" type="button" class="source-link" :aria-label="`查看第 ${line.row} 行${side==='debit'?'借方':'贷方'} ${money(value(line,side))} 的来源`" @click="inspect(voucher,line,side)">{{ money(value(line,side)) }}</button>
                  <span v-else>—</span>
                </td>
              </tr>
            </tbody>
            <tfoot><tr>
              <th :class="totals(voucher).balanced ? 'balanced' : 'check--failed'">{{ totals(voucher).balanced ? '借贷平衡' : '待核对' }}</th>
              <td v-for="side in sides" :key="side" class="num"><button class="source-link" type="button" @click="inspect(voucher)">{{ totals(voucher)[side] }}</button></td>
            </tr></tfoot>
          </table>
          <div class="toolbar voucher-actions">
            <button type="button" :disabled="writeLocked || frozen(voucher)" @click="editing = keyOf(voucher)">编辑分录</button>
            <button type="button" class="source-link" @click="inspect(voucher)">查看制单依据</button>
            <button type="button" class="primary" :disabled="saving || writeLocked || dirtyCount > 0 || hasError(voucher) || held(voucher) || voucher.approval === '通过'" @click="approveNext(voucher)">通过并看下一张</button>
          </div>
        </template>
        <template v-else>
        <fieldset class="entry-edit" :disabled="saving || writeLocked || frozen(voucher)">
        <label v-if="voucher.review" class="change-note">修改说明
          <input v-model="editNotes[keyOf(voucher)]" maxlength="500" placeholder="选填，随分录一起保存" aria-label="修改说明">
        </label>
        <div v-if="invoiceNumber(voucher)" class="toolbar">
          <button type="button" :disabled="!missingNumber(voucher).length" @click="appendNumber(voucher)">{{ missingNumber(voucher).length ? "各行摘要追加票号" : "摘要已含票号" }}</button>
          <small>{{ invoiceNumber(voucher) }} · 便于序时账读回核对，保存前可修改</small>
        </div>
        <div class="overview-table-wrap"><table class="grid voucher__lines">
          <thead><tr><th>摘要</th><th>科目编码</th><th>科目名称</th><th class="num">借方</th><th class="num">贷方</th><th>供应商</th><th>数量</th><th>待处理</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="line in linesOf(voucher)" :key="line.row" :class="{ 'row--active': edits[line.row] || line.row < 0 }">
              <td><input :disabled="saving || writeLocked" :value="value(line, 'summary')" class="voucher__summary" :aria-label="`第 ${line.row} 行摘要`" @input="edit(line, 'summary', ($event.target as HTMLInputElement).value)"></td>
              <td><input :disabled="saving || writeLocked" :value="value(line, 'code')" class="voucher__code" :aria-label="`第 ${line.row} 行科目编码`" @input="edit(line, 'code', ($event.target as HTMLInputElement).value)"></td>
              <td class="muted">{{ edits[line.row]?.code === undefined ? line.name : line.advice?.options.find(o => o.code === value(line, 'code'))?.name || "保存后核对" }}</td>
              <td><input :disabled="saving || writeLocked" :value="value(line, 'debit')" class="voucher__amount" inputmode="decimal" :aria-label="`第 ${line.row} 行借方`" @input="edit(line, 'debit', ($event.target as HTMLInputElement).value)"></td>
              <td><input :disabled="saving || writeLocked" :value="value(line, 'credit')" class="voucher__amount" inputmode="decimal" :aria-label="`第 ${line.row} 行贷方`" @input="edit(line, 'credit', ($event.target as HTMLInputElement).value)"></td>
              <td><input :disabled="saving || writeLocked" :value="value(line, 'supplier')" class="voucher__supplier" :aria-label="`第 ${line.row} 行供应商`" @input="edit(line, 'supplier', ($event.target as HTMLInputElement).value)"></td>
              <td class="nowrap">{{ line.qty ? `${line.qty} ${line.unit}` : "" }}</td>
              <td :title="line.basis">{{ line.todo }}</td>
              <td><button type="button" class="ghost" :aria-label="`删除第 ${line.row} 行`" :disabled="saving || writeLocked || linesOf(voucher).length <= 1" @click="removeLine(voucher, line)">×</button></td>
            </tr>
          </tbody>
          <tfoot><tr><th colspan="3">合计 <span :class="totals(voucher).balanced ? 'muted' : 'check--failed'">{{ !totals(voucher).readable ? '金额无法识别' : totals(voucher).balanced ? '借贷平衡' : '借贷不平' }}</span></th><td class="num">{{ totals(voucher).debit }}</td><td class="num">{{ totals(voucher).credit }}</td><td colspan="4"></td></tr></tfoot>
        </table></div>
        <div class="toolbar"><button type="button" :disabled="saving || writeLocked || linesOf(voucher).length >= 500" @click="addLine(voucher)">加一行</button><span class="muted">修改后需重新审核；导出前会自动检查科目、借贷平衡和是否重复导出。</span></div>
        </fieldset>
        <div v-if="layout === 'split' && voucher.source" class="toolbar">
          <button type="button" @click="editing = ''">返回核对</button>
          <button v-if="dirty(voucher)" type="button" class="primary" :disabled="saving || writeLocked || !!exportJob" @click="save()">保存并校验{{ dirtyCount > 1 ? '（共 ' + dirtyCount + ' 张）' : '' }}</button>
        </div>
        </template>
      </article>
      </div>
      </div>
      <p v-if="!shown.length && !excludedInvoices.length" class="muted">{{ periodItems.length ? "没有符合条件的凭证，请修改搜索内容或清除筛选。" : "本审核表在所选期间没有凭证，请核对月份、原始资料和已入账记录。" }}</p>
    </template>
  </section>
</template>

<style scoped>
.entry-edit, .review-tools fieldset { padding:0; border:0; min-width:0; margin:0; }
.review-tools fieldset, .review-queue, .change-note { display:flex; flex-wrap:wrap; align-items:center; gap:5px; margin:8px 0; }
.change-note input { flex:1; min-width:120px; }
.review-queue { font-size:13px; margin-block:12px; gap:6px; }
.review-queue strong { margin-right:6px; }
.review-queue button, .review-tools fieldset button { font-size:12px; min-height:30px; height:auto; padding:5px 9px; }
.review-queue button[aria-pressed=true] { background:var(--ws-selected); border-color:var(--text); color:var(--text); }
.review-info { padding:8px 12px; font-size:13px; border-left:3px solid var(--ws-lime-deep); background:var(--surface-2); overflow-wrap:anywhere; }
.review-info p { margin:4px 0; color:var(--muted); }
.account-advice { margin:8px 0; line-height:1.5; }
.account-example { display:flex; align-items:center; flex-wrap:wrap; gap:4px 12px; margin-top:6px; }
.account-example > div { flex:1 1 240px; min-width:0; }
.account-example button { white-space:normal; max-width:100%; height:auto; padding:7px 10px; }
@media(max-width:650px) {
  .review-queue { flex-wrap:nowrap; overflow:auto; }
  .review-queue > * { flex:none; }
}

.voucher-search { flex:1 1 245px; min-width:0; max-width:100%; }
.export-breakdown { margin:6px 0; font-size:13px; }
.export-breakdown strong { display:block; overflow-wrap:anywhere; }
.export-setup-table .grid { min-width: 500px; }
.export-cols { display: flex; flex-wrap: wrap; gap: 6px; margin-block: 10px; }
.voucher-period-row { border: 0; margin: 0; min-width: 0; display: flex; gap: 14px; align-items: center; flex-wrap: wrap; padding: 10px 0; }
.voucher__lines input { border-color: transparent; background: transparent; min-height: 30px; width: 100%; }
.voucher__lines input:hover, .voucher__lines input:focus { border-color: var(--line-strong); background: var(--surface); }
.voucher__lines tfoot { background: var(--surface-2); }
.voucher-steps { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); margin:0 0 10px; background:transparent; border-top:1px solid var(--line); border-bottom:1px solid var(--line); }
.voucher-steps button { display:grid; gap:3px; padding:10px 8px; color:var(--text); background:transparent; border:0; border-right:1px solid var(--line); border-radius:0; height:auto; white-space:normal; transition:background-color 150ms var(--ws-ease), box-shadow 180ms var(--ws-ease); }
.voucher-steps button:last-child { border-right:0; }
.voucher-steps .current { box-shadow:inset 0 -2px var(--ws-lime-deep); background:color-mix(in srgb,var(--ws-selected) 55%,transparent); }
.voucher-steps button:hover:enabled { background:var(--surface-2); }
.voucher-steps small, .voucher-coverage small, .review-lines small { color:var(--muted); font-size:12px; font-weight:400; }
.voucher-coverage, .voucher-origin, .voucher-checks { display:flex; flex-wrap:wrap; gap:6px 14px; align-items:center; margin:8px 0; }
.voucher-coverage button, button.source-link { border:none; box-shadow:none; border-radius:4px; height:auto; min-height:24px; padding:2px 6px; background:none; font-size:inherit; }
.voucher-coverage button { font-size:12.5px; color:var(--text); transition:background-color 140ms var(--ws-ease); }
.voucher-coverage button:hover, button.source-link:hover { background:var(--ws-selected); }
button.source-link { color:var(--ws-source-link); text-decoration:underline; text-decoration-thickness:1px; text-underline-offset:3px; text-decoration-color:color-mix(in srgb,currentColor 50%,transparent); white-space:normal; text-align:inherit; overflow-wrap:anywhere; max-width:100%; }
button.source-link:focus-visible { outline:2px solid currentColor; outline-offset:2px; }
.voucher-result { font-size:13px; margin:6px 0; }
.voucher-result > button { float:right; }
.voucher-result p { margin:4px 0; }
.voucher-info, .voucher-checks details { font-size:12px; margin:0; color:var(--muted); }
.voucher-checks details[open] { flex-basis:100%; max-width:100%; overflow:auto; }
.voucher-origin { border-radius:6px; padding:8px 12px; background:var(--surface-2); font-size:13px; }
.voucher-todo { margin:8px 0; font-size:13px; color:var(--muted); }
.review-lines.grid { width:100%; min-width:0; table-layout:fixed; }
.review-lines.grid :is(td, th) { padding:8px 5px; white-space:normal; overflow-wrap:anywhere; vertical-align:middle; }
.review-lines.grid th:first-child { width:42%; }
.review-lines small { display:block; margin-top:2px; }
.review-lines .num { font-variant-numeric:tabular-nums; font-size:14px; }
.review-lines .balanced { color:var(--green); }
.voucher-actions { margin-top:14px; }
.voucher-actions .primary { margin-left:auto; }
.export-plan { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
@media(max-width:650px) {
  .voucher-coverage { flex-wrap:nowrap; overflow:auto; }
  .voucher-coverage button { flex:none; }
  .voucher-steps button { font-size:12px; }
  .voucher-steps small { font-size:11px; }
  .review-lines.grid :is(td, th) { padding:6px 2px; font-size:12px; }
  .review-lines.grid th:first-child { width:36%; }
  .voucher-workbench .voucher { padding:8px; }
}
</style>
