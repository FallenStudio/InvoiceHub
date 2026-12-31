<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type {
  BankReceiptView,
  BankTransactionRow,
  BankTransactionsPayload,
  Company,
  CompareRecord,
  CompareResult,
  PreviewRef,
} from "../api/types";
import type { CompareFocus } from "../compareFocus";
import { errorText, money } from "../format";
import { companySourceKey } from "../stores/companies";
import BankReceiptList from "./BankReceiptList.vue";
import BankSourceIssues from "./BankSourceIssues.vue";
import BankTransactionDrawer from "./BankTransactionDrawer.vue";
import BankTransactionTable from "./BankTransactionTable.vue";
import CompareGallery from "./CompareGallery.vue";
import CompareSources from "./CompareSources.vue";
import MonthReviewEvidence from "./MonthReviewEvidence.vue";
import SourcePreview from "./SourcePreview.vue";
import WsInfoTip from "./WsInfoTip.vue";

// Full-width focus detail for 月度资料核对 → 银行流水 / 匹配回单 (M3).
// Reads directly from M2's independent GET /api/v1/companies/{id}/bank/transactions so:
// 1. 12/12 monthly flows render ONCE (never duplicated across payable & receivable /compare),
// 2. Bank-only companies without invoice directories still work end-to-end,
// 3. Invoice/allocation cross-links stay available on demand inside a collapsed section.
const props = defineProps<{
  company: Company;
  month: string;
  mode: "bank" | "receipt";
  keyword: string;
  compareDetails: {
    book: CompareResult;
    records: { a: CompareRecord[]; b: CompareRecord[] };
    receipts?: CompareRecord[];
    names: { a: string; b: string };
  }[];
  canAllocate: boolean;
  busy: boolean;
}>();

const emit = defineEmits<{
  "update:keyword": [value: string];
  allocate: [payload: { book: CompareResult; row: CompareRecord; fromInvoice: boolean }];
  staleChange: [stale: boolean];
}>();

const dirKey = computed(
  () => props.company.subdirs.find((d) => (d.role || d.key) === "bank_flow_dir" && !d.hidden)?.key || "bank_flow_dir",
);

type PillFilter = "all" | "matched" | "unmatched" | "ambiguous" | "standalone" | "undated";
const pill = ref<PillFilter>("all");
const direction = ref<"all" | "in" | "out">("all");
const sort = ref<"date_desc" | "date_asc" | "amount_desc" | "amount_asc">("date_desc");
const page = ref(1);
const pageSize = 100;

const payload = ref<BankTransactionsPayload | null>(null);
const receiptPayload = ref<BankTransactionsPayload | null>(null);
const snapshotId = ref("");
const staleSnapshot = ref(false);
const loading = ref(false);
const error = ref("");
const selectedRow = ref<BankTransactionRow | null>(null);
const previewModal = ref<{ label: string; preview: PreviewRef } | null>(null);
const reloadBtn = ref<HTMLButtonElement | null>(null);
const linkedOpen = ref(false);
const focus = ref<CompareFocus | null>(null);
const focusedSide = ref<CompareResult["side"]>();

const unrecognizedSources = computed(() =>
  (payload.value?.sources ?? []).filter((src) => src.kind === "unrecognized"),
);

let reqGen = 0;
let searchTimer: ReturnType<typeof setTimeout> | undefined;

function setStale(next: boolean): void {
  if (staleSnapshot.value !== next) {
    staleSnapshot.value = next;
    emit("staleChange", next);
  }
}

// Clear both flow and receipt payloads on 409 so stale rows, receipts, linked allocations, and
// mark-empty actions remain completely locked until an explicit fresh reload succeeds.
function lockStaleSnapshot(): void {
  clearTimeout(searchTimer);
  reqGen += 1;
  loading.value = false;
  payload.value = null;
  receiptPayload.value = null;
  selectedRow.value = null;
  previewModal.value = null;
  linkedOpen.value = false;
  focus.value = null;
  setStale(true);
  void nextTick(() => reloadBtn.value?.focus());
}

const showingReceiptsList = computed(() => pill.value === "standalone" || pill.value === "undated");
const matchStatusParam = computed<"all" | "matched" | "unmatched" | "ambiguous">(() => {
  if (pill.value === "matched" || pill.value === "unmatched" || pill.value === "ambiguous") return pill.value;
  return "all";
});

const selectedAccount = computed(() => {
  if (!selectedRow.value) return null;
  return payload.value?.accounts.find((a) => a.account_ref === selectedRow.value?.account_ref) ?? null;
});

