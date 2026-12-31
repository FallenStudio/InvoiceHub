<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type {
  Company,
  CompanyConsistencyPayload,
  CompanyPendingInvoice,
  ConsistencyGroup,
  ConsistencyItem,
  ConsistencyReportPayload,
  InvoiceRow,
} from "../api/types";
import { FRESHNESS_LABELS, errorText, money, ratePercent } from "../format";
import { useModulesStore } from "../stores/modules";
import { useWorkspaceStore } from "../stores/workspace";
import { toast } from "../toast";
import InvoiceManualEditModal from "./InvoiceManualEditModal.vue";
import WsModal from "./WsModal.vue";

// Company-wide Consistency & Pending-Review Center (WS-17).
// When mounted with a registered `company`, aggregates all local/remote invoice directories'
// pending-review invoices, cross-directory multi-format mismatches, bank statement consistency
// checks (balance chain, continuity, duplicates, footer totals, unrecognized files), and period
// folder checks. Falls back to legacy `/api/v1/consistency-report` when `company` is omitted.
const props = defineProps<{ active: boolean; recovery: boolean; company?: Company }>();
const emit = defineEmits<{ navigate: [path: string] }>();

const modules = useModulesStore();
const workspace = useWorkspaceStore();

const onlyMismatch = ref(false);
const loading = ref(false);
const error = ref("");

// Company-mode state
const report = ref<CompanyConsistencyPayload | null>(null);
const activeTab = ref<"pending" | "bank" | "formats" | "directories">("pending");
const userPickedTab = ref(false);
const pendingDirFilter = ref("");

// Legacy single-target fallback state
const legacyStats = ref<{ total_groups: number; consistent_groups: number; inconsistent_groups: number }>({
  total_groups: 0,
  consistent_groups: 0,
  inconsistent_groups: 0,
});
const legacyGroups = ref<ConsistencyGroup[]>([]);

// Inline split-pane manual review modal state
const reviewTarget = ref<{
  row: InvoiceRow;
  dirKey: string;
  targetId: string;
  activeMonitored: boolean;
} | null>(null);

// Legacy / read-only detail modal state
const detailItem = ref<ConsistencyItem | null>(null);
const detailRecord = ref<InvoiceRow | null>(null);
const detailLoading = ref(false);
const detailError = ref("");
const actionBusy = ref<"" | "open" | "location">("");

let loadGeneration = 0;

const BANK_CATEGORY_LABELS: Record<string, string> = {
  balance: "余额断链",
  continuity: "跨月衔接",
  footer: "页脚合计",
  duplicate: "疑似重复",
  baseline: "整月证据",
  unrecognized: "未识别版式",
  period: "期间越界",
};

const BANK_STATE_LABELS: Record<string, string> = {
  no_statements: "尚未识别到对账单",
  missing_dir: "银行流水目录未连接",
  unreadable: "银行流水暂不可读",
};

function classificationMeta(value?: string): { label: string; tone: string } {
  const normalized = String(value || "").trim();
  if (normalized === "ok") return { label: "已识别", tone: "pill-ok" };
  if (normalized === "conflict") return { label: "冲突", tone: "pill-danger" };
  return { label: "待核对", tone: "pill-warn" };
}

function bankLevelTone(level: string): string {
  if (level === "错误") return "pill-danger";
  if (level === "警告") return "pill-warn";
  return "";
}

function bankPeriodStatus(row: { ok: boolean; missing_months: string[] }): string {
  if (row.missing_months?.length) return `缺 ${row.missing_months.join("、")} 对账单`;
  return row.ok ? "✓ 守恒一致" : "期初 + 收入 − 支出 ≠ 期末";
}

function freshnessLabel(state?: string): string {
  const key = (state || "") as keyof typeof FRESHNESS_LABELS;
  return FRESHNESS_LABELS[key] || state || "未知";
}

function pickDefaultTab(payload: CompanyConsistencyPayload): "pending" | "bank" | "formats" | "directories" {
  const s = payload.summary;
  if (!s) return "pending";
  if (s.pending_invoice_count > 0) return "pending";
  if (s.bank_error_count > 0 || s.bank_warning_count > 0 || s.bank_unrecognized_count > 0) return "bank";
  if (s.format_mismatch_count > 0) return "formats";
  if (s.misfiled_period_count > 0 || s.stale_directory_count > 0) return "directories";
  return "pending";
}

function selectTab(tab: "pending" | "bank" | "formats" | "directories"): void {
  userPickedTab.value = true;
  activeTab.value = tab;
}

const pendingDirectories = computed(() => {
  const map = new Map<string, string>();
  for (const item of report.value?.pending_invoices ?? []) {
    map.set(item.dir_key, item.dir_label);
  }
  return [...map.entries()].map(([key, label]) => ({ key, label }));
});

const filteredPending = computed(() => {
  const list = report.value?.pending_invoices ?? [];
  const byDir = pendingDirFilter.value ? list.filter((item) => item.dir_key === pendingDirFilter.value) : list;
  return onlyMismatch.value ? byDir.filter((item) => item.severity === "error") : byDir;
});

const editablePendingQueue = computed(() => filteredPending.value.filter((item) => item.editable && item.source_path));

