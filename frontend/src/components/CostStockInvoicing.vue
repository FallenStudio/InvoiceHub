<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import {
  costBase, decimalText, unitCost,
  type CostItem, type CostSnapshot,
  type StockInvoicingAlert, type StockInvoicingPreview, type StockInvoicingRow, type StockInvoicingView,
} from "../api/costV2";
import type { Company } from "../api/types";
import { errorText } from "../format";
import { companySourceKey } from "../stores/companies";
import { toast } from "../toast";
import CostInvoicingModal from "./CostInvoicingModal.vue";
import WsModal from "./WsModal.vue";

const props = withDefaults(defineProps<{
  company: Company;
  pricingDate: string;
  saved: number;
  active: boolean;
  snapshot?: CostSnapshot | null;
}>(), { snapshot: null });
const emit = defineEmits<{ changed: [] }>();

const view = ref<StockInvoicingView | null>(null);
const drafts = ref<Record<string, string>>({});
const selectedKeys = ref<string[]>([]);
const invoicingModalOpen = ref(false);
const filter = ref("");
const statusFilter = ref<"all" | "danger" | "estimate" | "reconciled" | "remaining">("all");
const loading = ref(false);
const previewing = ref(false);
const saving = ref(false);
const acknowledging = ref(false);
const unknownWrite = ref(false);
const staleDrafts = ref(false);
const error = ref("");
const pendingPreview = ref<{ body: Record<string, unknown>; result: StockInvoicingPreview } | null>(null);
const alertModalOpen = ref(false);

const base = computed(() => `${costBase(props.company.id)}/stock-invoicing`);
let generation = 0;
let companyEpoch = 0;

function normalizeInput(text: string | undefined): string {
  return (text ?? "").trim();
}

function syncDraftsFromView(next: StockInvoicingView): void {
  const map: Record<string, string> = {};
  for (const row of next.items) {
    map[row.key] = row.estimated_quantity ?? "";
  }
  drafts.value = map;
  staleDrafts.value = false;
}

function isRowDirty(row: StockInvoicingRow): boolean {
  return normalizeInput(drafts.value[row.key]) !== (row.estimated_quantity ?? "");
}

const dirtyKeys = computed(() => (view.value?.items ?? []).filter(isRowDirty).map(row => row.key));
const dirtyCount = computed(() => dirtyKeys.value.length);
const snapshotItemByKey = computed(() => new Map<string, CostItem>((props.snapshot?.items ?? []).map(item => [item.key, item])));
const selectedKeySet = computed(() => new Set(selectedKeys.value));
const selectedRows = computed(() => (view.value?.items ?? []).filter(row => selectedKeySet.value.has(row.key)));
const allFilteredSelected = computed(() => filteredRows.value.length > 0 && filteredRows.value.every(row => selectedKeySet.value.has(row.key)));

function toggleRowSelect(key: string): void {
  if (selectedKeySet.value.has(key)) {
    selectedKeys.value = selectedKeys.value.filter(k => k !== key);
  } else {
    selectedKeys.value = [...selectedKeys.value, key];
  }
}

function toggleSelectAllFiltered(): void {
  const visibleKeys = filteredRows.value.map(row => row.key);
  if (allFilteredSelected.value) {
    const visibleSet = new Set(visibleKeys);
    selectedKeys.value = selectedKeys.value.filter(k => !visibleSet.has(k));
  } else {
    selectedKeys.value = Array.from(new Set([...selectedKeys.value, ...visibleKeys]));
  }
}

function clearSelection(): void {
  selectedKeys.value = [];
}

function openInvoicingForSelection(): void {
  if (selectedRows.value.length === 0) return;
  invoicingModalOpen.value = true;
}

function openInvoicingForRow(row: StockInvoicingRow): void {
  selectedKeys.value = [row.key];
  invoicingModalOpen.value = true;
}

