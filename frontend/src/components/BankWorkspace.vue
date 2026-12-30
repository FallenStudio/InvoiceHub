<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type {
  BankMonthView,
  BankReceiptView,
  BankTransactionRow,
  BankTransactionsPayload,
  Company,
  PreviewRef,
} from "../api/types";
import { errorText, money } from "../format";
import { companySourceKey } from "../stores/companies";
import BankAccountSummary from "./BankAccountSummary.vue";
import BankLayouts from "./BankLayouts.vue";
import BankReceiptList, { type BankReceiptFilter } from "./BankReceiptList.vue";
import BankSourceIssues from "./BankSourceIssues.vue";
import BankTransactionDrawer from "./BankTransactionDrawer.vue";
import BankTransactionTable from "./BankTransactionTable.vue";
import PeriodFolderCheck from "./PeriodFolderCheck.vue";
import SourcePreview from "./SourcePreview.vue";
import WorkspaceFileBrowser from "./WorkspaceFileBrowser.vue";

const props = withDefaults(defineProps<{
  company: Company;
  dirKey: string;
  initialTab?: "flows" | "receipts" | "months" | "files";
  initialMonth?: string;
}>(), { initialTab: "flows", initialMonth: "" });

const emit = defineEmits<{ mutated: []; staleChange: [stale: boolean] }>();

type BankTab = "flows" | "receipts" | "months" | "files";
const activeTab = ref<BankTab>(props.initialTab);
const accountRef = ref("");
const monthFilter = ref(props.initialMonth);
const q = ref("");
const direction = ref<"all" | "in" | "out">("all");
const matchStatus = ref<"all" | "matched" | "unmatched" | "ambiguous">("all");
const receiptFilter = ref<BankReceiptFilter>("all");
const sort = ref<"date_desc" | "date_asc" | "amount_desc" | "amount_asc">("date_desc");
const page = ref(1);
const receiptPage = ref(1);
const pageSize = 100;

const payload = ref<BankTransactionsPayload | null>(null);
const snapshotId = ref("");
const staleSnapshot = ref(false);
const loading = ref(false);
const error = ref("");
const issuesOpen = ref(false);

const selectedRow = ref<BankTransactionRow | null>(null);
const previewModal = ref<{ label: string; preview: PreviewRef } | null>(null);
const reloadBtn = ref<HTMLButtonElement | null>(null);
const fileBrowser = ref<InstanceType<typeof WorkspaceFileBrowser>>();
const bankLayouts = ref<InstanceType<typeof BankLayouts>>();
const periodCheck = ref<InstanceType<typeof PeriodFolderCheck>>();

let reqGen = 0;
let searchTimer: ReturnType<typeof setTimeout> | undefined;

function setStale(next: boolean): void {
  if (staleSnapshot.value !== next) {
    staleSnapshot.value = next;
    emit("staleChange", next);
  }
}

// On 409 BANK_SNAPSHOT_STALE, drop cached payload/selection/timers immediately so no stale row,
// tab, drawer, preview, or file action can execute before an explicit fresh reload succeeds.
function lockStaleSnapshot(): void {
  clearTimeout(searchTimer);
  reqGen += 1;
  loading.value = false;
  payload.value = null;
  selectedRow.value = null;
  previewModal.value = null;
  issuesOpen.value = false;
  setStale(true);
  void nextTick(() => reloadBtn.value?.focus());
}

const availableMonths = computed(() => {
  const months = new Set<string>();
  for (const item of payload.value?.periods ?? []) months.add(item.month);
  if (monthFilter.value) months.add(monthFilter.value);
  return [...months].sort().reverse();
});

const unrecognizedSources = computed(() =>
  (payload.value?.sources ?? []).filter((src) => src.kind === "unrecognized"),
);

const selectedAccount = computed(() => {
  if (!selectedRow.value) return null;
  return payload.value?.accounts.find((a) => a.account_ref === selectedRow.value?.account_ref) ?? null;
});

const selectedReceipt = computed(() => {
  const refId = selectedRow.value?.match.receipt_ref;
  if (!refId) return null;
  return payload.value?.receipts.find((rc) => rc.id === refId) ?? null;
});