const hasNextReview = computed(() => {
  if (!reviewTarget.value) return false;
  return editablePendingQueue.value.some(
    (item) =>
      item.dir_key !== reviewTarget.value?.dirKey || item.invoice_key !== reviewTarget.value?.row.invoice_key,
  );
});

const filteredBankIssues = computed(() => {
  const issues = report.value?.bank_consistency?.issues ?? [];
  return onlyMismatch.value ? issues.filter((item) => item.level !== "提示") : issues;
});

// checks_ok 只覆盖已解析的资料。筛选掉提示、尚未识别完或没有对账单时不能给出整组通过的结论。
const bankStatus = computed(() => {
  const bank = report.value?.bank_consistency;
  if (!bank) return { ok: false, label: "待核对" };
  if (bank.state !== "ok") return { ok: false, label: BANK_STATE_LABELS[bank.state] || "银行资料待核对" };
  if (bank.stats.error_count) return { ok: false, label: "校验未通过" };
  if (!bank.recognition_complete || bank.unavailable_files.length) return { ok: false, label: "部分文件待识别" };
  if (!bank.checks_ok || bank.stats.warning_count) return { ok: false, label: "存在待核对项" };
  if (bank.stats.notice_count) return { ok: false, label: `有 ${bank.stats.notice_count} 条提示` };
  return { ok: true, label: "已识别对账单校验一致" };
});

// 顶部与页签统计完整问题清单（含提示），不把未识别文件再加到已经包含它的警告数上。
const bankIssueCount = computed(() => report.value?.summary.bank_issue_count ?? 0);

function toInvoiceRow(item: CompanyPendingInvoice): InvoiceRow {
  return {
    invoice_key: item.invoice_key,
    source_path: item.source_path,
    source_file: item.source_file,
    file_format: item.file_type,
    invoice_type: item.invoice_type,
    business_type: item.business_type,
    classification_status: item.classification_status,
    classification_issue: item.classification_issue,
    invoice_number: item.invoice_number,
    invoice_date: item.invoice_date,
    seller: item.seller,
    buyer: item.buyer,
    amount: item.amount,
    pretax_amount: item.pretax_amount,
    tax_amount: item.tax_amount,
    tax_rate: item.tax_rate,
    status: item.status,
    has_manual_override: item.has_manual_override,
    review_reasons: item.review_reasons,
    ledger_warnings: item.ledger_warnings,
  };
}

function isMonitoredDir(dirKey: string): boolean {
  return Boolean(props.company?.monitored && props.company?.monitored_subdir_key === dirKey);
}

function openPendingReview(item: CompanyPendingInvoice): void {
  if (!item.editable || !item.source_path) return;
  reviewTarget.value = {
    row: toInvoiceRow(item),
    dirKey: item.dir_key,
    targetId: item.target_id,
    activeMonitored: isMonitoredDir(item.dir_key),
  };
}

function openFormatItemReview(group: ConsistencyGroup, item: ConsistencyItem): void {
  if (!props.company || !group.dir_key || !group.editable || !item.source_path || !item.invoice_key) {
    void openDetail(item);
    return;
  }
  reviewTarget.value = {
    row: {
      invoice_key: String(item.invoice_key),
      source_path: item.source_path,
      source_file: item.file_name || "",
      file_format: item.file_type || "",
      invoice_type: item.invoice_type || "",
      business_type: item.business_type || "",
      classification_status: item.classification_status || "",
      classification_issue: item.classification_issue || "",
      invoice_number: item.invoice_number || "",
      invoice_date: item.invoice_date || "",
      seller: item.seller || "",
      buyer: item.buyer || "",
      amount: item.amount || "",
      pretax_amount: item.pretax_amount || "",
      tax_amount: item.tax_amount || "",
      tax_rate: item.tax_rate || "",
      status: item.status || "待核对",
      has_manual_override: Boolean(item.has_manual_override),
      review_reasons: item.review_reasons ?? [],
    },
    dirKey: group.dir_key,
    targetId: group.target_id || "",
    activeMonitored: isMonitoredDir(group.dir_key),
  };
}

async function onReviewSaved(detail?: { next?: boolean; reset?: boolean }): Promise<void> {
  const prevDir = reviewTarget.value?.dirKey ?? "";
  const prevKey = reviewTarget.value?.row.invoice_key ?? "";
  await load();
  if (detail?.next) {
    const nextItem =
      editablePendingQueue.value.find((item) => item.dir_key !== prevDir || item.invoice_key !== prevKey)
      ?? editablePendingQueue.value[0]
      ?? null;
    if (nextItem) {
      openPendingReview(nextItem);
      return;
    }
    toast("当前筛选的待核对发票已全部处理完成。");
  }
  reviewTarget.value = null;
}

function openCompanyDirectory(dirKey: string): void {
  if (!props.company) return;
  workspace.setReturnContext({
    companyId: props.company.id,
    path: "/consistency",
    label: "异常与一致性",
  });
  workspace.open({ kind: "directory", companyId: props.company.id, dirKey });
  emit("navigate", "/data");
}