function refPriceInfo(row: StockInvoicingRow): { gross: string; net: string; markup: string } | null {
  const snap = snapshotItemByKey.value.get(row.key);
  if (!snap?.v1_reference) return null;
  const gross = snap.v1_reference.gross_unit_price;
  const net = snap.v1_reference.net_unit_price;
  if (!gross && !net) return null;
  return { gross: gross ?? "待核对", net: net ?? "待核对", markup: snap.v1_reference.markup_percent };
}

const filteredRows = computed(() => {
  const words = filter.value.trim().toLowerCase();
  return (view.value?.items ?? []).filter(row => {
    if (words && !`${row.name} ${row.spec}`.toLowerCase().includes(words)) return false;
    if (statusFilter.value === "danger") return row.highlight_danger;
    if (statusFilter.value === "estimate") return row.state === "estimate_only";
    if (statusFilter.value === "reconciled") return row.state === "auto_reconciled";
    if (statusFilter.value === "remaining") {
      return row.remaining_quantity !== null && !row.remaining_quantity.startsWith("-") && row.remaining_quantity !== "0";
    }
    return true;
  });
});

const legacyImportableRows = computed(() => (view.value?.items ?? []).filter(
  row => row.legacy_v1_invoiced_quantity && row.legacy_v1_invoiced_quantity !== "0"
    && row.estimated_quantity === null && !row.has_sales_invoices,
));

const activeAlerts = computed<StockInvoicingAlert[]>(() => view.value?.unacknowledged_alerts ?? []);

function applyLoadedView(result: StockInvoicingView, preserveDirty: boolean): void {
  const hadDirty = preserveDirty && dirtyCount.value > 0 && view.value?.company_id === result.company_id;
  const previousDrafts = { ...drafts.value };
  view.value = result;
  pendingPreview.value = null;
  if (hadDirty) {
    // Never overwrite unsaved user input on background refresh; keep draft values on matching keys.
    const nextDrafts: Record<string, string> = {};
    for (const row of result.items) {
      nextDrafts[row.key] = row.key in previousDrafts ? previousDrafts[row.key]! : (row.estimated_quantity ?? "");
    }
    drafts.value = nextDrafts;
    staleDrafts.value = dirtyKeys.value.length > 0;
  } else {
    syncDraftsFromView(result);
  }
  if (result.unacknowledged_alerts.length > 0 && props.active) {
    alertModalOpen.value = true;
  } else if (result.unacknowledged_alerts.length === 0) {
    alertModalOpen.value = false;
  }
}

async function load(preserveDirty = false): Promise<void> {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(props.pricingDate)) {
    error.value = "计划开票日期须为 YYYY-MM-DD。";
    return;
  }
  const mine = ++generation;
  loading.value = true;
  try {
    const result = await request<StockInvoicingView>(`${base.value}?pricing_date=${props.pricingDate}`, { timeoutMs: 120_000 });
    if (mine !== generation) return;
    unknownWrite.value = false;
    error.value = "";
    applyLoadedView(result, preserveDirty);
  } catch (cause) {
    if (mine !== generation) return;
    error.value = errorText(cause);
    if (view.value && view.value.pricing_date !== props.pricingDate) {
      view.value = null;
      drafts.value = {};
    }
  } finally {
    if (mine === generation) loading.value = false;
  }
}

function discardDrafts(): void {
  if (!view.value) return;
  syncDraftsFromView(view.value);
  pendingPreview.value = null;
  error.value = "";
}

function clearRowDraft(key: string): void {
  drafts.value[key] = "";
}

function alignRowToSales(row: StockInvoicingRow): void {
  if (row.actual_issued_quantity !== null && !row.actual_issued_quantity.startsWith("-")) {
    drafts.value[row.key] = row.actual_issued_quantity;
  }
}

function fillFromLegacySnapshots(): void {
  let count = 0;
  for (const row of legacyImportableRows.value) {
    if (row.legacy_v1_invoiced_quantity) {
      drafts.value[row.key] = row.legacy_v1_invoiced_quantity;
      count += 1;
    }
  }
  if (count > 0) toast(`已将 ${count} 行经典表已开数量填入草稿，确认无误后请预览保存。`);
}