const selectedRowIssues = computed(() => {
  if (!selectedRow.value) return [];
  const rowId = selectedRow.value.id;
  return (payload.value?.issues ?? []).filter((item) => item.row_id === rowId);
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
  const viewParam = activeTab.value === "files" ? "sources" : activeTab.value;
  const activePage = activeTab.value === "receipts" ? receiptPage.value : page.value;
  const activeMatchStatus = activeTab.value === "receipts" ? receiptFilter.value : matchStatus.value;
  const params = new URLSearchParams({
    dir_key: props.dirKey,
    view: viewParam,
    direction: direction.value,
    match_status: activeMatchStatus,
    sort: sort.value,
    page: String(activePage),
    page_size: String(pageSize),
  });
  if (accountRef.value) params.set("account_ref", accountRef.value);
  if (monthFilter.value) {
    params.set("start", monthFilter.value);
    params.set("end", monthFilter.value);
  }
  if (q.value.trim()) params.set("q", q.value.trim());

  const headers: Record<string, string> = {};
  if (snapshotId.value && !options.fresh) {
    headers["X-InvoiceHub-Bank-Snapshot"] = snapshotId.value;
  }

  try {
    const res = await request<BankTransactionsPayload>(
      `/api/v1/companies/${encodeURIComponent(props.company.id)}/bank/transactions?${params.toString()}`,
      { headers },
    );
    if (mine !== reqGen) return false;
    payload.value = res;
    snapshotId.value = res.snapshot_id;
    setStale(false);
    // Auto-surface issue panel only on hard errors or unrecognized files on first load.
    if (options.fresh && (res.issues.some((i) => i.level === "错误") || res.sources.some((s) => s.kind === "unrecognized"))) {
      issuesOpen.value = true;
    }
    return true;
  } catch (cause) {
    if (mine !== reqGen) return false;
    if (cause instanceof ApiError && cause.status === 409 && cause.code === "BANK_SNAPSHOT_STALE") {
      lockStaleSnapshot();
    } else if (
      options.fresh
      && accountRef.value
      && cause instanceof ApiError
      && cause.status === 422
      && cause.code === "BANK_ACCOUNT_NOT_FOUND"
    ) {
      // Selected account disappeared in the new snapshot; reset scope and reload cleanly once.
      accountRef.value = "";
      return load({ fresh: true });
    } else {
      // Keep stale lock active if explicit fresh reload fails so user must retry cleanly.
      error.value = errorText(cause);
    }
    return false;
  } finally {
    if (mine === reqGen) loading.value = false;
  }
}

function reloadFresh(): void {
  if (staleSnapshot.value) {
    // Drop previously selected account_ref before reloading after 409 so a removed account cannot 422-deadlock recovery.
    accountRef.value = "";
  }
  selectedRow.value = null;
  previewModal.value = null;
  page.value = 1;
  receiptPage.value = 1;
  void load({ fresh: true });
}

function onSearchUpdate(next: string): void {
  if (staleSnapshot.value) return;
  q.value = next;
  page.value = 1;
  receiptPage.value = 1;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    if (!staleSnapshot.value) void load();
  }, 220);
}

function onFilterChange(): void {
  if (staleSnapshot.value) return;
  page.value = 1;
  receiptPage.value = 1;
  void load();
}

function onReceiptFilterChange(next: BankReceiptFilter): void {
  if (staleSnapshot.value) return;
  receiptFilter.value = next;
  receiptPage.value = 1;
  void load();
}

function onReceiptPageChange(next: number): void {
  if (staleSnapshot.value) return;
  receiptPage.value = next;
  void load();
}

function onFlowPageChange(next: number): void {
  if (staleSnapshot.value) return;
  page.value = next;
  void load();
}

function switchTab(next: BankTab): void {
  if (staleSnapshot.value || activeTab.value === next) return;
  activeTab.value = next;
  if (next === "receipts") receiptPage.value = 1;
  else page.value = 1;
  void load();
}

function drillIntoMonth(item: BankMonthView): void {
  if (staleSnapshot.value) return;
  accountRef.value = item.account_ref;
  monthFilter.value = item.month;
  activeTab.value = "flows";
  page.value = 1;
  void load();
}

function inspectFlowById(flowId: string): void {
  if (staleSnapshot.value) return;
  const hit = payload.value?.rows.find((row) => row.id === flowId);
  if (hit) {
    selectedRow.value = hit;
    return;
  }
  activeTab.value = "flows";
  page.value = 1;
  const loadPromise = load();
  const expectedGen = reqGen;
  void loadPromise.then((ok) => {
    if (!ok || expectedGen !== reqGen || staleSnapshot.value) return;
    const found = payload.value?.rows.find((row) => row.id === flowId);
    if (found) selectedRow.value = found;
  });
}

function openRowPreview(row: BankTransactionRow): void {
  if (staleSnapshot.value || !row.preview) return;
  previewModal.value = { label: `${row.source_display_name} 第 ${row.page} 页`, preview: row.preview };
}