async function load(): Promise<void> {
  const mine = ++loadGeneration;
  loading.value = true;
  error.value = "";
  try {
    if (props.company) {
      const qs = onlyMismatch.value ? "?only_issues=true" : "";
      const payload = await request<CompanyConsistencyPayload>(
        `/api/v1/companies/${encodeURIComponent(props.company.id)}/consistency${qs}`,
        { timeoutMs: 60_000 },
      );
      if (mine !== loadGeneration) return;
      report.value = payload;
      if (!userPickedTab.value) {
        activeTab.value = pickDefaultTab(payload);
      }
      if (pendingDirFilter.value && !payload.pending_invoices.some((item) => item.dir_key === pendingDirFilter.value)) {
        pendingDirFilter.value = "";
      }
      return;
    }

    const qs = onlyMismatch.value ? "?only_mismatch=true" : "";
    const payload = await request<ConsistencyReportPayload>(`/api/v1/consistency-report${qs}`);
    if (mine !== loadGeneration) return;
    legacyStats.value = {
      total_groups: Number(payload.stats?.total_groups || 0),
      consistent_groups: Number(payload.stats?.consistent_groups || 0),
      inconsistent_groups: Number(payload.stats?.inconsistent_groups || 0),
    };
    legacyGroups.value = Array.isArray(payload.groups) ? payload.groups : [];
  } catch (cause) {
    if (mine === loadGeneration) {
      if (props.company && cause instanceof ApiError && cause.status === 404) {
        error.value = "当前运行中的后端尚未载入公司级一致性接口（HTTP 404）。请先重启本机 InvoiceHub 服务，再刷新本页。";
      } else {
        error.value = errorText(cause) || "加载一致性报告失败";
      }
    }
  } finally {
    if (mine === loadGeneration) loading.value = false;
  }
}