function buildEstimatesPayload(): Record<string, string> | string {
  if (!view.value) return "库存与开票数据尚未加载。";
  const payload: Record<string, string> = {};
  for (const row of view.value.items) {
    const raw = normalizeInput(drafts.value[row.key]);
    if (!raw) continue;
    if (!decimalText(raw)) {
      return `${row.name}（${row.spec || "无规格"}）：手填预估须为非负十进制数字（最多 8 位小数）。`;
    }
    payload[row.key] = raw;
  }
  return payload;
}

async function openPreview(): Promise<void> {
  if (!view.value || previewing.value || saving.value || unknownWrite.value || dirtyCount.value === 0) return;
  const estimates = buildEstimatesPayload();
  if (typeof estimates === "string") {
    error.value = estimates;
    return;
  }
  const epoch = companyEpoch;
  const mine = generation;
  const body = {
    revision: view.value.revision,
    source_revision: view.value.source_revision,
    pricing_date: view.value.pricing_date,
    estimates,
  };
  previewing.value = true;
  error.value = "";
  try {
    const result = await request<StockInvoicingPreview>(`${base.value}/preview`, { method: "POST", body, timeoutMs: 120_000 });
    if (epoch === companyEpoch && mine === generation) pendingPreview.value = { body, result };
  } catch (cause) {
    if (epoch !== companyEpoch) return;
    if (cause instanceof ApiError && cause.status === 409) await load(true);
    if (epoch === companyEpoch) error.value = errorText(cause);
  } finally {
    if (epoch === companyEpoch) previewing.value = false;
  }
}

async function confirmSave(): Promise<void> {
  const current = pendingPreview.value;
  if (!current || saving.value || unknownWrite.value) return;
  const epoch = companyEpoch;
  saving.value = true;
  try {
    const savedView = await request<StockInvoicingView & { changed: boolean }>(`${base.value}`, {
      method: "PUT",
      body: { ...current.body, preview_hash: current.result.preview_hash, confirm: true },
      timeoutMs: 120_000,
    });
    if (epoch !== companyEpoch) return;
    pendingPreview.value = null;
    error.value = "";
    applyLoadedView(savedView, false);
    toast(savedView.changed ? "手填开票预估已保存。" : "预估内容无变化，未重复写入。");
    emit("changed");
  } catch (cause) {
    if (epoch !== companyEpoch) return;
    pendingPreview.value = null;
    if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) {
      if (cause.status === 409) await load(true);
      if (epoch === companyEpoch) error.value = errorText(cause);
    } else {
      unknownWrite.value = true;
      error.value = "手填预估保存结果待核对，请点击“读取保存结果”；不会自动重发。";
    }
  } finally {
    if (epoch === companyEpoch) saving.value = false;
  }
}

async function acknowledgeAlerts(): Promise<void> {
  if (!view.value || !activeAlerts.value.length || acknowledging.value || unknownWrite.value) return;
  const epoch = companyEpoch;
  const fingerprints = Object.fromEntries(activeAlerts.value.map(item => [item.key, item.diff_fingerprint]));
  acknowledging.value = true;
  error.value = "";
  try {
    const updated = await request<StockInvoicingView & { changed: boolean }>(`${base.value}/acknowledge`, {
      method: "POST",
      body: {
        revision: view.value.revision,
        source_revision: view.value.source_revision,
        pricing_date: view.value.pricing_date,
        fingerprints,
        confirm: true,
      },
      timeoutMs: 120_000,
    });
    if (epoch !== companyEpoch) return;
    alertModalOpen.value = false;
    applyLoadedView(updated, true);
    toast("已确认核对差异：对应品目保持红色警示，同一差异不再重复弹窗，补票或修正对平后自动恢复。");
  } catch (cause) {
    if (epoch !== companyEpoch) return;
    alertModalOpen.value = false;
    if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) {
      if (cause.status === 409) await load(true);
      if (epoch === companyEpoch) error.value = errorText(cause);
    } else {
      unknownWrite.value = true;
      error.value = "差异已阅记录结果待核对，请点击“读取保存结果”；不会自动重发。";
    }
  } finally {
    if (epoch === companyEpoch) acknowledging.value = false;
  }
}

