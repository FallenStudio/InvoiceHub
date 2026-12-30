<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type { BankTransactionsPayload, Company, CompareRecord, CompareResult, LedgerPayload } from "../api/types";
import {
  REVIEW_KINDS,
  REVIEW_LABELS,
  REVIEW_ROLES,
  aggregateBankMonthStats,
  computeMonthWindow,
  getReviewViewState,
  isValidMonth,
  isValidReviewKind,
  monthOfCompareRecord,
  saveReviewViewState,
  type MonthReviewPayrollData,
  type MonthReviewServerData,
  type MonthReviewTodo,
  type ReviewKind,
} from "../composables/useMonthReview";
import { errorText } from "../format";
import { RELATIONS } from "../relations";
import { companySourceKey, useCompaniesStore } from "../stores/companies";
import { useWorkspaceStore } from "../stores/workspace";
import { toast } from "../toast";
import SalePlanLookup from "./invoicing/SalePlanLookup.vue";
import MonthClose from "./MonthClose.vue";
import MonthReviewDetail from "./MonthReviewDetail.vue";
import MonthReviewMatrix from "./MonthReviewMatrix.vue";
import PaymentAllocation from "./PaymentAllocation.vue";
import WsModal from "./WsModal.vue";

// Monthly Review Host (M3):
// - Routed mode (`routed=true`, under /review/monthly and /review/monthly/:month/:kind):
//   switches between the 6-month matrix and full-width focus detail while preserving
//   matrix scroll, focused cell, until month, keyword and draft selection per company.
// - Standalone mode (`routed=false`, legacy direct mount in tests): keeps matrix reactive
//   and opens focus detail cleanly without requiring a router.
const props = withDefaults(
  defineProps<{
    company: Company;
    ledger: LedgerPayload;
    end?: string;
    routed?: boolean;
    routeMonth?: string;
    routeKind?: string;
    routeUntil?: string;
    routeKeyword?: string;
    routeFrom?: string;
    initialKind?: ReviewKind;
    initialKeyword?: string;
  }>(),
  {
    end: "",
    routed: false,
    routeMonth: "",
    routeKind: "",
    routeUntil: "",
    routeKeyword: "",
    routeFrom: "",
  },
);

const emit = defineEmits<{ navigate: [path: string] }>();
const workspace = useWorkspaceStore();
const companies = useCompaniesStore();

const now = new Date();
const fallbackMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;

function latestMonthFrom(ledger: LedgerPayload, bankPayload?: BankTransactionsPayload | null): string {
  const candidates = [
    ...(ledger.periods ?? []).map((p) => p.period),
    ...(ledger.bank?.periods ?? []).map((p) => p.period),
    ...(bankPayload?.periods ?? []).map((p) => p.month),
    bankPayload?.scope?.latest_month ?? "",
  ].filter(isValidMonth);
  return candidates.sort().at(-1) || fallbackMonth;
}

const sourceRev = computed(() => companySourceKey(props.company));
const viewState = computed(() =>
  getReviewViewState(props.company.id, sourceRev.value, props.end || latestMonthFrom(props.ledger)),
);

const until = ref(
  (isValidMonth(props.routeUntil) ? props.routeUntil : "")
    || (isValidMonth(props.end) ? props.end : "")
    || viewState.value.until
    || latestMonthFrom(props.ledger),
);
const months = computed(() => computeMonthWindow(until.value, fallbackMonth));

const localSelected = ref<{ kind: ReviewKind; m: string } | undefined>();
const activeDetail = computed<{ kind: ReviewKind; m: string } | null>(() => {
  if (props.routed) {
    // Hidden company hosts must ignore another company's active route params.
    if (companies.selectedId && companies.selectedId !== props.company.id) return null;
    if (isValidMonth(props.routeMonth) && isValidReviewKind(props.routeKind)) {
      return { kind: props.routeKind, m: props.routeMonth };
    }
    return null;
  }
  return localSelected.value ?? null;
});

const keyword = ref(props.routeKeyword || props.initialKeyword || "");
const draft = ref(viewState.value.draftRef || "");
const refresh = ref(0);
const expanded = ref(props.routed);
const pending = ref(false);
const errors = ref<string[]>([]);
const closing = ref(false);
const saleNumber = ref("");
const saving = ref(false);
const saveError = ref("");
const notice = ref("");
const confirmation = ref<{ title: string; label: string; body: Record<string, unknown> }>();
const allocation = ref<{ book: CompareResult; row: CompareRecord; fromInvoice: boolean }>();