function invoiceKeyFor(item: ConsistencyItem): string {
  if (item.invoice_key) return String(item.invoice_key);
  const match = String(item.detail_url || "").match(/\/invoices\/([^/?#]+)/);
  return match ? decodeURIComponent(match[1] ?? "") : "";
}

async function openDetail(item: ConsistencyItem): Promise<void> {
  detailItem.value = item;
  detailRecord.value = null;
  detailError.value = "";
  const key = invoiceKeyFor(item);
  if (!key) {
    detailError.value = "未找到发票记录标识";
    return;
  }
  detailLoading.value = true;
  try {
    const payload = await request<{ item?: InvoiceRow } & InvoiceRow>(`/api/v1/invoices/${encodeURIComponent(key)}`);
    detailRecord.value = payload.item ?? payload;
  } catch (cause) {
    detailError.value = errorText(cause) || "读取发票详情失败";
  } finally {
    detailLoading.value = false;
  }
}

async function openFileAction(action: "open-file" | "open-location"): Promise<void> {
  if (!detailItem.value || actionBusy.value) return;
  const key = invoiceKeyFor(detailItem.value);
  if (!key) return;
  actionBusy.value = action === "open-file" ? "open" : "location";
  detailError.value = "";
  try {
    await request(`/api/v1/invoices/${encodeURIComponent(key)}/${action}`, { method: "POST", body: {} });
  } catch (cause) {
    detailError.value = errorText(cause) || "操作失败";
  } finally {
    actionBusy.value = "";
  }
}

function onDataUpdated(): void {
  if (props.active) void load();
}

watch(onlyMismatch, () => {
  void load();
});

watch(
  () => props.company?.id,
  () => {
    // 新公司的请求可能失败，在发出请求前移除上家公司的报告和原票入口。
    report.value = null;
    detailItem.value = null;
    detailRecord.value = null;
    userPickedTab.value = false;
    pendingDirFilter.value = "";
    reviewTarget.value = null;
    void load();
  },
);

watch(() => modules.refresh.consistency ?? 0, () => {
  void load();
});

onMounted(() => {
  void load();
  window.addEventListener("workspace:invoices-updated", onDataUpdated);
  window.addEventListener("workspace:company-refreshed", onDataUpdated);
});

onBeforeUnmount(() => {
  window.removeEventListener("workspace:invoices-updated", onDataUpdated);
  window.removeEventListener("workspace:company-refreshed", onDataUpdated);
});
</script>

<template>
  <div class="ws-native-stack" aria-label="一致性报告">
    <div class="ws-row-actions">
      <label class="checkbox-inline">
        <input v-model="onlyMismatch" type="checkbox">
        {{ company ? "仅看异常与差异" : "仅看存在差异" }}
      </label>
      <button type="button" class="ghost" :disabled="loading" :aria-busy="loading" @click="load">
        {{ loading ? "核查中…" : "刷新核查" }}
      </button>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>

    <!-- Company-wide Consistency & Pending-Review Center (WS-17) -->
    <template v-if="company && report">
      <section class="ws-native-kpis consistency-kpis" aria-label="一致性与待核对统计">
        <button
          type="button"
          class="overview-kpi consistency-kpi-btn"
          :class="{ 'is-active': activeTab === 'pending', 'is-alert': report.summary.pending_invoice_count > 0 }"
          :aria-pressed="activeTab === 'pending'"
          @click="selectTab('pending')"
        >
          <span>待核对发票</span>
          <strong>{{ report.summary.pending_invoice_count }}</strong>
          <small>
            待核对 {{ report.summary.needs_review_invoice_count }} 张
            <template v-if="report.summary.ledger_incomplete_count"> · 缺除税价/税金 {{ report.summary.ledger_incomplete_count }} 张</template>
          </small>
        </button>

        <button
          type="button"
          class="overview-kpi consistency-kpi-btn"
          :class="{ 'is-active': activeTab === 'bank', 'is-alert': report.summary.bank_error_count > 0 || report.summary.bank_warning_count > 0 || !report.bank_consistency.recognition_complete }"
          :aria-pressed="activeTab === 'bank'"
          @click="selectTab('bank')"
        >
          <span>银行流水一致性</span>
          <strong>{{ bankIssueCount || (bankStatus.ok ? 0 : "—") }}</strong>
          <small>
            <template v-if="report.summary.bank_error_count || report.summary.bank_warning_count">
              错误 {{ report.summary.bank_error_count }} · 警告 {{ report.summary.bank_warning_count }} · 提示 {{ report.bank_consistency.stats.notice_count }}
            </template>
            <template v-else>{{ bankStatus.label }}</template>
          </small>
        </button>

        <button
          type="button"
          class="overview-kpi consistency-kpi-btn"
          :class="{ 'is-active': activeTab === 'formats', 'is-alert': report.summary.format_mismatch_count > 0 }"
          :aria-pressed="activeTab === 'formats'"
          @click="selectTab('formats')"
        >
          <span>同票多格式差异</span>
          <strong>{{ report.summary.format_mismatch_count }}</strong>
          <small>共 {{ report.summary.format_group_total }} 组多格式同票</small>
        </button>

        <button
          type="button"
          class="overview-kpi consistency-kpi-btn"
          :class="{ 'is-active': activeTab === 'directories', 'is-alert': report.summary.misfiled_period_count > 0 || report.summary.stale_directory_count > 0 }"
          :aria-pressed="activeTab === 'directories'"
          @click="selectTab('directories')"
        >
          <span>属期与目录状态</span>
          <span class="consistency-dir-counts">
            <span><strong>{{ report.summary.misfiled_period_count }}</strong>错放属期文件</span>
            <span><strong>{{ report.summary.stale_directory_count }}</strong>待核实目录</span>
          </span>
        </button>
      </section>

      <div class="tabs consistency-tabs" role="tablist" aria-label="一致性分类">
        <button type="button" role="tab" :aria-selected="activeTab === 'pending'" @click="selectTab('pending')">
          待核对发票（{{ report.summary.pending_invoice_count }}）
        </button>
        <button type="button" role="tab" :aria-selected="activeTab === 'bank'" @click="selectTab('bank')">
          银行流水一致性（{{ bankIssueCount || (bankStatus.ok ? 0 : "待核对") }}）
        </button>
        <button type="button" role="tab" :aria-selected="activeTab === 'formats'" @click="selectTab('formats')">
          同票多格式（{{ report.summary.format_group_total }}）
        </button>
        <button type="button" role="tab" :aria-selected="activeTab === 'directories'" @click="selectTab('directories')">
          属期与目录（{{ report.directory_health.length }}）
        </button>
      </div>

      <!-- Tab 1: Pending Invoices -->
      <section v-if="activeTab === 'pending'" class="panel" aria-label="全目录待核对发票">
        <div class="panel__head">
          <div>
            <h3>待核对发票汇集</h3>
            <p class="muted">汇集本公司全部发票目录中状态为「待核对」或缺少除税价/税金的发票，点击「核对」可对照原票直接补录并同步成本校验表。</p>
          </div>
          <label v-if="pendingDirectories.length > 1" class="field consistency-inline-filter">
            目录
            <select v-model="pendingDirFilter" aria-label="按来源目录筛选待核对发票">
              <option value="">全部目录</option>
              <option v-for="d in pendingDirectories" :key="d.key" :value="d.key">{{ d.label }}</option>
            </select>
          </label>
        </div>

        <div v-if="filteredPending.length" class="ws-table-scroll">
          <table class="grid">
            <thead>
              <tr>
                <th>来源目录</th>
                <th>发票号码 / 文件</th>
                <th>格式</th>
                <th>销售方 / 购买方</th>
                <th class="num">开票金额</th>
                <th>发票大类与业务</th>
                <th>待核对原因</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in filteredPending" :key="`${item.dir_key}:${item.invoice_key}:${item.source_path}`">
                <td class="nowrap">
                  <button type="button" class="link" @click="openCompanyDirectory(item.dir_key)">{{ item.dir_label }}</button>
                </td>
                <td>
                  <div class="nowrap">{{ item.invoice_number || "（无票号）" }}</div>
                  <small class="muted">{{ item.source_file }}</small>
                </td>
                <td class="nowrap">{{ (item.file_type || "—").toUpperCase() }}</td>
                <td>
                  <div>{{ item.seller || "（缺销售方）" }}</div>
                  <small class="muted">购：{{ item.buyer || "—" }}</small>
                </td>
                <td class="num nowrap">
                  <div>{{ item.amount ? money(item.amount) : "—" }}</div>
                  <small class="muted">{{ item.tax_rate ? ratePercent(item.tax_rate) : "无税率" }}</small>
                </td>
                <td>
                  <div>{{ item.invoice_type || "（未识别）" }}</div>
                  <small class="muted">{{ item.business_type || "—" }}</small>
                </td>
                <td>
                  <span class="tag" :class="item.severity === 'error' ? 'pill-warn' : ''">
                    {{ item.status || "待核对" }}
                  </span>
                  <span v-if="item.has_manual_override" class="tag">已手改</span>
                  <div class="consistency-reasons">
                    {{ [...item.review_reasons, ...item.ledger_warnings].join("；") || "待人工核对" }}
                  </div>
                </td>
                <td class="nowrap">
                  <button
                    v-if="item.editable && item.source_path"
                    type="button"
                    class="primary consistency-act-btn"
                    @click="openPendingReview(item)"
                  >核对</button>
                  <span v-else class="muted">{{ item.remote ? "服务器只读" : "不可编辑" }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="empty-state">
          <b>全部发票字段完整，暂无待核对项</b>
          <span>本公司已汇总的发票目录中没有缺字段、分类冲突或缺少除税价/税金的发票。</span>
        </div>
      </section>

      <!-- Tab 2: Bank Statement Consistency -->
      <section v-if="activeTab === 'bank'" class="ws-native-stack" aria-label="银行流水一致性核查">
        <div class="panel">
          <div class="panel__head">
            <div>
              <h3>银行流水一致性与余额勾稽</h3>
              <p class="muted">
                复用银行对账单余额链硬校验：逐笔余额守恒、期末余额、页脚收支合计、跨月连续性（断档/重叠/期初衔接）、疑似重复行、表外整月证据与未识别版式。
              </p>
            </div>
            <div class="actions">
              <span class="tag" :class="bankStatus.ok ? 'pill-ok' : 'pill-warn'">
                {{ bankStatus.label }}
              </span>
              <button type="button" class="ghost" @click="openCompanyDirectory('bank_flow_dir')">打开银行流水目录</button>
            </div>
          </div>

          <p
            v-if="report.bank_consistency.state !== 'ok' && report.bank_consistency.message"
            class="banner"
            :class="report.bank_consistency.state === 'unreadable' ? 'banner--error' : 'banner--note'"
            role="status"
          >
            {{ report.bank_consistency.message }}
            <template v-if="report.bank_consistency.sources?.receipts">
              （当前目录共有 {{ report.bank_consistency.sources.receipts }} 份电子回单，余额勾稽仅以对账单为准。）
            </template>
          </p>

          <p v-if="report.bank_consistency.recognition_complete === false" class="banner banner--warn" role="status">
            部分银行文件达到单次扫描上限，待核对不代表空文件；请前往银行流水目录刷新继续识别。
          </p>

          <!-- Categorized bank consistency issues -->
          <div v-if="filteredBankIssues.length" class="ws-table-scroll">
            <table class="grid" aria-label="银行流水一致性问题清单">
              <thead>
                <tr>
                  <th>级别</th>
                  <th>核查类别</th>
                  <th>说明</th>
                  <th>处理入口</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(issue, idx) in filteredBankIssues" :key="`${issue.code}-${idx}`" :class="{ 'row--failed': issue.level === '错误' }">
                  <td class="nowrap">
                    <span class="tag" :class="bankLevelTone(issue.level)">{{ issue.level }}</span>
                  </td>
                  <td class="nowrap">{{ BANK_CATEGORY_LABELS[issue.category] || issue.code }}</td>
                  <td>{{ issue.message }}</td>
                  <td class="nowrap">
                    <button type="button" class="link" @click="openCompanyDirectory(issue.dir_key || 'bank_flow_dir')">
                      {{ issue.category === "unrecognized" ? "确认列映射" : "前往核查" }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else-if="bankStatus.ok" class="banner banner--ok" role="status">
            已识别对账单未发现校验异常。
          </p>
          <p v-else-if="onlyMismatch && report.bank_consistency.stats.notice_count" class="banner banner--note">
            取消“仅看异常与差异”可查看提示。
          </p>

          <!-- Unrecognized / broken-chain bank files -->
          <div v-if="report.bank_consistency.unrecognized_files.length || report.bank_consistency.broken_chain_files.length" class="consistency-subblock">
            <h4>待处理银行文件</h4>
            <ul class="ws-mismatch-list">
              <li v-for="file in report.bank_consistency.unrecognized_files" :key="`unrec:${file.file_ref}`">
                <strong>{{ file.name }}</strong>（未识别版式）：{{ file.message }}
                <button type="button" class="link" @click="openCompanyDirectory('bank_flow_dir')">去确认列映射</button>
              </li>
              <li v-for="file in report.bank_consistency.broken_chain_files" :key="`brk:${file.file_ref}`">
                <strong>{{ file.name }}</strong>（余额链断点 {{ file.break_count }} 处）：{{ file.message }}
                <button type="button" class="link" @click="openCompanyDirectory('bank_flow_dir')">查看核对说明</button>
              </li>
            </ul>
          </div>

          <!-- Per-account monthly conservation tables -->
          <div v-if="report.bank_consistency.accounts.length" class="consistency-subblock">
            <h4>各账户月度守恒核查（期初 + 收入 − 支出 = 期末）</h4>
            <div v-for="account in report.bank_consistency.accounts" :key="account.account_no" class="ws-table-scroll consistency-bank-account">
              <table class="grid ledger" :aria-label="`${account.label} 月度守恒`">
                <caption>
                  {{ account.label }} · <span class="muted">{{ account.account_name }}（{{ account.first_month }} 至 {{ account.last_month }}）</span>
                </caption>
                <thead>
                  <tr>
                    <th>期间</th>
                    <th class="num">期初余额</th>
                    <th class="num">收入</th>
                    <th class="num">支出</th>
                    <th class="num">期末余额</th>
                    <th class="num">笔数</th>
                    <th>一致性校验</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in account.periods" :key="row.period" :class="{ 'row--failed': !row.ok }">
                    <th scope="row" class="nowrap">{{ row.period }}</th>
                    <td class="num">{{ money(row.opening) }}</td>
                    <td class="num">{{ money(row.inflow) }}</td>
                    <td class="num">{{ money(row.outflow) }}</td>
                    <td class="num">{{ money(row.closing) }}</td>
                    <td class="num">{{ row.rows }}</td>
                    <td class="nowrap">{{ bankPeriodStatus(row) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <details v-if="report.bank_consistency.checks.length" class="checks" :class="{ 'checks--failed': !report.bank_consistency.checks_ok }" :open="!report.bank_consistency.checks_ok">
            <summary><strong>余额校验明细（{{ report.bank_consistency.checks.length }} 项）</strong></summary>
            <ul>
              <li v-for="chk in report.bank_consistency.checks" :key="chk.code + chk.message" :class="{ 'check--failed': !chk.ok }">
                {{ chk.ok ? "✓" : "✗" }} {{ chk.message }}
              </li>
            </ul>
          </details>
        </div>
      </section>

      <!-- Tab 3: Multi-Format Same-Invoice Consistency -->
      <section v-if="activeTab === 'formats'" class="ws-native-stack" aria-label="同票多格式一致性">
        <section
          v-for="group in report.format_groups"
          :key="`${group.dir_key || ''}:${group.pair_key || group.invoice_number}`"
          class="panel"
        >
          <div class="panel__head">
            <div>
              <h3>
                {{ group.invoice_number || group.pair_key || "--" }}
                <span v-if="group.dir_label" class="tag">{{ group.dir_label }}</span>
              </h3>
              <p class="muted">格式：{{ (group.formats || []).join(" / ") || "--" }}，文件 {{ group.file_count || 0 }} 个</p>
            </div>
            <span class="tag" :class="group.consistent ? 'pill-ok' : 'pill-warn'">
              {{ group.consistent ? "一致" : "存在差异" }}
            </span>
          </div>
          <div class="ws-table-scroll">
            <table class="grid">
              <thead>
                <tr>
                  <th>格式</th><th>文件名</th><th>发票号码</th><th>发票大类</th><th>特定业务类型</th><th>类型识别</th><th class="num">金额</th><th>销售方</th><th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, idx) in group.items || []" :key="`${item.file_name || idx}-${item.file_type || ''}`">
                  <td class="nowrap">{{ item.file_type || "--" }}</td>
                  <td>
                    <button type="button" class="link" @click="openFormatItemReview(group, item)">{{ item.file_name || "--" }}</button>
                  </td>
                  <td class="nowrap">{{ item.invoice_number || "--" }}</td>
                  <td class="nowrap">{{ item.invoice_type || "--" }}</td>
                  <td class="nowrap">{{ item.business_type || "--" }}</td>
                  <td>
                    <span class="tag" :class="classificationMeta(item.classification_status).tone">
                      {{ classificationMeta(item.classification_status).label }}
                    </span>
                    <small v-if="item.classification_issue" class="muted" :title="item.classification_issue">
                      {{ item.classification_issue }}
                    </small>
                  </td>
                  <td class="num nowrap">{{ item.amount || "--" }}</td>
                  <td>{{ item.seller || "--" }}</td>
                  <td class="nowrap">
                    <button
                      v-if="group.editable && item.source_path"
                      type="button"
                      class="link"
                      @click="openFormatItemReview(group, item)"
                    >核对</button>
                    <span v-else class="muted">{{ group.remote ? "只读" : "—" }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <ul class="ws-mismatch-list">
            <li v-for="mismatch in group.mismatch_fields || []" :key="mismatch.field">
              <strong>{{ mismatch.field }}</strong>：{{ (mismatch.values || []).join(" / ") }}
            </li>
            <li v-if="!(group.mismatch_fields || []).length">无差异字段</li>
          </ul>
        </section>

        <div v-if="!loading && !report.format_groups.length" class="empty-state">
          <b>{{ onlyMismatch ? "暂无存在差异的多格式同票组" : "暂无多格式同票组" }}</b>
          <span>同一发票同时存在 PDF / OFD / XML 多格式源文件时，会在此自动比对字段与分类差异。</span>
        </div>
      </section>

      <!-- Tab 4: Period Folder & Directory Health -->
      <section v-if="activeTab === 'directories'" class="ws-native-stack" aria-label="属期与目录状态">
        <div class="panel">
          <div class="panel__head">
            <div>
              <h3>发票目录新鲜度与待核对分布</h3>
              <p class="muted">检查本公司全部发票目录是否已汇总、是否有未读变动以及待核对张数。</p>
            </div>
          </div>
          <div class="ws-table-scroll">
            <table class="grid">
              <thead>
                <tr>
                  <th>目录</th>
                  <th>数据状态</th>
                  <th class="num">总记录</th>
                  <th class="num">待核对</th>
                  <th class="num">同票多格式</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="dir in report.directory_health" :key="dir.dir_key">
                  <td>{{ dir.dir_label }} <span v-if="dir.remote" class="tag">服务器只读</span></td>
                  <td>
                    <span class="tag" :class="dir.freshness.state === 'fresh' || dir.freshness.state === 'monitored' ? 'pill-ok' : 'pill-warn'">
                      {{ freshnessLabel(dir.freshness.state) }}
                    </span>
                    <small v-if="dir.freshness.state === 'monitored'" class="muted"> 请在设置中查看后台监控是否运行。</small>
                    <small v-else-if="dir.freshness.message && (dir.remote || dir.freshness.state !== 'fresh')" class="muted"> {{ dir.freshness.message }}</small>
                  </td>
                  <td class="num">{{ dir.total }}</td>
                  <td class="num">{{ dir.needs_review }}</td>
                  <td class="num">{{ dir.duplicates }}</td>
                  <td class="nowrap">
                    <button type="button" class="link" @click="openCompanyDirectory(dir.dir_key)">打开目录</button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-if="report.period_checks.length" class="panel">
          <div class="panel__head">
            <div>
              <h3>银行流水与抵扣资料属期放错检查</h3>
              <p class="muted">按文件内容属期核对所在文件夹，避免跨月文件放错位置导致对账或抵扣漏月。</p>
            </div>
          </div>
          <div v-for="pc in report.period_checks" :key="pc.dir_key" class="consistency-subblock">
            <div class="ws-row-actions">
              <strong>{{ pc.dir_label }}</strong>
              <span v-if="pc.error || pc.mismatched || !pc.outside" class="tag" :class="pc.error || pc.mismatched > 0 ? 'pill-warn' : 'pill-ok'">
                {{ pc.error ? `读取异常：${pc.error}` : pc.mismatched > 0 ? `${pc.mismatched} 个文件可能放错属期` : "未发现放错属期文件" }}
              </span>
              <span v-if="pc.outside" class="tag">{{ pc.outside }} 个文件所在目录未标明属期</span>
              <button type="button" class="link" @click="openCompanyDirectory(pc.dir_key)">前往目录核对</button>
            </div>
            <ul v-if="pc.items.length" class="ws-mismatch-list">
              <li v-for="f in pc.items" :key="f.file">
                <strong>{{ f.file }}</strong>：所在「{{ f.folder || "根目录" }}」，内容属期「{{ f.content_period || "—" }}」
              </li>
            </ul>
          </div>
        </div>
      </section>
    </template>

    <!-- Legacy fallback when mounted without a company prop -->
    <template v-else-if="!company">
      <section class="ws-native-kpis" aria-label="一致性统计">
        <div class="overview-kpi"><span>总组数</span><strong>{{ legacyStats.total_groups }}</strong></div>
        <div class="overview-kpi"><span>一致</span><strong>{{ legacyStats.consistent_groups }}</strong></div>
        <div class="overview-kpi"><span>存在差异</span><strong>{{ legacyStats.inconsistent_groups }}</strong></div>
      </section>

      <section v-for="group in legacyGroups" :key="group.pair_key || group.invoice_number || JSON.stringify(group.formats)" class="panel">
        <div class="panel__head">
          <div>
            <h3>{{ group.invoice_number || group.pair_key || "--" }}</h3>
            <p class="muted">格式：{{ (group.formats || []).join(" / ") || "--" }}，文件 {{ group.file_count || 0 }} 个</p>
          </div>
          <span class="tag" :class="group.consistent ? 'pill-ok' : 'pill-warn'">
            {{ group.consistent ? "一致" : "存在差异" }}
          </span>
        </div>
        <div class="ws-table-scroll">
          <table class="grid">
            <thead>
              <tr>
                <th>格式</th><th>文件名</th><th>发票号码</th><th>发票大类</th><th>特定业务类型</th><th>类型识别</th><th class="num">金额</th><th>销售方</th><th>购买方</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, idx) in group.items || []" :key="`${item.file_name || idx}-${item.file_type || ''}`">
                <td class="nowrap">{{ item.file_type || "--" }}</td>
                <td>
                  <button type="button" class="link" @click="openDetail(item)">{{ item.file_name || "--" }}</button>
                </td>
                <td class="nowrap">{{ item.invoice_number || "--" }}</td>
                <td class="nowrap">{{ item.invoice_type || "--" }}</td>
                <td class="nowrap">{{ item.business_type || "--" }}</td>
                <td>
                  <span class="tag" :class="classificationMeta(item.classification_status).tone">
                    {{ classificationMeta(item.classification_status).label }}
                  </span>
                  <small v-if="item.classification_issue" class="muted" :title="item.classification_issue">
                    {{ item.classification_issue }}
                  </small>
                </td>
                <td class="num nowrap">{{ item.amount || "--" }}</td>
                <td>{{ item.seller || "--" }}</td>
                <td>{{ item.buyer || "--" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul class="ws-mismatch-list">
          <li v-for="mismatch in group.mismatch_fields || []" :key="mismatch.field">
            <strong>{{ mismatch.field }}</strong>：{{ (mismatch.values || []).join(" / ") }}
          </li>
          <li v-if="!(group.mismatch_fields || []).length">无差异字段</li>
        </ul>
      </section>

      <div v-if="!loading && !legacyGroups.length" class="empty-state">
        <b>暂无多格式同票组</b>
        <span>同一发票同时存在 PDF / OFD / XML 多格式源文件时，会在此自动比对字段差异。</span>
      </div>
    </template>

    <!-- Split-pane manual review modal opened directly from Consistency Center -->
    <InvoiceManualEditModal
      v-if="company && reviewTarget"
      :row="reviewTarget.row"
      :company-id="company.id"
      :dir-key="reviewTarget.dirKey"
      :target-id="reviewTarget.targetId"
      :active-monitored="reviewTarget.activeMonitored"
      :has-next="hasNextReview"
      @close="reviewTarget = null"
      @saved="onReviewSaved"
    />

    <!-- Legacy read-only detail modal -->
    <WsModal
      v-if="detailItem"
      :title="`发票详情 · ${detailItem.file_name || detailItem.invoice_number || ''}`"
      subtitle="同票组文件与提取字段对照"
      @close="detailItem = null"
    >
      <div class="ws-native-stack">
        <p v-if="detailLoading" class="muted" role="status">正在读取发票详情…</p>
        <p v-if="detailError" class="banner banner--error" role="alert">{{ detailError }}</p>
        <dl v-if="detailRecord" class="ws-kv-list">
          <div><dt>发票号码</dt><dd>{{ detailRecord.invoice_number || "--" }}</dd></div>
          <div><dt>开票时间</dt><dd>{{ detailRecord.invoice_date || "--" }}</dd></div>
          <div><dt>发票大类</dt><dd>{{ detailRecord.invoice_type || "--" }}</dd></div>
          <div><dt>特定业务类型</dt><dd>{{ detailRecord.business_type || "--" }}</dd></div>
          <div><dt>开票金额</dt><dd>{{ detailRecord.amount || "--" }}</dd></div>
          <div><dt>销售方</dt><dd>{{ detailRecord.seller || "--" }}</dd></div>
          <div><dt>购买方</dt><dd>{{ detailRecord.buyer || "--" }}</dd></div>
          <div><dt>文件名</dt><dd>{{ detailRecord.source_file || detailItem.file_name || "--" }}</dd></div>
        </dl>
        <div class="actions">
          <button type="button" class="primary" :disabled="Boolean(actionBusy)" @click="openFileAction('open-file')">
            {{ actionBusy === "open" ? "打开中…" : "打开原文件" }}
          </button>
          <button type="button" class="ghost" :disabled="Boolean(actionBusy)" @click="openFileAction('open-location')">
            {{ actionBusy === "location" ? "打开中…" : "打开所在位置" }}
          </button>
          <a
            v-if="detailItem.detail_url"
            class="settings-link-btn"
            :href="recovery ? `${detailItem.detail_url}?no_skin=1` : detailItem.detail_url"
          >经典详情页</a>
          <button type="button" class="ghost" @click="detailItem = null">关闭</button>
        </div>
      </div>
    </WsModal>
  </div>
</template>

<style scoped>
.consistency-kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px;
}
button.consistency-kpi-btn {
  display: block;
  width: 100%;
  text-align: left;
  cursor: pointer;
  min-height: 0;
  padding: 10px 14px;
  border: 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  border-left: 2px solid var(--line-strong);
  border-radius: 0;
  background: transparent;
  transition: border-color 150ms var(--ws-ease), background-color 150ms var(--ws-ease);
}
button.consistency-kpi-btn strong {
  font-variant-numeric: tabular-nums;
}
.overview-kpi .consistency-dir-counts {
  display: flex;
  flex-wrap: wrap;
  gap: 0 16px;
}
button.consistency-kpi-btn:hover,
button.consistency-kpi-btn:focus-visible {
  background: var(--surface-2);
  border-left-color: var(--ws-lime-deep);
}
button.consistency-kpi-btn.is-active {
  background: var(--ws-selected);
  border-left-color: var(--ws-lime-deep);
}
button.consistency-kpi-btn.is-alert strong {
  color: var(--amber);
}
.consistency-tabs {
  margin-top: 2px;
}
.consistency-inline-filter {
  min-width: 150px;
}
.consistency-reasons {
  margin-top: 4px;
  font-size: 12px;
  color: var(--ink-muted);
  max-width: 280px;
  white-space: normal;
}
.consistency-act-btn {
  min-height: 26px;
  padding: 2px 10px;
  font-size: 12px;
}
.consistency-subblock {
  margin-top: 12px;
  display: grid;
  gap: 8px;
}
.consistency-subblock h4 {
  margin: 0;
  font-size: 13.5px;
}
.consistency-bank-account + .consistency-bank-account {
  margin-top: 10px;
}
</style>
