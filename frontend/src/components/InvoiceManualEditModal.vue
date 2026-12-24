<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import { createPreviewJob } from "../api/preview";
import type { InvoiceRow, PreviewRef } from "../api/types";
import { errorText } from "../format";
import { toast } from "../toast";
import InvoicePreviewZoomStage from "./InvoicePreviewZoomStage.vue";
import WsModal from "./WsModal.vue";

// Wide split-pane 10-field manual invoice review modal (WS-12 / WS-17).
// Left pane shows a read-only original-file preview (PDF/OFD zoom + text selection, XML text);
// right pane edits all 10 header fields with real-time amount conservation, statutory tax-rate
// suggestion, original-value diff, lightweight cost-workbook sync, and one-click reset to raw.
const props = withDefaults(
  defineProps<{
    row: InvoiceRow;
    companyId: string;
    dirKey?: string;
    targetId?: string;
    activeMonitored?: boolean;
    hasNext?: boolean;
  }>(),
  {
    dirKey: "",
    targetId: "",
    activeMonitored: true,
    hasNext: false,
  },
);

const emit = defineEmits<{
  close: [];
  saved: [detail?: { next?: boolean; reset?: boolean }];
}>();

const DEFAULT_INVOICE_TYPES = ["增值税专用发票", "增值税普通发票"];
const DEFAULT_BUSINESS_TYPES = [
  "标准电子发票",
  "稀土",
  "成品油",
  "建筑服务",
  "旅客运输",
  "货物运输",
  "不动产销售",
  "不动产经营租赁",
  "农产品收购",
  "光伏收购",
  "代收车船税",
  "自产农产品销售",
  "差额征税差额开票",
  "差额征税全额开票",
];
const STATUTORY_RATES = [13, 9, 6, 5, 3, 1, 0] as const;

interface PreviewFile {
  file_number: number;
  name: string;
  preview_type: string;
  page_count: number;
  reason: string;
  page_url_template: string;
  text_url: string;
  open_file_url?: string;
  open_location_url?: string;
}
interface PreviewJobPayload {
  job_id: string;
  keep_alive_url: string;
  idle_timeout_seconds: number;
  files: PreviewFile[];
}
interface DetailPayload {
  ok?: boolean;
  item?: InvoiceRow;
  editable_fields?: Record<string, { source_value?: string; manual_value?: string }>;
  available_invoice_types?: string[];
  available_business_types?: string[];
}

const invoiceType = ref("");
const businessType = ref("");
const seller = ref("");
const buyer = ref("");
const amount = ref("");
const pretaxAmount = ref("");
const taxAmount = ref("");
const invoiceNumber = ref("");
const invoiceDate = ref("");
const taxRate = ref("");

const baseline = ref<Record<string, string>>({});
const sourceValues = ref<Record<string, string>>({});
const availableInvoiceTypes = ref<string[]>([...DEFAULT_INVOICE_TYPES]);
const availableBusinessTypes = ref<string[]>([...DEFAULT_BUSINESS_TYPES]);
const detailHasOverride = ref(false);
const detailReasons = ref<string[]>([]);
const detailLedgerWarnings = ref<string[]>([]);

const autoNotes = ref<Partial<Record<"amount" | "pretax" | "tax", string>>>({});
const saving = ref(false);
const resetting = ref(false);
const error = ref("");
const mobilePane = ref<"form" | "preview">("form");

// Left-pane original invoice preview state
const previewLoading = ref(false);
const previewError = ref("");
const previewJob = ref<PreviewJobPayload | null>(null);
const previewPage = ref(1);
const previewText = ref("");
const previewTextLoading = ref(false);
const openingAction = ref<"" | "file" | "location">("");
let previewGen = 0;
let detailGen = 0;
let keepAliveTimer: ReturnType<typeof setInterval> | undefined;