const counts = ref<Record<string, number | null>>({});
const review = ref<MonthReviewServerData>();
const payroll = ref<MonthReviewPayrollData>();
const books = ref<Partial<Record<ReviewKind, CompareResult>>>({});
const bankSummary = ref<BankTransactionsPayload | null>(null);
const bankStandaloneByMonth = ref<Record<string, number>>({});

const matrixRef = ref<InstanceType<typeof MonthReviewMatrix> | null>(null);
const detailRef = ref<InstanceType<typeof MonthReviewDetail> | null>(null);

const folder = (kind: ReviewKind) => props.company.subdirs.find((d) => (d.role || d.key) === REVIEW_ROLES[kind] && !d.hidden);
const base = computed(() => `/api/v1/companies/${encodeURIComponent(props.company.id)}`);

// Sync incoming route query/params into local state and restore matrix scroll/focus on return.
watch(
  [() => props.routeUntil, () => props.routeMonth, () => props.routeKind, () => props.routeKeyword, () => props.routed],
  async ([rUntil, rMonth, rKind, rKeyword, isRouted], old) => {
    if (isValidMonth(rUntil)) until.value = rUntil;
    if (isRouted && isValidMonth(rMonth) && isValidReviewKind(rKind)) {
      expanded.value = true;
      if (rKeyword) keyword.value = rKeyword;
      else if (old && (old[1] !== rMonth || old[2] !== rKind)) keyword.value = "";
      saveReviewViewState(props.company.id, {
        until: until.value,
        selectedMonth: rMonth,
        selectedKind: rKind,
        focusCell: `${rKind}:${rMonth}`,
        keyword: keyword.value,
      });
      await nextTick();
      detailRef.value?.focusRoot();
    } else if (isRouted && old && old[1] && !rMonth) {
      // Returned from full-width detail to matrix: restore exact scroll and cell focus.
      const saved = viewState.value;
      if (isValidMonth(saved.until)) until.value = saved.until;
      await nextTick();
      if (typeof window !== "undefined") window.scrollTo(0, saved.scrollTop);
      matrixRef.value?.restorePosition(saved.scrollLeft, saved.focusCell);
    }
  },
  { immediate: true },
);

watch(until, (val) => {
  if (isValidMonth(val)) saveReviewViewState(props.company.id, { until: val });
});
watch(draft, (val) => {
  saveReviewViewState(props.company.id, { draftRef: val });
});
watch(keyword, (val) => {
  saveReviewViewState(props.company.id, { keyword: val });
});