function statusPillClass(row: StockInvoicingRow): string {
  if (row.highlight_danger) return "tag tag--danger";
  if (row.state === "auto_reconciled") return "tag pill-ok";
  if (row.state === "estimate_only") return "tag pill-warn";
  return "tag";
}

function sourceNote(row: StockInvoicingRow): string {
  if (row.effective_source === "sales_invoices") return row.state === "auto_reconciled" ? "销项接管" : "销项实票";
  if (row.effective_source === "manual_estimate") return "手填预估";
  if (row.effective_source === "unknown") return "数量未识别";
  return "尚未开票";
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.active || event.key !== "Escape") return;
  if (pendingPreview.value && !saving.value) {
    pendingPreview.value = null;
    event.preventDefault();
    return;
  }
  if (alertModalOpen.value && !acknowledging.value) {
    alertModalOpen.value = false;
    event.preventDefault();
    return;
  }
  if (dirtyCount.value > 0 && !previewing.value && !saving.value && !unknownWrite.value) {
    discardDrafts();
    toast("已放弃未保存的手填预估草稿。");
    event.preventDefault();
  }
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => {
  generation += 1;
  companyEpoch += 1;
  window.removeEventListener("keydown", onKeydown);
});

watch(() => props.active, isActive => {
  if (isActive && activeAlerts.value.length > 0) {
    alertModalOpen.value = true;
  }
});

watch(() => props.pricingDate, () => { void load(true); });
watch(() => props.saved, () => { void load(true); });
watch(() => companySourceKey(props.company, ["cost_invoice_dir", "issued_invoice_dir"]), () => {
  generation += 1;
  companyEpoch += 1;
  view.value = null;
  drafts.value = {};
  selectedKeys.value = [];
  invoicingModalOpen.value = false;
  pendingPreview.value = null;
  alertModalOpen.value = false;
  previewing.value = false;
  saving.value = false;
  acknowledging.value = false;
  unknownWrite.value = false;
  staleDrafts.value = false;
  error.value = "";
  void load(false);
}, { immediate: true });
</script>