const previewFile = computed(() => previewJob.value?.files?.[0] ?? null);
const previewPageUrl = computed(() => {
  const f = previewFile.value;
  if (!f || f.preview_type !== "pages" || !f.page_url_template) return "";
  return f.page_url_template.replace("{page_number}", String(previewPage.value));
});
const previewLayerUrl = computed(() => (previewPageUrl.value ? `${previewPageUrl.value}/layer` : ""));
const hasManualOverride = computed(() => Boolean(props.row.has_manual_override || detailHasOverride.value));
const canUseCompanyEndpoint = computed(() => Boolean(props.companyId && props.dirKey && !props.activeMonitored));

function parseMoney(raw: string): number | null {
  const trimmed = raw.trim().replace(/,/g, "");
  if (!trimmed || !/^-?\d+(?:\.\d{1,2})?$/.test(trimmed)) return null;
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : null;
}

function formatMoney(value: number): string {
  const rounded = Math.round((value + Number.EPSILON) * 100) / 100;
  return Object.is(rounded, -0) ? "0.00" : rounded.toFixed(2);
}

function parseTaxRateFraction(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed === "免税" || trimmed === "不征税" || trimmed === "0%" || trimmed === "0") return 0;
  const pct = trimmed.match(/^(\d+(?:\.\d+)?)\s*%$/);
  if (pct) {
    const val = Number(pct[1]);
    return Number.isFinite(val) && val >= 0 && val <= 100 ? val / 100 : null;
  }
  if (/^0(?:\.\d+)?$/.test(trimmed)) {
    const val = Number(trimmed);
    return Number.isFinite(val) && val >= 0 && val <= 1 ? val : null;
  }
  return null;
}

function canAutoOverwrite(field: "amount" | "pretax" | "tax", currentVal: string): boolean {
  return !currentVal.trim() || Boolean(autoNotes.value[field]);
}

function onMoneyInput(edited: "amount" | "pretax" | "tax" | "taxRate"): void {
  if (edited !== "taxRate" && autoNotes.value[edited]) {
    const next = { ...autoNotes.value };
    delete next[edited];
    autoNotes.value = next;
  }
  const total = parseMoney(amount.value);
  const pretax = parseMoney(pretaxAmount.value);
  const tax = parseMoney(taxAmount.value);
  const rate = parseTaxRateFraction(taxRate.value);

  // Rule 1: strict conservation when any 2 of (amount, pretax, tax) are known.
  if (edited !== "pretax" && total !== null && tax !== null && canAutoOverwrite("pretax", pretaxAmount.value)) {
    pretaxAmount.value = formatMoney(total - tax);
    autoNotes.value = { ...autoNotes.value, pretax: "已自动计算" };
    return;
  }
  if (edited !== "tax" && total !== null && pretax !== null && canAutoOverwrite("tax", taxAmount.value)) {
    taxAmount.value = formatMoney(total - pretax);
    autoNotes.value = { ...autoNotes.value, tax: "已自动计算" };
    return;
  }
  if (edited !== "amount" && pretax !== null && tax !== null && canAutoOverwrite("amount", amount.value)) {
    amount.value = formatMoney(pretax + tax);
    autoNotes.value = { ...autoNotes.value, amount: "已自动计算" };
    return;
  }

  // Rule 2: single numeric tax rate + total -> estimate pretax & tax for confirmation against original.
  if (
    total !== null &&
    rate !== null &&
    canAutoOverwrite("pretax", pretaxAmount.value) &&
    canAutoOverwrite("tax", taxAmount.value)
  ) {
    const estPretax = rate === 0 ? total : Math.round((total / (1 + rate) + Number.EPSILON) * 100) / 100;
    const estTax = total - estPretax;
    pretaxAmount.value = formatMoney(estPretax);
    taxAmount.value = formatMoney(estTax);
    autoNotes.value = {
      ...autoNotes.value,
      pretax: "已按税率推算，请对照原票确认",
      tax: "已按税率推算，请对照原票确认",
    };
  }
}