// Load review data cleanly. Bank/receipt month stats come from M2's independent
// /bank/transactions?view=months endpoint so bank-only companies work without invoice folders.
watch(
  [expanded, draft, refresh, sourceRev],
  async ([open], _, cleanup) => {
    if (!open) return;
    const controller = new AbortController();
    cleanup(() => controller.abort());
    const options = { signal: controller.signal, timeoutMs: 120_000 };
    pending.value = true;
    counts.value = {};
    books.value = {};
    bankSummary.value = null;
    bankStandaloneByMonth.value = {};
    review.value = payroll.value = undefined;
    errors.value = [];

    if (!props.company.bound_source_roles?.length && props.company.root_status === "present") {
      try {
        const result = await request<{ subdirs: { key: string; relative_path: string; file_count: number | null }[] }>(
          "/api/v1/companies/detect",
          { ...options, method: "POST", body: { root_dir: props.company.root_path } },
        );
        if (controller.signal.aborted) return;
        for (const d of result.subdirs) {
          if (props.company.subdirs.some((i) => i.key === d.key && i.relative_path === d.relative_path)) {
            counts.value[d.key] = d.file_count;
          }
        }
      } catch (e) {
        if (!controller.signal.aborted) errors.value.push(errorText(e));
      }
    }

    if (!controller.signal.aborted && !props.company.bound_source_roles?.length && props.company.root_status === "present") {
      try {
        const current = await request<MonthReviewServerData>(`${base.value}/month-review`, options);
        if (current.company_id !== props.company.id || !current.sources || !current.scope) {
          throw Error("核对记录与公司不符");
        }
        if (!controller.signal.aborted) review.value = current;
      } catch (e) {
        if (!controller.signal.aborted) errors.value.push(errorText(e));
      }
    }

    // M3 Defect 1 fix: load bank & receipt coverage directly from M2 /bank/transactions,
    // independent of invoice /compare. Graceful fallback if mocked backend lacks this route.
    const bankDir = folder("bank");
    if (!controller.signal.aborted && bankDir && bankDir.status === "present") {
      try {
        const bankRes = await request<BankTransactionsPayload>(
          `${base.value}/bank/transactions?dir_key=${encodeURIComponent(bankDir.key)}&view=months`,
          options,
        );
        if (!controller.signal.aborted) {
          bankSummary.value = bankRes;
          if (!props.end && !props.routeUntil && !viewState.value.focusCell && bankRes.scope?.latest_month) {
            const best = latestMonthFrom(props.ledger, bankRes);
            if (isValidMonth(best) && !props.ledger.periods?.length) until.value = best;
          }
          if (bankRes.standalone_receipts_by_month) {
            bankStandaloneByMonth.value = bankRes.standalone_receipts_by_month;
          } else if (bankRes.coverage?.standalone_receipts > 0) {
            try {
              const rcRes = await request<BankTransactionsPayload>(
                `${base.value}/bank/transactions?dir_key=${encodeURIComponent(bankDir.key)}&view=receipts&match_status=standalone&page_size=200`,
                { ...options, headers: { "X-InvoiceHub-Bank-Snapshot": bankRes.snapshot_id } },
              );
              if (!controller.signal.aborted) {
                const byMonth: Record<string, number> = {};
                for (const rc of rcRes.receipts ?? []) {
                  if (rc.match_status === "standalone" && rc.month) {
                    byMonth[rc.month] = (byMonth[rc.month] ?? 0) + 1;
                  }
                }
                bankStandaloneByMonth.value = byMonth;
              }
            } catch {
              // Keep base bankSummary; standalone detail will still load in detail view.
            }
          } else {
            bankStandaloneByMonth.value = {};
          }
        }
      } catch {
        // Fallback to ledger.bank / compare books when an isolated test does not stub /bank/transactions.
      }
    }

    for (const [kind, id] of [
      ["input", "payable"],
      ["output", "receivable"],
      ["deduction", "deduction"],
      ["payroll", "payroll"],
    ] as const) {
      if (!folder(kind) || controller.signal.aborted) continue;
      try {
        if (kind === "payroll") {
          const result = await request<MonthReviewPayrollData>(`${base.value}/payroll?local_only=true`, options);
          if (!controller.signal.aborted) payroll.value = result;
        } else {
          const r = RELATIONS.find((item) => item.id === id)!;
          const suffix = draft.value && kind !== "deduction" ? `&draft=${encodeURIComponent(draft.value)}` : "";
          const result = await request<CompareResult>(`${base.value}/compare?a=${r.a}&b=${r.b}${suffix}`, options);
          if (!controller.signal.aborted) books.value[kind] = result;
        }
      } catch (e) {
        if (!controller.signal.aborted) errors.value.push(`${REVIEW_LABELS[kind]} · ${errorText(e)}`);
      }
    }

    if (!controller.signal.aborted) pending.value = false;
  },
  { immediate: true },
);

const bankBooks = computed(() => [books.value.input, books.value.output].filter((b): b is CompareResult => !!b?.records));
const bankMonthStats = computed(() => aggregateBankMonthStats(bankSummary.value, bankStandaloneByMonth.value));

// Fallback structured receipt coverage only when /bank/transactions was not available (legacy stubs).
const fallbackCompareBank = computed(() =>
  bankBooks.value.find((b) => !b.warnings?.some((w) => w.code === "receipts_unavailable")),
);
const fallbackMatchedIds = computed(
  () => new Set(bankBooks.value.flatMap((b) => b.receipts?.flatMap((r) => r.detail?.record_ids.b ?? []) ?? [])),
);
const fallbackUnpaired = computed(() => {
  const rows = new Map<string, CompareRecord>();
  for (const b of bankBooks.value) for (const r of b.receipts ?? []) rows.set(r.id, r);
  const linked = new Set(
    bankBooks.value.flatMap((b) => b.receipts?.filter((r) => r.detail?.record_ids.b.length).map((r) => r.id) ?? []),
  );
  return [...rows.values()].filter((r) => !linked.has(r.id));
});