const selectedReceipt = computed(() => {
  const refId = selectedRow.value?.match.receipt_ref;
  if (!refId) return null;
  return payload.value?.receipts.find((rc) => rc.id === refId)
    ?? receiptPayload.value?.receipts.find((rc) => rc.id === refId)
    ?? null;
});

const selectedRowIssues = computed(() => {
  if (!selectedRow.value) return [];
  const rowId = selectedRow.value.id;
  return (payload.value?.issues ?? []).filter((item) => item.row_id === rowId);
});

const accountHeadlines = computed(() => {
  const list = payload.value?.accounts ?? [];
  return list.map((a) => ({
    key: a.account_ref,
    text: `${a.account_name ? `${a.account_name} · ` : ""}${a.label}`,
    ok: a.balance_chain_ok && !a.source_conflict,
  }));
});

const displayedReceipts = computed<BankReceiptView[]>(() => {
  return receiptPayload.value?.receipts ?? [];
});

async function load(options: { fresh?: boolean } = {}): Promise<boolean> {
  if (staleSnapshot.value && !options.fresh) return false;
  const mine = ++reqGen;
  loading.value = true;
  error.value = "";
  if (options.fresh) {
    clearTimeout(searchTimer);
    snapshotId.value = "";
  }

  const baseParams = new URLSearchParams({
    dir_key: dirKey.value,
    start: props.month,
    end: props.month,
    direction: direction.value,
    sort: sort.value,
    page: String(page.value),
    page_size: String(pageSize),
  });
  if (props.keyword.trim()) baseParams.set("q", props.keyword.trim());

  const headers: Record<string, string> = {};
  if (snapshotId.value && !options.fresh) headers["X-InvoiceHub-Bank-Snapshot"] = snapshotId.value;

  const view = showingReceiptsList.value ? "receipts" : "flows";
  const params = new URLSearchParams(baseParams);
  params.set("view", view);
  if (!showingReceiptsList.value) {
    params.set("match_status", matchStatusParam.value);
  } else if (pill.value === "standalone") {
    params.set("match_status", "standalone");
  } else if (pill.value === "undated") {
    params.set("match_status", "undated");
  }

  try {
    const res = await request<BankTransactionsPayload>(
      `/api/v1/companies/${encodeURIComponent(props.company.id)}/bank/transactions?${params.toString()}`,
      { headers, timeoutMs: 120_000 },
    );
    if (mine !== reqGen) return false;
    if (showingReceiptsList.value) {
      receiptPayload.value = res;
      if (!payload.value) payload.value = res;
    } else {
      payload.value = res;
    }
    snapshotId.value = res.snapshot_id;
    setStale(false);
    return true;
  } catch (cause) {
    if (mine !== reqGen) return false;
    if (cause instanceof ApiError && cause.status === 409 && cause.code === "BANK_SNAPSHOT_STALE") {
      lockStaleSnapshot();
      return false;
    }
    error.value = errorText(cause);
    return false;
  } finally {
    if (mine === reqGen) loading.value = false;
  }
}

function reloadFresh(): void {
  page.value = 1;
  selectedRow.value = null;
  previewModal.value = null;
  void load({ fresh: true });
}

function onSelectPill(next: PillFilter): void {
  if (staleSnapshot.value) return;
  pill.value = next;
  page.value = 1;
  selectedRow.value = null;
  void load();
}

function onTableMatchStatus(next: "all" | "matched" | "unmatched" | "ambiguous"): void {
  if (staleSnapshot.value) return;
  pill.value = next;
  page.value = 1;
  void load();
}

function onPreviewRow(row: BankTransactionRow): void {
  if (staleSnapshot.value || !row.preview) return;
  previewModal.value = { label: `${row.source_display_name} 第 ${row.page} 页`, preview: row.preview };
}

function onPreviewReceipt(rc: BankReceiptView): void {
  if (staleSnapshot.value || !rc.preview) return;
  previewModal.value = { label: `${rc.source_display_name} 第 ${rc.page} 页`, preview: rc.preview };
}

function onDrawerPreview(next: { label: string; preview: PreviewRef }): void {
  if (staleSnapshot.value) return;
  previewModal.value = next;
}

function onInspectFlow(flowId: string): void {
  if (staleSnapshot.value) return;
  pill.value = "all";
  const hit = payload.value?.rows.find((r) => r.id === flowId);
  if (hit) {
    selectedRow.value = hit;
    return;
  }
  const loadPromise = load();
  const expectedGen = reqGen;
  void loadPromise.then((ok) => {
    if (!ok || expectedGen !== reqGen || staleSnapshot.value) return;
    const found = payload.value?.rows.find((r) => r.id === flowId);
    if (found) selectedRow.value = found;
  });
}