const suggestedTaxRate = computed<string>(() => {
  if (taxRate.value.trim()) return "";
  const pretax = parseMoney(pretaxAmount.value);
  const tax = parseMoney(taxAmount.value);
  if (pretax === null || tax === null || pretax <= 0 || tax < 0) return "";
  for (const pct of STATUTORY_RATES) {
    const expectedTax = pretax * (pct / 100);
    if (Math.abs(expectedTax - tax) <= 0.01) {
      return `${pct}%`;
    }
  }
  return "";
});

const conservationStatus = computed<{ tone: "ok" | "error" | "warn" | ""; text: string }>(() => {
  const total = parseMoney(amount.value);
  const pretax = parseMoney(pretaxAmount.value);
  const tax = parseMoney(taxAmount.value);
  if (total !== null && pretax !== null && tax !== null) {
    const diff = Math.abs(pretax + tax - total);
    if (diff <= 0.01) {
      return { tone: "ok", text: `守恒校验通过：${formatMoney(pretax)} + ${formatMoney(tax)} = ${formatMoney(total)}` };
    }
    return {
      tone: "error",
      text: `守恒差额 ${formatMoney(diff)} 元（超过 0.01 元，保存将被拦截，请对照原票核对）`,
    };
  }
  if (total !== null && (pretax === null || tax === null)) {
    return { tone: "warn", text: "除税价或税金留空时仍可保存，但公司总览与账簿暂不计入该票。" };
  }
  return { tone: "", text: "" };
});

function sourceHint(fieldLabel: string, currentVal: string): string {
  const orig = sourceValues.value[fieldLabel];
  if (orig === undefined) return "";
  if (orig.trim() === currentVal.trim()) return "";
  return orig.trim() ? `原识别：${orig}` : "原识别为空";
}

function hydrateFromRow(row: InvoiceRow): void {
  invoiceType.value = row.invoice_type || "";
  businessType.value = row.business_type || "";
  seller.value = row.seller || "";
  buyer.value = row.buyer || "";
  amount.value = row.amount || "";
  pretaxAmount.value = row.pretax_amount || "";
  taxAmount.value = row.tax_amount || "";
  invoiceNumber.value = row.invoice_number || "";
  invoiceDate.value = row.invoice_date || "";
  taxRate.value = row.tax_rate || "";
  baseline.value = {
    发票类型: invoiceType.value.trim(),
    特定业务类型: businessType.value.trim(),
    销售方: seller.value.trim(),
    购买方: buyer.value.trim(),
    开票金额: amount.value.trim(),
    除税价: pretaxAmount.value.trim(),
    税金: taxAmount.value.trim(),
    发票号码: invoiceNumber.value.trim(),
    开票时间: invoiceDate.value.trim(),
    税率: taxRate.value.trim(),
  };
  sourceValues.value = {};
  detailHasOverride.value = Boolean(row.has_manual_override);
  detailReasons.value = [...(row.review_reasons ?? [])];
  detailLedgerWarnings.value = [...(row.ledger_warnings ?? [])];
  autoNotes.value = {};
  error.value = "";
}