interface StructuredReceiptMonth {
  ready: boolean;
  totalFlows: number;
  matched: number;
  unmatched: number;
  ambiguous: number;
  standaloneReceipts: number;
  coverageOk: boolean;
}

function receiptMonthNumbers(m: string): StructuredReceiptMonth {
  if (bankSummary.value) {
    const stat = bankMonthStats.value[m];
    const readComplete = bankSummary.value.scope?.receipt_read_complete ?? true;
    if (!stat) {
      return { ready: true, totalFlows: 0, matched: 0, unmatched: 0, ambiguous: 0, standaloneReceipts: 0, coverageOk: readComplete };
    }
    return {
      ready: true,
      totalFlows: stat.rows,
      matched: stat.matched,
      unmatched: stat.unmatched,
      ambiguous: stat.ambiguous,
      standaloneReceipts: stat.standaloneReceipts,
      coverageOk: readComplete && !stat.sourceConflict,
    };
  }
  if (fallbackCompareBank.value?.receipts && fallbackCompareBank.value.state === "ok") {
    const rows = new Set(bankBooks.value.flatMap((b) => b.records!.b.filter((r) => monthOfCompareRecord(r) === m).map((r) => r.id)));
    const total = props.ledger.bank?.periods?.find((p) => p.period === m)?.rows;
    const matchedCount = [...rows].filter((id) => fallbackMatchedIds.value.has(id)).length;
    const standalone = fallbackUnpaired.value.filter((r) => monthOfCompareRecord(r) === m).length;
    const available = !bankBooks.value.some((b) => b.warnings?.some((w) => w.code === "receipts_unavailable"));
    return {
      ready: available && (rows.size === 0 || total === rows.size),
      totalFlows: rows.size,
      matched: matchedCount,
      unmatched: Math.max(0, rows.size - matchedCount),
      ambiguous: 0,
      standaloneReceipts: standalone,
      coverageOk: available && (rows.size === 0 || total === rows.size),
    };
  }
  return { ready: false, totalFlows: 0, matched: 0, unmatched: 0, ambiguous: 0, standaloneReceipts: 0, coverageOk: false };
}

function markState(kind: ReviewKind, m: string): "" | "已确认无发生" | "无发生待复核" {
  const data = review.value;
  const mark = data?.empty[`${kind}/${m}`];
  if (!mark || !data) return "";
  const source = data.sources[kind];
  return source?.identity === mark && !source.reason && !source.months?.includes(m) ? "已确认无发生" : "无发生待复核";
}

// Defect 3 protection: keep backend review.sources[kind] validation strictly intact.
// Never permit empty-month confirmation on receipts when backend still lists bank statement months.
const markAction = computed(() => {
  if (!activeDetail.value || !review.value || pending.value) return "";
  const { kind, m } = activeDetail.value;
  const source = review.value.sources[kind];
  if (markState(kind, m)) return "撤回无发生";
  return source && !source.reason && source.identity && m <= review.value.today && !source.months?.includes(m)
    ? "确认无发生"
    : "";
});

function markMonth(): void {
  if (!activeDetail.value || !markAction.value || !review.value) return;
  const { kind, m } = activeDetail.value;
  saveError.value = "";
  confirmation.value = {
    title: markAction.value,
    label: `${m} · ${REVIEW_LABELS[kind]}`,
    body: {
      action: "empty",
      kind,
      month: m,
      identity: review.value.sources[kind]?.identity,
      enabled: !markState(kind, m),
    },
  };
}

function revokeAllocation(payload: { side: CompareResult["side"]; item: { key: string; date: string; amount: string }; label: string }): void {
  saveError.value = "";
  confirmation.value = {
    title: "解除失效分摊",
    label: `${payload.label} · ${payload.item.date} · ${payload.item.amount} 元`,
    body: { action: "allocate", side: payload.side, flow: payload.item.key, lines: {} },
  };
}