function openReceiptPreview(rc: BankReceiptView): void {
  if (staleSnapshot.value || !rc.preview) return;
  previewModal.value = { label: `${rc.source_display_name} 第 ${rc.page} 页`, preview: rc.preview };
}

function onDrawerPreview(next: { label: string; preview: PreviewRef }): void {
  if (staleSnapshot.value) return;
  previewModal.value = next;
}

function onFilesMutated(): void {
  bankLayouts.value?.refreshFiles();
  periodCheck.value?.refreshFiles();
  emit("mutated");
  reloadFresh();
}

async function stageFilesForImport(files: File[]): Promise<void> {
  if (staleSnapshot.value) return;
  activeTab.value = "files";
  await nextTick();
  if (staleSnapshot.value) return;
  await fileBrowser.value?.stageFilesForImport(files);
}

defineExpose({
  reloadFresh,
  stageFilesForImport,
  stale: computed(() => staleSnapshot.value),
  uploading: computed(() => Boolean(fileBrowser.value?.uploading)),
});

watch(
  () => `${companySourceKey(props.company, [props.dirKey])}:${props.dirKey}`,
  () => {
    clearTimeout(searchTimer);
    accountRef.value = "";
    monthFilter.value = props.initialMonth;
    q.value = "";
    direction.value = "all";
    matchStatus.value = "all";
    receiptFilter.value = "all";
    page.value = 1;
    receiptPage.value = 1;
    selectedRow.value = null;
    previewModal.value = null;
    issuesOpen.value = false;
    setStale(false);
    void load({ fresh: true });
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  clearTimeout(searchTimer);
  reqGen += 1;
});
</script>