async function loadDetail(row: InvoiceRow): Promise<void> {
  const mine = ++detailGen;
  if (!row.invoice_key) return;
  const url = props.companyId && props.dirKey
    ? `/api/v1/companies/${encodeURIComponent(props.companyId)}/directories/${encodeURIComponent(props.dirKey)}/invoices/${encodeURIComponent(row.invoice_key)}`
    : `/api/v1/invoices/${encodeURIComponent(row.invoice_key)}`;
  try {
    const payload = await request<DetailPayload>(url);
    if (mine !== detailGen || !payload?.item) return;
    const item = payload.item;
    if (Array.isArray(payload.available_invoice_types) && payload.available_invoice_types.length) {
      availableInvoiceTypes.value = payload.available_invoice_types;
    }
    if (Array.isArray(payload.available_business_types) && payload.available_business_types.length) {
      availableBusinessTypes.value = payload.available_business_types;
    }
    detailHasOverride.value = Boolean(item.has_manual_override);
    if (Array.isArray(item.review_reasons)) detailReasons.value = [...item.review_reasons];
    if (Array.isArray(item.ledger_warnings)) detailLedgerWarnings.value = [...item.ledger_warnings];
    if (!baseline.value["除税价"] && item.pretax_amount && !pretaxAmount.value) {
      pretaxAmount.value = item.pretax_amount;
      baseline.value["除税价"] = item.pretax_amount.trim();
    }
    if (!baseline.value["税金"] && item.tax_amount && !taxAmount.value) {
      taxAmount.value = item.tax_amount;
      baseline.value["税金"] = item.tax_amount.trim();
    }
    if (payload.editable_fields && typeof payload.editable_fields === "object") {
      const nextSources: Record<string, string> = {};
      for (const [k, v] of Object.entries(payload.editable_fields)) {
        if (v && typeof v.source_value === "string") nextSources[k] = v.source_value;
      }
      sourceValues.value = nextSources;
    }
  } catch {
    // Graceful fallback: row props already contain display values (also keeps mock unit tests clean).
  }
}

function stopKeepAlive(): void {
  if (keepAliveTimer !== undefined) {
    clearInterval(keepAliveTimer);
    keepAliveTimer = undefined;
  }
}

async function loadPreviewText(url: string, mine: number): Promise<void> {
  previewText.value = "";
  if (!url) return;
  previewTextLoading.value = true;
  try {
    const res = await fetch(url, { credentials: "same-origin" });
    if (mine !== previewGen) return;
    if (!res.ok) throw new Error(`原文读取失败（HTTP ${res.status}）`);
    previewText.value = await res.text();
  } catch (cause) {
    if (mine === previewGen) previewError.value = errorText(cause);
  } finally {
    if (mine === previewGen) previewTextLoading.value = false;
  }
}

async function loadPreview(row: InvoiceRow): Promise<void> {
  const mine = ++previewGen;
  stopKeepAlive();
  previewJob.value = null;
  previewError.value = "";
  previewPage.value = 1;
  previewText.value = "";
  if (!row.source_path) {
    previewError.value = "当前记录缺少源文件路径，暂无法预览原票。";
    return;
  }
  previewLoading.value = true;
  try {
    const refPayload: PreviewRef = props.companyId && props.dirKey && !props.activeMonitored
      ? {
          kind: "directory",
          company_id: props.companyId,
          dir_key: props.dirKey,
          target_id: props.targetId || "",
          items: [{ invoice_key: row.invoice_key, source_path: row.source_path }],
        }
      : {
          target_id: props.targetId || "",
          items: [{ invoice_key: row.invoice_key, source_path: row.source_path }],
        };
    const created = await createPreviewJob<PreviewJobPayload>(refPayload);
    if (mine !== previewGen) return;
    if (!created?.files?.length) {
      previewError.value = "当前环境未返回原票预览页，请核对源文件或直接填写右侧字段。";
      return;
    }
    previewJob.value = created;
    const first = created.files[0]!;
    if (first.preview_type === "text" && first.text_url) {
      void loadPreviewText(first.text_url, mine);
    }
    if (created.keep_alive_url) {
      const period = Math.max(30, Math.min(120, (created.idle_timeout_seconds ?? 900) / 5)) * 1000;
      keepAliveTimer = setInterval(() => {
        void request(created.keep_alive_url, { method: "POST" }).catch(() => undefined);
      }, period);
    }
  } catch (cause) {
    if (mine === previewGen) {
      previewError.value =
        cause instanceof ApiError && cause.status === 409
          ? "源文件或目录已变化，请刷新列表后重试预览。"
          : errorText(cause) || "原票预览暂不可用，可先直接核对右侧字段。";
    }
  } finally {
    if (mine === previewGen) previewLoading.value = false;
  }
}