async function save(change: Record<string, unknown>): Promise<void> {
  const current = review.value;
  if (!current || saving.value || pending.value) return;
  saving.value = true;
  notice.value = saveError.value = "";
  try {
    const result = await request<{ company_id: string; revision: number; ok: boolean }>(`${base.value}/month-review`, {
      method: "PUT",
      timeoutMs: 120_000,
      body: { ...change, scope: current.scope, revision: current.revision, confirm: true },
    });
    if (!result?.ok || result.company_id !== current.company_id || result.revision !== current.revision + 1) {
      throw Error();
    }
    toast("已保存核对记录");
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 422) {
      saveError.value = errorText(cause);
      return;
    }
    notice.value =
      cause instanceof ApiError && cause.status === 409
        ? errorText(cause)
        : "保存结果未知，正在重新查询记录。请核对当前状态，不会自动重发。";
  } finally {
    saving.value = false;
  }
  allocation.value = confirmation.value = undefined;
  refresh.value++;
  window.dispatchEvent(new CustomEvent("workspace:review-updated", { detail: current.company_id }));
}

function observed(kind: ReviewKind, m: string): string {
  const dir = folder(kind);
  if (!dir) return "未启用";
  if (dir.status !== "present" && !props.company.bound_source_roles?.includes(REVIEW_ROLES[kind])) return "未连接";
  if (kind === "payroll" && payroll.value?.confirmed[m]) return "已确认";
  if (kind === "expense") {
    const source = review.value?.sources.expense;
    if (source?.months?.includes(m)) return "有报销发票";
    if (source) return source.reason || !source.identity ? "待核对" : source.months?.length ? "未见记录" : "空目录";
  }
  if (counts.value[dir.key] === 0) return "空目录";
  if (kind === "input" || kind === "output") {
    const src = props.ledger.sources?.[kind];
    if (src?.freshness?.state === "stale") return "待更新";
    if (src?.freshness?.state === "unknown") return "待核对";
    if (src?.freshness?.state === "never_built") return "未读取";
    if (src?.freshness?.source_file_count === 0) return "未发现原票";
    const n = props.ledger.periods?.find((p) => p.period === m)?.[kind].count;
    return n ? `${n} 张` : "未见记录";
  }
  if (kind === "bank") {
    if (bankSummary.value) {
      if (bankSummary.value.state === "empty") return "未见对账单";
      if (bankSummary.value.state === "unrecognized") return "未识别";
      const stat = bankMonthStats.value[m];
      if (!stat || stat.rows === 0) return stat?.missing ? "缺对账单" : "未见记录";
      return `${stat.rows} 笔${stat.complete ? "" : " · 待核"}`;
    }
    const b = props.ledger.bank;
    if (b?.state !== "ok") return b?.file_count === 0 ? "未见对账单" : b?.state === "no_statements" ? "未识别" : "待核对";
    const row = b.periods?.find((p) => p.period === m);
    return row ? `${row.rows} 笔${row.complete ? "" : " · 待核"}` : "未见记录";
  }
  if (kind === "receipt") {
    if (bankSummary.value) {
      if (bankSummary.value.state === "empty") return "未见流水";
      if (!bankSummary.value.scope?.receipt_read_complete || bankSummary.value.scope?.source_conflict) return "待核对";
      const stat = bankMonthStats.value[m];
      if (!stat || stat.rows === 0) {
        const standalone = stat?.standaloneReceipts ?? bankStandaloneByMonth.value[m] ?? 0;
        return standalone > 0 ? "回单待匹配" : "未见流水";
      }
      return `${stat.matched}/${stat.rows} 笔`;
    }
    if (fallbackCompareBank.value?.receipts && fallbackCompareBank.value.state === "ok") {
      const nums = receiptMonthNumbers(m);
      if (!nums.totalFlows) return nums.standaloneReceipts > 0 ? "回单待匹配" : "未见流水";
      if (!nums.coverageOk) return "覆盖待核";
      return `${nums.matched}/${nums.totalFlows} 笔`;
    }
  }
  if (
    kind === "deduction"
    && review.value?.sources.deduction?.statistics?.some((s) => s.period === m)
    && !books.value.deduction?.lists?.some((l) => l.period === m)
  ) {
    return "仅统计表";
  }
  if (kind === "deduction" && books.value.deduction?.state === "no_lists") return "未识别清单";
  if (kind === "deduction" && books.value.deduction?.periods) {
    const row = books.value.deduction.periods.find((p) => p.period === m);
    return row ? `${row.list_rows} 条${row.list_only ? ` · 缺 ${row.list_only}` : ""}` : "未见清单";
  }
  if (kind === "payroll" && payroll.value) {
    return payroll.value.confirmed[m]
      ? "已确认"
      : payroll.value.months.some((row) => row.month === m)
        ? "待确认"
        : "未见明细";
  }
  return pending.value ? "读取中" : expanded.value ? "待核对" : "点击核对";
}