<template>
  <section class="bank-workspace" aria-label="银行流水工作台">
    <div class="bank-scope-bar">
      <div class="bank-scope-bar__controls">
        <select
          v-model="accountRef"
          aria-label="选择银行账户"
          :disabled="loading || staleSnapshot || !(payload?.accounts.length)"
          @change="onFilterChange"
        >
          <option value="">全部账户（{{ payload?.accounts.length ?? 0 }}）</option>
          <option v-for="acct in payload?.accounts ?? []" :key="acct.account_ref" :value="acct.account_ref">
            {{ acct.label }}{{ acct.missing_months.length ? ` · 缺 ${acct.missing_months.length} 月` : "" }}
          </option>
        </select>

        <select
          v-model="monthFilter"
          aria-label="选择月份"
          :disabled="loading || staleSnapshot"
          @change="onFilterChange"
        >
          <option value="">全部月份</option>
          <option v-for="m in availableMonths" :key="m" :value="m">{{ m }}</option>
        </select>
      </div>
      <div class="bank-scope-bar__actions">
        <button type="button" class="ghost" :disabled="loading" :aria-busy="loading" @click="reloadFresh">
          {{ loading ? "读取中…" : "重新读取" }}
        </button>
      </div>
    </div>

    <div v-if="staleSnapshot" class="banner banner--error bank-stale-banner" role="alert">
      <span>银行流水来源文件或版式已发生变化，当前列表已暂停翻页、筛选与预览，请重新读取最新快照。</span>
      <button ref="reloadBtn" type="button" class="primary" :disabled="loading" :aria-busy="loading" @click="reloadFresh">
        {{ loading ? "读取中…" : "重新读取最新数据" }}
      </button>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>

    <template v-if="payload && !staleSnapshot">
      <BankAccountSummary
        :payload="payload"
        :issues-open="issuesOpen"
        @toggle-issues="issuesOpen = !issuesOpen"
      />

      <BankSourceIssues
        v-if="issuesOpen"
        :issues="payload.issues"
        :unrecognized-sources="unrecognizedSources"
        @open-files-tab="switchTab('files')"
        @focus-flow="inspectFlowById"
      />

      <div class="tabs bank-workspace-tabs" role="tablist" aria-label="银行流水视图">
        <button type="button" role="tab" :aria-selected="activeTab === 'flows'" @click="switchTab('flows')">
          逐笔流水（{{ payload.summary.scope_totals.row_count }}）
        </button>
        <button type="button" role="tab" :aria-selected="activeTab === 'receipts'" @click="switchTab('receipts')">
          回单匹配（{{ payload.coverage.matched }}/{{ payload.coverage.total_flows }}）
        </button>
        <button type="button" role="tab" :aria-selected="activeTab === 'months'" @click="switchTab('months')">
          月度汇总（{{ payload.periods.length }}）
        </button>
        <button type="button" role="tab" :aria-selected="activeTab === 'files'" @click="switchTab('files')">
          文件与导入（{{ payload.sources.length }}）
        </button>
      </div>

      <BankTransactionTable
        v-if="activeTab === 'flows'"
        :rows="payload.rows"
        :total="payload.pagination.total"
        :page="payload.pagination.page"
        :page-size="payload.pagination.page_size"
        :has-next="payload.pagination.has_next"
        :loading="loading"
        :disabled="staleSnapshot"
        :q="q"
        :direction="direction"
        :match-status="matchStatus"
        :sort="sort"
        :selected-row-id="selectedRow?.id ?? ''"
        :filtered-totals="payload.summary.filtered_totals"
        @update:q="onSearchUpdate"
        @update:direction="direction = $event; onFilterChange()"
        @update:match-status="matchStatus = $event; onFilterChange()"
        @update:sort="sort = $event; onFilterChange()"
        @update:page="onFlowPageChange"
        @select-row="!staleSnapshot && (selectedRow = $event)"
        @preview-row="openRowPreview"
      />

      <BankReceiptList
        v-else-if="activeTab === 'receipts'"
        :receipts="payload.receipts"
        :coverage="payload.coverage"
        :counts="payload.receipt_counts"
        :filter="receiptFilter"
        :total="payload.pagination.total"
        :page="payload.pagination.page"
        :page-size="payload.pagination.page_size"
        :has-next="payload.pagination.has_next"
        :loading="loading"
        :disabled="staleSnapshot"
        @update:filter="onReceiptFilterChange"
        @update:page="onReceiptPageChange"
        @preview-receipt="openReceiptPreview"
        @inspect-flow="inspectFlowById"
      />

      <section v-else-if="activeTab === 'months'" class="bank-months-view" aria-label="银行月度汇总">
        <div class="overview-table-wrap">
          <table class="grid" aria-label="月度余额链汇总表">
            <thead>
              <tr>
                <th>账户</th>
                <th>月份</th>
                <th class="num">期初余额</th>
                <th class="num">收入</th>
                <th class="num">支出</th>
                <th class="num">期末余额</th>
                <th class="num">笔数</th>
                <th>回单覆盖</th>
                <th>校验状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="m in payload.periods"
                :key="`${m.account_ref}-${m.month}`"
                :class="{ 'row--failed': !m.ok }"
              >
                <td>{{ m.account_label }}</td>
                <td class="mono">{{ m.month }}</td>
                <td class="num">{{ m.opening === null ? "—" : money(m.opening) }}</td>
                <td class="num bank-num--in">{{ m.inflow === null ? "—" : money(m.inflow) }}</td>
                <td class="num bank-num--out">{{ m.outflow === null ? "—" : money(m.outflow) }}</td>
                <td class="num">{{ m.closing === null ? "—" : money(m.closing) }}</td>
                <td class="num">{{ m.rows }}</td>
                <td>{{ m.missing ? "—" : `${m.matched_rows}/${m.rows}` }}</td>
                <td>
                  <span v-if="m.missing" class="tag pill-danger">缺 {{ m.month }} 对账单</span>
                  <span v-else-if="m.source_conflict" class="tag pill-danger">来源重叠</span>
                  <span v-else-if="!m.balance_chain_ok" class="tag pill-danger">余额链不成立</span>
                  <span v-else-if="!m.month_controls_verified" class="tag pill-warn">页脚未完整核对</span>
                  <span v-else class="tag pill-ok">✓ 成立</span>
                </td>
                <td>
                  <button v-if="!m.missing" type="button" class="link" @click="drillIntoMonth(m)">查看逐笔</button>
                  <button v-else type="button" class="link" @click="switchTab('files')">补充文件</button>
                </td>
              </tr>
              <tr v-if="!payload.periods.length">
                <td colspan="10" class="overview-empty">暂无月度汇总数据，请先导入整月银行对账单 PDF 或 CSV/XLSX。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <div v-else class="bank-files-tab">
        <WorkspaceFileBrowser
          ref="fileBrowser"
          :company="company"
          :dir-key="dirKey"
          :is-invoice-dir="false"
          @mutated="onFilesMutated"
        />
        <details class="ws-details-tech" :open="unrecognizedSources.length > 0">
          <summary>银行版式与自定义列映射（未识别 {{ unrecognizedSources.length }} 个）</summary>
          <BankLayouts ref="bankLayouts" :company="company" :dir-key="dirKey" />
        </details>
        <details class="ws-details-tech">
          <summary>属期文件夹核对与文件归位</summary>
          <PeriodFolderCheck ref="periodCheck" :company="company" :dir-key="dirKey" />
        </details>
      </div>
    </template>

    <p v-else-if="loading && !staleSnapshot" class="muted" aria-busy="true">正在读取银行流水与回单…</p>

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