async function openPreviewExternally(which: "file" | "location"): Promise<void> {
  const file = previewFile.value;
  if (!file || openingAction.value) return;
  const url = which === "file" ? file.open_file_url : file.open_location_url;
  if (!url) return;
  openingAction.value = which;
  try {
    await request(url, { method: "POST", body: {} });
  } catch (cause) {
    toast(errorText(cause) || "无法打开文件。", "error", 4000);
  } finally {
    openingAction.value = "";
  }
}

function collectChangedFields(): Record<string, string> {
  const current: Record<string, string> = {
    销售方: seller.value.trim(),
    购买方: buyer.value.trim(),
    开票金额: amount.value.trim(),
    除税价: pretaxAmount.value.trim(),
    税金: taxAmount.value.trim(),
    发票号码: invoiceNumber.value.trim(),
    开票时间: invoiceDate.value.trim(),
    税率: taxRate.value.trim(),
    发票类型: invoiceType.value.trim(),
    特定业务类型: businessType.value.trim(),
  };
  const fields: Record<string, string> = {};
  for (const [key, val] of Object.entries(current)) {
    if (val !== (baseline.value[key] ?? "")) {
      fields[key] = val;
    }
  }
  return fields;
}

function manualFieldsEndpoint(): string {
  if (canUseCompanyEndpoint.value) {
    return `/api/v1/companies/${encodeURIComponent(props.companyId)}/directories/${encodeURIComponent(props.dirKey)}/invoices/${encodeURIComponent(props.row.invoice_key)}/manual-fields`;
  }
  return `/api/v1/invoices/${encodeURIComponent(props.row.invoice_key)}/manual-fields`;
}

async function submit(goNext = false): Promise<void> {
  if (saving.value || resetting.value) return;
  const fields = collectChangedFields();
  if (!Object.keys(fields).length) {
    emit("close");
    return;
  }
  saving.value = true;
  error.value = "";
  try {
    const res = await request<{
      ok?: boolean;
      cost_synced?: boolean;
      export_warnings?: string[];
      status?: string;
    }>(manualFieldsEndpoint(), {
      method: "PATCH",
      body: {
        fields,
        source_path: props.row.source_path || "",
        ...(props.targetId ? { target_id: props.targetId } : {}),
      },
    });
    const extras: string[] = [];
    if (res?.cost_synced) extras.push("已同步成本校验表");
    if (res?.export_warnings?.length) extras.push(`导出占用提示：${res.export_warnings.join("、")}`);
    const suffix = extras.length ? `（${extras.join("；")}）` : "";
    toast(`已保存手改字段（${Object.keys(fields).join("、")}）${suffix}，后续重新汇总会自动保留。`);
    window.dispatchEvent(new CustomEvent("workspace:company-refreshed", { detail: { companyId: props.companyId } }));
    window.dispatchEvent(new Event("workspace:invoices-updated"));
    emit("saved", { next: goNext });
  } catch (cause) {
    error.value = errorText(cause);
  } finally {
    saving.value = false;
  }
}

async function resetToOriginal(): Promise<void> {
  if (saving.value || resetting.value) return;
  resetting.value = true;
  error.value = "";
  try {
    await request(manualFieldsEndpoint(), {
      method: "PATCH",
      body: {
        reset: true,
        source_path: props.row.source_path || "",
        ...(props.targetId ? { target_id: props.targetId } : {}),
      },
    });
    toast("已清除手工修订并恢复原始识别结果。");
    window.dispatchEvent(new CustomEvent("workspace:company-refreshed", { detail: { companyId: props.companyId } }));
    window.dispatchEvent(new Event("workspace:invoices-updated"));
    emit("saved", { reset: true });
  } catch (cause) {
    error.value = errorText(cause);
  } finally {
    resetting.value = false;
  }
}