function describe(kind: ReviewKind, m: string): string {
  const mark = markState(kind, m);
  if (mark === "已确认无发生") return mark;
  const raw = observed(kind, m);
  return mark ? `${raw} · ${mark}` : raw;
}

function cellTone(kind: ReviewKind, m: string): "ok" | "warn" | "muted" | "" {
  const text = describe(kind, m);
  if (text.includes("待复核") || text.includes("待核") || text.includes("缺") || text.includes("待更新") || text.includes("待匹配") || text.includes("待确认")) {
    return "warn";
  }
  if (kind === "receipt") {
    const nums = receiptMonthNumbers(m);
    if (nums.ready && nums.totalFlows > 0) {
      return nums.matched === nums.totalFlows && nums.ambiguous === 0 ? "ok" : "warn";
    }
  }
  if (text === "已确认" || text === "已确认无发生") return "ok";
  if (text === "未见记录" || text === "未见流水" || text === "空目录" || text === "未见清单" || text === "未见明细" || text === "未启用") {
    return "muted";
  }
  return "";
}

// Defect 2 fix: generate todos purely from structured numeric state — NEVER regex-parse "12/12 笔".
const todos = computed<MonthReviewTodo[]>(() => {
  if (!expanded.value) return [];
  const list: MonthReviewTodo[] = [];
  for (const m of months.value) {
    for (const kind of REVIEW_KINDS) {
      if (markState(kind, m) === "无发生待复核") {
        list.push({ kind, m, text: `${REVIEW_LABELS[kind]}无发生待复核`, severity: "warn" });
      }
    }
    const rStats = receiptMonthNumbers(m);
    if (rStats.ready && rStats.totalFlows > 0) {
      const pendingFlows = rStats.unmatched + rStats.ambiguous;
      if (pendingFlows > 0) {
        list.push({ kind: "receipt", m, text: `${pendingFlows} 笔流水待查回单`, severity: "warn" });
      }
    }
    if (rStats.standaloneReceipts > 0) {
      list.push({ kind: "receipt", m, text: `${rStats.standaloneReceipts} 份回单未匹配流水`, severity: "warn" });
    }
    const missing = books.value.deduction?.periods?.find((p) => p.period === m)?.list_only ?? 0;
    if (missing > 0) {
      list.push({ kind: "deduction", m, text: `${missing} 条清单待查原票`, severity: "warn" });
    }
    if (payroll.value && !payroll.value.confirmed[m] && payroll.value.months.some((row) => row.month === m)) {
      list.push({ kind: "payroll", m, text: "社保待确认", severity: "info" });
    }
  }
  return list;
});

function openCell(kind: ReviewKind, month: string, scrollLeft = matrixRef.value?.getScrollLeft() ?? 0, term = ""): void {
  expanded.value = true;
  saveReviewViewState(props.company.id, {
    until: until.value,
    selectedMonth: month,
    selectedKind: kind,
    scrollTop: typeof window !== "undefined" ? window.scrollY : 0,
    scrollLeft,
    focusCell: `${kind}:${month}`,
    keyword: term,
    draftRef: draft.value,
  });
  if (props.routed) {
    const query = new URLSearchParams({ until: until.value });
    if (term) query.set("q", term);
    emit("navigate", `/review/monthly/${encodeURIComponent(month)}/${encodeURIComponent(kind)}?${query.toString()}`);
  } else {
    localSelected.value = { kind, m: month };
    keyword.value = term;
  }
}

