<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { request } from "../api/client";
import type { ConsistencyGroup, ConsistencyItem, ConsistencyReportPayload, InvoiceRow } from "../api/types";
import { errorText } from "../format";
import { useModulesStore } from "../stores/modules";
import WsModal from "./WsModal.vue";

const props = defineProps<{ active: boolean; recovery: boolean }>();
const modules = useModulesStore();

const onlyMismatch = ref(false);
const loading = ref(false);
const error = ref("");
const stats = ref<{ total_groups: number; consistent_groups: number; inconsistent_groups: number }>({
  total_groups: 0,
  consistent_groups: 0,
  inconsistent_groups: 0,
});
const groups = ref<ConsistencyGroup[]>([]);

const detailItem = ref<ConsistencyItem | null>(null);
const detailRecord = ref<InvoiceRow | null>(null);
const detailLoading = ref(false);
const detailError = ref("");
const actionBusy = ref<"" | "open" | "location">("");

let loadGeneration = 0;

function classificationMeta(value?: string): { label: string; tone: string } {
  const normalized = String(value || "").trim();
  if (normalized === "ok") return { label: "已识别", tone: "pill-ok" };
  if (normalized === "conflict") return { label: "冲突", tone: "pill-danger" };
  return { label: "待核对", tone: "pill-warn" };
}

async function load(): Promise<void> {
  const mine = ++loadGeneration;
  loading.value = true;
  error.value = "";
  try {
    const qs = onlyMismatch.value ? "?only_mismatch=true" : "";
    const payload = await request<ConsistencyReportPayload>(`/api/v1/consistency-report${qs}`);
    if (mine !== loadGeneration) return;
    stats.value = {
      total_groups: Number(payload.stats?.total_groups || 0),
      consistent_groups: Number(payload.stats?.consistent_groups || 0),
      inconsistent_groups: Number(payload.stats?.inconsistent_groups || 0),
    };
    groups.value = Array.isArray(payload.groups) ? payload.groups : [];
  } catch (cause) {
    if (mine === loadGeneration) error.value = errorText(cause) || "加载一致性报告失败";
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

function onInvoicesUpdated(): void {
  if (props.active) void load();
}

watch(onlyMismatch, () => {
  void load();
});

watch(() => modules.refresh.consistency ?? 0, () => {
  void load();
});

onMounted(() => {
  void load();
  window.addEventListener("workspace:invoices-updated", onInvoicesUpdated);
});

onBeforeUnmount(() => {
  window.removeEventListener("workspace:invoices-updated", onInvoicesUpdated);
});
</script>

<template>
  <div class="ws-native-stack" aria-label="一致性报告">
    <div class="ws-row-actions">
      <label class="checkbox-inline">
        <input v-model="onlyMismatch" type="checkbox">
        仅看存在差异
      </label>
      <button type="button" class="ghost" :disabled="loading" :aria-busy="loading" @click="load">
        {{ loading ? "刷新中…" : "刷新报告" }}
      </button>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>

    <section class="ws-native-kpis" aria-label="一致性统计">
      <div class="overview-kpi"><span>总组数</span><strong>{{ stats.total_groups }}</strong></div>
      <div class="overview-kpi"><span>一致</span><strong>{{ stats.consistent_groups }}</strong></div>
      <div class="overview-kpi"><span>存在差异</span><strong>{{ stats.inconsistent_groups }}</strong></div>
    </section>

    <section v-for="group in groups" :key="group.pair_key || group.invoice_number || JSON.stringify(group.formats)" class="panel">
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

    <div v-if="!loading && !groups.length" class="empty-state">
      <b>暂无多格式同票组</b>
      <span>同一发票同时存在 PDF / OFD / XML 多格式源文件时，会在此自动比对字段差异。</span>
    </div>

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