function selectCompareDetail(book: CompareResult, detail: CompareFocus): void {
  if (staleSnapshot.value) return;
  focusedSide.value = book.side;
  focus.value = detail;
}

watch(
  [() => companySourceKey(props.company), () => props.month, () => props.mode],
  () => {
    clearTimeout(searchTimer);
    pill.value = "all";
    direction.value = "all";
    page.value = 1;
    selectedRow.value = null;
    previewModal.value = null;
    payload.value = null;
    receiptPayload.value = null;
    focus.value = null;
    setStale(false);
    void load({ fresh: true });
  },
  { immediate: true },
);

watch([direction, sort, page], () => {
  if (staleSnapshot.value) return;
  void load();
});

watch(
  () => props.keyword,
  () => {
    if (staleSnapshot.value) return;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (staleSnapshot.value) return;
      page.value = 1;
      void load();
    }, 180);
  },
);

onBeforeUnmount(() => {
  reqGen += 1;
  clearTimeout(searchTimer);
});
</script>

<template>
  <section class="review-bank-detail" :aria-label="mode === 'receipt' ? '月度回单匹配明细' : '月度银行流水明细'">
    <div v-if="accountHeadlines.length && !staleSnapshot" class="review-bank-detail__accounts">
      <span v-for="acc in accountHeadlines" :key="acc.key" class="review-bank-detail__account">
        {{ acc.text }}
        <span class="tag" :class="acc.ok ? 'pill-ok' : 'pill-warn'">{{ acc.ok ? "余额校验通过" : "余额待核" }}</span>
      </span>
      <WsInfoTip
        label="银行与回单口径说明"
        text="银行流水按对账单原件单次展示，不按收付款重复列出；回单匹配代表银行证据关联，不代表已生成或审核凭证。"
      />
    </div>

    <div v-if="staleSnapshot" class="overview-notice overview-notice--warn bank-stale-banner" role="alert">
      <span>银行流水或回单文件已更新，当前快照已失效，请重新读取后再查看明细、原件或执行核对操作。</span>
      <button ref="reloadBtn" type="button" class="primary" :disabled="loading" :aria-busy="loading" @click="reloadFresh">
        {{ loading ? "读取中…" : "重新读取最新数据" }}
      </button>
    </div>

    <p v-if="error && (staleSnapshot || !compareDetails.length)" class="banner banner--error" role="alert">{{ error }}</p>

    <template v-if="payload && !staleSnapshot">
      <BankSourceIssues
        :issues="payload.issues"
        :unrecognized-sources="unrecognizedSources"
        @focus-flow="onInspectFlow"
      />

      <div class="review-bank-detail__summary">
        <div class="review-bank-detail__metrics">
          <span>
            已匹配 <strong>{{ payload.coverage.matched }} / {{ payload.coverage.total_flows }}</strong> 笔
          </span>
          <span v-if="!payload.summary.scope_totals.multi_currency && payload.summary.scope_totals.inflow !== null">
            本月收 <strong>{{ money(payload.summary.scope_totals.inflow) }}</strong> / 支 <strong>{{ money(payload.summary.scope_totals.outflow) }}</strong>
          </span>
          <span v-if="payload.summary.scope_totals.closing !== null">
            期末余额 <strong>{{ money(payload.summary.scope_totals.closing) }}</strong>
          </span>
        </div>

        <div class="bank-receipt-pills" role="group" aria-label="回单匹配状态快捷筛选">
          <button type="button" :class="{ primary: pill === 'all' }" @click="onSelectPill('all')">
            全部 {{ payload.coverage.total_flows }}
          </button>
          <button type="button" :class="{ primary: pill === 'matched' }" @click="onSelectPill('matched')">
            已匹配 {{ payload.coverage.matched }}
          </button>
          <button type="button" :class="{ primary: pill === 'unmatched' }" @click="onSelectPill('unmatched')">
            未匹配 {{ payload.coverage.unmatched }}
          </button>
          <button type="button" :class="{ primary: pill === 'ambiguous' }" @click="onSelectPill('ambiguous')">
            多候选 {{ payload.coverage.ambiguous }}
          </button>
          <button type="button" :class="{ primary: pill === 'standalone' }" @click="onSelectPill('standalone')">
            无对应流水回单 {{ payload.coverage.standalone_receipts }}
          </button>
          <button
            v-if="payload.coverage.undated_receipts > 0"
            type="button"
            :class="{ primary: pill === 'undated' }"
            @click="onSelectPill('undated')"
          >
            日期未知回单 {{ payload.coverage.undated_receipts }}
          </button>
        </div>
      </div>

      <BankTransactionTable
        v-if="!showingReceiptsList"
        :rows="payload.rows"
        :total="payload.pagination.total"
        :page="page"
        :page-size="pageSize"
        :has-next="payload.pagination.has_next"
        :loading="loading"
        :disabled="staleSnapshot"
        :q="keyword"
        :direction="direction"
        :match-status="matchStatusParam"
        :sort="sort"
        :selected-row-id="selectedRow?.id || ''"
        :filtered-totals="payload.summary.filtered_totals"
        @update:q="!staleSnapshot && emit('update:keyword', $event)"
        @update:direction="direction = $event; page = 1"
        @update:match-status="onTableMatchStatus"
        @update:sort="sort = $event; page = 1"
        @update:page="page = $event"
        @select-row="!staleSnapshot && (selectedRow = $event)"
        @preview-row="onPreviewRow"
      />

      <BankReceiptList
        v-else
        :receipts="displayedReceipts"
        :coverage="payload.coverage"
        :counts="receiptPayload?.receipt_counts ?? payload.receipt_counts"
        :filter="pill === 'undated' ? 'undated' : 'standalone'"
        :show-filter-pills="false"
        :total="receiptPayload?.pagination.total ?? displayedReceipts.length"
        :page="receiptPayload?.pagination.page ?? page"
        :page-size="receiptPayload?.pagination.page_size ?? pageSize"
        :has-next="Boolean(receiptPayload?.pagination.has_next)"
        :loading="loading"
        :disabled="staleSnapshot"
        @update:page="page = $event"
        @preview-receipt="onPreviewReceipt"
        @inspect-flow="onInspectFlow"
      />
    </template>

    <div v-else-if="loading && !staleSnapshot" class="muted" role="status">正在读取 {{ month }} 银行流水与回单…</div>

    <details
      v-if="compareDetails.length && !staleSnapshot"
      class="review-linked-fold"
      :open="linkedOpen"
      @toggle="linkedOpen = ($event.target as HTMLDetailsElement).open"
    >
      <summary>关联发票、往来分摊与凭证草稿（按需展开）</summary>
      <div v-if="linkedOpen" class="review-linked-fold__body">
        <p class="muted">
          收款与付款按发票方向分别核对，同一笔跨方向流水可能出现在两侧；仅在需要分摊或追溯关联发票时展开。
        </p>
        <div v-for="d in compareDetails" :key="d.names.a" class="review-compare-block">
          <h4>{{ d.names.a }}与{{ d.names.b }}</h4>
          <p v-if="d.book.checks_ok === false" class="check--failed" role="alert">
            {{ d.book.checks?.filter((check) => !check.ok).map((check) => check.message).join(" · ") || "核对未通过" }}
          </p>
          <CompareSources
            :records="d.records"
            :labels="d.names"
            :focus="d.book.side === focusedSide ? focus : null"
            @detail="selectCompareDetail(d.book, $event)"
            @clear="focus = null"
          >
            <template #action="{ row, side }">
              <button
                v-if="row.allocation && canAllocate && d.book.allocation_token && !d.book.stale_allocations?.length"
                type="button"
                class="link"
                :disabled="busy"
                @click="emit('allocate', { book: d.book, row, fromInvoice: side === 'a' })"
              >分摊</button>
            </template>
          </CompareSources>
          <CompareGallery
            :records="d.records"
            :labels="d.names"
            :receipts="d.receipts"
            :focus="d.book.side === focusedSide ? focus : null"
            @detail="selectCompareDetail(d.book, $event)"
          />
        </div>
        <MonthReviewEvidence v-if="focus" :focus="focus" @clear="focus = null" />
      </div>
    </details>

    <BankTransactionDrawer
      v-if="selectedRow && !staleSnapshot"
      :row="selectedRow"
      :account="selectedAccount"
      :receipt="selectedReceipt"
      :issues="selectedRowIssues"
      @close="selectedRow = null"
      @open-preview="onDrawerPreview"
    />

    <SourcePreview
      v-if="previewModal && !staleSnapshot"
      :label="previewModal.label"
      :preview="previewModal.preview"
      @close="previewModal = null"
    />
  </section>
</template>