function goBackToMatrix(): void {
  if (props.routed) {
    const query = new URLSearchParams({ until: until.value });
    emit("navigate", `/review/monthly?${query.toString()}`);
  } else {
    localSelected.value = undefined;
    void nextTick(() => {
      matrixRef.value?.restorePosition(viewState.value.scrollLeft, viewState.value.focusCell);
    });
  }
}

function locateSource(kind: ReviewKind, month: string, term: string): void {
  closing.value = false;
  until.value = month;
  refresh.value++;
  openCell(kind, month, matrixRef.value?.getScrollLeft() ?? 0, term);
}

if (props.initialKind && !props.routed) {
  openCell(props.initialKind, until.value, 0, props.initialKeyword ?? "");
}

const statistics = computed(
  () => review.value?.sources.deduction?.statistics?.filter((s) => !s.period || s.period === activeDetail.value?.m) ?? [],
);

const compareDetails = computed(() => {
  if (!activeDetail.value) return [];
  const { kind, m } = activeDetail.value;
  const source = kind === "receipt" || kind === "bank" ? bankBooks.value : [books.value[kind]];
  const q = keyword.value.trim().toLowerCase();
  const matches = (r: CompareRecord) =>
    [r.invoice_number, r.project, r.counterpart, r.details, r.source_file, r.voucher?.summary, r.voucher?.number]
      .join(" ")
      .toLowerCase()
      .includes(q);
  return source.flatMap((book) => {
    if (!book?.records) return [];
    const { a, b } = book.records;
    const invoice = kind === "input" || kind === "output";
    const opposite = invoice ? "b" : "a";
    const hits = new Set(q ? book.records[opposite].filter(matches).map((r) => r.id) : []);
    const relevant = (r: CompareRecord) => !q || matches(r) || r.detail?.record_ids[opposite].some((id) => hits.has(id));
    const ids = invoice
      ? a.filter((r) => monthOfCompareRecord(r) === m && relevant(r))
      : b.filter((r) => (kind === "deduction" ? r.details?.startsWith(m) : monthOfCompareRecord(r) === m) && relevant(r));
    const related = new Set(ids.flatMap((r) => r.detail?.record_ids[invoice ? "b" : "a"] ?? []));
    if (kind === "deduction") {
      const selectedIds = new Set(ids.map((r) => r.id));
      for (const link of book.matched ?? []) {
        if (link.record_ids?.b.some((id) => selectedIds.has(id))) {
          link.record_ids.a.forEach((id) => related.add(id));
        }
      }
    }
    const records = invoice
      ? { a: ids, b: b.filter((r) => related.has(r.id)) }
      : { a: a.filter((r) => related.has(r.id)), b: ids };
    const flows = new Set(records.b.map((r) => r.id));
    const receipts = book.receipts?.filter((r) => r.detail?.record_ids.b.some((id) => flows.has(id)));
    return [
      {
        book,
        records,
        receipts,
        names: {
          a: book.side === "receivable" ? "销项发票" : "进项发票",
          b: kind === "deduction" ? "抵扣清单" : "银行流水",
        },
      },
    ];
  });
});

function openDetailFolder(): void {
  if (!activeDetail.value) return;
  const dir = folder(activeDetail.value.kind);
  if (!dir) return;
  if (props.routed) {
    const query = new URLSearchParams({ until: until.value });
    workspace.setReturnContext({
      companyId: props.company.id,
      path: `/review/monthly/${encodeURIComponent(activeDetail.value.m)}/${encodeURIComponent(activeDetail.value.kind)}?${query.toString()}`,
      label: `${activeDetail.value.m} 月度核对`,
    });
  }
  workspace.open({ kind: "directory", companyId: props.company.id, dirKey: dir.key });
  emit("navigate", "/data");
}

function openCompanySettings(): void {
  workspace.openCompanySection(props.company.id, "settings");
  emit("navigate", "/");
}

function openPayrollModule(): void {
  emit("navigate", "/bookkeeping?view=salary");
}

function backToVoucher(): void {
  emit("navigate", "/bookkeeping");
}

function refreshCompanyInvoices(): void {
  void companies.refreshData(props.company.id);
}

const activeCellKey = computed(() =>
  activeDetail.value ? `${activeDetail.value.kind}:${activeDetail.value.m}` : viewState.value.focusCell,
);
const hasEmptyDirs = computed(() => Object.values(counts.value).includes(0));
</script>