<template>
  <section class="cost-stock" :class="{ 'cost-stock--with-bar': dirtyCount > 0 || selectedRows.length > 0 }" aria-label="库存与开票">
    <p class="overview-notice">
      总表同屏展示购入数量、手填预估、销项实票、剩余可开与参考单价；勾选拟开品目可直接做合规预检、生成 Agent 任务包或填充官方批量/明细模板。手填预估独立存于「成本开票预估.json」，不影响实际毛利、账面库存、做账结转或经典 v1 快照。
    </p>

    <p v-if="error" class="banner banner--error" role="alert">
      {{ error }}
      <button v-if="unknownWrite" type="button" :disabled="loading" @click="load(false)">读取保存结果</button>
    </p>

    <p v-if="staleDrafts && !unknownWrite" class="banner banner--note" role="status">
      进销发票来源已刷新，您未保存的 {{ dirtyCount }} 行手填草稿已保留；请核对最新销项数量后重新预览保存，或
      <button type="button" class="ghost" @click="discardDrafts">放弃草稿</button>
    </p>

    <p v-if="activeAlerts.length > 0 && !alertModalOpen" class="banner banner--error" role="status">
      检测到 {{ activeAlerts.length }} 个品目存在手填与销项数量不一致或销项卖超（尚未标记已阅）。
      <button type="button" @click="alertModalOpen = true">查看异常明细并确认</button>
    </p>

    <template v-if="view">
      <div class="overview-kpis cost-stock__kpis" aria-label="库存核销统计">
        <div class="overview-kpi">
          <span class="overview-kpi__label">货物品目数</span>
          <strong class="overview-kpi__value">{{ view.summary.total }}</strong>
          <span class="overview-kpi__note">销项实票 {{ view.summary.actual_only }} · 未开 {{ view.summary.unissued }}</span>
        </div>
        <div class="overview-kpi">
          <span class="overview-kpi__label">手填预估中</span>
          <strong class="overview-kpi__value">{{ view.summary.estimate_only }}</strong>
          <span class="overview-kpi__note">待销项入库自动比对</span>
        </div>
        <div class="overview-kpi overview-kpi--key">
          <span class="overview-kpi__label">销项已核对</span>
          <strong class="overview-kpi__value">{{ view.summary.auto_reconciled }}</strong>
          <span class="overview-kpi__note">手填 == 销项且未超进项</span>
        </div>
        <div class="overview-kpi" :class="{ 'cost-stock__kpi--danger': view.summary.danger_count > 0 }">
          <span class="overview-kpi__label">差异 / 卖超警示</span>
          <strong class="overview-kpi__value">{{ view.summary.danger_count }}</strong>
          <span class="overview-kpi__note">
            不符 {{ view.summary.mismatch }} · 卖超 {{ view.summary.oversold }}
            <template v-if="view.summary.needs_review"> · 待核 {{ view.summary.needs_review }}</template>
          </span>
        </div>
      </div>

      <div class="toolbar cost-stock__toolbar">
        <label class="field">
          筛选品目
          <input v-model="filter" aria-label="筛选库存品目" placeholder="输入品名或规格">
        </label>
        <label class="field">
          核对状态
          <select v-model="statusFilter" aria-label="筛选核对状态">
            <option value="all">全部品目（{{ view.items.length }}）</option>
            <option value="danger">仅差异或卖超标红（{{ view.summary.danger_count }}）</option>
            <option value="estimate">仅手填预估（{{ view.summary.estimate_only }}）</option>
            <option value="reconciled">仅销项已核对（{{ view.summary.auto_reconciled }}）</option>
            <option value="remaining">仅仍有剩余未开</option>
          </select>
        </label>
        <button
          v-if="legacyImportableRows.length > 0"
          type="button"
          :disabled="saving || unknownWrite"
          title="将经典成本表中旧手填已开数量填入当前草稿，需预览确认后才会保存"
          @click="fillFromLegacySnapshots"
        >
          带入经典表手填数（{{ legacyImportableRows.length }}）
        </button>
        <span class="muted">显示 {{ filteredRows.length }} / {{ view.items.length }} 行</span>
      </div>

      <div v-if="filteredRows.length" class="overview-table-wrap">
        <table class="grid cost-stock__table" aria-label="库存与开票核对表">
          <thead>
            <tr>
              <th class="cost-stock__check-col">
                <input
                  type="checkbox"
                  :checked="allFilteredSelected"
                  aria-label="全选当前筛选品目"
                  @change="toggleSelectAllFiltered"
                >
              </th>
              <th>品名 · 规格</th>
              <th>单位</th>
              <th class="num">购入数量</th>
              <th class="num">手填预估已开</th>
              <th class="num">销项实票已开</th>
              <th class="num">当前生效已开</th>
              <th class="num">剩余未开数量</th>
              <th>核对状态</th>
              <th class="num">结存成本 / 参考单价</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in filteredRows"
              :key="row.key"
              :class="{
                'cost-stock__row--danger': row.highlight_danger,
                'cost-stock__row--draft': isRowDirty(row) || selectedKeySet.has(row.key),
              }"
            >
              <td class="cost-stock__check-col">
                <input
                  type="checkbox"
                  :checked="selectedKeySet.has(row.key)"
                  :aria-label="`勾选开票 ${row.name} ${row.spec || '无规格'}`"
                  @change="toggleRowSelect(row.key)"
                >
              </td>
              <td>
                <strong>{{ row.name }}</strong> · {{ row.spec || "无规格" }}
                <button
                  type="button"
                  class="ghost cost-stock__mini-btn cost-stock__row-act"
                  :aria-label="`发起开票 ${row.name} ${row.spec || '无规格'}`"
                  @click="openInvoicingForRow(row)"
                >
                  开票
                </button>
                <div v-if="row.warnings.length" class="cost-stock__warn">{{ row.warnings.join("；") }}</div>
              </td>
              <td>{{ row.unit }}</td>
              <td class="num">{{ row.purchase_quantity }}</td>
              <td class="num cost-stock__edit-cell">
                <div class="cost-stock__input-wrap">
                  <input
                    v-model="drafts[row.key]"
                    class="num cost-stock__input"
                    :class="{ 'is-dirty': isRowDirty(row), 'is-danger': row.highlight_danger }"
                    :aria-label="`手填预估 ${row.name} ${row.spec || '无规格'}`"
                    :disabled="saving || unknownWrite"
                    inputmode="decimal"
                    placeholder="未填"
                  >
                  <button
                    v-if="normalizeInput(drafts[row.key])"
                    type="button"
                    class="ghost cost-stock__mini-btn"
                    :aria-label="`清空预估 ${row.name} ${row.spec || '无规格'}`"
                    :disabled="saving || unknownWrite"
                    title="清空手填预估，恢复按销项实票计算"
                    @click="clearRowDraft(row.key)"
                  >
                    ×
                  </button>
                  <button
                    v-if="row.state === 'mismatch' && row.actual_issued_quantity !== null && normalizeInput(drafts[row.key]) !== row.actual_issued_quantity"
                    type="button"
                    class="ghost cost-stock__mini-btn"
                    :aria-label="`按销项对齐 ${row.name} ${row.spec || '无规格'}`"
                    :disabled="saving || unknownWrite"
                    title="将手填预估填入销项实票数量草稿"
                    @click="alignRowToSales(row)"
                  >
                    对齐销项
                  </button>
                </div>
              </td>
              <td class="num" :class="{ 'cost-stock__val--danger': row.highlight_danger }">
                <template v-if="row.has_sales_invoices">
                  {{ row.actual_issued_quantity ?? "数量未识别" }}
                  <small class="muted">（{{ row.sales_invoice_count }}张）</small>
                </template>
                <span v-else class="muted">—</span>
              </td>
              <td class="num" :class="{ 'cost-stock__val--danger': row.highlight_danger }">
                <strong>{{ row.effective_issued_quantity ?? "待核对" }}</strong>
                <br>
                <small class="muted">{{ sourceNote(row) }}</small>
              </td>
              <td class="num" :class="{ 'cost-stock__val--danger': row.highlight_danger || (row.remaining_quantity?.startsWith('-') ?? false) }">
                <strong>{{ row.remaining_quantity ?? "待核对" }}</strong>
                <template v-if="row.quantity_difference && row.quantity_difference !== '0'">
                  <br>
                  <small class="cost-stock__val--danger">
                    销项−手填 {{ row.quantity_difference.startsWith("-") ? row.quantity_difference : `+${row.quantity_difference}` }}
                  </small>
                </template>
              </td>
              <td>
                <span :class="statusPillClass(row)">{{ row.state_label }}</span>
                <small v-if="row.highlight_danger && row.alert_acknowledged" class="muted cost-stock__ack-tag">已阅标红</small>
              </td>
              <td class="num" :title="row.closing_weighted_unit_cost ?? ''">
                <strong>{{ unitCost(row.closing_weighted_unit_cost) }}</strong>
                <template v-if="refPriceInfo(row)">
                  <br>
                  <small class="muted">含税参考 {{ refPriceInfo(row)!.gross }}（+{{ refPriceInfo(row)!.markup }}%）</small>
                </template>
                <br>
                <small class="muted">销项率 {{ row.output_tax_rate_percent }}%</small>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="empty-state">
        <strong>没有符合当前筛选条件的货物品目</strong>
        <p class="muted">可调整状态筛选或清空搜索关键词。</p>
      </div>
    </template>
    <p v-else-if="loading" class="muted">正在读取库存与开票核对数据…</p>

    <!-- Floating Bottom Action Bar for Selection Invoicing & Unsaved Estimate Edits -->
    <div
      v-if="dirtyCount > 0 || selectedRows.length > 0"
      class="selection-bar cost-action-bar cost-stock__bar"
      role="region"
      aria-label="库存与开票操作条"
    >
      <div v-if="selectedRows.length > 0" class="cost-stock__bar-group">
        <span class="cost-stock__bar-count">已勾选 <strong>{{ selectedRows.length }}</strong> 个拟开品目</span>
        <button type="button" class="primary" @click="openInvoicingForSelection">
          发起开票 / 导出官方模板…
        </button>
        <button type="button" @click="clearSelection">清空勾选</button>
      </div>
      <div v-if="dirtyCount > 0" class="cost-stock__bar-actions">
        <span class="cost-stock__bar-count">已修改 <strong>{{ dirtyCount }}</strong> 行手填预估</span>
        <button type="button" :disabled="previewing || saving" @click="discardDrafts">放弃修改</button>
        <button
          type="button"
          class="primary"
          :disabled="previewing || saving || unknownWrite"
          :aria-busy="previewing"
          @click="openPreview"
        >
          {{ previewing ? "准备预览…" : "预览并保存…" }}
        </button>
      </div>
    </div>

    <!-- Pre-Issuance Gate, Agent Task Package & Official Template Modal (AUTO-05) -->
    <CostInvoicingModal
      v-if="invoicingModalOpen && selectedRows.length > 0"
      :company="company"
      :pricing-date="pricingDate"
      :rows="selectedRows"
      :snapshot-items="snapshot?.items ?? []"
      @close="invoicingModalOpen = false"
    />

    <!-- Save Preview Modal -->
    <WsModal v-if="pendingPreview" title="确认保存手填开票预估" :wide="true" @close="!saving && (pendingPreview = null)">
      <p>
        确认后写入本公司根目录「成本开票预估.json」（计划开票日 {{ pendingPreview.result.pricing_date }}）。
        不改写源发票、不改写经典「成本发票汇总.xlsx / 成本开票状态.json」，也不影响实际毛利与凭证结转。
      </p>
      <div v-if="pendingPreview.result.changes.length" class="overview-table-wrap">
        <table class="grid" aria-label="手填预估变更预览">
          <thead>
            <tr>
              <th>品名 · 规格</th>
              <th class="num">购入数量</th>
              <th class="num">修改前预估</th>
              <th class="num">修改后预估</th>
              <th class="num">销项实票</th>
              <th class="num">保存后生效已开</th>
              <th class="num">保存后剩余</th>
              <th>预计状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in pendingPreview.result.changes" :key="item.key" :class="{ 'check--failed': item.highlight_danger }">
              <td>{{ item.name }} · {{ item.spec || "无规格" }} · {{ item.unit }}</td>
              <td class="num">{{ item.purchase_quantity }}</td>
              <td class="num">{{ item.before_estimated ?? "未填" }}</td>
              <td class="num"><strong>{{ item.after_estimated ?? "清空（未填）" }}</strong></td>
              <td class="num">{{ item.actual_issued_quantity ?? "—" }}</td>
              <td class="num">{{ item.after_effective_quantity ?? "待核对" }}</td>
              <td class="num">{{ item.after_remaining_quantity ?? "待核对" }}</td>
              <td>{{ item.after_state_label }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="muted">手填预估数值与当前已保存内容相同。</p>
      <div class="actions">
        <button type="button" class="primary" :disabled="saving" :aria-busy="saving" @click="confirmSave">
          {{ saving ? "保存中…" : "确认保存手填预估" }}
        </button>
        <button type="button" :disabled="saving" @click="pendingPreview = null">取消</button>
      </div>
    </WsModal>

    <!-- Discrepancy / Oversold Alert Modal (COST-08 Rule 3 & 4) -->
    <WsModal v-if="alertModalOpen && activeAlerts.length > 0" title="库存与开票数量核对异常提醒" :wide="true" @close="!acknowledging && (alertModalOpen = false)">
      <p class="banner banner--error" role="alert">
        以下 {{ activeAlerts.length }} 个品目的「手填预估数量」与「销项实票数量」不一致，或销项实票已超过购入库存（卖超）。请核对销项发票是否漏放、多开，或手填预估是否需要修正。
      </p>
      <div class="overview-table-wrap">
        <table class="grid" aria-label="库存开票差异明细">
          <thead>
            <tr>
              <th>品名 · 规格</th>
              <th class="num">购入数量</th>
              <th class="num">手填预估</th>
              <th class="num">销项实票</th>
              <th class="num">数量差（销项−手填）</th>
              <th>异常类型</th>
              <th>详细说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="alert in activeAlerts" :key="alert.key" class="check--failed">
              <td><strong>{{ alert.name }}</strong> · {{ alert.spec || "无规格" }} · {{ alert.unit }}</td>
              <td class="num">{{ alert.purchase_quantity }}</td>
              <td class="num">{{ alert.estimated_quantity ?? "未填" }}</td>
              <td class="num"><strong>{{ alert.actual_issued_quantity ?? "未识别" }}</strong></td>
              <td class="num">
                {{ alert.quantity_difference === null ? "—" : (alert.quantity_difference.startsWith("-") ? alert.quantity_difference : `+${alert.quantity_difference}`) }}
              </td>
              <td><span class="tag tag--danger">{{ alert.state_label }}</span></td>
              <td>{{ alert.message }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="muted">
        点击「已知晓，标红保留」后，同一未变化差异不再重复弹窗打断操作，对应行在表格中继续保持红色警示；待后续补齐发票或修正手填预估使数量一致且未超购入后，红色将自动恢复正常并由销项实票接管。
      </p>
      <div class="actions">
        <button
          type="button"
          class="danger-fill"
          :disabled="acknowledging || unknownWrite"
          :aria-busy="acknowledging"
          @click="acknowledgeAlerts"
        >
          {{ acknowledging ? "记录中…" : "已知晓，标红保留（不再重复弹窗）" }}
        </button>
        <button type="button" :disabled="acknowledging" @click="alertModalOpen = false">暂不标记</button>
      </div>
    </WsModal>
  </section>
</template>

<style scoped>
.cost-stock--with-bar { padding-bottom: 64px; }
.cost-stock__kpis { margin: 12px 0; }
.cost-stock__kpi--danger { border-left-color: var(--red); }
.cost-stock__kpi--danger .overview-kpi__value { color: var(--red); }
.cost-stock__toolbar { align-items: flex-end; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
.cost-stock__warn { font-size: 12px; color: var(--amber); margin-top: 2px; }
.cost-stock__edit-cell { min-width: 152px; }
.cost-stock__input-wrap { display: inline-flex; align-items: center; justify-content: flex-end; gap: 4px; }
.cost-stock__input {
  width: 88px;
  height: 30px;
  padding: 0 8px;
  text-align: right;
  font-variant-numeric: tabular-nums;
  border: 1px solid var(--line-strong);
  border-radius: 4px;
  background: var(--surface);
  color: var(--text);
}
.cost-stock__input.is-dirty {
  background: var(--ws-selected);
  border-color: var(--ws-lime-deep);
  font-weight: 600;
}
.cost-stock__input.is-danger {
  border-color: var(--red);
  color: var(--red);
  font-weight: 700;
}
.cost-stock__mini-btn {
  height: 26px;
  padding: 0 6px;
  font-size: 12px;
}
.cost-stock__row--draft td { background: var(--ws-selected); }
.cost-stock__row--danger .cost-stock__val--danger,
.cost-stock__val--danger {
  color: var(--red);
  font-weight: 700;
}
.cost-stock__ack-tag { margin-left: 6px; display: inline-block; }
.cost-stock__bar {
  position: sticky;
  bottom: 12px;
  z-index: 25;
  margin-top: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 10px 16px;
  border-radius: 8px;
  background: var(--ws-inverse-bg);
  color: var(--ws-inverse-ink);
}
.cost-stock__bar-count strong { color: var(--primary); }
.cost-stock__bar-group { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.cost-stock__bar-actions { display: flex; align-items: center; gap: 8px; margin-left: auto; }
.cost-stock__check-col { width: 32px; text-align: center; }
.cost-stock__row-act { margin-left: 6px; }
</style>