watch(
  () => `${props.companyId}/${props.dirKey}/${props.row.invoice_key}/${props.row.source_path ?? ""}`,
  () => {
    hydrateFromRow(props.row);
    void loadDetail(props.row);
    void loadPreview(props.row);
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  previewGen += 1;
  detailGen += 1;
  stopKeepAlive();
});
</script>

<template>
  <WsModal
    title="发票核对与手工修订"
    :subtitle="`源文件：${row.source_file}（仅更新受保护手改记录与投影，绝不改动源发票文件）`"
    wide
    :closable="!saving && !resetting"
    @close="!saving && !resetting && emit('close')"
  >
    <div class="manual-review-mobile-tabs" role="tablist" aria-label="核对视图切换">
      <button type="button" role="tab" :aria-selected="mobilePane === 'form'" @click="mobilePane = 'form'">字段核对</button>
      <button type="button" role="tab" :aria-selected="mobilePane === 'preview'" @click="mobilePane = 'preview'">原票对照</button>
    </div>

    <div class="manual-review-layout">
      <!-- Left pane: original invoice preview -->
      <section
        class="manual-review-preview"
        :class="{ 'is-mobile-hidden': mobilePane !== 'preview' }"
        aria-label="原票对照"
      >
        <header class="manual-review-preview__head">
          <div>
            <strong>原票对照</strong>
            <span class="muted"> · {{ row.file_format?.toUpperCase() || "源文件" }}</span>
          </div>
          <div class="manual-review-preview__actions">
            <template v-if="previewFile && previewFile.preview_type === 'pages' && previewFile.page_count > 1">
              <button type="button" class="ghost" :disabled="previewPage <= 1" @click="previewPage -= 1">上一页</button>
              <span class="muted nowrap">{{ previewPage }} / {{ previewFile.page_count }}</span>
              <button type="button" class="ghost" :disabled="previewPage >= previewFile.page_count" @click="previewPage += 1">下一页</button>
            </template>
            <button
              v-if="previewFile?.open_file_url"
              type="button"
              class="ghost"
              :disabled="Boolean(openingAction)"
              @click="openPreviewExternally('file')"
            >打开原文件</button>
          </div>
        </header>

        <div class="manual-review-preview__body">
          <p v-if="previewLoading" class="muted" role="status">正在加载原票预览…</p>
          <p v-else-if="previewError" class="muted">{{ previewError }}</p>
          <InvoicePreviewZoomStage
            v-else-if="previewFile && previewFile.preview_type === 'pages' && previewPageUrl"
            :src="previewPageUrl"
            :layer-url="previewLayerUrl"
            :alt="`${row.source_file} 第 ${previewPage} 页`"
            :reset-key="`${previewJob?.job_id ?? ''}-${previewPage}`"
            @error="previewError = '预览页加载失败，可点击右上角打开原文件查看。'"
          />
          <div v-else-if="previewFile && previewFile.preview_type === 'text'" class="manual-review-xml">
            <p v-if="previewTextLoading" class="muted" role="status">正在读取 XML 原文…</p>
            <pre v-else class="source-preview__text">{{ previewText || "（原文为空）" }}</pre>
          </div>
          <p v-else-if="previewFile" class="muted">{{ previewFile.reason || "该文件暂不支持内嵌页图预览，请点击“打开原文件”查看。" }}</p>
        </div>
      </section>

      <!-- Right pane: 10-field review form -->
      <form
        class="manual-edit-form"
        :class="{ 'is-mobile-hidden': mobilePane !== 'form' }"
        @submit.prevent="submit(false)"
      >
        <div v-if="detailReasons.length" class="banner banner--warn" role="status">
          <strong>待核对原因：</strong>{{ detailReasons.join("；") }}
        </div>
        <p v-else-if="detailLedgerWarnings.length" class="banner banner--note" role="status">
          {{ detailLedgerWarnings.join("；") }}
        </p>
        <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>

        <div class="manual-edit-grid">
          <label>
            <span>发票大类</span>
            <select v-model="invoiceType" aria-label="手改发票类型">
              <option value="">（未识别 / 留空）</option>
              <option v-for="opt in availableInvoiceTypes" :key="opt" :value="opt">{{ opt }}</option>
            </select>
            <small v-if="sourceHint('发票类型', invoiceType)" class="muted">{{ sourceHint('发票类型', invoiceType) }}</small>
          </label>

          <label>
            <span>特定业务类型</span>
            <select v-model="businessType" aria-label="手改特定业务类型">
              <option value="">（未识别 / 留空）</option>
              <option v-for="opt in availableBusinessTypes" :key="opt" :value="opt">{{ opt }}</option>
            </select>
            <small v-if="sourceHint('特定业务类型', businessType)" class="muted">{{ sourceHint('特定业务类型', businessType) }}</small>
          </label>

          <label>
            <span>销售方</span>
            <input v-model="seller" type="text" maxlength="160" aria-label="手改销售方">
            <small v-if="sourceHint('销售方', seller)" class="muted">{{ sourceHint('销售方', seller) }}</small>
          </label>

          <label>
            <span>购买方</span>
            <input v-model="buyer" type="text" maxlength="160" aria-label="手改购买方">
            <small v-if="sourceHint('购买方', buyer)" class="muted">{{ sourceHint('购买方', buyer) }}</small>
          </label>

          <label>
            <span>发票号码</span>
            <input v-model="invoiceNumber" type="text" maxlength="64" aria-label="手改发票号码">
            <small v-if="sourceHint('发票号码', invoiceNumber)" class="muted">{{ sourceHint('发票号码', invoiceNumber) }}</small>
          </label>

          <label>
            <span>开票时间</span>
            <input v-model="invoiceDate" type="text" maxlength="32" aria-label="手改开票时间" placeholder="YYYY-MM-DD">
            <small v-if="sourceHint('开票时间', invoiceDate)" class="muted">{{ sourceHint('开票时间', invoiceDate) }}</small>
          </label>

          <label>
            <span>税率</span>
            <input v-model="taxRate" type="text" maxlength="24" aria-label="手改税率" placeholder="如 13% 或 免税" @input="onMoneyInput('taxRate')">
            <div v-if="suggestedTaxRate" class="manual-rate-suggest">
              <button type="button" class="link" @click="taxRate = suggestedTaxRate">采纳推算税率 {{ suggestedTaxRate }}</button>
            </div>
            <small v-else-if="sourceHint('税率', taxRate)" class="muted">{{ sourceHint('税率', taxRate) }}</small>
          </label>

          <label>
            <span>开票金额（价税合计）<em v-if="autoNotes.amount" class="manual-auto-tag">{{ autoNotes.amount }}</em></span>
            <input v-model="amount" type="text" inputmode="decimal" maxlength="32" aria-label="手改开票金额" placeholder="如 1130.00" @input="onMoneyInput('amount')">
            <small v-if="sourceHint('开票金额', amount)" class="muted">{{ sourceHint('开票金额', amount) }}</small>
          </label>

          <label>
            <span>除税价<em v-if="autoNotes.pretax" class="manual-auto-tag">{{ autoNotes.pretax }}</em></span>
            <input v-model="pretaxAmount" type="text" inputmode="decimal" maxlength="32" aria-label="手改除税价" placeholder="如 1000.00" @input="onMoneyInput('pretax')">
            <small v-if="sourceHint('除税价', pretaxAmount)" class="muted">{{ sourceHint('除税价', pretaxAmount) }}</small>
          </label>

          <label>
            <span>税金<em v-if="autoNotes.tax" class="manual-auto-tag">{{ autoNotes.tax }}</em></span>
            <input v-model="taxAmount" type="text" inputmode="decimal" maxlength="32" aria-label="手改税金" placeholder="如 130.00" @input="onMoneyInput('tax')">
            <small v-if="sourceHint('税金', taxAmount)" class="muted">{{ sourceHint('税金', taxAmount) }}</small>
          </label>
        </div>

        <p
          v-if="conservationStatus.text"
          class="manual-conservation"
          :class="`manual-conservation--${conservationStatus.tone}`"
          role="status"
        >
          {{ conservationStatus.text }}
        </p>

        <div class="actions manual-edit-actions">
          <button type="submit" class="primary" :disabled="saving || resetting" :aria-busy="saving">
            {{ saving ? "保存中…" : "保存手改字段" }}
          </button>
          <button
            v-if="hasNext"
            type="button"
            class="ghost"
            :disabled="saving || resetting"
            @click="submit(true)"
          >保存并核对下一张</button>
          <button
            v-if="hasManualOverride"
            type="button"
            class="ghost"
            :disabled="saving || resetting"
            :aria-busy="resetting"
            @click="resetToOriginal"
          >{{ resetting ? "恢复中…" : "恢复原始识别" }}</button>
          <button type="button" class="ghost" :disabled="saving || resetting" @click="$emit('close')">取消</button>
        </div>
      </form>
    </div>
  </WsModal>