<template>
  <section class="overview-section month-review" aria-label="月度资料核对">
    <p v-if="notice" class="overview-notice overview-notice--warn" role="alert">{{ notice }}</p>

    <MonthClose
      v-if="closing"
      :company="company"
      :month="until"
      :draft="draft"
      @close="closing = false"
      @source="locateSource"
    />

    <MonthReviewMatrix
      ref="matrixRef"
      v-show="!activeDetail"
      data-guide-anchor="month-review-matrix"
      :company="company"
      :routed="routed"
      :until="until"
      :months="months"
      :expanded="expanded"
      :pending="pending"
      :saving="saving"
      :draft="draft"
      :review="review"
      :bank-books="bankBooks"
      :errors="errors"
      :has-empty-dirs="hasEmptyDirs"
      :todos="todos"
      :bank-message="ledger.bank?.message"
      :active-cell-key="activeCellKey"
      :describe="describe"
      :cell-tone="cellTone"
      @update:until="until = $event; if (!routed) localSelected = undefined"
      @update:draft="draft = $event"
      @expand="expanded = true"
      @refresh="refresh++"
      @open-closing="closing = true"
      @select-cell="openCell($event.kind, $event.month, $event.scrollLeft)"
      @revoke-allocation="revokeAllocation"
    />

    <MonthReviewDetail
      v-if="activeDetail"
      ref="detailRef"
      :company="company"
      :kind="activeDetail.kind"
      :month="activeDetail.m"
      :status-text="describe(activeDetail.kind, activeDetail.m)"
      :mark-state-text="markState(activeDetail.kind, activeDetail.m)"
      :mark-action="markAction"
      :folder="folder(activeDetail.kind)"
      :review="review"
      :payroll="payroll"
      :keyword="keyword"
      :compare-details="compareDetails"
      :statistics="statistics"
      :pending="pending"
      :saving="saving"
      :from-voucher="routeFrom === 'voucher'"
      @back="goBackToMatrix"
      @back-to-voucher="backToVoucher"
      @open-folder="openDetailFolder"
      @open-company-settings="openCompanySettings"
      @open-payroll-module="openPayrollModule"
      @refresh-invoices="refreshCompanyInvoices"
      @refresh="refresh++"
      @mark-month="markMonth"
      @update:keyword="keyword = $event"
      @sale-plan="saleNumber = $event"
      @allocate="saveError = ''; allocation = $event"
    />

    <WsModal
      v-if="confirmation"
      :title="confirmation.title"
      :subtitle="company.name"
      :closable="!saving"
      @close="confirmation = undefined"
    >
      <strong>{{ confirmation.label }}</strong>
      <p>仅更新本公司的月度核对记录，不更改资料、凭证或申报数据。</p>
      <p v-if="saveError" role="alert">{{ saveError }}</p>
      <div class="actions">
        <button type="button" :disabled="saving" @click="confirmation = undefined">取消</button>
        <button type="button" class="primary" :disabled="saving" :aria-busy="saving" @click="save(confirmation.body)">
          {{ saving ? "保存中…" : "确认保存" }}
        </button>
      </div>
    </WsModal>

    <PaymentAllocation
      v-if="allocation"
      v-bind="allocation"
      :busy="saving"
      :error="saveError"
      @save="save"
      @close="allocation = undefined"
    />

    <SalePlanLookup v-if="saleNumber" :company-id="company.id" :number="saleNumber" @close="saleNumber = ''" />
  </section>
</template>

<style scoped>
.month-review td, .month-review th { white-space: nowrap; text-align: left; }
.month-review button[aria-pressed="true"] {
  background: var(--ws-selected);
  color: var(--text);
  font-weight: 700;
  border-color: var(--ws-active-line);
}
.month-review label, .month-review select { max-width: 100%; }
.month-review :deep(.compare-sources__col) { min-width: 0; }
.month-review :deep(.compare-sources__col .grid td:nth-child(3)) { min-width: 100px; }
.month-review :deep(.compare-sources__col .grid td:nth-child(5)) { white-space: nowrap; }
.month-review :deep(.compare-sources__col .grid td:nth-child(2) button) { margin-inline-end: 8px; }
.month-review :deep(td small) { display: block; white-space: normal; overflow-wrap: anywhere; }
</style>