</template>

<style scoped>
.manual-review-mobile-tabs {
  display: none;
  gap: 6px;
  margin-bottom: 10px;
}
.manual-review-mobile-tabs button[aria-selected="true"] {
  background: var(--ws-selected);
  border-color: var(--ws-active-line);
  font-weight: 600;
}
.manual-review-layout {
  display: grid;
  grid-template-columns: minmax(280px, 1.05fr) minmax(320px, 1fr);
  gap: 16px;
  align-items: start;
}
.manual-review-preview {
  display: grid;
  gap: 8px;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 10px;
  background: var(--surface-2);
  min-width: 0;
}
.manual-review-preview__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 13px;
}
.manual-review-preview__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.manual-review-preview__body {
  min-height: 360px;
  max-height: 60vh;
  overflow: auto;
  border-radius: 8px;
  background: var(--surface);
  padding: 8px;
}
.manual-review-xml {
  max-height: 56vh;
  overflow: auto;
}
.manual-edit-form {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.manual-edit-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px 12px;
}
.manual-edit-grid label {
  display: grid;
  gap: 4px;
  font-size: 13px;
  align-content: start;
}
.manual-auto-tag {
  margin-left: 6px;
  font-style: normal;
  font-size: 11px;
  color: var(--accent-ink, var(--ink-muted));
  opacity: 0.9;
}
.manual-rate-suggest {
  margin-top: 2px;
}
.manual-rate-suggest button {
  min-height: 0;
  padding: 0;
  font-size: 12px;
}
.manual-conservation {
  margin: 0;
  padding: 8px 10px;
  border-radius: 8px;
  font-size: 12.5px;
  border: 1px solid var(--line);
}
.manual-conservation--ok {
  background: color-mix(in srgb, var(--ok, #16a34a) 10%, transparent);
  border-color: color-mix(in srgb, var(--ok, #16a34a) 35%, var(--line));
}
.manual-conservation--warn {
  background: color-mix(in srgb, var(--warn, #d97706) 10%, transparent);
  border-color: color-mix(in srgb, var(--warn, #d97706) 35%, var(--line));
}
.manual-conservation--error {
  background: color-mix(in srgb, var(--danger, #dc2626) 12%, transparent);
  border-color: color-mix(in srgb, var(--danger, #dc2626) 45%, var(--line));
  color: var(--danger, #dc2626);
}
.manual-edit-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
@media (max-width: 860px) {
  .manual-review-mobile-tabs {
    display: flex;
  }
  .manual-review-layout {
    grid-template-columns: 1fr;
  }
  .is-mobile-hidden {
    display: none;
  }
}
</style>
